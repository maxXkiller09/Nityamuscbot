"""
Rich Messages (Telegram Bot API 10.1 – 10.4) — builders and converters.

This module is PURE LOGIC: no network, no Pyrogram import at module level, so it
can be unit-tested anywhere.  It produces the JSON that goes into
``sendRichMessage`` / ``editMessageText(rich_message=…)``.

Why *blocks* (and not the ``html`` field)?
──────────────────────────────────────────
``InputRichMessage`` accepts exactly one of ``html`` | ``markdown`` | ``blocks``.
The block form is typed JSON with **literal** text:

* nothing is parsed, so a song titled ``AC<3DC & "Live"`` can never break a
  message (this class of bug is what produced ``ENTITY_TEXT_INVALID`` before);
* buttons (``RichMessageButton`` rows), media (photo / video / animation with
  a file_id) and tables are all part of the documented schema;
* no guessing about undocumented HTML attributes.

Public pieces
─────────────
RichText     txt() bold() italic() code() link() user_link() emoji() …
Blocks       paragraph() heading() pre() divider() quote() details() table()
             photo() video() animation() button() button_row()
Converters   html_to_blocks(html)           classic Telegram HTML  -> blocks
             markup_to_blocks(markup)       InlineKeyboardMarkup   -> button rows
Guards       validate(blocks)               raises RichUnsupported when over limits
"""

from __future__ import annotations

import os
import re
import unicodedata
from html.parser import HTMLParser
from typing import Any, Iterable

# ── documented limits (Bot API 10.x, "Rich messages") ─────────────────────────
MAX_CHARS = 32_768
MAX_BLOCKS = 500
MAX_BUTTONS_PER_ROW = 8
MAX_CALLBACK_BYTES = 64

VALID_BUTTON_STYLES = ("primary", "success", "danger", "link")


class RichUnsupported(Exception):
    """The content cannot be expressed as a rich message — use the classic path."""


# ═════════════════════════════════════════════════════════════════════════════
# RichText
# ═════════════════════════════════════════════════════════════════════════════

def txt(*parts) -> Any:
    """
    Concatenate text parts into a RichText value.

    A RichText is a plain string, a list of RichText, or a typed object.
    Empty parts are dropped and neighbouring strings are merged, so the output
    stays small and predictable.
    """
    flat: list = []
    for p in parts:
        if p is None or p == "":
            continue
        if isinstance(p, (list, tuple)):
            flat.extend(x for x in p if x not in (None, ""))
        else:
            flat.append(p)
    merged: list = []
    for p in flat:
        if isinstance(p, str) and merged and isinstance(merged[-1], str):
            merged[-1] += p
        else:
            merged.append(p)
    if not merged:
        return ""
    return merged[0] if len(merged) == 1 else merged


def _fmt(kind: str):
    def make(*parts):
        return {"type": kind, "text": txt(*parts)}
    make.__name__ = kind
    return make


bold = _fmt("bold")
italic = _fmt("italic")
underline = _fmt("underline")
strike = _fmt("strikethrough")
spoiler = _fmt("spoiler")
marked = _fmt("marked")
code = _fmt("code")


def link(text, url: str):
    return {"type": "url", "text": txt(text), "url": str(url)}


def user_link(user_id, name):
    """Mention a user by id (works without a username)."""
    return link(name, f"tg://user?id={int(user_id)}")


_VS16 = "\ufe0f"


def emoji_alt(char: str | None) -> str:
    """
    A valid ``alternative_text`` for a custom emoji: a real emoji, in its fully-qualified form.
    (A non-emoji such as "•" makes Telegram answer RICH_MESSAGE_EMOJI_INVALID.)
    """
    c = (char or "").strip()
    base = c.replace(_VS16, "")
    # Must contain at least one "Symbol, other" code point (all emoji do; "•", letters, digits don't).
    if not base or not any(unicodedata.category(ch) == "So" for ch in base):
        return "⭐"
    # Older BMP symbols (⏸ ▶ ❤ …) need the emoji variation selector; astral emoji (🎧 🎵) are
    # emoji-style already.  ZWJ sequences / flags are left exactly as given.
    return base + _VS16 if len(base) == 1 and ord(base) < 0x10000 else c


def emoji(custom_emoji_id, fallback: str | None = None):
    return {
        "type": "custom_emoji",
        "custom_emoji_id": str(custom_emoji_id),
        "alternative_text": emoji_alt(fallback),
    }


