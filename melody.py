"""
Melody API client — your own music API (melody-api) as the bot's primary source.

Endpoints used (all authenticated with the ``X-API-Key`` header):

    GET /api/v1/search?q=&limit=      -> list of tracks                 (cost_search credits)
    GET /api/v1/song?q=|id=           -> track + signed audio stream URL (cost_song credits)
    GET /api/v1/video?q=|id=&quality= -> track + signed video stream URL (video plans only)
    GET /api/v1/usage                 -> plan, credits, history
    GET /api/v1/ping                  -> liveness (no key, no credits)

How the bot uses it
───────────────────
* ``/play <text>`` makes ONE call to ``/song?q=`` — you get the track metadata and the
  stream link together (1 credit).  The signed link is cached (it lives ~6 h), so the
  later download step costs nothing extra.
* The stream is downloaded to ``downloads/<id>.<ext>`` with an atomic ``.part`` -> final
  rename, so seek / effects / preload / cache keep working exactly as before.
* Anything that goes wrong falls back to the old sources (Shruti API, yt-dlp) when
  ``MELODY_MODE=auto``.  ``only`` = API only, ``off`` = never use it.

Failure handling (so a quota / key problem never kills playback)
────────────────────────────────────────────────────────────────
  401/403 invalid_key, key_disabled   pause 30 min, alert the owner once
  402     quota_exceeded              pause 15 min (credits refill / plan renewed), alert once
  503     maintenance                 pause 1 min
  429     rate_limited                honour Retry-After (<=10 s) and retry; then pause 15 s
  5xx / network / timeout             2 retries with back-off; 3 network failures -> pause 1 min
  403     plan_required (video)       video via API paused 1 h (audio unaffected)

Config (.env): MELODY_API_URL, MELODY_API_KEY, MELODY_MODE, MELODY_SEARCH,
               MELODY_VIDEO_QUALITY, MELODY_DOWNLOAD_TIMEOUT.  Owner command: /api
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Any

import aiofiles
import aiohttp

import config

LOGGER = logging.getLogger(__name__)


def _cfg(name: str, default):
    return getattr(config, name, default)


# ── ids ───────────────────────────────────────────────────────────────────────

SAAVN_ID_RE = re.compile(r"^sv_[A-Za-z0-9_\-]{3,40}$")
SAAVN_URL_RE = re.compile(r"jiosaavn\.com/song/[^/?#]+/([A-Za-z0-9_\-]{3,40})", re.I)
YT_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{11}$")


def is_saavn_id(value: str) -> bool:
    return bool(SAAVN_ID_RE.match(value or ""))


def id_from_url(url: str) -> str | None:
    """JioSaavn song URL -> ``sv_<token>`` (None for anything else)."""
    m = SAAVN_URL_RE.search(url or "")
    return f"sv_{m.group(1)}" if m else None


def is_api_id(value: str) -> bool:
    """True for ids the API accepts in ``?id=`` (11-char YouTube id or sv_ id)."""
    return is_saavn_id(value) or bool(YT_ID_RE.match(value or ""))


def saavn_page_url(track_id: str) -> str:
    return f"https://www.jiosaavn.com/song/x/{track_id[3:]}"


# ── errors ────────────────────────────────────────────────────────────────────

class MelodyError(Exception):
    def __init__(self, code: str, message: str = "", status: int = 0, retry_after: int = 0):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.message, self.status, self.retry_after = code, message or code, status, retry_after

    @property
    def is_auth(self) -> bool:
        return self.code in ("missing_key", "invalid_key", "key_disabled")

    @property
    def user_text(self) -> str:
        """Short text that is safe to show to chat users (never contains the key)."""
        table = {
            "quota_exceeded": "music API credits are used up",
            "maintenance": "music API is under maintenance",
            "rate_limited": "music API is busy, try again in a moment",
            "network": "cannot reach the music API",
            "no_results": "no results found",
            "http_404": "music API URL is wrong (owner: check MELODY_API_URL)",
            "http_405": "music API URL is wrong (owner: check MELODY_API_URL)",
            "too_long": "that track is too long",
        }
        if self.is_auth:
            return "music API key problem (owner has been told)"
        return table.get(self.code, self.message[:120])


# ── data ──────────────────────────────────────────────────────────────────────

@dataclass
class Track:
    id: str
    title: str
    artist: str | None
    duration: int | None
    thumbnail: str
    source: str
    url: str

    @classmethod
    def from_api(cls, d: dict) -> "Track":
        tid = str(d.get("id") or "")
        if not tid:
            raise MelodyError("bad_response", "track without id")
        dur = d.get("duration")
        return cls(
            id=tid,
            title=" ".join(str(d.get("title") or "Unknown").split()),
            artist=(str(d["artist"]).strip() or None) if d.get("artist") else None,
            duration=int(dur) if isinstance(dur, (int, float)) and dur > 0 else None,
            thumbnail=str(d.get("thumbnail") or ""),
            source=str(d.get("source") or ""),
            url=str(d.get("youtube_url") or d.get("url") or ""),
        )

    @property
    def display_title(self) -> str:
        if self.artist and self.artist.lower() not in self.title.lower():
            return f"{self.title} - {self.artist}"
        return self.title

    @property
    def bot_url(self) -> str:
        """URL stored in the queue.  Round-trips through ``youtube._extract_video_id``."""
        if is_saavn_id(self.id):
            return saavn_page_url(self.id)
        return self.url or f"https://www.youtube.com/watch?v={self.id}"


@dataclass
class Playable:
    track: Track
    kind: str                 # 'a' | 'v'
    stream_url: str
    mime: str
    expires: float            # unix time after which we re-resolve


# ── state / circuit breaker ───────────────────────────────────────────────────

class _State:
    def __init__(self) -> None:
        self.disabled_until = 0.0
        self.reason = ""
        self.video_blocked_until = 0.0
        self.net_failures = 0
        self.credits_left: int | None = None
        self.credits_limit: int | None = None
        self.plan: str | None = None
        self.low_alerted = False
        self.alerted: dict[str, float] = {}
        self.mode_override: str | None = None
        self.yt_blocked_until = 0.0     # the API's own YouTube access is blocked (upstream_blocked)


_S = _State()
_sem: asyncio.Semaphore | None = None
_session: aiohttp.ClientSession | None = None
_session_loop = None
_playable: dict[tuple[str, str, int], Playable] = {}
_PLAYABLE_MAX = 400


_BASE_TAIL = re.compile(r"(?:/api(?:/v\d+)?)?/*$", re.I)


def base_url() -> str:
    """
    The app's root URL.  A trailing ``/api`` or ``/api/v1`` is removed: with it every request
    becomes ``/api/v1/api/v1/song`` and your server answers ``405 Method Not Allowed``.
    """
    raw = str(_cfg("MELODY_API_URL", "") or "").strip()
    return _BASE_TAIL.sub("", raw)


def _key() -> str:
    return str(_cfg("MELODY_API_KEY", "") or "").strip()


def configured() -> bool:
    k = _key()
    return bool(base_url().startswith(("http://", "https://")) and k and "PASTE" not in k.upper())


def mode() -> str:
    m = (_S.mode_override or str(_cfg("MELODY_MODE", "auto"))).strip().lower()
    return m if m in ("auto", "only", "off") else "auto"


def set_mode(value: str) -> None:
    _S.mode_override = value if value in ("auto", "only", "off") else None
    if value != "off":
        _S.disabled_until = 0.0
        _S.net_failures = 0


def available(kind: str = "a") -> bool:
    """Should the API be tried right now?"""
    if not configured() or mode() == "off":
        return False
    now = time.time()
    if now < _S.disabled_until:
        return False
    if kind == "v" and now < _S.video_blocked_until:
        return False
    return True


def available_for(track_id: str | None, kind: str = "a") -> bool:
    """
    Like available(), but a YouTube id is skipped for a while after the API answered
    ``upstream_blocked`` for one (otherwise every YouTube-link song wastes ~8 s on a call that fails).
    JioSaavn ids (sv_...) are never affected.
    """
    if not available(kind):
        return False
    if track_id and not is_saavn_id(track_id) and time.time() < _S.yt_blocked_until:
        return False
    return True


def search_enabled() -> bool:
    return available("a") and bool(int(_cfg("MELODY_SEARCH", 1) or 0))


def _pause(seconds: float, reason: str) -> None:
    until = time.time() + seconds
    if until > _S.disabled_until:
        _S.disabled_until, _S.reason = until, reason
        LOGGER.warning(f"[melody] paused for {int(seconds)}s — {reason}")


async def _alert_owner(kind: str, text: str, every: int = 6 * 3600) -> None:
    """Tell the owner (at most once per `every` seconds per kind)."""
    now = time.time()
    if now - _S.alerted.get(kind, 0) < every:
        return
    _S.alerted[kind] = now
    try:
        from ShizuMusic import bot
        await bot.send_message(int(config.OWNER_ID), text, parse_mode="html")
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[melody] owner alert failed: {e}")


def _http() -> aiohttp.ClientSession:
    global _session, _session_loop, _sem
    loop = asyncio.get_running_loop()
    if _session is None or _session.closed or _session_loop is not loop:
        _session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=20, ttl_dns_cache=300))
        _session_loop = loop
        _sem = asyncio.Semaphore(6)
    return _session


def _credits_from(headers, body: dict | None) -> None:
    def num(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    left = num(headers.get("X-Credits-Left")) if headers else None
    limit = num(headers.get("X-Credits-Limit")) if headers else None
    c = (body or {}).get("credits") or {}
    left = c.get("left", left) if isinstance(c, dict) else left
    limit = c.get("limit", limit) if isinstance(c, dict) else limit
    if left is not None:
        _S.credits_left = int(left)
    if limit:
        _S.credits_limit = int(limit)
    if headers and headers.get("X-Plan"):
        _S.plan = headers.get("X-Plan")
    if _S.credits_left is not None and _S.credits_limit:
        if _S.credits_left <= max(5, _S.credits_limit // 10):
            if not _S.low_alerted:
                _S.low_alerted = True
                LOGGER.warning(f"[melody] credits low: {_S.credits_left}/{_S.credits_limit}")
                asyncio.ensure_future(_alert_owner(
                    "low", f"<b>⚠️ Music API credits low</b>\n<code>{_S.credits_left}/{_S.credits_limit}</code> left "
                           f"on the <b>{_S.plan or '?'}</b> plan.\nThe bot falls back to its other sources at 0.", 3 * 3600))
        else:
            _S.low_alerted = False


async def _request(path: str, params: dict | None = None, *, timeout: float = 30, attempts: int = 3) -> dict:
    """GET an API endpoint, return ``data``.  Raises MelodyError."""
    if not configured():
        raise MelodyError("not_configured", "MELODY_API_URL / MELODY_API_KEY not set")
    url = base_url() + path
    headers = {"X-API-Key": _key(), "Accept": "application/json", "User-Agent": "ShizuMusic-melody/1.0"}
    params = {k: v for k, v in (params or {}).items() if v not in (None, "")}
    last: MelodyError | None = None

    for attempt in range(attempts):
        last_try = attempt == attempts - 1
        try:
            session = _http()
            async with _sem:  # type: ignore[union-attr]
                async with session.get(url, params=params, headers=headers,
                                       timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
                    status = resp.status
                    try:
                        body = await resp.json(content_type=None)
                    except Exception:  # noqa: BLE001
                        body = None
                    rh = resp.headers
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
            last = MelodyError("network", type(e).__name__)
            if not last_try:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            _S.net_failures += 1
            if _S.net_failures >= 3:
                _pause(60, "API unreachable")
            raise last from None

        _S.net_failures = 0
        if status == 200 and isinstance(body, dict) and body.get("ok"):
            _credits_from(rh, body)
            data = body.get("data")
            if not isinstance(data, dict):
                raise MelodyError("bad_response", "missing data")
            return data

        err = (body or {}).get("error") if isinstance(body, dict) else None
        err = err if isinstance(err, dict) else {}
        code = str(err.get("code") or f"http_{status}")
        msg = str(err.get("message") or f"HTTP {status}")
        try:
            retry_after = int(rh.get("Retry-After") or 0)
        except (TypeError, ValueError):
            retry_after = 0
        _credits_from(rh, None)
        last = MelodyError(code, msg, status, retry_after)

        if status == 429 and not last_try:
            await asyncio.sleep(min(max(retry_after, 1), 10))
            continue
        if status in (500, 502, 504) and not last_try:
            await asyncio.sleep(1.5 * (attempt + 1))
            continue
        break

    assert last is not None
    await _on_failure(last)
    raise last


async def _on_failure(e: MelodyError) -> None:
    if e.is_auth:
        _pause(1800, f"API key rejected ({e.code})")
        await _alert_owner(
            "auth", f"<b>🔑 Music API key problem</b>\n<code>{e.code}</code> — {e.message}\n"
                    "Check <code>MELODY_API_KEY</code> / the key's status in your API bot.\n"
                    "The bot is using its fallback sources meanwhile.")
    elif e.code == "quota_exceeded":
        _pause(900, "credits exhausted")
        _S.credits_left = 0
        await _alert_owner(
            "quota", "<b>💳 Music API credits exhausted</b>\nUpgrade the plan in your API bot or wait for the reset.\n"
                     "The bot is using its fallback sources meanwhile.", 3 * 3600)
    elif e.code == "maintenance":
        _pause(60, "API maintenance")
    elif e.code == "rate_limited":
        _pause(15, "API rate limit")
    elif e.status in (404, 405) and e.code.startswith("http_"):
        _pause(300, f"wrong MELODY_API_URL (HTTP {e.status})")
        LOGGER.error(f"[melody] HTTP {e.status} from {base_url()} — MELODY_API_URL must be your app's root, e.g. "
                     "https://my-api.herokuapp.com (no /api/v1, no path). Run /api test.")
    elif e.code == "plan_required":
        _S.video_blocked_until = time.time() + 3600
        LOGGER.warning("[melody] this key's plan has no video — video falls back to other sources for 1 h")


# ── public API ────────────────────────────────────────────────────────────────

def _hms(seconds: int | None) -> str:
    s = int(seconds or 0)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


async def ping() -> dict:
    """Liveness — needs no key and costs no credits."""
    session = _http()
    async with session.get(base_url() + "/api/v1/ping", timeout=aiohttp.ClientTimeout(total=10)) as r:
        return await r.json(content_type=None)


async def usage() -> dict:
    return await _request("/api/v1/usage", timeout=15, attempts=2)


async def search(query: str, limit: int = 5) -> list[Track]:
    data = await _request("/api/v1/search", {"q": query[:200], "limit": max(1, min(25, int(limit)))}, timeout=20)
    out = []
    for item in data.get("results") or []:
        try:
            out.append(Track.from_api(item))
        except MelodyError:
            continue
    return out


def _cache_put(p: Playable) -> None:
    if len(_playable) >= _PLAYABLE_MAX:
        for k in sorted(_playable, key=lambda k: _playable[k].expires)[: _PLAYABLE_MAX // 4]:
            _playable.pop(k, None)
    _playable[(p.track.id, p.kind, 0)] = p


def _cache_get(track_id: str, kind: str) -> Playable | None:
    p = _playable.get((track_id, kind, 0))
    if p and p.expires > time.time():
        return p
    _playable.pop((track_id, kind, 0), None)
    return None


def invalidate(track_id: str, kind: str = "a") -> None:
    _playable.pop((track_id, kind, 0), None)


def _playable_from(data: dict, kind: str) -> Playable:
    track = Track.from_api(data)
    block = data.get("audio" if kind == "a" else "video")
    if not isinstance(block, dict) or not block.get("stream_url"):
        raise MelodyError("bad_response", "no stream_url in response")
    ttl = block.get("expires_in")
    ttl = int(ttl) if isinstance(ttl, (int, float)) and ttl > 0 else 3600
    return Playable(
        track=track, kind=kind, stream_url=str(block["stream_url"]),
        mime=str(block.get("mime") or ""), expires=time.time() + ttl * 0.8,
    )


async def resolve(*, track_id: str | None = None, query: str | None = None,
                  video: bool = False, use_cache: bool = True) -> Playable:
    """One ``/song`` or ``/video`` call (cached by track id)."""
    kind = "v" if video else "a"
    if track_id and use_cache:
        hit = _cache_get(track_id, kind)
        if hit:
            return hit
    if not track_id and not query:
        raise MelodyError("bad_request", "need an id or a query")

    params: dict[str, Any] = {"id": track_id} if track_id else {"q": query[:200]}
    if video:
        params["quality"] = int(_cfg("MELODY_VIDEO_QUALITY", 360) or 360)
    try:
        data = await _request("/api/v1/video" if video else "/api/v1/song", params, timeout=60)
    except MelodyError as e:
        if e.code == "upstream_blocked" and track_id and not is_saavn_id(track_id):
            _S.yt_blocked_until = time.time() + 180
            LOGGER.warning("[melody] the API cannot reach YouTube right now — YouTube-id songs skip it for 3 min")
        raise
    p = _playable_from(data, kind)
    _cache_put(p)
    return p


_EXT = {
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/m4a": "m4a",
    "audio/aac": "m4a", "audio/webm": "webm", "audio/ogg": "opus", "audio/opus": "opus",
    "video/mp4": "mp4", "video/webm": "webm", "video/x-matroska": "mkv",
}


def ext_for(mime: str, kind: str) -> str:
    base = (mime or "").split(";")[0].strip().lower()
    return _EXT.get(base) or ("mp4" if kind == "v" else "m4a")


def safe_name(track_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "_", track_id)[:60] or "track"


async def _download(p: Playable, directory: str) -> str:
    os.makedirs(directory, exist_ok=True)
    final = os.path.join(directory, f"{safe_name(p.track.id)}.{ext_for(p.mime, p.kind)}")
    tmp = final + ".part"
    timeout = aiohttp.ClientTimeout(total=int(_cfg("MELODY_DOWNLOAD_TIMEOUT", 300) or 300),
                                    sock_connect=15, sock_read=60)
    written = 0
    try:
        session = _http()
        # signed link: the API key is deliberately NOT sent here
        async with session.get(p.stream_url, timeout=timeout) as resp:
            if resp.status in (403, 404, 410):
                raise MelodyError("link_expired", f"stream HTTP {resp.status}", resp.status)
            if resp.status not in (200, 206):
                raise MelodyError("stream_http", f"stream HTTP {resp.status}", resp.status)
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype.startswith("text/") or "json" in ctype:
                raise MelodyError("stream_bad_type", f"unexpected content-type {ctype}")
            expected = resp.content_length
            async with aiofiles.open(tmp, "wb") as f:
                async for chunk in resp.content.iter_chunked(131072):
                    await f.write(chunk)
                    written += len(chunk)
        if expected and written != expected:
            raise MelodyError("stream_truncated", f"got {written} of {expected} bytes")
        if written < 8192:
            raise MelodyError("stream_empty", f"only {written} bytes")
        from ShizuMusic.utils.mediacheck import sniff
        good, why = sniff(tmp)
        if not good:                     # e.g. an HTML/JSON error page served with HTTP 200
            raise MelodyError("stream_bad_type", f"downloaded data is not media ({why})")
        os.replace(tmp, final)
        return final
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
        raise MelodyError("network", f"download: {type(e).__name__}") from None
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


async def fetch(track_id: str, *, video: bool = False, directory: str | None = None) -> str:
    """
    Resolve ``track_id`` through the API and download it.  Returns the local path.
    Re-resolves once if the signed link has expired.  Raises MelodyError.
    """
    directory = directory or str(_cfg("DOWNLOAD_DIR", "downloads"))
    kind = "v" if video else "a"
    last: MelodyError | None = None
    for attempt in range(2):
        p = await resolve(track_id=track_id, video=video, use_cache=attempt == 0)
        try:
            return await _download(p, directory)
        except MelodyError as e:
            last = e
            invalidate(track_id, kind)
            if e.code not in ("link_expired", "stream_truncated", "stream_empty", "network"):
                break
    assert last is not None
    raise last


async def quick_track(query: str) -> Track:
    """``/play <text>``: metadata + stream link in ONE call (link is cached for the download)."""
    p = await resolve(query=query, use_cache=False)
    return p.track


async def search_many(query: str, limit: int = 5) -> list[Track]:
    tracks = await search(query, limit)
    return [t for t in tracks if t.duration]


# ── diagnostics (/api) ────────────────────────────────────────────────────────

def status_lines() -> list[str]:
    cr = (f"{_S.credits_left}/{_S.credits_limit}" if _S.credits_left is not None and _S.credits_limit
          else (str(_S.credits_left) if _S.credits_left is not None else "unknown yet"))
    now = time.time()
    state = "ready ✅"
    if not configured():
        state = "not configured ⛔ (set MELODY_API_URL + MELODY_API_KEY)"
    elif mode() == "off":
        state = "switched off ⛔"
    elif now < _S.disabled_until:
        state = f"paused {int(_S.disabled_until - now)}s ⏸ — {_S.reason}"
    return [
        f"State: {state}",
        f"Mode: {mode()}  ·  Search via API: {'yes' if int(_cfg('MELODY_SEARCH', 1) or 0) else 'no'}",
        f"Plan: {_S.plan or '?'}  ·  Credits: {cr}",
        f"Cached stream links: {len(_playable)}",
    ]


async def self_test(query: str = "kesariya") -> list[tuple[bool, str]]:
    """End-to-end check used by ``/api test`` — each step reported separately."""
    steps: list[tuple[bool, str]] = []
    if not configured():
        return [(False, "MELODY_API_URL / MELODY_API_KEY are not set")]
    try:
        r = await ping()
        steps.append((bool(r.get("ok")), f"ping — {r.get('service', '?')}"))
    except Exception as e:  # noqa: BLE001
        return [(False, f"ping failed: {type(e).__name__} (check MELODY_API_URL)")]
    try:
        u = await usage()
        steps.append((True, f"key valid — plan {u.get('plan', _S.plan)} · credits {_S.credits_left}"))
    except MelodyError as e:
        return steps + [(False, f"key check failed: {e.code} — {e.message}")]
    try:
        tracks = await search(query, 3)
        steps.append((bool(tracks), f"search — {len(tracks)} result(s)" + (f", top: {tracks[0].display_title[:40]}" if tracks else "")))
        if not tracks:
            return steps
        p = await resolve(track_id=tracks[0].id, use_cache=False)
        steps.append((True, f"song — {p.mime or 'audio'} stream link issued"))
        session = _http()
        async with session.get(p.stream_url, headers={"Range": "bytes=0-65535"},
                               timeout=aiohttp.ClientTimeout(total=30)) as resp:
            got = len(await resp.content.read(65536))
            steps.append((resp.status in (200, 206) and got > 1024, f"stream — HTTP {resp.status}, {got} bytes"))
    except MelodyError as e:
        steps.append((False, f"{e.code} — {e.message}"))
    except Exception as e:  # noqa: BLE001
        steps.append((False, f"{type(e).__name__}: {e}"))
    return steps
