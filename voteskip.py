"""
/voteskip — anyone in the chat can vote to skip the current song.
Admins skip immediately. Plain /skip from a non-admin counts as a vote too.
"""

from pyrogram import filters
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core import votes
from ShizuMusic.core.player import skip_current
from ShizuMusic.core.queue import peek_current
from ShizuMusic.core.vcinfo import listeners
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils import chat_settings as cs
from ShizuMusic.utils.notify import drop, say
from ShizuMusic.utils.permissions import is_user_authorized


async def handle_vote(message: Message) -> None:
    chat_id = message.chat.id
    user = message.from_user
    song = peek_current(chat_id)
    if not song or not user:
        return

    # Admins don't need a vote.
    if await is_user_authorized(message):
        votes.reset(chat_id)
        await skip_current(chat_id, 1)
        return

    st = await cs.aget(chat_id)
    song_id = str(song.get("id") or id(song))
    total, is_new = votes.add_vote(chat_id, song_id, user.id)
    need = votes.required_votes(st["vote_threshold"], await listeners(chat_id))

    if total >= need:
        votes.reset(chat_id)
        await say(chat_id, f"<b>🗳 Vote passed</b> — <code>{total}/{need}</code>. Skipping…", ttl=6)
        await skip_current(chat_id, 1)
        return

    if is_new:
        await say(
            chat_id,
            f"<b>🗳 Vote to skip:</b> <code>{total}/{need}</code>\n"
            f"<i>{need - total} more vote(s) needed — send /voteskip</i>",
            ttl=10,
        )
    else:
        await say(chat_id, "<b>You already voted for this song</b>", ttl=4)


@bot.on_message(filters.group & filters.command(["voteskip", "vskip"]) & group_allowed & user_allowed)
async def voteskip_cmd(_, message: Message) -> None:
    await drop(message)
    await handle_vote(message)