def when(unix_time: int, text, fmt: str = "wDT"):
    """Localised date/time (shown in each reader's own time zone)."""
    return {
        "type": "date_time",
        "text": txt(text),
        "unix_time": int(unix_time),
        "date_time_format": fmt,
    }


def plain(text) -> str:
    """Flatten a RichText back to a plain string."""
    if text is None:
        return ""
    if isinstance(text, str):
        return text
    if isinstance(text, (list, tuple)):
        return "".join(plain(t) for t in text)
    if isinstance(text, dict):
        if text.get("type") == "custom_emoji":
            return text.get("alternative_text", "")
        return plain(text.get("text"))
    return str(text)


# ═════════════════════════════════════════════════════════════════════════════
# Blocks
# ═════════════════════════════════════════════════════════════════════════════

def paragraph(*parts) -> dict:
    return {"type": "paragraph", "text": txt(*parts)}


def heading(*parts, size: int = 3) -> dict:
    return {"type": "heading", "text": txt(*parts), "size": max(1, min(6, int(size)))}


def footer(*parts) -> dict:
    return {"type": "footer", "text": txt(*parts)}


def divider() -> dict:
    return {"type": "divider"}


def pre(text: str, language: str | None = None) -> dict:
    block = {"type": "pre", "text": str(text)}
    if language:
        block["language"] = language
    return block


def quote(*lines, credit=None) -> dict:
    """Block quotation.  Each argument is a RichText line (or a ready block)."""
    blocks = [ln if isinstance(ln, dict) and "type" in ln and ln["type"] in _BLOCK_TYPES
              else paragraph(ln) for ln in lines if ln not in (None, "")]
    block: dict = {"type": "blockquote", "blocks": blocks}
    if credit:
        block["credit"] = txt(credit)
    return block


def details(summary, blocks: Iterable[dict], is_open: bool = False) -> dict:
    block: dict = {"type": "details", "summary": txt(summary), "blocks": list(blocks)}
    if is_open:
        block["is_open"] = True
    return block


def table(
    rows: Iterable[Iterable[Any]],
    *,
    header: Iterable[Any] | None = None,
    compact: bool = True,
    bordered: bool = False,
    striped: bool = False,
    caption=None,
    aligns: tuple[str, ...] = ("left", "left"),
) -> dict:
    """
    Table of RichText cells.  Every cell carries ``align`` + ``valign`` because the
    API requires them (a cell without text is invisible, so empty cells get " ").
    """
    def cell(value, col, is_header=False):
        c = {
            "text": txt(value) or " ",
            "align": aligns[min(col, len(aligns) - 1)],
            "valign": "middle",
        }
        if is_header:
            c["is_header"] = True
        return c

    cells = []
    if header:
        cells.append([cell(v, i, True) for i, v in enumerate(header)])
    for r in rows:
        cells.append([cell(v, i) for i, v in enumerate(r)])
    block: dict = {"type": "table", "cells": cells}
    if bordered:
        block["is_bordered"] = True
    if compact:
        block["is_compact"] = True
    if striped:
        block["is_striped"] = True
    if caption:
        block["caption"] = txt(caption)
    return block


def kv_table(pairs: Iterable[tuple[Any, Any]], **kw) -> dict:
    """Two-column key/value table (None values are skipped)."""
    rows = [(bold(k), v) for k, v in pairs if v not in (None, "")]
    return table(rows, **kw)


# ── media ─────────────────────────────────────────────────────────────────────

class Uploads:
    """Collects local files that must be sent as multipart ``attach://`` parts."""

    def __init__(self) -> None:
        self.files: list[tuple[str, str]] = []   # (attach name, local path)

    def add(self, path: str) -> str:
        name = f"m{len(self.files)}"
        self.files.append((name, path))
        return f"attach://{name}"

    def __bool__(self) -> bool:
        return bool(self.files)


def _media_ref(source: str, uploads: Uploads | None) -> str:
    """file_id / URL pass through; an existing local path becomes attach://."""
    s = str(source)
    if s.startswith(("http://", "https://", "attach://")):
        return s
    if uploads is not None and os.path.isfile(s):
        return uploads.add(s)
    return s  # assume a Telegram file_id


def _media_block(kind: str, source: str, uploads, spoiler: bool, caption) -> dict:
    inner: dict = {"type": kind, "media": _media_ref(source, uploads)}
    if spoiler:
        inner["has_spoiler"] = True
    block: dict = {"type": kind, kind: inner}
    if caption:
        block["caption"] = {"text": txt(caption)}
    return block


