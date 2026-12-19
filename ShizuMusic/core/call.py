# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio

from pytgcalls import filters as fl
from ntgcalls import TelegramServerError
from pytgcalls.exceptions import NoActiveGroupCall
from pytgcalls.types import (
    ChatUpdate,
    StreamEnded,
)

from ShizuMusic import LOGGER, bot, call_py
from ShizuMusic.core.queue import clear_queue, peek_current, pop_current, queue_size

# Substrings that mean "the assistant is not in a voice chat" (after lower-casing
# and removing spaces / underscores).
_DEAD_HINTS = ("connectionnotfound", "notincall", "noactive", "notfound", "groupcallnotfound")


def _is_not_in_call(exc: Exception) -> bool:
    text = (type(exc).__name__ + str(exc)).lower().replace("_", "").replace(" ", "")
    return any(h in text for h in _DEAD_HINTS)


async def leave_vc(chat_id: int) -> None:
    """
    Leave the voice chat, wipe the queue / autoplay / loop state and delete the
    player + queue posts of this chat.
    """

    # Stop autoplay when leaving VC
    try:
        from ShizuMusic.core.autoplay import stop_autoplay
        stop_autoplay(chat_id)
    except Exception:
        pass

    dropped = clear_queue(chat_id)

    try:
        from ShizuMusic.core.player import cleanup_chat
        await cleanup_chat(chat_id, dropped)
    except Exception as e:
        LOGGER.warning(f"Leave VC cleanup error: {e}")

    try:
        await call_py.leave_call(chat_id)

    except NoActiveGroupCall:
        pass

    except TelegramServerError as e:
        LOGGER.error(f"Leave VC TelegramServerError: {e}")

    except Exception as e:
        if _is_not_in_call(e):
            LOGGER.debug(f"Leave VC: already out of the call ({e})")
        else:
            LOGGER.error(f"Leave VC Error: {e}")


# ═════════════════════════════════════════════════════════════════════════════
# SESSION LOSS — the assistant left / was kicked / the voice chat was closed
# ═════════════════════════════════════════════════════════════════════════════
#
# BUG FIX: previously nothing listened for these events. If the assistant dropped
# out of the voice chat (admin ended the VC, assistant removed, Telegram dropped
# the connection …) the queue and the "Now playing" post stayed forever and the
# bot kept claiming a song was playing. Now the session is cleaned up and the
# chat is told.

def has_session(chat_id: int) -> bool:
    """True if the bot thinks something is playing / queued in this chat."""
    try:
        from ShizuMusic.core.player import _player_messages
        return queue_size(chat_id) > 0 or chat_id in _player_messages
    except Exception:
        return queue_size(chat_id) > 0


async def vc_alive(chat_id: int):
    """True = assistant is in the call · False = it is not · None = could not tell."""
    fn = getattr(call_py, "played_time", None)
    if fn is None:
        return None
    try:
        await fn(chat_id)
        return True
    except Exception as e:
        return False if _is_not_in_call(e) else None


async def _announce(chat_id: int, text: str, ttl: int = 30) -> None:
    try:
        m = await bot.send_message(chat_id, text, parse_mode="html", disable_web_page_preview=True)
    except Exception:
        return

    async def _later():
        await asyncio.sleep(ttl)
        try:
            await m.delete()
        except Exception:
            pass

    asyncio.create_task(_later())


async def session_lost(chat_id: int, reason: str = "") -> bool:
    """
    Clear a chat whose voice-chat session is gone. Safe to call any time:
    it does nothing if there is no session or the assistant is actually still in the call.
    """
    from ShizuMusic.core.player import chat_lock

    async with chat_lock(chat_id):
        if not has_session(chat_id):
            return False
        if await vc_alive(chat_id) is True:      # false alarm
            return False
        LOGGER.warning(f"[VC] session lost in {chat_id} ({reason or 'unknown'}) — cleaning up")
        await leave_vc(chat_id)

    await _announce(
        chat_id,
        "<b>❍ The assistant left the voice chat</b>\n"
        "The session was cleared. Use <code>/play song name</code> to start again.",
    )
    return True


def _loss_mask():
    status = getattr(ChatUpdate, "Status", None)
    if status is None:
        return None
    mask = None
    for name in ("KICKED", "LEFT_GROUP", "CLOSED_VOICE_CHAT", "DISCARDED_CALL", "LEFT_CALL", "BANNED"):
        flag = getattr(status, name, None)
        if flag is not None:
            mask = flag if mask is None else (mask | flag)
    return mask


