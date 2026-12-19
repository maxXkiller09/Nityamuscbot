# --------------------------------------------------------------------------------
# --------------------------------------------------------------------------------
#  ShizuMusic © 2026
#  Developed by Bad Munda ❤️
#  Unauthorized copying, editing, re-uploading or removing credits
#  from this source code is strictly prohibited.
# --------------------------------------------------------------------------------


# chat_id -> queue list
chat_queues: dict[int, list] = {}


def get_queue(chat_id: int) -> list:
    return chat_queues.get(chat_id, [])


def add_to_queue(chat_id: int, song: dict) -> int:
    queue = chat_queues.setdefault(chat_id, [])
    queue.append(song)
    return len(queue)


def pop_current(chat_id: int) -> dict | None:
    queue = chat_queues.get(chat_id)

    if not queue:
        return None

    return queue.pop(0)


def remove_from_queue(chat_id: int, index: int) -> dict | None:
    queue = chat_queues.get(chat_id)

    if not queue:
        return None

    if index < 0 or index >= len(queue):
        return None

    return queue.pop(index)


def peek_current(chat_id: int) -> dict | None:
    queue = chat_queues.get(chat_id)

    if not queue:
        return None

    return queue[0]


def peek_next(chat_id: int) -> dict | None:
    queue = chat_queues.get(chat_id)

    if not queue or len(queue) < 2:
        return None

    return queue[1]


def clear_queue(chat_id: int) -> list:
    return chat_queues.pop(chat_id, [])


def queue_size(chat_id: int) -> int:
    return len(chat_queues.get(chat_id, []))


def is_empty(chat_id: int) -> bool:
    return queue_size(chat_id) == 0


# ── Extra helpers used by the player / queue commands ─────────────────────────

def find_by_id(chat_id: int, sid: str) -> tuple[int, dict] | tuple[None, None]:
    """Return (index, song) of the queued song with this short id."""
    for i, song in enumerate(chat_queues.get(chat_id, [])):
        if song.get("id") == sid:
            return i, song
    return None, None


def shuffle_upcoming(chat_id: int) -> int:
    """Shuffle everything except the song that is currently playing."""
    import random

    queue = chat_queues.get(chat_id)
    if not queue or len(queue) < 3:
        return 0
    rest = queue[1:]
    random.shuffle(rest)
    queue[1:] = rest
    return len(rest)


def move_to_front(chat_id: int, index: int) -> dict | None:
    """Move queue[index] to position 1 (right after the current song)."""
    queue = chat_queues.get(chat_id)
    if not queue or index < 1 or index >= len(queue):
        return None
    song = queue.pop(index)
    queue.insert(1, song)
    return song


def insert_next(chat_id: int, song: dict) -> int:
    """Insert right after the current song (used by /playforce style helpers)."""
    queue = chat_queues.setdefault(chat_id, [])
    queue.insert(1 if queue else 0, song)
    return 1 if len(queue) > 1 else 0


def clear_upcoming(chat_id: int) -> list:
    """Remove everything waiting, but keep the song that is playing right now."""
    queue = chat_queues.get(chat_id)
    if not queue or len(queue) < 2:
        return []
    dropped = queue[1:]
    del queue[1:]
    return dropped