def photo(source: str, *, uploads: Uploads | None = None, spoiler=False, caption=None) -> dict:
    return _media_block("photo", source, uploads, spoiler, caption)


def video(source: str, *, uploads: Uploads | None = None, spoiler=False, caption=None) -> dict:
    return _media_block("video", source, uploads, spoiler, caption)


def animation(source: str, *, uploads: Uploads | None = None, spoiler=False, caption=None) -> dict:
    return _media_block("animation", source, uploads, spoiler, caption)


MEDIA_BLOCKS = {"photo": photo, "video": video, "animation": animation}


# ── buttons (RichTextButton rows) ─────────────────────────────────────────────

def button(
    text,
    *,
    callback: str | None = None,
    url: str | None = None,
    web_app: str | None = None,
    copy: str | None = None,
    switch_inline: str | None = None,
    switch_inline_current: str | None = None,
    style: str | None = None,
    icon: str | None = None,
    icon_alt: str | None = None,
    disabled: bool = False,
) -> dict:
    """
    One ``RichMessageButton``.  Exactly one action is allowed by the API; the first
    one given wins.  ``style``: primary (blue) / success (green) / danger (red) /
    link (borderless, callback buttons only).  ``icon`` is a custom-emoji id shown
    in front of the label.
    """
    label = txt(emoji(icon, icon_alt), " ", text) if icon else txt(text)
    b: dict = {"text": label}
    if style in VALID_BUTTON_STYLES:
        b["style"] = style

    if disabled:
        b["disabled"] = {}
    elif callback is not None:
        data = str(callback)
        if len(data.encode("utf-8")) > MAX_CALLBACK_BYTES or not data:
            raise RichUnsupported(f"callback_data must be 1-64 bytes: {data!r}")
        b["callback_data"] = data
    elif url:
        b["url"] = str(url)
        if style == "link":          # the "link" style is allowed only for callback buttons
            b.pop("style", None)
    elif web_app:
        b["web_app"] = {"url": str(web_app)}
    elif copy is not None:
        b["copy_text"] = {"text": str(copy)}
    elif switch_inline is not None:
        b["switch_inline_query"] = str(switch_inline)
    elif switch_inline_current is not None:
        b["switch_inline_query_current_chat"] = str(switch_inline_current)
    else:
        raise RichUnsupported("button without an action")
    return b


def button_row(buttons: list[dict], align: str = "center") -> dict:
    if not buttons:
        raise RichUnsupported("empty button row")
    if len(buttons) > MAX_BUTTONS_PER_ROW:
        raise RichUnsupported("more than 8 buttons in a row")
    block: dict = {"type": "buttons", "buttons": buttons}
    if align in ("left", "center", "right"):
        block["align"] = align
    return block


_BLOCK_TYPES = {
    "paragraph", "heading", "pre", "footer", "divider", "blockquote", "details",
    "table", "photo", "video", "animation", "buttons", "list", "collage",
}


# ═════════════════════════════════════════════════════════════════════════════
# Inline keyboard  ->  rich button rows
# ═════════════════════════════════════════════════════════════════════════════

def _style_name(style) -> str | None:
    if style in (None, ""):
        return None
    name = getattr(style, "value", None) or getattr(style, "name", None) or style
    name = str(name).strip().lower()
    return name if name in VALID_BUTTON_STYLES else None


def pyro_button_to_rich(b, *, styles: bool = True, icon_alt=None) -> dict:
    """Convert one Pyrogram/Kurigram ``InlineKeyboardButton``.

    ``icon_alt``: optional ``callable(custom_emoji_id) -> emoji char`` so the icon gets its real
    alternative text."""
    text = getattr(b, "text", "") or " "
    style = _style_name(getattr(b, "style", None)) if styles else None
    icon = getattr(b, "icon_custom_emoji_id", None) or None

    cb = getattr(b, "callback_data", None)
    if isinstance(cb, (bytes, bytearray)):
        cb = cb.decode("utf-8", "ignore")
    url = getattr(b, "url", None)
    web_app = getattr(b, "web_app", None)
    login_url = getattr(b, "login_url", None)
    copy_text = getattr(b, "copy_text", None)
    sw = getattr(b, "switch_inline_query", None)
    sw_cur = getattr(b, "switch_inline_query_current_chat", None)

    common = dict(style=style, icon=icon, icon_alt=(icon_alt(icon) if icon and icon_alt else None))
    if cb:
        return button(text, callback=cb, **common)
    if url:
        return button(text, url=url, **common)
    if web_app is not None and getattr(web_app, "url", None):
        return button(text, web_app=web_app.url, **common)
    if login_url is not None and getattr(login_url, "url", None):
        return button(text, url=login_url.url, **common)
    if copy_text is not None and getattr(copy_text, "text", None) is not None:
        return button(text, copy=copy_text.text, **common)
    if sw is not None:
        return button(text, switch_inline=sw, **common)
    if sw_cur is not None:
        return button(text, switch_inline_current=sw_cur, **common)
    raise RichUnsupported(f"unsupported inline button: {text!r}")


