"""
Rich Messages — transport, fallbacks and the automatic client upgrade.

What this does
──────────────
* Sends / edits rich messages through the official Bot API (HTTPS, httpx) using the
  same bot token, so it does NOT depend on what your Kurigram build exposes.
* ``install(bot)`` wraps ``send_message`` / ``edit_message_text`` once, at start-up.
  After that EVERY text message the bot sends — from any module, ``msg_send``,
  ``message.reply_text``, ``cbq.message.edit_text`` … — goes out as a rich message
  with its inline keyboard turned into rich-text button rows.
* Nothing can get worse than before: if a message cannot be expressed as a rich
  message, if Telegram rejects it, or if rich messages are switched off, the
  original classic send runs instead.  Failures are logged (the old helper hid
  them at DEBUG level, which is why "rich" silently never worked).
* A circuit breaker stops hammering the API when rich messages keep failing, and
  re-tries on its own a few minutes later.

Switches (config / .env)
────────────────────────
RICH_MODE            auto (default) | off
RICH_BUTTON_STYLES   1 = coloured rich buttons (primary / success / danger)
EPHEMERAL_REPLIES    1 = answers to button taps are shown only to the tapper
BOT_API_URL          custom Bot API server (default https://api.telegram.org)
Owner command: /rich on | off | status   (runtime switch, no restart)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import OrderedDict
from types import SimpleNamespace
from typing import Any

import config
from ShizuMusic.utils import richtext as rt

LOGGER = logging.getLogger(__name__)

# httpx logs every request URL at INFO — and the Bot API URL contains the BOT TOKEN.
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)

# ── configuration (all optional; old config.py files keep working) ────────────

def _cfg(name: str, default):
    return getattr(config, name, default)


def _flag(name: str, default: int) -> bool:
    try:
        return bool(int(str(_cfg(name, default)).strip() or default))
    except ValueError:
        return bool(default)


_runtime_on: bool = str(_cfg("RICH_MODE", "auto")).strip().lower() != "off"


def rich_enabled() -> bool:
    return _runtime_on and _breaker.allow()


def set_enabled(value: bool) -> None:
    global _runtime_on
    _runtime_on = bool(value)
    if value:
        _breaker.reset()


def button_styles() -> bool:
    return _flag("RICH_BUTTON_STYLES", 1)


# Custom (premium) emoji inside rich messages.  Some bots get RICH_MESSAGE_EMOJI_INVALID
# for them.  RICH_CUSTOM_EMOJI: 1 = try (default; switches itself off after the first
# rejection), 0 = never use them in rich messages.
_emoji_allowed: bool = _flag("RICH_CUSTOM_EMOJI", 1)
_emoji_forced_off: bool = not _flag("RICH_CUSTOM_EMOJI", 1)      # set by .env: never try
_emoji_retry_at: float = 0.0                                      # re-probe time after a rejection
_EMOJI_REPROBE = 600
_EMOJI_STREAK_LIMIT = 3                                           # rejections in a row before switching off
_emoji_streak: int = 0
_bad_ids: set[str] = set()                                        # ids Telegram refused on their own


def custom_emoji_allowed() -> bool:
    """True when custom emoji may be sent.  After a rejection they are re-tried every 30 min."""
    global _emoji_allowed
    if not _emoji_allowed and not _emoji_forced_off and _emoji_retry_at and time.time() >= _emoji_retry_at:
        _emoji_allowed = True
    return _emoji_allowed


def prefer_premium() -> bool:
    """
    When Telegram refuses custom emoji in rich messages, keep premium emoji + coloured buttons by
    sending messages that contain them as classic messages (RICH_PREFER_PREMIUM=1, default).
    Set 0 to send everything as rich messages with normal emoji instead.
    """
    return _flag("RICH_PREFER_PREMIUM", 1)


_alt_cache: tuple[int, dict] | None = None


def icon_alt(custom_id: str) -> str | None:
    """Real emoji character for a custom-emoji id (reverse of utils/emoji.py's table)."""
    global _alt_cache
    try:
        from ShizuMusic.utils import emoji as _em
        table = _em._ACTIVE
    except Exception:  # noqa: BLE001
        return None
    if _alt_cache is None or _alt_cache[0] != id(table):
        _alt_cache = (id(table), {str(v): k for k, v in table.items()})
    return _alt_cache[1].get(str(custom_id))


def _prepare(blocks: list[dict]) -> list[dict]:
    if not custom_emoji_allowed():
        return rt.strip_custom_emoji(blocks)
    if _bad_ids:                                     # drop only the ids Telegram refused
        return rt.strip_custom_emoji(blocks, only_ids=_bad_ids)
    return blocks


def bad_emoji_ids() -> set[str]:
    return set(_bad_ids)


def _disable_emoji(reason: str) -> None:
    global _emoji_allowed, _emoji_retry_at
    if _emoji_allowed:
        _emoji_allowed = False
        _emoji_retry_at = time.time() + _EMOJI_REPROBE
        LOGGER.info(f"[rich] custom emoji switched off in rich messages ({reason}) — "
                    f"normal emoji for {_EMOJI_REPROBE // 60} min, then trying again")


def _emoji_rejected(blocks: list[dict], reason: str) -> None:
    """
    Telegram refused the custom emoji of ONE message.  That must not turn them off for the whole
    bot: a single bad id (or one odd message) is learned on its own, and only a streak of
    rejections with no success in between switches them off.
    """
    global _emoji_streak
    ids = [i for i in rt.custom_emoji_ids(blocks) if i not in _bad_ids]
    _emoji_streak += 1
    if len(ids) == 1:
        _bad_ids.add(ids[0])
        _emoji_streak = 0
        LOGGER.warning(f"[rich] custom emoji id {ids[0]} is refused by Telegram — excluded from rich messages "
                       "(others keep working). Run /rich emoji to find every bad id.")
    else:
        LOGGER.warning(f"[rich] custom emoji rejected ({reason}); ids in that message: {', '.join(ids[:12])}"
                       " — sent with normal emoji. Run /rich emoji to find the bad ids.")
    if _emoji_streak >= _EMOJI_STREAK_LIMIT:
        _emoji_streak = 0
        _disable_emoji(f"{_EMOJI_STREAK_LIMIT} rejections in a row")


def _emoji_ok(blocks: list[dict]) -> None:
    global _emoji_streak
    if rt.has_custom_emoji(blocks):
        _emoji_streak = 0


async def scan_custom_emoji(chat_id) -> dict:
    """
    Find out which of your configured custom emoji Telegram accepts in rich messages (`/rich emoji`).

    All ids go into one test message; if Telegram refuses it the group is split in halves until
    every bad id is isolated.  Test messages are deleted again immediately.  Bad ids are excluded
    from rich messages from then on (the good ones keep working).  Returns
    {"total": n, "good": [(char, id)], "bad": [(char, id)], "error": str|None}.
    """
    global _emoji_allowed, _emoji_retry_at, _emoji_streak
    try:
        from ShizuMusic.utils import emoji as _em
        items = list(_em._ACTIVE.items())
    except Exception:  # noqa: BLE001
        return {"total": 0, "good": [], "bad": [], "error": "no custom emoji configured in utils/emoji.py"}

    good: list = []
    bad: list = []
    budget = [80]

    async def accepted(group) -> bool:
        parts: list = []
        for ch, eid in group:
            parts += [rt.emoji(eid, ch), " "]
        blocks = [rt.paragraph(rt.txt(*parts))]
        icons = [rt.button(" ", callback="noop", icon=eid, icon_alt=ch) for ch, eid in group[:8]]
        if icons:
            blocks.append(rt.button_row(icons))
        budget[0] -= 1
        if budget[0] < 0:
            raise BotApiError(0, "scan budget exhausted")
        try:
            res = await api("sendRichMessage", {"chat_id": chat_id, "rich_message": {"blocks": blocks}})
        except BotApiError as e:
            if is_emoji_error(e):
                return False
            raise
        mid = (res or {}).get("message_id")
        if mid:
            try:
                await api("deleteMessage", {"chat_id": chat_id, "message_id": mid})
            except BotApiError:
                pass
        await asyncio.sleep(0.3)
        return True

    async def bisect(group):
        if not group:
            return
        if await accepted(group):
            good.extend(group)
        elif len(group) == 1:
            bad.append(group[0])
        else:
            half = len(group) // 2
            await bisect(group[:half])
            await bisect(group[half:])

    try:
        await bisect(items)
    except BotApiError as e:
        return {"total": len(items), "good": good, "bad": bad, "error": e.description}

    _bad_ids.clear()
    _bad_ids.update(eid for _, eid in bad)
    if items and len(bad) == len(items):
        _disable_emoji("scan: Telegram refuses every custom emoji")
    else:
        _emoji_allowed, _emoji_retry_at, _emoji_streak = True, 0.0, 0
    return {"total": len(items), "good": good, "bad": bad, "error": None}


# ═════════════════════════════════════════════════════════════════════════════
# Errors + circuit breaker
# ═════════════════════════════════════════════════════════════════════════════

class BotApiError(Exception):
    def __init__(self, code: int, description: str, retry_after: int | None = None):
        super().__init__(f"[{code}] {description}")
        self.code = code
        self.description = description or ""
        self.retry_after = retry_after

    @property
    def unknown_delivery(self) -> bool:
        return self.code == 0 and "delivery unknown" in self.description

    @property
    def not_modified(self) -> bool:
        return "message is not modified" in self.description.lower()


# Errors that say something about the CHAT / MESSAGE, not about rich messages.
_CHAT_PROBLEMS = (
    "chat not found", "message to edit not found", "message to delete not found",
    "message can't be edited", "message is not modified", "bot was blocked",
    "bot was kicked", "user is deactivated", "not enough rights", "have no rights",
    "need administrator rights", "reply message not found", "topic", "forbidden",
    "too many requests", "chat_write_forbidden", "message_id_invalid",
    "group chat was upgraded", "peer_id_invalid", "bot can't initiate",
)


# Problems with ONE piece of media / one emoji — they say nothing about rich messages in general.
_MEDIA_PROBLEMS = (
    "document_invalid", "photo_invalid", "video_invalid", "media_invalid", "animation_invalid",
    "wrong file identifier", "wrong remote file", "failed to get http url content",
    "wrong type of the web page content", "file_id", "wrong file_id", "file is too big",
)


def is_emoji_error(err: "BotApiError") -> bool:
    return "emoji" in err.description.lower()


class _Breaker:
    """Opens after repeated rich-specific failures; closes again after a cool-down."""

    THRESHOLD = 5
    COOLDOWN = 300

    def __init__(self) -> None:
        self.failures = 0
        self.open_until = 0.0
        self.dead = False
        self.logged = 0

    def allow(self) -> bool:
        return not self.dead and time.time() >= self.open_until

    def reset(self) -> None:
        self.failures, self.open_until, self.dead = 0, 0.0, False

    def ok(self) -> None:
        self.failures = 0

    def fail(self, err: BotApiError) -> None:
        desc = err.description.lower()
        if any(p in desc for p in _CHAT_PROBLEMS) or any(p in desc for p in _MEDIA_PROBLEMS):
            return                                  # not a rich problem
        if "emoji" in desc:
            return                                  # handled by the emoji retry
        if err.code == 404 or "method not found" in desc or "unknown method" in desc:
            if not self.dead:
                LOGGER.warning(
                    "[rich] this Bot API server has no sendRichMessage (%s) — "
                    "rich messages are OFF; the bot keeps working in classic mode.", err
                )
            self.dead = True
            return
        self.failures += 1
        if self.logged < 8:
            self.logged += 1
            LOGGER.warning(f"[rich] request rejected: {err}")
        if self.failures >= self.THRESHOLD:
            self.open_until = time.time() + self.COOLDOWN
            self.failures = 0
            LOGGER.warning(
                f"[rich] {self.THRESHOLD} failures in a row — pausing rich messages for "
                f"{self.COOLDOWN // 60} min (classic mode meanwhile)"
            )


_breaker = _Breaker()


# ═════════════════════════════════════════════════════════════════════════════
# HTTP transport
# ═════════════════════════════════════════════════════════════════════════════

_http = None


def _client():
    global _http
    if _http is None:
        import httpx

        timeout = httpx.Timeout(30.0, connect=10.0, read=60.0)
        try:
            _http = httpx.AsyncClient(http2=True, timeout=timeout)
        except Exception:  # noqa: BLE001  (h2 not installed)
            _http = httpx.AsyncClient(timeout=timeout)
    return _http


def _base_url() -> str:
    return str(_cfg("BOT_API_URL", "https://api.telegram.org")).rstrip("/")


async def api(method: str, payload: dict | None = None, *, uploads: rt.Uploads | None = None) -> Any:
    """Call a Bot API method.  Returns ``result`` or raises BotApiError."""
    import httpx

    url = f"{_base_url()}/bot{config.BOT_TOKEN}/{method}"
    payload = {k: v for k, v in (payload or {}).items() if v is not None}

    for attempt in range(3):
        try:
            if uploads:
                data = {
                    k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                    for k, v in payload.items()
                }
                files = {}
                for name, path in uploads.files:
                    with open(path, "rb") as fh:
                        files[name] = (os.path.basename(path), fh.read())
                resp = await _client().post(url, data=data, files=files, timeout=180)
            else:
                resp = await _client().post(url, json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            if attempt < 2:
                await asyncio.sleep(1 + attempt)
                continue
            raise BotApiError(0, f"connection failed: {type(e).__name__}") from None
        except httpx.TimeoutException:
            # The request may have been delivered — never blindly retry a send.
            raise BotApiError(0, "timeout (delivery unknown)") from None
        except OSError as e:
            raise BotApiError(0, f"file error: {e}") from None

        try:
            body = resp.json()
        except ValueError:
            raise BotApiError(resp.status_code, "non-JSON response") from None

        if body.get("ok"):
            return body.get("result")

        params = body.get("parameters") or {}
        err = BotApiError(
            int(body.get("error_code") or resp.status_code),
            str(body.get("description") or ""),
            params.get("retry_after"),
        )
        if err.code == 429 and attempt < 2:
            await asyncio.sleep(min(int(err.retry_after or 1) + 1, 20))
            continue
        raise err
    raise BotApiError(0, "gave up")


# ═════════════════════════════════════════════════════════════════════════════
# Which messages are rich (so edits go the right way)
# ═════════════════════════════════════════════════════════════════════════════

_RICH_IDS: "OrderedDict[tuple[int, int], bool]" = OrderedDict()
_RICH_IDS_MAX = 30_000


def _mark(chat_id, message_id) -> None:
    try:
        _RICH_IDS[(int(chat_id), int(message_id))] = True
        while len(_RICH_IDS) > _RICH_IDS_MAX:
            _RICH_IDS.popitem(last=False)
    except (TypeError, ValueError):
        pass


def is_rich_message(chat_id, message_id) -> bool:
    try:
        return (int(chat_id), int(message_id)) in _RICH_IDS
    except (TypeError, ValueError):
        return False


# ═════════════════════════════════════════════════════════════════════════════
# RichSent — what send/edit return
# ═════════════════════════════════════════════════════════════════════════════

def _extract_media(result: dict | None) -> dict | None:
    """First photo/video/animation of a sent rich message -> {'kind', 'file_id'}."""
    try:
        blocks = ((result or {}).get("rich_message") or {}).get("blocks") or []
    except AttributeError:
        return None

    def walk(items):
        for b in items:
            if not isinstance(b, dict):
                continue
            kind = b.get("type")
            if kind == "photo":
                sizes = b.get("photo") or []
                if sizes:
                    return {"kind": "photo", "file_id": sizes[-1].get("file_id")}
            elif kind in ("video", "animation"):
                m = b.get(kind) or {}
                if m.get("file_id"):
                    return {"kind": kind, "file_id": m["file_id"]}
            for key in ("blocks",):
                if isinstance(b.get(key), list):
                    found = walk(b[key])
                    if found:
                        return found
        return None

    return walk(blocks)


class RichSent:
    """
    Stand-in for ``pyrogram.types.Message`` for messages sent as rich messages.

    Supports what the bot's code does with a sent message: ``.id``, ``.chat.id``,
    ``.edit_text()``, ``.delete()``, ``.reply_text()``, ``.edit_reply_markup()``.
    Media attributes are explicitly ``None`` so ``getattr(msg, "photo", None)``
    style checks behave exactly like on a text message.
    """

    text = caption = photo = video = animation = document = audio = voice = None
    sticker = from_user = reply_to_message = reply_markup = entities = date = None
    rich = True

    def __init__(self, client, chat_id, message_id, blocks=None, media=None, thread_id=None):
        self._client = client
        self.id = self.message_id = int(message_id)
        self.chat = SimpleNamespace(id=int(chat_id), type=None, title=None)
        self.message_thread_id = thread_id
        self.blocks = blocks or []
        self.media = media            # {'kind': ..., 'file_id': ...} or None

    def __bool__(self) -> bool:
        return True

    def __repr__(self) -> str:
        return f"<RichSent chat={self.chat.id} id={self.id}>"

    # -- editing -------------------------------------------------------------
    async def edit_blocks(self, blocks: list[dict], uploads: rt.Uploads | None = None,
                          media_keep: dict | None = None) -> "RichSent":
        result = await edit_rich(self.chat.id, self.id, blocks, uploads=uploads)
        self.blocks = blocks
        found = _extract_media(result if isinstance(result, dict) else None)
        self.media = found or media_keep or self.media
        return self

    async def edit_text(self, text: str, parse_mode=None, reply_markup=None, **_kw):
        blocks = build_blocks(text, reply_markup)
        return await self.edit_blocks(blocks)

    edit = edit_text

    async def edit_reply_markup(self, reply_markup=None):
        body = [b for b in self.blocks if b.get("type") != "buttons"]
        if reply_markup is not None:
            body += rt.markup_to_blocks(reply_markup, styles=button_styles(), icon_alt=icon_alt)
        return await self.edit_blocks(body)

    # -- other helpers -------------------------------------------------------
    async def delete(self, revoke: bool = True) -> bool:
        return await self._client.delete_messages(self.chat.id, self.id)

    async def reply_text(self, text: str, quote: bool = True, parse_mode=None,
                         reply_markup=None, **kw):
        if quote:
            kw.setdefault("reply_to_message_id", self.id)
        return await self._client.send_message(
            self.chat.id, text, parse_mode=parse_mode, reply_markup=reply_markup, **kw
        )

    reply = reply_text


# ═════════════════════════════════════════════════════════════════════════════
# Building + sending
# ═════════════════════════════════════════════════════════════════════════════

def _upgrade_emoji(text: str) -> str:
    try:
        from ShizuMusic.utils import emoji as _em
        return _em.upgrade_html(text) if _em.has_custom_emoji() else text
    except Exception:  # noqa: BLE001
        return text


def build_blocks(text: str, reply_markup=None) -> list[dict]:
    """Classic HTML text (+ optional inline keyboard) -> validated rich blocks."""
    blocks = rt.html_to_blocks(_upgrade_emoji(text))
    if reply_markup is not None:
        blocks += rt.markup_to_blocks(reply_markup, styles=button_styles(), icon_alt=icon_alt)
    return rt.validate(blocks)


async def send_rich(
    chat_id,
    blocks: list[dict],
    *,
    client=None,
    uploads: rt.Uploads | None = None,
    reply_to: int | None = None,
    thread_id: int | None = None,
    silent: bool | None = None,
    protect: bool | None = None,
    effect_id: str | None = None,
    ephemeral: dict | None = None,
) -> RichSent:
    """Send a rich message.  Raises BotApiError / RichUnsupported."""
    if not rich_enabled():
        raise BotApiError(0, "rich messages are paused")
    blocks = _prepare(blocks)
    rt.validate(blocks)
    payload = {
        "chat_id": chat_id,
        "rich_message": {"blocks": blocks},
        "message_thread_id": thread_id,
        "disable_notification": True if silent else None,
        "protect_content": True if protect else None,
        "message_effect_id": effect_id,
        "reply_parameters": (
            {"message_id": int(reply_to), "allow_sending_without_reply": True}
            if reply_to else None
        ),
        "ephemeral_message_parameters": ephemeral,
    }
    try:
        try:
            result = await api("sendRichMessage", payload, uploads=uploads)
        except BotApiError as e:
            if not (is_emoji_error(e) and rt.has_custom_emoji(blocks)):
                raise
            _emoji_rejected(blocks, e.description)  # retry ONCE with plain emoji
            blocks = rt.strip_custom_emoji(blocks)
            payload["rich_message"] = {"blocks": blocks}
            result = await api("sendRichMessage", payload, uploads=uploads)
        else:
            _emoji_ok(blocks)
    except BotApiError as e:
        _breaker.fail(e)
        raise
    _breaker.ok()

    mid = (result or {}).get("message_id") or 0
    cid = ((result or {}).get("chat") or {}).get("id", chat_id)
    if not ephemeral and mid:
        _mark(cid, mid)
    return RichSent(client, cid, mid, blocks, _extract_media(result), thread_id)


async def edit_rich(chat_id, message_id, blocks: list[dict], *, uploads=None):
    """``editMessageText`` with ``rich_message``.  'Not modified' counts as success."""
    blocks = _prepare(blocks)
    rt.validate(blocks)
    payload = {
        "chat_id": chat_id,
        "message_id": int(message_id),
        "rich_message": {"blocks": blocks},
    }
    try:
        try:
            result = await api("editMessageText", payload, uploads=uploads)
        except BotApiError as e:
            if not (is_emoji_error(e) and rt.has_custom_emoji(blocks)):
                raise
            _emoji_rejected(blocks, e.description)
            payload["rich_message"] = {"blocks": rt.strip_custom_emoji(blocks)}
            result = await api("editMessageText", payload, uploads=uploads)
        else:
            _emoji_ok(blocks)
    except BotApiError as e:
        if e.not_modified:
            return None
        _breaker.fail(e)
        raise
    _breaker.ok()
    _mark(chat_id, message_id)
    return result


# ── ephemeral replies (Bot API 10.2 / 10.4) ───────────────────────────────────

async def reply_ephemeral(cbq, blocks: list[dict]) -> bool:
    """
    Show `blocks` only to the user who tapped a button (no chat spam).
    Returns False when disabled / not possible — the caller then falls back.
    """
    if not (_flag("EPHEMERAL_REPLIES", 0) and rich_enabled()):
        return False
    try:
        chat_id = cbq.message.chat.id
        await send_rich(
            chat_id, blocks, client=getattr(cbq, "_client", None),
            ephemeral={"callback_query_id": str(cbq.id)},
        )
    except Exception as e:  # noqa: BLE001
        LOGGER.info(f"[rich] ephemeral reply not available ({e}) — falling back")
        return False
    try:
        await cbq.answer()
    except Exception:  # noqa: BLE001
        pass
    return True


# ═════════════════════════════════════════════════════════════════════════════
# Client wrapper — upgrades every text message in the bot
# ═════════════════════════════════════════════════════════════════════════════

def _is_html(parse_mode) -> bool:
    if parse_mode is None:
        return True
    name = str(getattr(parse_mode, "name", parse_mode)).lower()
    return name in ("html", "default")


def _reply_target(kwargs: dict) -> int | None:
    rid = kwargs.get("reply_to_message_id")
    if rid:
        return int(rid)
    rp = kwargs.get("reply_parameters")
    mid = getattr(rp, "message_id", None) if rp is not None else None
    return int(mid) if mid else None


def install(client) -> None:
    """Wrap ``client.send_message`` / ``client.edit_message_text`` (call once)."""
    orig_send = client.send_message
    orig_edit = client.edit_message_text

    async def send_message(chat_id, text=None, *args, **kwargs):
        classic = lambda: orig_send(chat_id, text, *args, **kwargs)  # noqa: E731
        markup = kwargs.get("reply_markup")
        if (
            args or not text or not isinstance(text, str)
            or not rich_enabled()
            or not _is_html(kwargs.get("parse_mode"))
            or kwargs.get("entities")
            or kwargs.get("business_connection_id")
            or (markup is not None and not hasattr(markup, "inline_keyboard"))
        ):
            return await classic()
        try:
            blocks = build_blocks(text, markup)
        except rt.RichUnsupported as e:
            LOGGER.debug(f"[rich] classic fallback: {e}")
            return await classic()
        if not custom_emoji_allowed() and prefer_premium() and rt.has_custom_emoji(blocks):
            return await classic()          # classic keeps the premium emoji + coloured buttons
        try:
            return await send_rich(
                chat_id, blocks, client=client,
                reply_to=_reply_target(kwargs),
                thread_id=kwargs.get("message_thread_id"),
                silent=kwargs.get("disable_notification"),
                protect=kwargs.get("protect_content"),
                effect_id=kwargs.get("message_effect_id"),
            )
        except BotApiError as e:
            if e.unknown_delivery:
                raise           # it may have been delivered: never send a duplicate
            return await classic()
        except rt.RichUnsupported:
            return await classic()

    async def edit_message_text(chat_id=None, message_id=None, text=None, *args, **kwargs):
        classic = lambda: orig_edit(chat_id, message_id, text, *args, **kwargs)  # noqa: E731
        markup = kwargs.get("reply_markup")
        eligible = (
            not args and isinstance(text, str) and text and chat_id is not None
            and message_id is not None and rich_enabled()
            and _is_html(kwargs.get("parse_mode")) and not kwargs.get("entities")
            and (markup is None or hasattr(markup, "inline_keyboard"))
        )
        if not eligible:
            return await classic()

        async def rich_edit():
            blocks = build_blocks(text, markup)
            await edit_rich(chat_id, message_id, blocks)
            return RichSent(client, chat_id, message_id, blocks)

        if is_rich_message(chat_id, message_id):
            try:
                return await rich_edit()
            except (BotApiError, rt.RichUnsupported) as e:
                LOGGER.debug(f"[rich] edit fell back to classic: {e}")
                return await classic()

        # Unknown message (e.g. sent before a restart): classic first, and if Telegram
        # refuses because it is actually a rich message, retry once as rich.
        try:
            return await classic()
        except Exception as first:  # noqa: BLE001
            if type(first).__name__ in ("MessageNotModified", "FloodWait"):
                raise
            try:
                return await rich_edit()
            except Exception:  # noqa: BLE001
                raise first

    client.send_message = send_message
    client.edit_message_text = edit_message_text
    LOGGER.info(
        "[rich] automatic rich messages %s (button styles: %s)",
        "ON" if _runtime_on else "OFF", "on" if button_styles() else "off",
    )
