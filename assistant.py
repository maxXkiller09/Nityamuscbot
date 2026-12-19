import asyncio
import time

from pyrogram.errors import RPCError, UserAlreadyParticipant
from pyrogram.types import Message

from ShizuMusic import assistant, bot


# The assistant's own id never changes and "is it in this group?" rarely does: asking Telegram twice on
# EVERY /play cost 1-2 s each time.
_me_id: int | None = None
_ASSISTANT_OK: dict[int, float] = {}
ASSISTANT_OK_TTL = 900


def assistant_known_in(chat_id: int) -> bool:
    return _ASSISTANT_OK.get(chat_id, 0) > time.time()


def mark_assistant_in(chat_id: int) -> None:
    _ASSISTANT_OK[chat_id] = time.time() + ASSISTANT_OK_TTL


def forget_assistant(chat_id: int) -> None:
    """Call when something suggests the assistant is not (or no longer) in the group."""
    _ASSISTANT_OK.pop(chat_id, None)


async def is_assistant_in(chat_id: int):
    global _me_id
    try:
        if _me_id is None:
            _me_id = (await assistant.get_me()).id
        member = await assistant.get_chat_member(chat_id, _me_id)
        return member.status is not None
    except Exception as e:
        err = str(e)
        if "USER_BANNED" in err or "Banned" in err:
            return "banned"
        return False


async def try_join_assistant(chat_id: int, pm: Message) -> bool:
    try:
        invite_link = await bot.export_chat_invite_link(chat_id)
    except Exception as e:
        try:
            await pm.edit_text(
                f"<b>❍ Invite link permission required</b>\n<code>{e}</code>",
                parse_mode="html",
            )
        except Exception:
            pass
        return False

    try:
        if invite_link.startswith("https://t.me/+"):
            invite_link = invite_link.replace("https://t.me/+", "https://t.me/joinchat/")
        await assistant.join_chat(invite_link)
        await asyncio.sleep(2)
        return True
    except UserAlreadyParticipant:
        return True
    except RPCError as e:
        try:
            await pm.edit_text(
                f"<b>❍ Assistant join failed</b>\n<code>{e}</code>",
                parse_mode="html",
            )
        except Exception:
            pass
        return False
    except Exception as e:
        try:
            await pm.edit_text(
                f"<b>❍ Join error</b>\n<code>{e}</code>",
                parse_mode="html",
            )
        except Exception:
            pass
        return False