def markup_to_blocks(markup, *, styles: bool = True, align: str = "center", icon_alt=None) -> list[dict]:
    """InlineKeyboardMarkup -> list of ``buttons`` blocks (one block per keyboard row)."""
    rows = getattr(markup, "inline_keyboard", None)
    if rows is None:
        raise RichUnsupported("not an inline keyboard")
    out: list[dict] = []
    for row in rows:
        buttons = [pyro_button_to_rich(b, styles=styles, icon_alt=icon_alt) for b in row if b is not None]
        for i in range(0, len(buttons), MAX_BUTTONS_PER_ROW):
            out.append(button_row(buttons[i:i + MAX_BUTTONS_PER_ROW], align=align))
    return out


# ═════════════════════════════════════════════════════════════════════════════
# Classic Telegram HTML  ->  blocks
# ═════════════════════════════════════════════════════════════════════════════

_INLINE_TAGS = {
    "b": "bold", "strong": "bold",
    "i": "italic", "em": "italic",
    "u": "underline", "ins": "underline",
    "s": "strikethrough", "strike": "strikethrough", "del": "strikethrough",
    "code": "code",
    "tg-spoiler": "spoiler", "spoiler": "spoiler",
    "mark": "marked",
}
_SAFE_SCHEMES = ("http://", "https://", "tg://", "mailto:", "tel:")


class _Frame:
    __slots__ = ("tag", "kind", "attrs", "parts")

    def __init__(self, tag, kind, attrs=None):
        self.tag, self.kind, self.attrs, self.parts = tag, kind, attrs or {}, []


def _split_lines(parts: list) -> list[list]:
    """
    Split an inline tree on "\n" while keeping formatting open across lines
    (a bold block spanning two lines becomes two bold segments).
    """
    lines: list[list] = [[]]

    def walk(node, wrappers):
        if isinstance(node, str):
            segs = node.split("\n")
            for i, seg in enumerate(segs):
                if i > 0:
                    lines.append([])
                if seg:
                    cur: Any = seg
                    for w in reversed(wrappers):
                        cur = {**w, "text": cur}
                    lines[-1].append(cur)
            return
        if isinstance(node, dict):
            inner = node.get("text")
            no_split = (
                node.get("type") in ("custom_emoji", "date_time")
                or inner is None
                or "\n" not in plain(node)
            )
            if no_split:                       # nothing to split: keep the node whole
                cur: Any = node
                for w in reversed(wrappers):
                    cur = {**w, "text": cur}
                lines[-1].append(cur)
                return
            wrap = {k: v for k, v in node.items() if k != "text"}
            items = inner if isinstance(inner, list) else [inner]
            for it in items:
                walk(it, wrappers + [wrap])

    for p in parts:
        walk(p, [])
    return lines


