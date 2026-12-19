# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio
import os
import time
from datetime import timedelta

import psutil
import speedtest
from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
from ShizuMusic.utils.buttons import btn
from ShizuMusic import bot, assistant, bot_start_time
from ShizuMusic.modules.block import user_allowed
from ShizuMusic.utils.msg import (
    msg_edit,
    msg_esc,
    msg_heading,
    msg_kv,
    msg_send,
)


def supp_markup():
    return InlineKeyboardMarkup([[
        btn(text="🍬 sᴜᴘᴘᴏʀᴛ 🍬", url=config.SUPPORT_GROUP, style="primary"),
    ]])


async def _send_with_photo(chat_id: int, photo: str | None, caption: str, markup) -> None:
    """Normal photo + caption message; plain text if the photo cannot be sent."""
    if photo:
        try:
            await bot.send_photo(
                chat_id, photo, caption=caption,
                parse_mode=ParseMode.HTML, reply_markup=markup,
            )
            return
        except Exception:
            pass
    await msg_send(bot, chat_id, caption, reply_markup=markup)


# ── /ping ──────────────────────────────────────────────────────────────────────

@bot.on_message(filters.command("ping") & user_allowed)
async def ping_cmd(client, message: Message) -> None:

    chat_id = message.chat.id
    start   = time.perf_counter()
    pm      = await msg_send(
        bot, chat_id,
        msg_heading(f"❍ {msg_esc(client.me.first_name)} ɪs ᴘɪɴɢɪɴɢ..."),
    )
    latency = round((time.perf_counter() - start) * 1000)
    uptime  = str(timedelta(seconds=int(time.time() - bot_start_time)))
    cpu     = await asyncio.to_thread(psutil.cpu_percent, 1)

    process = psutil.Process(os.getpid())
    ram     = process.memory_info().rss / 1024 / 1024

    disk    = psutil.disk_usage("/")
    disk_str = (
        f"{disk.used // (1024**3)}GB / "
        f"{disk.total // (1024**3)}GB "
        f"({disk.percent}%)"
    )

    try:
        pytg_start = time.perf_counter()
        await assistant.get_me()
        pytg = round((time.perf_counter() - pytg_start) * 1000)
    except Exception:
        pytg = "N/A"

    try:
        await pm.delete()
    except Exception:
        pass

    caption = (
        msg_heading(f"🏓 ᴘᴏɴɢ : {latency}ms")
        + msg_kv([
            ("ᴜᴘᴛɪᴍᴇ", f"<code>{uptime}</code>"),
            ("ʀᴀᴍ", f"<code>{ram:.2f} MB</code>"),
            ("ᴄᴘᴜ", f"<code>{cpu}%</code>"),
            ("ᴅɪsᴋ", f"<code>{disk_str}</code>"),
            ("ᴘʏᴛɢᴄ", f"<code>{pytg}ms</code>"),
        ])
        + f"\n❍ ʙʏ » <a href=\"{config.SUPPORT_GROUP}\">IsʜᴀTᴜɴᴇs</a>"
    )

    await _send_with_photo(chat_id, config.PING_IMG_URL, caption, supp_markup())


# ── /speedtest ─────────────────────────────────────────────────────────────────

def _run_speedtest(m):
    try:
        st = speedtest.Speedtest()
        st.get_best_server()
        st.download()
        st.upload()
        st.results.share()
        return st.results.dict()
    except Exception:
        return None


@bot.on_message(
    filters.command(["speedtest", "spt"])
    & filters.user(config.OWNER_ID)
)
async def speedtest_cmd(client, message: Message) -> None:

    chat_id = message.chat.id
    m = await msg_send(bot, chat_id, msg_heading("❍ sᴛᴀʀᴛɪɴɢ sᴘᴇᴇᴅ ᴛᴇsᴛ, ᴘʟᴇᴀsᴇ ᴡᴀɪᴛ..."))

    loop   = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, _run_speedtest, m)

    if result is None:
        await msg_edit(m, msg_heading("❍ sᴘᴇᴇᴅᴛᴇsᴛ ғᴀɪʟᴇᴅ, ᴘʟᴇᴀsᴇ ᴛʀʏ ᴀɢᴀɪɴ"))
        return

    download = result["download"] / 1_000_000
    upload   = result["upload"]   / 1_000_000
    ping     = result["ping"]
    isp      = result["client"]["isp"]
    country  = result["client"]["country"]
    server   = result["server"]["name"]
    sponsor  = result["server"]["sponsor"]
    s_cc     = result["server"]["cc"]
    s_lat    = result["server"]["latency"]
    share    = result["share"]

    caption = (
        msg_heading("⚡ sᴘᴇᴇᴅᴛᴇsᴛ ʀᴇsᴜʟᴛs")
        + msg_kv([
            ("ɪsᴘ", f"<code>{msg_esc(isp)}</code>"),
            ("ᴄᴏᴜɴᴛʀʏ", f"<code>{msg_esc(country)}</code>"),
        ], headers=["ᴄʟɪᴇɴᴛ ɪɴғᴏ", ""])
        + msg_kv([
            ("ɴᴀᴍᴇ", f"<code>{msg_esc(server)}</code>"),
            ("sᴘᴏɴsᴏʀ", f"<code>{msg_esc(sponsor)}</code>"),
            ("ᴄᴏᴜɴᴛʀʏ", f"<code>{msg_esc(s_cc)}</code>"),
            ("ʟᴀᴛᴇɴᴄʏ", f"<code>{s_lat} ms</code>"),
        ], headers=["sᴇʀᴠᴇʀ ɪɴғᴏ", ""])
        + msg_kv([
            ("ᴘɪɴɢ", f"<code>{ping:.2f} ms</code>"),
            ("ᴅᴏᴡɴʟᴏᴀᴅ", f"<code>{download:.2f} Mbps</code>"),
            ("ᴜᴘʟᴏᴀᴅ", f"<code>{upload:.2f} Mbps</code>"),
        ], headers=["sᴘᴇᴇᴅ", ""])
        + f"\n❍ ʙʏ » <a href=\"{config.SUPPORT_GROUP}\">IsʜᴀTᴜɴᴇs</a>"
    )

    try:
        await m.delete()
    except Exception:
        pass
    await _send_with_photo(chat_id, share, caption, supp_markup())
