"""Shared rendered-text guard from the intelligence contract."""

import re

EMOJI_RE = re.compile("[\U0001f000-\U0001faff☀-➿⭐⭕️]")


def has_emoji(text: str) -> bool:
    return EMOJI_RE.search(text) is not None
