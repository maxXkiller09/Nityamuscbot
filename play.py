# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------
"""
/play, /vplay, /playforce  — also as  "play <song>"  (no slash), any letter case:
    /play tum hi ho      /Play tum hi ho      play tum hi ho      !play tum hi ho
"""

import asyncio
import re
import time
from html import escape

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message

import config
from ShizuMusic import LOGGER, bot
from ShizuMusic.core.player import new_song_id, play_song, send_queue_post, skip_current
from ShizuMusic.core.queue import add_to_queue, insert_next, peek_current, queue_size
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils import chat_settings
from ShizuMusic.utils.assistant import (
    assistant_known_in, forget_assistant, is_assistant_in, mark_assistant_in, try_join_assistant,
)
from ShizuMusic.utils.db import add_served_chat, add_served_user
from ShizuMusic.utils.formatters import fmt_time, iso_to_human, iso_to_sec, short
from ShizuMusic.utils.permissions import is_user_authorized
from ShizuMusic.utils.youtube import search_yt


# ── Small UI helpers ──────────────────────────────────────────────────────────

async def _send_status(chat_id: int, text: str):
    return await bot.send_message(
        chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True,
    )


async def _edit_status(message, text: str):
    try:
        return await message.edit_text(
            text, parse_mode=ParseMode.HTML, disable_web_page_preview=True,
        )
    except Exception as e:  # noqa: BLE001
        if "NOT_MODIFIED" not in str(e).upper().replace(" ", "_"):
            LOGGER.warning(f"[play] status edit failed: {e}")
        return None


async def _delete_later(message, seconds: int = 5) -> None:
    await asyncio.sleep(seconds)
    try:
        await message.delete()
    except Exception:
        pass


async def _say(chat_id: int, text: str, ttl: int = 8):
    """Short self-destructing message."""
    try:
        m = await _send_status(chat_id, text)
    except Exception:
        return None
    if ttl:
        asyncio.create_task(_delete_later(m, ttl))
    return m


# ── Blocked words (whole words only, so "Middlesex" / "Sussex" are fine) ──────
BLOCKED_WORDS = [
    "porn", "xxx", "xnxx", "xvideos",
    "sex", "fuck", "lund",
    "drug", "cocaine", "weed", "charas",
]
_BLOCKED_RE = re.compile(r"\b(?:%s)\b" % "|".join(map(re.escape, BLOCKED_WORDS)), re.I)

# ── Per-(chat,user) cooldown ──────────────────────────────────────────────────
_last_cmd: dict[tuple[int, int], float] = {}

# ── Command matcher ───────────────────────────────────────────────────────────
#   /play  /Play  /PLAY  !play  .play  play        (+ v / force variants)
PLAY_RE = re.compile(
    r"^(?P<prefix>[/!.]?)(?P<cmd>vplayforce|playforce|vplay|play)"
    r"(?:@(?P<bot>\w+))?(?:\s+(?P<q>.+))?$",
    re.IGNORECASE | re.DOTALL,
)

_bot_username: str = ""


async def _my_username() -> str:
    global _bot_username
    if not _bot_username:
        _bot_username = ((await bot.get_me()).username or "").lower()
    return _bot_username


def _db_track(chat_id: int, user_id: int) -> None:
    try:
        add_served_chat(chat_id)
        if user_id:
            add_served_user(user_id)
    except Exception:
        pass


def _requester(message: Message) -> tuple[str, int]:
    u = message.from_user
    if u:
        return (u.first_name or "Unknown"), u.id
    return "Anonymous Admin", 0


def queue_limit_for(chat_id: int) -> int:
    """This chat's queue limit (its /settings value, else QUEUE_LIMIT from the config)."""
    return chat_settings.queue_limit(chat_id, config.QUEUE_LIMIT)


def is_blocked_query(query: str) -> bool:
    return bool(_BLOCKED_RE.search(query or ""))


async def ensure_assistant(chat_id: int, pm) -> bool:
    """Make sure the assistant account is in the group. Edits `pm` with the reason on failure."""
    import ShizuMusic as _pkg
    if not getattr(_pkg, "ASSISTANT_READY", True):
        await _edit_status(
            pm, "<b>❍ Playback is temporarily unavailable</b>\n"
                "The assistant account is logged out. The owner has been told — please try again later.")
        return False
    if assistant_known_in(chat_id):
        return True
    status = await is_assistant_in(chat_id)

    if status is True:
        mark_assistant_in(chat_id)
    if status == "banned":
        await _edit_status(pm, "<b>❍ Assistant banned</b>\nPlease unban the assistant and try again.")
        return False

    if not status:
        await _edit_status(pm, "<b>⏳ Assistant is joining the group...</b>")
        if not await try_join_assistant(chat_id, pm):
            return False
        await _edit_status(pm, "<b>✓ Assistant joined</b>\nProcessing...")
        mark_assistant_in(chat_id)
    return True


