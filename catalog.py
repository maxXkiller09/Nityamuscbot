"""Music catalog for the Mini App.

Everything the Home / Search / detail pages show comes from here, and none of it is based on the bot's own play counts:
real charts, new releases, editorial playlists, albums, artists and "radio" (similar songs) from YouTube Music.

* Results are cached stale-while-revalidate: a request is always answered instantly from cache while a background
  thread quietly refreshes anything that is getting old, and a background refresher keeps the Home shelves fresh.
* `pulse()` gives the app a tiny "what changed" map so it can update shelves live without reloading.
* If `ytmusicapi` is missing or YouTube Music is unreachable, song lists fall back to the bot's own YouTube search
  (set via `LEGACY_SEARCH`) so the app keeps working, just with fewer shelves.
"""
import hashlib
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)

REGION = (os.getenv("MUSIC_REGION", "IN") or "IN").upper()[:2]
LANG = os.getenv("MUSIC_LANG", "en") or "en"
YEAR = time.gmtime().tm_year
VID = re.compile(r"^[\w-]{11}$")
BID = re.compile(r"^[\w-]{5,80}$")
LEGACY_SEARCH = None  # set by miniapp.setup(): fn(query) -> [{"id","t","a","d"}]

REGION_NAMES = {"IN": "India", "US": "United States", "GB": "United Kingdom", "AE": "UAE", "PK": "Pakistan",
                "BD": "Bangladesh", "NP": "Nepal", "LK": "Sri Lanka", "CA": "Canada", "AU": "Australia",
                "ID": "Indonesia", "BR": "Brazil", "DE": "Germany", "FR": "France", "JP": "Japan", "KR": "South Korea"}
REGION_NAME = REGION_NAMES.get(REGION, REGION)

_pool = ThreadPoolExecutor(10, thread_name_prefix="catalog")


# ── YouTube Music client ─────────────────────────────────────────────────────
_yt, _yt_lock = None, threading.Lock()


def available():
    try:
        import ytmusicapi  # noqa: F401
        return True
    except Exception:
        return False


def yt():
    global _yt
    if _yt is None:
        with _yt_lock:
            if _yt is None:
                from ytmusicapi import YTMusic
                try:
                    _yt = YTMusic(language=LANG, location=REGION)
                except Exception:
                    _yt = YTMusic()
    return _yt


def _safe(fn, *a, default=None, **k):
    try:
        return fn(*a, **k)
    except Exception as e:
        log.warning(f"[catalog] {getattr(fn, '__name__', 'call')} failed: {str(e)[:160]}")
        return default


# ── cache: stale-while-revalidate + change tracking ──────────────────────────
_C, _H, _busy, _lock = {}, {}, set(), threading.Lock()


def _hash(v):
    try:
        ids = []

        def walk(x):
            if isinstance(x, dict):
                if "id" in x:
                    ids.append(str(x["id"]))
                for y in x.values():
                    if isinstance(y, (dict, list)):
                        walk(y)
            elif isinstance(x, list):
                for y in x:
                    walk(y)
        walk(v)
        return hashlib.md5("|".join(ids).encode()).hexdigest()[:10]
    except Exception:
        return ""


def _empty(v):
    if not v:
        return True
    if isinstance(v, dict):
        for k in ("items", "sections", "tracks"):
            if k in v:
                return not v[k]
    return False


def _compute(key, fn):
    v = fn()
    if not _empty(v):
        if len(_C) > 600:
            for k in sorted(_C, key=lambda k: _C[k][0])[:150]:
                _C.pop(k, None)
        _C[key] = (time.time(), v)
        _H[key] = _hash(v)
    return v


def _bg(key, fn):
    with _lock:
        if key in _busy:
            return
        _busy.add(key)

    def run():
        try:
            _compute(key, fn)
        except Exception as e:
            log.warning(f"[catalog] refresh {key} failed: {e}")
        finally:
            with _lock:
                _busy.discard(key)
    _pool.submit(run)


