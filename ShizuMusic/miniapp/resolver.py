"""
Mini app: play a YouTube-id song through your own music API.

Why
───
The mini app's lists (Home, charts, mixes, search) come from YouTube Music, so every song id is a
YouTube id.  From a Heroku server YouTube refuses to give audio (yt-dlp: "Sign in to confirm you're
not a bot", your API: ``upstream_blocked``), so those songs never played.  Your API plays JioSaavn
tracks fine, so at PLAY time each YouTube song is matched to the same song in the API:

    YouTube id ──(title, artist, duration)──▶ /api/v1/song?q= ──▶ best match ──▶ download
                                                                      └─▶ saved as downloads/<youtube id>.m4a

Later plays, seeking and the next-song preload then find that file instantly (``cached_path``).
The mini app's lists, ids, favourites and playlists are unchanged.

Pieces
──────
remember()/lookup()   title, artist, duration of every song the server has shown (memory + MongoDB,
                      written in batches so a Heroku restart does not lose them)
score()/pick_best()   is this API track the same song?  (title words, artist words, duration)
resolve()             the whole thing; returns the local file path
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
import unicodedata
from collections import OrderedDict

log = logging.getLogger(__name__)

# ── metadata memory ───────────────────────────────────────────────────────────
_META: "OrderedDict[str, dict]" = OrderedDict()
_MAX = 8000
_lock = threading.Lock()
_pending: dict[str, dict] = {}
_bulk_save = None          # callable(list[(vid, meta)])  — set by the app (MongoDB)
_load = None               # callable(vid) -> meta | None — set by the app
_flusher_started = False


_MATCH: "OrderedDict[str, str]" = OrderedDict()      # YouTube id -> music-API (JioSaavn) id
_MATCH_MAX = 20000
_match_pending: dict[str, str | None] = {}
_match_save = None         # callable(list[(vid, sv_id | None)])
_match_load = None         # callable(vid) -> sv_id | None


def configure(bulk_save=None, load=None, match_save=None, match_load=None) -> None:
    global _bulk_save, _load, _match_save, _match_load
    _bulk_save, _load, _match_save, _match_load = bulk_save, load, match_save, match_load


def remember_match(vid: str, sv_id: str) -> None:
    """A song was matched once: never spend credits matching it again (survives restarts via MongoDB)."""
    if not vid or not sv_id:
        return
    with _lock:
        if _MATCH.get(vid) == sv_id:
            return
        _MATCH[vid] = sv_id
        _MATCH.move_to_end(vid)
        while len(_MATCH) > _MATCH_MAX:
            _MATCH.popitem(last=False)
        if _match_save:
            _match_pending[vid] = sv_id
    if _match_save:
        _start_flusher()


def forget_match(vid: str) -> None:
    with _lock:
        _MATCH.pop(vid, None)
        if _match_save:
            _match_pending[vid] = None
    if _match_save:
        _start_flusher()


def lookup_match(vid: str) -> str | None:
    with _lock:
        sv = _MATCH.get(vid)
    if sv:
        return sv
    if _match_load:
        try:
            sv = _match_load(vid)
        except Exception as e:  # noqa: BLE001
            log.debug(f"[resolver] match load failed: {e}")
            sv = None
        if sv:
            with _lock:
                _MATCH[vid] = sv
            return sv
    return None


def remember(vid: str, title: str, artist: str = "", duration: int = 0) -> None:
    title = " ".join(str(title or "").split())
    if not vid or not title:
        return
    meta = {"t": title[:150], "a": " ".join(str(artist or "").split())[:80], "d": int(duration or 0)}
    with _lock:
        old = _META.get(vid)
        _META[vid] = meta
        _META.move_to_end(vid)
        while len(_META) > _MAX:
            _META.popitem(last=False)
        if _bulk_save and (old is None or old != meta):
            _pending[vid] = meta
    if _bulk_save:
        _start_flusher()


def lookup(vid: str) -> dict | None:
    with _lock:
        m = _META.get(vid)
    if m:
        return dict(m)
    if _load:
        try:
            m = _load(vid)
        except Exception as e:  # noqa: BLE001
            log.debug(f"[resolver] metadata load failed: {e}")
            m = None
        if m and m.get("t"):
            meta = {"t": str(m["t"]), "a": str(m.get("a") or ""), "d": int(m.get("d") or 0)}
            with _lock:
                _META[vid] = meta
            return dict(meta)
    return None


def flush_now() -> int:
    """Write pending metadata and matches to the database.  Returns how many rows were sent."""
    with _lock:
        items = list(_pending.items())
        _pending.clear()
        matches = list(_match_pending.items())
        _match_pending.clear()
    sent = 0
    if items and _bulk_save:
        try:
            _bulk_save(items)
            sent += len(items)
        except Exception as e:  # noqa: BLE001
            log.debug(f"[resolver] metadata save failed: {e}")
            with _lock:                      # try again next time
                for k, v in items:
                    _pending.setdefault(k, v)
    if matches and _match_save:
        try:
            _match_save(matches)
            sent += len(matches)
        except Exception as e:  # noqa: BLE001
            log.debug(f"[resolver] match save failed: {e}")
            with _lock:
                for k, v in matches:
                    _match_pending.setdefault(k, v)
    return sent


def _start_flusher() -> None:
    global _flusher_started
    if _flusher_started:
        return
    _flusher_started = True

    def loop():
        while True:
            time.sleep(5)
            flush_now()

    threading.Thread(target=loop, daemon=True, name="miniapp-meta-flush").start()


def oembed_meta(vid: str) -> dict | None:
    """Last resort when a song was never seen: YouTube's public oEmbed endpoint (title + channel)."""
    try:
        import requests
        r = requests.get("https://www.youtube.com/oembed", timeout=6,
                         params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
        if not r.ok:
            return None
        j = r.json()
    except Exception:  # noqa: BLE001
        return None
    title = str(j.get("title") or "").strip()
    if not title:
        return None
    artist = re.sub(r"(?i)\s*-\s*topic$|vevo$", "", str(j.get("author_name") or "")).strip()
    remember(vid, title, artist, 0)
    return {"t": title, "a": artist, "d": 0}


# ── matching ──────────────────────────────────────────────────────────────────
_PAREN = re.compile(r"\([^)]*\)|\[[^\]]*\]|\{[^}]*\}")
_FEAT = re.compile(r"\b(feat|ft|featuring)\b.*$", re.I)
_STOP = frozenset({
    "official", "video", "audio", "lyrics", "lyric", "lyrical", "full", "song", "hd", "4k", "remastered",
    "version", "original", "from", "the", "movie", "film", "ost", "soundtrack", "music", "mv", "new", "latest",
})


def _words(s: str) -> list[str]:
    """Split on anything that is not a letter, digit or combining mark.
    (``re``'s \\w does not cover Devanagari vowel signs and would shred Hindi words.)"""
    out, cur = [], []
    for ch in s:
        if unicodedata.category(ch)[0] in "LNM":
            cur.append(ch)
        elif cur:
            out.append("".join(cur)); cur = []
    if cur:
        out.append("".join(cur))
    return out


def tokens(text: str) -> set[str]:
    s = unicodedata.normalize("NFKC", str(text or "")).casefold()
    s = _PAREN.sub(" ", s)
    s = _FEAT.sub(" ", s)
    return {w for w in _words(s) if w not in _STOP}


def _latin(toks: set[str]) -> bool:
    return any(ch.isascii() and ch.isalpha() for w in toks for ch in w)


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return 0.6 * inter / min(len(a), len(b)) + 0.4 * inter / len(a | b)


def _first_artist(artist: str) -> str:
    return re.split(r"[,&]|\bfeat\b|\bft\b| x ", artist or "", maxsplit=1, flags=re.I)[0].strip()


def duration_score(want: int, have: int | None) -> tuple[float, bool]:
    """(score 0..1, hard_ok).  Unknown durations are neutral."""
    if not want or not have:
        return 0.6, True
    diff = abs(int(want) - int(have))
    if diff <= 8:
        return 1.0, True
    if diff <= 15:
        return 0.7, True
    if diff <= 30:
        return 0.3, True
    return 0.0, diff <= 45


def score(meta: dict, track) -> tuple[float, bool]:
    """How likely is `track` (an API Track) the same song as `meta`?  Returns (score, acceptable)."""
    want_t, have_t = tokens(meta.get("t", "")), tokens(getattr(track, "title", ""))
    want_a, have_a = tokens(_first_artist(meta.get("a", ""))), tokens(_first_artist(getattr(track, "artist", "") or ""))
    a_sim = _overlap(want_a, have_a) if want_a and have_a else 0.5
    d_sc, d_ok = duration_score(meta.get("d", 0), getattr(track, "duration", None))

    if want_t and have_t and _latin(want_t) != _latin(have_t):
        # Different scripts (e.g. a Devanagari title on YouTube vs the Latin title in the API): words can
        # never match, so only a tight duration (<= 3 s, both known) plus a compatible artist counts.
        want_d, have_d = meta.get("d", 0), getattr(track, "duration", None)
        close = bool(want_d and have_d and abs(int(want_d) - int(have_d)) <= 3)
        artist_ok = a_sim >= 0.5 or (_latin(want_a) != _latin(have_a))      # same script -> must overlap; else unknowable
        total = 0.5 + 0.2 * a_sim + 0.3 * d_sc
        return total, (close and artist_ok)

    t_sim = _overlap(want_t, have_t)
    total = 0.55 * t_sim + 0.20 * a_sim + 0.25 * d_sc
    return total, (t_sim >= 0.5 and d_ok and total >= 0.6)


def accept(meta: dict, track) -> bool:
    return score(meta, track)[1]


def pick_best(meta: dict, tracks) -> object | None:
    best, best_score = None, 0.0
    for t in tracks or []:
        s, ok = score(meta, t)
        if ok and s > best_score:
            best, best_score = t, s
    return best


# ── resolution ────────────────────────────────────────────────────────────────

def link_as(vid: str, path: str, directory: str) -> str:
    """Copy `path` to ``<directory>/<vid>.<ext>`` (the name the mini app's cache looks for)."""
    ext = os.path.splitext(path)[1].lstrip(".").lower()
    if ext not in ("mp3", "m4a", "webm", "opus"):
        ext = "m4a"
    final = os.path.join(directory, f"{vid}.{ext}")
    if os.path.abspath(final) == os.path.abspath(path):
        return final
    os.makedirs(directory, exist_ok=True)
    tmp = final + ".tmp"
    shutil.copyfile(path, tmp)           # a copy: purging the bot's original must not break this one
    os.replace(tmp, final)
    return final


class NoMatch(LookupError):
    """The music API has no matching version of this song."""


async def find_match(vid: str, meta: dict, *, melody):
    """
    Find the same song in the music API.  Returns the API Track.
    Raises NoMatch when nothing matches; MelodyError (quota / key problems) is passed through.
    """
    query = " ".join(x for x in (meta["t"], _first_artist(meta.get("a", ""))) if x)

    cand = None
    try:                                    # ONE call: metadata + stream link (the link is cached for the download)
        first = await melody.quick_track(query)
        if accept(meta, first):
            cand = first
    except melody.MelodyError as e:
        if e.is_auth or e.code in ("quota_exceeded", "maintenance", "network", "not_configured"):
            raise
        log.info(f"[resolver] song?q= failed for {vid}: {e}")

    if cand is None:                        # the API's top hit was a different song: look through more results
        cand = pick_best(meta, await melody.search_many(query, 8))
    if cand is None and meta.get("a"):      # the artist spelling often differs: search by the title alone
        cand = pick_best(meta, await melody.search_many(meta["t"], 8))
    if cand is None:
        raise NoMatch(f"no matching version of '{meta['t']}' in the music API")
    log.info(f"[resolver] {vid} '{meta['t']}' -> {cand.id} '{cand.display_title}'")
    remember_match(vid, cand.id)
    return cand


async def resolve_link(vid: str, meta: dict | None, *, melody, meta_loader=None) -> str:
    """
    Signed stream URL of the matching song (the browser plays it directly — nothing to download here).
    A song that was matched before is fetched by its saved id: no search, no matching, ONE credit.
    """
    sv = lookup_match(vid)
    if sv:
        try:
            return (await melody.resolve(track_id=sv)).stream_url
        except melody.MelodyError as e:
            if e.is_auth or e.code in ("quota_exceeded", "maintenance", "network", "not_configured", "rate_limited"):
                raise
            log.info(f"[resolver] saved match {sv} for {vid} no longer works ({e.code}) — matching again")
            forget_match(vid)
    if not meta and meta_loader:                # a stale saved match: now the title is needed after all
        meta = await meta_loader()
    if not meta:
        raise NoMatch("no title known for this song")
    cand = await find_match(vid, meta, melody=melody)
    return (await melody.resolve(track_id=cand.id)).stream_url      # cached from the match call


async def resolve(vid: str, meta: dict, *, melody, resolve_stream, download_dir: str) -> str:
    """Like resolve_link, but downloads the song and returns the local path (named after `vid`)."""
    cand = await find_match(vid, meta, melody=melody)
    path = await resolve_stream(cand.bot_url)
    return link_as(vid, path, download_dir)
