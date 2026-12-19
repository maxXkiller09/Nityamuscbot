"""/history — what played recently in this chat · /top — the chat's most played songs."""

from html import escape

from pyrogram import filters
from pyrogram.types import Message

from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic import bot
from ShizuMusic.utils.formatters import short
from ShizuMusic.utils.history_db import recent, top
from ShizuMusic.utils.notify import drop, say


@bot.on_message(filters.group & filters.command(["history", "recent"]) & group_allowed & user_allowed)
async def history_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    await drop(message)
    items = await recent(chat_id, 10)
    if not items:
        await say(chat_id, "<b>❍ No play history yet</b>")
        return
    lines = ["<b>🕘 Recently played</b>\n"]
    for i, it in enumerate(items, start=1):
        lines.append(f"<b>{i}.</b> {escape(short(it.get('title', '?'), 50))}")
    await say(chat_id, "\n".join(lines), ttl=45)


@bot.on_message(filters.group & filters.command(["top", "mostplayed"]) & group_allowed & user_allowed)
async def top_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    await drop(message)
    items = await top(chat_id, 10)
    if not items:
        await say(chat_id, "<b>❍ No play history yet</b>")
        return
    lines = ["<b>🏆 Most played here</b>\n"]
    for i, it in enumerate(items, start=1):
        lines.append(f"<b>{i}.</b> {escape(short(it.get('title', '?'), 44))} — <code>{it.get('count', 1)}×</code>")
    await say(chat_id, "\n".join(lines), ttl=45)
