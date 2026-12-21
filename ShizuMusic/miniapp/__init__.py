"""Telegram Mini App backend (served by the bot's existing Flask server). URL: <WEBAPP_URL>/app"""
import asyncio, concurrent.futures, hashlib, hmac, json, logging, os, re, threading, time, uuid
from functools import wraps
from io import BytesIO
from urllib.parse import parse_qsl

import requests
from flask import redirect, Blueprint, Response, abort, jsonify, request, send_file, send_from_directory
from werkzeug.exceptions import HTTPException

import config
from . import catalog as cat
from . import resolver

log = logging.getLogger(__name__)
bp = Blueprint("miniapp", __name__)
LOOP = None
_SECRET = hashlib.sha256((config.BOT_TOKEN + "|miniapp").encode()).digest()
_jobs, _cache = {}, {}
VID = re.compile(r"^(?:[\w-]{11}|sv_[\w-]{3,40})$")      # YouTube id, or a JioSaavn id from the music API


@bp.errorhandler(Exception)
def _json_errors(e):
    """Every /api/* failure is JSON, so the app can always show a message instead of hanging."""
    if isinstance(e, HTTPException):
        code, msg = e.code or 500, e.description
    else:
        log.exception("[miniapp] unhandled error")
        code, msg = 500, "server error"
    if request.path.startswith("/api/"):
        return jsonify(error=str(msg)[:150]), code
    return e if isinstance(e, HTTPException) else Response("error", 500)


def setup(flask_app, loop):
    global LOOP
    LOOP = loop
    resolver.configure(bulk_save=_meta_bulk_save, load=_meta_load, match_save=_match_bulk_save, match_load=_match_load)
    cat.LEGACY_SEARCH = search
    flask_app.register_blueprint(bp)
    if cat.available():
        cat.start_refresher()
    else:
        log.warning("[miniapp] ytmusicapi is not installed - Home will use basic search only. Add ytmusicapi to requirements.txt")
    if "_home" in flask_app.view_functions:  # the bot's old text page at "/" -> open the player instead
        flask_app.view_functions["_home"] = page


def run(coro, timeout=40):
    return asyncio.run_coroutine_threadsafe(coro, LOOP).result(timeout)


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = (time.time(), val)
    return val


# ── auth: Telegram initData -> signed token ──────────────────────────────────
def check_init(raw: str):
    try:
        d = dict(parse_qsl(raw, keep_blank_values=True))
        got = d.pop("hash", "")
        s = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
        key = hmac.new(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(key, s.encode(), hashlib.sha256).hexdigest(), got):
            return None
        if time.time() - int(d.get("auth_date", 0)) > 86400:
            return None
        return json.loads(d["user"])
    except Exception:
        return None


def sign(uid, exp):
    return hmac.new(_SECRET, f"{uid}.{exp}".encode(), hashlib.sha256).hexdigest()[:24]


def auth(fn):
    @wraps(fn)
    def w(*a, **k):
        t = request.headers.get("X-Tok") or request.args.get("t", "")
        try:
            uid, exp, sig = t.split(".")
            valid = int(exp) > time.time() and hmac.compare_digest(sig, sign(uid, exp))
        except Exception:
            valid = False
        if not valid:
            return jsonify(error="auth"), 401
        return fn(int(uid), *a, **k)  # outside the try: handler errors must not look like auth failures
    return w


# ── storage (bot's MongoDB) ──────────────────────────────────────────────────
def col(name):
    from ShizuMusic.utils.db import get_db
    db = get_db()
    if db is None:
        abort(503, "database not connected")
    return db[name]


def udoc(uid):
    d = col("miniapp_users").find_one({"_id": uid}) or {"_id": uid}
    for k, v in (("recent", []), ("plays", {}), ("playlists", []), ("secs", 0), ("settings", {}), ("saved", []), ("days", {})):
        d.setdefault(k, v)
    return d


def usave(d):
    d["u"] = time.time()
    col("miniapp_users").replace_one({"_id": d["_id"]}, d, upsert=True)


_COVER_OK = re.compile(r"^https://(lh[3-6]\.googleusercontent\.com|yt3\.ggpht\.com|yt3\.googleusercontent\.com)/[\w\-./]{10,300}$")
_SAAVN_COVER = re.compile(r"^https://[\w-]+\.saavncdn\.com/[\w\-./%]{5,300}$")
_BROWSE = re.compile(r"^[\w-]{5,80}$")


def clean_song(s):
    if not isinstance(s, dict) or not VID.match(str(s.get("id", ""))):
        abort(400)
    o = {"id": s["id"], "t": str(s.get("t", ""))[:150], "a": str(s.get("a", ""))[:80], "d": int(s.get("d") or 0)}
    if _COVER_OK.match(str(s.get("c", ""))) or _SAAVN_COVER.match(str(s.get("c", ""))):
        o["c"] = s["c"]
    for k in ("ar", "al"):  # artist / album page ids, so "Go to artist / album" keeps working from the library
        if _BROWSE.match(str(s.get(k, ""))):
            o[k] = s[k]
    resolver.remember(o["id"], o["t"], o["a"], o["d"])
    return o


