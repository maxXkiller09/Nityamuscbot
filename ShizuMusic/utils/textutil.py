"""Small dependency-free text helpers (unit-testable on their own)."""

import re

_BRACKETS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_NOISE = re.compile(
    r"\b(?:official|music\s+video|video|lyrical|lyrics?|audio|full\s+song|full\s+video|"
    r"hd|hq|4k|8k|1080p|720p|remastered|visuali[sz]er|mv|ft\.?|feat\.?|"
    r"out\s+now|new\s+song|latest)\b",
    re.IGNORECASE,
)
_SEPARATORS = re.compile(r"[|•·~]+")
_SPACES = re.compile(r"\s+")


def clean_title(title: str, max_len: int = 80) -> str:
    """
    Turn a noisy YouTube title into a good search seed.

        "Tum Hi Ho (Official Video) | Arijit Singh | Aashiqui 2"
            -> "Tum Hi Ho Arijit Singh Aashiqui 2"
    """
    original = (title or "").strip()
    t = _BRACKETS.sub(" ", original)
    t = _SEPARATORS.sub(" ", t)
    t = _NOISE.sub(" ", t)
    t = re.sub(r"\s[-–—]\s*$", "", t)           # dangling dash at the end
    t = _SPACES.sub(" ", t).strip(" -–—:,.")
    if not t:                                    # everything was noise: keep the original
        t = _SPACES.sub(" ", original)
    return t[:max_len].strip()