_LOSS_MASK = _loss_mask()


async def on_chat_update(_: object, update: ChatUpdate) -> None:
    if not isinstance(update, ChatUpdate):
        return
    try:
        status = getattr(update, "status", None)
        if _LOSS_MASK is not None and status is not None:
            try:
                if not (status & _LOSS_MASK):
                    return
            except TypeError:
                pass
        await session_lost(update.chat_id, str(status))
    except Exception as e:
        LOGGER.warning(f"[VC] chat-update handler error: {e}")


try:
    if _LOSS_MASK is not None:
        call_py.on_update(fl.chat_update(_LOSS_MASK))(on_chat_update)
    else:  # unknown enum layout in this py-tgcalls build -> unfiltered, checked inside
        call_py.on_update()(on_chat_update)
except Exception as _e:  # pragma: no cover
    LOGGER.error(f"[VC] could not register chat-update handler: {_e}")


@call_py.on_update(fl.stream_end())
async def on_stream_end(_: object, update: StreamEnded) -> None:
    """Song finished — see _handle_stream_end. Errors can never leave a ghost session behind."""
    chat_id = update.chat_id
    try:
        await _handle_stream_end(chat_id)
    except Exception as e:
        LOGGER.error(f"Stream-end error in {chat_id}: {e}")
        try:
            from ShizuMusic.core.player import play_song

            if await vc_alive(chat_id) is True and peek_current(chat_id):
                try:
                    await play_song(chat_id, None, None)      # one more try
                except Exception:
                    await leave_vc(chat_id)
            else:
                await session_lost(chat_id, "stream-end error")
        except Exception as e2:
            LOGGER.error(f"Stream-end recovery failed in {chat_id}: {e2}")


async def _handle_stream_end(chat_id: int) -> None:
    """
    Song finished:
      1. loop mode  -> play the same song again (same player post)
      2. otherwise  -> next song in the queue (a brand-new player post)
      3. queue empty -> AutoPlay refetch, or leave the VC
    """
    from ShizuMusic.core.player import chat_lock, get_loop, play_song, set_loop

    async with chat_lock(chat_id):

        # ── Loop ──────────────────────────────────────────────────────────────
        loop = get_loop(chat_id)
        current = peek_current(chat_id)
        if current and loop != 0:
            if loop > 0:
                set_loop(chat_id, loop - 1)
            try:
                await play_song(chat_id, None, current, replay=True, _locked=True)
            except Exception as e:
                LOGGER.error(f"Loop replay error: {e}")
                raise
            return

        # ── Remove the finished song ──────────────────────────────────────────
        done = pop_current(chat_id)
        if done:
            try:
                msg = done.pop("queue_msg", None)
                if msg:
                    await msg.delete()
            except Exception:
                pass

        # ── AutoPlay refetch check ────────────────────────────────────────────
        try:
            from ShizuMusic.core.autoplay import is_autoplay, maybe_refetch

            if is_autoplay(chat_id):
                asyncio.create_task(maybe_refetch(chat_id, "🔁 AutoPlay", 0))
        except Exception as ap_err:
            LOGGER.warning(f"[AutoPlay] Refetch Check Error: {ap_err}")

        await asyncio.sleep(1)

        # ── AutoPlay may still be fetching when the queue runs dry ────────────
        if not peek_current(chat_id):
            try:
                from ShizuMusic.core.autoplay import _autoplay_fetching, is_autoplay, maybe_refetch

                if is_autoplay(chat_id):
                    for _ in range(20):
                        if peek_current(chat_id):
                            break
                        await asyncio.sleep(1)
                        if not _autoplay_fetching.get(chat_id) and not peek_current(chat_id):
                            await maybe_refetch(chat_id, "🔁 AutoPlay", 0)
                            await asyncio.sleep(3)
                            break
            except Exception:
                pass

        # ── Next song or finish ───────────────────────────────────────────────
        try:
            # play_song with an empty queue ends the session (leaves VC, cleans posts)
            await play_song(chat_id, None, None, _locked=True)

        except (NoActiveGroupCall, TelegramServerError) as e:
            LOGGER.error(f"Next Song VC Error: {e}")
            raise

        except Exception as e:
            LOGGER.error(f"Next Song Error: {e}")
            raise
