# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
# --------------------------------------------------------------------------------
"""
/queue  /loop  /shuffle  /remove  /np   — queue & player utilities.
"""

import asyncio
from html import escape

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core.player import (
    _song_seconds,
    get_loop,
    get_position,
    refresh_player,
    refresh_queue_posts,
    remove_queued,
    repost_player,
    set_loop,
)
from ShizuMusic.core.queue import get_queue, shuffle_upcoming
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.formatters import fmt_time, progress_bar, short
from ShizuMusic.utils.permissions import is_user_authorized
from ShizuMusic.utils.ui import loop_label


async def _say(chat_id: int, text: str, ttl: int = 10) -> None:
    try:
        m = await bot.send_message(
            chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True
        )
    except Exception:
        return
    if ttl:
        await asyncio.sleep(ttl)
        try:
            await m.delete()
        except Exception:
            pass


async def _drop(message: Message) -> None:
    try:
        await message.delete()
    except Exception:
        pass


# ── /queue ────────────────────────────────────────────────────────────────────

@bot.on_message(filters.group & filters.command(["queue", "q"]) & group_allowed & user_allowed)
async def queue_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    await _drop(message)

    q = get_queue(chat_id)
    if not q:
        await _say(chat_id, "<b>📜 Queue is empty</b>\nUse <code>/play song name</code>", ttl=8)
        return

    cur = q[0]
    total = _song_seconds(cur)
    pos = min(get_position(chat_id), total) if total else 0
    lines = [
        "<b>📜 QUEUE</b>",
        "",
        f"▶ <b>{escape(short(str(cur.get('title', '?')), 45))}</b>",
        f"   <code>{progress_bar(pos, total)}</code>",
        f"   👤 {escape(str(cur.get('requester', '?')))}",
    ]
    if get_loop(chat_id):
        lines.append(f"   🔁 Loop: <b>{loop_label(get_loop(chat_id))}</b>")

    upcoming = q[1:]
    if upcoming:
        lines.append("")
        for i, s in enumerate(upcoming[:10], start=1):
            lines.append(
                f"<b>#{i}</b> {escape(short(str(s.get('title', '?')), 40))} "
                f"— <code>{escape(str(s.get('duration', '?')))}</code> · {escape(str(s.get('requester', '?')))}"
            )
        if len(upcoming) > 10:
            lines.append(f"<i>…and {len(upcoming) - 10} more</i>")
        lines.append("")
        lines.append(f"⏳ Total waiting: <code>{fmt_time(sum(_song_seconds(s) for s in upcoming))}</code>")

    await _say(chat_id, "\n".join(lines), ttl=45)


# ── /loop ─────────────────────────────────────────────────────────────────────

@bot.on_message(filters.group & filters.command(["loop", "repeat"]) & group_allowed & user_allowed)
async def loop_cmd(_, message: Message) -> None:
    """/loop  (toggle ∞)   /loop 3  (repeat 3 more times)   /loop off"""
    chat_id = message.chat.id
    await _drop(message)

    if not await is_user_authorized(message):
        return
    if not get_queue(chat_id):
        await _say(chat_id, "<b>❍ Nothing is playing</b>", ttl=5)
        return

    arg = message.command[1].lower() if len(message.command) > 1 else ""
    if arg in ("off", "disable", "0", "no"):
        set_loop(chat_id, 0)
    elif arg.isdigit():
        set_loop(chat_id, max(1, min(int(arg), 10)))
    elif arg in ("on", "enable", "inf", "forever"):
        set_loop(chat_id, -1)
    else:
        set_loop(chat_id, -1 if get_loop(chat_id) == 0 else 0)

    await refresh_player(chat_id)
    await _say(chat_id, f"<b>🔁 Loop:</b> {loop_label(get_loop(chat_id))}", ttl=5)


# ── /shuffle ──────────────────────────────────────────────────────────────────

@bot.on_message(filters.group & filters.command("shuffle") & group_allowed & user_allowed)
async def shuffle_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    await _drop(message)

    if not await is_user_authorized(message):
        return
    n = shuffle_upcoming(chat_id)
    if not n:
        await _say(chat_id, "<b>❍ Need at least 2 songs waiting to shuffle</b>", ttl=5)
        return
    await refresh_player(chat_id)
    asyncio.create_task(refresh_queue_posts(chat_id))
    await _say(chat_id, f"<b>🔀 Shuffled {n} songs</b>", ttl=5)


# ── /remove ───────────────────────────────────────────────────────────────────

@bot.on_message(filters.group & filters.command(["remove", "rm"]) & group_allowed & user_allowed)
async def remove_cmd(_, message: Message) -> None:
    """/remove 2  — removes Queue #2 (admins, or the person who requested it)."""
    chat_id = message.chat.id
    user = message.from_user
    await _drop(message)

    if len(message.command) < 2 or not message.command[1].isdigit():
        await _say(chat_id, "<b>❍ Usage</b>\n<code>/remove 2</code> — removes Queue #2", ttl=8)
        return

    idx = int(message.command[1])
    q = get_queue(chat_id)
    if idx < 1 or idx >= len(q):
        await _say(chat_id, "<b>❍ No such queue number</b>", ttl=5)
        return

    is_admin = await is_user_authorized(message)
    if not (is_admin or (user and q[idx].get("requester_id") == user.id)):
        return

    song = await remove_queued(chat_id, idx)
    if song:
        await _say(chat_id, f"<b>🗑 Removed:</b> {escape(short(str(song.get('title', '?')), 40))}", ttl=6)


# ── /np ───────────────────────────────────────────────────────────────────────

@bot.on_message(
    filters.group & filters.command(["np", "nowplaying", "current"]) & group_allowed & user_allowed
)
async def np_cmd(_, message: Message) -> None:
    """Re-post the player at the bottom of the chat."""
    chat_id = message.chat.id
    await _drop(message)
    if not await repost_player(chat_id):
        await _say(chat_id, "<b>❍ Nothing is playing</b>", ttl=5)