def favs(uid):  # same collection the bot's /fav uses -> stays in sync
    rows = [{"id": f["_id"].split(":", 1)[1], "t": f.get("title", ""), "a": f.get("artist", ""),
             "d": f.get("duration_seconds", 0)} for f in col("favorites").find({"user_id": uid}).sort("added", -1)]
    rows = [r for r in rows if VID.match(r["id"])]
    for r in rows:
        resolver.remember(r["id"], r["t"], r["a"], r["d"])
    return rows


# ── helpers ──────────────────────────────────────────────────────────────────
_JUNK = re.compile(r"\s*[\(\[][^\)\]]*(official|video|audio|lyric|visuali[sz]er|\bhd\b|4k|\bmv\b|full song)[^\)\]]*[\)\]]|\s*\|.*$", re.I)


def norm(r):
    try:
        from ShizuMusic.utils import melody
        sv = melody.id_from_url(r["url"])
    except Exception:  # noqa: BLE001
        sv = None
    if sv:                                     # a track from the music API: "Title - Artist", real artist field
        art = (r.get("channel") or "").strip()
        title = " ".join(str(r["title"]).split())
        if art and title.lower().endswith(" - " + art.lower()):
            title = title[: -(3 + len(art))].strip()
        resolver.remember(sv, title, art, r["duration_seconds"])
        o = {"id": sv, "t": title, "a": art, "d": r["duration_seconds"]}
        if _SAAVN_COVER.match(str(r.get("thumbnail") or "")):
            o["c"] = r["thumbnail"]
        return o
    vid = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", r["url"])
    if not vid:
        return None
    title = _JUNK.sub("", r["title"]).strip()
    art = re.sub(r"(?i)\s*-\s*topic$|vevo$|\s*official$", "", r.get("channel") or "").strip()
    if " - " in title:
        left, right = title.split(" - ", 1)
        if len(left) < 40:
            art, title = left.strip(), right.strip()
    resolver.remember(vid.group(1), title, art, r["duration_seconds"])
    return {"id": vid.group(1), "t": title, "a": art, "d": r["duration_seconds"]}


def search(q):
    from ShizuMusic.utils.youtube import search_yt_many
    return [s for s in map(norm, run(search_yt_many(q, 10))) if s]


# ── routes ───────────────────────────────────────────────────────────────────
STATIC = os.path.join(os.path.dirname(__file__), "static")


@bp.get("/app")
def page():
    """index.html with a cache-busting version, so a new deploy is always picked up straight away."""
    v = int(max(os.path.getmtime(os.path.join(STATIC, f)) for f in ("index.html", "app.css", "app.js")))
    html = open(os.path.join(STATIC, "index.html"), encoding="utf-8").read().replace("__V__", str(v))
    return Response(html, mimetype="text/html", headers={"Cache-Control": "no-store"})


@bp.get("/app/s/<path:f>")
def static_file(f):
    return send_from_directory(STATIC, f, max_age=0)


@bp.get("/api/me")
def me():
    u = check_init(request.headers.get("X-Init", ""))
    if not u and os.getenv("MINIAPP_DEV") == "1":
        u = {"id": 1, "first_name": "Dev"}
    if not u:
        return jsonify(error="auth"), 401
    exp = int(time.time()) + 43200
    return jsonify(token=f"{u['id']}.{exp}.{sign(u['id'], exp)}", name=u.get("first_name", ""),
                   username=u.get("username", ""), photo=u.get("photo_url", ""))


def _primary(a):
    return re.split(r"\s*(?:,|&| feat\.?| ft\.?| x )\s*", (a or "").strip(), 1, flags=re.I)[0].strip()


@bp.get("/api/lib")
@auth
def lib(uid):
    d = udoc(uid)
    arts = {}
    plays = [p for p in d["plays"].values() if isinstance(p, dict) and isinstance(p.get("s"), dict) and p["s"].get("id")]
    for p in plays:
        s, n = p["s"], p.get("n", 1)
        name = _primary(s.get("a"))
        if not name:  # songs saved before artists were stored: counted in totals, never shown as "Unknown"
            continue
        e = arts.setdefault(s.get("ar") or name.lower(), {"name": name, "n": 0, "id": s["id"], "c": s.get("c", ""), "ar": s.get("ar", ""), "_b": 0})
        e["n"] += n
        if n > e["_b"]:
            e.update(_b=n, id=s["id"], c=s.get("c", ""))
    top = sorted(plays, key=lambda p: -p.get("n", 1))[:50]
    days = dict(sorted(d["days"].items())[-120:])
    return jsonify(recent=d["recent"], favs=favs(uid), playlists=d["playlists"], secs=d["secs"], settings=d["settings"],
                   saved=d["saved"], days=days, since=d.get("first") or 0,
                   artists=[{k: v for k, v in a.items() if k != "_b"} for a in sorted(arts.values(), key=lambda a: -a["n"])[:30]],
                   top=[dict(p["s"], n=p.get("n", 1)) for p in top], plays=sum(p.get("n", 1) for p in plays), u=d.get("u", 0))