async def enqueue_many(chat_id: int, songs: list[dict], pm) -> int:
    """
    Add several songs at once (playlists, favorites). Starts playback if the chat was idle.
    Returns how many songs were added. `pm` becomes the player post or is edited / removed.
    """
    room = queue_limit_for(chat_id) - queue_size(chat_id)
    if room <= 0:
        await _edit_status(pm, f"<b>❍ Queue is full</b> (max <code>{queue_limit_for(chat_id)}</code>)")
        asyncio.create_task(_delete_later(pm, 6))
        return 0

    songs = songs[:room]
    was_empty = queue_size(chat_id) == 0
    for song in songs:
        song.setdefault("id", new_song_id())
        add_to_queue(chat_id, song)

    if not songs:
        await _edit_status(pm, "<b>❍ Nothing to add</b>")
        asyncio.create_task(_delete_later(pm, 6))
        return 0

    if was_empty:
        await play_song(chat_id, pm)
    else:
        await _edit_status(
            pm,
            f"<b>✓ Added to queue</b>\nSongs: <code>{len(songs)}</code>\n"
            f"First: <code>{escape(short(str(songs[0].get('title', '?')), 40))}</code>",
        )
        asyncio.create_task(_delete_later(pm, 8))
    return len(songs)


# ── /play handler ─────────────────────────────────────────────────────────────

@bot.on_message(
    filters.group
    & filters.regex(PLAY_RE.pattern, PLAY_RE.flags)
    & group_allowed
    & user_allowed
)
async def play_handler(_, message: Message) -> None:
    m = message.matches[0]
    prefix = m.group("prefix") or ""
    cmd = m.group("cmd").lower()
    query = (m.group("q") or "").strip()
    target = (m.group("bot") or "").lower()

    # "/play@SomeOtherBot" is not for us
    if target and target != await _my_username():
        return

    # Plain "play <song>" needs a song name, otherwise it's just chat.
    if not prefix and (not config.ALLOW_PLAIN_PLAY or not query):
        return

    chat_id = message.chat.id
    user_id = message.from_user.id if message.from_user else 0
    video = cmd.startswith("v")
    force = cmd.endswith("force")

    _db_track(chat_id, user_id)

    # ── Cooldown (per user — other people can still queue songs meanwhile) ────
    now = time.time()
    key = (chat_id, user_id)
    if user_id and now - _last_cmd.get(key, 0) < config.COOLDOWN:
        rem = int(config.COOLDOWN - (now - _last_cmd[key])) + 1
        try:
            await message.delete()
        except Exception:
            pass
        await _say(chat_id, f"<b>❍ Slow down</b> — try again in <code>{rem}s</code>", ttl=4)
        return
    _last_cmd[key] = now

    # ── /settings: "admins only" play mode ────────────────────────────────────
    st = await chat_settings.aget(chat_id)
    if st["play_mode"] == "admins" and not await is_user_authorized(message):
        try:
            await message.delete()
        except Exception:
            pass
        await _say(chat_id, "<b>⛔ Only admins can add songs in this chat</b>\n<i>(change it with /settings)</i>", ttl=6)
        return

    # ── Replied audio / video file ────────────────────────────────────────────
    reply = message.reply_to_message
    if not query and reply and (reply.audio or reply.video or reply.voice):
        await _play_replied_media(message, reply, force)
        return

    # ── Reply to a text message that contains the song name / link ────────────
    if not query and reply and (reply.text or reply.caption):
        query = (reply.text or reply.caption).strip().splitlines()[0][:200]

    try:
        await message.delete()
    except Exception:
        pass

    if not query:
        await _say(
            chat_id,
            "<b>❍ Usage</b>\n"
            "<code>/play song name</code>\n"
            "<code>play song name</code>\n"
            "<code>/play youtube url</code>\n"
            "<code>/vplay song name</code>  — video\n"
            "<code>/playforce song name</code>  — admins: play right now\n"
            "<i>or reply to an audio/video file with /play</i>",
            ttl=20,
        )
        return

    if _BLOCKED_RE.search(query):
        await _say(chat_id, "<b>❍ This song is blocked</b>")
        return

    await _process_play(message, query, video=video, force=force)


# ── Replied media ─────────────────────────────────────────────────────────────

