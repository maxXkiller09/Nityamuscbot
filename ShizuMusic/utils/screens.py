"""
Rich-message screens (blocks) for the player, queue posts and the start page.

Each function returns a plain list of rich blocks; sending is done by
``ShizuMusic.utils.rich``.  Nothing here touches the network.

Layout of the player post
─────────────────────────
  [ video / banner ]                       <- media block (file_id cached after 1st send)
  ▶ NOW PLAYING                            <- heading
  Song title (link)                        <- paragraph
  Duration · Requested by · Loop · Up next <- compact table
  ▰▰▰▰▰▱▱▱▱▱▱▱  1:23 / 3:45                <- live progress (edited every few seconds)
  [⏸ Pause][↻][⏭ Skip][⏹ Stop]             <- rich-text button rows (coloured styles)
  [❤][🔀 Shuffle][📋 Queue]
  [✕ Close]

Premium emoji: every emoji that has an ID in ``utils/emoji.py`` is shown as a custom
emoji (and as the button icon).  Pass ``custom=False`` to get the plain version
(used automatically if Telegram rejects a custom emoji).
"""

from __future__ import annotations

import config
from ShizuMusic.utils import richtext as rt
from ShizuMusic.utils.formatters import fmt_time, short

BAR_WIDTH = 16


# ── helpers ───────────────────────────────────────────────────────────────────

def _custom_id(char: str) -> str | None:
    try:
        from ShizuMusic.utils import emoji as em
        return em._ACTIVE.get(char.replace("\ufe0f", ""))
    except Exception:  # noqa: BLE001
        return None


def E(char: str, custom: bool = True):
    """A normal emoji, or its custom (premium) version when an ID is configured."""
    eid = _custom_id(char) if custom else None
    return rt.emoji(eid, char) if eid else char


def _btn(label: str, *, custom: bool = True, styles: bool = True, style: str | None = None, **action):
    """Rich button; a LEADING emoji with a configured ID becomes the button icon."""
    icon = None
    if custom:
        try:
            from ShizuMusic.utils.emoji import split_button_icon
            label, icon = split_button_icon(label)
        except Exception:  # noqa: BLE001
            icon = None
    alt = None
    if icon:
        try:
            from ShizuMusic.utils.rich import icon_alt
            alt = icon_alt(icon)
        except Exception:  # noqa: BLE001
            alt = None
    return rt.button(label, icon=icon, icon_alt=alt, style=style if styles else None, **action)


def _title(song: dict):
    title = " ".join(str(song.get("title") or "Unknown").split()) or "Unknown"
    url = str(song.get("url") or "").strip()
    return rt.link(title, url) if url.startswith(("http://", "https://")) else title


def _requester(song: dict):
    name = str(song.get("requester") or "Unknown")
    uid = song.get("requester_id")
    return rt.user_link(uid, name) if uid else name


def loop_text(loop: int) -> str:
    if loop == 0:
        return "Off"
    return "∞" if loop < 0 else f"{loop}x left"


def progress_text(elapsed: float, total: float, width: int = BAR_WIDTH) -> str:
    if total <= 0:
        return f"{fmt_time(elapsed)} / live"
    ratio = max(0.0, min(1.0, elapsed / total))
    filled = int(round(width * ratio))
    return f"{'▰' * filled}{'▱' * (width - filled)}  {fmt_time(min(elapsed, total))} / {fmt_time(total)}"


# ── media ─────────────────────────────────────────────────────────────────────

def media_block(kind: str, source: str, uploads: rt.Uploads | None = None) -> dict:
    """photo | video | animation block, honouring the spoiler switch from config."""
    spoiler = bool(getattr(config, "PLAYER_MEDIA_SPOILER", 0)) and kind != "photo"
    return rt.MEDIA_BLOCKS[kind](source, uploads=uploads, spoiler=spoiler)


# ── player ────────────────────────────────────────────────────────────────────