@bp.get("/api/search")
@auth
def search_route(uid):
    q = request.args.get("q", "").strip()[:100]
    if not q:
        return jsonify(items=[])
    try:
        return jsonify(items=cached("s:" + q.lower(), 900, lambda: search(q)))
    except Exception as e:
        log.warning(f"[miniapp] search failed: {e}")
        return jsonify(items=[], error="search failed"), 502


@bp.post("/api/played")
@auth
def played(uid):
    j = request.get_json(silent=True) or {}
    d = udoc(uid)
    secs = max(0, min(int(j.get("secs") or 0), 3600))
    d["secs"] += secs
    d.setdefault("first", int(time.time()))
    if secs:
        day = j.get("day") if re.match(r"^\d{4}-\d{2}-\d{2}$", str(j.get("day", ""))) else time.strftime("%Y-%m-%d", time.gmtime())
        d["days"][day] = d["days"].get(day, 0) + secs
        if len(d["days"]) > 150:
            for k in sorted(d["days"])[:-120]:
                d["days"].pop(k)
    if j.get("song"):
        s = clean_song(j["song"])
        d["recent"] = ([s] + [x for x in d["recent"] if x["id"] != s["id"]])[:60]
        p = d["plays"].setdefault(s["id"], {"s": s, "n": 0})
        p["n"] += 1
        if len(d["plays"]) > 800:
            for k in sorted(d["plays"], key=lambda k: d["plays"][k]["n"])[:100]:
                d["plays"].pop(k)
    usave(d)
    return jsonify(ok=True)


@bp.post("/api/fav")
@auth
def fav(uid):
    s = clean_song((request.get_json(silent=True) or {}).get("song"))
    c, _id = col("favorites"), f"{uid}:{s['id']}"
    if c.find_one({"_id": _id}):
        c.delete_one({"_id": _id})
        return jsonify(fav=False)
    c.insert_one({"_id": _id, "user_id": uid, "url": f"https://www.youtube.com/watch?v={s['id']}", "title": s["t"],
                  "artist": s["a"], "duration": f"{s['d'] // 60}:{s['d'] % 60:02d}", "duration_seconds": s["d"],
                  "thumbnail": "", "added": time.time()})
    return jsonify(fav=True)


@bp.post("/api/pl")
@auth
def playlists(uid):
    j = request.get_json(silent=True) or {}
    d, op = udoc(uid), j.get("op")
    pl = next((p for p in d["playlists"] if p["id"] == j.get("id")), None)
    songs = [clean_song(x) for x in (j.get("songs") or [])[:100]]
    if j.get("song"):
        songs.append(clean_song(j["song"]))
    if op == "new":
        if len(d["playlists"]) >= 100:
            abort(400, "too many playlists")
        pl = {"id": uuid.uuid4().hex[:8], "name": (j.get("name") or "New Playlist")[:50], "tracks": []}
        d["playlists"].append(pl)
    elif pl is None:
        abort(404)
    if op in ("new", "add", "addmany"):
        have = {t["id"] for t in pl["tracks"]}
        for s in songs:
            if s["id"] not in have and len(pl["tracks"]) < 500:
                pl["tracks"].append(s)
                have.add(s["id"])
    elif op == "rm":
        pl["tracks"] = [t for t in pl["tracks"] if t["id"] != j.get("vid")]
    elif op == "order":  # full re-order: ids in the new order
        ids = [str(x) for x in (j.get("ids") or [])]
        by = {t["id"]: t for t in pl["tracks"]}
        pl["tracks"] = [by[i] for i in ids if i in by] + [t for t in pl["tracks"] if t["id"] not in set(ids)]
    elif op == "rename":
        pl["name"] = (j.get("name") or pl["name"])[:50]
    elif op == "del":
        d["playlists"].remove(pl)
    usave(d)
    return jsonify(playlists=d["playlists"])


@bp.post("/api/settings")
@auth
def settings(uid):
    j = request.get_json(silent=True) or {}
    d, st = udoc(uid), {}
    if re.match(r"^#[0-9a-fA-F]{6}$", str(j.get("accent", ""))):
        st["accent"] = j["accent"]
    if j.get("theme") in ("auto", "dark", "light"):
        st["theme"] = j["theme"]
    if "autoplay" in j:
        st["autoplay"] = bool(j["autoplay"])
    try:
        if "speed" in j:
            st["speed"] = max(0.5, min(float(j["speed"]), 2.0))
    except (TypeError, ValueError):
        pass
    d["settings"].update(st)
    usave(d)
    return jsonify(settings=d["settings"])


