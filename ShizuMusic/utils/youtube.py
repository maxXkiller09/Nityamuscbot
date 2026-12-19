# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio
import logging
import os
import re
from typing import Union

import aiofiles
import aiohttp
import yt_dlp
from py_yt import Playlist, VideosSearch
from pyrogram.enums import MessageEntityType
from pyrogram.types import Message
from config import *
from ShizuMusic.utils.formatters import sec_to_iso
from ShizuMusic.utils import melody, shruti

logger = logging.getLogger(__name__)

_file_cache: dict[str, str] = {}


# ═════════════════════════════════════════════════════════════════════════════
# INTERNAL HELPERS
# ═════════════════════════════════════════════════════════════════════════════

def _extract_video_id(url: str) -> str:
    """Extract the track id from a YouTube URL, a JioSaavn song URL (-> sv_<token>) or a bare id."""
    sv = melody.id_from_url(url)
    if sv:
        return sv
    if melody.is_saavn_id((url or "").strip()):
        return url.strip()
    if "v=" in url:
        return url.split("v=")[-1].split("&")[0]
    if "youtu.be/" in url:
        return url.split("youtu.be/")[-1].split("?")[0]
    return url


def _cleanup(path: str) -> None:
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def time_to_seconds(time) -> int:
    """Convert M:SS or H:MM:SS string to total seconds."""
    stringt = str(time)
    return sum(int(x) * 60 ** i for i, x in enumerate(reversed(stringt.split(":"))))


def _shruti_enabled() -> bool:
    """ShrutiAPI (api.shrutibots.in) is used only when a real key is configured and it is not switched off."""
    return shruti.configured() and shruti.mode() != "off"


def _ytdlp_enabled() -> bool:
    """yt-dlp is blocked by YouTube on cloud servers ("Sign in to confirm you're not a bot"): off unless asked for."""
    import config as _config
    return str(getattr(_config, "YTDLP_FALLBACK", 0)).strip().lower() in ("1", "true", "yes", "on")


def _engines_for(video_id: str, video: bool = False) -> list[str]:
    """
    Which engines may serve this id, in order.
      sv_… (JioSaavn)  -> the music API only (the only engine that has them)
      YouTube ids      -> YT_ENGINES, default "shruti,melody": ShrutiAPI returns the EXACT YouTube song;
                          the music API cannot reach YouTube itself, so it comes second.
    MELODY_MODE=only keeps everything on the music API.
    """
    import config as _config
    if melody.is_saavn_id(video_id) or (melody.mode() == "only" and melody.configured()):
        return ["melody"]
    order = [e.strip().lower() for e in str(getattr(_config, "YT_ENGINES", "shruti,melody")).split(",")]
    order = [e for e in order if e in ("shruti", "melody")]
    return order or ["shruti", "melody"]


_COOKIES_FILE = os.getenv("YT_COOKIES_FILE", "cookies.txt")

# yt-dlp is run in a worker thread; never let one stuck download hang a song forever.
YTDLP_TIMEOUT = int(os.getenv("YTDLP_TIMEOUT", "240"))

# Extra YouTube "player clients" tried when the default attempt fails.
# YouTube changes what works all the time, so this is configurable without code edits:
#     YT_PLAYER_CLIENTS=tv,web_safari,mweb
_FALLBACK_CLIENTS = [c.strip() for c in os.getenv("YT_PLAYER_CLIENTS", "tv,web_safari,mweb").split(",") if c.strip()]

# ── one download per file at a time ───────────────────────────────────────────
# Two chats asking for the same song (or the "preload next song" task racing a
# normal play) used to download the same file twice into the same path, and a
# half-written file could be picked up as a finished cache hit.
_dl_locks: dict[str, asyncio.Lock] = {}


def _lock_for(key: str) -> asyncio.Lock:
    if len(_dl_locks) > 400:  # forget idle locks so the dict can't grow forever
        for k in [k for k, v in _dl_locks.items() if not v.locked()]:
            _dl_locks.pop(k, None)
    return _dl_locks.setdefault(key, asyncio.Lock())