def swr(key, ttl, fn, hard=12 * 3600):
    now, e = time.time(), _C.get(key)
    if e and now - e[0] < ttl:
        return e[1]
    if e and now - e[0] < hard:
        _bg(key, fn)  # answer instantly with the cached copy, refresh quietly
        return e[1]
    return _compute(key, fn)


def pulse():
    """{shelf_id: hash} for every cached Home shelf - the app compares it with what it shows and refreshes the diff."""
    out = {k[2:]: h for k, h in _H.items() if k.startswith("h:")}
    return {"v": hashlib.md5(json.dumps(out, sort_keys=True).encode()).hexdigest()[:8], "shelves": out, "t": int(time.time())}


# ── normalisers ──────────────────────────────────────────────────────────────
_OK_HOSTS = re.compile(r"^https://(lh[3-6]\.googleusercontent\.com|yt3\.ggpht\.com|yt3\.googleusercontent\.com|i\.ytimg\.com)/")
_JUNK = re.compile(r"\s*[\(\[][^\)\]]*(official|video|audio|lyric|visuali[sz]er|\bhd\b|4k|\bmv\b|full song)[^\)\]]*[\)\]]|\s*\|.*$", re.I)
_VIEWS = re.compile(r"^\d[\d.,]*\s*[KMB]?\s*(views|plays|listeners|subscribers)?$", re.I)


def cover(th, song=False):
    """Biggest thumbnail -> base url (no size suffix). The app appends =w{n}-h{n} itself."""
    if isinstance(th, dict):
        th = [th]
    best = None
    for t in th or []:
        if isinstance(t, dict) and t.get("url") and (best is None or (t.get("width") or 0) >= (best.get("width") or 0)):
            best = t
    u = str((best or {}).get("url") or "")
    if not _OK_HOSTS.match(u):
        return ""
    if "ytimg.com" in u:
        return "" if song else u.split("?")[0]  # a song's own video thumbnail is rebuilt from its id by the app
    return u.split("=")[0]


def _dur(x):
    if isinstance(x, (int, float)):
        return int(x)
    try:
        p = [int(i) for i in str(x).strip().split(":")]
        return sum(v * 60 ** i for i, v in enumerate(reversed(p)))
    except Exception:
        return 0


def _artists(x):
    if not x:
        return "", ""
    if isinstance(x, str):
        return x, ""
    if isinstance(x, dict):
        x = [x]
    names = [a.get("name") for a in x if isinstance(a, dict) and a.get("name") and not _VIEWS.match(str(a["name"]))]
    ids = [a.get("id") for a in x if isinstance(a, dict) and a.get("id")]
    return ", ".join(names), (ids[0] if ids else "")


def song(t, fc="", fa="", fal=""):
    if not isinstance(t, dict):
        return None
    vid = t.get("videoId")
    if not vid or not VID.match(str(vid)) or t.get("isAvailable") is False:
        return None
    title = str(t.get("title") or "").strip()
    if not title:
        return None
    if "ATV" not in str(t.get("videoType") or "ATV"):  # music videos: strip "(Official Video)" etc.
        title = _JUNK.sub("", title).strip() or title
    a, aid = _artists(t.get("artists") or t.get("artist") or t.get("author"))
    a = a or fa
    al = t.get("album")
    o = {"id": vid, "t": title[:150], "a": a[:80], "d": int(t.get("duration_seconds") or _dur(t.get("duration") or t.get("length")) or 0),
         "c": cover(t.get("thumbnails") or t.get("thumbnail"), True) or fc,
         "ar": aid or "", "al": (al.get("id") if isinstance(al, dict) else "") or fal}
    try:  # lets the mini app find this song in the music API at play time
        from . import resolver
        resolver.remember(o["id"], o["t"], o.get("a", ""), o.get("d", 0))
    except Exception:  # noqa: BLE001
        pass
    return {k: v for k, v in o.items() if v}


