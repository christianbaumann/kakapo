"""The loop length for a background bed and the shape check on a sound description a model wrote."""
from __future__ import annotations

import re

from .language_request import QUOTES

# A short continuous bed can be extended locally without asking the
# sound generator for an entire passage. One-shot effects are never looped.
TEXTURE_SECONDS = 30.


MAX_DESCRIPTION = 350


def problem(value):
    """A fixed, localizable reason. Never repeat private content from the request."""
    if not isinstance(value, str) or not value.strip(" ,.;。"):
        return "Describe the sound to generate.", "请描述需要生成的声音。"
    if len(value.strip()) > MAX_DESCRIPTION:
        return f"Keep sound descriptions under {MAX_DESCRIPTION + 1} characters.", f"声音描述最多 {MAX_DESCRIPTION} 个字符。"
    if re.search(r"[\x00-\x1f/\\{}<>]", value):
        return "Remove slashes, paths, markup and line breaks from the sound description.", "请去掉声音描述中的斜杠、路径、标记和换行。"
    if re.search(QUOTES, value):
        return "Describe the sound without quotes or spoken dialogue.", "请去掉声音描述中的引号和对白。"
    return None


def nonverbal(value):
    return problem(value) is None
