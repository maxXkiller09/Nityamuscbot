"""
Plain Telegram message helpers (normal HTML parse mode only).

This replaces the old "rich message" layer. Nothing here uses headings,
tables, <details> or any InputRichMessage API — only classic Telegram HTML
(<b>, <i>, <code>, <blockquote>, <a>) so every client renders it the same way.

Custom (premium) emoji are applied automatically on top of this by
ShizuMusic/utils/emoji.py — you never have to touch it from here.
"""

import asyncio
import html as _html
import logging
import re

from pyrogram.enums import ParseMode
from pyrogram.errors import FloodWait, MessageNotModified

LOGGER = logging.getLogger(__name__)

__all__ = [
    "msg_esc",
    "msg_heading",
    "msg_note",
    "msg_kv",
    "msg_send",
    "msg_reply",
    "msg_edit",
    "sanitize_display_name",
]


# ── builders ──────────────────────────────────────────────────────────────────

def msg_esc(value) -> str:
    """HTML-escape untrusted text (titles, usernames, exception strings)."""
    if value is None:
        return ""
    return _html.escape(str(value), quote=False)


def _flatten(text: str) -> str:
    """Turn any leftover <p>/<br> into plain newlines (not valid in normal HTML)."""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>\s*", "\n", text, flags=re.I)
    text = re.sub(r"<p\b[^>]*>", "", text, flags=re.I)
    return text.strip("\n")


def msg_heading(text: str, level: int = 3) -> str:
    """Bold title line. `level` is accepted for old call-sites and ignored."""
    return f"<b>{text}</b>\n"


def msg_note(text: str, expandable: bool = False) -> str:
    """Quote block for a note / tip / caveat."""
    attr = " expandable" if expandable else ""
    return f"<blockquote{attr}>{_flatten(text)}</blockquote>\n"


def msg_kv(pairs, headers=None) -> str:
    """
    key : value lines.

    headers=["Section", ""]            -> "Section" is printed as a small title
    headers=["Command", "Description"] -> ignored (rows already read naturally)
    Rows whose value is None are skipped.
    """
    out = []
    if headers and headers[0] and not (len(headers) > 1 and headers[1]):
        out.append(f"\n<b>{headers[0]}</b>")
    for k, v in pairs or ():
        if v is None:
            continue
        out.append(f"<b>{k}</b> : {v}")
    return "\n".join(out) + "\n"


_INVISIBLE_RE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")
_COMBINING_RE = re.compile(
    "[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]"
)


def sanitize_display_name(value, max_len: int = 64) -> str:
    """Strip invisible / zalgo characters from a user-supplied display name."""
    if not value:
        return "User"
    text = _INVISIBLE_RE.sub("", str(value))
    out, run = [], 0
    for ch in text:
        if _COMBINING_RE.match(ch):
            run += 1
            if run > 2:
                continue
        else:
            run = 0
        out.append(ch)
    return ("".join(out).strip())[:max_len] or "User"


# ── senders ───────────────────────────────────────────────────────────────────

async def msg_send(
    client,
    chat_id,
    text: str,
    *,
    reply_markup=None,
    reply_to_message_id=None,
    **kwargs,
):
    """Send a normal HTML message. Returns the Message, or None on failure."""
    if not text:
        return None
    if reply_to_message_id:
        kwargs["reply_to_message_id"] = reply_to_message_id
    for attempt in range(2):
        try:
            return await client.send_message(
                chat_id,
                _flatten(text),
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
                **kwargs,
            )
        except FloodWait as e:
            if attempt == 0:
                await asyncio.sleep(min(int(e.value) + 1, 15))
                continue
            return None
        except Exception as e:  # noqa: BLE001
            LOGGER.warning(f"[msg_send] {chat_id}: {e}")
            return None
    return None


async def msg_reply(message, text: str, *, reply_markup=None, quote: bool = True):
    """Reply to a Message with a normal HTML message."""
    if not text or message is None:
        return None
    kwargs = {}
    if quote and getattr(message, "id", None):
        kwargs["reply_to_message_id"] = message.id
    return await msg_send(
        message._client, message.chat.id, text, reply_markup=reply_markup, **kwargs
    )


async def msg_edit(target, text: str, *, reply_markup=None):
    """
    Edit a Message (or CallbackQuery.message) in place.
    Works for plain text messages and for media messages (edits the caption).
    """
    if not text or target is None:
        return None
    msg = getattr(target, "message", None) if hasattr(target, "data") else target
    if msg is None:
        return None
    text = _flatten(text)
    is_media = any(
        getattr(msg, a, None) for a in ("photo", "video", "animation", "document")
    )
    try:
        if is_media:
            return await msg._client.edit_message_caption(
                msg.chat.id, msg.id, text,
                parse_mode=ParseMode.HTML, reply_markup=reply_markup,
            )
        return await msg._client.edit_message_text(
            msg.chat.id, msg.id, text,
            parse_mode=ParseMode.HTML, reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except MessageNotModified:
        return None
    except FloodWait as e:
        await asyncio.sleep(min(int(e.value) + 1, 15))
        return None
    except Exception as e:  # noqa: BLE001
        if "NOT_MODIFIED" not in str(e).upper().replace(" ", "_"):
            LOGGER.warning(f"[msg_edit] failed: {e}")   # was hidden at DEBUG before
        return None