@bp.post("/api/clear")
@auth
def clear(uid):
    what, d = (request.get_json(silent=True) or {}).get("what"), None
    d = udoc(uid)
    if what in ("recent", "all"):
        d["recent"] = []
    if what in ("plays", "all"):
        d["plays"], d["secs"] = {}, 0
    usave(d)
    return jsonify(ok=True)


@bp.get("/api/cfg")
def cfg():
    return jsonify(name=getattr(config, "BOT_NAME", "") or "Nitya Tunes", link=getattr(config, "BOT_LINK", "") or "")


@bp.get("/api/suggest")
@auth
def suggest(uid):
    q = request.args.get("q", "").strip()[:60]
    if len(q) < 2:
        return jsonify(items=[])

    got = cat.suggest(q) if cat.available() else []
    if got:
        return jsonify(items=got)

    def fetch():
        r = requests.get("https://suggestqueries.google.com/complete/search", timeout=4,
                         params={"client": "firefox", "ds": "yt", "q": q}).json()
        return [x for x in r[1][:8] if isinstance(x, str)]

    try:
        return jsonify(items=cached("g:" + q.lower(), 3600, fetch))
    except Exception:
        return jsonify(items=[])


def cached_path(vid):
    for e in ("mp3", "m4a", "webm", "opus"):
        p = os.path.abspath(os.path.join(config.DOWNLOAD_DIR, f"{vid}.{e}"))
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return p


def shruti_ok():
    key = (getattr(config, "SHRUTI_API_KEY", "") or "").strip()
    return bool(key) and "PASTE" not in key.upper()


# ── downloader: ONE background download per song, streamed to the player while it grows ──────────────
# Seeking works during the download: a Range request for a part that is not downloaded yet simply waits for it.
_dl_lock, _dls = threading.Lock(), {}


class Dl:
    def __init__(self, vid):
        self.vid = vid
        self.final = os.path.abspath(os.path.join(config.DOWNLOAD_DIR, vid + ".mp3"))
        self.part = self.final + ".part"
        self.total, self.ct, self.written = None, "audio/mpeg", 0
        self.done, self.err, self.ready = False, None, threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        r = None
        try:
            os.makedirs(os.path.dirname(self.final), exist_ok=True)
            r = requests.get(f"{config.SHRUTI_API_URL}/download", stream=True, timeout=(8, 30),
                             params={"url": self.vid, "type": "audio", "api_key": config.SHRUTI_API_KEY.strip()})
            ct = r.headers.get("content-type", "")
            if r.status_code != 200 or ct.startswith(("text/", "application/json")):
                raise RuntimeError(f"upstream {r.status_code}")
            if ct.startswith(("audio/", "video/")):
                self.ct = ct
            cl = r.headers.get("content-length", "")
            if cl.isdigit() and int(cl) > 0 and not r.headers.get("content-encoding"):
                self.total = int(cl)
            self.ready.set()
            with open(self.part, "wb") as f:
                for ch in r.iter_content(65536):
                    if ch:
                        f.write(ch)
                        f.flush()
                        self.written += len(ch)
            if self.written <= 0 or (self.total and self.written != self.total):
                raise RuntimeError("incomplete download")
            os.replace(self.part, self.final)
            self.done = True
        except Exception as e:
            self.err = str(e)[:120]
            log.warning(f"[miniapp] download {self.vid} failed: {e}")
            try:
                os.remove(self.part)
            except OSError:
                pass
        finally:
            self.ready.set()
            if r is not None:
                r.close()
            with _dl_lock:
                if _dls.get(self.vid) is self:
                    del _dls[self.vid]


def ensure_dl(vid):
    with _dl_lock:
        d = _dls.get(vid)
        if d is None:
            d = _dls[vid] = Dl(vid)
        return d


def _tail(d, start, end):
    """Yield bytes [start, end] (end=None: until finished) of a file that may still be downloading."""
    f = None
    try:
        for _ in range(100):
            for p in (d.part, d.final):
                try:
                    f = open(p, "rb")
                    break
                except OSError:
                    pass
            if f:
                break
            time.sleep(0.05)
        if not f:
            return
        f.seek(start)
        pos, last = start, time.time()
        while end is None or pos <= end:
            avail = d.written
            if pos >= avail:
                if d.done or d.err or time.time() - last > 45:
                    return
                time.sleep(0.05)
                continue
            n = avail - pos if end is None else min(avail - pos, end - pos + 1)
            chunk = f.read(min(n, 65536))
            if not chunk:
                time.sleep(0.02)
                continue
            pos += len(chunk)
            last = time.time()
            yield chunk
    finally:
        if f:
            f.close()


