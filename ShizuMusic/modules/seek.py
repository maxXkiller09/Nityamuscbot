# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import time

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from ShizuMusic import bot, call_py, LOGGER
from ShizuMusic.core.player import get_position, refresh_player, set_position
from ShizuMusic.core.queue import peek_current
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils.formatters import fmt_time, parse_dur, progress_bar, short
from ShizuMusic.utils.msg import (
    msg_edit,
    msg_esc,
    msg_heading,
    msg_kv,
    msg_note,
    msg_send,
)
from ShizuMusic.utils.youtube import resolve_stream

# ── Seek state (delegates to the player clock, which is pause-aware) ──────────

def set_seek_state(chat_id: int, offset: int) -> None:
    set_position(chat_id, offset)


def get_current_position(chat_id: int) -> int:
    return get_position(chat_id)


def clear_seek_state(chat_id: int) -> None:
    pass


# ── Internal seek ──────────────────────────────────────────────────────────────

async def _seek_to(chat_id: int, target_sec: int, message: Message) -> None:
    from pytgcalls.types import AudioQuality, MediaStream

    song = peek_current(chat_id)
    if not song:
        await msg_send(bot, chat_id, msg_heading("❍ ɴᴏᴛʜɪɴɢ ɪs ᴘʟᴀʏɪɴɢ ʀɪɢʜᴛ ɴᴏᴡ"))
        return

    total_sec  = parse_dur(song.get("duration", "0:00"))
    target_sec = max(0, min(target_sec, total_sec - 1))

    pm = await msg_send(
        bot, chat_id,
        msg_heading("⏩ sᴇᴇᴋɪɴɢ...")
        + msg_kv([("ᴛᴏ", f"<code>{fmt_time(target_sec)}</code>")]),
    )

    try:
        media_path = await resolve_stream(song["url"])
    except Exception as e:
        await msg_edit(
            pm,
            msg_heading("❍ sᴇᴇᴋ ғᴀɪʟᴇᴅ — ᴄᴏᴜʟᴅ ɴᴏᴛ ʀᴇsᴏʟᴠᴇ sᴛʀᴇᴀᴍ")
            + msg_note(f"<code>{msg_esc(e)}</code>"),
        )
        return

    try:
        await call_py.change_stream(
            chat_id,
            MediaStream(
                media_path,
                audio_parameters=AudioQuality.HIGH,
                video_flags=MediaStream.Flags.IGNORE,
                ffmpeg_parameters=f"-ss {target_sec}",
            ),
        )
    except Exception:
        try:
            await call_py.play(
                chat_id,
                MediaStream(
                    media_path,
                    audio_parameters=AudioQuality.HIGH,
                    video_flags=MediaStream.Flags.IGNORE,
                    ffmpeg_parameters=f"-ss {target_sec}",
                ),
            )
        except Exception as e2:
            await msg_edit(
                pm,
                msg_heading("❍ sᴇᴇᴋ ғᴀɪʟᴇᴅ")
                + msg_note(f"<code>{msg_esc(e2)}</code>"),
            )
            return

    set_position(chat_id, target_sec)

    # No new post: the existing player post is simply refreshed (progress bar jumps).
    try:
        await pm.delete()
    except Exception:
        pass
    await refresh_player(chat_id, caption=False)


# ── /seek ──────────────────────────────────────────────────────────────────────

