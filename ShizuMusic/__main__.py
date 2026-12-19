# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import asyncio
import importlib
import os
import re
import sys
import threading
import time

import requests
from flask import Flask
from pyrogram import idle
from pyrogram.types import BotCommand

import config
from pyrogram.enums import ParseMode
from ShizuMusic import LOGGER, assistant, bot, call_py
from ShizuMusic.modules import ALL_MODULES
from ShizuMusic.utils.msg import (
    msg_esc,
    msg_heading,
    msg_kv,
    msg_send,
)

ASSISTANT_USERNAME: str = ""

# ── Flask health check ────────────────────────────────────────────────────────

_flask = Flask(__name__)


@_flask.route("/")
def _home():
    return "IshaTunes is running · made by Valriks 💕", 200


@_flask.route("/health")
def _health():
    return "OK", 200


@_flask.route("/status")
def _status():
    """Small JSON status for uptime monitors / dashboards."""
    from flask import jsonify

    try:
        from ShizuMusic import bot_start_time
        from ShizuMusic.core.queue import chat_queues

        active = [q for q in chat_queues.values() if q]
        return jsonify(
            ok=True,
            uptime_seconds=int(time.time() - bot_start_time),
            active_chats=len(active),
            queued_songs=sum(len(q) for q in active),
        ), 200
    except Exception as e:  # never let a monitor ping crash anything
        return jsonify(ok=False, error=str(e)), 200


def _run_flask() -> None:
    _flask.run(host="0.0.0.0", port=config.PORT, use_reloader=False)


# ── Keep-Alive ────────────────────────────────────────────────────────────────

def _keep_alive() -> None:
    url = os.getenv("RENDER_EXTERNAL_URL") or os.getenv("APP_URL")
    if not url:
        LOGGER.info("Keep-alive disabled (no RENDER_EXTERNAL_URL / APP_URL set).")
        return

    # 0.0.0.0 is a bind address, not a destination address. When running
    # locally, ping the Flask server through loopback instead.
    if "0.0.0.0" in url:
        url = url.replace("0.0.0.0", "127.0.0.1")

    while True:
        try:
            requests.get(url, timeout=10)
            LOGGER.info(f"Keep-alive ping sent → {url}")
        except Exception as e:
            LOGGER.warning(f"Keep-alive ping failed: {e}")
        time.sleep(300)


# ── Startup notification ──────────────────────────────────────────────────────


async def _notify_owner(me, assistant_username: str) -> None:
    if not config.LOGGER_ID:
        return

    try:
        content = (
            msg_heading(
                "🎵 IsʜᴀTᴜɴᴇs ꜱᴛᴀʀᴛᴇᴅ 💕"
            )
            + msg_kv([
                (
                    "ʙᴏᴛ",
                    f"@{msg_esc(me.username or 'N/A')}"
                ),
            ])
        )

        await msg_send(
            bot,
            config.LOGGER_ID,
            content,
        )

    except Exception as e:
        LOGGER.warning(
            f"Logger Notification Error : {e}"
        )

# ── Main ──────────────────────────────────────────────────────────────────────


async def _alert_assistant_down(reason: str) -> None:
    """Tell the owner (in Telegram) why playback is off and exactly how to fix it."""
    low = reason.upper()
    if any(k in low for k in ("SESSION_REVOKED", "AUTH_KEY", "SESSION_EXPIRED", "USER_DEACTIVATED")):
        what = ("The assistant account was <b>logged out</b> (its session was terminated — for example by "
                "“Terminate all other sessions” in Telegram).")
    else:
        what = "The assistant account could not start."
    text = (
        "<b>⚠️ Voice-chat playback is OFF</b>\n\n"
        f"{what}\n<code>{reason[:300]}</code>\n\n"
        "<b>Fix:</b>\n"
        "1. On your computer run <code>python tools/gen_session.py</code> and log in with the assistant account.\n"
        "2. Copy the session string it prints into the <code>STRING_SESSION</code> config var.\n"
        "3. Restart the bot.\n\n"
        "<i>The bot, the mini app and all commands stay online meanwhile.</i>"
    )
    try:
        await bot.send_message(config.OWNER_ID, text, parse_mode=ParseMode.HTML)
    except Exception as e:  # noqa: BLE001
        LOGGER.warning(f"Could not alert the owner: {e}")