def serve_dl(vid, d):
    """Stream a song that is being downloaded right now. None = not possible, use the yt-dlp fallback."""
    d.ready.wait(35)
    if d.err or not d.ready.is_set():
        return None
    p = cached_path(vid)
    if p:
        return send_file(p, conditional=True, max_age=3600)
    m = re.match(r"bytes=(\d*)-(\d*)", request.headers.get("Range", ""))
    base = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    if d.total:
        total = d.total
        if m and (m[1] or m[2]):
            start = max(0, total - int(m[2])) if not m[1] else int(m[1])
            end = total - 1 if (not m[1] or not m[2]) else int(m[2])
        else:
            start, end = 0, total - 1
        if start >= total:
            return Response(status=416, headers={"Content-Range": f"bytes */{total}"})
        end = min(end, total - 1)
        h = dict(base, **{"Accept-Ranges": "bytes", "Content-Length": str(end - start + 1)})
        if m:
            h["Content-Range"] = f"bytes {start}-{end}/{total}"
        return Response(_tail(d, start, end), status=206 if m else 200, mimetype=d.ct, headers=h)
    # size unknown: plain stream from the start; a seek request waits until the whole file is cached
    if m and m[1] and int(m[1]) > 0:
        for _ in range(1200):
            if d.done or d.err:
                break
            time.sleep(0.05)
        p = cached_path(vid)
        return send_file(p, conditional=True, max_age=3600) if p else (jsonify(error="preparing"), 503)
    return Response(_tail(d, 0, None), mimetype=d.ct, headers=dict(base, **{"Accept-Ranges": "none"}))


# ── music API playback (YouTube id -> the same song from your music API) ─────────────────────────
_ajobs = {}


def _meta_bulk_save(items):
    from pymongo import UpdateOne

    from ShizuMusic.utils.db import get_db
    db = get_db()
    if db is None:
        raise RuntimeError("database not connected")
    now = time.time()
    db["miniapp_meta"].bulk_write(
        [UpdateOne({"_id": vid}, {"$set": {"t": m["t"], "a": m["a"], "d": m["d"], "u": now}}, upsert=True)
         for vid, m in items], ordered=False)


def _match_bulk_save(items):
    from pymongo import DeleteOne, UpdateOne

    from ShizuMusic.utils.db import get_db
    db = get_db()
    if db is None:
        raise RuntimeError("database not connected")
    ops = [UpdateOne({"_id": vid}, {"$set": {"sv": sv, "u": time.time()}}, upsert=True) if sv else DeleteOne({"_id": vid})
           for vid, sv in items]
    db["miniapp_map"].bulk_write(ops, ordered=False)


def _match_load(vid):
    from ShizuMusic.utils.db import get_db
    db = get_db()
    d = db["miniapp_map"].find_one({"_id": vid}) if db is not None else None
    return d.get("sv") if d else None


def _meta_load(vid):
    from ShizuMusic.utils.db import get_db
    db = get_db()
    return db["miniapp_meta"].find_one({"_id": vid}) if db is not None else None


def _api_ready():
    try:
        from ShizuMusic.utils import melody
        return melody.available("a")
    except Exception:  # noqa: BLE001
        return False


def _api_only():
    try:
        from ShizuMusic.utils import melody
        return melody.mode() == "only" and melody.configured()
    except Exception:  # noqa: BLE001
        return False


_links = {}          # vid -> (signed stream url, expires)
_LINK_TTL = 4 * 3600

# Songs that could not be played.  The front end retries a failing song up to 10 times; without this every
# retry started a NEW search + match (1-3 paid API calls) — a few unplayable songs used up the day's credits.
_failed = {}         # vid -> (message, expires)


def _failure_ttl(e):
    code = getattr(e, "code", "")
    if isinstance(e, resolver.NoMatch):
        return 6 * 3600                      # this song is simply not in the music API
    if code in ("invalid_key", "missing_key", "key_disabled", "quota_exceeded"):
        return 120
    if code in ("network", "maintenance", "rate_limited", "upstream_blocked"):
        return 20
    return 90


def _remember_failure(vid, e):
    msg = _api_error_text(e)
    _failed[vid] = (msg, time.time() + _failure_ttl(e), 404 if isinstance(e, resolver.NoMatch) else 503)
    if len(_failed) > 5000:
        for k in sorted(_failed, key=lambda k: _failed[k][1])[:1500]:
            _failed.pop(k, None)
    return msg


def _active_failure(vid):
    hit = _failed.get(vid)
    if hit and hit[1] > time.time():
        return hit[0]
    _failed.pop(vid, None)
    return None


def _failure_status(vid):
    """404 = the song is not in the music API; 503 = a temporary problem (credits, key, network)."""
    hit = _failed.get(vid)
    return hit[2] if hit else 503


