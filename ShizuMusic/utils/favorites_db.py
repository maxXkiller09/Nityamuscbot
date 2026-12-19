"""Personal favorites (MongoDB collection `favorites`). All calls are async and never block the loop."""

from __future__ import annotations

import asyncio
import logging
import re
import time

logger = logging.getLogger(__name__)

MAX_FAVORITES = 50
_indexed = False

_YT_ID = re.compile(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{6,})")
_SV_ID = re.compile(r"jiosaavn\.com/song/[^/?#]+/([A-Za-z0-9_-]{3,40})", re.I)


def video_key(url: str) -> str | None:
    """YouTube video id for a song url, or None for local files / unknown sources."""
    m = _YT_ID.search(url or "")
    if m:
        return m.group(1)
    sv = _SV_ID.search(url or "")          # JioSaavn song from the music API
    return f"sv_{sv.group(1)}" if sv else None


def _col():
    global _indexed
    try:
        from ShizuMusic.utils.db import get_db
        db = get_db()
        if db is None:
            return None
        col = db["favorites"]
        if not _indexed:
            try:
                col.create_index("user_id")
            except Exception:
                pass
            _indexed = True
        return col
    except Exception:
        return None


def _add_sync(user_id: int, song: dict) -> str:
    col = _col()
    if col is None:
        return "nodb"
    vid = video_key(str(song.get("url", "")))
    if not vid:
        return "unsupported"
    try:
        _id = f"{user_id}:{vid}"
        if col.find_one({"_id": _id}, {"_id": 1}):
            return "exists"
        if col.count_documents({"user_id": user_id}) >= MAX_FAVORITES:
            return "full"
        col.insert_one({
            "_id": _id,
            "user_id": user_id,
            "url": song.get("url"),
            "title": str(song.get("title", "Unknown"))[:200],
            "duration": song.get("duration", "0:00"),
            "duration_seconds": int(song.get("duration_seconds") or 0),
            "thumbnail": song.get("thumbnail") or "",
            "added": time.time(),
        })
        return "added"
    except Exception as e:
        logger.error(f"[favorites] add failed: {e}")
        return "error"


def _list_sync(user_id: int) -> list[dict]:
    col = _col()
    if col is None:
        return []
    try:
        return list(col.find({"user_id": user_id}).sort("added", -1).limit(MAX_FAVORITES))
    except Exception as e:
        logger.error(f"[favorites] list failed: {e}")
        return []


def _remove_sync(user_id: int, index: int) -> dict | None:
    items = _list_sync(user_id)
    if index < 1 or index > len(items):
        return None
    item = items[index - 1]
    col = _col()
    try:
        col.delete_one({"_id": item["_id"]})
        return item
    except Exception as e:
        logger.error(f"[favorites] remove failed: {e}")
        return None


def _clear_sync(user_id: int) -> int:
    col = _col()
    if col is None:
        return 0
    try:
        return col.delete_many({"user_id": user_id}).deleted_count
    except Exception as e:
        logger.error(f"[favorites] clear failed: {e}")
        return 0


async def add_fav(user_id: int, song: dict) -> str:
    """Returns: added | exists | full | unsupported | nodb | error"""
    return await asyncio.to_thread(_add_sync, user_id, song)


async def list_favs(user_id: int) -> list[dict]:
    return await asyncio.to_thread(_list_sync, user_id)


async def remove_fav(user_id: int, index: int) -> dict | None:
    return await asyncio.to_thread(_remove_sync, user_id, index)


async def clear_favs(user_id: int) -> int:
    return await asyncio.to_thread(_clear_sync, user_id)
