"""
Owner-only maintenance commands (work in private chat or any group):

    /ytupdate   upgrade yt-dlp (YouTube breaks old versions all the time)
    /restart    restart the bot process
    /logs       send the last part of log.txt as a file
"""

import asyncio
import os
import sys
from html import escape

from pyrogram import filters
from pyrogram.enums import ParseMode
from pyrogram.types import Message

import config
from ShizuMusic import LOGGER, bot

_OWNER = filters.user(config.OWNER_ID)


def _ytdlp_version() -> str:
    try:
        from importlib.metadata import version
        return version("yt-dlp")
    except Exception:
        return "unknown"


@bot.on_message(filters.command("ytupdate") & _OWNER)
async def ytupdate_cmd(_, message: Message) -> None:
    before = _ytdlp_version()
    status = await message.reply_text(f"⏳ Updating yt-dlp…\nCurrent: <code>{before}</code>", parse_mode=ParseMode.HTML)
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "pip", "install", "-U", "yt-dlp",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=300)
        except asyncio.TimeoutError:
            proc.kill()
            await status.edit_text("❌ Update timed out after 5 minutes.", parse_mode=ParseMode.HTML)
            return
    except Exception as e:
        await status.edit_text(f"❌ Could not run pip: <code>{escape(str(e))}</code>", parse_mode=ParseMode.HTML)
        return

    after = _ytdlp_version()
    if proc.returncode != 0:
        tail = escape((out or b"").decode("utf-8", "replace")[-600:])
        await status.edit_text(f"❌ pip failed:\n<code>{tail}</code>", parse_mode=ParseMode.HTML)
        return

    if after == before:
        await status.edit_text(f"✅ yt-dlp is already the newest version: <code>{after}</code>", parse_mode=ParseMode.HTML)
    else:
        await status.edit_text(
            f"✅ yt-dlp updated: <code>{before}</code> → <code>{after}</code>\n"
            "Send /restart to start using it.",
            parse_mode=ParseMode.HTML,
        )
    LOGGER.info(f"[owner] yt-dlp {before} -> {after}")


@bot.on_message(filters.command("restart") & _OWNER)
async def restart_cmd(_, message: Message) -> None:
    await message.reply_text("♻️ Restarting… everything playing will stop.", parse_mode=ParseMode.HTML)
    LOGGER.info("[owner] restart requested")
    await asyncio.sleep(1)
    for h in LOGGER.handlers + LOGGER.parent.handlers:
        try:
            h.flush()
        except Exception:
            pass
    os.execv(sys.executable, [sys.executable] + sys.argv)


@bot.on_message(filters.command("logs") & _OWNER)
async def logs_cmd(_, message: Message) -> None:
    path = "log.txt"
    if not os.path.exists(path):
        await message.reply_text("No log file yet.", parse_mode=ParseMode.HTML)
        return
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 120_000))          # last ~120 KB
            tail = f.read()
        tmp = "log_tail.txt"
        with open(tmp, "wb") as f:
            f.write(tail)
        await message.reply_document(tmp, caption="Last part of log.txt")
        os.remove(tmp)
    except Exception as e:
        await message.reply_text(f"Could not send the log: <code>{escape(str(e))}</code>", parse_mode=ParseMode.HTML)


@bot.on_message(filters.command("rich") & _OWNER)
async def rich_switch(_, message: Message):
    """/rich on | off | status — switch Rich Messages live (no restart)."""
    from ShizuMusic.utils import rich

    arg = (message.command[1].lower() if len(message.command) > 1 else "status")
    if arg == "emoji":
        wait = await message.reply_text("<b>🔎 Testing your custom emoji with Telegram…</b>", parse_mode=ParseMode.HTML)
        res = await rich.scan_custom_emoji(message.chat.id)
        if res["error"]:
            text = f"<b>❌ Scan stopped:</b> <code>{escape(res['error'])[:200]}</code>"
        elif not res["total"]:
            text = "<b>No custom emoji are configured.</b>"
        elif not res["bad"]:
            text = f"<b>✅ All {res['total']} custom emoji are accepted in rich messages.</b>"
        elif not res["good"]:
            text = ("<b>❌ Telegram refuses ALL custom emoji in rich messages for this bot.</b>\n"
                    + ("Messages with premium emoji stay classic (RICH_PREFER_PREMIUM=1)."
                       if rich.prefer_premium() else "Rich messages use normal emoji."))
        else:
            bad = " ".join(f"{c}<code>{i}</code>" for c, i in res["bad"][:30])
            text = (f"<b>⚠️ {len(res['good'])}/{res['total']} custom emoji work.</b>\n"
                    f"Refused by Telegram (now excluded from rich messages, the rest keep working):\n{bad}\n\n"
                    "Replace these ids in <code>utils/emoji.py</code> to get them back.")
        await wait.edit_text(text, parse_mode=ParseMode.HTML)
        return
    if arg in ("on", "off"):
        rich.set_enabled(arg == "on")
    state = "ON ✅" if rich.rich_enabled() else "OFF ⛔"
    extra = " (paused by the circuit breaker)" if rich._runtime_on and not rich.rich_enabled() else ""
    await message.reply_text(
        f"<b>Rich messages:</b> {state}{extra}\n"
        f"<b>Button styles:</b> {'on' if rich.button_styles() else 'off'}\n"
        f"<b>Custom emoji in rich:</b> {'yes' if rich.custom_emoji_allowed() else 'no (normal emoji used)'}\n"
        f"<b>Prefer premium emoji:</b> {'yes' if rich.prefer_premium() else 'no'}\n"
        f"<b>Excluded emoji ids:</b> {', '.join(sorted(rich.bad_emoji_ids())) or 'none'}\n"
        f"<b>Ephemeral replies:</b> {'on' if getattr(config, 'EPHEMERAL_REPLIES', 0) else 'off'}\n\n"
        "<code>/rich on</code> · <code>/rich off</code> · <code>/rich emoji</code> (test)",
        parse_mode=ParseMode.HTML,
    )


