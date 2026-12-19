"""
/settings  — per-chat control panel (admins):  who can add songs · auto-leave · vote-skip · queue limit
/volume    — playback volume 1-200 %
"""

import asyncio
from html import escape

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from ShizuMusic import LOGGER, bot, call_py
from ShizuMusic.core.queue import queue_size
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.utils import chat_settings as cs
from ShizuMusic.utils.buttons import btn
from ShizuMusic.utils.notify import drop, say
from ShizuMusic.utils.permissions import is_user_authorized


def _panel(st: dict) -> tuple[str, InlineKeyboardMarkup]:
    queue_txt = str(st["max_queue"]) if st["max_queue"] else f"{config.QUEUE_LIMIT} (default)"
    mode_txt = "Admins only" if st["play_mode"] == "admins" else "Everyone"
    leave_txt = "ON" if st["auto_leave"] else "OFF"

    text = (
        "<b>⚙️ Chat settings</b>\n\n"
        f"👥 Who can add songs: <b>{mode_txt}</b>\n"
        f"🚪 Leave an empty voice chat: <b>{leave_txt}</b>\n"
        f"🗳 Votes needed to skip: <b>{st['vote_threshold']}</b>\n"
        f"📚 Queue limit: <b>{escape(queue_txt)}</b>\n"
        f"🔊 Volume: <b>{st['volume']}%</b>  <i>(change with /volume)</i>\n\n"
        "<i>Tap a button to change it — admins only.</i>"
    )
    kb = InlineKeyboardMarkup([
        [btn(f"👥 Add songs: {mode_txt}", callback_data="cs|mode", style="primary")],
        [btn(f"🚪 Auto-leave: {leave_txt}", callback_data="cs|leave", style="primary")],
        [btn(f"🗳 Vote-skip: {st['vote_threshold']}", callback_data="cs|vote", style="primary"),
         btn(f"📚 Queue: {st['max_queue'] or 'default'}", callback_data="cs|queue", style="primary")],
        [btn("✕ Close", callback_data="cs|close", style="danger")],
    ])
    return text, kb


@bot.on_message(filters.group & filters.command(["settings", "setting"]) & group_allowed & user_allowed)
async def settings_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    await drop(message)
    if not await is_user_authorized(message):
        await say(chat_id, "<b>⛔ Only admins can open the settings</b>")
        return
    text, kb = _panel(await cs.aget(chat_id))
    try:
        await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except Exception as e:
        LOGGER.warning(f"[settings] could not send panel: {e}")


# group=1 so this runs next to the main callback handler (Pyrogram runs one handler per group)
@bot.on_callback_query(filters.regex(r"^cs\|"), group=1)
async def settings_cb(_, cbq: CallbackQuery) -> None:
    if not cbq.message:
        await cbq.answer()
        return
    chat_id = cbq.message.chat.id

    if not await is_user_authorized(cbq):
        await cbq.answer("Admins only", show_alert=True)
        return

    action = cbq.data.split("|", 1)[1]
    if action == "close":
        await cbq.answer()
        await drop(cbq.message)
        return

    st = await cs.aget(chat_id)
    if action == "mode":
        st = await cs.aset(chat_id, play_mode="admins" if st["play_mode"] == "everyone" else "everyone")
    elif action == "leave":
        st = await cs.aset(chat_id, auto_leave=not st["auto_leave"])
    elif action == "vote":
        st = await cs.aset(chat_id, vote_threshold=cs.next_choice(cs.VOTE_CHOICES, st["vote_threshold"]))
    elif action == "queue":
        st = await cs.aset(chat_id, max_queue=cs.next_choice(cs.QUEUE_CHOICES, st["max_queue"]))
    else:
        await cbq.answer()
        return

    text, kb = _panel(st)
    try:
        await cbq.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except MessageNotModified:
        pass
    except Exception as e:
        LOGGER.debug(f"[settings] panel edit failed: {e}")
    await cbq.answer("Saved ✓")


# ── volume ────────────────────────────────────────────────────────────────────

async def apply_volume(chat_id: int) -> bool:
    """Push the chat's saved volume to the running call. False if this build can't."""
    fn = getattr(call_py, "change_volume_call", None)
    if fn is None:
        return False
    try:
        await fn(chat_id, cs.peek(chat_id)["volume"])
        return True
    except Exception as e:
        LOGGER.debug(f"[volume] could not apply in {chat_id}: {e}")
        return False


async def reapply_volume_if_custom(chat_id: int) -> None:
    """Called when a new song starts: a fresh stream may reset the call volume."""
    await cs.aget(chat_id)
    if cs.peek(chat_id)["volume"] != 100:
        await asyncio.sleep(1.5)
        await apply_volume(chat_id)


@bot.on_message(filters.group & filters.command(["volume", "vol"]) & group_allowed & user_allowed)
async def volume_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    await drop(message)
    if not await is_user_authorized(message):
        return

    st = await cs.aget(chat_id)
    args = message.command[1:]
    if not args:
        await say(chat_id, f"<b>🔊 Volume:</b> <code>{st['volume']}%</code>\n<i>Use /volume 1-200</i>")
        return
    try:
        v = int(args[0].strip("%"))
        assert 1 <= v <= 200
    except Exception:
        await say(chat_id, "<b>❍ Send a number between 1 and 200</b>\n<code>/volume 150</code>")
        return

    await cs.aset(chat_id, volume=v)
    if queue_size(chat_id):
        ok = await apply_volume(chat_id)
        note = "" if ok else "\n<i>Saved — it will apply from the next song.</i>"
    else:
        note = "\n<i>Saved for the next time music plays.</i>"
    await say(chat_id, f"<b>🔊 Volume set to</b> <code>{v}%</code>{note}")
