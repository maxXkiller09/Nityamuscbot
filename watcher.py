# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio
import os
import time

import config
from ShizuMusic import LOGGER

_MAX_AGE = 3 * 3600      # delete downloads older than 3h that are not queued
_INTERVAL = 900          # run every 15 min


def _queued_ids() -> set:
    try:
        from ShizuMusic.core.queue import chat_queues
        out = set()
        for q in chat_queues.values():
            for song in q:
                out.add(str(song.get("url", "")))
        return out
    except Exception:
        return set()


def _cleanup_downloads() -> int:
    d = config.DOWNLOAD_DIR
    if not os.path.isdir(d):
        return 0
    queued = " ".join(_queued_ids())
    removed = 0
    now = time.time()
    for name in os.listdir(d):
        fp = os.path.join(d, name)
        try:
            vid = name.rsplit(".", 1)[0]
            if vid in queued or not os.path.isfile(fp):
                continue
            if now - os.path.getmtime(fp) > _MAX_AGE:
                os.remove(fp)
                removed += 1
        except Exception:
            continue

    # Size cap: even a busy bot must not fill the disk between two age cleanups.
    try:
        from ShizuMusic.utils.cachecap import plan_evictions

        files, protected = [], set()
        for name in os.listdir(d):
            fp = os.path.join(d, name)
            if not os.path.isfile(fp):
                continue
            files.append((fp, os.path.getsize(fp), os.path.getmtime(fp)))
            if name.rsplit(".", 1)[0] in queued:
                protected.add(fp)
        for fp in plan_evictions(files, config.DOWNLOAD_CACHE_MB * 1024 * 1024, protected):
            try:
                os.remove(fp)
                removed += 1
            except Exception:
                pass
    except Exception as e:
        LOGGER.warning(f"[watchdog] cache cap check failed: {e}")
    return removed


async def watchdog() -> None:
    """Background housekeeping: removes stale downloaded files. Never crashes."""
    while True:
        try:
            await asyncio.sleep(_INTERVAL)
            n = await asyncio.to_thread(_cleanup_downloads)
            if n:
                LOGGER.info(f"[watchdog] removed {n} stale download(s)")
            try:
                from ShizuMusic.utils.thumbnail import cleanup_old_banners
                await asyncio.to_thread(cleanup_old_banners)
            except Exception:
                pass
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOGGER.warning(f"[watchdog] error: {e}")


_HEALTH_INTERVAL = 25     # seconds between voice-chat health checks
_HEALTH_STRIKES = 2       # consecutive "not in call" results before a session is cleared
_HEALTH_GRACE = 12        # ignore songs that started less than this many seconds ago


async def vc_health_loop() -> None:
    """
    Safety net for ghost sessions: if the assistant is no longer in the voice chat
    but the bot still shows a song as playing (missed event, silent disconnect…),
    clear the session and tell the chat. Never crashes.
    """
    strikes: dict[int, int] = {}
    while True:
        try:
            await asyncio.sleep(_HEALTH_INTERVAL)

            from ShizuMusic.core.call import session_lost, vc_alive
            from ShizuMusic.core.player import chat_lock, get_position, is_paused
            from ShizuMusic.core.queue import chat_queues

            for chat_id in list(chat_queues):
                if not chat_queues.get(chat_id):
                    strikes.pop(chat_id, None)
                    continue
                if chat_lock(chat_id).locked():          # a song is being started / changed
                    continue
                if not is_paused(chat_id) and get_position(chat_id) < _HEALTH_GRACE:
                    continue                              # just started (or still downloading)

                if await vc_alive(chat_id) is False:
                    strikes[chat_id] = strikes.get(chat_id, 0) + 1
                else:
                    strikes.pop(chat_id, None)

                if strikes.get(chat_id, 0) >= _HEALTH_STRIKES:
                    strikes.pop(chat_id, None)
                    await session_lost(chat_id, "health check")

            for chat_id in list(strikes):
                if chat_id not in chat_queues:
                    strikes.pop(chat_id, None)

        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOGGER.warning(f"[vc-health] error: {e}")


# ═════════════════════════════════════════════════════════════════════════════
# AUTO-LEAVE — nobody is listening any more
# ═════════════════════════════════════════════════════════════════════════════

_LEAVE_CHECK_INTERVAL = 30


async def auto_leave_loop() -> None:
    """
    If the voice chat has had no listeners (only the assistant) for AUTO_LEAVE_SECONDS,
    clear the session and leave, so the bot doesn't stream to an empty room all night.
    Needs py-tgcalls' get_participants(); without it the loop quietly does nothing.
    Per chat it can be turned off with /settings.
    """
    empty_since: dict[int, float] = {}
    while True:
        try:
            await asyncio.sleep(_LEAVE_CHECK_INTERVAL)
            if config.AUTO_LEAVE_SECONDS <= 0:
                continue

            from ShizuMusic.core.call import _announce, leave_vc
            from ShizuMusic.core.player import chat_lock
            from ShizuMusic.core.queue import chat_queues
            from ShizuMusic.core.vcinfo import listeners
            from ShizuMusic.utils import chat_settings

            for chat_id in list(chat_queues):
                if not chat_queues.get(chat_id) or chat_lock(chat_id).locked():
                    empty_since.pop(chat_id, None)
                    continue
                st = await chat_settings.aget(chat_id)
                if not st["auto_leave"]:
                    empty_since.pop(chat_id, None)
                    continue

                n = await listeners(chat_id)
                if n is None or n > 0:
                    empty_since.pop(chat_id, None)
                    continue

                since = empty_since.setdefault(chat_id, time.time())
                if time.time() - since >= config.AUTO_LEAVE_SECONDS:
                    empty_since.pop(chat_id, None)
                    LOGGER.info(f"[auto-leave] {chat_id}: nobody listening — leaving")
                    await leave_vc(chat_id)
                    await _announce(
                        chat_id,
                        "<b>❍ Left the voice chat</b>\nNobody was listening. "
                        "Use <code>/play song name</code> to start again.",
                    )

            for chat_id in list(empty_since):
                if chat_id not in chat_queues:
                    empty_since.pop(chat_id, None)

        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOGGER.warning(f"[auto-leave] error: {e}")
