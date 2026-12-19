"""
Per-chat settings, cached in memory and persisted in MongoDB (collection `chat_settings`).

    st = await chat_settings.aget(chat_id)      # load (cached afterwards)
    st = chat_settings.peek(chat_id)            # cache only / defaults, never blocks
    await chat_settings.aset(chat_id, play_mode="admins")
"""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)

DEFAULTS: dict = {
    "play_mode": "everyone",   # "everyone" | "admins"  — who may add songs
    "auto_leave": True,        # leave the voice chat when nobody is listening
    "max_queue": 0,            # 0 = use config.QUEUE_LIMIT
    "vote_threshold": 3,       # votes needed for a vote-skip (2-10)
    "volume": 100,             # 1-200
}

QUEUE_CHOICES = (0, 10, 20, 30, 50)
VOTE_CHOICES = (2, 3, 4, 5, 7)

_cache: dict[int, dict] = {}


def normalize(doc: dict | None) -> dict:
    """Merge a stored document with the defaults and clamp every value to a safe range."""
    out = dict(DEFAULTS)
    doc = doc or {}
    if doc.get("play_mode") in ("everyone", "admins"):
        out["play_mode"] = doc["play_mode"]
    if isinstance(doc.get("auto_leave"), bool):
        out["auto_leave"] = doc["auto_leave"]
    for key, lo, hi in (("max_queue", 0, 100), ("vote_threshold", 2, 10), ("volume", 1, 200)):
        try:
            out[key] = max(lo, min(hi, int(doc.get(key, DEFAULTS[key]))))
        except (TypeError, ValueError):
            pass
    return out


def next_choice(choices: tuple, current) -> int:
    """Next value in a cycle (wraps around; unknown current -> first)."""
    try:
        return choices[(choices.index(current) + 1) % len(choices)]
    except ValueError:
        return choices[0]


def _col():
    try:
        from ShizuMusic.utils.db import get_db
        db = get_db()
        return db["chat_settings"] if db is not None else None
    except Exception:
        return None


def _load_sync(chat_id: int) -> dict:
    col = _col()
    if col is None:
        return normalize(None)
    try:
        return normalize(col.find_one({"_id": chat_id}))
    except Exception as e:
        logger.error(f"[settings] load failed for {chat_id}: {e}")
        return normalize(None)


def _save_sync(chat_id: int, st: dict) -> None:
    col = _col()
    if col is None:
        return
    try:
        col.update_one({"_id": chat_id}, {"$set": dict(st)}, upsert=True)
    except Exception as e:
        logger.error(f"[settings] save failed for {chat_id}: {e}")


def peek(chat_id: int) -> dict:
    return _cache.get(int(chat_id)) or normalize(None)


async def aget(chat_id: int) -> dict:
    chat_id = int(chat_id)
    st = _cache.get(chat_id)
    if st is None:
        st = await asyncio.to_thread(_load_sync, chat_id)
        _cache[chat_id] = st
    return st


async def aset(chat_id: int, **changes) -> dict:
    chat_id = int(chat_id)
    st = dict(await aget(chat_id))
    st.update(changes)
    st = normalize(st)
    _cache[chat_id] = st
    await asyncio.to_thread(_save_sync, chat_id, st)
    return st


def queue_limit(chat_id: int, default: int) -> int:
    """Effective queue limit for a chat (its own setting, else the global default)."""
    custom = peek(chat_id).get("max_queue", 0)
    return custom if custom > 0 else default