class _HtmlToBlocks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.stack: list[_Frame] = [_Frame("#root", "root")]
        self.quote_depth = 0
        self.in_pre = False
        self.pre_buf: list[str] = []
        self.pre_lang: str | None = None

    # -- helpers -------------------------------------------------------------
    @property
    def top(self) -> _Frame:
        return self.stack[-1]

    def _append(self, node) -> None:
        self.top.parts.append(node)

    def _flush_root(self) -> None:
        """Turn everything collected in the root frame into paragraph blocks."""
        root = self.stack[0]
        for line in _split_lines(root.parts):
            t = txt(*line)
            if plain(t).strip():
                self.blocks.append({"type": "paragraph", "text": _strip_edges(t)})
        root.parts = []

    def _close_frame(self, frame: _Frame) -> None:
        inner = txt(*frame.parts)
        if frame.kind == "emoji":
            eid = frame.attrs.get("emoji-id") or frame.attrs.get("id")
            alt = plain(inner) or "•"
            node = emoji(eid, alt) if eid else inner
        elif frame.kind == "url":
            href = (frame.attrs.get("href") or "").strip()
            node = link(inner, href) if href.startswith(_SAFE_SCHEMES) else inner
        else:
            node = {"type": frame.kind, "text": inner}
        if inner == "" and frame.kind != "emoji":
            return
        self._append(node)

    # -- parser callbacks ----------------------------------------------------
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = {k.lower(): (v or "") for k, v in attrs}

        if tag == "br":
            if self.in_pre:
                self.pre_buf.append("\n")
            else:
                self._append("\n")
            return
        if tag == "pre":
            self._flush_for_block()
            self.in_pre, self.pre_buf, self.pre_lang = True, [], None
            return
        if self.in_pre:
            if tag == "code":
                m = re.search(r"language-([\w+#.-]+)", a.get("class", ""))
                self.pre_lang = m.group(1) if m else self.pre_lang
            return
        if tag == "blockquote":
            self._flush_for_block()
            self.quote_depth += 1
            self.stack.append(_Frame(tag, "quote"))
            return
        if tag in ("p", "div"):
            self._append("\n")
            return
        if tag in ("tg-emoji", "emoji"):
            self.stack.append(_Frame(tag, "emoji", a))
            return
        if tag == "a":
            self.stack.append(_Frame(tag, "url", a))
            return
        if tag == "span" and "tg-spoiler" in a.get("class", ""):
            self.stack.append(_Frame(tag, "spoiler"))
            return
        kind = _INLINE_TAGS.get(tag)
        if kind:
            self.stack.append(_Frame(tag, kind))
        # unknown tags are transparent

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "br":
            return
        if tag == "pre":
            if self.in_pre:
                text = "".join(self.pre_buf).strip("\n")
                if text:
                    self.blocks.append(pre(text, self.pre_lang))
            self.in_pre = False
            return
        if self.in_pre:
            return
        if tag in ("p", "div"):
            self._append("\n")
            return
        # find the matching open frame (tolerate mismatched / unclosed tags)
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                while len(self.stack) > i + 1:
                    self._close_frame(self.stack.pop())
                frame = self.stack.pop()
                if frame.kind == "quote":
                    self._finish_quote(frame)
                else:
                    self._close_frame(frame)
                return

    def handle_data(self, data):
        if self.in_pre:
            self.pre_buf.append(data)
        elif data:
            self._append(data)

    # -- block assembly ------------------------------------------------------
    def _flush_for_block(self) -> None:
        if len(self.stack) == 1:
            self._flush_root()

    def _finish_quote(self, frame: _Frame) -> None:
        self.quote_depth -= 1
        lines = []
        for line in _split_lines(frame.parts):
            t = txt(*line)
            if plain(t).strip():
                lines.append(paragraph(_strip_edges(t)))
        if not lines:
            return
        node = {"type": "blockquote", "blocks": lines}
        if self.quote_depth > 0:        # nested quote: flatten into the parent
            self.top.parts.extend(plain(ln["text"]) + "\n" for ln in lines)
        else:
            self.blocks.append(node)

    def result(self) -> list[dict]:
        while len(self.stack) > 1:
            frame = self.stack.pop()
            if frame.kind == "quote":
                self._finish_quote(frame)
            else:
                self._close_frame(frame)
        if self.in_pre:
            text = "".join(self.pre_buf).strip("\n")
            if text:
                self.blocks.append(pre(text, self.pre_lang))
            self.in_pre = False
        self._flush_root()
        return self.blocks


def _strip_edges(t):
    """Trim leading/trailing whitespace of a RichText line."""
    if isinstance(t, str):
        return t.strip()
    if isinstance(t, list) and t:
        first, last = t[0], t[-1]
        out = list(t)
        if isinstance(first, str):
            out[0] = first.lstrip()
        if isinstance(last, str):
            out[-1] = last.rstrip()
        return txt(*out)
    return t


def html_to_blocks(html: str) -> list[dict]:
    """
    Convert classic Telegram HTML (``<b> <i> <u> <s> <code> <pre> <a> <blockquote>
    <tg-spoiler> <tg-emoji>`` + newlines) to rich blocks.

    One paragraph per line; ``<blockquote>`` becomes a block quotation; ``<pre>``
    becomes a code block.  Unknown tags are ignored (their text is kept).
    """
    if not html:
        return []
    parser = _HtmlToBlocks()
    parser.feed(str(html).replace("\r\n", "\n"))
    parser.close()
    return parser.result()


