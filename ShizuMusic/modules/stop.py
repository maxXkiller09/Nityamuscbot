from pyrogram import filters
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core.call import leave_vc
from ShizuMusic.core.player import refresh_player, refresh_queue_posts
from ShizuMusic.core.queue import clear_upcoming
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.permissions import is_user_authorized

import asyncio


@bot.on_message(filters.group & filters.command(["stop", "end"]) & group_allowed & user_allowed)
async def stop_cmd(_, message: Message) -> None:
    if not await is_user_authorized(message):
        return
    chat_id = message.chat.id
    await leave_vc(chat_id)          # clears queue, deletes player + queue posts
    try:
        await message.delete()
    except Exception:
        pass


@bot.on_message(filters.group & filters.command("clear") & group_allowed & user_allowed)
async def clear_cmd(_, message: Message) -> None:
    """Clear the waiting songs, keep the current one playing."""
    if not await is_user_authorized(message):
        return
    chat_id = message.chat.id
    try:
        from ShizuMusic.core.autoplay import stop_autoplay
        stop_autoplay(chat_id)
    except Exception:
        pass
    for s in clear_upcoming(chat_id):
        try:
            m = s.pop("queue_msg", None)
            if m:
                await m.delete()
        except Exception:
            pass
    await refresh_player(chat_id)
    try:
        await message.delete()
    except Exception:
        pass


@bot.on_message(filters.command("reboot") & group_allowed & user_allowed)
async def reboot_cmd(_, message: Message) -> None:
    if not await is_user_authorized(message):
        return
    await leave_vc(message.chat.id)
    try:
        await message.delete()
    except Exception:
        pass