def _final_replace(tmp: str, final: str) -> bool:
    """Atomically publish a finished download (only complete files ever get the final name)."""
    try:
        if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
            os.replace(tmp, final)
            return True
    except Exception as e:
        logger.error(f"[download] could not finalise {final}: {e}")
    _cleanup(tmp)
    return False


def _ytdlp_base_opts() -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "geo_bypass": True,
        "nocheckcertificate": True,
        "retries": 3,
        "socket_timeout": 20,
    }
    if os.path.exists(_COOKIES_FILE):
        opts["cookiefile"] = _COOKIES_FILE
    return opts


_avoid_melody: set[str] = set()      # ids whose API download was unreadable -> use other sources


def _valid_media(path: str) -> bool:
    """Real-signature check; a file that is not media is deleted so it can never be reused."""
    from ShizuMusic.utils.mediacheck import sniff
    ok, why = sniff(path)
    if not ok:
        logger.warning(f"[download] {os.path.basename(path)} is not valid media ({why}) — deleting it")
        _cleanup(path)
    return ok


def _find_cached(video_id: str, exts: tuple) -> str | None:
    for ext in exts:
        fp = os.path.join(DOWNLOAD_DIR, f"{video_id}.{ext}")
        if os.path.exists(fp) and os.path.getsize(fp) > 0 and _valid_media(fp):
            return fp
    return None


def purge_media(url: str, video: bool = False) -> None:
    """Forget (and delete) every local file for a song; its next download skips the music API."""
    vid = _extract_video_id(url)
    _file_cache.pop(url, None)
    for ext in ("mp3", "m4a", "webm", "opus", "mp4", "mkv"):
        fp = os.path.join(DOWNLOAD_DIR, f"{vid}.{ext}")
        if os.path.exists(fp):
            _cleanup(fp)
    _avoid_melody.add(vid)


async def _ytdlp_download(video_id: str, video: bool = False) -> str | None:
    """Fallback downloader (no API key needed). Returns local path or None."""
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    url = melody.saavn_page_url(video_id) if melody.is_saavn_id(video_id) else f"https://www.youtube.com/watch?v={video_id}"

    if video:
        fmt = "best[height<=720][ext=mp4]/best[height<=720]/best"
    else:
        fmt = "bestaudio[ext=m4a]/bestaudio/best"

    def _run(clients: list[str] | None) -> str | None:
        opts = _ytdlp_base_opts()
        opts.update({
            "format": fmt,
            "outtmpl": os.path.join(DOWNLOAD_DIR, f"{video_id}.%(ext)s"),
            "concurrent_fragment_downloads": 4,
        })
        if clients:
            opts["extractor_args"] = {"youtube": {"player_client": clients}}
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = ydl.prepare_filename(info)
            return path if os.path.exists(path) else None

    # attempt 1 = yt-dlp defaults, then every configured fallback client
    attempts: list[list[str] | None] = [None] + ([_FALLBACK_CLIENTS] if _FALLBACK_CLIENTS else [])
    for n, clients in enumerate(attempts, start=1):
        try:
            path = await asyncio.wait_for(asyncio.to_thread(_run, clients), timeout=YTDLP_TIMEOUT)
            if path and os.path.getsize(path) > 0:
                return path
        except asyncio.TimeoutError:
            logger.error(f"[yt-dlp] attempt {n} timed out after {YTDLP_TIMEOUT}s for {video_id}")
        except Exception as e:
            logger.error(f"[yt-dlp] attempt {n} failed for {video_id}: {e}")
    return None


# ═════════════════════════════════════════════════════════════════════════════
# DOWNLOAD HELPERS (Shruti API first, yt-dlp fallback)
# ═════════════════════════════════════════════════════════════════════════════

async def _melody_fetch(video_id: str, video: bool) -> str | None:
    """
    Your own API first.  Returns the local path, or None to continue with the other
    sources.  In MELODY_MODE=only there is no fallback: a failure raises a clear error.
    """
    only = melody.mode() == "only" and melody.configured()
    kind = "v" if video else "a"
    if video_id in _avoid_melody and not only:
        return None                      # the API's file for this song was unreadable earlier
    if not only and not melody.available_for(video_id, kind):
        return None                      # e.g. the API recently said it cannot reach YouTube
    if not melody.available(kind):
        if only:
            raise Exception(f"Music API unavailable ({melody._S.reason or 'paused'})")
        return None
    if not melody.is_api_id(video_id) or (video and melody.is_saavn_id(video_id)):
        return None
    try:
        path = await melody.fetch(video_id, video=video, directory=DOWNLOAD_DIR)
        logger.info(f"[melody] {'video' if video else 'audio'} ready: {os.path.basename(path)}")
        return path
    except melody.MelodyError as e:
        logger.warning(f"[melody] {video_id}: {e}")
        if only:
            raise Exception(f"Music API: {e.user_text}") from None
        return None


