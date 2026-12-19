"""Normal Telegram HTML helper layer.

These helpers intentionally use standard Telegram messages only.
"""

from __future__ import annotations

import html
import re

from pyrogram.enums import ParseMode


def rich_esc(value) -> str:
    return html.escape(str(value), quote=True)


def sanitize_display_name(value) -> str:
    return rich_esc(value)


def rich_img(url: str | None) -> str:
    return ""


def rich_heading(text: str, level: int = 3) -> str:
    return f"<b>{text}</b>\n\n"


def rich_note(text: str) -> str:
    return f"{text}\n\n"


def rich_code(text: str) -> str:
    return f"<code>{rich_esc(text)}</code>"


def rich_button(text: str, url: str = None, callback_data: str = None, style: str = None) -> str:
    if url:
        return f'<a href="{rich_esc(url)}">{text}</a>'
    return text


def rich_table(headers, rows, border: int = 1) -> str:
    parts = []
    if headers:
        parts.append(" | ".join("" if h is None else str(h) for h in headers))
    for row in rows or ():
        parts.append(" | ".join("" if c is None else str(c) for c in row))
    return "\n".join(parts) + ("\n" if parts else "")


def rich_kv_table(pairs, headers=None, border: int = 1) -> str:
    lines = []
    if headers:
        lines.append(" | ".join(str(x) for x in headers))
    for key, value in pairs or ():
        if value is not None:
            lines.append(f"<b>{key}:</b> {value}")
    return "\n".join(lines) + ("\n" if lines else "")


def rich_details(summary: str, body: str, open: bool = False) -> str:
    return f"<b>{summary}</b>\n{body}\n"


def rich_to_plain(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", "", str(text))
    return html.unescape(text).strip()


def rich_caption(html_text: str) -> str:
    return rich_to_plain(html_text)


async def rich_send(client, chat_id, html_text: str, *, reply_markup=None,
                    reply_to_message_id=None, reply_parameters=None, **kwargs):
    if not html_text:
        return None
    return await client.send_message(
        chat_id,
        text=html_text,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
        disable_web_page_preview=kwargs.get("disable_web_page_preview", True),
    )


async def rich_reply(message, html_text: str, *, reply_markup=None, client=None, quote=True, **kwargs):
    app = client or getattr(message, "_client", None)
    if app is None:
        return None
    return await app.send_message(
        message.chat.id,
        html_text,
        parse_mode=ParseMode.HTML,
        reply_markup=reply_markup,
        reply_to_message_id=message.id if quote else None,
        disable_web_page_preview=True,
    )


async def rich_edit(target, html_text: str, *, reply_markup=None, client=None,
                    chat_id=None, message_id=None, **kwargs):
    if hasattr(target, "edit_message_text"):
        try:
            return await target.edit_message_text(
                html_text, parse_mode=ParseMode.HTML, reply_markup=reply_markup
            )
        except Exception:
            pass

    app = client or getattr(target, "_client", None)
    if app is None:
        return None
    chat_id = chat_id or getattr(getattr(target, "chat", None), "id", None)
    message_id = message_id or getattr(target, "id", None)
    if chat_id is None or message_id is None:
        return None
    return await app.edit_message_text(
        chat_id, message_id, html_text,
        parse_mode=ParseMode.HTML, reply_markup=reply_markup,
        disable_web_page_preview=True,
    )


async def rich_answer(callback_query, text: str = "", show_alert: bool = False, **kwargs):
    return await callback_query.answer(text, show_alert=show_alert)


async def rich_send_blocks(*args, **kwargs):
    # Rich blocks are deliberately unsupported; send a normal text fallback if supplied.
    client = args[0] if args else kwargs.get("client")
    chat_id = args[1] if len(args) > 1 else kwargs.get("chat_id")
    blocks = args[2] if len(args) > 2 else kwargs.get("blocks", [])
    if client is None or chat_id is None:
        return None
    text = "\n".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))
    return await client.send_message(chat_id, text or " ", parse_mode=ParseMode.HTML)


async def ephemeral_edit(*args, **kwargs):
    return await rich_edit(*args, **kwargs)


async def ephemeral_delete(target, *args, **kwargs):
    try:
        return await target.delete()
    except Exception:
        return None
