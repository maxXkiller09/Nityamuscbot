"""
Make ffmpeg / ffprobe runnable on Heroku (apt buildpack).

The problem (your log):
    /app/.apt/usr/bin/ffprobe: error while loading shared libraries:
    libpulsecommon-16.1.so: cannot open shared object file

The apt buildpack unpacks packages under ``/app/.apt`` and adds the main library folders to
``LD_LIBRARY_PATH`` — but not sub-folders such as ``usr/lib/x86_64-linux-gnu/pulseaudio`` where
``libpulsecommon`` lives.  ffprobe/ffmpeg then refuse to start, pytgcalls gets EMPTY output
from ffprobe and every song fails.

The fix (automatic, at start-up, no Heroku settings needed):
  1. add the known sub-folders (pulseaudio) found under ``.apt`` to ``LD_LIBRARY_PATH``;
  2. run ``ffprobe -version`` / ``ffmpeg -version``; if the loader still names a missing
     library, search ``.apt`` for exactly that file, add its folder and try again (up to 8 times).

Child processes (ffprobe, ffmpeg started by pytgcalls) inherit ``os.environ``, so changing it in
this process is enough.  Folders are APPENDED so nothing the buildpack set is ever shadowed.
"""

from __future__ import annotations

import glob
import logging
import os
import platform
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

LOGGER = logging.getLogger(__name__)

# Folder for symlinks we create ourselves (see make_shim).  /tmp is always writable on Heroku.
SHIM_DIR = os.path.join(tempfile.gettempdir(), "shizu-libs")

_MISSING = re.compile(r"error while loading shared libraries:\s*([^:\s]+):")
_SEARCH_BASES = ("usr/lib", "lib", "usr/local/lib")


def apt_roots() -> list[str]:
    cands = [os.path.join(os.environ.get("HOME", ""), ".apt"), "/app/.apt"]
    out: list[str] = []
    for c in cands:
        if c and os.path.isdir(c) and c not in out:
            out.append(c)
    return out


def lib_roots() -> list[str]:
    """Where to look for a missing library: the apt buildpack's folder first, then the system itself."""
    return apt_roots() + ["/"]


def add_library_dir(path: str) -> bool:
    """Append `path` to LD_LIBRARY_PATH.  False if it was already there."""
    parts = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
    if path in parts:
        return False
    parts.append(path)
    os.environ["LD_LIBRARY_PATH"] = ":".join(parts)
    return True


def find_library(name: str, roots: list[str] | None = None, max_depth: int = 4) -> str | None:
    """Folder (under the apt roots, then the system) that contains the shared library `name`."""
    for root in roots if roots is not None else lib_roots():
        for base in _SEARCH_BASES:
            top = os.path.join(root, base)
            if not os.path.isdir(top):
                continue
            for dirpath, dirnames, filenames in os.walk(top):
                if dirpath[len(top):].count(os.sep) >= max_depth:
                    dirnames[:] = []
                if name in filenames and os.path.exists(os.path.join(dirpath, name)):
                    return dirpath                    # must really open (not a dangling symlink)
    return None


def find_variant(name: str, roots: list[str] | None = None, max_depth: int = 4) -> str | None:
    """
    Full path of a versioned copy of library `name` — e.g. ``libblas.so.3`` -> ``.../blas/libblas.so.3.12.0``.

    Debian/Ubuntu create ``libblas.so.3`` (and liblapack.so.3 ...) with ``update-alternatives`` in the
    package's install script.  Heroku's apt buildpack only unpacks the files, so only the versioned
    file exists and the name the program asks for does not.
    """
    best: str | None = None
    for root in roots if roots is not None else lib_roots():
        for base in _SEARCH_BASES:
            top = os.path.join(root, base)
            if not os.path.isdir(top):
                continue
            for dirpath, dirnames, filenames in os.walk(top):
                if dirpath[len(top):].count(os.sep) >= max_depth:
                    dirnames[:] = []
                for f in filenames:
                    if f.startswith(name + "."):
                        full = os.path.join(dirpath, f)
                        if os.path.exists(full) and (best is None or len(f) < len(os.path.basename(best))):
                            best = full
    return best


