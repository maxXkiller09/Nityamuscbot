"""
ShrutiAPI engine — https://api.shrutibots.in  (dashboard: https://dash.shrutibots.in)

What it is
──────────
A YouTube downloader service: give it a YouTube video id, get the audio (or video) FILE back.

    GET /download?url=<video id>&type=audio|video&api_key=<key>      -> the media file
    GET /autoplay?video_id=<id>&api_key=<key>                        -> related tracks (free, not counted)
    GET /health                                                      -> liveness (no key)

Limits (from the documentation)
───────────────────────────────
* every successful download counts as ONE request against the daily quota (free plan: 10 / day,
  resets at midnight IST);  HTTP 429 "Daily quota exhausted" when it is used up;
* 100 requests / minute per IP, then a 5 minute pause (HTTP 429);
* a missing or wrong key: about 20 such requests in 10 seconds gets the server's IP BLOCKED until an
  administrator releases it (HTTP 403).

Because of that last rule this client is deliberately cautious:
* it never sends a request without a plausible key;
* the FIRST 401/403 switches the engine off for 6 hours (and tells the owner once) — it never retries
  a rejected key;
* a quota answer pauses the engine until the quota resets, instead of asking again for every song;
* the key is never written to the log (``_scrub``).

Config (.env): SHRUTI_API_URL, SHRUTI_API_KEY, SHRUTI_MODE (auto | off), SHRUTI_STREAM_TIMEOUT.
Owner command: /api  (status, key check)
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import logging
import os
import re
import time

import aiofiles
import aiohttp

import config

LOGGER = logging.getLogger(__name__)

YT_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{11}$")
_IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))


def _cfg(name: str, default):
    return getattr(config, name, default)


# ── errors ────────────────────────────────────────────────────────────────────

class ShrutiError(Exception):
    def __init__(self, code: str, message: str = "", status: int = 0):
        super().__init__(f"{code}: {message}" if message else code)
        self.code, self.message, self.status = code, message or code, status

    @property
    def user_text(self) -> str:
        table = {
            "auth": "ShrutiAPI key problem (owner has been told)",
            "forbidden": "ShrutiAPI refused this server (owner has been told)",
            "quota": "ShrutiAPI daily quota is used up",
            "rate_limited": "ShrutiAPI is busy, try again in a few minutes",
            "unavailable": "ShrutiAPI is not available right now",
            "network": "cannot reach ShrutiAPI",
            "download_failed": "ShrutiAPI could not download this song",
            "bad_id": "not a valid YouTube video",
            "not_youtube": "not a YouTube song",
        }
        return table.get(self.code, self.message[:120])


# ── configuration ─────────────────────────────────────────────────────────────

_warned_old_domain = False


def base_url() -> str:
    global _warned_old_domain
    url = str(_cfg("SHRUTI_API_URL", "https://api.shrutibots.in") or "").strip().rstrip("/")
    if "shrutibots.site" in url and not _warned_old_domain:
        _warned_old_domain = True
        LOGGER.warning("[shruti] SHRUTI_API_URL points to the OLD domain (api.shrutibots.site), which is being shut "
                       "down — set it to https://api.shrutibots.in (or remove the variable)")
    return url


def _key() -> str:
    return str(_cfg("SHRUTI_API_KEY", "") or "").strip()


def configured() -> bool:
    """A plausible key + URL.  (An empty / placeholder key must never be sent: see the IP-block rule above.)"""
    k = _key()
    return bool(
        base_url().startswith(("http://", "https://"))
        and len(k) >= 10 and not any(c.isspace() for c in k) and "PASTE" not in k.upper()
    )


class _State:
    def __init__(self) -> None:
        self.disabled_until = 0.0
        self.reason = ""
        self.mode_override: str | None = None
        self.day = ""
        self.used_today = 0
        self.failures_in_a_row = 0
        self.alerted: dict[str, float] = {}


_S = _State()


def mode() -> str:
    m = (_S.mode_override or str(_cfg("SHRUTI_MODE", "auto"))).strip().lower()
    return m if m in ("auto", "off") else "auto"


def set_mode(value: str) -> None:
    _S.mode_override = value if value in ("auto", "off") else None
    if value != "off":
        _S.disabled_until, _S.failures_in_a_row = 0.0, 0


def available() -> bool:
    return configured() and mode() != "off" and time.time() >= _S.disabled_until


def _scrub(text) -> str:
    """Remove the API key from anything that is about to be logged or shown."""
    t = str(text)
    k = _key()
    if k:
        t = t.replace(k, "***")
    return re.sub(r"(api_key=)[^&\s'\"]+", r"\1***", t)


def _pause(seconds: float, reason: str) -> None:
    until = time.time() + seconds
    if until > _S.disabled_until:
        _S.disabled_until, _S.reason = until, reason
        LOGGER.warning(f"[shruti] paused for {int(seconds)}s — {reason}")


def seconds_until_quota_reset(now: float | None = None) -> int:
    """Seconds until the next midnight IST (when the daily quota resets)."""
    now_ist = _dt.datetime.fromtimestamp(now if now is not None else time.time(), tz=_IST)
    nxt = (now_ist + _dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((nxt - now_ist).total_seconds()))


def _note_success() -> None:
    day = _dt.datetime.now(tz=_IST).strftime("%Y-%m-%d")
    if _S.day != day:
        _S.day, _S.used_today = day, 0
    _S.used_today += 1
    _S.failures_in_a_row = 0


async def _alert_owner(kind: str, text: str, every: int = 6 * 3600) -> None:
    now = time.time()
    if now - _S.alerted.get(kind, 0) < every:
        return
    _S.alerted[kind] = now
    try:
        from ShizuMusic import bot
        await bot.send_message(int(config.OWNER_ID), text, parse_mode="html")
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[shruti] owner alert failed: {e}")


# ── HTTP ──────────────────────────────────────────────────────────────────────

_session: aiohttp.ClientSession | None = None
_session_loop = None
_sem: asyncio.Semaphore | None = None


def _http() -> aiohttp.ClientSession:
    global _session, _session_loop, _sem
    loop = asyncio.get_running_loop()
    if _session is None or _session.closed or _session_loop is not loop:
        _session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=10, ttl_dns_cache=300))
        _session_loop, _sem = loop, asyncio.Semaphore(4)
    return _session


def _detail(body) -> str:
    if isinstance(body, dict):
        d = body.get("detail", body.get("error", body.get("message", "")))
        return str(d)[:200]
    return ""


def classify(status: int, detail: str) -> tuple[str, float]:
    """(error code, seconds to pause the whole engine)."""
    low = (detail or "").lower()
    if status == 401:
        return "auth", 6 * 3600
    if status == 403:
        return "forbidden", 6 * 3600
    if status == 429:
        if "quota" in low or "daily" in low:
            return "quota", seconds_until_quota_reset() + 60
        return "rate_limited", 6 * 60
    if status in (400, 404):
        return "bad_id", 0
    if status == 422:
        return "bad_request", 1800
    if status == 500:
        return "download_failed", 0
    if status in (502, 503, 504):
        return "unavailable", 0
    return f"http_{status}", 0


async def _on_error(err: ShrutiError, pause: float) -> None:
    if err.code == "auth":
        _pause(pause, "API key rejected (401)")
        await _alert_owner(
            "auth", "<b>🔑 ShrutiAPI key rejected</b>\n"
                    "Open <a href=\"https://dash.shrutibots.in\">dash.shrutibots.in</a>, link your key to your website "
                    "account (keys that stay bot-only are deleted after the migration period) and copy the key into "
                    "<code>SHRUTI_API_KEY</code>.\nShrutiAPI is switched off until you restart the bot.")
    elif err.code == "forbidden":
        _pause(pause, f"access denied (403): {_scrub(err.message)}")
        await _alert_owner(
            "forbidden", f"<b>⛔ ShrutiAPI refused this server</b>\n<code>{_scrub(err.message)}</code>\n"
                         "The key may be inactive/expired, or this server's IP was blocked (too many wrong-key requests). "
                         "Check the dashboard.")
    elif err.code == "quota":
        _pause(pause, "daily quota used up")
        await _alert_owner(
            "quota", "<b>💳 ShrutiAPI daily quota used up</b>\nIt resets at midnight IST. "
                     "Upgrade the plan on the dashboard for more downloads.", 3 * 3600)
    elif err.code == "rate_limited":
        _pause(pause, "rate limited (100/min per IP)")
    elif err.code == "bad_request" and pause:
        _pause(pause, "the API rejected the request format (422)")
    elif err.code in ("download_failed", "unavailable", "network"):
        _S.failures_in_a_row += 1
        if _S.failures_in_a_row >= 4:
            _pause(120, "repeated server errors")
            _S.failures_in_a_row = 0


_EXT_BY_MIME = {
    "audio/mpeg": "mp3", "audio/mp3": "mp3", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "m4a",
    "audio/webm": "webm", "audio/ogg": "opus", "audio/opus": "opus",
    "video/mp4": "mp4", "video/webm": "webm", "video/x-matroska": "mkv",
}
_ALLOWED_EXT = {"mp3", "m4a", "webm", "opus", "mp4", "mkv"}
_CD_NAME = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', re.I)


def pick_ext(content_disposition: str | None, content_type: str | None, video: bool) -> str:
    m = _CD_NAME.search(content_disposition or "")
    if m:
        ext = os.path.splitext(m.group(1).strip())[1].lstrip(".").lower()
        if ext in _ALLOWED_EXT:
            return ext
    base = (content_type or "").split(";")[0].strip().lower()
    return _EXT_BY_MIME.get(base) or ("mp4" if video else "mp3")


async def fetch(video_id: str, *, video: bool = False, directory: str | None = None) -> str:
    """
    Download a YouTube song / video through ShrutiAPI.  Returns the local path.
    Raises ShrutiError (the engine pauses itself on key / quota / rate-limit problems).
    """
    if not YT_ID_RE.match(video_id or ""):
        raise ShrutiError("not_youtube", f"{video_id!r} is not a YouTube video id")
    if not configured():
        raise ShrutiError("unavailable", "SHRUTI_API_KEY is not set")
    if not available():
        raise ShrutiError("unavailable", _S.reason or "paused")

    directory = directory or str(_cfg("DOWNLOAD_DIR", "downloads"))
    os.makedirs(directory, exist_ok=True)
    timeout = aiohttp.ClientTimeout(total=int(_cfg("SHRUTI_STREAM_TIMEOUT", 300) or 300) * (2 if video else 1),
                                    sock_connect=15, sock_read=90)
    last: ShrutiError | None = None

    for attempt in range(2):
        tmp = os.path.join(directory, f"{video_id}.shruti.part")
        try:
            session = _http()
            async with _sem:  # type: ignore[union-attr]
                async with session.get(
                    f"{base_url()}/download",
                    params={"url": video_id, "type": "video" if video else "audio", "api_key": _key()},
                    timeout=timeout,
                ) as resp:
                    if resp.status != 200:
                        try:
                            body = await resp.json(content_type=None)
                        except Exception:  # noqa: BLE001
                            body = None
                        detail = _detail(body)
                        code, pause = classify(resp.status, detail)
                        err = ShrutiError(code, detail or f"HTTP {resp.status}", resp.status)
                        await _on_error(err, pause)
                        # retry once ONLY for transient server errors; never for key / quota / rate problems
                        if code in ("download_failed", "unavailable") and attempt == 0 and available():
                            last = err
                            await asyncio.sleep(2)
                            continue
                        raise err
                    ctype = (resp.headers.get("Content-Type") or "").lower()
                    if ctype.startswith("text/") or "json" in ctype:
                        raise ShrutiError("download_failed", f"unexpected content-type {ctype}", resp.status)
                    ext = pick_ext(resp.headers.get("Content-Disposition"), ctype, video)
                    expected, written = resp.content_length, 0
                    async with aiofiles.open(tmp, "wb") as f:
                        async for chunk in resp.content.iter_chunked(131072):
                            await f.write(chunk)
                            written += len(chunk)
            if expected and written != expected:
                raise ShrutiError("download_failed", f"incomplete download ({written} of {expected} bytes)")
            if written < 8192:
                raise ShrutiError("download_failed", f"file too small ({written} bytes)")
            from ShizuMusic.utils.mediacheck import sniff
            good, why = sniff(tmp)
            if not good:
                raise ShrutiError("download_failed", f"downloaded data is not media ({why})")
            final = os.path.join(directory, f"{video_id}.{ext}")
            os.replace(tmp, final)
            _note_success()
            return final
        except ShrutiError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as e:
            last = ShrutiError("network", _scrub(f"{type(e).__name__}"))
            if attempt == 0:
                await asyncio.sleep(2)
                continue
            await _on_error(last, 0)
            raise last from None
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    assert last is not None
    raise last


# ── key check / health (used by /api test) ────────────────────────────────────

async def health() -> tuple[bool, str]:
    try:
        async with _http().get(f"{base_url()}/health", timeout=aiohttp.ClientTimeout(total=10)) as r:
            return r.status == 200, f"HTTP {r.status}"
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__


async def check_key() -> tuple[bool, str]:
    """
    Is the key accepted?  Uses the free /autoplay endpoint, which is NOT counted against the quota.
    One request only; a rejected key pauses the engine (no repeated attempts).
    """
    if not configured():
        return False, "SHRUTI_API_KEY is not set"
    try:
        async with _http().get(
            f"{base_url()}/autoplay", params={"video_id": "dQw4w9WgXcQ", "api_key": _key()},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as r:
            if r.status == 200:
                return True, "key accepted"
            try:
                detail = _detail(await r.json(content_type=None))
            except Exception:  # noqa: BLE001
                detail = ""
            code, pause = classify(r.status, detail)
            await _on_error(ShrutiError(code, detail or f"HTTP {r.status}", r.status), pause)
            return False, f"{code}: {detail or 'HTTP ' + str(r.status)}"
    except Exception as e:  # noqa: BLE001
        return False, _scrub(type(e).__name__)


def status_lines() -> list[str]:
    now = time.time()
    if not configured():
        state = "not configured ⛔ (set SHRUTI_API_KEY)"
    elif mode() == "off":
        state = "switched off ⛔"
    elif now < _S.disabled_until:
        state = f"paused {int(_S.disabled_until - now)}s ⏸ — {_S.reason}"
    else:
        state = "ready ✅"
    return [
        f"State: {state}",
        f"Mode: {mode()}  ·  URL: {base_url()}",
        f"Downloads today (since this restart): {_S.used_today}  ·  quota resets in {seconds_until_quota_reset() // 3600} h (midnight IST)",
    ]
