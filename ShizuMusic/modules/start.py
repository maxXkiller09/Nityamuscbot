# --------------------------------------------------------------------------------
# ShizuMusic © 2026
# Normal Telegram UI layer (classic HTML messages).
# --------------------------------------------------------------------------------

import logging

from pyrogram import filters
from pyrogram.enums import ChatType, ParseMode
from pyrogram.types import InlineKeyboardMarkup, Message

import config
from ShizuMusic import bot
from ShizuMusic.modules.block import user_allowed
from ShizuMusic.utils.buttons import btn
from ShizuMusic.utils.db import add_broadcast_chat, add_served_chat, add_served_user, mark_user_started
from ShizuMusic.utils.media import send_start_page
from ShizuMusic.utils.msg import msg_esc
from ShizuMusic.utils.ui import help_keyboard, safe_url

LOGGER = logging.getLogger(__name__)


@bot.on_message(filters.command("start") & user_allowed)
async def start_handler(_, message: Message) -> None:
    if not message.from_user:
        return

    uid = message.from_user.id
    name = message.from_user.first_name or "User"
    chat_id = message.chat.id
    chat_type = message.chat.type

    # FIX: the /start message is only cleaned up in GROUPS. In a private chat it
    # used to be deleted *before* the reply was sent — if the reply then failed
    # (bad media link, flood, …) the user was left with a completely empty chat
    # and Telegram jumped back, which looked like "the bot clears the chat".
    if chat_type != ChatType.PRIVATE:
        try:
            await message.delete()
        except Exception:
            pass

    is_new_user = False
    try:
        add_served_user(uid)
        is_new_user = mark_user_started(uid)
        add_served_chat(chat_id)
    except Exception:
        pass

    if chat_type == ChatType.PRIVATE:
        # video -> photo -> text, every step guarded (see utils/media.py)
        await send_start_page(chat_id, uid, name)

        try:
            add_broadcast_chat(chat_id, "private")
        except Exception:
            pass

        # Log ONLY the first /start for each user.
        if is_new_user and config.LOGGER_ID:
            try:
                username = message.from_user.username
                username_display = f"@{username}" if username else "N/A"
                log_text = (
                    "🆕 <b>New User Started</b>\n\n"
                    f"👤 <b>Name:</b> <a href=\"tg://user?id={uid}\">{msg_esc(name)}</a>\n"
                    f"🆔 <b>ID:</b> <code>{uid}</code>\n"
                    f"🔗 <b>Username:</b> {username_display}"
                )
                await bot.send_message(
                    config.LOGGER_ID, log_text,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
            except Exception as e:
                LOGGER.warning(f"[start_handler] logger failed: {e}")
        return

    # Group /start — keep it compact and normal.
    me = getattr(bot, "me", None) or await bot.get_me()
    bot_username = me.username
    chat_title = msg_esc(message.chat.title or "this chat")
    text = (
        f"🎧 <b>{msg_esc(config.BOT_NAME)}</b>\n\n"
        f"Thanks for adding me to <b>{chat_title}</b>, {msg_esc(name)}!\n"
        "Use <code>/play song name</code> to start music.\n"
        "Please make me an admin with <b>Manage Video Chats</b>."
    )
    rows = []
    if bot_username:
        rows.append([btn(
            "➕ Add Me To Another Group",
            url=f"https://t.me/{bot_username}?startgroup=true",
            style="primary",
        )])
    support = safe_url(config.SUPPORT_GROUP)
    if support:
        rows.append([btn("💬 Support", url=support, style="primary")])
    rows.append([btn("📚 Help", callback_data="show_help", style="primary")])

    try:
        await bot.send_message(
            chat_id, text, parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(rows),
        )
    except Exception as e:
        LOGGER.warning(f"[start_handler] group start failed: {e}")
        return
    try:
        add_broadcast_chat(chat_id, "group")
    except Exception:
        pass


@bot.on_message(filters.command("help") & user_allowed)
async def help_handler(_, message: Message) -> None:
    if message.chat.type != ChatType.PRIVATE:   # never delete the user's command in a private chat
        try:
            await message.delete()
        except Exception:
            pass

    text = (
        f"📚 <b>{config.BOT_NAME} Help</b>\n\n"
        "Choose a category below to view its commands.\n\n"
        "🎵 <b>Playback:</b> /play, /vplay, /skip, /pause, /resume\n"
        "🔁 <b>Autoplay:</b> /autoplay, /end\n"
        "🎚️ <b>Effects:</b> /speed, /bass, /effects\n"
        "ℹ️ <b>Info:</b> /id, /stats"
    )
    try:
        await bot.send_message(
            message.chat.id, text, parse_mode=ParseMode.HTML,
            reply_markup=help_keyboard(),
        )
    except Exception as e:
        LOGGER.warning(f"[help_handler] {e}")
