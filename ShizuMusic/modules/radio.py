"""
/radio — endless music "like this": uses the song that is playing right now as the seed
and keeps the queue filled with similar tracks (the same engine as /autoplay).
"""

import asyncio
from html import escape

from pyrogram import filters
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core.autoplay import is_autoplay, start_autoplay, stop_autoplay
from ShizuMusic.core.queue import get_queue, peek_current
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.favorites_db import video_key
from ShizuMusic.utils.formatters import short
from ShizuMusic.utils.notify import _delete_later, drop, say
from ShizuMusic.utils.permissions import is_user_authorized
from ShizuMusic.utils.textutil import clean_title


@bot.on_message(filters.group & filters.command("radio") & group_allowed & user_allowed)
async def radio_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    user = message.from_user
    await drop(message)

    if not await is_user_authorized(message):
        await say(chat_id, "<b>⛔ Only admins can start the radio</b>")
        return

    current = peek_current(chat_id)
    if not current:
        await say(chat_id, "<b>📻 Play a song first</b>\n<i>/radio then keeps similar music going.</i>", ttl=10)
        return

    if is_autoplay(chat_id):
        await say(chat_id, "<b>📻 Radio / AutoPlay is already running</b>\n<i>Use /end to stop it first.</i>", ttl=10)
        return

    seed = clean_title(str(current.get("title", "")))
    if not seed:
        await say(chat_id, "<b>❍ Could not work out what to play next</b>")
        return

    # never re-add what is already queued or playing
    exclude = {k for k in (video_key(str(s.get("url", ""))) for s in get_queue(chat_id)) if k}
    req = user.first_name if user else "Radio"
    req_id = user.id if user else 0

    pm = await say(chat_id, f"<b>📻 Tuning the radio…</b>\n<code>{escape(short(seed, 50))}</code>", ttl=0)
    count = await start_autoplay(chat_id, seed, req, req_id, exclude_ids=exclude)

    if count == 0:
        stop_autoplay(chat_id)
        text = "<b>❍ Radio failed</b>\nNo similar songs were found, try again later."
    else:
        text = (
            f"<b>📻 Radio on</b>\nBased on <code>{escape(short(seed, 50))}</code>\n"
            f"Added <code>{count}</code> songs — it keeps refilling. Use /end to stop."
        )
    if pm:
        try:
            await pm.edit_text(text)
            asyncio.create_task(_delete_later(pm, 15))
        except Exception:
            await say(chat_id, text, ttl=15)
    else:
        await say(chat_id, text, ttl=15)
