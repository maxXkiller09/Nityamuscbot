"""
Premium / custom emoji for the whole bot — ONE table to fill in.

How it works
────────────
1. Put the custom emoji ID next to the normal emoji in EMOJI_IDS below.
       "🎵": "5368324170671202286",
2. That's it. Every message, caption and edit the bot sends is scanned and every
   normal emoji that has an ID here is swapped for its custom emoji. Buttons
   whose text *starts* with such an emoji get it as the button icon
   (icon_custom_emoji_id) instead.
3. Emoji with an empty ID ("") are left exactly as they are.

Safety net
──────────
If Telegram refuses a custom emoji (wrong ID, bot owner without Premium, …) the
message is automatically re-sent with the normal emoji, so a bad ID can never
break the bot.

Get an ID by forwarding a premium emoji message to @JsonDumpBot (look for
"custom_emoji_id"), or with any "emoji id" bot.

Tag format: Kurigram's HTML parser reads <emoji id="..">. If your build wants the
official spelling, set CUSTOM_EMOJI_TAG=tg-emoji in .env.
"""

import inspect
import logging
import os
import re

LOGGER = logging.getLogger(__name__)

# ═════════════════════════════════════════════════════════════════════════════
#  ✏️  FILL IN YOUR CUSTOM EMOJI IDs HERE
#     key = the normal emoji used in the bot's texts / buttons
#     value = custom emoji id as a string ("" = keep the normal emoji)
# ═════════════════════════════════════════════════════════════════════════════
EMOJI_IDS: dict[str, str] = {
    # ── symbols used all over the bot ────────────────────────────────────────
    "❍": "5255778087437617493",
    "✧": "5226928895189598791",
    "⌯": "5375365992891312468",
    "✓": "5951982867255924070",
    "✅": "5456432998092133477",
    "❤": "5255861796350224063",
    "💕": "5280826864988873394",
    "💞": "5285338659413846416",
    "🥀": "5215637237189855596",
    "🫶🏻": "6136406830210882173",
    "👋": "5413694143601842851",
    "⚡": "5902473675428335360",
    "🍬": "5267502553586758923",
    # ── player / music ───────────────────────────────────────────────────────
    "🎵": "5039771357349413873",
    "🎧": "5424729550967807644",
    "🎚": "5247187233722607160",
    "▶": "5208607440878197365",
    "⏸": "5042036407137207122",
    "⏭": "5269615140625460855",
    "⏩": "5449430500592604057",
    "🔁": "5346269127059196142",
    "🔀": "5253464392850221514",
    "⏱": "5348236797606379943",
    "⏳": "6084396322444544568",
    "⏬": "5116204921766544244",
    "♡": "5348356047373354143",
    # ── people / chats / info ────────────────────────────────────────────────
    "👤": "5258011929993026890",
    "💬": "5443038326535759644",
    "📢": "5399967660052081305",
    "📚": "5258046117932711905",
    "📜": "5766994197705921104",
    "📭": "5287533898803211359",
    "📋": "5192990437278761499",
    "📝": "5388987958411938310",
    "📌": "4917985158784615388",
    "🔗": "5042101437237036298",
    "➕": "4956368289371522616",
    "🏓": "5269563867305879894",
    "🛡": "5985300762522029199",
    "⚙": "5258096772776991776",
    # ── status ───────────────────────────────────────────────────────────────
    "🚫": "6129840374971112593",
    "⛔": "6084515769780013003",
    "🗑": "5039614900280754969",
    "🟢": "5913241115489734452",
    "🔴": "5456432998092133477",
}

CUSTOM_EMOJI_TAG = os.getenv("CUSTOM_EMOJI_TAG", "emoji").strip().lower()

_VS16 = "\ufe0f"


def _active() -> dict[str, str]:
    return {k: str(v).strip() for k, v in EMOJI_IDS.items() if str(v).strip().isdigit()}


def _compile():
    act = _active()
    if not act:
        return act, None
    keys = sorted(act, key=len, reverse=True)
    pattern = "|".join(re.escape(k) for k in keys)
    return act, re.compile(f"(?:{pattern}){_VS16}?")


_ACTIVE, _EMOJI_RE = _compile()


def reload_emoji() -> None:
    """Re-read EMOJI_IDS (call after editing the dict at runtime)."""
    global _ACTIVE, _EMOJI_RE
    _ACTIVE, _EMOJI_RE = _compile()


def has_custom_emoji() -> bool:
    return bool(_ACTIVE)


def _tag(emoji_id: str, char: str) -> str:
    if CUSTOM_EMOJI_TAG == "tg-emoji":
        return f'<tg-emoji emoji-id="{emoji_id}">{char}</tg-emoji>'
    return f'<emoji id="{emoji_id}">{char}</emoji>'


# ── text ──────────────────────────────────────────────────────────────────────

_TAG_SPLIT = re.compile(r"(<[^>]+>)")
_NO_EMOJI_INSIDE = {"code", "pre", "emoji", "tg-emoji"}


