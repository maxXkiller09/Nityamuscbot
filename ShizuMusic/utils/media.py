"""
Video media for the start page and the song player post.

• pick_player_video()  – a random one of your player videos for every new song.
                         All of them are used before any repeats.
• pick_start_video()   – the /start page video.
• send_video_post()    – sends a video (path / URL / file_id) with caption +
                         buttons, and remembers the Telegram file_id so a file is
                         uploaded only once.
• send_start_page()    – start page that can NEVER leave the chat empty:
                         video -> photo -> plain text, each step guarded.
"""

import asyncio
import json
import os
import random

from pyrogram.enums import ParseMode
from pyrogram.errors import FloodWait

import config
from ShizuMusic import LOGGER, bot
from ShizuMusic.utils.ui import start_caption, start_keyboard

_VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v")

# ── source discovery ──────────────────────────────────────────────────────────

_warned: set[str] = set()


def _scan_dir(path: str) -> list[str]:
    if not os.path.isdir(path):
        return []
    return [
        os.path.join(path, n)
        for n in sorted(os.listdir(path))
        if n.lower().endswith(_VIDEO_EXT)
    ]


def _usable(src: str) -> bool:
    """URL / file_id are assumed fine; local-looking paths must exist."""
    if src.startswith(("http://", "https://")):
        return True
    looks_like_path = src.lower().endswith(_VIDEO_EXT) or os.sep in src or "/" in src
    if looks_like_path:
        if os.path.isfile(src):
            return True
        if src not in _warned:
            _warned.add(src)
            LOGGER.warning(f"[media] video not found, skipped: {src}")
        return False
    return True  # a Telegram file_id


def player_videos() -> list[str]:
    seen, out = set(), []
    for src in list(config.PLAYER_VIDEOS) + _scan_dir(config.VIDEO_DIR_PLAYER):
        if src and src not in seen and _usable(src):
            seen.add(src)
            out.append(src)
    return out


_bag: list[str] = []
_last: str | None = None


def pick_player_video() -> str | None:
    """Random video for a new song; every video plays once before any repeats."""
    global _bag, _last
    vids = player_videos()
    if not vids:
        return None
    _bag = [v for v in _bag if v in vids]
    if not _bag:
        _bag = vids[:]
        random.shuffle(_bag)
    if len(_bag) > 1 and _bag[-1] == _last:
        _bag[0], _bag[-1] = _bag[-1], _bag[0]
    _last = _bag.pop()
    return _last


def pick_start_video() -> str | None:
    if config.START_VIDEO and _usable(config.START_VIDEO):
        return config.START_VIDEO
    scanned = _scan_dir(config.VIDEO_DIR_START)
    return scanned[0] if scanned else None


# ── file_id cache (upload once, reuse forever) ────────────────────────────────

_cache: dict[str, str] | None = None


def _load_cache() -> dict[str, str]:
    global _cache
    if _cache is None:
        try:
            with open(config.VIDEO_CACHE_FILE, encoding="utf-8") as f:
                _cache = json.load(f)
        except Exception:  # noqa: BLE001
            _cache = {}
    return _cache


_db_synced = False


def sync_cache_from_db() -> int:
    """
    Merge the file_ids saved in MongoDB into the cache.  Heroku wipes local files on every restart and
    deploy, so without this every restart re-uploaded the videos.  Blocking: run it in a thread.
    """
    global _db_synced
    try:
        from ShizuMusic.utils.db import get_db
        db = get_db()
        if db is None:
            return 0
        cache = _load_cache()
        added = 0
        for d in db["media_cache"].find({}):
            if d.get("_id") and d.get("v") and d["_id"] not in cache:
                cache[d["_id"]] = d["v"]
                added += 1
        _db_synced = True
        return added
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[media] could not load the cache from the database: {e}")
        return 0


