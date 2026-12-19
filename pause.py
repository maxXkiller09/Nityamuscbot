from pyrogram import filters
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core.player import pause_playback
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.permissions import is_user_authorized


@bot.on_message(filters.group & filters.command("pause") & group_allowed & user_allowed)
async def pause_cmd(_, message: Message) -> None:
    if not await is_user_authorized(message):
        return
    try:
        await pause_playback(message.chat.id)
    except Exception:
        pass
    try:
        await message.delete()
    except Exception:
        pass