def _kind_of(bid, rt=""):
    if rt == "artist" or bid.startswith("UC"):
        return "ar"
    if rt in ("album", "single", "ep") or bid.startswith("MPRE"):
        return "al"
    return "pl"


def coll(t, kind=None):
    if not isinstance(t, dict):
        return None
    bid = str(t.get("browseId") or t.get("playlistId") or "")
    if not bid:
        return None
    k = kind or _kind_of(bid, t.get("resultType") or str(t.get("type") or "").lower())
    if k == "pl" and bid.startswith("VL"):
        bid = bid[2:]
    if not BID.match(bid):
        return None
    title = str(t.get("title") or t.get("artist") or t.get("name") or "").strip()
    if not title:
        return None
    if k == "ar":
        sub = str(t.get("subscribers") or "")
        sub = (sub + " subscribers") if sub and "subscriber" not in sub else sub
    elif k == "al":
        a, _ = _artists(t.get("artists"))
        sub = " · ".join(x for x in [a, str(t.get("type") or ""), str(t.get("year") or "")] if x)
    else:
        sub = str(t.get("author") or t.get("description") or t.get("itemCount") or "")
        if isinstance(t.get("author"), (dict, list)):
            sub = _artists(t["author"])[0]
        sub = sub[:60]
    o = {"k": k, "id": bid, "t": title[:100], "s": sub[:70], "c": cover(t.get("thumbnails"))}
    return {a: b for a, b in o.items() if b}


def uniq(items, key="id"):
    seen, out = set(), []
    for i in items:
        if i and i.get(key) not in seen:
            seen.add(i[key])
            out.append(i)
    return out


# ── low level fetchers ───────────────────────────────────────────────────────
def s_songs(q, n=40):
    if available():
        r = _safe(lambda: yt().search(q, filter="songs", limit=n, ignore_spelling=True), default=None)
        if r is not None:
            out = uniq([song(x) for x in r])
            if out:
                return out
    if LEGACY_SEARCH:
        return _safe(LEGACY_SEARCH, q, default=[]) or []
    return []


def s_colls(q, flt, n=24, kind=None):
    if not available():
        return []
    r = _safe(lambda: yt().search(q, filter=flt, limit=n, ignore_spelling=True), default=[]) or []
    return uniq([coll(x, kind) for x in r])


def playlist(pid, limit=200):
    d = _safe(lambda: yt().get_playlist(pid, limit=limit), default=None)
    if not d:
        return None
    fc = cover(d.get("thumbnails"))
    items = uniq([song(t, fc=fc) for t in d.get("tracks") or []])
    a = d.get("author")
    return {"k": "pl", "id": pid, "t": str(d.get("title") or "Playlist")[:100], "s": (_artists(a)[0] if a else "")[:60] or "Playlist",
            "c": fc, "ds": str(d.get("description") or "")[:400], "n": d.get("trackCount") or len(items), "items": items}


def album(bid):
    d = _safe(lambda: yt().get_album(bid), default=None)
    if not d:
        return None
    fc = cover(d.get("thumbnails"))
    aname, aid = _artists(d.get("artists"))
    items = uniq([song(t, fc=fc, fa=aname, fal=bid) for t in d.get("tracks") or []])
    for s in items:
        if aid and "ar" not in s:
            s["ar"] = aid
    return {"k": "al", "id": bid, "t": str(d.get("title") or "Album")[:100], "s": " · ".join(x for x in [aname, str(d.get("type") or ""), str(d.get("year") or "")] if x),
            "c": fc, "ar": aid, "an": aname, "ds": str(d.get("description") or "")[:400], "n": len(items), "dur": d.get("duration") or "", "items": items}


