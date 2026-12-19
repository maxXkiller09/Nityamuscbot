from pyrogram import filters
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core.player import skip_current
from ShizuMusic.core.queue import queue_size
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.permissions import is_user_authorized


@bot.on_message(filters.group & filters.command(["skip", "next"]) & group_allowed & user_allowed)
async def skip_cmd(_, message: Message) -> None:
    """/skip  ·  /skip 3  (jump forward: skips the current song and the next two)"""
    chat_id = message.chat.id
    try:
        await message.delete()
    except Exception:
        pass

    if not queue_size(chat_id):
        return
    if not await is_user_authorized(message):
        # non-admins: /skip counts as a vote (see /voteskip and /settings)
        from ShizuMusic.modules.voteskip import handle_vote
        await handle_vote(message)
        return

    count = 1
    if len(message.command) > 1 and message.command[1].isdigit():
        count = max(1, min(int(message.command[1]), 50))

    # skip_current plays the next song (new player post) or leaves the VC.
    await skip_current(chat_id, count)