_bg_tasks: set = set()


async def _bg_download(url: str) -> None:
    try:
        await resolve_stream(url)
    except Exception as e:  # noqa: BLE001
        logger.debug(f"[play] background download of {url} failed: {e}")


async def resolve_fast(url: str, video: bool = False) -> str:
    """
    Fastest way to START playing.  Returns a local file when one exists; otherwise the music API's
    signed stream URL (ffmpeg plays it while it downloads) and a background task saves the file for
    seek / effects / replay / the next-song preload.  Anything unusual falls back to the normal
    full download (`resolve_stream`).
    """
    if video or os.path.isfile(url):
        return await resolve_stream(url, video=video)
    video_id = _extract_video_id(url)

    cached = _file_cache.get(url)
    if cached and os.path.exists(cached) and _valid_media(cached):
        return cached
    hit = _find_cached(video_id, ("mp3", "m4a", "webm", "opus"))
    if hit:
        _file_cache[url] = hit
        return hit

    if (not melody.is_saavn_id(video_id) or video_id in _avoid_melody
            or not melody.available_for(video_id, "a")):
        return await resolve_stream(url)
    try:
        playable = await melody.resolve(track_id=video_id)     # usually cached from the search call
    except melody.MelodyError as e:
        logger.info(f"[play] no stream link for {video_id} ({e.code}) — normal download")
        return await resolve_stream(url)

    task = asyncio.create_task(_bg_download(url))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)
    logger.info(f"[play] {video_id}: streaming from the music API while the file downloads")
    return playable.stream_url


_notes_var: "contextvars.ContextVar[list | None]" = __import__("contextvars").ContextVar("dl_notes", default=None)


def _note(text: str) -> None:
    notes = _notes_var.get()
    if notes is not None:
        notes.append(text)


async def _shruti_fetch(video_id: str, video: bool) -> str | None:
    """ShrutiAPI: the exact YouTube song.  Returns the path, or None (the reason goes to the log and the notes)."""
    if melody.is_saavn_id(video_id) or not _shruti_enabled():
        return None
    if not shruti.available():
        _note(f"ShrutiAPI paused ({shruti._S.reason or 'paused'})")
        return None
    try:
        path = await shruti.fetch(video_id, video=video, directory=DOWNLOAD_DIR)
        logger.info(f"[shruti] {'video' if video else 'audio'} ready: {os.path.basename(path)}")
        return path
    except shruti.ShrutiError as e:
        logger.warning(f"[shruti] {video_id}: {shruti._scrub(e)}")
        _note(e.user_text)
        return None


async def _fetch_engines(video_id: str, video: bool) -> str | None:
    """Try each engine in order.  Returns a path; raises with the reasons when none worked."""
    notes: list[str] = []
    token = _notes_var.set(notes)
    try:
        for engine in _engines_for(video_id, video):
            got = await (_shruti_fetch(video_id, video) if engine == "shruti" else _melody_fetch(video_id, video))
            if got:
                return got
            if engine == "melody" and melody.configured() and melody.mode() != "off":
                notes.append(f"music API: {melody._S.reason or 'no result'}")
        if _ytdlp_enabled():
            return await _ytdlp_download(video_id, video=video)
        raise Exception("; ".join(dict.fromkeys(notes)) or "no download engine is available "
                        "(set SHRUTI_API_KEY and/or MELODY_API_URL + MELODY_API_KEY)")
    finally:
        _notes_var.reset(token)