def make_shim(name: str, target: str) -> str:
    """Create ``SHIM_DIR/<name>`` -> target (the exact file name the loader asks for) and return SHIM_DIR."""
    os.makedirs(SHIM_DIR, exist_ok=True)
    link = os.path.join(SHIM_DIR, name)
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(target, link)
    return SHIM_DIR


def add_known_dirs(roots: list[str] | None = None) -> list[str]:
    """The sub-folders the buildpack forgets (pulseaudio, ...)."""
    added = []
    for root in roots if roots is not None else apt_roots():
        for d in sorted(glob.glob(os.path.join(root, "usr/lib/*/pulseaudio"))):
            if os.path.isdir(d) and add_library_dir(d):
                added.append(d)
    return added


def heal(error_text: str, roots: list[str] | None = None) -> bool:
    """If `error_text` is a 'missing shared library' error and we can find it, fix the path."""
    m = _MISSING.search(error_text or "")
    if not m:
        return False
    name = m.group(1)
    folder = find_library(name, roots)
    if folder:
        return add_library_dir(folder)
    target = find_variant(name, roots)             # only a versioned file exists -> give it the right name
    if target:
        LOGGER.info(f"[ffmpeg] {name} is missing but {target} exists — linking it under the expected name")
        add_library_dir(make_shim(name, target))
        return True
    return False


STATIC_DIRS = (
    "/app/vendor/ffmpeg", "/app/vendor/ffmpeg/bin", "/app/.heroku/vendor/ffmpeg",
)


def _static_dirs() -> list[str]:
    home = os.environ.get("HOME", "")
    extra = [os.path.join(home, "vendor/ffmpeg")] if home else []
    out: list[str] = []
    for d in list(STATIC_DIRS) + extra:
        if d not in out:
            out.append(d)
    return out


def _runs(path: str) -> tuple[bool, str]:
    try:
        r = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"{type(e).__name__}: {e}"
    if r.returncode == 0:
        return True, "ok"
    return False, (r.stderr or r.stdout or "").strip()[-300:] or f"exit {r.returncode}"


def _prepend_path(directory: str) -> None:
    parts = [p for p in os.environ.get("PATH", "").split(":") if p and p != directory]
    os.environ["PATH"] = ":".join([directory] + parts)


def _use_static(exe: str, dirs: list[str]) -> str | None:
    """A working static build of `exe` (e.g. from heroku-buildpack-ffmpeg-latest); put its folder first on PATH."""
    for d in dirs:
        cand = os.path.join(d, exe)
        if os.path.isfile(cand) and os.access(cand, os.X_OK) and _runs(cand)[0]:
            _prepend_path(d)
            return cand
    return None


def pulse_report(roots: list[str] | None = None) -> str:
    """Where is libpulsecommon on this server? (for /ffmpeg)"""
    found: list[str] = []
    for root in roots if roots is not None else apt_roots():
        found += glob.glob(os.path.join(root, "usr/lib/*/pulseaudio/libpulsecommon*.so"))
        found += glob.glob(os.path.join(root, "usr/lib/*/libpulse.so*"))
    return ", ".join(found) if found else "NOT found under .apt (is libpulse0 in the Aptfile?)"


STATIC_DIR = os.path.join(tempfile.gettempdir(), "shizu-ffmpeg")
STATIC_URLS = {
    "x86_64": "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz",
    "amd64": "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz",
    "aarch64": "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-arm64-static.tar.xz",
    "arm64": "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-arm64-static.tar.xz",
}


