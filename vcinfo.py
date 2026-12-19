"""Who is listening in a voice chat (best effort — depends on the installed py-tgcalls build)."""

from __future__ import annotations

from ShizuMusic import LOGGER, assistant, call_py

_me_id: int | None = None
_warned = False


async def _assistant_id() -> int | None:
    global _me_id
    if _me_id is None:
        try:
            _me_id = (await assistant.get_me()).id
        except Exception:
            return None
    return _me_id


async def listeners(chat_id: int) -> int | None:
    """
    Number of people in the voice chat, not counting the assistant.
    Returns None when this py-tgcalls build cannot tell (callers must then do nothing).
    """
    global _warned
    fn = getattr(call_py, "get_participants", None)
    if fn is None:
        if not _warned:
            _warned = True
            LOGGER.info("[vc] get_participants() not available — listener-based features are off")
        return None
    try:
        parts = await fn(chat_id)
    except Exception:
        return None
    me = await _assistant_id()
    ids = [getattr(p, "user_id", None) for p in (parts or [])]
    if me is None:
        return max(0, len(ids) - 1)           # assume the assistant is one of them
    return sum(1 for i in ids if i != me)
