# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------
"""
Player core.

Behaviour
─────────
• Every song that starts gets its OWN new "Now Playing" post: a random custom
  video (falls back to the song banner, then plain text) +
  caption (title, duration, requester, next up) + control buttons. The post of
  the previous song is deleted, so the chat never fills up with dead players.
• A song requested while something is playing is added to the queue and gets
  its own "Added to queue" post (banner, title, queue #N, requested by, ETA).
  That post is removed automatically when the song starts.
• The progress bar lives in the button row and is edited every few seconds.
  It freezes while paused and follows seeks.
• queue[0] is always the song that is playing right now.
"""

import asyncio
import json
import os
import random
import time
import uuid
from html import escape

from ntgcalls import TelegramServerError
from pyrogram.enums import ParseMode
from pyrogram.errors import FloodWait, MessageNotModified
from pyrogram.raw.functions.phone import CreateGroupCall
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from pytgcalls.exceptions import NoActiveGroupCall
from pytgcalls.types import AudioQuality, MediaStream, VideoQuality

import config
from ShizuMusic.utils.buttons import btn
from ShizuMusic import LOGGER, assistant, bot, call_py
from ShizuMusic.core.queue import (
    get_queue,
    peek_current,
    peek_next,
    pop_current,
    queue_size,
    remove_from_queue,
)
from ShizuMusic.utils.formatters import fmt_time, parse_dur, progress_bar, short
from ShizuMusic.utils.media import has_rich_file_id, kick_warm, pick_player_video, send_rich_media_post, send_video_post
from ShizuMusic.utils import rich as _rich
from ShizuMusic.utils import screens as _screens
from ShizuMusic.utils.thumbnail import get_banner
from ShizuMusic.utils.ui import loop_label, player_caption, queue_caption, safe_url
from ShizuMusic.utils.youtube import purge_media, resolve_fast, resolve_stream

# ── Per-chat state ────────────────────────────────────────────────────────────
_player_messages: dict[int, Message] = {}      # chat_id -> current player post
_progress_tasks:  dict[int, asyncio.Task] = {}
_clock:           dict[int, dict] = {}         # playback clock (start / offset / paused_at)
_loop:            dict[int, int] = {}          # 0 off · N>0 replays left · -1 forever
_locks:           dict[int, asyncio.Lock] = {}
_preloading:      set[str] = set()


def new_song_id() -> str:
    return uuid.uuid4().hex[:8]


def chat_lock(chat_id: int) -> asyncio.Lock:
    return _locks.setdefault(int(chat_id), asyncio.Lock())


# ═════════════════════════════════════════════════════════════════════════════
# PLAYBACK CLOCK  (position that survives pause / resume / seek)
# ═════════════════════════════════════════════════════════════════════════════

def set_position(chat_id: int, offset: float = 0) -> None:
    _clock[chat_id] = {"start": time.time(), "offset": float(offset), "paused_at": None}


def get_position(chat_id: int) -> int:
    st = _clock.get(chat_id)
    if not st:
        return 0
    ref = st["paused_at"] or time.time()
    return int(st["offset"] + (ref - st["start"]))


def is_paused(chat_id: int) -> bool:
    st = _clock.get(chat_id)
    return bool(st and st["paused_at"])


async def pause_playback(chat_id: int) -> None:
    await call_py.pause(chat_id)
    st = _clock.get(chat_id)
    if st and not st["paused_at"]:
        st["paused_at"] = time.time()
    await refresh_player(chat_id)


async def resume_playback(chat_id: int) -> None:
    await call_py.resume(chat_id)
    st = _clock.get(chat_id)
    if st and st["paused_at"]:
        st["start"] += time.time() - st["paused_at"]
        st["paused_at"] = None
    await refresh_player(chat_id)


# ── loop state ────────────────────────────────────────────────────────────────

def get_loop(chat_id: int) -> int:
    return _loop.get(chat_id, 0)


def set_loop(chat_id: int, value: int) -> None:
    if value == 0:
        _loop.pop(chat_id, None)
    else:
        _loop[chat_id] = value


# ═════════════════════════════════════════════════════════════════════════════
# SMALL HELPERS
# ═════════════════════════════════════════════════════════════════════════════

async def _safe_delete(msg) -> None:
    if msg is None:
        return
    try:
        await msg.delete()
    except Exception:
        pass


async def _delete_later(msg, seconds: int) -> None:
    await asyncio.sleep(seconds)
    await _safe_delete(msg)


async def _notify(chat_id: int, text: str, ttl: int = 20):
    """Small self-destructing status/error message."""
    try:
        m = await bot.send_message(
            chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True
        )
    except Exception:
        return None
    if ttl:
        asyncio.create_task(_delete_later(m, ttl))
    return m


def _song_seconds(song: dict) -> int:
    return int(song.get("duration_seconds") or parse_dur(str(song.get("duration", "0:00"))) or 0)