def download_static_ffmpeg(url: str | None = None, dest: str | None = None, timeout: int = 120) -> str | None:
    """
    Download a self-contained (static) ffmpeg + ffprobe — they need NO system libraries, so none of the
    apt-buildpack library problems can happen.  Returns the folder, or None when it did not work.
    Only the two executables are extracted, always to fixed file names inside `dest`.
    """
    dest = dest or STATIC_DIR
    want = ("ffmpeg", "ffprobe")

    def ready() -> bool:
        return all(os.access(os.path.join(dest, n), os.X_OK) for n in want)

    if ready():
        return dest
    url = url or STATIC_URLS.get(platform.machine().lower())
    if not url:
        LOGGER.error(f"[ffmpeg] no static build known for CPU '{platform.machine()}'")
        return None
    archive = os.path.join(dest, "download.tar.xz")
    try:
        os.makedirs(dest, exist_ok=True)
        LOGGER.info(f"[ffmpeg] downloading a static ffmpeg build (one time, ~30 MB) from {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "ShizuMusic-ffmpeg-setup/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(archive, "wb") as out:
            shutil.copyfileobj(resp, out, 1 << 20)
        with tarfile.open(archive, "r:xz") as tf:
            for member in tf:
                base = os.path.basename(member.name)
                if member.isfile() and base in want:
                    part = os.path.join(dest, base + ".part")
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    with open(part, "wb") as f:
                        shutil.copyfileobj(src, f, 1 << 20)
                    os.chmod(part, 0o755)
                    os.replace(part, os.path.join(dest, base))
    except Exception as e:  # noqa: BLE001
        LOGGER.error(f"[ffmpeg] static ffmpeg download failed: {type(e).__name__}: {e}")
        return None
    finally:
        try:
            os.remove(archive)
        except OSError:
            pass
    if ready():
        LOGGER.info(f"[ffmpeg] static ffmpeg ready in {dest}")
        return dest
    LOGGER.error("[ffmpeg] the downloaded archive did not contain ffmpeg and ffprobe")
    return None


def ensure_ffmpeg_works(roots: list[str] | None = None, exes=("ffprobe", "ffmpeg"),
                        static_dirs: list[str] | None = None, auto_download: bool | None = None,
                        static_url: str | None = None, prefer_static: bool = False) -> tuple[bool, str]:
    """
    Start-up self-check.  Returns (ok, message) and logs the outcome.

    Order: (1) fix the library path of the apt build and use it; (2) a static build already on disk
    (``/app/vendor/ffmpeg`` from heroku-buildpack-ffmpeg-latest); (3) download a static build
    (disable with FFMPEG_AUTO_DOWNLOAD=0).  ``prefer_static`` jumps straight to (3).
    """
    dirs = static_dirs if static_dirs is not None else _static_dirs()
    if auto_download is None:
        auto_download = os.environ.get("FFMPEG_AUTO_DOWNLOAD", "1").strip().lower() not in ("0", "false", "no", "off")
    added = add_known_dirs(roots)
    if added:
        LOGGER.info(f"[ffmpeg] added to LD_LIBRARY_PATH: {', '.join(added)}")

    problems: list[str] = []
    for exe in exes:
        err, working = "", False
        if prefer_static and auto_download:
            d = download_static_ffmpeg(static_url)
            if d and _use_static(exe, [d]):
                continue
        path = shutil.which(exe)
        if path:
            for _ in range(8):
                working, err = _runs(path)
                if working:
                    break
                if heal(err, roots):
                    LOGGER.info(f"[ffmpeg] {exe} needed a missing library — search path fixed, retrying")
                    continue
                break
        else:
            err = f"{exe} not found on PATH"
        if working:
            continue
        static = _use_static(exe, dirs)
        if not static and auto_download:
            d = download_static_ffmpeg(static_url)
            static = _use_static(exe, [d]) if d else None
        if static:
            LOGGER.warning(f"[ffmpeg] the apt {exe} cannot run ({err[-120:]}) — using the static build {static}")
            continue
        problems.append(f"{exe}: {err[-200:]}; automatic download of a static ffmpeg "
                        f"{'is disabled (FFMPEG_AUTO_DOWNLOAD=0)' if not auto_download else 'failed (see the log above)'}; "
                        "or add the buildpack https://github.com/jonathanong/heroku-buildpack-ffmpeg-latest.git")

    if problems:
        msg = "; ".join(problems)
        LOGGER.error(f"[ffmpeg] NOT working — {msg}")
        return False, msg
    LOGGER.info(f"[ffmpeg] ffmpeg + ffprobe start correctly ({shutil.which('ffprobe')})")
    return True, "ok"
