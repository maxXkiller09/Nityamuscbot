"""
Personal favorites (saved per user, work in every chat):

    ❤ button on the player  ·  /fav          save the song that is playing
    /favs                                      show your list (+ queue-all / clear buttons)
    /playfav [n|all]                           queue one favorite, or all of them
    /unfav <n>                                 remove favorite number n
"""

from html import escape

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import config
from ShizuMusic import LOGGER, bot
from ShizuMusic.core.player import new_song_id
from ShizuMusic.core.queue import peek_current
from ShizuMusic.modules.block import group_allowed, user_allowed
from ShizuMusic.modules.play import _edit_status, enqueue_many, ensure_assistant
from ShizuMusic.utils import chat_settings as cs
from ShizuMusic.utils.buttons import btn
from ShizuMusic.utils.favorites_db import MAX_FAVORITES, add_fav, clear_favs, list_favs, remove_fav
from ShizuMusic.utils.formatters import fmt_time, short
from ShizuMusic.utils.notify import drop, say
from ShizuMusic.utils.permissions import is_user_authorized

_ADD_RESULT = {
    "added":       "❤️ Saved to your favorites",
    "exists":      "Already in your favorites",
    "full":        f"Your favorites are full ({MAX_FAVORITES} songs) — remove one with /unfav",
    "unsupported": "Only YouTube songs can be saved",
    "nodb":        "The database is offline right now",
    "error":       "Could not save — try again later",
}


def _to_song(item: dict, user) -> dict:
    return {
        "id":               new_song_id(),
        "url":              item["url"],
        "title":            item["title"],
        "duration":         item.get("duration") or fmt_time(item.get("duration_seconds", 0)),
        "duration_seconds": int(item.get("duration_seconds") or 0),
        "requester":        (user.first_name if user else "Unknown") or "Unknown",
        "requester_id":     user.id if user else 0,
        "thumbnail":        item.get("thumbnail") or "",
        "video":            False,
    }


async def _queue_items(chat_id: int, items: list[dict], user, pm) -> None:
    """Queue favorites in a chat (checks the assistant, the duration limit and the queue limit)."""
    st = await cs.aget(chat_id)
    if st["play_mode"] == "admins" and not (user and await _is_admin_id(chat_id, user.id)):
        await _edit_status(pm, "<b>⛔ Only admins can add songs in this chat</b>")
        return
    if not await ensure_assistant(chat_id, pm):
        return
    songs = [_to_song(i, user) for i in items if int(i.get("duration_seconds") or 0) <= config.MAX_DURATION_SECONDS]
    if not songs:
        await _edit_status(pm, "<b>❍ Those songs are longer than the limit</b>")
        return
    await enqueue_many(chat_id, songs, pm)


async def _is_admin_id(chat_id: int, user_id: int) -> bool:
    from pyrogram.enums import ChatMemberStatus
    if user_id in (config.OWNER_ID, 777000):
        return True
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.OWNER, ChatMemberStatus.ADMINISTRATOR)
    except Exception:
        return False


# ── commands ──────────────────────────────────────────────────────────────────

@bot.on_message(filters.group & filters.command(["fav", "favorite"]) & group_allowed & user_allowed)
async def fav_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    user = message.from_user
    await drop(message)
    song = peek_current(chat_id)
    if not song:
        await say(chat_id, "<b>❍ Nothing is playing right now</b>")
        return
    if not user:
        return
    res = await add_fav(user.id, song)
    extra = f"\n<code>{escape(short(str(song.get('title', '')), 40))}</code>" if res == "added" else ""
    await say(chat_id, f"<b>{_ADD_RESULT.get(res, 'Done')}</b>{extra}", ttl=8)


