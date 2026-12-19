# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message

from ShizuMusic import bot
from ShizuMusic.core.autoplay import (
    get_autoplay_query,
    is_autoplay,
    start_autoplay,
    stop_autoplay,
)
from ShizuMusic.core.call import leave_vc
from ShizuMusic.core.player import play_song
from ShizuMusic.core.queue import peek_current, queue_size
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.formatters import short
from ShizuMusic.utils.permissions import is_user_authorized
from ShizuMusic.utils.msg import (
    msg_edit,
    msg_esc,
    msg_heading,
    msg_kv,
    msg_note,
    msg_send,
)


@bot.on_message(
    filters.group
    & filters.regex(r"^/autoplay(?:@\w+)?(?:\s+(?P<q>.+))?$")
    & group_allowed
    & user_allowed
)
async def autoplay_cmd(_, message: Message) -> None:

    chat_id = message.chat.id
    user    = message.from_user

    if not await is_user_authorized(message):
        await msg_send(
            bot, chat_id,
            msg_heading("⛔ ᴀᴅᴍɪɴ ᴏɴʟʏ")
            + msg_note("ᴏɴʟʏ ɢʀᴏᴜᴘ ᴀᴅᴍɪɴs ᴄᴀɴ ᴜsᴇ /autoplay"),
        )
        return

    match = message.matches[0]
    query = (match.group("q") or "").strip()

    if not query:
        current_q = get_autoplay_query(chat_id)
        if is_autoplay(chat_id) and current_q:
            await msg_send(
                bot, chat_id,
                msg_heading("🔁 ᴀᴜᴛᴏᴘʟᴀʏ ɪs ᴀʟʀᴇᴀᴅʏ ʀᴜɴɴɪɴɢ")
                + msg_kv([("ǫᴜᴇʀʏ", f"<code>{msg_esc(current_q)}</code>")])
                + msg_note("ᴜsᴇ /end ᴛᴏ sᴛᴏᴘ ᴀᴜᴛᴏᴘʟᴀʏ ғɪʀsᴛ"),
            )
        else:
            await msg_send(
                bot, chat_id,
                msg_heading("🔁 ᴀᴜᴛᴏᴘʟᴀʏ ᴜsᴀɢᴇ")
                + msg_kv([("ᴜsᴀɢᴇ", "<code>/autoplay sidhu moose wala</code>")])
                + msg_note("ᴛʜɪs ᴡɪʟʟ ᴄᴏɴᴛɪɴᴜᴏᴜsʟʏ ᴘʟᴀʏ sᴏɴɢs ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ"),
            )
        return

    pm = await msg_send(
        bot, chat_id,
        msg_heading("🔁 sᴇᴛᴛɪɴɢ ᴜᴘ ᴀᴜᴛᴏᴘʟᴀʏ...")
        + msg_kv([("ǫᴜᴇʀʏ", f"<code>{msg_esc(query)}</code>")]),
    )

    req    = user.first_name if user else "AutoPlay"
    req_id = user.id         if user else 0

    was_playing = queue_size(chat_id) > 0
    count       = await start_autoplay(chat_id, query, req, req_id)

    if count == 0:
        stop_autoplay(chat_id)
        await msg_edit(
            pm,
            msg_heading("❍ ᴀᴜᴛᴏᴘʟᴀʏ ғᴀɪʟᴇᴅ")
            + msg_note("ɴᴏ sᴏɴɢs ᴡᴇʀᴇ ғᴏᴜɴᴅ, ᴘʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ"),
        )
        return

    first = peek_current(chat_id)

    await msg_edit(
        pm,
        msg_heading("🔁 ᴀᴜᴛᴏᴘʟᴀʏ sᴛᴀʀᴛᴇᴅ")
        + msg_kv([
            ("ǫᴜᴇʀʏ", f"<code>{msg_esc(query)}</code>"),
            ("ᴀᴅᴅᴇᴅ", f"{count} sᴏɴɢs ᴛᴏ ǫᴜᴇᴜᴇ"),
        ])
        + msg_note("ᴜsᴇ /end ᴛᴏ sᴛᴏᴘ ᴀᴜᴛᴏᴘʟᴀʏ"),
    )

    if not was_playing and first:
        dm = await msg_send(
            bot, chat_id,
            msg_heading("❍ ɴᴏᴡ ᴘʟᴀʏɪɴɢ")
            + msg_kv([("ᴛɪᴛʟᴇ", f"<code>{msg_esc(short(first['title']))}</code>")]),
        )
        await play_song(chat_id, dm, first)

    try:
        await message.delete()
    except Exception:
        pass