async def _async_main() -> None:
    """Run the bot, assistant and PyTgCalls on one asyncio event loop."""
    global ASSISTANT_USERNAME

    # 1. MongoDB
    try:
        from ShizuMusic.utils.db import start_mongo
        ok = start_mongo()
        if ok:
            LOGGER.info("MongoDB ready.")
        else:
            LOGGER.warning("MongoDB not connected — continuing without DB.")
    except Exception as e:
        LOGGER.warning(f"MongoDB startup error: {e} — continuing without DB.")

    # 2. Flask (health check + Telegram Mini App at /app)
    try:
        from ShizuMusic import miniapp
        miniapp.setup(_flask, asyncio.get_running_loop())
        LOGGER.info("Mini App routes ready (/app)")
    except Exception as e:
        LOGGER.warning(f"Mini App failed to load: {e}")
    threading.Thread(target=_run_flask, daemon=True).start()
    LOGGER.info(f"Flask health server on port {config.PORT}")

    # 3. Keep-alive ping
    threading.Thread(target=_keep_alive, daemon=True).start()
    LOGGER.info("Keep-alive thread started")

    # 4. Start BOTH Telegram clients asynchronously on THIS loop.
    # This is important: the bot dispatcher, assistant and PyTgCalls must
    # share the same running asyncio loop.
    for attempt in range(10):
        try:
            await bot.start()
            LOGGER.info("Bot client started")
            break
        except Exception as e:
            if "FLOOD_WAIT" in str(e):
                m = re.search(r"(\d+)", str(e))
                wait = min(int(m.group(1)) + 5 if m else 300, 1800)
                LOGGER.warning(
                    f"FLOOD_WAIT — sleeping {wait}s (attempt {attempt + 1}/10)"
                )
                await asyncio.sleep(wait)
            else:
                LOGGER.error(f"Bot start failed: {e}")
                return
    else:
        LOGGER.error("Bot failed to start after 10 attempts")
        return

    try:
        me = await bot.get_me()
        LOGGER.info(f"Bot: @{me.username or me.first_name}")

        # 5. Set bot commands
        try:
            await bot.set_bot_commands([
                BotCommand("start",  "✧ sᴛᴀʀᴛ ᴛʜᴇ ʙᴏᴛ ✧"),
                BotCommand("help",   "✧ ɢᴇᴛ ʜᴇʟᴘ ᴍᴇɴᴜ ✧"),
                BotCommand("play",   "✧ ᴘʟᴀʏ ᴀ sᴏɴɢ ✧"),
                BotCommand("pause",  "✧ ᴘᴀᴜsᴇ ᴘʟᴀʏʙᴀᴄᴋ ✧"),
                BotCommand("resume", "✧ ʀᴇsᴜᴍᴇ ᴘʟᴀʏʙᴀᴄᴋ ✧"),
                BotCommand("skip",   "✧ sᴋɪᴘ sᴏɴɢ ✧"),
                BotCommand("stop",   "✧ sᴛᴏᴘ & ᴄʟᴇᴀʀ ✧"),
                BotCommand("queue",  "✧ sʜᴏᴡ ǫᴜᴇᴜᴇ ✧"),
                BotCommand("loop",   "✧ ʟᴏᴏᴘ sᴏɴɢ ✧"),
                BotCommand("shuffle","✧ sʜᴜғғʟᴇ ǫᴜᴇᴜᴇ ✧"),
                BotCommand("np",     "✧ ɴᴏᴡ ᴘʟᴀʏɪɴɢ ✧"),
                BotCommand("search", "✧ ᴘɪᴄᴋ ғʀᴏᴍ ᴛᴏᴘ ʀᴇsᴜʟᴛs ✧"),
                BotCommand("fav",    "✧ sᴀᴠᴇ ᴛʜɪs sᴏɴɢ ✧"),
                BotCommand("favs",   "✧ ʏᴏᴜʀ ғᴀᴠᴏʀɪᴛᴇs ✧"),
                BotCommand("radio",  "✧ sɪᴍɪʟᴀʀ sᴏɴɢs ɴᴏɴsᴛᴏᴘ ✧"),
                BotCommand("voteskip", "✧ ᴠᴏᴛᴇ ᴛᴏ sᴋɪᴘ ✧"),
                BotCommand("volume", "✧ ᴠᴏʟᴜᴍᴇ ✧"),
                BotCommand("settings", "✧ ᴄʜᴀᴛ sᴇᴛᴛɪɴɢs ✧"),
                BotCommand("ping",   "✧ ʙᴏᴛ sᴛᴀᴛs ✧"),
                BotCommand("repo",   "✧ sᴏᴜʀᴄᴇ ᴍᴜsɪᴄ ʙᴏᴛ ✧"),
            ])
            LOGGER.info("Bot commands set")
        except Exception as e:
            LOGGER.warning(f"Could not set bot commands: {e}")

        # 6. Assistant on the SAME running loop.
        assistant_ok = True
        ASSISTANT_USERNAME = ""
        try:
            if not assistant.is_connected:
                await assistant.start()

            am = await assistant.get_me()
            LOGGER.info(
            f"ASSISTANT CHECK — id={am.id} | "
            f"username=@{am.username or 'none'} | "
            f"is_bot={am.is_bot} | "
            f"name={am.first_name}")
            ASSISTANT_USERNAME = am.username or am.first_name or str(am.id)
            LOGGER.info(
                f"Assistant: {am.first_name} | id={am.id} | "
                f"@{am.username or 'no-username'}"
            )
        except Exception as e:
            # Do NOT exit: Heroku would restart the dyno forever (H10 "App crashed") and the bot, the
            # mini app and every command would be down because ONE account lost its login.
            assistant_ok = False
            import ShizuMusic as _pkg
            _pkg.ASSISTANT_READY, _pkg.ASSISTANT_ERROR = False, str(e)
            LOGGER.error(f"Assistant start failed: {e}")
            LOGGER.error("DEGRADED MODE: the bot, mini app and commands stay online; voice-chat playback is "
                         "disabled until a valid STRING_SESSION is set (python tools/gen_session.py).")
            await _alert_assistant_down(str(e))

        # 7. Start PyTgCalls after assistant is running on this loop.
        if assistant_ok:
            try:
                await call_py.start()
                LOGGER.info("PyTgCalls started")
            except Exception as e:
                LOGGER.error(f"PyTgCalls start failed: {e}")
                return

        # 8. Block middleware — MUST run before plugins load
        try:
            from ShizuMusic.utils.decorators import register_block_middleware
            register_block_middleware()
            LOGGER.info("Block middleware registered")
        except Exception as e:
            LOGGER.warning(f"Block middleware load failed: {e}")

        # 9. Load modules
        for mod in ALL_MODULES:
            try:
                importlib.import_module(f"ShizuMusic.modules.{mod}")
                LOGGER.info(f"Loaded module: {mod}")
            except Exception as e:
                LOGGER.error(f"Failed to load module {mod}: {e}")

        # 10. Stream-end handler
        if assistant_ok:
            try:
                import ShizuMusic.core.call  # noqa: F401
            except Exception as e:
                LOGGER.error(f"Failed to load call handler: {e}")

        # 11. Startup notification runs directly on this same loop.
        if assistant_ok:
            await _notify_owner(me, ASSISTANT_USERNAME)

        # 11b. Save the videos' Telegram file_ids (loaded from MongoDB, missing ones uploaded once, in the
        #      background) so the player post never waits for an upload.
        try:
            from ShizuMusic.utils.media import warm_all
            asyncio.create_task(warm_all())
        except Exception as e:  # noqa: BLE001
            LOGGER.debug(f"media warm-up not started: {e}")

        # 12. Watchdog runs on the same loop (they need the assistant / voice chats).
        if assistant_ok:
            from ShizuMusic.core.watcher import auto_leave_loop, vc_health_loop, watchdog
            asyncio.create_task(watchdog())
            asyncio.create_task(vc_health_loop())
            asyncio.create_task(auto_leave_loop())
            LOGGER.info("Watchdog + voice-chat health check started")
        LOGGER.info("🇮 🇸 🇭 🇦 🇹 🇺 🇳 🇪 🇸 is running" + ("" if assistant_ok else "  (DEGRADED: no assistant)"))

        # Keep the single event loop alive.
        await idle()

    finally:
        # Graceful shutdown — all async clients stop on the same loop.
        try:
            if getattr(call_py, "is_running", False):
                await call_py.stop()
        except Exception:
            pass

        try:
            if assistant.is_connected:
                await assistant.stop()
        except Exception:
            pass

        try:
            if bot.is_connected:
                await bot.stop()
        except Exception:
            pass

        LOGGER.info("✧ ShizuMusic stopped ✧")


if __name__ == "__main__":
    # The Client objects are created at module import time, so keep the same
    # main-thread event loop instead of creating a second loop with asyncio.run().
    loop = asyncio.get_event_loop()
    try:
        loop.run_until_complete(_async_main())
    except KeyboardInterrupt:
        pass