async def _play_replied_media(message: Message, orig: Message, force: bool) -> None:
    chat_id = message.chat.id
    req, req_id = _requester(message)

    if queue_size(chat_id) >= queue_limit_for(chat_id):
        await _say(chat_id, f"<b>❍ Queue is full</b> (max <code>{queue_limit_for(chat_id)}</code>)")
        return

    pm = await _send_status(chat_id, "<b>⏳ Downloading media...</b>")

    fresh = await bot.get_messages(orig.chat.id, orig.id)
    media = fresh.video or fresh.audio or fresh.voice
    if not media:
        await _edit_status(pm, "<b>❍ No playable media found</b>")
        return

    if (getattr(media, "file_size", 0) or 0) > 100 * 1024 * 1024:
        await _edit_status(pm, "<b>❍ File too large</b>\nMax: <code>100 MB</code>")
        return

    secs = int(getattr(media, "duration", 0) or 0)
    if secs > config.MAX_DURATION_SECONDS:
        await _edit_status(
            pm,
            f"<b>❍ Media too long</b>\nDuration: <code>{fmt_time(secs)}</code>\n"
            f"Max: <code>{config.MAX_DURATION_SECONDS // 60} min</code>",
        )
        return

    try:
        fp = await bot.download_media(media)
    except Exception as e:
        await _edit_status(pm, f"<b>❍ Download failed</b>\n<code>{escape(str(e))[:200]}</code>")
        return

    thumb = None
    try:
        thumbs = getattr(media, "thumbs", None)
        if thumbs:
            thumb = await bot.download_media(thumbs[0])
    except Exception:
        pass

    name = getattr(media, "title", None) or getattr(media, "file_name", None) or "Audio"
    title = name
    song = {
        "id":               new_song_id(),
        "url":              fp,
        "title":            title,
        "duration":         fmt_time(secs),
        "duration_seconds": secs,
        "requester":        req,
        "requester_id":     req_id,
        "thumbnail":        thumb,
        "video":            bool(fresh.video),
    }
    try:
        await message.delete()
    except Exception:
        pass
    await _enqueue(chat_id, song, pm, force=force, message=message)


# ── Queue / play decision shared by every source ──────────────────────────────

async def _enqueue(chat_id: int, song: dict, pm, force: bool = False, message: Message | None = None) -> None:
    """Start playing if idle, otherwise add to queue and send the queue post."""

    # /playforce — admins only: jump the queue and play right now
    if force and queue_size(chat_id) > 0:
        if message is None or not await is_user_authorized(message):
            try:
                await pm.delete()
            except Exception:
                pass
            await _say(chat_id, "<b>⛔ Only admins can use /playforce</b>")
            return
        insert_next(chat_id, song)
        try:
            await pm.delete()
        except Exception:
            pass
        await skip_current(chat_id)
        return

    if queue_size(chat_id) >= queue_limit_for(chat_id):
        await _edit_status(pm, f"<b>❍ Queue is full</b> (max <code>{queue_limit_for(chat_id)}</code>)")
        asyncio.create_task(_delete_later(pm, 6))
        return

    pos = add_to_queue(chat_id, song)

    if pos == 1:
        await play_song(chat_id, pm)          # pm becomes the new player post
        return

    # Something is already playing -> own post with banner, "Queue #N", requester …
    await send_queue_post(chat_id, song, pos - 1)
    try:
        await pm.delete()
    except Exception:
        pass


# ── Search & queue ────────────────────────────────────────────────────────────

async def _process_play(message: Message, query: str, video: bool = False, force: bool = False) -> None:
    chat_id = message.chat.id
    req, req_id = _requester(message)

    pm = await _send_status(chat_id, "<b>⏳ Processing...</b>")

    # Assistant must be in the group — checked WHILE the search runs (they do not depend on each other)
    assist_task = asyncio.create_task(ensure_assistant(chat_id, pm))

    # Normalise short YouTube URL
    if "youtu.be" in query:
        mm = re.search(r"youtu\.be/([^?&\s]+)", query)
        if mm:
            query = f"https://www.youtube.com/watch?v={mm.group(1)}"

    # Search YouTube
    try:
        result = await search_yt(query, video=bool(video))
    except Exception as e:
        if not await assist_task:           # it already told the user why; do not overwrite that
            return
        await _edit_status(pm, f"<b>❍ Search failed</b>\n<code>{escape(str(e))[:200]}</code>")
        return
    if not await assist_task:
        return

    # ── Playlist ──────────────────────────────────────────────────────────────
    if isinstance(result, dict) and "playlist" in result:
        items = result["playlist"]
        if not items:
            await _edit_status(pm, "<b>❍ Playlist empty</b>")
            return

        songs = []
        for item in items:
            secs = iso_to_sec(item["duration"])
            if secs > config.MAX_DURATION_SECONDS:
                continue
            songs.append({
                "id":               new_song_id(),
                "url":              item["link"],
                "title":            item["title"],
                "duration":         iso_to_human(item["duration"]),
                "duration_seconds": secs,
                "requester":        req,
                "requester_id":     req_id,
                "thumbnail":        item["thumbnail"],
            })
        await enqueue_many(chat_id, songs, pm)
        return

    # ── Single track ──────────────────────────────────────────────────────────
    url, title, dur_iso, thumb = result

    if not url:
        await _edit_status(pm, "<b>❍ Song not found</b>")
        return

    secs = iso_to_sec(dur_iso)

    if secs > config.MAX_DURATION_SECONDS:
        await _edit_status(
            pm,
            f"<b>❍ Song too long</b>\nDuration: <code>{iso_to_human(dur_iso)}</code>\n"
            f"Max: <code>{config.MAX_DURATION_SECONDS // 60} min</code>",
        )
        return

    song = {
        "id":               new_song_id(),
        "url":              url,
        "title":            title,
        "duration":         iso_to_human(dur_iso),
        "duration_seconds": secs,
        "requester":        req,
        "requester_id":     req_id,
        "thumbnail":        thumb,
        "video":            video,
    }

    await _enqueue(chat_id, song, pm, force=force, message=message)
