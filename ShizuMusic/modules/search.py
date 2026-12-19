"""
/search <song>  — shows the top 5 YouTube results as buttons, so you pick the right one
instead of trusting the first hit.
"""

import time
import uuid
from html import escape

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from ShizuMusic import LOGGER, bot
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.modules.play import _edit_status, _enqueue, ensure_assistant, is_blocked_query
from ShizuMusic.core.player import new_song_id
from ShizuMusic.utils import chat_settings as cs
from ShizuMusic.utils.buttons import btn
from ShizuMusic.utils.formatters import fmt_time, short
from ShizuMusic.utils.notify import drop, say
from ShizuMusic.utils.permissions import is_user_authorized
from ShizuMusic.utils.youtube import search_yt_many

_TTL = 300                                   # a result list stays clickable for 5 minutes
_pending: dict[str, dict] = {}
_last_search: dict[tuple[int, int], float] = {}


def _gc() -> None:
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["ts"] > _TTL]:
        _pending.pop(k, None)
    if len(_last_search) > 2000:
        _last_search.clear()


@bot.on_message(filters.group & filters.command(["search", "find"]) & group_allowed & user_allowed)
async def search_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    user = message.from_user
    uid = user.id if user else 0

    query = " ".join(message.command[1:]).strip()
    reply = message.reply_to_message
    if not query and reply and (reply.text or reply.caption):
        query = (reply.text or reply.caption).strip().splitlines()[0][:200]
    await drop(message)

    if not query:
        await say(chat_id, "<b>❍ Usage</b>\n<code>/search song name</code>", ttl=10)
        return
    if is_blocked_query(query):
        await say(chat_id, "<b>❍ This search is blocked</b>")
        return

    st = await cs.aget(chat_id)
    if st["play_mode"] == "admins" and not await is_user_authorized(message):
        await say(chat_id, "<b>⛔ Only admins can add songs in this chat</b>", ttl=6)
        return

    now = time.time()
    if uid and now - _last_search.get((chat_id, uid), 0) < max(2, config.COOLDOWN):
        await say(chat_id, "<b>❍ Slow down</b> — wait a few seconds", ttl=4)
        return
    _last_search[(chat_id, uid)] = now
    _gc()

    pm = await bot.send_message(chat_id, "<b>🔎 Searching…</b>", parse_mode=ParseMode.HTML)
    try:
        results = await search_yt_many(query, 5)
    except Exception as e:
        LOGGER.warning(f"[search] failed for '{query}': {e}")
        await _edit_status(pm, f"<b>❍ Search failed</b>\n<code>{escape(str(e))[:150]}</code>")
        return
    if not results:
        await _edit_status(pm, "<b>❍ No results found</b>")
        return

    token = uuid.uuid4().hex[:8]
    _pending[token] = {"chat_id": chat_id, "user_id": uid, "results": results, "ts": now}

    lines = [f"<b>🔎 Results for</b> <code>{escape(short(query, 40))}</code>\n"]
    for i, r in enumerate(results, start=1):
        too_long = r["duration_seconds"] > config.MAX_DURATION_SECONDS
        mark = "⛔ " if too_long else ""
        lines.append(f"<b>{i}.</b> {mark}{escape(short(r['title'], 48))} — <code>{fmt_time(r['duration_seconds'])}</code>")
    lines.append("\n<i>Tap a number to play it.</i>")

    kb = InlineKeyboardMarkup([
        [btn(str(i), callback_data=f"sx|{token}|{i - 1}", style="primary") for i in range(1, len(results) + 1)],
        [btn("✕ Cancel", callback_data=f"sx|{token}|x", style="danger")],
    ])
    try:
        await pm.edit_text(
            "\n".join(lines), parse_mode=ParseMode.HTML,
            reply_markup=kb, disable_web_page_preview=True,
        )
    except Exception as e:
        LOGGER.warning(f"[search] could not show results: {e}")
        _pending.pop(token, None)
        await _edit_status(pm, "<b>❍ Could not show the results</b>")


@bot.on_callback_query(filters.regex(r"^sx\|"), group=1)
async def search_pick(_, cbq: CallbackQuery) -> None:
    if not cbq.message:
        await cbq.answer()
        return

    parts = cbq.data.split("|")
    if len(parts) != 3:
        await cbq.answer()
        return
    _, token, choice = parts

    entry = _pending.get(token)
    if not entry or time.time() - entry["ts"] > _TTL or entry["chat_id"] != cbq.message.chat.id:
        _pending.pop(token, None)
        await cbq.answer("This search expired — use /search again", show_alert=True)
        await drop(cbq.message)
        return

    user = cbq.from_user
    if not (user and user.id == entry["user_id"]) and not await is_user_authorized(cbq):
        await cbq.answer("Only the person who searched (or an admin) can choose", show_alert=True)
        return

    if choice == "x":
        _pending.pop(token, None)
        await cbq.answer("Cancelled")
        await drop(cbq.message)
        return

    try:
        r = entry["results"][int(choice)]
    except (ValueError, IndexError):
        await cbq.answer()
        return

    if r["duration_seconds"] > config.MAX_DURATION_SECONDS:
        await cbq.answer(f"Too long — max {config.MAX_DURATION_SECONDS // 60} min", show_alert=True)
        return

    _pending.pop(token, None)
    await cbq.answer("Adding…")

    chat_id = entry["chat_id"]
    pm = cbq.message
    await _edit_status(pm, "<b>⏳ Processing...</b>")
    try:
        await pm.edit_reply_markup(None)
    except Exception:
        pass

    if not await ensure_assistant(chat_id, pm):
        return

    song = {
        "id":               new_song_id(),
        "url":              r["url"],
        "title":            r["title"],
        "duration":         fmt_time(r["duration_seconds"]),
        "duration_seconds": r["duration_seconds"],
        "requester":        (user.first_name if user else "Unknown") or "Unknown",
        "requester_id":     user.id if user else 0,
        "thumbnail":        r["thumbnail"],
        "video":            False,
    }
    await _enqueue(chat_id, song, pm)
