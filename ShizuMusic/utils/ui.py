"""Normal Telegram UI helpers (classic HTML messages + inline buttons)."""

from html import escape

from pyrogram.types import InlineKeyboardMarkup, WebAppInfo

import config
from ShizuMusic.utils.buttons import btn


def safe_url(value: str | None) -> str | None:
    if not value:
        return None

    value = str(value).strip()

    if value.startswith("@"):
        value = f"https://t.me/{value[1:]}"
    elif value.startswith("t.me/"):
        value = "https://" + value

    if value.startswith(("https://", "http://")):
        return value

    return None


def start_keyboard(bot_username: str | None) -> InlineKeyboardMarkup:
    rows = []

    if bot_username:
        rows.append([
            btn(
                "➕  ⋆𝗔𝗗𝗗 𝗧𝗢 𝗚𝗥𝗢𝗨𝗣 ⋆",
                url=f"https://t.me/{bot_username}?startgroup=true",
                style="primary",
            )
        ])

    if config.WEBAPP_URL:
        rows.insert(0, [
            btn(
                "🎧 𝚘𝚙𝚎𝚗 𝚖𝚢 𝚊𝚙𝚙 ♡",
                web_app=WebAppInfo(url=f"{config.WEBAPP_URL}/app"),
            )
        ])

    support = safe_url(config.SUPPORT_GROUP)
    updates = safe_url(config.UPDATES_CHANNEL)

    social = []

    if support:
        social.append(
            btn("💬 𝚂𝚄𝙿𝙿𝙾𝚁𝚃 ✧",url=support,))
    if updates:
        social.append(btn("📢 𝗨𝗣𝗗𝗔𝗧𝗘𝗦 ✧",url=updates,))

    if social:
        rows.append(social)

    rows.append([
        btn( "📚 ᴴᵉˡᵖ & ᶜᵒᵐᵐᵃⁿᵈˢ",callback_data="show_help",)])

    rows.append([
        btn("👤 Dₑᵥₑₗₒₚₑᵣ",url="https://t.me/valriks",)])

    return InlineKeyboardMarkup(rows)


def start_caption(uid: int, name: str) -> str:
    return (
        f"🎧 <b>{escape(config.BOT_NAME)}</b>\n"
        f"<blockquote expandable>🫶🏻 ʜєʟʟᴏ"
        f"<a href=\"tg://user?id={uid}\">{escape(name)}</a>! ηɪᴄє ᴛᴏ ϻєєᴛ ʏσᴜ  👋\n\n"
        "<blockquote expandable>▸ ᴧ ᴘʀєᴍɪᴜᴍ ᴅєꜱɪɢηєᴅ ϻᴜꜱɪᴄ ᴘʟᴧʏєʀ ʙσᴛ ꜰσʀ ᴛєʟєɢʀᴧϻ ɢʀσᴜᴘ & ᴄʜᴧηηєʟ\n\n"
        "▸<b>Best Inbuilt Music App For Best Experience , Listen Music Alone Without Any Intruptions</b></blockquote>\n"
       
    )


def help_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            btn(
                "Admin",
                callback_data="help_admin", style="primary"
            ),
            btn(
                "Autoplay",
                callback_data="help_autoplay", style="primary"
            ),
            btn(
                "G-Cast",
                callback_data="help_gcast", style="primary"
            ),
        ],
        [
            btn(
                "Block Chat",
                callback_data="help_blchat", style="primary"
            ),
            btn(
                "Block Users",
                callback_data="help_blusers", style="primary"
            ),
            btn(
                "Ping",
                callback_data="help_ping", style="primary"
            ),
        ],
        [
            btn(
                "Play",
                callback_data="help_play", style="primary"
            ),
            btn(
                "Speed",
                callback_data="help_speed", style="primary"
            ),
            btn(
                "Info",
                callback_data="help_info", style="primary"
            ),
        ],
        [
            btn(
                "More",
                callback_data="help_more", style="success"
            ),
            btn(
                "⌂ Home",
                callback_data="go_back", style="primary"
            ),
        ],
    ])


def help_category_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            btn(
                "‹ Back",
                callback_data="show_help", style="primary"
            ),
            btn(
                "✕ Close",
                callback_data="close_help", style="primary"
            ),
        ],
    ])


def help_text(data: dict) -> str:
    lines = [
        f"<b>{data['title']}</b>",
        "",
        data["desc"],
        "",
    ]

    for command, description in data["rows"]:
        lines.append(
            f"<code>{command}</code> — {description}"
        )

    return "\n".join(lines)


def _title_html(song: dict) -> str:
    """
    Show the complete song title as a clickable link.

    No two-word limit.
    No artist/performer is added here.
    Whatever is stored in song["title"] is displayed.
    """

    title = " ".join(
        str(song.get("title") or "Unknown").split()
    ).strip()

    title = escape(title or "Unknown")

    url = str(song.get("url") or "").strip()

    if url.startswith(("https://", "http://")):
        return (
            f'<a href="{escape(url, quote=True)}">'
            f"{title}"
            f"</a>"
        )

    return title


def _requester_html(song: dict) -> str:
    name = escape(
        str(song.get("requester") or "Unknown")
    )

    uid = song.get("requester_id")

    if uid:
        return (
            f'<a href="tg://user?id={int(uid)}">'
            f"{name}"
            f"</a>"
        )

    return name


def loop_label(loop: int) -> str:
    if loop == 0:
        return "Off"

    return "∞" if loop < 0 else f"{loop}x left"


def player_caption(
    song: dict,
    status: str = "🎧 NOW PLAYING",
    position: str | None = None,
    next_song: dict | None = None,
    loop: int = 0,
    paused: bool = False,
    queue_len: int = 0,
) -> str:
    """Compact reference-style player caption with expandable blockquote."""

    duration_raw = str(
        song.get("duration", "?")
    )

    header = "Paused" if paused else "Started Streaming"
    lines = [
        f"🦋 <i><b>{header}</b></i>",
        f"🎵 <i><b>Title:</b></i> {_title_html(song)}",
        f"⏱ <i><b>Duration:</b></i> "
        f"{escape(duration_raw)} <i>MINUTES</i>",
        f"🎧 <i><b>Requested by:</b></i> "
        f"{_requester_html(song)}",
    ]

    if position:
        lines.append(position)

    if loop:
        lines.append(
            f"🔁 <b>Loop:</b> {loop_label(loop)}"
        )

    if next_song:
        more = (
            f" <i>(+{queue_len - 1} more)</i>"
            if queue_len > 1
            else ""
        )

        next_title = " ".join(
            str(next_song.get("title") or "?").split()
        ).strip()

        lines.append(
            f"⏭ <b>Next:</b> "
            f"{escape(next_title or '?')}"
            f"{more}"
        )

    return (
        "<blockquote expandable>\n"
        + "\n".join(lines)
        + "\n</blockquote>"
    )


def queue_caption(
    song: dict,
    pos: int,
    wait: str | None = None,
) -> str:
    """Caption for the 'added to queue' post."""

    duration = escape(
        str(song.get("duration", "?"))
    )

    lines = [
        "<b>✅ ADDED TO QUEUE</b>",
        "<blockquote expandable>",
        f"🎵 <b>{_title_html(song)}</b>",
        f"⏱ <code>{duration}</code>",
        f"📌 Queue: <b>#{pos}</b>",
        f"👤 Requested by: {_requester_html(song)}",
        "</blockquote>",
    ]

    if wait:
        lines.append(
            f"⏳ Plays in: <code>{wait}</code>"
        )
    return "\n".join(lines)