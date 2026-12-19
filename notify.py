"""Tiny shared helpers for short, self-deleting chat messages."""

import asyncio

from pyrogram.enums import ParseMode

from ShizuMusic import bot


async def drop(message) -> None:
    """Delete a message, ignoring every error (no rights, already gone …)."""
    try:
        await message.delete()
    except Exception:
        pass


async def _delete_later(msg, seconds: int) -> None:
    await asyncio.sleep(seconds)
    await drop(msg)


async def say(chat_id: int, text: str, ttl: int = 8):
    """Send an HTML message that removes itself after `ttl` seconds (0 = keep)."""
    try:
        m = await bot.send_message(
            chat_id, text, parse_mode=ParseMode.HTML, disable_web_page_preview=True
        )
    except Exception:
        return None
    if ttl:
        asyncio.create_task(_delete_later(m, ttl))
    return m