@bot.on_message(
    filters.group
    & filters.regex(r"^/seek(?:@\w+)?\s+(?P<sec>\d+)$")
    & group_allowed
    & user_allowed
)
async def seek_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    song    = peek_current(chat_id)

    if not song:
        await msg_send(bot, chat_id, msg_heading("❍ ɴᴏ sᴏɴɢ ɪs ᴄᴜʀʀᴇɴᴛʟʏ ᴘʟᴀʏɪɴɢ"))
        return

    sec = int(message.matches[0].group("sec"))
    if sec < 1:
        await msg_send(
            bot, chat_id,
            msg_heading("❍ ᴘʟᴇᴀsᴇ ᴘʀᴏᴠɪᴅᴇ ᴀ ɴᴜᴍʙᴇʀ ᴏғ sᴇᴄᴏɴᴅs ɢʀᴇᴀᴛᴇʀ ᴛʜᴀɴ 0")
            + msg_kv([("ᴜsᴀɢᴇ", "<code>/seek 30</code>")]),
        )
        return

    current_pos = get_current_position(chat_id)
    target      = current_pos + sec
    total_sec   = parse_dur(song.get("duration", "0:00"))

    if current_pos >= total_sec - 1:
        await msg_send(bot, chat_id, msg_heading("❍ sᴏɴɢ ɪs ᴀʟᴍᴏsᴛ ғɪɴɪsʜᴇᴅ, ᴄᴀɴɴᴏᴛ sᴇᴇᴋ ғᴏʀᴡᴀʀᴅ"))
        return

    if target >= total_sec:
        await msg_send(
            bot, chat_id,
            msg_heading("❍ ᴄᴀɴɴᴏᴛ sᴇᴇᴋ ᴛʜᴀᴛ ғᴀʀ ғᴏʀᴡᴀʀᴅ")
            + msg_kv([
                ("ᴄᴜʀʀᴇɴᴛ ᴘᴏsɪᴛɪᴏɴ", f"<code>{fmt_time(current_pos)}</code>"),
                ("sᴏɴɢ ᴅᴜʀᴀᴛɪᴏɴ", f"<code>{fmt_time(total_sec)}</code>"),
            ]),
        )
        return

    try:
        await message.delete()
    except Exception:
        pass

    await _seek_to(chat_id, target, message)


# ── /seekback ──────────────────────────────────────────────────────────────────

@bot.on_message(
    filters.group
    & filters.regex(r"^/seekback(?:@\w+)?\s+(?P<sec>\d+)$")
    & group_allowed
    & user_allowed
)
async def seekback_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    song    = peek_current(chat_id)

    if not song:
        await msg_send(bot, chat_id, msg_heading("❍ ɴᴏ sᴏɴɢ ɪs ᴄᴜʀʀᴇɴᴛʟʏ ᴘʟᴀʏɪɴɢ"))
        return

    sec = int(message.matches[0].group("sec"))
    if sec < 1:
        await msg_send(
            bot, chat_id,
            msg_heading("❍ ᴘʟᴇᴀsᴇ ᴘʀᴏᴠɪᴅᴇ ᴀ ɴᴜᴍʙᴇʀ ᴏғ sᴇᴄᴏɴᴅs ɢʀᴇᴀᴛᴇʀ ᴛʜᴀɴ 0")
            + msg_kv([("ᴜsᴀɢᴇ", "<code>/seekback 30</code>")]),
        )
        return

    target = max(0, get_current_position(chat_id) - sec)

    try:
        await message.delete()
    except Exception:
        pass

    await _seek_to(chat_id, target, message)


# ── /seek (no args) ────────────────────────────────────────────────────────────

@bot.on_message(
    filters.group
    & filters.regex(r"^/seek(?:@\w+)?$")
    & group_allowed
    & user_allowed
)
async def seek_usage(_, message: Message) -> None:
    chat_id = message.chat.id
    song    = peek_current(chat_id)

    usage_rows = [
        ("/seek 30", "ғᴏʀᴡᴀʀᴅ 30 sᴇᴄᴏɴᴅs"),
        ("/seekback 30", "ʙᴀᴄᴋᴡᴀʀᴅ 30 sᴇᴄᴏɴᴅs"),
    ]

    if song:
        pos       = get_current_position(chat_id)
        total_sec = parse_dur(song.get("duration", "0:00"))
        await msg_send(
            bot, chat_id,
            msg_heading("❍ sᴇᴇᴋ ᴜsᴀɢᴇ")
            + msg_kv([("ᴄᴜʀʀᴇɴᴛ ᴘᴏsɪᴛɪᴏɴ",
                              f"<code>{fmt_time(pos)}</code> / <code>{fmt_time(total_sec)}</code>")])
            + msg_kv(usage_rows, headers=["ᴄᴏᴍᴍᴀɴᴅ", "ᴅᴇsᴄʀɪᴘᴛɪᴏɴ"]),
        )
    else:
        await msg_send(
            bot, chat_id,
            msg_heading("❍ sᴇᴇᴋ ᴜsᴀɢᴇ")
            + msg_kv(usage_rows, headers=["ᴄᴏᴍᴍᴀɴᴅ", "ᴅᴇsᴄʀɪᴘᴛɪᴏɴ"]),
        )