@bot.on_message(filters.command("api") & _OWNER)
async def melody_api_cmd(_, message: Message):
    """/api            status + credits
       /api test       end-to-end check (ping → key → search → song → stream)
       /api auto|only|off   choose how the bot uses your music API"""
    from ShizuMusic.utils import melody

    arg = message.command[1].lower() if len(message.command) > 1 else "status"

    if arg in ("auto", "only", "off"):
        melody.set_mode(arg)
    elif arg == "test":
        wait = await message.reply_text("<b>🧪 Testing the music API…</b>", parse_mode=ParseMode.HTML)
        try:
            steps = await asyncio.wait_for(melody.self_test(), timeout=120)
        except Exception as e:  # noqa: BLE001
            steps = [(False, f"{type(e).__name__}: {e}")]
        lines = [f"{'✅' if ok else '❌'} {escape(text)}" for ok, text in steps]
        verdict = "<b>All good — the API is fully working.</b>" if steps and all(ok for ok, _ in steps) \
            else "<b>Something needs fixing (see the ❌ line).</b>"
        await wait.edit_text("<b>🧪 Music API test</b>\n\n" + "\n".join(lines) + "\n\n" + verdict,
                             parse_mode=ParseMode.HTML)
        return

    usage_line = ""
    if melody.configured() and arg == "status":
        try:
            u = await melody.usage()
            usage_line = (f"\n<b>Plan:</b> {escape(str(u.get('plan')))} · <b>Credits left:</b> "
                          f"{u.get('left')}/{u.get('quota')} · <b>Video:</b> {'yes' if u.get('video') else 'no'}")
        except Exception as e:  # noqa: BLE001
            usage_line = f"\n<b>Usage check failed:</b> <code>{escape(str(e))[:120]}</code>"
    body = "\n".join(escape(x) for x in melody.status_lines())
    await message.reply_text(
        f"<b>🎵 Music API</b>\n{body}{usage_line}\n\n"
        "<code>/api test</code> · <code>/api auto</code> · <code>/api only</code> · <code>/api off</code>",
        parse_mode=ParseMode.HTML,
    )


@bot.on_message(filters.command("ffmpeg") & _OWNER)
async def ffmpeg_check(_, message: Message):
    """/ffmpeg — can ffprobe/ffmpeg start and read audio on this server? (fixes the library path if needed)"""
    import shutil
    import tempfile
    import wave

    from ShizuMusic.utils.envfix import ensure_ffmpeg_works, pulse_report
    from ShizuMusic.utils.mediacheck import probe

    fix = len(message.command) > 1 and message.command[1].lower() == "fix"
    if fix:
        await message.reply_text("<b>⬇️ Downloading a self-contained ffmpeg (about 30 MB)…</b>", parse_mode=ParseMode.HTML)
    ok, msg = await asyncio.get_running_loop().run_in_executor(
        None, lambda: ensure_ffmpeg_works(prefer_static=fix))
    lines = [f"{'✅' if ok else '❌'} ffmpeg / ffprobe start: <code>{escape(msg)[:200]}</code>",
             f"ffprobe: <code>{escape(str(shutil.which('ffprobe')))}</code>",
             f"LD_LIBRARY_PATH: <code>{escape(os.environ.get('LD_LIBRARY_PATH', '(empty)'))[:300]}</code>",
             f"pulse libs: <code>{escape(pulse_report())[:300]}</code>"]
    if ok:
        with tempfile.TemporaryDirectory() as d:
            wav = os.path.join(d, "t.wav")
            with wave.open(wav, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000)
            good, why = await probe(wav)
        lines.append(f"{'✅' if good else '❌'} ffprobe reads audio: <code>{escape(why)[:200]}</code>")
    await message.reply_text("<b>🎚 ffmpeg check</b>\n\n" + "\n".join(lines), parse_mode=ParseMode.HTML)
