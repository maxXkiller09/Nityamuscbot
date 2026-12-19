"""Play history per chat (MongoDB collection `play_history`)."""

from __future__ import annotations

import asyncio
import logging
import time

from ShizuMusic.utils.favorites_db import video_key

logger = logging.getLogger(__name__)
_indexed = False


def _col():
    global _indexed
    try:
        from ShizuMusic.utils.db import get_db
        db = get_db()
        if db is None:
            return None
        col = db["play_history"]
        if not _indexed:
            try:
                col.create_index("chat_id")
            except Exception:
                pass
            _indexed = True
        return col
    except Exception:
        return None


def _record_sync(chat_id: int, song: dict) -> None:
    col = _col()
    vid = video_key(str(song.get("url", "")))
    if col is None or not vid:
        return
    try:
        col.update_one(
            {"_id": f"{chat_id}:{vid}"},
            {
                "$inc": {"count": 1},
                "$set": {
                    "chat_id": chat_id,
                    "url": song.get("url"),
                    "title": str(song.get("title", "Unknown"))[:200],
                    "last": time.time(),
                },
            },
            upsert=True,
        )
    except Exception as e:
        logger.error(f"[history] record failed: {e}")


def _recent_sync(chat_id: int, limit: int) -> list[dict]:
    col = _col()
    if col is None:
        return []
    try:
        return list(col.find({"chat_id": chat_id}).sort("last", -1).limit(limit))
    except Exception:
        return []


def _top_sync(chat_id: int, limit: int) -> list[dict]:
    col = _col()
    if col is None:
        return []
    try:
        return list(col.find({"chat_id": chat_id}).sort("count", -1).limit(limit))
    except Exception:
        return []


async def record_play(chat_id: int, song: dict) -> None:
    await asyncio.to_thread(_record_sync, chat_id, song)


async def recent(chat_id: int, limit: int = 10) -> list[dict]:
    return await asyncio.to_thread(_recent_sync, chat_id, limit)


async def top(chat_id: int, limit: int = 10) -> list[dict]:
    return await asyncio.to_thread(_top_sync, chat_id, limit)
