# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio
import random

from pyrogram import enums
from pyrogram.enums import ParseMode
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup

import config
from ShizuMusic.utils.buttons import btn
from ShizuMusic import bot, call_py
from ShizuMusic.core.call import leave_vc
from ShizuMusic.core.player import (
    get_loop,
    pause_playback,
    refresh_player,
    refresh_queue_posts,
    remove_queued,
    resume_playback,
    set_loop,
    skip_current,
)
from ShizuMusic.core.queue import (
    clear_upcoming,
    find_by_id,
    get_queue,
    move_to_front,
    queue_size,
    shuffle_upcoming,
)
from ShizuMusic.utils.db import is_user_blocked_db
from ShizuMusic.utils.ui import (
    help_category_keyboard,
    help_keyboard,
    help_text,
    safe_url,
    start_caption,
    start_keyboard,
)
from ShizuMusic.utils.formatters import short
from ShizuMusic.utils.media import send_start_page
from ShizuMusic.utils.helpers import delete_file
from ShizuMusic.utils.msg import msg_esc
from ShizuMusic.utils.permissions import is_user_authorized


# ── Help menu layout ──────────────────────────────────────────────────────────[...]
#
#   Row 1 : [ᴧᴅᴍɪɴ]  [ᴧ-ᴘʟᴀʏ]  [ɢ-ᴄᴧsᴛ]
#   Row 2 : [ʙʟ-ᴄʜᴧᴛ] [ʙʟ-ᴜsᴇʀs] [ᴘɪɴɢ]
#   Row 3 : [ᴘʟᴀʏ]   [sᴘᴇᴇᴅ]   [ɪɴғᴏ]
#   Row 4 :          [⌯ ʜᴏᴍᴇ ⌯]
#
# ──────────────────────────────────────────────────────────────────[...]

_HELP_KB = InlineKeyboardMarkup([
    [
        btn("ᴧᴅᴍɪɴ",    callback_data="help_admin",    style="primary"),
        btn("ᴧ-ᴘʟᴀʏ",   callback_data="help_autoplay", style="primary"),
        btn("ɢ-ᴄᴧsᴛ",   callback_data="help_gcast",    style="primary"),
    ],
    [
        btn("ʙʟ-ᴄʜᴧᴛ",  callback_data="help_blchat",  style="primary"),
        btn("ʙʟ-ᴜsᴇʀs", callback_data="help_blusers", style="primary"),
        btn("ᴘɪɴɢ",     callback_data="help_ping",    style="primary"),
    ],
    [
        btn("ᴘʟᴀʏ",     callback_data="help_play",  style="primary"),
        btn("sᴘᴇᴇᴅ",    callback_data="help_speed", style="primary"),
        btn("ɪɴғᴏ",     callback_data="help_info",  style="primary"),
    ],
    [
        btn("⌯ ʜᴏᴍᴇ ⌯", callback_data="go_back", style="primary"),
    ],
])

# Reference screenshots show BOTH a Back and a Close row under every category
# screen — matched here (Back = blue, Close = red).
_BACK_KB = InlineKeyboardMarkup([
    [btn("⌯ ʙᴀᴄᴋ ⌯",  callback_data="show_help", style="primary")],
    [btn("⌯ ᴄʟᴏsᴇ ⌯", callback_data="close_help", style="primary")],
])

# ── Help texts ────────────────────────────────────────────────────────────[...]
# Same commands/wording as the old ASCII-box version, restructured into a real
# heading + description + Command/Description table.
# Note: photo parameter will be passed at render time from callback handler

