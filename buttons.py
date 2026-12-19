"""
btn() — the one button factory used by the whole bot.

    btn("Skip", callback_data="skip", style="primary")

style  : "primary" (blue) · "success" (green) · "danger" (red)
         Every button in the bot passes style="primary" explicitly, so to recolour
         one button just change that single word at its call site.
icon   : a leading emoji in `text` that has an ID in utils/emoji.py becomes the
         button's custom-emoji icon automatically. You can also pass
         icon_custom_emoji_id="123..." yourself.

COLORLESS SWITCH
─────────────────
Flip FORCE_COLORLESS below to turn the whole bot's buttons back to coloured.
With BUTTON_STYLES=0 (-> True) no "style" is ever sent to Telegram, so every
button renders as the plain default grey button.  Default: coloured.
"""

from pyrogram import enums
from pyrogram.types import InlineKeyboardButton

from ShizuMusic.utils.emoji import split_button_icon

_VALID_STYLES = ("primary", "success", "danger")

# Set to False to restore the coloured (primary/success/danger) buttons everywhere.
import os as _os
# Coloured by default.  BUTTON_STYLES=0 in .env turns every button back to plain grey.
FORCE_COLORLESS = _os.getenv("BUTTON_STYLES", "1").strip().lower() in ("0", "false", "no", "off")


def _style_value(style):
    if FORCE_COLORLESS:
        return None
    if style is None or style == "":
        return None
    if not isinstance(style, str):
        return style  # already an enum
    key = style.strip().lower()
    if key not in _VALID_STYLES:
        key = "primary"
    enum_cls = getattr(enums, "ButtonStyle", None)
    if enum_cls is not None:
        member = getattr(enum_cls, key.upper(), None)
        if member is not None:
            return member
    return key


def btn(text: str, *, style="primary", icon_custom_emoji_id=None, **kwargs) -> InlineKeyboardButton:
    if not icon_custom_emoji_id:
        text, icon_custom_emoji_id = split_button_icon(text)

    extra = {}
    sv = _style_value(style)
    if sv is not None:
        extra["style"] = sv
    if icon_custom_emoji_id:
        extra["icon_custom_emoji_id"] = str(icon_custom_emoji_id)

    # If this Kurigram build does not know an optional field, drop it and retry.
    attempts = [
        dict(extra),
        {k: v for k, v in extra.items() if k != "icon_custom_emoji_id"},
        {},
    ]
    for attempt in attempts:
        try:
            return InlineKeyboardButton(text, **attempt, **kwargs)
        except TypeError:
            continue
    return InlineKeyboardButton(text, **kwargs)
