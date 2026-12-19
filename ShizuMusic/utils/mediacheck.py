"""
Is this file really audio/video?

Why: a download can finish "successfully" and still not be media — an HTML/JSON error page
saved under the song's name, a truncated file, a proxy hiccup.  pytgcalls then runs ``ffprobe``,
gets EMPTY output and fails with ``JSONDecodeError: Expecting value: line 1 column 1`` — and
because finished files are reused from disk, EVERY replay of that song failed the same way.

* ``sniff(path)``        instant check of the file's first bytes (no subprocess)
* ``probe(path)``        asks ffprobe and returns its real error text (diagnostics / last resort)
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil

MIN_BYTES = 8192

_MP4_BOXES = (b"ftyp", b"styp", b"moof", b"mdat", b"moov", b"free", b"wide", b"skip")


def _snippet(head: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else "." for b in head[:60])


def sniff_bytes(head: bytes, size: int) -> tuple[bool, str]:
    """Pure check on the first bytes of a file.  Unknown formats are allowed (ffprobe decides)."""
    if size < MIN_BYTES:
        return False, f"only {size} bytes"
    h = head[:512]
    if h[4:8] in _MP4_BOXES:                                   # mp4 / m4a / mov
        return True, "mp4"
    if h[:3] == b"ID3" or (len(h) > 1 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0):
        return True, "mp3/aac"
    if h[:4] in (b"OggS", b"fLaC", b"RIFF", b"\x1a\x45\xdf\xa3", b"FORM") or h[:5] == b"#!AMR":
        return True, "ogg/flac/wav/webm"
    stripped = h.lstrip()
    low = stripped[:200].lower()
    if stripped[:1] in (b"<", b"{", b"[") or low.startswith((b"error", b"not found", b"forbidden")) or b"<html" in low:
        return False, f"text, not media: {_snippet(stripped)!r}"
    return True, "unknown signature"


def sniff(path: str) -> tuple[bool, str]:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(512)
    except OSError as e:
        return False, f"unreadable: {e}"
    return sniff_bytes(head, size)


_TOOL_FAILURES = (
    "error while loading shared libraries", "cannot open shared object file", "exec format error",
    "no such file or directory: 'ffprobe'", "ffprobe could not start", "ffprobe not found",
    "permission denied", "cannot execute", "libblas", "libpulse", "version `glibc",
)


def is_tool_failure(message: str) -> bool:
    """
    True when `message` (ffprobe's error text) says ffprobe ITSELF cannot run — a missing library, a bad
    binary — rather than the media being unreadable.  Re-downloading the song cannot fix that.
    """
    low = (message or "").lower()
    return any(p in low for p in _TOOL_FAILURES)


async def probe(path: str, timeout: float = 20) -> tuple[bool, str]:
    """
    ffprobe the file.  Returns (ok, message) — message is ffprobe's own error text when it
    fails, which is exactly what pytgcalls hides behind the JSONDecodeError.
    """
    exe = shutil.which("ffprobe")
    if not exe:
        return True, "ffprobe not found (skipped)"
    try:
        proc = await asyncio.create_subprocess_exec(
            exe, "-v", "error", "-show_entries", "format=duration:stream=codec_type",
            "-of", "json", path,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            return False, f"ffprobe timed out after {timeout:.0f}s"
    except OSError as e:
        return True, f"ffprobe could not start ({e})"
    text = err.decode("utf-8", "ignore").strip()[-300:]
    if proc.returncode != 0 or not out.strip():
        return False, text or f"ffprobe exit {proc.returncode}, no output"
    try:
        data = json.loads(out)
    except ValueError:
        return False, text or "ffprobe printed invalid JSON"
    if not data.get("streams"):
        return False, text or "no audio/video streams found"
    return True, "ok"