def artist(cid):
    d = _safe(lambda: yt().get_artist(cid), default=None)
    if not d:
        return None
    name = str(d.get("name") or "Artist")
    top = [song(t, fa=name) for t in ((d.get("songs") or {}).get("results") or [])]
    sb = (d.get("songs") or {}).get("browseId")
    if sb:  # the full "Songs" list, not just the first 5
        full = _safe(lambda: yt().get_playlist(sb, limit=60), default=None)
        if full and full.get("tracks"):
            top = [song(t, fa=name) for t in full["tracks"]]
    for s in top:
        if s and "ar" not in s:
            s["ar"] = cid

    def sec(key, kind):
        return uniq([coll(x, kind) for x in ((d.get(key) or {}).get("results") or [])])
    vids = [song(t, fa=name) for t in ((d.get("videos") or {}).get("results") or [])]
    return {"k": "ar", "id": cid, "t": name[:100], "s": str(d.get("subscribers") or "") and f"{d.get('subscribers')} subscribers",
            "c": cover(d.get("thumbnails")), "ds": str(d.get("description") or "")[:900], "views": str(d.get("views") or ""),
            "items": uniq(top), "albums": sec("albums", "al"), "singles": sec("singles", "al"), "videos": uniq(vids),
            "related": sec("related", "ar"), "radio": d.get("radioId") or ""}


def find_artist(name):
    key = "fa:" + name.lower()

    def fn():
        r = s_colls(name, "artists", 3, "ar")
        return {"items": r[:1]}
    return (swr(key, 7 * 86400, fn) or {}).get("items", [])


# ── radio: "similar songs", the right way ────────────────────────────────────
_BAD = re.compile(r"\b(advert\w*|ad\b|promo\w*|trailer|teaser|reaction|interview|podcast|ringtone|status|shorts?|making of|behind the scenes|"
                  r"full movie|nonstop|non-stop|1 hour|10 hours?|loop|compilation|karaoke|tutorial|cover by|how to)\b", re.I)
_VARIANT = re.compile(r"\b(remix|slowed|reverb|sped up|8d|lofi|lo-fi|mashup|instrumental|acoustic|live|reprise|cover)\b", re.I)


def _key(s):
    t = re.sub(r"[\(\[][^\)\]]*[\)\]]", "", s.get("t", "")).lower()
    t = re.sub(r"[^\w\s]", "", t).strip()
    return t + "|" + (s.get("a", "").split(",")[0].strip().lower())


def good(s, seed_variant=False):
    d = s.get("d") or 0
    if d and (d < 60 or d > 900):  # too short = clip/ad, too long = mix/jukebox
        return False
    if _BAD.search(s.get("t", "")):
        return False
    if not seed_variant and _VARIANT.search(s.get("t", "")):
        return False
    return True


def radio(vid, exclude=(), n=30, seed=None):
    """Songs that actually go with `vid` (YouTube Music's own radio), without repeats, ads, clips, remix spam."""
    ex = set(exclude or ())
    ex.add(vid)
    skeys = {_key(seed)} if seed else set()
    variant = bool(seed and _VARIANT.search(seed.get("t", "")))

    def fn():
        d = _safe(lambda: yt().get_watch_playlist(videoId=vid, radio=True, limit=max(n * 2, 40)), default=None) if available() else None
        return {"items": uniq([song(t) for t in (d or {}).get("tracks") or []])}
    pool = (swr(f"r:{vid}", 1800, fn) or {}).get("items", [])
    out, keys = [], set(skeys)
    for s in pool:
        k = _key(s)
        if s["id"] in ex or k in keys or not good(s, variant):
            continue
        keys.add(k)
        out.append(s)
        if len(out) >= n:
            break
    if len(out) < 5 and seed and seed.get("a"):  # radio unavailable -> same artist's songs, still filtered
        for s in s_songs(seed["a"].split(",")[0], 30):
            k = _key(s)
            if s["id"] in ex or k in keys or not good(s, variant):
                continue
            keys.add(k)
            out.append(s)
            if len(out) >= n:
                break
    return out


