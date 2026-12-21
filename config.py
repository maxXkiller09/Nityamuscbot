"""
config.py — All environment variables in one place.
Copy sample.env → .env and fill in your values.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ── Required ──────────────────────────────────────────────────────────────────
API_ID          = int(os.environ["API_ID"])
API_HASH        = os.environ["API_HASH"]
BOT_TOKEN       = os.environ["BOT_TOKEN"]
STRING_SESSION  = os.environ["STRING_SESSION"]
MONGO_DB_URL    = os.environ["MONGO_DB_URL"]
OWNER_ID        = int(os.environ["OWNER_ID"])
SUPPORT_GROUP = "https://t.me/Nityamuscbot"
# ── Optional ──────────────────────────────────────────────────────────────────
BOT_NAME         = os.getenv("BOT_NAME", "Nitya Tunes")
BOT_LINK         = os.getenv("BOT_LINK", "https://t.me/Nityamuscbot")
UPDATES_CHANNEL  = os.getenv("UPDATES_CHANNEL", "https://t.me/Nityamuscbot")
LOGGER_ID        = int(os.getenv("LOGGER_ID", "0"))
PING_IMG_URL     = os.getenv("PING_IMG_URL", "https://files.catbox.moe/psyijg.jpg",)
# Public https URL of your Heroku app (no trailing slash) - the Mini App lives at <WEBAPP_URL>/app
WEBAPP_URL       = os.getenv("WEBAPP_URL", "").strip().rstrip("/")
SESSION_NAME     = os.getenv("SESSION_NAME", "IsʜᴀTᴜɴᴇs")
PORT             = int(os.getenv("PORT", 10000))

# ── API config ────────────────────────────────────────────────────────────────
# ShrutiAPI (YouTube downloader).  New URL — the old api.shrutibots.site is being shut down.
# Create / link your key on https://dash.shrutibots.in
SHRUTI_API_URL        = os.environ.get("SHRUTI_API_URL", "https://api.shrutibots.in")
SHRUTI_API_KEY        = os.environ.get("SHRUTI_API_KEY", "")   # empty = ShrutiAPI is never contacted
DOWNLOAD_DIR          = "downloads"
SHRUTI_TOKEN_TIMEOUT  = 10    # seconds — fetch download token
SHRUTI_STREAM_TIMEOUT = 900   # 15 min  — stream long songs

# ── NSFW Moderation API ─────────────────────────────────────────────────────
#NSFW_API_URL = os.getenv("NSFW_API_URL", "https://ai-moderation-api-khyr.onrender.com")
#NSFW_API_KEY = os.getenv("NSFW_API_KEY", "nsfwBad")

# Custom detection thresholds — sent with every /detect/upload call.
#NSFW_THRESHOLDS = {
#    "porn": float(os.getenv("NSFW_THRESHOLD_PORN", "0.7")),
#    "sexy": float(os.getenv("NSFW_THRESHOLD_SEXY", "0.8")),
#}

#── Start ───────────────────────────────────────────────────────────────────────
START_PHOTOS = [
    "https://files.catbox.moe/psyijg.jpg",
]

# ── Videos (replace the banner / start photo) ─────────────────────────────────
# Each entry can be ANY of these:
#   • a local file path       "ShizuMusic/assets/videos/player/snap1.mp4"
#   • a direct https:// link  "https://files.catbox.moe/abc123.mp4"
#   • a Telegram file_id      "BAACAgUAAxkBAAI..."
#
# Easiest: just drop your video files in the folders below — no config needed.
#   ShizuMusic/assets/videos/player/   ← your 8 snap videos (one is picked at random per new song)
#   ShizuMusic/assets/videos/start/    ← the video for the /start page (first file is used)
#
# Or list them here / in .env (PLAYER_VIDEOS=a,b,c  START_VIDEO=...):
START_VIDEO = os.getenv("START_VIDEO", "").strip()
PLAYER_VIDEOS = [v.strip() for v in os.getenv("PLAYER_VIDEOS", "").split(",") if v.strip()]
PLAYER_VIDEOS += [
    # "ShizuMusic/assets/videos/player/snap1.mp4",
    # "ShizuMusic/assets/videos/player/snap2.mp4",
]
VIDEO_DIR_PLAYER = "ShizuMusic/assets/videos/player"
VIDEO_DIR_START  = "ShizuMusic/assets/videos/start"
VIDEO_CACHE_FILE = "video_cache.json"   # remembers Telegram file_ids so a video uploads only once

# ── Limits ────────────────────────────────────────────────────────────────────
def _int_env(name: str, default: int) -> int:
    try:
        return int(str(os.getenv(name, "")).strip() or default)
    except ValueError:
        return default


MAX_DURATION_SECONDS = _int_env("MAX_DURATION_SECONDS", 1800)   # 30 minutes
QUEUE_LIMIT          = _int_env("QUEUE_LIMIT", 20)
COOLDOWN             = _int_env("COOLDOWN", 3)     # seconds between /play per USER

# Leave the voice chat after this many seconds with nobody listening (0 = never).
AUTO_LEAVE_SECONDS = _int_env("AUTO_LEAVE_SECONDS", 300)
# Maximum size of the downloads/ cache in MB (oldest unqueued files are deleted first; 0 = no cap).
DOWNLOAD_CACHE_MB  = _int_env("DOWNLOAD_CACHE_MB", 2048)

# ── Player ────────────────────────────────────────────────────────────────────
PROGRESS_INTERVAL = _int_env("PROGRESS_INTERVAL", 10)  # seconds between progress-bar edits
ALLOW_PLAIN_PLAY  = _int_env("ALLOW_PLAIN_PLAY", 1)    # 1 = "play <song>" works without "/"
BANNER_ENABLED    = _int_env("BANNER_ENABLED", 1)      # 1 = build a custom banner image
BANNER_CACHE_DIR  = "banners"

# 1 = send the videos as looping GIF-style animations (muted, autoplay) instead of normal videos
VIDEO_AS_ANIMATION      = _int_env("VIDEO_AS_ANIMATION", 0)
# 1 = the "Added to queue" post also uses a video (0 = keeps the song-cover banner)
QUEUE_POST_USES_VIDEO   = _int_env("QUEUE_POST_USES_VIDEO", 0)
# 1 = hide the player video behind a spoiler until tapped
PLAYER_MEDIA_SPOILER    = _int_env("PLAYER_MEDIA_SPOILER", 0)


#BLOCKED_EXTENSIONS = [
#    ".zip",
#    ".rar",
#    ".7z",
#    ".apk",
#    ".exe",
#    ".py",
#    ".js",
#    ".go",
#    ".php",
#]


# ── Rich Messages (Bot API 10.1+) ─────────────────────────────────────────────
# auto = every text message is sent as a rich message (classic fallback on any error)
# off  = classic messages only.  Owner can also switch live with /rich on|off
RICH_MODE          = os.getenv("RICH_MODE", "auto").strip().lower()
# 1 = coloured rich buttons (primary / success / danger) in the player & queue posts
RICH_BUTTON_STYLES = _int_env("RICH_BUTTON_STYLES", 1)
# 1 = the player post is a rich message (video/banner + in-body buttons + live progress)
RICH_PLAYER        = _int_env("RICH_PLAYER", 1)
# 1 = answers to button taps (queue list, favourites…) are visible only to the tapper
EPHEMERAL_REPLIES  = _int_env("EPHEMERAL_REPLIES", 0)
# Message effect on the private /start page (🎉). Empty = none.
START_EFFECT_ID    = os.getenv("START_EFFECT_ID", "5046509860389126442").strip()
# Only change if you run your own Bot API server
BOT_API_URL        = os.getenv("BOT_API_URL", "https://api.telegram.org").strip()


# ── Melody API (your own music API bot) ───────────────────────────────────────
# Base URL of your deployed melody-api app, e.g. https://my-music-api.herokuapp.com
MELODY_API_URL          = os.getenv("MELODY_API_URL", "").strip().rstrip("/")
# Key created with "🔑 My API Key" in your API bot
MELODY_API_KEY          = os.getenv("MELODY_API_KEY", "").strip()
# auto = API first, old sources (Shruti / yt-dlp) as fallback | only = API only | off
MELODY_MODE             = os.getenv("MELODY_MODE", "auto").strip().lower()
# 1 = /play text and /search use the API (JioSaavn first, works without YouTube cookies)
MELODY_SEARCH           = _int_env("MELODY_SEARCH", 1)
# video quality requested from /api/v1/video (needs a plan with video)
MELODY_VIDEO_QUALITY    = _int_env("MELODY_VIDEO_QUALITY", 360)
MELODY_DOWNLOAD_TIMEOUT = _int_env("MELODY_DOWNLOAD_TIMEOUT", 300)

# Custom (premium) emoji inside rich messages. 1 = try (re-tried every 30 min after a Telegram rejection),
# 0 = never. If Telegram refuses them, RICH_PREFER_PREMIUM=1 keeps messages that contain premium emoji
# as classic messages (premium emoji + coloured buttons); 0 = rich messages with normal emoji.
RICH_CUSTOM_EMOJI   = _int_env("RICH_CUSTOM_EMOJI", 1)
RICH_PREFER_PREMIUM = _int_env("RICH_PREFER_PREMIUM", 1)

# 1 = start playing from the music API's stream while the file downloads (much faster start).
# 0 = always download the whole file first (the old behaviour) — use this if audio ever stutters.
FAST_START = _int_env("FAST_START", 1)

# ── Engines ───────────────────────────────────────────────────────────────────
# ShrutiAPI:  auto = use it when SHRUTI_API_KEY is set | off = never
SHRUTI_MODE     = os.getenv("SHRUTI_MODE", "auto").strip().lower()
# Which engines serve a YouTube song, in order.  "shruti,melody" = ShrutiAPI first (the exact song), then the
# music API (matched by title).  JioSaavn songs (sv_…) always use the music API.
YT_ENGINES      = os.getenv("YT_ENGINES", "shruti,melody").strip().lower()
# yt-dlp is blocked by YouTube on cloud servers; leave it off unless you supply cookies (1 = allow as last resort)
YTDLP_FALLBACK  = _int_env("YTDLP_FALLBACK", 0)
# 1 = the mini app pre-loads the NEXT song through ShrutiAPI (costs one quota request even if the song is skipped)
SHRUTI_PREFETCH = _int_env("SHRUTI_PREFETCH", 0)
