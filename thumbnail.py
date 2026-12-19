"""
Banner generation for player / queue posts.

get_banner(song, label) -> local .jpg path (or an https URL as a fallback, or None).

Look: blurred + darkened copy of the cover as background, the cover itself in
the middle with rounded corners and a soft shadow, and a small pill with the
label ("NOW PLAYING" / "QUEUE #2") and the duration. Only ASCII text is drawn
on the image, so song titles in any language stay in the caption (Telegram
renders those perfectly; Pillow fonts often can't).
"""

import asyncio
import hashlib
import io
import logging
import os
import re

import aiohttp

import config

LOGGER = logging.getLogger(__name__)

W, H = 1280, 720
_ASSETS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets")
_FONT_CANDIDATES = (
    os.path.join(_ASSETS, "DejaVuSans-Bold.ttf"),
    "arialbd.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)

_VID_RE = re.compile(r"(?:v=|youtu\.be/|/vi/)([\w-]{11})")


def _video_id(song: dict) -> str | None:
    for key in ("url", "thumbnail"):
        m = _VID_RE.search(str(song.get(key) or ""))
        if m:
            return m.group(1)
    return None


def _candidates(song: dict) -> list[str]:
    """Best-quality-first list of cover URLs / local paths."""
    out: list[str] = []
    thumb = song.get("thumbnail")
    if thumb and os.path.isfile(str(thumb)):
        return [str(thumb)]
    vid = _video_id(song)
    if vid:
        out.append(f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg")
        out.append(f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
    if thumb and str(thumb).startswith("http") and thumb not in out:
        out.append(str(thumb))
    return out


async def _fetch(src: str) -> bytes | None:
    if os.path.isfile(src):
        with open(src, "rb") as f:
            return f.read()
    try:
        timeout = aiohttp.ClientTimeout(total=7)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(src) as resp:
                if resp.status != 200:
                    return None
                data = await resp.read()
                # ytimg serves a tiny grey placeholder for some sizes
                return data if len(data) > 2500 else None
    except Exception as e:  # noqa: BLE001
        LOGGER.debug(f"[banner] fetch failed {src}: {e}")
        return None


def _font(size: int):
    from PIL import ImageFont

    for path in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size)
        except Exception:  # noqa: BLE001
            continue
    try:
        return ImageFont.load_default(size)
    except Exception:  # noqa: BLE001
        return None


def _compose(raw: bytes, label: str, duration: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    art = Image.open(io.BytesIO(raw)).convert("RGB")

    # Background: cover-crop to 16:9, blur, darken
    bg = ImageOps.fit(art, (W, H), method=Image.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (10, 10, 18)), 0.48)

    # Foreground card
    cw, ch = 720, 405
    card = ImageOps.fit(art, (cw, ch), method=Image.LANCZOS)
    mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, cw, ch), radius=34, fill=255)
    x, y = (W - cw) // 2, (H - ch) // 2 - 20

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (x, y + 18, x + cw, y + ch + 18), radius=34, fill=(0, 0, 0, 170)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    canvas = bg.convert("RGBA")
    canvas.alpha_composite(shadow)
    canvas.paste(card, (x, y), mask)

    # Pill with label + duration
    font = _font(34)
    if font is not None:
        text = f"{label}   |   {duration}" if duration else label
        draw = ImageDraw.Draw(canvas)
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        tw, th = right - left, bottom - top
        pw, ph = tw + 64, th + 34
        px, py = (W - pw) // 2, y + ch + 44
        pill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(pill).rounded_rectangle(
            (px, py, px + pw, py + ph), radius=ph // 2, fill=(255, 255, 255, 235)
        )
        canvas.alpha_composite(pill)
        draw = ImageDraw.Draw(canvas)
        draw.text((px + 32 - left, py + 17 - top), text, font=font, fill=(20, 20, 30))

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()


def _ascii(text: str) -> str:
    return re.sub(r"[^\x20-\x7e]", "", text or "").strip()


async def get_banner(song: dict, label: str = "NOW PLAYING") -> str | None:
    """
    Returns a local jpg path when the banner could be built, otherwise the best
    plain cover URL (Telegram can fetch it itself), otherwise None.
    """
    sources = _candidates(song)
    fallback = next((s for s in sources if s.startswith("http")), None)

    if not getattr(config, "BANNER_ENABLED", 1):
        return fallback

    os.makedirs(config.BANNER_CACHE_DIR, exist_ok=True)
    key = _video_id(song) or hashlib.md5(str(song.get("url")).encode()).hexdigest()[:12]
    tag = re.sub(r"\W+", "", _ascii(label)) or "x"
    out_path = os.path.join(config.BANNER_CACHE_DIR, f"{key}_{tag}.jpg")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 0:
        return out_path

    # all candidates are requested AT THE SAME TIME (one slow or blocked host no longer delays the rest);
    # the best-quality one that succeeds wins
    raw = None
    tasks = [asyncio.create_task(_fetch(s)) for s in sources]
    try:
        for t in tasks:
            raw = await t
            if raw:
                break
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
    if not raw:
        return fallback

    try:
        data = await asyncio.to_thread(
            _compose, raw, _ascii(label) or "MUSIC", str(song.get("duration") or "")
        )
        with open(out_path, "wb") as f:
            f.write(data)
        return out_path
    except Exception as e:  # noqa: BLE001
        LOGGER.warning(f"[banner] compose failed ({e}); using plain cover")
        return fallback


def cleanup_old_banners(max_age: int = 6 * 3600) -> int:
    """Remove banners older than max_age seconds. Called by the watchdog."""
    import time

    d = config.BANNER_CACHE_DIR
    if not os.path.isdir(d):
        return 0
    n, now = 0, time.time()
    for name in os.listdir(d):
        fp = os.path.join(d, name)
        try:
            if os.path.isfile(fp) and now - os.path.getmtime(fp) > max_age:
                os.remove(fp)
                n += 1
        except Exception:  # noqa: BLE001
            continue
    return n
