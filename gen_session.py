"""
Create a new STRING_SESSION for the assistant account.

Run it on YOUR computer (not on Heroku):

    pip install kurigram tgcrypto        # the same library the bot uses
    python tools/gen_session.py

It asks for API_ID / API_HASH (https://my.telegram.org), then the assistant account's phone number and the
login code Telegram sends (and the 2-step password if the account has one).  The session string is printed —
put it in the STRING_SESSION config var and restart the bot.

Keep the string secret: whoever has it controls that Telegram account.  Do NOT use "Terminate all other sessions"
on the assistant account afterwards — that logs the bot out again.
"""

import asyncio
import os

from pyrogram import Client


async def main() -> None:
    api_id = int(os.getenv("API_ID") or input("API_ID: ").strip())
    api_hash = os.getenv("API_HASH") or input("API_HASH: ").strip()
    async with Client("gen_session", api_id=api_id, api_hash=api_hash, in_memory=True) as app:
        me = await app.get_me()
        session = await app.export_session_string()
    print(f"\nLogged in as {me.first_name} (@{me.username or '-'}, id {me.id}).")
    print("\nSTRING_SESSION =\n")
    print(session)
    print("\nPut it in the STRING_SESSION config var and restart the bot.")


if __name__ == "__main__":
    asyncio.run(main())