def mixes(seeds):
    """seeds: [(video_id, label)] -> personal mixes (each a real radio of the seed song)."""
    key = "m:" + hashlib.md5(json.dumps(seeds).encode()).hexdigest()[:10]

    def fn():
        res = list(_pool.map(lambda s: (s, radio(s[0], n=40)), seeds))
        out = []
        for i, (s, items) in enumerate(res):
            if len(items) >= 8:
                out.append({"k": "mix", "id": f"mix{i + 1}", "t": s[1], "s": "Made for you", "items": items,
                            "c": next((x.get("c") for x in items if x.get("c")), ""), "cid": items[0]["id"]})
        return {"items": out}
    return (swr(key, 1800, fn) or {}).get("items", [])


# ── categories (Browse all) ──────────────────────────────────────────────────
# id, title, [color, color], playlist query, songs query, group
CATS = [
    ("bollywood", "Bollywood", "#e5383b #7a0f1b", "bollywood hits playlist", "latest bollywood songs", "India"),
    ("punjabi", "Punjabi", "#f77f00 #8a3d00", "punjabi hits playlist", "latest punjabi songs", "India"),
    ("haryanvi", "Haryanvi", "#fcbf49 #8a5a00", "haryanvi songs playlist", "haryanvi songs", "India"),
    ("tamil", "Tamil", "#2ec4b6 #0b5c55", "tamil hits playlist", "tamil hit songs", "India"),
    ("telugu", "Telugu", "#3a86ff #14388a", "telugu hits playlist", "telugu hit songs", "India"),
    ("malayalam", "Malayalam", "#06d6a0 #05604a", "malayalam hits playlist", "malayalam hit songs", "India"),
    ("kannada", "Kannada", "#ef476f #7a1530", "kannada hits playlist", "kannada hit songs", "India"),
    ("bengali", "Bengali", "#8338ec #3b1380", "bengali songs playlist", "bengali hit songs", "India"),
    ("marathi", "Marathi", "#ff6b6b #7c2222", "marathi songs playlist", "marathi hit songs", "India"),
    ("gujarati", "Gujarati", "#ffa94d #7a4300", "gujarati songs playlist", "gujarati hit songs", "India"),
    ("bhojpuri", "Bhojpuri", "#e63946 #6b1019", "bhojpuri hits playlist", "bhojpuri hit songs", "India"),
    ("devotional", "Devotional", "#e09f3e #6e4a10", "bhajan devotional playlist", "bhajan devotional songs", "India"),
    ("ghazal", "Ghazals & Sufi", "#6a4c93 #2e1f48", "ghazal sufi playlist", "ghazal sufi songs", "India"),
    ("indie_in", "Indian Indie", "#00b4d8 #034a63", "indian indie playlist", "indian indie songs", "India"),
    ("lofi_hi", "Hindi Lo-fi", "#4361ee #1a2a7a", "hindi lofi playlist", "hindi lofi songs", "India"),
    ("chill", "Chill", "#4cc9f0 #12607a", "chill vibes playlist", "chill songs", "Moods"),
    ("focus", "Focus", "#577590 #1f3340", "focus concentration playlist", "focus music", "Moods"),
    ("workout", "Workout", "#2b9348 #0f4020", "workout gym playlist", "workout songs", "Moods"),
    ("party", "Party", "#fb5607 #8a2a00", "party songs playlist", "party songs", "Moods"),
    ("romance", "Romance", "#d6336c #6b1034", "romantic songs playlist", "romantic songs", "Moods"),
    ("sad", "Sad", "#6c757d #2a3035", "sad songs playlist", "sad songs", "Moods"),
    ("sleep", "Sleep", "#3a506b #151f2b", "sleep relaxing playlist", "sleep music", "Moods"),
    ("commute", "Road Trip", "#f4a261 #7a4318", "road trip songs playlist", "road trip songs", "Moods"),
    ("gaming", "Gaming", "#9d4edd #3c1a63", "gaming music playlist", "gaming music", "Moods"),
    ("feelgood", "Feel Good", "#ffd60a #7a6500", "feel good songs playlist", "feel good songs", "Moods"),
    ("pop", "Pop", "#f72585 #7a0f40", "pop hits playlist", "pop hits", "Genres"),
    ("hiphop", "Hip-Hop", "#7209b7 #34045a", "hip hop hits playlist", "hip hop hits", "Genres"),
    ("rock", "Rock", "#c1121f #5a0910", "rock classics playlist", "rock hits", "Genres"),
    ("indie", "Indie", "#52b788 #1f5a40", "indie playlist", "indie songs", "Genres"),
    ("edm", "Dance & EDM", "#00f5d4 #05665a", "edm dance playlist", "edm dance hits", "Genres"),
    ("rnb", "R&B", "#b5179e #561047", "r&b playlist", "r&b hits", "Genres"),
    ("acoustic", "Acoustic", "#bc6c25 #5a3412", "acoustic playlist", "acoustic songs", "Genres"),
    ("jazz", "Jazz", "#e9c46a #6e5a24", "jazz playlist", "jazz classics", "Genres"),
    ("classical", "Classical", "#adb5bd #3d4247", "classical music playlist", "classical music", "Genres"),
    ("metal", "Metal", "#343a40 #0d0f10", "metal playlist", "metal songs", "Genres"),
    ("kpop", "K-Pop", "#ff70a6 #7a1f47", "kpop hits playlist", "kpop hits", "Genres"),
    ("latin", "Latin", "#ff9e00 #7a4b00", "latin hits playlist", "latin hits", "Genres"),
    ("arabic", "Arabic", "#2a9d8f #0e4a43", "arabic hits playlist", "arabic hits", "Genres"),
    ("s80", "80s", "#ff006e #6b0030", "80s hits playlist", "80s hits", "Decades"),
    ("s90", "90s", "#8ecae6 #25586e", "90s hits playlist", "90s bollywood hits", "Decades"),
    ("s00", "2000s", "#90be6d #3c5a28", "2000s hits playlist", "2000s hits", "Decades"),
    ("s10", "2010s", "#f9844a #7a3510", "2010s hits playlist", "2010s hits", "Decades"),
]
CAT = {c[0]: {"id": c[0], "t": c[1], "col": c[2].split(), "plq": c[3], "sq": c[4], "g": c[5]} for c in CATS}