async def _api_link(vid):
    """Signed stream URL for this song from the music API (cached while the token is valid)."""
    hit = _links.get(vid)
    if hit and hit[1] > time.time():
        return hit[0]
    from ShizuMusic.utils import melody
    loop = asyncio.get_running_loop()
    if melody.is_saavn_id(vid):                      # a song found through the music API: play it directly
        url = (await melody.resolve(track_id=vid)).stream_url
    else:                                            # a YouTube-music song: find the same song in the API
        async def load_meta():
            m = await loop.run_in_executor(None, resolver.lookup, vid)
            return m or await loop.run_in_executor(None, resolver.oembed_meta, vid)

        saved = await loop.run_in_executor(None, resolver.lookup_match, vid)
        meta = None if saved else await load_meta()    # (a saved match needs no title unless it went stale)
        if saved or meta:
            url = await resolver.resolve_link(vid, meta, melody=melody, meta_loader=load_meta)
        else:                                        # never seen and no oEmbed: ask the API for the id itself
            url = (await melody.resolve(track_id=vid)).stream_url
    if len(_links) > 3000:
        for k in sorted(_links, key=lambda k: _links[k][1])[:1000]:
            _links.pop(k, None)
    _links[vid] = (url, time.time() + _LINK_TTL)
    return url


def start_link_job(vid):
    f = _ajobs.get(vid)
    if f is None or (f.done() and f.exception()):
        f = _ajobs[vid] = asyncio.run_coroutine_threadsafe(_api_link(vid), LOOP)
    return f


def _api_error_text(e):
    try:
        from ShizuMusic.utils import melody
        if isinstance(e, melody.MelodyError):
            return e.user_text
    except Exception:  # noqa: BLE001
        pass
    if isinstance(e, resolver.NoMatch):
        return "this song is not available in the music API"
    return str(e)[:150] or "could not prepare this song"


# fallback downloader (yt-dlp) - the bot's own resolve_stream
_jobs = {}


def start_job(vid):
    f = _jobs.get(vid)
    if f is None or (f.done() and f.exception()):
        from ShizuMusic.utils.youtube import resolve_stream
        f = _jobs[vid] = asyncio.run_coroutine_threadsafe(resolve_stream(vid), LOOP)
    return f


@bp.get("/api/prep/<vid>")
@auth
def prep(uid, vid):
    """Warm the cache for the next song."""
    if not VID.match(vid):
        abort(400)
    if not cached_path(vid):
        if _api_ready():
            if not _active_failure(vid):
                start_link_job(vid)
        elif shruti_ok():
            ensure_dl(vid)
        else:
            start_job(vid)
    return jsonify(ok=True)


@bp.get("/api/status/<vid>")
@auth
def status(uid, vid):
    """The player polls this while a song is still downloading, then swaps to the fully seekable file."""
    if not VID.match(vid):
        abort(400)
    if cached_path(vid):
        return jsonify(cached=True, progress=1)
    hit = _links.get(vid)
    if hit and hit[1] > time.time():
        return jsonify(cached=True, progress=1)      # the music API's own stream is seekable
    bad = _active_failure(vid)
    if bad and _api_only():
        return jsonify(cached=False, progress=None, failed=True, msg=bad)   # the player skips instead of retrying
    d = _dls.get(vid)
    return jsonify(cached=False, progress=(d.written / d.total) if d and d.total else None)


@bp.get("/api/audio/<vid>")
@auth
def audio(uid, vid):
    if not VID.match(vid):
        abort(400)
    p = cached_path(vid)
    if p:  # cached -> full Range support (seeking)
        return send_file(p, conditional=True, max_age=3600)
    bad = _active_failure(vid)
    if bad and _api_only():            # already failed a moment ago: answer instantly, spend nothing
        return jsonify(error=bad, failed=True), _failure_status(vid)
    if _api_only() and not _api_ready():   # API paused (credits / key / maintenance): say so, do not try yt-dlp
        try:
            from ShizuMusic.utils import melody
            why = melody._S.reason or "paused"
        except Exception:  # noqa: BLE001
            why = "paused"
        _failed[vid] = (f"music API is paused ({why})", time.time() + 15, 503)
        return jsonify(error=f"music API is paused ({why})", failed=True), 503
    if _api_ready() and not bad:  # your music API first: the browser plays the API's own stream
        f = start_link_job(vid)
        try:
            url = f.result(25)
            resp = redirect(url, code=302)
            resp.headers["Cache-Control"] = "private, max-age=300"
            return resp
        except concurrent.futures.TimeoutError:
            return jsonify(error="preparing"), 503
        except Exception as e:  # noqa: BLE001
            _ajobs.pop(vid, None)
            msg = _remember_failure(vid, e)
            log.warning(f"[miniapp] music API could not provide {vid}: {msg} ({type(e).__name__}: {e})")
            if _api_only():
                return jsonify(error=msg, failed=True), _failure_status(vid)
    if shruti_ok() and request.args.get("live") != "0":
        resp = serve_dl(vid, ensure_dl(vid))
        if resp is not None:
            return resp
    # fallback (yt-dlp): finish the download, then serve it. 503 = "still preparing", the app retries.
    f = start_job(vid)
    try:
        p = os.path.abspath(f.result(25))
    except concurrent.futures.TimeoutError:
        return jsonify(error="preparing"), 503
    except Exception as e:
        _jobs.pop(vid, None)
        return jsonify(error=str(e)[:150]), 502
    if not os.path.exists(p):
        _jobs.pop(vid, None)
        abort(404)
    return send_file(p, conditional=True, max_age=3600)