async def download_song(link: str) -> str:
    """Download audio through the engines (ShrutiAPI / music API).  Returns the local path."""
    video_id = _extract_video_id(link)
    if not video_id or len(video_id) < 3:
        return None

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    async with _lock_for(f"a:{video_id}"):
        # Disk cache (checked again inside the lock: another task may have just finished it)
        cached = _find_cached(video_id, ("mp3", "m4a", "webm", "opus"))
        if cached:
            return cached
        return await _fetch_engines(video_id, video=False)


async def download_video(link: str) -> str:
    """Download video through the engines.  Returns the local path."""
    video_id = _extract_video_id(link)
    if not video_id or len(video_id) < 3:
        return None

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    async with _lock_for(f"v:{video_id}"):
        cached = _find_cached(video_id, ("mp4", "mkv", "webm"))
        if cached:
            return cached
        return await _fetch_engines(video_id, video=True)


# ═════════════════════════════════════════════════════════════════════════════
# PUBLIC — STREAM RESOLVER (backward-compatible)
# ═════════════════════════════════════════════════════════════════════════════

async def resolve_stream(url: str, video: bool = False) -> str:
    """Resolve a YouTube URL or video ID to a local media file path."""
    # Already a local file (e.g. Telegram audio download)
    if os.path.exists(url) and os.path.isfile(url):
        return url

    # In-memory cache
    if url in _file_cache and os.path.exists(_file_cache[url]) and _valid_media(_file_cache[url]):
        logger.info("[shruti] Cache hit")
        return _file_cache[url]
    _file_cache.pop(url, None)

    video_id = _extract_video_id(url)

    # Disk cache
    exts   = ("mp4", "mkv", "webm") if video else ("mp3", "m4a", "webm", "opus")
    cached = _find_cached(video_id, exts)
    if cached:
        _file_cache[url] = cached
        return cached

    logger.info(f"[download] Downloading: {video_id} ({'video' if video else 'audio'})")
    downloaded = await (download_video(url) if video else download_song(url))
    if downloaded and not _valid_media(downloaded):
        # finished but not media (error page / truncated): retry once, skipping the music API
        _avoid_melody.add(video_id)
        downloaded = await (download_video(url) if video else download_song(url))
        if downloaded and not _valid_media(downloaded):
            downloaded = None
    if downloaded:
        _file_cache[url] = downloaded
        logger.info(f"[download] Done — {os.path.getsize(downloaded) // 1024} KB")
        return downloaded

    raise Exception("Download failed. Check the log for details.")


# ═════════════════════════════════════════════════════════════════════════════
# PUBLIC — YOUTUBE SEARCH / METADATA
# ═════════════════════════════════════════════════════════════════════════════

async def search_yt(query: str, video: bool = False):
    """Search for a track or playlist. Returns metadata tuple or playlist dict.

    Plain text (and JioSaavn links) go to your music API first — ONE call returns the
    metadata and the stream link.  Video requests, YouTube links, playlists, and any API
    problem use the original YouTube search.
    """
    q_low = query.strip().lower()
    plain_text = not q_low.startswith(("http://", "https://"))
    if not video and (plain_text or melody.id_from_url(query)) and melody.search_enabled():
        try:
            t = await melody.quick_track(query.strip())
            return (t.bot_url, t.display_title, sec_to_iso(t.duration or 0), t.thumbnail)
        except melody.MelodyError as e:
            logger.warning(f"[melody] search '{query[:40]}': {e}")
            if melody.mode() == "only":
                raise Exception(e.user_text) from None


    # ── Playlist ──────────────────────────────────────────────────────────────
    if "playlist?list=" in query or "&list=" in query:
        pl   = await Playlist.get(query)
        vids = pl.get("videos") or []
        if not vids:
            raise Exception("ᴩʟᴀʏʟɪsᴛ ɪs ᴇᴍᴩᴛʏ")

        items = []
        for v in vids:
            raw = v.get("duration", {})
            if isinstance(raw, dict):
                try:
                    secs = int(raw.get("secondsText", 0))
                except Exception:
                    secs = 0
            else:
                try:
                    secs = int(raw)
                except Exception:
                    secs = 0

            thumbs = v.get("thumbnails") or []
            thumb  = thumbs[0].get("url", "").split("?")[0] if thumbs else ""
            items.append({
                "link":      f"https://www.youtube.com/watch?v={v['id']}",
                "title":     v.get("title", "Unknown"),
                "duration":  sec_to_iso(secs),
                "thumbnail": thumb,
            })
        return {"playlist": items}

    # ── Single video search ───────────────────────────────────────────────────
    search  = VideosSearch(query, limit=1)
    results = await search.next()
    lst     = results.get("result", [])
    if not lst:
        raise Exception("ɴᴏ ʀᴇsᴜʟᴛs ғᴏᴜɴᴅ")

    r     = lst[0]
    url   = r.get("link") or f"https://www.youtube.com/watch?v={r['id']}"
    title = r.get("title", "Unknown")
    thumb = (r.get("thumbnails") or [{}])[0].get("url", "").split("?")[0]
    dur   = r.get("duration") or "0:00"

    parts = [int(x) for x in dur.split(":")]
    secs  = (
        parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 3
        else parts[0] * 60 + parts[1]
    )
    return (url, title, sec_to_iso(secs), thumb)