def upgrade_html(text: str) -> str:
    """Swap normal emoji for custom emoji in an HTML string (skips <code>/<pre>)."""
    if not text or _EMOJI_RE is None or not isinstance(text, str):
        return text

    def _swap(m: re.Match) -> str:
        raw = m.group(0)
        key = raw.replace(_VS16, "")
        eid = _ACTIVE.get(key)
        return _tag(eid, raw) if eid else raw

    out: list[str] = []
    blocked = 0
    for i, part in enumerate(_TAG_SPLIT.split(text)):
        if i % 2:  # an HTML tag
            name = re.match(r"</?\s*([a-zA-Z0-9-]+)", part)
            if name and name.group(1).lower() in _NO_EMOJI_INSIDE:
                if part.startswith("</"):
                    blocked = max(0, blocked - 1)
                elif not part.endswith("/>"):
                    blocked += 1
            out.append(part)
        else:
            out.append(part if blocked else _EMOJI_RE.sub(_swap, part))
    return "".join(out)


def strip_custom_tags(text: str) -> str:
    """Undo upgrade_html (keeps the normal emoji inside the tags)."""
    if not isinstance(text, str):
        return text
    return re.sub(
        r"<(?:tg-)?emoji\s+(?:emoji-)?id=\"\d+\"\s*>(.*?)</(?:tg-)?emoji>",
        r"\1",
        text,
        flags=re.S,
    )


# ── buttons ───────────────────────────────────────────────────────────────────

def split_button_icon(text: str) -> tuple[str, str | None]:
    """
    'Play ▶' stays as is. '▶ Play' with an ID for ▶ -> ('Play', '<id>').
    Only a LEADING emoji becomes the icon (that is where Telegram draws it).
    """
    if not text or _EMOJI_RE is None:
        return text, None
    m = _EMOJI_RE.match(text)
    if not m:
        return text, None
    eid = _ACTIVE.get(m.group(0).replace(_VS16, ""))
    rest = text[m.end():].strip()
    if not eid or not rest:
        return text, None
    return rest, eid


def strip_button_icons(markup) -> None:
    """Remove every icon_custom_emoji_id from an InlineKeyboardMarkup in place."""
    for row in getattr(markup, "inline_keyboard", None) or []:
        for b in row:
            if getattr(b, "icon_custom_emoji_id", None):
                try:
                    b.icon_custom_emoji_id = None
                except Exception:  # noqa: BLE001
                    pass


def _markup_has_icons(markup) -> bool:
    return any(
        getattr(b, "icon_custom_emoji_id", None)
        for row in (getattr(markup, "inline_keyboard", None) or [])
        for b in row
    )


# ── client wrapper ────────────────────────────────────────────────────────────

# method name -> parameters that carry HTML text
_TARGETS = {
    "send_message": ("text",),
    "edit_message_text": ("text",),
    "send_photo": ("caption",),
    "send_video": ("caption",),
    "send_animation": ("caption",),
    "send_document": ("caption",),
    "edit_message_caption": ("caption",),
    "copy_message": ("caption",),
}

_RETRY_HINTS = ("EMOJI", "ENTIT", "DOCUMENT_INVALID", "ICON", "BUTTON_")


def _html_allowed(parse_mode) -> bool:
    if parse_mode is None:
        return True
    name = str(getattr(parse_mode, "name", parse_mode)).lower()
    return name in ("html", "default")


def install(client) -> None:
    """Wrap the text-sending methods of `client` so custom emoji apply everywhere."""
    from pyrogram.errors import FloodWait, MessageNotModified

    for name, params in _TARGETS.items():
        orig = getattr(client, name, None)
        if orig is None:
            continue
        try:
            sig = inspect.signature(orig)
        except (TypeError, ValueError):
            continue

        def _make(orig=orig, sig=sig, params=params, name=name):
            async def wrapper(*args, **kwargs):
                try:
                    bound = sig.bind_partial(*args, **kwargs)
                except TypeError:
                    return await orig(*args, **kwargs)

                ba = bound.arguments
                originals: dict[str, str] = {}
                if has_custom_emoji() and _html_allowed(ba.get("parse_mode")):
                    for p in params:
                        val = ba.get(p)
                        if isinstance(val, str) and val:
                            new = upgrade_html(val)
                            if new != val:
                                originals[p] = val
                                ba[p] = new

                markup = ba.get("reply_markup")
                had_icons = bool(markup) and _markup_has_icons(markup)

                try:
                    return await orig(*bound.args, **bound.kwargs)
                except (FloodWait, MessageNotModified):
                    raise
                except Exception as e:  # noqa: BLE001
                    err = str(e).upper()
                    if not (originals or had_icons) or not any(h in err for h in _RETRY_HINTS):
                        raise
                    LOGGER.warning(
                        f"[emoji] {name}: custom emoji rejected ({str(e)[:80]}) — retrying with normal emoji"
                    )
                    for p, val in originals.items():
                        ba[p] = val
                    if had_icons:
                        strip_button_icons(markup)
                    return await orig(*bound.args, **bound.kwargs)

            wrapper.__name__ = name
            return wrapper

        setattr(client, name, _make())

    if has_custom_emoji():
        LOGGER.info(f"[emoji] custom emoji active for {len(_ACTIVE)} emoji")
