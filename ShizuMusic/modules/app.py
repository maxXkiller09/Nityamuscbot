"""/app - opens the Telegram Mini App music player (private chat)."""
from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardMarkup, WebAppInfo

import config
from ShizuMusic import bot
from ShizuMusic.modules.block import user_allowed
from ShizuMusic.utils.buttons import btn


@bot.on_message(filters.command(["app", "player"]) & filters.private & user_allowed)
async def app_cmd(_, message):
    if not config.WEBAPP_URL:
        return await message.reply_text("Mini App is not configured yet (set WEBAPP_URL).")
    await message.reply_text(
        "🎧 <b>Nitya Tunes - your music, playlists and favorites in one app.</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=InlineKeyboardMarkup([[
            btn("🎧 Open Nitya Tunes", web_app=WebAppInfo(url=f"{config.WEBAPP_URL}/app"), style="primary")
        ]]),
    )
