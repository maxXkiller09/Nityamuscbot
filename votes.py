"""
Vote-skip bookkeeping (pure logic, no Telegram imports).

One vote box per chat, tied to the song that is playing: when the song changes
the votes are forgotten automatically.
"""

from __future__ import annotations

import math

_votes: dict[int, tuple[str, set[int]]] = {}


def required_votes(threshold: int, listeners: int | None = None) -> int:
    """
    Votes needed to skip.

    threshold – the chat's setting (2-10).
    listeners – people currently in the voice chat (None = unknown).
    With few listeners a fixed threshold would be impossible to reach, so the
    requirement never exceeds half of the listeners (rounded up, minimum 2).
    """
    need = max(2, int(threshold))
    if listeners is not None and listeners > 0:
        need = min(need, max(2, math.ceil(listeners / 2)))
    return need


def add_vote(chat_id: int, song_id: str, user_id: int) -> tuple[int, bool]:
    """Register a vote. Returns (total votes for this song, whether this vote was new)."""
    current = _votes.get(chat_id)
    if current is None or current[0] != song_id:
        current = (song_id, set())
        _votes[chat_id] = current
    before = len(current[1])
    current[1].add(user_id)
    return len(current[1]), len(current[1]) > before


def votes_for(chat_id: int, song_id: str) -> int:
    current = _votes.get(chat_id)
    return len(current[1]) if current and current[0] == song_id else 0


def reset(chat_id: int) -> None:
    _votes.pop(chat_id, None)