# ═════════════════════════════════════════════════════════════════════════════
# Custom emoji removal (Telegram answers RICH_MESSAGE_EMOJI_INVALID for some bots)
# ═════════════════════════════════════════════════════════════════════════════

def has_custom_emoji(node) -> bool:
    if isinstance(node, dict):
        return node.get("type") == "custom_emoji" or any(has_custom_emoji(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(has_custom_emoji(v) for v in node)
    return False


def custom_emoji_ids(node) -> list[str]:
    """Distinct custom-emoji ids used anywhere in `node`, in order of appearance."""
    found: list[str] = []

    def walk(n):
        if isinstance(n, dict):
            if n.get("type") == "custom_emoji":
                cid = str(n.get("custom_emoji_id"))
                if cid not in found:
                    found.append(cid)
            for v in n.values():
                walk(v)
        elif isinstance(n, (list, tuple)):
            for v in n:
                walk(v)

    walk(node)
    return found


def _strip_text(text, only=None):
    """RichText -> RichText without custom emoji (they become their plain character).
    `only`: set of ids to strip (None = all)."""
    if isinstance(text, list):
        return txt(*[_strip_text(t, only) for t in text])
    if isinstance(text, dict):
        if text.get("type") == "custom_emoji":
            if only is None or str(text.get("custom_emoji_id")) in only:
                return text.get("alternative_text") or ""
            return text
        if "text" in text:
            return {**text, "text": _strip_text(text["text"], only)}
    return text


def strip_custom_emoji(blocks, only_ids=None):
    """
    Deep copy of `blocks` with custom emoji replaced by their plain character
    (all of them, or only those whose id is in `only_ids`).
    A custom emoji used as a button ICON (first item of a button label) is dropped together
    with the space after it, so the button just shows its text.
    """
    only = {str(i) for i in only_ids} if only_ids is not None else None

    def button_label(label):
        if isinstance(label, list) and label and isinstance(label[0], dict) \
                and label[0].get("type") == "custom_emoji" \
                and (only is None or str(label[0].get("custom_emoji_id")) in only):
            rest = label[1:]
            if rest and isinstance(rest[0], str):
                rest[0] = rest[0].lstrip(" ")
            return _strip_text(txt(*rest), only) or " "
        return _strip_text(label, only) or " "

    def walk(node):
        if isinstance(node, list):
            return [walk(n) for n in node]
        if not isinstance(node, dict):
            return node
        if node.get("type") == "buttons":
            return {**node, "buttons": [{**b, "text": button_label(b.get("text"))} for b in node["buttons"]]}
        out = {}
        for k, v in node.items():
            if k in ("text", "summary", "credit"):
                out[k] = _strip_text(v, only)
            elif k in ("blocks", "cells", "caption", "items"):
                out[k] = walk(v)
            else:
                out[k] = v
        return out

    return walk(blocks)


# ═════════════════════════════════════════════════════════════════════════════
# Guards
# ═════════════════════════════════════════════════════════════════════════════

def measure(blocks: list[dict]) -> tuple[int, int]:
    """Return (block_count, character_count) including nested blocks."""
    count = chars = 0

    def walk(b):
        nonlocal count, chars
        if isinstance(b, list):
            for x in b:
                walk(x)
            return
        if not isinstance(b, dict):
            return
        if "type" in b and b["type"] in _BLOCK_TYPES:
            count += 1
        for key in ("text", "summary", "expression", "credit"):
            if key in b:
                chars += len(plain(b[key]))
        if b.get("type") == "buttons":
            chars += sum(len(plain(x.get("text"))) for x in b.get("buttons", []))
        for key in ("blocks",):
            if key in b:
                walk(b[key])
        for row in b.get("cells", []) or []:
            for c in row:
                count += 1
                chars += len(plain(c.get("text")))

    walk(blocks)
    return count, chars


def validate(blocks: list[dict]) -> list[dict]:
    if not blocks:
        raise RichUnsupported("empty message")
    n, c = measure(blocks)
    if n > MAX_BLOCKS:
        raise RichUnsupported(f"{n} blocks > {MAX_BLOCKS}")
    if c > MAX_CHARS:
        raise RichUnsupported(f"{c} characters > {MAX_CHARS}")
    return blocks