_HELP_TEXTS = {

    "help_admin": {
        "title": "⚙️ ᴀᴅᴍɪɴ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ᴄᴏʀᴇ ᴘʟᴀʏʙᴀᴄᴋ ᴄᴏɴᴛʀᴏʟs ғᴏʀ ᴄʜᴀᴛ ᴀᴅᴍɪɴs.",
        "rows": [
            ("/loop [1-10|off]", "ʟᴏᴏᴘ ᴛʜᴇ ᴄᴜʀʀᴇɴᴛ sᴏɴɢ"),
            ("/shuffle", "sʜᴜғғʟᴇ ᴡᴀɪᴛɪɴɢ sᴏɴɢs"),
            ("/remove &lt;n&gt;", "ʀᴇᴍᴏᴠᴇ Qᴜᴇᴜᴇ #n"),
            ("/skip [n]", "sᴋɪᴘ ᴏɴᴇ ᴏʀ ᴍᴀɴʏ sᴏɴɢs"),
            ("/pause", "ᴘᴀᴜsᴇ ᴄᴜʀʀᴇɴᴛ ᴘʟᴀʏʙᴀᴄᴋ"),
            ("/resume", "ʀᴇsᴜᴍᴇ ᴘᴀᴜsᴇᴅ ᴘʟᴀʏʙᴀᴄᴋ"),
            ("/skip", "sᴋɪᴘ ᴛᴏ ɴᴇxᴛ sᴏɴɢ"),
            ("/stop, /end", "sᴛᴏᴘ ᴘʟᴀʏʙᴀᴄᴋ &amp; ʟᴇᴀᴠᴇ ᴠᴄ"),
            ("/clear", "ᴄʟᴇᴀʀ ᴀʟʟ sᴏɴɢs ɪɴ ǫᴜᴇᴜᴇ"),
            ("/seek &lt;seconds&gt;", "sᴇᴇᴋ ғᴏʀᴡᴀʀᴅ ʙʏ ɴ sᴇᴄᴏɴᴅs"),
            ("/seekback &lt;seconds&gt;", "sᴇᴇᴋ ʙᴀᴄᴋᴡᴀʀᴅ ʙʏ ɴ sᴇᴄᴏɴᴅs"),
            ("/reboot", "ʀᴇsᴇᴛ ᴄʜᴀᴛ sᴛᴀᴛᴇ &amp; ʟᴇᴀᴠᴇ ᴠᴄ"),
        ],
    },

    "help_autoplay": {
        "title": "🔁 ᴀᴜᴛᴏᴘʟᴀʏ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ᴋᴇᴇᴘ ᴛʜᴇ ǫᴜᴇᴜᴇ ɢᴏɪɴɢ ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ ʙᴀsᴇᴅ ᴏɴ ᴀ ǫᴜᴇʀʏ.",
        "rows": [
            ("/autoplay &lt;query&gt;", "ᴄᴏɴᴛɪɴᴜᴏᴜsʟʏ ᴘʟᴀʏ sᴏɴɢs ʙᴀsᴇᴅ ᴏɴ ʏᴏᴜʀ ǫᴜᴇʀʏ"),
            ("/end, /stop", "sᴛᴏᴘ ᴀᴜᴛᴏᴘʟᴀʏ &amp; ᴄʟᴇᴀʀ ǫᴜᴇᴜᴇ"),
            ("<code>/autoplay sidhu moose wala</code>", "ᴇxᴀᴍᴘʟᴇ"),
            ("<code>/autoplay arijit singh</code>", "ᴇxᴀᴍᴘʟᴇ"),
        ],
    },

    "help_gcast": {
        "title": "📢 ɢ-ᴄᴀsᴛ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ʙʀᴏᴀᴅᴄᴀsᴛ ᴛᴏ ᴇᴠᴇʀʏ sᴇʀᴠᴇᴅ ᴄʜᴀᴛ (ᴏᴡɴᴇʀ ᴏɴʟʏ).",
        "rows": [
            ("/broadcast, /gcast", "ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴍsɢ ᴏʀ ᴛʏᴘᴇ ᴛᴇxᴛ"),
            ("-pin", "ᴘɪɴ sɪʟᴇɴᴛʟʏ ɪɴ ɢʀᴏᴜᴘs"),
            ("-pinloud", "ᴘɪɴ ᴡɪᴛʜ ɴᴏᴛɪғɪᴄᴀᴛɪᴏɴ"),
            ("-nogroup", "sᴋɪᴘ ɢʀᴏᴜᴘs"),
            ("-user", "ᴀʟsᴏ sᴇɴᴅ ᴛᴏ ᴜsᴇʀs"),
        ],
    },

    "help_blchat": {
        "title": "🚫 ʙʟ-ᴄʜᴀᴛ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ʙʟᴏᴄᴋ ᴏʀ ᴜɴʙʟᴏᴄᴋ ᴡʜᴏʟᴇ ɢʀᴏᴜᴘs (ᴏᴡɴᴇʀ ᴏɴʟʏ).",
        "rows": [
            ("/gblock", "ʙʟᴏᴄᴋ ᴄᴜʀʀᴇɴᴛ ɢʀᴏᴜᴘ — ɴᴏ ᴄᴏᴍᴍᴀɴᴅs ᴡɪʟʟ ᴡᴏʀᴋ"),
            ("/gblock &lt;-100xxxxxxx&gt;", "ʙʟᴏᴄᴋ ʙʏ ᴄʜᴀᴛ ɪᴅ"),
            ("/gunblock", "ᴜɴʙʟᴏᴄᴋ ɢʀᴏᴜᴘ"),
            ("/gunblock &lt;-100xxxxxxx&gt;", "ᴜɴʙʟᴏᴄᴋ ʙʏ ᴄʜᴀᴛ ɪᴅ"),
            ("/blocklist", "sʜᴏᴡ ᴀʟʟ ʙʟᴏᴄᴋᴇᴅ ɢʀᴏᴜᴘs &amp; ᴜsᴇʀs"),
        ],
    },

    "help_blusers": {
        "title": "🚫 ʙʟ-ᴜsᴇʀs ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ʙʟᴏᴄᴋ ᴏʀ ᴜɴʙʟᴏᴄᴋ ɪɴᴅɪᴠɪᴅᴜᴀʟ ᴜsᴇʀs (ᴏᴡɴᴇʀ ᴏɴʟʏ).",
        "rows": [
            ("/ublock", "ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍsɢ ᴛᴏ ʙʟᴏᴄᴋ — ᴛʜᴇʏ ᴄᴀɴ'ᴛ ᴜsᴇ ᴀɴʏ ᴄᴏᴍᴍᴀɴᴅ"),
            ("/ublock &lt;user id&gt;", "ʙʟᴏᴄᴋ ʙʏ ᴜsᴇʀ ɪᴅ"),
            ("/uunblock", "ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴜsᴇʀ's ᴍsɢ ᴛᴏ ᴜɴʙʟᴏᴄᴋ"),
            ("/uunblock &lt;user id&gt;", "ᴜɴʙʟᴏᴄᴋ ʙʏ ᴜsᴇʀ ɪᴅ"),
            ("/blocklist", "sʜᴏᴡ ᴀʟʟ ʙʟᴏᴄᴋᴇᴅ ᴜsᴇʀs &amp; ᴄʜᴀᴛs"),
        ],
    },

    "help_ping": {
        "title": "🏓 ᴘɪɴɢ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ʟᴀᴛᴇɴᴄʏ ᴀɴᴅ sʏsᴛᴇᴍ ᴅɪᴀɢɴᴏsᴛɪᴄs.",
        "rows": [
            ("/ping", "ʙᴏᴛ ʟᴀᴛᴇɴᴄʏ, ʀᴀᴍ, ᴄᴘᴜ, ᴅɪsᴋ &amp; ᴜᴘᴛɪᴍᴇ sᴛᴀᴛs"),
            ("/speedtest, /spt", "ɴᴇᴛᴡᴏʀᴋ sᴘᴇᴇᴅ ᴛᴇsᴛ (ᴏᴡɴᴇʀ ᴏɴʟʏ)"),
            ("/stats", "ғᴜʟʟ sʏsᴛᴇᴍ + ᴍᴏɴɢᴏᴅʙ sᴛᴀᴛs (ᴏᴡɴᴇʀ ᴏɴʟʏ)"),
        ],
    },

    "help_play": {
        "title": "🎵 ᴘʟᴀʏ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "sᴛᴀʀᴛ ᴀᴜᴅɪᴏ ᴏʀ ᴠɪᴅᴇᴏ ᴘʟᴀʏʙᴀᴄᴋ ɪɴ ᴀ ᴠᴏɪᴄᴇ ᴄʜᴀᴛ.",
        "rows": [
            ("/play &lt;song name or URL&gt;", "ᴘʟᴀʏ ᴀᴜᴅɪᴏ ɪɴ ᴠᴏɪᴄᴇ ᴄʜᴀᴛ"),
            ("/vplay &lt;song name or URL&gt;", "ᴘʟᴀʏ ᴠɪᴅᴇᴏ ɪɴ ᴠᴏɪᴄᴇ ᴄʜᴀᴛ"),
            ("play &lt;song&gt;", "ᴡᴏʀᴋs ᴡɪᴛʜᴏᴜᴛ / ᴀɴᴅ ɪɴ ᴀɴʏ ᴄᴀsᴇ (/Play, play)"),
            ("/playforce &lt;song&gt;", "ᴀᴅᴍɪɴs: ᴘʟᴀʏ ɴᴏᴡ, ᴋᴇᴇᴘ ǫᴜᴇᴜᴇ"),
            ("/queue, /np", "sʜᴏᴡ ǫᴜᴇᴜᴇ / ʀᴇ-ᴘᴏsᴛ ᴘʟᴀʏᴇʀ"),
            ("ʀᴇᴘʟʏ ᴛᴏ ᴀᴜᴅɪᴏ/ᴠɪᴅᴇᴏ + /play", "ᴘʟᴀʏ ᴛʜᴀᴛ ᴍᴇᴅɪᴀ ᴅɪʀᴇᴄᴛʟʏ"),
            ("ʏᴏᴜᴛᴜʙᴇ ᴜʀʟs", "sᴜᴘᴘᴏʀᴛᴇᴅ"),
            ("ᴍᴀx ᴅᴜʀᴀᴛɪᴏɴ", f"{config.MAX_DURATION_SECONDS // 60} ᴍɪɴᴜᴛᴇs"),
            ("ǫᴜᴇᴜᴇ ʟɪᴍɪᴛ", f"{config.QUEUE_LIMIT} sᴏɴɢs"),
        ],
    },

    "help_speed": {
        "title": "🎚️ sᴘᴇᴇᴅ &amp; ᴇғғᴇᴄᴛs",
        "desc": "ᴀᴅᴊᴜsᴛ ᴘʟᴀʏʙᴀᴄᴋ sᴘᴇᴇᴅ ᴀɴᴅ ᴀᴜᴅɪᴏ ᴇғғᴇᴄᴛs.",
        "rows": [
            ("/speed &lt;0.25–4.0&gt;", "ᴄʜᴀɴɢᴇ ᴘʟᴀʏʙᴀᴄᴋ sᴘᴇᴇᴅ — ᴇ.ɢ. /speed 1.5"),
            ("/speedreset", "ʀᴇsᴇᴛ sᴘᴇᴇᴅ ᴛᴏ ɴᴏʀᴍᴀʟ (1.0x)"),
            ("/bass &lt;1–20&gt;", "ʙᴏᴏsᴛ ʙᴀss ʙʏ ɴ ᴅʙ — ᴇ.ɢ. /bass 10"),
            ("/bassoff", "ᴛᴜʀɴ ᴏғғ ʙᴀss ʙᴏᴏsᴛ"),
            ("/effecton", "ᴀᴘᴘʟʏ ᴇғғᴇᴄᴛs ᴛᴏ ᴀʟʟ sᴏɴɢs"),
            ("/effectoff", "ᴅɪsᴀʙʟᴇ ᴀᴜᴛᴏ ᴇғғᴇᴄᴛs"),
            ("/effects", "sʜᴏᴡ ᴄᴜʀʀᴇɴᴛ ᴇғғᴇᴄᴛ sᴛᴀᴛᴜs"),
        ],
    },

    "help_more": {
        "title": "✨ More features",
        "desc": "Search, favorites, radio, vote-skip, volume and per-chat settings.",
        "rows": [
            ("/search &lt;song&gt;", "pick from the top 5 YouTube results"),
            ("/fav · ❤ button", "save the playing song to your favorites"),
            ("/favs", "your favorites (queue all / clear)"),
            ("/playfav [n|all]", "queue one favorite or all of them"),
            ("/unfav &lt;n&gt;", "remove a favorite"),
            ("/radio", "endless similar songs based on what is playing"),
            ("/voteskip", "vote to skip (admins skip instantly)"),
            ("/volume [1-200]", "admins: change playback volume"),
            ("/settings", "admins: who can add songs, auto-leave, vote-skip, queue limit"),
            ("/history · /top", "recently played · most played in this chat"),
        ],
    },

    "help_info": {
        "title": "ℹ️ ɪɴғᴏ ᴄᴏᴍᴍᴀɴᴅs",
        "desc": "ʙᴏᴛ, ᴄʜᴀᴛ, ᴀɴᴅ ᴜsᴇʀ ɪɴғᴏʀᴍᴀᴛɪᴏɴ.",
        "rows": [
            ("/id", "ɢᴇᴛ ɪᴅs ᴏғ ᴜsᴇʀ / ᴄʜᴀᴛ / ᴍsɢ — ᴀʟsᴏ ᴡᴏʀᴋs ᴡɪᴛʜ ʀᴇᴘʟʏ"),
            ("/id @username", "ɢᴇᴛ ᴀɴʏ ᴜsᴇʀ's ɪᴅ"),
            ("/repo", "sᴏᴜʀᴄᴇ ᴄᴏᴅᴇ ʟɪɴᴋ"),
            ("/stats", "ғᴜʟʟ sᴛᴀᴛs — sʏsᴛᴇᴍ + ᴍᴏɴɢᴏᴅʙ ɪɴғᴏ (ᴏᴡɴᴇʀ ᴏɴʟʏ)"),
        ],
    },
}