async def search_yt_many(query: str, limit: int = 5, source: str = "auto") -> list[dict]:
    """
    Top results for the /search picker (your music API first, YouTube as fallback).
    Each item: {url, title, duration_seconds, duration, thumbnail, channel}.
    Live streams (no duration) are left out because they cannot be downloaded.
    source="youtube" skips the API (used by the mini app, which works with YouTube ids).
    """
    if source == "auto" and melody.search_enabled():
        try:
            tracks = await melody.search_many(query, max(1, min(limit, 10)))
            if tracks:
                return [{
                    "url": t.bot_url, "title": t.display_title,
                    "duration_seconds": int(t.duration or 0), "duration": melody._hms(t.duration),
                    "thumbnail": t.thumbnail, "channel": t.artist or "",
                } for t in tracks]
        except melody.MelodyError as e:
            logger.warning(f"[melody] search list '{query[:40]}': {e}")
            if melody.mode() == "only":
                raise Exception(e.user_text) from None
    search = VideosSearch(query, limit=max(1, min(limit, 10)))
    results = await search.next()
    out: list[dict] = []
    for r in results.get("result", []) or []:
        dur = r.get("duration")
        if not dur:
            continue
        try:
            secs = time_to_seconds(dur)
        except Exception:
            continue
        if secs <= 0:
            continue
        thumbs = r.get("thumbnails") or [{}]
        channel = r.get("channel") or {}
        out.append({
            "url":              r.get("link") or f"https://www.youtube.com/watch?v={r.get('id')}",
            "title":            r.get("title", "Unknown"),
            "duration_seconds": secs,
            "duration":         dur,
            "thumbnail":        (thumbs[0].get("url", "") or "").split("?")[0],
            "channel":          channel.get("name", "") if isinstance(channel, dict) else "",
        })
    return out


# ═════════════════════════════════════════════════════════════════════════════
# PUBLIC — YouTubeAPI CLASS (full-featured, from Youtube5 style)
# ═════════════════════════════════════════════════════════════════════════════

