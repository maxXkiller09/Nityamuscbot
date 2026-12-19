"""
Kurigram / Pyrogram signature compatibility.

Why this exists
───────────────
Newer Kurigram builds removed or renamed several long-standing keyword
arguments.  Your own log shows the result:

    [search] could not show results:
    Message.edit_text() got an unexpected keyword argument 'disable_web_page_preview'

and because many call sites wrap the call in ``except Exception: return None`` the
failure was completely silent (status messages that never update, etc.).

``adapt_kwargs(func, kwargs)`` looks at the *real* signature of the function that
is about to be called and rewrites the legacy arguments:

    disable_web_page_preview=True  ->  link_preview_options=LinkPreviewOptions(is_disabled=True)
    reply_to_message_id=123        ->  reply_parameters=ReplyParameters(message_id=123)

If the function still understands the old name nothing is touched, so this is safe
on every Pyrogram / Kurigram version.  ``install(client)`` applies it to the client
methods and to the ``Message`` / ``CallbackQuery`` helper methods once, at start-up.
"""

from __future__ import annotations

import functools
import inspect
import logging

LOGGER = logging.getLogger(__name__)

# Client methods that may receive the legacy kwargs.
_CLIENT_METHODS = (
    "send_message", "edit_message_text", "send_photo", "send_video",
    "send_animation", "send_document", "send_audio", "edit_message_caption",
    "copy_message", "send_media_group",
)
# Message / CallbackQuery helper methods.
_MESSAGE_METHODS = (
    "reply_text", "edit_text", "reply", "edit", "reply_photo", "reply_video",
    "reply_animation", "reply_document", "reply_audio", "edit_caption",
)
_CALLBACK_METHODS = ("edit_message_text", "edit_message_caption")


def _accepts(func, name: str) -> bool:
    """True when `func` has a parameter called `name` (or takes **kwargs)."""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return True  # cannot tell -> do not rewrite
    # A bare **kwargs does NOT count: we cannot know that it forwards the name
    # to a function that understands it, so we prefer the modern spelling.
    return name in params


def _lpo(disabled: bool):
    try:
        from pyrogram.types import LinkPreviewOptions  # type: ignore
        return LinkPreviewOptions(is_disabled=bool(disabled))
    except Exception:  # noqa: BLE001
        return None


def _reply_params(message_id):
    try:
        from pyrogram.types import ReplyParameters  # type: ignore
        return ReplyParameters(message_id=int(message_id))
    except Exception:  # noqa: BLE001
        return None


def adapt_kwargs(func, kwargs: dict, *, make_lpo=_lpo, make_reply=_reply_params) -> dict:
    """Return a copy of `kwargs` rewritten for the signature of `func`."""
    out = dict(kwargs)

    if "disable_web_page_preview" in out and not _accepts(func, "disable_web_page_preview"):
        disabled = out.pop("disable_web_page_preview")
        if _accepts(func, "link_preview_options") and "link_preview_options" not in out:
            opt = make_lpo(disabled)
            if opt is not None:
                out["link_preview_options"] = opt

    if "reply_to_message_id" in out and not _accepts(func, "reply_to_message_id"):
        mid = out.pop("reply_to_message_id")
        if mid and _accepts(func, "reply_parameters") and "reply_parameters" not in out:
            rp = make_reply(mid)
            if rp is not None:
                out["reply_parameters"] = rp

    return out


def wrap(func):
    """Wrap an async callable so legacy kwargs are adapted on every call."""
    if getattr(func, "_shizu_compat", False):
        return func

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        return await func(*args, **adapt_kwargs(func, kwargs))

    wrapper._shizu_compat = True  # type: ignore[attr-defined]
    return wrapper


def install_subprocess_patch() -> bool:
    """
    pytgcalls runs ``ffprobe`` and then calls ``.kill()`` on it.  If the process has already
    exited, Python 3.11 raises ProcessLookupError from ``kill()`` — and that exception replaces
    the real result, so the whole ``play()`` fails.  Killing a dead process is a no-op by
    definition, so ``Process.kill / terminate / send_signal`` now swallow that one error.
    """
    from asyncio import subprocess as _sp

    patched = False
    for name in ("kill", "terminate", "send_signal"):
        orig = getattr(_sp.Process, name, None)
        if orig is None or getattr(orig, "_shizu_safe", False):
            continue

        def make(fn):
            @functools.wraps(fn)
            def safe(self, *a, **k):
                try:
                    return fn(self, *a, **k)
                except ProcessLookupError:
                    return None
            safe._shizu_safe = True  # type: ignore[attr-defined]
            return safe

        setattr(_sp.Process, name, make(orig))
        patched = True
    return patched


def install(client) -> None:
    install_subprocess_patch()
    """Patch the client instance and the Message / CallbackQuery classes (idempotent)."""
    for name in _CLIENT_METHODS:
        orig = getattr(client, name, None)
        if orig is not None and inspect.iscoroutinefunction(orig):
            setattr(client, name, wrap(orig))

    try:
        from pyrogram.types import CallbackQuery, Message  # type: ignore
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[compat] pyrogram types unavailable: {e}")
        return

    for cls, names in ((Message, _MESSAGE_METHODS), (CallbackQuery, _CALLBACK_METHODS)):
        for name in names:
            orig = getattr(cls, name, None)
            if orig is not None and inspect.iscoroutinefunction(orig):
                setattr(cls, name, wrap(orig))
    LOGGER.info("[compat] legacy-kwarg adapter active")