def cats_public():
    return [{"id": c["id"], "t": c["t"], "col": c["col"], "g": c["g"]} for c in CAT.values()]


def category(cid):
    c = CAT.get(cid)
    if not c:
        return None

    def fn():
        jobs = {
            "feat": _pool.submit(s_colls, c["plq"], "featured_playlists", 24, "pl"),
            "comm": _pool.submit(s_colls, c["plq"], "community_playlists", 16, "pl"),
            "songs": _pool.submit(s_songs, c["sq"], 60),
            "alb": _pool.submit(s_colls, c["sq"].replace("songs", "albums"), "albums", 16, "al"),
            "art": _pool.submit(s_colls, c["t"] + " artists", "artists", 14, "ar"),
        }
        r = {k: (f.result() or []) for k, f in jobs.items()}
        secs = []
        pls = uniq(r["feat"] + r["comm"])
        if pls:
            secs.append({"t": "Playlists", "layout": "cards", "items": pls[:30]})
        if r["songs"]:
            secs.append({"t": "Top songs", "layout": "list", "items": r["songs"]})
        if r["alb"]:
            secs.append({"t": "Albums", "layout": "cards", "items": r["alb"]})
        if r["art"]:
            secs.append({"t": "Artists", "layout": "artists", "items": r["art"]})
        return {"id": cid, "t": c["t"], "col": c["col"], "sections": secs}
    return swr("c:" + cid, 1800, fn)


