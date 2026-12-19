import random

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from ShizuMusic import bot
from ShizuMusic.core.queue import get_queue, queue_size
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.permissions import is_user_authorized
from ShizuMusic.utils.formatters import short


def _requester(song: dict) -> str:
    return str(song.get("requester", "Unknown"))


def _queue_text(chat_id: int) -> str:
    queue = get_queue(chat_id)

    if not queue:
        return "📭 <b>Queue is empty.</b>"

    current = queue[0]
    lines = [
        "🎵 <b>QUEUE</b>",
        "",
        f"<blockquote expandable>▶️ <b>Now:</b> {short(str(current.get('title', 'Unknown')), 55)}",
        f"👤 <b>Requested by:</b> {_requester(current)}</blockquote>",
    ]

    waiting = queue[1:]
    if waiting:
        lines.append("")
        lines.append(f"📋 <b>Up next ({len(waiting)}):</b>")
        for i, song in enumerate(waiting[:15], 1):
            lines.append(
                f"<code>#{i}</code> {short(str(song.get('title', 'Unknown')), 50)} "
                f"— {_requester(song)}"
            )
        if len(waiting) > 15:
            lines.append(f"\n… and {len(waiting) - 15} more.")
    else:
        lines.extend(["", "📭 <b>No songs waiting.</b>"])

    return "\n".join(lines)


@bot.on_message(filters.group & filters.command(["queue", "q"]) & group_allowed & user_allowed)
async def queue_cmd(_, message: Message) -> None:
    try:
        await message.delete()
    except Exception:
        pass

    if not await is_user_authorized(message):
        return

    text = _queue_text(message.chat.id)
    await bot.send_message(
        message.chat.id,
        text,
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


@bot.on_message(filters.group & filters.command(["now", "np", "current"]) & group_allowed & user_allowed)
async def now_cmd(_, message: Message) -> None:
    try:
        await message.delete()
    except Exception:
        pass

    queue = get_queue(message.chat.id)
    if not queue:
        await bot.send_message(message.chat.id, "📭 <b>Nothing is playing.</b>", parse_mode=ParseMode.HTML)
        return

    song = queue[0]
    text = (
        "🎧 <b>NOW PLAYING</b>\n\n"
        f"<blockquote expandable>🎵 <b>{short(str(song.get('title', 'Unknown')), 100)}</b>\n"
        f"⏱ <code>{song.get('duration', '?')}</code>\n"
        f"👤 <b>Requested by:</b> {_requester(song)}</blockquote>"
    )
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⏸ Pause", callback_data="pause"),
            InlineKeyboardButton("⏭ Skip", callback_data="skip"),
        ]
    ])
    await bot.send_message(
        message.chat.id,
        text,
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
        disable_web_page_preview=True,
    )


@bot.on_message(filters.group & filters.command(["shuffle", "sh"]) & group_allowed & user_allowed)
async def shuffle_cmd(_, message: Message) -> None:
    if not await is_user_authorized(message):
        return

    queue = get_queue(message.chat.id)
    if len(queue) <= 2:
        text = "🔀 <b>Not enough songs in the queue to shuffle.</b>"
    else:
        waiting = queue[1:]
        random.shuffle(waiting)  # Keep the currently playing song fixed.
        queue[1:] = waiting
        text = f"🔀 <b>Queue shuffled.</b>\n{len(queue) - 1} waiting song(s) reordered."

    try:
        await message.delete()
    except Exception:
        pass

    await bot.send_message(message.chat.id, text, parse_mode=ParseMode.HTML)
