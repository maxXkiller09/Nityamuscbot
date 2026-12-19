# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------

import logging
import logging.handlers
import sys
import time

from pyrogram import Client
from pyrogram.enums import ParseMode
from pytgcalls import PyTgCalls

import config

# ── Logging ───────────────────────────────────────────────────────────────────
# Windows consoles default to cp1252 and crash on emoji / small-caps text.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

logging.basicConfig(
    format="[%(asctime)s - %(levelname)s] - %(name)s - %(message)s",
    datefmt="%d-%b-%y %H:%M:%S",
    handlers=[
        # 5 MB per file, 3 old files kept -> never more than ~20 MB of logs
        logging.handlers.RotatingFileHandler(
            "log.txt", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        ),
        logging.StreamHandler(),
    ],
    level=logging.INFO,
)
logging.getLogger("pyrogram").setLevel(logging.ERROR)
logging.getLogger("pytgcalls").setLevel(logging.ERROR)
logging.getLogger("werkzeug").setLevel(logging.ERROR)

LOGGER         = logging.getLogger(__name__)

# Heroku (apt buildpack): ffmpeg/ffprobe fail to start because libpulsecommon sits in a folder that
# is not on LD_LIBRARY_PATH -> every song fails.  Fix the path and verify, before anything plays.
try:
    from ShizuMusic.utils.envfix import ensure_ffmpeg_works as _ensure_ffmpeg
    FFMPEG_OK, FFMPEG_MSG = _ensure_ffmpeg()
except Exception as _e:  # noqa: BLE001  (never block start-up on a diagnostic)
    FFMPEG_OK, FFMPEG_MSG = True, f"check skipped: {_e}"
bot_start_time = time.time()

# Set to False by __main__ when the assistant account cannot log in (e.g. SESSION_REVOKED).  The bot, the
# mini app and the commands keep running; only voice-chat playback is unavailable until it is fixed.
ASSISTANT_READY = True
ASSISTANT_ERROR = ""

# ── Bot client ────────────────────────────────────────────────────────────────
bot = Client(
    config.SESSION_NAME,
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    bot_token=config.BOT_TOKEN,
    parse_mode=ParseMode.DEFAULT,
    in_memory=True,
)

# ── Assistant (userbot) for voice chats ───────────────────────────────────────
assistant = Client(
    "assistant",
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    session_string=config.STRING_SESSION,
    in_memory=True,
)

# ── PyTgCalls ─────────────────────────────────────────────────────────────────
call_py = PyTgCalls(assistant)

# ── Custom (premium) emoji ────────────────────────────────────────────────────
# Fill the IDs in ShizuMusic/utils/emoji.py — every message the bot sends is
# upgraded automatically. Imported last so the clients above already exist.
from ShizuMusic.utils.emoji import install as _install_custom_emoji  # noqa: E402
from ShizuMusic.utils.compat import install as _install_compat  # noqa: E402
from ShizuMusic.utils.rich import install as _install_rich  # noqa: E402

# ORDER MATTERS (innermost -> outermost):
#   compat  adapts legacy kwargs (disable_web_page_preview, reply_to_message_id)
#   emoji   custom/premium emoji for the classic path
#   rich    sends every text message as a Rich Message, classic path as fallback
_install_compat(bot)
_install_custom_emoji(bot)
_install_rich(bot)