# ── Home shelves ─────────────────────────────────────────────────────────────
def _chart(country, kinds=("songs", "videos")):
    key = "ch:" + country

    def fn():
        d = _safe(lambda: yt().get_charts(country), default=None) if available() else None
        if not d:
            return None
        res = {"songs": [], "artists": [], "trend": []}
        for k in kinds:
            blk = d.get(k)
            if not blk:
                continue
            raw = blk.get("items") if isinstance(blk, dict) else blk
            items = uniq([song(x) for x in raw or []])
            pid = blk.get("playlist") if isinstance(blk, dict) else None
            if pid and len(items) < 50:  # the chart's own playlist has the full Top 100
                full = playlist(pid, 100)
                if full and len(full["items"]) > len(items):
                    items = full["items"]
            if items:
                res["songs"] = items
                break
        ab = d.get("artists")
        res["artists"] = uniq([coll(x, "ar") for x in ((ab.get("items") if isinstance(ab, dict) else ab) or [])])
        tb = d.get("trending")
        res["trend"] = uniq([song(x) for x in ((tb.get("items") if isinstance(tb, dict) else tb) or [])])
        return res if (res["songs"] or res["artists"]) else None
    return swr(key, 1800, fn) or {}


def _explore():
    def fn():
        f = getattr(yt(), "get_explore", None) if available() else None
        return _safe(f, default=None) if f else None
    return swr("explore", 1800, fn) or {}


def _items_of(blk):
    return (blk.get("items") if isinstance(blk, dict) else blk) or []


def sh_chart_in():
    return _chart(REGION).get("songs") or s_songs(f"top songs {REGION_NAME} {YEAR}", 40)


def sh_chart_gl():
    return _chart("ZZ").get("songs") or s_songs(f"top global hits {YEAR}", 40)


def sh_trend():
    t = _chart(REGION).get("trend") or uniq([song(x) for x in _items_of(_explore().get("trending"))])
    return t or s_songs(f"trending songs {YEAR}", 40)


def sh_artists():
    return _chart(REGION).get("artists") or _chart("ZZ").get("artists") or []


def sh_new():
    ex = _explore()
    a = uniq([coll(x, "al") for x in ex.get("new_releases") or []])
    return a or s_colls(f"new albums {YEAR}", "albums", 24, "al")


def sh_new_songs():
    return s_songs(f"new songs {YEAR}", 40)


def _pl_shelf(cid):
    c = CAT[cid]

    def fn():
        r = s_colls(c["plq"], "featured_playlists", 24, "pl")
        if len(r) < 8:
            r = uniq(r + s_colls(c["plq"], "community_playlists", 16, "pl"))
        return r
    return fn


def _songs_shelf(cid):
    return lambda: s_songs(CAT[cid]["sq"], 50)


# id, title, subtitle, layout, ttl(min), fn
SHELVES = [
    ("chart_in", "Top Songs", REGION_NAME, "songcols", 30, sh_chart_in),
    ("new", "New Releases", "Fresh albums & singles", "cards", 30, sh_new),
    ("trend", "Trending Now", "", "songcols", 30, sh_trend),
    ("artists", "Top Artists", REGION_NAME, "artists", 60, sh_artists),
    ("pl_bollywood", "Bollywood Essentials", "", "cards", 120, _pl_shelf("bollywood")),
    ("sg_bollywood", "Hot Hindi Songs", "", "songcols", 60, _songs_shelf("bollywood")),
    ("pl_punjabi", "Punjabi Beats", "", "cards", 120, _pl_shelf("punjabi")),
    ("pl_romance", "Love & Romance", "", "cards", 120, _pl_shelf("romance")),
    ("pl_lofi", "Lo-fi & Chill", "", "cards", 120, _pl_shelf("lofi_hi")),
    ("chart_gl", "Top Songs", "Global", "songcols", 30, sh_chart_gl),
    ("pl_hiphop", "Hip-Hop", "", "cards", 120, _pl_shelf("hiphop")),
    ("pl_workout", "Workout", "Songs to move to", "cards", 120, _pl_shelf("workout")),
    ("pl_party", "Party Starters", "", "cards", 120, _pl_shelf("party")),
    ("sg_punjabi", "Punjabi Hits", "", "songcols", 60, _songs_shelf("punjabi")),
    ("pl_retro", "Retro Classics", "90s & 2000s", "cards", 240, _pl_shelf("s90")),
    ("pl_pop", "Pop Hits", "", "cards", 120, _pl_shelf("pop")),
    ("pl_sad", "Sad Songs", "", "cards", 120, _pl_shelf("sad")),
    ("pl_focus", "Focus", "Music to concentrate", "cards", 240, _pl_shelf("focus")),
    ("pl_south", "South Indian Hits", "Tamil · Telugu", "cards", 240, lambda: uniq(_pl_shelf("tamil")()[:12] + _pl_shelf("telugu")()[:12])),
    ("pl_devotional", "Devotional", "", "cards", 240, _pl_shelf("devotional")),
    ("pl_kpop", "K-Pop", "", "cards", 240, _pl_shelf("kpop")),
    ("pl_sleep", "Sleep", "", "cards", 240, _pl_shelf("sleep")),
]
SH = {s[0]: s for s in SHELVES}