def estimate_wait(chat_id: int, index: int) -> str | None:
    """Time until queue[index] starts playing."""
    q = get_queue(chat_id)
    if not q or index < 1 or index >= len(q):
        return None
    remaining = max(0, _song_seconds(q[0]) - get_position(chat_id))
    remaining += sum(_song_seconds(s) for s in q[1:index])
    return fmt_time(remaining)


# ═════════════════════════════════════════════════════════════════════════════
# UI — keyboard, caption, sending / refreshing posts
# ═════════════════════════════════════════════════════════════════════════════

def build_kb(chat_id: int, song: dict) -> InlineKeyboardMarkup:
    """Compact reference-style player controls.

    Autoplay/Thumbnail from the reference are replaced with controls that
    this bot actually supports.
    """
    total = _song_seconds(song)
    elapsed = min(get_position(chat_id), total) if total else 0
    paused = is_paused(chat_id)

    from ShizuMusic.core.autoplay import is_autoplay
    rows = [
        [btn(progress_bar(elapsed, total), callback_data="noop", style="success")],
        [
            btn("▶", callback_data="resume", style="primary"),
            btn("Ⅱ", callback_data="pause", style="primary"),
            btn("↻", callback_data="loop", style="primary"),
            btn("⏭", callback_data="skip", style="primary"),
            btn("⏹", callback_data="stop", style="danger"),
        ],
        [
            btn("AUTOPLAY: YES" if is_autoplay(chat_id) else "AUTOPLAY: NO",
                callback_data="autoplay_status", style="success" if is_autoplay(chat_id) else "primary"),
            btn("SUPPORT", url=config.SUPPORT_GROUP, style="primary"),
        ],
        [
            btn("CLOSE", callback_data="close_player", style="danger"),
            btn("UPDATE", url=config.UPDATES_CHANNEL, style="primary"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def _caption(chat_id: int, song: dict) -> str:
    q = get_queue(chat_id)
    return player_caption(
        song,
        next_song=q[1] if len(q) > 1 else None,
        loop=get_loop(chat_id),
        paused=is_paused(chat_id),
        queue_len=max(0, len(q) - 1),
    )


def _has_media(msg) -> bool:
    """True when the post is a photo / video / animation (caption must be edited, not text)."""
    return any(getattr(msg, a, None) for a in ("photo", "video", "animation"))


async def _send_post(
    chat_id: int,
    caption: str,
    kb,
    banner=None,
    video: str | None = None,
    song: dict | None = None,
    label: str = "NOW PLAYING",
) -> Message | None:
    """
    Post with media. Order: custom video -> banner photo -> plain text,
    so a song never goes silent because one media step failed.
    """
    if video:
        try:
            return await send_video_post(
                chat_id, video, caption, kb,
                spoiler=bool(config.PLAYER_MEDIA_SPOILER),
            )
        except Exception as e:
            LOGGER.warning(f"[PLAYER] video post failed ({e}) — falling back to banner")
            if banner is None and song is not None:
                try:
                    banner = await get_banner(song, label)
                except Exception:
                    banner = None

    if banner:
        try:
            return await bot.send_photo(
                chat_id,
                banner,
                caption=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=kb,
            )
        except FloodWait as e:
            await asyncio.sleep(min(e.value, 10))
        except Exception as e:
            LOGGER.warning(f"[PLAYER] send_photo failed ({e}) — falling back to text")
    try:
        return await bot.send_message(
            chat_id, caption, parse_mode=ParseMode.HTML,
            reply_markup=kb, disable_web_page_preview=True,
        )
    except Exception as e:
        LOGGER.error(f"[PLAYER] could not send post: {e}")
        return None


# ── rich (Bot API 10.x) posts ─────────────────────────────────────────────────

def _rich_on() -> bool:
    return bool(getattr(config, "RICH_PLAYER", 1)) and _rich.rich_enabled()


def _player_body(chat_id: int, song: dict, custom: bool = True) -> list[dict]:
    q = get_queue(chat_id)
    return _screens.player_blocks(
        song,
        elapsed=get_position(chat_id),
        total=_song_seconds(song),
        paused=is_paused(chat_id),
        loop=get_loop(chat_id),
        next_song=q[1] if len(q) > 1 else None,
        queue_len=max(0, len(q) - 1),
        custom=custom,
        styles=_rich.button_styles(),
    )


async def _rich_player_post(chat_id: int, song: dict, banner, video):
    """Now-playing post as ONE rich message. Returns None -> caller uses the classic post."""
    if not _rich_on():
        return None

    async def _banner():
        return banner or await get_banner(song, "NOW PLAYING")

    try:
        return await send_rich_media_post(
            chat_id, lambda custom: _player_body(chat_id, song, custom),
            video=video, photo=_banner, allow_upload=False,
        )
    except Exception as e:  # noqa: BLE001
        LOGGER.warning(f"[PLAYER] rich post failed ({e}) — using the classic post")
        return None


def _queue_body(chat_id: int, song: dict, pos: int, custom: bool = True) -> list[dict]:
    return _screens.queue_blocks(
        song, pos, estimate_wait(chat_id, pos), custom=custom, styles=_rich.button_styles()
    )


async def _rich_queue_post(chat_id: int, song: dict, pos: int):
    if not _rich_on():
        return None
    video = pick_player_video() if config.QUEUE_POST_USES_VIDEO else None

    async def _banner():
        return await get_banner(song, "QUEUED")

    try:
        return await send_rich_media_post(
            chat_id, lambda custom: _queue_body(chat_id, song, pos, custom),
            video=video, photo=_banner, allow_upload=False,
        )
    except Exception as e:  # noqa: BLE001
        LOGGER.warning(f"[PLAYER] rich queue post failed ({e}) — using the classic post")
        return None


def _media_prefix(msg) -> list[dict] | None:
    """Media block that keeps the image/video when a rich post is edited (by file_id)."""
    if not getattr(msg, "had_media", False):
        return []
    media = getattr(msg, "media", None) or {}
    if not media.get("file_id"):
        return None            # cannot re-attach the media without re-uploading
    return [_screens.media_block(media["kind"], media["file_id"])]


_warned_no_fid = False


async def _refresh_rich(chat_id: int, msg, body: list[dict]) -> bool:
    global _warned_no_fid
    prefix = _media_prefix(msg)
    if prefix is None:
        if not _warned_no_fid:
            _warned_no_fid = True
            LOGGER.warning("[PLAYER] Telegram did not return a media file_id — "
                           "live progress is paused for rich posts")
        return True
    try:
        await msg.edit_blocks(prefix + body, media_keep=getattr(msg, "media", None))
        return True
    except _rich.BotApiError as e:
        d = e.description.lower()
        if e.code == 429:
            await asyncio.sleep(min(int(e.retry_after or 3), 15))
            return True
        if "message to edit not found" in d or "message_id_invalid" in d or "can't be edited" in d:
            return False
        LOGGER.debug(f"[PLAYER] rich refresh failed: {e}")
        return True


async def refresh_player(chat_id: int, caption: bool = True) -> bool:
    """
    Re-render the current player post. caption=False only updates the buttons
    (used for the progress bar — much lighter than editing the caption).
    Returns False if the post no longer exists.
    """
    msg = _player_messages.get(chat_id)
    song = peek_current(chat_id)
    if not msg or not song:
        return False

    if getattr(msg, "rich", False):
        return await _refresh_rich(chat_id, msg, _player_body(chat_id, song, getattr(msg, "custom", True)))

    kb = build_kb(chat_id, song)
    try:
        if not caption:
            await bot.edit_message_reply_markup(chat_id, msg.id, reply_markup=kb)
        elif _has_media(msg):
            await bot.edit_message_caption(
                chat_id, msg.id, _caption(chat_id, song),
                parse_mode=ParseMode.HTML, reply_markup=kb,
            )
        else:
            await bot.edit_message_text(
                chat_id, msg.id, _caption(chat_id, song),
                parse_mode=ParseMode.HTML, reply_markup=kb,
                disable_web_page_preview=True,
            )
        return True
    except MessageNotModified:
        return True
    except FloodWait as e:
        await asyncio.sleep(min(e.value, 15))
        return True
    except Exception as e:
        err = str(e).upper()
        if "MESSAGE_ID_INVALID" in err or "MESSAGE_NOT_FOUND" in err or "MESSAGEIDINVALID" in err:
            return False
        LOGGER.debug(f"[PLAYER] refresh failed: {e}")
        return True


async def _progress_loop(chat_id: int, msg: Message) -> None:
    interval = max(5, int(config.PROGRESS_INTERVAL))
    try:
        while _player_messages.get(chat_id) is msg:
            await asyncio.sleep(interval)
            if _player_messages.get(chat_id) is not msg or not peek_current(chat_id):
                return
            if is_paused(chat_id):
                continue
            if not await refresh_player(chat_id, caption=False):
                return
    except asyncio.CancelledError:
        raise
    except Exception as e:
        LOGGER.debug(f"[PLAYER] progress loop stopped: {e}")


def _start_progress(chat_id: int, msg: Message) -> None:
    old = _progress_tasks.pop(chat_id, None)
    if old and not old.done():
        old.cancel()
    _progress_tasks[chat_id] = asyncio.create_task(_progress_loop(chat_id, msg))


# ── queue posts ───────────────────────────────────────────────────────────────

def _queue_kb(song: dict) -> InlineKeyboardMarkup:
    sid = song.get("id", "")
    return InlineKeyboardMarkup([[
        btn("Remove", callback_data=f"qrm|{sid}",style="danger"),
        btn("Play next", callback_data=f"qnext|{sid}",style="success"),
    ]])


async def send_queue_post(chat_id: int, song: dict, pos: int) -> Message | None:
    """
    'Added to queue' post for a song that has to wait.
    pos = index in the queue list, so pos=1 is the song right after the current one
    (shown to users as Queue #1).
    """
    song.setdefault("id", new_song_id())
    caption = queue_caption(song, pos, wait=estimate_wait(chat_id, pos))
    rich_msg = await _rich_queue_post(chat_id, song, pos)
    if rich_msg is not None:
        song["queue_msg"] = rich_msg
        song["_qcap"] = caption
        if pos == 1:
            asyncio.create_task(refresh_player(chat_id))
        return rich_msg
    if config.QUEUE_POST_USES_VIDEO:
        msg = await _send_post(
            chat_id, caption, _queue_kb(song),
            video=pick_player_video(), song=song, label="QUEUED",
        )
    else:
        banner = await get_banner(song, "QUEUED")
        msg = await _send_post(chat_id, caption, _queue_kb(song), banner)
    song["queue_msg"] = msg
    song["_qcap"] = caption
    # The "Next:" line on the player post may have changed.
    if pos == 1:
        asyncio.create_task(refresh_player(chat_id))
    return msg


async def refresh_queue_posts(chat_id: int, limit: int = 6) -> None:
    """Keep 'Queue #N' / ETA correct after the queue moved (first few posts only)."""
    q = get_queue(chat_id)
    for idx, song in enumerate(q[1:limit + 1], start=1):
        msg = song.get("queue_msg")
        if not msg:
            continue
        caption = queue_caption(song, idx, wait=estimate_wait(chat_id, idx))
        if caption == song.get("_qcap"):
            continue
        song["_qcap"] = caption
        if getattr(msg, "rich", False):
            prefix = _media_prefix(msg)
            if prefix is not None:
                try:
                    await msg.edit_blocks(
                        prefix + _queue_body(chat_id, song, idx, getattr(msg, "custom", True)),
                        media_keep=getattr(msg, "media", None),
                    )
                except Exception:  # noqa: BLE001
                    pass
            await asyncio.sleep(0.4)
            continue
        try:
            if _has_media(msg):
                await bot.edit_message_caption(
                    chat_id, msg.id, caption,
                    parse_mode=ParseMode.HTML, reply_markup=_queue_kb(song),
                )
            else:
                await bot.edit_message_text(
                    chat_id, msg.id, caption, parse_mode=ParseMode.HTML,
                    reply_markup=_queue_kb(song), disable_web_page_preview=True,
                )
        except FloodWait as e:
            await asyncio.sleep(min(e.value, 10))
        except Exception:
            pass
        await asyncio.sleep(0.4)


# ═════════════════════════════════════════════════════════════════════════════
# CLEANUP
# ═════════════════════════════════════════════════════════════════════════════

async def cleanup_chat(chat_id: int, dropped_songs=()) -> None:
    """Forget everything about a chat's session and delete its posts."""
    task = _progress_tasks.pop(chat_id, None)
    if task and not task.done():
        task.cancel()
    _clock.pop(chat_id, None)
    _loop.pop(chat_id, None)

    await _safe_delete(_player_messages.pop(chat_id, None))
    for s in dropped_songs:
        await _safe_delete(s.pop("queue_msg", None))


# ═════════════════════════════════════════════════════════════════════════════
# VOICE CHAT
# ═════════════════════════════════════════════════════════════════════════════

async def _ensure_vc(chat_id: int) -> bool:
    try:
        chat = await assistant.get_chat(int(chat_id))
        await assistant.invoke(
            CreateGroupCall(
                peer=await assistant.resolve_peer(chat.id),
                random_id=random.randint(10000, 99999),
            )
        )
        LOGGER.info(f"[VC] Created in {chat_id}")
        await asyncio.sleep(2)
        return True

    except TelegramServerError as e:
        LOGGER.error(f"[VC] TelegramServerError: {e}")
        await _notify(chat_id, f"<b>❍ VC start failed (Telegram server)</b>\n<code>{escape(str(e))[:200]}</code>")
        return False

    except Exception as e:
        err = str(e).lower()
        if "already" in err or "groupcall_already_started" in err:
            return True
        if "chat_admin_required" in err or "admin" in err:
            await _notify(
                chat_id,
                "<b>❍ Cannot start the voice chat</b>\n"
                "Make the assistant an admin with <b>Manage Video Chats</b> rights, "
                "or start the voice chat manually.",
            )
            return False
        LOGGER.error(f"[VC ERROR] {e}")
        await _notify(chat_id, f"<b>❍ VC start failed</b>\n<code>{escape(str(e))[:200]}</code>")
        return False


async def _start_stream(chat_id: int, media_path: str, is_video: bool) -> tuple[str, str | None]:
    """
    Start streaming. Returns (status, message):
      "ok"    – playing
      "skip"  – this file is bad, try the next queued song
      "abort" – voice chat / permission problem, nothing else will work
    """
    if is_video:
        stream = MediaStream(
            media_path,
            audio_parameters=AudioQuality.HIGH,
            video_parameters=VideoQuality.HD_720p,
        )
    else:
        stream = MediaStream(
            media_path,
            audio_parameters=AudioQuality.HIGH,
            video_flags=MediaStream.Flags.IGNORE,
        )

    for attempt in range(2):
        try:
            await call_py.play(chat_id, stream)
            return "ok", None

        except NoActiveGroupCall:
            if attempt == 0 and await _ensure_vc(chat_id):
                continue
            try:
                from ShizuMusic.utils.assistant import forget_assistant
                forget_assistant(chat_id)       # re-check membership on the next /play
            except Exception:  # noqa: BLE001
                pass
            return "abort", None

        except json.JSONDecodeError:
            # pytgcalls parses ffprobe's JSON output; empty output = ffprobe could not read the file
            return "badfile", None

        except ProcessLookupError:
            # pytgcalls' ffprobe check raced with the process exit — transient, try once more
            LOGGER.warning(f"[PLAY] ffprobe race for {media_path} (attempt {attempt + 1}) — retrying")
            if attempt == 0:
                await asyncio.sleep(1)
                continue
            return "skip", "<b>❍ Could not read this file</b>\n<code>ffprobe failed, skipping</code>"

        except TelegramServerError as e:
            LOGGER.error(f"[PLAY] TelegramServerError: {e}")
            return "abort", f"<b>❍ Playback failed (Telegram server)</b>\n<code>{escape(str(e))[:200]}</code>"

        except Exception as e:
            err = str(e).lower()

            LOGGER.exception(
                "[PLAY ERROR] call_py.play failed | "
                "chat_id=%s | attempt=%s | media=%s | error_type=%s",
                chat_id,
                attempt + 1,
                media_path,
                type(e).__name__,
            )

            vc_missing = any(x in err for x in (
                "groupcallnotfound",
                "not_in_group_call",
                "groupcall_forbidden",
                "not in group call",
                "no active group call",
            ))

            if vc_missing and attempt == 0:
                if await _ensure_vc(chat_id):
                    continue
                return "abort", None

            if "chat_admin_required" in err or "admin" in err:
                return "abort", (
                    "<b>❍ Voice chat permission missing</b>\n"
                    "Give the assistant <b>Manage Video Chats</b> admin rights."
                )

            return "skip", (
                "<b>❍ Playback failed</b>\n"
                f"<code>{escape(str(e) or type(e).__name__)[:200]}</code>"
            )


# ═════════════════════════════════════════════════════════════════════════════
# PRELOAD next song so there is no gap between tracks
# ═════════════════════════════════════════════════════════════════════════════

def _preload_next(chat_id: int) -> None:
    nxt = peek_next(chat_id)
    if not nxt:
        return
    url = str(nxt.get("url") or "")
    if not url or os.path.isfile(url) or url in _preloading:
        return

    async def _run() -> None:
        _preloading.add(url)
        try:
            await resolve_stream(url, video=bool(nxt.get("video")))
        except Exception:
            pass
        finally:
            _preloading.discard(url)

    asyncio.create_task(_run())


# ═════════════════════════════════════════════════════════════════════════════
# MAIN PLAY FUNCTION
# ═════════════════════════════════════════════════════════════════════════════

async def play_song(
    chat_id: int,
    message: Message | None = None,
    song: dict | None = None,   # kept for backwards compatibility — the queue head is always played
    replay: bool = False,
    _locked: bool = False,
) -> None:
    """
    Play the head of the queue.

    message – optional status message ("Processing…") that is removed once the
              new player post is up. Never the player post itself.
    replay  – loop mode: same song again, keep the existing post.
    """
    chat_id = int(chat_id)
    if _locked:
        await _play_locked(chat_id, message, replay)
        return
    async with chat_lock(chat_id):
        await _play_locked(chat_id, message, replay)


async def _play_locked(chat_id: int, status_msg: Message | None, replay: bool) -> None:
    first = True
    while True:
        song = peek_current(chat_id)
        if not song:
            await _end_session(chat_id, status_msg)
            return

        if (
            status_msg is not None
            and status_msg is not _player_messages.get(chat_id)
            and not _has_media(status_msg)
        ):
            try:
                await status_msg.edit_text(
                    f"<b>⏬ Preparing…</b>\n\n🎵 <b>{escape(short(str(song.get('title', '')), 60))}</b>",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

        result = await _play_one(chat_id, song, status_msg, replay and first)
        first = False

        if result == "ok":
            return
        if result == "abort":
            await _end_session(chat_id, status_msg)
            return
        # "skip": the bad song was already removed — loop on to the next one


async def _end_session(chat_id: int, status_msg) -> None:
    from ShizuMusic.core.call import leave_vc

    await _safe_delete(status_msg)
    await leave_vc(chat_id)


async def _play_one(chat_id: int, song: dict, status_msg, replay: bool) -> str:
    url = song.get("url")
    if not url:
        pop_current(chat_id)
        return "skip"

    is_video = bool(song.get("video"))
    title = escape(short(str(song.get("title", "?")), 45))

    # Pick the post media while the audio downloads: one of your custom videos
    # (all of them rotate), or — only if none are configured — the song banner.
    video = None if replay else pick_player_video()
    if video and _rich_on() and not has_rich_file_id(video):
        kick_warm(video)          # upload it in the background; this post uses the banner instead
        video = None
    banner_task = None
    if not replay and not video:
        banner_task = asyncio.create_task(get_banner(song, "NOW PLAYING"))

    # ── download / resolve ────────────────────────────────────────────────────
    try:
        # Start sooner: play straight from the music API's stream while the file downloads in the
        # background.  Effects (speed / bass) and video need the finished local file.
        fast = bool(getattr(config, "FAST_START", 1)) and (not is_video) and not _effects_on(chat_id)
        media_path = await (resolve_fast(url) if fast else resolve_stream(url, video=is_video))
    except Exception as e:
        LOGGER.error(f"[PLAY] download failed for {url}: {e}")
        if banner_task:
            banner_task.cancel()
        pop_current(chat_id)
        await _notify(
            chat_id,
            f"<b>❍ Download failed</b>\n🎵 <code>{title}</code>\n"
            f"<code>{escape(str(e))[:150]}</code>\n<i>Skipping…</i>",
        )
        return "skip"

    # ── auto effects (speed / bass) ───────────────────────────────────────────
    if not is_video:
        try:
            from ShizuMusic.modules.effects import maybe_apply_effects
            media_path = await maybe_apply_effects(chat_id, media_path)
        except Exception as fx_err:
            LOGGER.warning(f"[Effects] Skipped: {fx_err}")

    # ── player post: built IN PARALLEL with joining the voice chat / starting the stream ──────────
    post_task = None
    if not replay:
        set_position(chat_id, 0)
        post_task = asyncio.create_task(_make_post(chat_id, song, banner_task, video))
        post_task.add_done_callback(_swallow)

    # ── stream ────────────────────────────────────────────────────────────────
    status, err = await _start_stream(chat_id, media_path, is_video)
    if status == "badfile":
        # ffprobe printed nothing.  Is the FILE bad, or can ffprobe itself not run (missing library…)?
        from ShizuMusic.utils.mediacheck import is_tool_failure, probe
        _ok, why = await probe(media_path)
        LOGGER.error(f"[PLAY] unreadable media {media_path}: {why}")
        if is_tool_failure(why):
            # The song is fine — ffmpeg is broken.  Repair it now (library path, then a static build) and
            # retry the SAME media; downloading it again would change nothing.
            if await _heal_ffmpeg():
                status, err = await _start_stream(chat_id, media_path, is_video)
            if status == "badfile":
                await _alert_ffmpeg_down(why)
                status, err = "skip", (
                    "<b>❍ The audio engine (ffmpeg) is not working on this server</b>\n"
                    f"<code>{escape(why)[:150]}</code>\n<i>The owner has been notified.</i>"
                )
    if status == "badfile":
        try:
            purge_media(url, video=is_video)
            media_path = await resolve_stream(url, video=is_video)
            status, err = await _start_stream(chat_id, media_path, is_video)
        except Exception as e:  # noqa: BLE001
            LOGGER.error(f"[PLAY] re-download after unreadable file failed: {e}")
            status, err = "skip", None
        if status == "badfile":
            purge_media(url, video=is_video)
            status, err = "skip", (
                "<b>❍ This file could not be read</b>\n"
                f"<code>{escape(why)[:150]}</code>\n<i>Skipping…</i>"
            )
        elif status == "skip" and not err:
            err = "<b>❍ Playback failed</b>\n<code>could not fetch a readable copy</code>"
    if status != "ok":
        if banner_task and post_task is None:
            banner_task.cancel()
        await _discard_post(post_task)
        if err:
            await _notify(chat_id, err)
        if status == "skip":
            pop_current(chat_id)
        return status

    set_position(chat_id, 0)
    try:
        from ShizuMusic.modules.seek import set_seek_state
        set_seek_state(chat_id, 0)
    except Exception:
        pass

    # keep the chat's saved volume (a fresh stream can reset it)
    try:
        from ShizuMusic.modules.settings import reapply_volume_if_custom
        asyncio.create_task(reapply_volume_if_custom(chat_id))
    except Exception:
        pass

    # ── DB stats (not on loop repeats) ────────────────────────────────────────
    if not replay:
        try:
            from ShizuMusic.utils.history_db import record_play
            asyncio.create_task(record_play(chat_id, song))
        except Exception:
            pass
        # these are blocking MongoDB calls: run them in a thread so the event loop never waits for them
        asyncio.create_task(asyncio.to_thread(_record_stats, chat_id, song.get("requester_id")))

    # ── player post ───────────────────────────────────────────────────────────
    if post_task is not None:
        try:
            pmsg = await post_task
        except Exception as e:  # noqa: BLE001
            LOGGER.error(f"[PLAYER] early post failed: {e}")
            pmsg = None
        await _finish_post(chat_id, song, status_msg, pmsg)
    else:                                     # loop repeat: just refresh the existing post
        await _post_player(chat_id, song, status_msg, replay, None, video)

    _preload_next(chat_id)
    if not replay:
        asyncio.create_task(refresh_queue_posts(chat_id))
        _log_now_playing(chat_id, song)
    return "ok"


_heal_lock = None
_heal_state = {"at": 0.0, "ok": False}


async def _heal_ffmpeg() -> bool:
    """
    ffprobe/ffmpeg cannot start.  Run the repair (library path -> static build download) in a thread and
    report whether it worked.  Concurrent plays share one repair; a repair that just ran is not repeated.
    """
    global _heal_lock
    if _heal_lock is None:
        _heal_lock = asyncio.Lock()
    async with _heal_lock:
        if time.time() - _heal_state["at"] < 120:
            return _heal_state["ok"]
        LOGGER.warning("[PLAY] ffprobe cannot run — repairing ffmpeg now (this can take ~20 s the first time)")
        try:
            from ShizuMusic.utils.envfix import ensure_ffmpeg_works
            ok, msg = await asyncio.get_running_loop().run_in_executor(
                None, lambda: ensure_ffmpeg_works(prefer_static=True))
        except Exception as e:  # noqa: BLE001
            ok, msg = False, str(e)
        _heal_state.update(at=time.time(), ok=bool(ok))
        LOGGER.warning(f"[PLAY] ffmpeg repair {'succeeded' if ok else 'FAILED'}: {msg}")
        return bool(ok)


_ffmpeg_alerted = {"at": 0.0}


async def _alert_ffmpeg_down(why: str) -> None:
    """Tell the owner (at most every 6 h) that ffmpeg is broken and how to fix it."""
    if time.time() - _ffmpeg_alerted["at"] < 6 * 3600:
        return
    _ffmpeg_alerted["at"] = time.time()
    try:
        await bot.send_message(
            config.OWNER_ID,
            "<b>⚠️ ffmpeg is not working</b>\n"
            f"<code>{escape(why)[:300]}</code>\n\n"
            "Songs cannot be played. Send <code>/ffmpeg fix</code> to download a self-contained ffmpeg, "
            "or add the buildpack <code>https://github.com/jonathanong/heroku-buildpack-ffmpeg-latest.git</code>.",
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:  # noqa: BLE001
        LOGGER.warning(f"[PLAY] could not alert the owner: {e}")


def _effects_on(chat_id: int) -> bool:
    try:
        from ShizuMusic.modules.effects import effects_active
        return effects_active(chat_id)
    except Exception:  # noqa: BLE001
        return False


def _record_stats(chat_id: int, requester_id) -> None:
    try:
        from ShizuMusic.database import add_served_chat, add_served_user, increment_play_count
        add_served_chat(chat_id)
        if requester_id:
            add_served_user(requester_id)
        increment_play_count(chat_id)
    except Exception as db_err:  # noqa: BLE001
        LOGGER.warning(f"[DB ERROR] {db_err}")


def _swallow(task) -> None:
    """Retrieve a background task's exception so asyncio never logs 'exception was never retrieved'."""
    if not task.cancelled():
        task.exception()


async def _make_post(chat_id: int, song: dict, banner_task, video):
    """Send the player post (rich first, classic as fallback).  Returns the message or None."""
    banner = None
    if banner_task:
        try:
            banner = await banner_task
        except Exception:  # noqa: BLE001
            banner = None
    return await _rich_player_post(chat_id, song, banner, video) or await _send_post(
        chat_id, _caption(chat_id, song), build_kb(chat_id, song),
        banner, video=video, song=song,
    )


async def _discard_post(post_task) -> None:
    """The song could not start: delete the post that was already sent for it."""
    if post_task is None:
        return
    try:
        msg = await asyncio.wait_for(asyncio.shield(post_task), 25)
    except Exception:  # noqa: BLE001
        return
    if msg is not None:
        await _safe_delete(msg)


async def _finish_post(chat_id: int, song: dict, status_msg, pmsg) -> None:
    """Register the new player post and remove everything that belonged to the old state."""
    old = _player_messages.get(chat_id)
    queue_msg = song.pop("queue_msg", None)
    song.pop("_qcap", None)
    if pmsg is None:
        LOGGER.error(f"[PLAYER] {chat_id}: music is playing but the player post failed")
        return
    _player_messages[chat_id] = pmsg
    _start_progress(chat_id, pmsg)
    for m in (old, status_msg, queue_msg):
        if m is not None and m is not pmsg:
            await _safe_delete(m)


async def _post_player(chat_id: int, song: dict, status_msg, replay: bool, banner, video=None) -> None:
    old = _player_messages.get(chat_id)

    # Loop repeat: keep the same post, just reset the clock display.
    if replay and old is not None:
        await refresh_player(chat_id)
        _start_progress(chat_id, old)
        return

    queue_msg = song.pop("queue_msg", None)
    song.pop("_qcap", None)

    pmsg = await _rich_player_post(chat_id, song, banner, video) or await _send_post(
        chat_id, _caption(chat_id, song), build_kb(chat_id, song),
        banner, video=video, song=song,
    )
    if pmsg is None:
        LOGGER.error(f"[PLAYER] {chat_id}: music is playing but the player post failed")
        return

    _player_messages[chat_id] = pmsg
    _start_progress(chat_id, pmsg)

    # New post is up — now remove everything that belonged to the old state.
    for m in (old, status_msg, queue_msg):
        if m is not None and m is not pmsg:
            await _safe_delete(m)


def _log_now_playing(chat_id: int, song: dict) -> None:
    if not config.LOGGER_ID or int(config.LOGGER_ID) == chat_id:
        return
    text = (
        "<b>🎧 #NowPlaying</b>\n\n"
        f"🎵 <b>{escape(str(song.get('title', '?')))}</b>\n"
        f"⏱ <code>{escape(str(song.get('duration', '?')))}</code>\n"
        f"👤 {escape(str(song.get('requester', '?')))}\n"
        f"💬 <code>{chat_id}</code>"
    )

    async def _send() -> None:
        try:
            await bot.send_message(config.LOGGER_ID, text, parse_mode=ParseMode.HTML)
        except Exception:
            pass

    asyncio.create_task(_send())


# ═════════════════════════════════════════════════════════════════════════════
# CONTROLS SHARED BY COMMANDS AND BUTTONS
# ═════════════════════════════════════════════════════════════════════════════

async def skip_current(chat_id: int, count: int = 1) -> str | None:
    """
    Skip `count` songs (1 = just the current one).
    Returns the title of the last skipped song, or None if there was nothing to skip.
    """
    from ShizuMusic.core.call import leave_vc

    if not queue_size(chat_id):
        return None

    skipped_title = None
    async with chat_lock(chat_id):
        for _ in range(max(1, min(count, queue_size(chat_id)))):
            skipped = pop_current(chat_id)
            if skipped:
                skipped_title = skipped.get("title", "?")
                await _safe_delete(skipped.pop("queue_msg", None))
        set_loop(chat_id, 0)

        # AutoPlay: try to top the queue up before giving up.
        if not peek_current(chat_id):
            try:
                from ShizuMusic.core.autoplay import _autoplay_fetching, is_autoplay, maybe_refetch

                if is_autoplay(chat_id):
                    await maybe_refetch(chat_id, "🔁 AutoPlay", 0)
                    for _ in range(15):
                        await asyncio.sleep(1)
                        if peek_current(chat_id) or not _autoplay_fetching.get(chat_id):
                            break
            except Exception:
                pass

        if peek_current(chat_id):
            await _play_locked(chat_id, None, False)
        else:
            await leave_vc(chat_id)

    return skipped_title


async def remove_queued(chat_id: int, index: int) -> dict | None:
    """Remove queue[index] (index >= 1) and delete its post."""
    if index < 1:
        return None
    song = remove_from_queue(chat_id, index)
    if song:
        await _safe_delete(song.pop("queue_msg", None))
        await refresh_player(chat_id)
        asyncio.create_task(refresh_queue_posts(chat_id))
    return song


async def repost_player(chat_id: int) -> bool:
    """Bring the player post to the bottom of the chat (used by /np)."""
    song = peek_current(chat_id)
    if not song:
        return False
    old = _player_messages.get(chat_id)
    video = pick_player_video()
    banner = None if video else await get_banner(song, "NOW PLAYING")
    pmsg = await _rich_player_post(chat_id, song, banner, video) or await _send_post(
        chat_id, _caption(chat_id, song), build_kb(chat_id, song),
        banner, video=video, song=song,
    )
    if pmsg is None:
        return False
    _player_messages[chat_id] = pmsg
    _start_progress(chat_id, pmsg)
    if old is not None and old is not pmsg:
        await _safe_delete(old)
    return True
