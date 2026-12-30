"""The open haiku: the same model as the guided one, given no list of feelings, moods, images or seasons.

The guided prompt in ai_pipeline.py is untouched. A reply that is not three lines is refused, never repaired beyond
removing an introduction such as "Here is a haiku:"."""

import hashlib
import json
import os
from functools import lru_cache

import replicate

_MODEL = "meta/meta-llama-3-70b-instruct"
_TEMPERATURE = 1.0
_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts", "haiku_open.txt")


@lru_cache(maxsize=1)
def _prompt() -> str:
    with open(_PATH, encoding="utf-8") as fh:
        return fh.read()


def _call(prompt: str) -> str:
    return "".join(replicate.run(_MODEL, input={
        "prompt": prompt, "system_prompt": _prompt(), "temperature": _TEMPERATURE, "top_p": 0.95, "max_tokens": 120,
    })).strip()


def three_lines(raw: str) -> list[str]:
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if len(lines) == 4 and lines[0].endswith(":"):
        lines = lines[1:]
    if len(lines) != 3 or any(len(ln) > 120 for ln in lines):
        raise ValueError("the poem was not three short lines")
    return lines


def generate_open_haiku(words: str) -> tuple[str, dict]:
    """Returns the poem and, for research, how it was made. One retry."""
    refused = []
    for _attempt in range(2):
        raw = _call(f"They wrote:\n{json.dumps(words, ensure_ascii=False)}")
        try:
            lines = three_lines(raw)
        except ValueError as exc:
            refused.append({"problem": str(exc), "reply": raw[:1000]})
            continue
        return "\n".join(lines), {"model": _MODEL, "temperature": _TEMPERATURE, "prompt_sha256": hashlib.sha256(_prompt().encode()).hexdigest(),
                                  "reply": raw[:1000], "refused": refused}
    raise RuntimeError("the poem came back incomplete twice")