# ══════════════════════════════════════════════════════════════════[...]
# ─────────────────────────────────────────────────────────────────────────────
# Normal Telegram callbacks. Player controls edit the existing player message;
# they do not create public status messages.
# ─────────────────────────────────────────────────────────────────────────────

async def _send_start_page(chat_id: int, uid: int, name: str, old_message=None):
    """Send the new start page FIRST, then remove the old one (chat is never empty)."""
    sent = await send_start_page(chat_id, uid, name)
    if sent is not None and old_message is not None:
        try:
            await old_message.delete()
        except Exception:
            pass
    return sent


@bot.on_callback_query()
async def on_callback(client, cbq: CallbackQuery) -> None:
    if not cbq.message:
        await cbq.answer()
        return

    chat_id = cbq.message.chat.id
    user = cbq.from_user
    data = cbq.data

    if user and is_user_blocked_db(user.id):
        await cbq.answer()
        return

    # ── Queue-post buttons (remove / play next) ───────────────────────────────
    if data.startswith(("qrm|", "qnext|")):
        action, sid = data.split("|", 1)
        idx, song = find_by_id(chat_id, sid)
        if song is None or idx is None or idx < 1:
            await cbq.answer("Already played or removed", show_alert=True)
            try:
                await cbq.message.delete()
            except Exception:
                pass
            return

        is_admin = await is_user_authorized(cbq)
        is_owner_of_song = bool(user and song.get("requester_id") == user.id)

        if action == "qrm":
            if not (is_admin or is_owner_of_song):
                await cbq.answer("Only admins or the requester can remove this", show_alert=True)
                return
            await remove_queued(chat_id, idx)
            await cbq.answer("Removed from queue")
            return

        if not is_admin:
            await cbq.answer("Admins only", show_alert=True)
            return
        move_to_front(chat_id, idx)
        await cbq.answer("Will play next")
        await refresh_player(chat_id)
        asyncio.create_task(refresh_queue_posts(chat_id))
        return

    # ── Anyone can peek at the queue ──────────────────────────────────────────
    if data == "queue":
        q = get_queue(chat_id)
        if not q:
            await cbq.answer("Queue is empty", show_alert=True)
            return
        # Rich, tapper-only queue card (Bot API 10.x ephemeral reply) when enabled.
        try:
            from ShizuMusic.utils import rich as _rich, richtext as _rt
            rows = [(_rt.bold(f"#{i}"), short(x.get("title", "?"), 40))
                    for i, x in enumerate(q[1:11], start=1)]
            card = [
                _rt.heading("📋 Queue", size=3),
                _rt.paragraph(_rt.bold("▶ Now: "), short(q[0].get("title", "?"), 44)),
            ]
            if rows:
                card.append(_rt.table(rows))
            if len(q) > 11:
                card.append(_rt.footer(f"…and {len(q) - 11} more"))
            if await _rich.reply_ephemeral(cbq, card):
                return
        except Exception:  # noqa: BLE001
            pass
        lines = [f"▶ {short(q[0].get('title', '?'), 32)}"]
        for i, sng in enumerate(q[1:6], start=1):
            lines.append(f"#{i} {short(sng.get('title', '?'), 32)}")
        if len(q) > 6:
            lines.append(f"…and {len(q) - 6} more")
        await cbq.answer("\n".join(lines)[:195], show_alert=True)
        return

    # ── Admin-only player controls ────────────────────────────────────────────
    if data in ("pause", "resume", "skip", "stop", "clear", "loop", "shuffle"):
        if not await is_user_authorized(cbq):
            await cbq.answer("Admins only", show_alert=True)
            return

    if data == "pause":
        try:
            await pause_playback(chat_id)
            await cbq.answer("Paused")
        except Exception:
            await cbq.answer("Failed to pause", show_alert=True)
        return

    if data == "resume":
        try:
            await resume_playback(chat_id)
            await cbq.answer("Resumed")
        except Exception:
            await cbq.answer("Failed to resume", show_alert=True)
        return

    if data == "skip":
        if not queue_size(chat_id):
            await cbq.answer("Queue is empty", show_alert=True)
            return
        await cbq.answer("Skipping…")
        await skip_current(chat_id)
        return

    if data == "stop":
        await cbq.answer("Stopped")
        await leave_vc(chat_id)          # also deletes the player + queue posts
        return

    if data == "loop":
        # off -> ∞ -> off  (use /loop 1-10 for a number of repeats)
        set_loop(chat_id, -1 if get_loop(chat_id) == 0 else 0)
        await cbq.answer("Loop: " + ("∞" if get_loop(chat_id) else "off"))
        await refresh_player(chat_id)
        return

    if data == "shuffle":
        n = shuffle_upcoming(chat_id)
        if not n:
            await cbq.answer("Need at least 2 songs waiting", show_alert=True)
            return
        await cbq.answer(f"Shuffled {n} songs")
        await refresh_player(chat_id)
        asyncio.create_task(refresh_queue_posts(chat_id))
        return

    if data == "clear":
        for s_ in clear_upcoming(chat_id):
            try:
                m_ = s_.pop("queue_msg", None)
                if m_:
                    await m_.delete()
            except Exception:
                pass
        await cbq.answer("Queue cleared")
        await refresh_player(chat_id)
        return

    if data == "autoplay_status":
        from ShizuMusic.core.autoplay import get_autoplay_query, is_autoplay
        query = get_autoplay_query(chat_id)
        if is_autoplay(chat_id):
            await cbq.answer(f"Autoplay is ON: {query or 'active'}", show_alert=True)
        else:
            await cbq.answer("Autoplay is OFF. Use /autoplay <query> to enable it.", show_alert=True)
        return

    if data == "noop":
        await cbq.answer()
        return

    if data == "close_player":
        await cbq.answer()
        try:
            await cbq.message.delete()
        except Exception:
            pass
        return

    if data == "close_help":
        await cbq.answer()
        try:
            await cbq.message.delete()
        except Exception:
            pass
        return

    if data == "show_help":
        await cbq.answer()
        uid = user.id
        name = msg_esc(user.first_name or "User")
        text = (
            f"📚 <b>{config.BOT_NAME} Help</b>\n\n"
            f"єxᴘʟσʀє ᴛʜє ᴄσᴍᴘʟєᴛє ᴄσᴍᴍᴧηᴅ ɪηᴅєx ʙєʟσᴡ"
            f"• ᴧᴄᴄєss єxᴘєʀᴛ ᴛєᴄʜηɪᴄᴧʟ ɢᴜɪᴅᴧηᴄє & ʀєᴧʟ-ᴛɪᴍє sᴜᴘᴘσʀᴛ"
            f"• єxєᴄᴜᴛє ᴧʟʟ ᴄσᴍᴍᴧηᴅs ᴜsɪηɢ sᴛᴧηᴅᴧʀᴅ ᴘʀєғɪx ➜"
        )
        try:
            await bot.send_message(
                chat_id, text, parse_mode=ParseMode.HTML,
                reply_markup=help_keyboard(),
            )
        except Exception:
            return
        try:
            await cbq.message.delete()
        except Exception:
            pass
        return

    if data == "go_back":
        await cbq.answer()
        await _send_start_page(
            chat_id, user.id, user.first_name or "User", cbq.message
        )
        return

    if data.startswith("help_"):
        await cbq.answer()
        item = _HELP_TEXTS.get(data)
        if not item:
            return
        text = help_text(item)
        kb = help_category_keyboard()
        is_media = any(getattr(cbq.message, a, None) for a in ("photo", "video", "animation"))
        if not is_media:
            try:
                await cbq.message.edit_text(
                    text, parse_mode=ParseMode.HTML,
                    reply_markup=kb, disable_web_page_preview=True,
                )
                return
            except Exception:
                pass
        # media message (start page) or edit failed: new text message first, then drop the old one
        try:
            await bot.send_message(
                chat_id, text, parse_mode=ParseMode.HTML,
                reply_markup=kb, disable_web_page_preview=True,
            )
        except Exception:
            return
        try:
            await cbq.message.delete()
        except Exception:
            pass
        return