@bp.get("/api/diag")
def diag():
    """Open <your-url>/api/diag in a browser to see what is working."""
    try:
        from ShizuMusic.utils.db import get_db
        db = get_db() is not None
    except Exception:
        db = False
    try:
        import PIL  # noqa: F401
        pil = True
    except Exception:
        pil = False
    try:
        from ShizuMusic.utils import melody
        api = {"configured": melody.configured(), "available": melody.available("a"),
               "mode": melody.mode(), "status": melody.status_lines()}
    except Exception:  # noqa: BLE001
        api = None
    return jsonify(database=db, shruti_key=bool((getattr(config, "SHRUTI_API_KEY", "") or "").strip()),
                   pillow=pil, loop=LOOP is not None, cwd=os.getcwd(), downloading=len(_dls), music_api=api)


@bp.get("/api/cover/<vid>")
def cover(vid):
    if not VID.match(vid):
        abort(400)
    path = os.path.abspath(os.path.join(config.DOWNLOAD_DIR, "covers", vid + ".jpg"))
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        raw = None
        for n in ("hq720", "hqdefault"):
            try:
                r = requests.get(f"https://i.ytimg.com/vi/{vid}/{n}.jpg", timeout=8)
            except requests.RequestException:
                continue
            if r.ok:
                raw = r.content
                break
        if raw is None:
            abort(404)
        try:  # centre-crop to a square album-art look
            from PIL import Image
            im = Image.open(BytesIO(raw)).convert("RGB")
            w, h = im.size
            if abs(h / w - 0.75) < 0.02:  # 4:3 image with black bars
                im, h = im.crop((0, h // 8, w, h - h // 8)), h - h // 4
            s = min(im.size)
            l, t = (im.size[0] - s) // 2, (im.size[1] - s) // 2
            im.crop((l, t, l + s, t + s)).resize((500, 500)).save(path, "JPEG", quality=85)
        except Exception:
            open(path, "wb").write(raw)
    return send_file(path, mimetype="image/jpeg", max_age=604800)


@bp.get("/api/lyrics")
@auth
def lyrics(uid):
    t, a = request.args.get("t", "")[:150], request.args.get("a", "")[:80]
    dur = int(request.args.get("d") or 0)
    t2 = re.sub(r"[\(\[].*?[\)\]]", "", t).strip() or t
    a1 = _primary(a)

    def parse(x):
        lines = [(int(m[1]) * 60 + float(m[2]), m[3].strip()) for m in re.finditer(r"\[(\d+):(\d+\.?\d*)\](.*)", x.get("syncedLyrics") or "")]
        return {"synced": lines, "plain": x.get("plainLyrics") or ""}

    def fetch():
        try:  # exact match (title + artist + length) is far more accurate than a text search
            r = requests.get("https://lrclib.net/api/get", timeout=8, params=dict({"track_name": t2, "artist_name": a1}, **({"duration": dur} if dur else {})))
            if r.ok and (r.json().get("syncedLyrics") or r.json().get("plainLyrics")):
                return parse(r.json())
        except Exception:
            pass
        best = None
        for params in ({"track_name": t2, "artist_name": a1}, {"q": f"{a1} {t2}".strip()}):
            try:
                res = requests.get("https://lrclib.net/api/search", params=params, timeout=8).json() or []
            except Exception:
                continue
            for x in res:
                if not x.get("syncedLyrics"):
                    continue
                if not dur or abs((x.get("duration") or 0) - dur) <= 10:
                    return parse(x)
                best = best or x
            if best:
                return parse(best)
            if res and not best:
                best = None
                plain = res[0].get("plainLyrics") or ""
                if plain:
                    return {"synced": [], "plain": plain}
        return {"synced": [], "plain": ""}

    try:
        return jsonify(cached(f"l:{a}|{t}|{dur // 5}", 86400, fetch))
    except Exception:
        return jsonify(synced=[], plain="")


# ══ discovery: charts, new releases, categories, albums, artists, radio, mixes ════════════════════════════════
@bp.get("/api/home")
@auth
def home(uid):
    return jsonify(shelves=cat.home_config(), cats=cat.cats_public(), region=cat.REGION_NAME, ytm=cat.available(), pulse=cat.pulse())


@bp.get("/api/shelf/<sid>")
@auth
def shelf(uid, sid):
    r = cat.shelf(sid, force=request.args.get("f") == "1")
    if r is None:
        abort(404)
    return jsonify(r)


@bp.get("/api/cat/<cid>")
@auth
def category(uid, cid):
    r = cat.category(cid)
    if r is None:
        abort(404)
    return jsonify(r)


@bp.get("/api/b/<kind>/<bid>")
@auth
def browse(uid, kind, bid):
    fn = {"pl": cat.playlist, "al": cat.album, "ar": cat.artist}.get(kind)
    if not fn or not cat.BID.match(bid):
        abort(400)
    r = cat.swr(f"b:{kind}:{bid}", 900, lambda: fn(bid))
    if not r:
        abort(502, "could not load this page")
    return jsonify(r)


@bp.get("/api/search2")
@auth
def search2(uid):
    q = request.args.get("q", "").strip()[:100]
    if not q:
        return jsonify(songs=[], albums=[], artists=[], playlists=[], top=None)
    try:
        return jsonify(cat.search_all(q))
    except Exception as e:
        log.warning(f"[miniapp] search2 failed: {e}")
        return jsonify(error="search failed", songs=[], albums=[], artists=[], playlists=[], top=None), 502


@bp.get("/api/radio")
@auth
def radio(uid):
    vid = request.args.get("vid", "")
    if not VID.match(vid):
        abort(400)
    ex = [x for x in request.args.get("ex", "").split(",") if VID.match(x)][:150]
    seed = {"t": request.args.get("t", "")[:150], "a": request.args.get("a", "")[:80]}
    n = max(5, min(int(request.args.get("n") or 25), 50))
    return jsonify(items=cat.radio(vid, ex, n, seed))


@bp.get("/api/mixes")
@auth
def mixes(uid):
    d = udoc(uid)
    plays = [p for p in d["plays"].values() if isinstance(p, dict) and isinstance(p.get("s"), dict) and p["s"].get("id")]
    seeds, used = [], set()
    if d["recent"]:
        s = d["recent"][0]
        seeds.append((s["id"], "More like " + s["t"][:30]))
        used.add(_primary(s.get("a")).lower())
    for p in sorted(plays, key=lambda p: -p.get("n", 1)):
        nm = _primary(p["s"].get("a"))
        if nm and nm.lower() not in used:
            used.add(nm.lower())
            seeds.append((p["s"]["id"], nm + " Mix"))
        if len(seeds) >= 4:
            break
    return jsonify(items=cat.mixes(seeds) if seeds else [])


@bp.get("/api/pulse")
@auth
def pulse(uid):
    out = cat.pulse()
    try:
        out["lib"] = [udoc(uid).get("u", 0), col("favorites").count_documents({"user_id": uid})]
    except Exception:
        pass
    return jsonify(out)


@bp.get("/api/artist_find")
@auth
def artist_find(uid):
    n = request.args.get("name", "").strip()[:80]
    return jsonify(items=cat.find_artist(n) if n else [])


@bp.post("/api/save")
@auth
def save(uid):
    j = request.get_json(silent=True) or {}
    k, i = j.get("k"), str(j.get("id", ""))
    if k not in ("pl", "al", "ar") or not cat.BID.match(i):
        abort(400)
    d = udoc(uid)
    ex = next((x for x in d["saved"] if x["k"] == k and x["id"] == i), None)
    if ex:
        d["saved"].remove(ex)
        on = False
    else:
        if len(d["saved"]) >= 300:
            abort(400, "your library is full")
        c = str(j.get("c", ""))
        d["saved"].insert(0, {"k": k, "id": i, "t": str(j.get("t", ""))[:100], "s": str(j.get("s", ""))[:70],
                              "c": c if cat._OK_HOSTS.match(c) else "", "at": int(time.time())})
        on = True
    usave(d)
    return jsonify(on=on, saved=d["saved"])


_IMG_OK = re.compile(r"^https://([\w-]+\.saavncdn\.com|lh[3-6]\.googleusercontent\.com|yt3\.ggpht\.com|yt3\.googleusercontent\.com|i\.ytimg\.com)/[\w\-./%]{3,400}$")


@bp.get("/api/img")
def img():
    """Same-origin tiny thumbnails (the app reads their colours to tint the player)."""
    u = request.args.get("u", "")
    n = max(32, min(int(request.args.get("s") or 64), 256))
    if not _IMG_OK.match(u):
        abort(400)
    src = u if ("ytimg.com" in u or "saavncdn.com" in u) else f"{u}=w{n}-h{n}-l90-rj"

    def fetch():
        r = requests.get(src, timeout=8)
        r.raise_for_status()
        return r.content
    try:
        data = cached("img:" + src, 86400, fetch)
    except Exception:
        abort(404)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "public, max-age=604800"})