def player_controls(*, paused: bool, loop: int, custom: bool = True, styles: bool = True) -> list[dict]:
    b = lambda label, style, **a: _btn(label, custom=custom, styles=styles, style=style, **a)  # noqa: E731
    loop_label = "↻ " + ("∞" if loop < 0 else f"{loop}x") if loop else "↻ Loop"
    support = str(getattr(config, "SUPPORT_GROUP", "") or "").strip()
    updates = str(getattr(config, "UPDATES_CHANNEL", "") or "").strip()
    return [
        rt.button_row([
            b("▶", "primary", callback="resume"),
            b("Ⅱ", "primary", callback="pause"),
            b("↻", "primary", callback="loop"),
            b("⏭", "primary", callback="skip"),
            b("⏹", "danger", callback="stop"),
        ]),
        rt.button_row([
            b("AUTOPLAY", "success", callback="autoplay_status"),
            *([rt.button("SUPPORT", url=support)] if support.startswith(("https://","http://")) else []),
        ]),
        rt.button_row([
            b("CLOSE", "danger", callback="close_player"),
            *([rt.button("UPDATE", url=updates)] if updates.startswith(("https://","http://")) else []),
        ]),
    ]


def player_blocks(
    song: dict,
    *,
    elapsed: float,
    total: float,
    paused: bool = False,
    loop: int = 0,
    next_song: dict | None = None,
    queue_len: int = 0,
    custom: bool = True,
    styles: bool = True,
) -> list[dict]:
    """Everything except the media block (the caller puts that first)."""
    head = [E("⏸", custom), " PAUSED"] if paused else [E("🎧", custom), " NOW PLAYING"]

    up_next = None
    if next_song:
        nt = short(" ".join(str(next_song.get("title") or "?").split()), 42)
        up_next = rt.txt(nt, rt.italic(f"  (+{queue_len - 1} more)") if queue_len > 1 else "")

    info = rt.kv_table([
        ("Duration", str(song.get("duration", "?"))),
        ("Requested by", _requester(song)),
        ("Loop", loop_text(loop) if loop else None),
        ("Up next", up_next),
    ])
    return [
        rt.heading(*head, size=3),
        rt.paragraph(rt.bold(_title(song))),
        info,
        rt.paragraph(rt.code(progress_text(elapsed, total))),
        *player_controls(paused=paused, loop=loop, custom=custom, styles=styles),
    ]


# ── queue post ────────────────────────────────────────────────────────────────

def queue_blocks(
    song: dict,
    pos: int,
    wait: str | None = None,
    *,
    custom: bool = True,
    styles: bool = True,
) -> list[dict]:
    sid = song.get("id", "")
    info = rt.kv_table([
        ("Position", rt.bold(f"#{pos}")),
        ("Duration", str(song.get("duration", "?"))),
        ("Requested by", _requester(song)),
        ("Plays in", rt.code(wait) if wait else None),
    ])
    return [
        rt.heading(E("✅", custom), " ADDED TO QUEUE", size=3),
        rt.paragraph(rt.bold(_title(song))),
        info,
        rt.button_row([
            _btn("🗑 Remove", custom=custom, styles=styles, style="danger", callback=f"qrm|{sid}"),
            _btn("⏩ Play next", custom=custom, styles=styles, style="success", callback=f"qnext|{sid}"),
        ]),
    ]


# ── start page ────────────────────────────────────────────────────────────────

def start_body(uid: int, name: str, bot_username: str | None, *,
               custom: bool = True, styles: bool = True) -> list[dict]:
    """Start page text + buttons, built from the SAME helpers the classic page uses."""
    from ShizuMusic.utils.ui import start_caption, start_keyboard

    html = start_caption(uid, name)
    if custom:
        from ShizuMusic.utils.rich import _upgrade_emoji
        html = _upgrade_emoji(html)
    blocks = rt.html_to_blocks(html)
    blocks += rt.markup_to_blocks(start_keyboard(bot_username), styles=styles)
    return blocks