class YouTubeAPI:
    def __init__(self):
        self.base     = "https://www.youtube.com/watch?v="
        self.regex    = r"(?:youtube\.com|youtu\.be)"
        self.status   = "https://www.youtube.com/oembed?url="
        self.listbase = "https://youtube.com/playlist?list="
        self.reg      = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_link(self, link: str, videoid) -> str:
        return (self.base + link) if videoid else link

    def _strip_extra(self, link: str) -> str:
        return link.split("&")[0] if "&" in link else link

    # ── Public methods ────────────────────────────────────────────────────────

    async def exists(self, link: str, videoid: Union[bool, str] = None) -> bool:
        if videoid:
            link = self.base + link
        return bool(re.search(self.regex, link))

    async def url(self, message_1: Message) -> Union[str, None]:
        messages = [message_1]
        if message_1.reply_to_message:
            messages.append(message_1.reply_to_message)
        for message in messages:
            if message.entities:
                for entity in message.entities:
                    if entity.type == MessageEntityType.URL:
                        text = message.text or message.caption
                        return text[entity.offset: entity.offset + entity.length]
            elif message.caption_entities:
                for entity in message.caption_entities:
                    if entity.type == MessageEntityType.TEXT_LINK:
                        return entity.url
        return None

    async def details(self, link: str, videoid: Union[bool, str] = None):
        link = self._strip_extra(self._build_link(link, videoid))
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            title        = result["title"]
            duration_min = result["duration"]
            thumbnail    = result["thumbnails"][0]["url"].split("?")[0]
            vidid        = result["id"]
            duration_sec = int(time_to_seconds(duration_min)) if duration_min else 0
        return title, duration_min, duration_sec, thumbnail, vidid

    async def title(self, link: str, videoid: Union[bool, str] = None) -> str:
        link = self._strip_extra(self._build_link(link, videoid))
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["title"]

    async def duration(self, link: str, videoid: Union[bool, str] = None) -> str:
        link = self._strip_extra(self._build_link(link, videoid))
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["duration"]

    async def thumbnail(self, link: str, videoid: Union[bool, str] = None) -> str:
        link = self._strip_extra(self._build_link(link, videoid))
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            return result["thumbnails"][0]["url"].split("?")[0]

    async def video(self, link: str, videoid: Union[bool, str] = None):
        link = self._strip_extra(self._build_link(link, videoid))
        try:
            downloaded_file = await download_video(link)
            if downloaded_file:
                return 1, downloaded_file
            return 0, "Video download failed"
        except Exception as e:
            return 0, f"Video download error: {e}"

    async def playlist(
        self, link: str, limit: int, user_id, videoid: Union[bool, str] = None
    ) -> list:
        if videoid:
            link = self.listbase + link
        link = self._strip_extra(link)
        try:
            plist = await Playlist.get(link)
        except Exception:
            return []
        videos = plist.get("videos") or []
        ids = []
        for data in videos[:limit]:
            if not data:
                continue
            vid = data.get("id")
            if not vid:
                continue
            ids.append(vid)
        return ids

    async def track(self, link: str, videoid: Union[bool, str] = None):
        link = self._strip_extra(self._build_link(link, videoid))
        results = VideosSearch(link, limit=1)
        for result in (await results.next())["result"]:
            title        = result["title"]
            duration_min = result["duration"]
            vidid        = result["id"]
            yturl        = result["link"]
            thumbnail    = result["thumbnails"][0]["url"].split("?")[0]
        track_details = {
            "title":        title,
            "link":         yturl,
            "vidid":        vidid,
            "duration_min": duration_min,
            "thumb":        thumbnail,
        }
        return track_details, vidid

    async def formats(self, link: str, videoid: Union[bool, str] = None):
        link = self._strip_extra(self._build_link(link, videoid))
        ytdl_opts = {"quiet": True}
        ydl = yt_dlp.YoutubeDL(ytdl_opts)
        with ydl:
            formats_available = []
            r = ydl.extract_info(link, download=False)
            for fmt in r["formats"]:
                try:
                    if "dash" not in str(fmt["format"]).lower():
                        formats_available.append(
                            {
                                "format":      fmt["format"],
                                "filesize":    fmt.get("filesize"),
                                "format_id":   fmt["format_id"],
                                "ext":         fmt["ext"],
                                "format_note": fmt["format_note"],
                                "yturl":       link,
                            }
                        )
                except Exception:
                    continue
        return formats_available, link

    async def slider(
        self, link: str, query_type: int, videoid: Union[bool, str] = None
    ):
        link = self._strip_extra(self._build_link(link, videoid))
        a      = VideosSearch(link, limit=10)
        result = (await a.next()).get("result")
        title        = result[query_type]["title"]
        duration_min = result[query_type]["duration"]
        vidid        = result[query_type]["id"]
        thumbnail    = result[query_type]["thumbnails"][0]["url"].split("?")[0]
        return title, duration_min, thumbnail, vidid

    async def download(
        self,
        link: str,
        mystic,
        video:     Union[bool, str] = None,
        videoid:   Union[bool, str] = None,
        songaudio: Union[bool, str] = None,
        songvideo: Union[bool, str] = None,
        format_id: Union[bool, str] = None,
        title:     Union[bool, str] = None,
    ):
        if videoid:
            link = self.base + link
        try:
            if video:
                downloaded_file = await download_video(link)
            else:
                downloaded_file = await download_song(link)
            if downloaded_file:
                return downloaded_file, True
            return None, False
        except Exception:
            return None, False