def _list_view(items: list[dict], uid: int, in_group: bool) -> tuple[str, InlineKeyboardMarkup | None]:
    if not items:
        return ("<b>❤️ Your favorites</b>\n\nNothing saved yet.\n"
                "Tap ❤ on the player or send <code>/fav</code> while a song plays."), None
    lines = [f"<b>❤️ Your favorites</b> ({len(items)}/{MAX_FAVORITES})\n"]
    for i, it in enumerate(items[:20], start=1):
        lines.append(f"<b>{i}.</b> {escape(short(it['title'], 46))} — <code>{fmt_time(it.get('duration_seconds', 0))}</code>")
    if len(items) > 20:
        lines.append(f"…and {len(items) - 20} more")
    lines.append("\n<code>/playfav 3</code> plays #3 · <code>/unfav 3</code> removes it")
    rows = []
    if in_group:
        rows.append([btn(f"▶ Queue all ({len(items)})", callback_data=f"fav|all|{uid}", style="success")])
    else:
        lines.append("<i>Open a group chat and use /playfav to play them.</i>")
    rows.append([btn("🗑 Clear all", callback_data=f"fav|clr|{uid}", style="danger")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


@bot.on_message(filters.command(["favs", "favorites", "myfavs"]) & group_allowed & user_allowed)
async def favs_cmd(_, message: Message) -> None:
    user = message.from_user
    if not user:
        return
    in_group = message.chat.type.name in ("GROUP", "SUPERGROUP")
    if in_group:
        await drop(message)
    items = await list_favs(user.id)
    text, kb = _list_view(items, user.id, in_group)
    try:
        await bot.send_message(message.chat.id, text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except Exception as e:
        LOGGER.warning(f"[favorites] could not send list: {e}")


@bot.on_message(filters.group & filters.command(["playfav", "pfav"]) & group_allowed & user_allowed)
async def playfav_cmd(_, message: Message) -> None:
    chat_id = message.chat.id
    user = message.from_user
    await drop(message)
    if not user:
        return
    items = await list_favs(user.id)
    if not items:
        await say(chat_id, "<b>❍ No favorites yet</b>\nUse <code>/fav</code> while a song plays.")
        return

    args = message.command[1:]
    if args and args[0].lower() != "all":
        try:
            n = int(args[0])
            assert 1 <= n <= len(items)
        except Exception:
            await say(chat_id, f"<b>❍ Pick a number from 1 to {len(items)}</b> (or <code>all</code>)")
            return
        items = [items[n - 1]]

    pm = await bot.send_message(chat_id, "<b>⏳ Processing...</b>", parse_mode=ParseMode.HTML)
    await _queue_items(chat_id, items, user, pm)


@bot.on_message(filters.command(["unfav", "rmfav"]) & group_allowed & user_allowed)
async def unfav_cmd(_, message: Message) -> None:
    user = message.from_user
    chat_id = message.chat.id
    if not user:
        return
    if message.chat.type.name in ("GROUP", "SUPERGROUP"):
        await drop(message)
    args = message.command[1:]
    try:
        n = int(args[0])
    except Exception:
        await say(chat_id, "<b>❍ Usage</b>\n<code>/unfav 3</code> — remove favorite #3 (see /favs)")
        return
    gone = await remove_fav(user.id, n)
    if gone:
        await say(chat_id, f"<b>🗑 Removed</b>\n<code>{escape(short(gone['title'], 44))}</code>")
    else:
        await say(chat_id, "<b>❍ No favorite with that number</b>")


# ── buttons (player ❤ button + list buttons) ──────────────────────────────────

@bot.on_callback_query(filters.regex(r"^fav\|"), group=1)
async def fav_cb(_, cbq: CallbackQuery) -> None:
    user = cbq.from_user
    if not cbq.message or not user:
        await cbq.answer()
        return
    chat_id = cbq.message.chat.id
    parts = cbq.data.split("|")
    action = parts[1] if len(parts) > 1 else ""

    # ❤ on the player post: save the song for whoever tapped it
    if action == "add":
        song = peek_current(chat_id)
        if not song:
            await cbq.answer("Nothing is playing", show_alert=True)
            return
        res = await add_fav(user.id, song)
        await cbq.answer(_ADD_RESULT.get(res, "Done"), show_alert=(res in ("full", "unsupported", "nodb")))
        return

    # the rest belongs to one person's list
    try:
        owner_id = int(parts[2])
    except (IndexError, ValueError):
        await cbq.answer()
        return
    if user.id != owner_id:
        await cbq.answer("This is someone else's list — send /favs for yours", show_alert=True)
        return

    if action == "clr":
        n = await clear_favs(user.id)
        await cbq.answer("Cleared")
        try:
            await cbq.message.edit_text(f"<b>🗑 Removed {n} favorite(s)</b>", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        return

    if action == "all":
        if cbq.message.chat.type.name not in ("GROUP", "SUPERGROUP"):
            await cbq.answer("Use this in a group chat", show_alert=True)
            return
        items = await list_favs(user.id)
        if not items:
            await cbq.answer("Your list is empty", show_alert=True)
            return
        await cbq.answer("Queuing…")
        pm = cbq.message
        await _edit_status(pm, "<b>⏳ Processing...</b>")
        try:
            await pm.edit_reply_markup(None)
        except Exception:
            pass
        await _queue_items(chat_id, items, user, pm)
        return

    await cbq.answer()
