"""Decide which cached downloads to delete so the cache stays under a size cap."""

from __future__ import annotations


def plan_evictions(
    files: list[tuple[str, int, float]],
    cap_bytes: int,
    protected: set[str] | None = None,
) -> list[str]:
    """
    files     – (path, size_bytes, mtime) for every cached file
    cap_bytes – maximum total size to keep (<= 0 disables the cap)
    protected – paths that must never be deleted (queued / playing songs)

    Returns the paths to delete, oldest first, until the total fits the cap.
    Protected files count towards the total but are never returned.
    """
    if cap_bytes <= 0:
        return []
    protected = protected or set()
    total = sum(size for _, size, _ in files)
    if total <= cap_bytes:
        return []
    out: list[str] = []
    for path, size, _ in sorted(files, key=lambda f: f[2]):
        if total <= cap_bytes:
            break
        if path in protected:
            continue
        out.append(path)
        total -= size
    return out