def _db_push(items: dict, synced: bool) -> None:
    try:
        from pymongo import UpdateOne

        from ShizuMusic.utils.db import get_db
        db = get_db()
        if db is None:
            return
        col = db["media_cache"]
        if items:
            col.bulk_write([UpdateOne({"_id": k}, {"$set": {"v": v}}, upsert=True) for k, v in items.items()],
                           ordered=False)
        if synced:      # drop ids removed locally (stale) — only safe once the DB content was merged in
            col.delete_many({"_id": {"$nin": list(items)}})
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[media] could not save the cache to the database: {e}")


def _save_cache() -> None:
    try:
        with open(config.VIDEO_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(_cache or {}, f)
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[media] could not save cache: {e}")
    import threading
    threading.Thread(target=_db_push, args=(dict(_cache or {}), _db_synced), daemon=True).start()


def _key(src: str) -> str:
    if os.path.isfile(src):
        # name + size only: the absolute path and mtime change with every deploy, which would make a
        # saved file_id useless after each release
        return f"{os.path.basename(src)}|{os.path.getsize(src)}"
    return src


def _rich_kind() -> str:
    return "animation" if config.VIDEO_AS_ANIMATION else "video"


def has_rich_file_id(video: str | None) -> bool:
    """True when this video can be sent in a rich post WITHOUT uploading it."""
    if not video:
        return False
    if not (os.path.isfile(video) or str(video).startswith(("http://", "https://"))):
        return True                                  # already a Telegram file_id
    return bool(_load_cache().get(f"rich:{_rich_kind()}:{_key(video)}"))


_warming: set[str] = set()
_warm_tasks: set = set()


async def warm_video(video: str | None) -> bool:
    """
    Upload `video` once, in the BACKGROUND, to get its file_id for rich posts (then delete the test message).
    The player never waits for an upload: until this has run, posts use the banner instead.
    """
    from ShizuMusic.utils import rich, richtext as rt
    from ShizuMusic.utils.screens import media_block

    if not video or video in _warming or not rich.rich_enabled():
        return False
    if has_rich_file_id(video):
        return True
    kind = _rich_kind()
    key = f"rich:{kind}:{_key(video)}"
    _warming.add(video)
    try:
        targets = []
        for cid in (getattr(config, "LOGGER_ID", 0), getattr(config, "OWNER_ID", 0)):
            if cid and cid not in targets:
                targets.append(int(cid))
        for chat in targets:
            uploads = rt.Uploads()
            try:
                sent = await rich.send_rich(
                    chat, [media_block(kind, video, uploads), rt.paragraph("·")],
                    client=bot, uploads=uploads if uploads else None, silent=True)
            except Exception as e:  # noqa: BLE001
                LOGGER.debug(f"[media] warm-up to {chat} failed: {e}")
                continue
            fid = (sent.media or {}).get("file_id")
            try:
                await sent.delete()
            except Exception:  # noqa: BLE001
                pass
            if fid:
                _load_cache()[key] = fid
                _save_cache()
                LOGGER.info(f"[media] cached {os.path.basename(str(video))} for rich posts")
                return True
        return False
    finally:
        _warming.discard(video)


def kick_warm(video: str | None) -> None:
    """Fire-and-forget warm_video()."""
    if video and video not in _warming and not has_rich_file_id(video):
        import asyncio
        task = asyncio.ensure_future(warm_video(video))
        _warm_tasks.add(task)
        task.add_done_callback(_warm_tasks.discard)


async def warm_all() -> None:
    """At start-up: load the saved ids from MongoDB, then warm whatever is still missing (one at a time)."""
    import asyncio
    n = await asyncio.to_thread(sync_cache_from_db)
    if n:
        LOGGER.info(f"[media] {n} saved video file_id(s) loaded from the database")
    for video in list(player_videos()) + [pick_start_video()]:
        if video and (os.path.isfile(video) or str(video).startswith(("http://", "https://"))):
            await warm_video(video)
            await asyncio.sleep(0.5)


def _file_id_of(msg) -> str | None:
    for attr in ("video", "animation"):
        media = getattr(msg, attr, None)
        if media and getattr(media, "file_id", None):
            return media.file_id
    return None


# ── sending ───────────────────────────────────────────────────────────────────

async def _send_once(chat_id, source, caption, reply_markup, spoiler):
    kwargs = dict(caption=caption, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
    if spoiler:
        kwargs["has_spoiler"] = True
    if config.VIDEO_AS_ANIMATION:
        return await bot.send_animation(chat_id, source, **kwargs)
    return await bot.send_video(chat_id, source, supports_streaming=True, **kwargs)


async def send_video_post(chat_id, source, caption, reply_markup=None, *, spoiler=False):
    """
    Send `source` as a video post. Raises if every attempt fails, so callers can
    fall back to a photo / text post.
    """
    cache = _load_cache()
    key = _key(source)
    cached = cache.get(key)
    candidates = [cached, source] if cached else [source]

    last_exc: Exception | None = None
    for cand in candidates:
        for attempt in range(2):
            try:
                msg = await _send_once(chat_id, cand, caption, reply_markup, spoiler)
                fid = _file_id_of(msg)
                if fid and cache.get(key) != fid:
                    cache[key] = fid
                    _save_cache()
                return msg
            except FloodWait as e:
                if attempt == 0:
                    await asyncio.sleep(min(int(e.value) + 1, 15))
                    continue
                last_exc = e
                break
            except Exception as e:  # noqa: BLE001
                last_exc = e
                if cand is cached and cached:
                    cache.pop(key, None)  # stale file_id — fall through to the real source
                    _save_cache()
                break
    raise last_exc or RuntimeError("video send failed")


# ── rich posts (Bot API 10.x) ─────────────────────────────────────────────────

async def send_rich_media_post(chat_id, body, *, video=None, photo=None, effect_id=None, text_only=False,
                               allow_upload=True):
    """
    Send media + rich body as ONE rich message.

    body   list of blocks, or ``callable(custom: bool) -> list`` (so the same screen can
           be rebuilt without premium emoji if Telegram rejects them)
    video  local path / URL of a player video   (file_id cache is used automatically)
    photo  path / URL, or an async callable returning one (only evaluated if reached)

    Fallback ladder, each step guarded:  cached file_id -> real source -> photo
    (-> text only, only when text_only=True; otherwise the caller uses its classic post,
    which still has the banner/video).  Rich file_ids are cached in their own namespace
    ("rich:<kind>:<source>") — a file_id from a classic send of another media type is
    what produced RICH_MESSAGE_DOCUMENT_INVALID.
    Returns a RichSent (``.media`` holds the file_id, ``.had_media``/``.custom`` are set);
    raises when every step failed so the caller can use the classic path.
    """
    from ShizuMusic.utils import rich, richtext as rt
    from ShizuMusic.utils.screens import media_block

    if not rich.rich_enabled():
        raise rich.BotApiError(0, "rich messages are paused")
    # Telegram currently refuses custom emoji in rich messages and the owner prefers premium emoji:
    # let the caller use the classic post (premium emoji + coloured buttons).
    _probe = body(True) if callable(body) else body
    if rich.prefer_premium() and not rich.custom_emoji_allowed() and rt.has_custom_emoji(_probe):
        raise rich.BotApiError(0, "premium emoji unavailable in rich messages")

    cache = _load_cache()
    candidates: list[tuple] = []          # (kind, ref, source, from_cache)
    if video:
        kind = "animation" if config.VIDEO_AS_ANIMATION else "video"
        fid = cache.get(f"rich:{kind}:{_key(video)}")
        if fid:
            candidates.append((kind, fid, video, True))
        if allow_upload:
            candidates.append((kind, video, video, False))
        else:
            kick_warm(video)             # upload in the background; this post must not wait for it
    if photo:
        candidates.append(("photo", photo, None, False))
    if text_only or not (video or photo):
        candidates.append((None, None, None, False))     # text-only, still rich

    last: Exception | None = None
    for kind, ref, source, from_cache in candidates:
        if callable(ref):
            try:
                ref = await ref()
            except Exception:  # noqa: BLE001
                ref = None
            if not ref:
                continue
        custom = True
        for _ in range(3):
            uploads = rt.Uploads()
            blocks = [media_block(kind, ref, uploads)] if kind else []
            blocks += body(custom) if callable(body) else list(body)
            try:
                sent = await rich.send_rich(
                    chat_id, blocks, client=bot,
                    uploads=uploads if uploads else None, effect_id=effect_id,
                )
            except rich.BotApiError as e:
                if e.unknown_delivery:
                    raise
                last, d = e, e.description.lower()
                if effect_id and "effect" in d:
                    effect_id = None
                    continue
                if custom and callable(body) and "emoji" in d:
                    custom = False
                    continue
                if from_cache:
                    cache.pop(f"rich:{kind}:{_key(source)}", None)      # stale file_id
                    _save_cache()
                LOGGER.warning(f"[rich] {kind or 'text'} post failed ({e})")
                break
            except rt.RichUnsupported as e:
                last = e
                break
            sent.had_media = kind is not None
            sent.custom = custom
            fid = (sent.media or {}).get("file_id")
            ckey = f"rich:{kind}:{_key(source)}" if source else None
            if ckey and fid and cache.get(ckey) != fid:
                cache[ckey] = fid
                _save_cache()
            return sent
    raise last or RuntimeError("rich post failed")


# ── start page ────────────────────────────────────────────────────────────────

async def _bot_username() -> str | None:
    me = getattr(bot, "me", None)
    if me and getattr(me, "username", None):
        return me.username
    try:
        return (await bot.get_me()).username
    except Exception:  # noqa: BLE001
        return None


async def send_start_page(chat_id: int, uid: int, name: str):
    """
    Private /start page: video -> photo -> text.
    Every step is guarded, so the user always gets *something* — the chat can
    never end up empty because one media link was broken.
    """
    caption = start_caption(uid, name)
    username = await _bot_username()
    keyboard = start_keyboard(username)

    # Rich first: media + text + button rows in ONE message (private chats get the 🎉 effect).
    if getattr(config, "RICH_PLAYER", 1):
        from ShizuMusic.utils import rich as _rich
        from ShizuMusic.utils.screens import start_body
        if _rich.rich_enabled():
            photos_ = config.START_PHOTOS or []
            try:
                return await send_rich_media_post(
                    chat_id,
                    lambda custom: start_body(
                        uid, name, username, custom=custom, styles=_rich.button_styles()),
                    video=pick_start_video(),
                    photo=random.choice(photos_) if photos_ else None,
                    effect_id=(getattr(config, "START_EFFECT_ID", "") or None) if chat_id > 0 else None,
                    text_only=False,
                    allow_upload=False,          # /start must not wait for a video upload either
                )
            except Exception as e:  # noqa: BLE001
                LOGGER.warning(f"[start] rich page failed ({e}) — using the classic page")

    video = pick_start_video()
    if video:
        try:
            return await send_video_post(chat_id, video, caption, keyboard)
        except Exception as e:  # noqa: BLE001
            LOGGER.warning(f"[start] video failed ({e}) — trying photo")

    photos = config.START_PHOTOS or []
    if photos:
        try:
            return await bot.send_photo(
                chat_id,
                random.choice(photos),
                caption=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=keyboard,
            )
        except FloodWait as e:
            await asyncio.sleep(min(int(e.value) + 1, 15))
        except Exception as e:  # noqa: BLE001
            LOGGER.warning(f"[start] photo failed ({e}) — falling back to text")

    try:
        return await bot.send_message(
            chat_id,
            caption,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            disable_web_page_preview=True,
        )
    except Exception as e:  # noqa: BLE001
        LOGGER.error(f"[start] could not send the start page at all: {e}")
        return None