def home_config():
    return [{"id": s[0], "t": s[1], "s": s[2], "layout": s[3]} for s in SHELVES]


def shelf(sid, force=False):
    s = SH.get(sid)
    if not s:
        return None
    key = "h:" + sid
    if force and _C.get(key) and time.time() - _C[key][0] > 60:  # pull-to-refresh: real refetch, but never hammer YouTube
        _C.pop(key, None)
    items = swr(key, s[4] * 60, s[5])
    return {"id": sid, "t": s[1], "s": s[2], "layout": s[3], "items": items or [], "h": _H.get(key, "")}


def start_refresher():
    """Keeps the Home shelves fresh in the background so the app always opens on up-to-date data."""
    def loop():
        time.sleep(8)
        first = True
        while True:
            try:
                for s in SHELVES[: (8 if first else len(SHELVES))]:
                    e = _C.get("h:" + s[0])
                    if first or not e or time.time() - e[0] > s[4] * 60:
                        _safe(lambda s=s: _compute("h:" + s[0], s[5]))
                        time.sleep(1.5)
            except Exception as ex:
                log.warning(f"[catalog] refresher: {ex}")
            first = False
            time.sleep(300)
    threading.Thread(target=loop, daemon=True, name="catalog-refresher").start()


# ── search ───────────────────────────────────────────────────────────────────
def _norm(s):
    return re.sub(r"[^\w]+", "", str(s).lower())


def search_all(q):
    def fn():
        jobs = {
            "songs": _pool.submit(s_songs, q, 30),
            "albums": _pool.submit(s_colls, q, "albums", 12, "al"),
            "artists": _pool.submit(s_colls, q, "artists", 10, "ar"),
            "playlists": _pool.submit(s_colls, q, "playlists", 14, "pl"),
        }
        r = {k: (f.result() or []) for k, f in jobs.items()}
        top, nq = None, _norm(q)
        if r["artists"] and nq and (_norm(r["artists"][0]["t"]).startswith(nq) or nq in _norm(r["artists"][0]["t"])):
            top = dict(r["artists"][0], type="artist")
        elif r["songs"]:
            top = dict(r["songs"][0], type="song")
        elif r["albums"]:
            top = dict(r["albums"][0], type="album")
        return {"q": q, "top": top, **r, "items": r["songs"] + r["albums"] + r["artists"] + r["playlists"]}
    return swr("q:" + q.lower(), 900, fn, hard=3600) or {"q": q, "songs": [], "albums": [], "artists": [], "playlists": [], "items": []}


def suggest(q):
    def fn():
        r = _safe(lambda: yt().get_search_suggestions(q), default=[]) if available() else []
        return {"items": [x for x in r if isinstance(x, str)][:8]}
    return (swr("sg:" + q.lower(), 3600, fn) or {}).get("items", [])
