"""
flower_spec.py: turns a person's words and the poem made from them into a structured flower spec.

The spec follows schema "bloom.flower/1", which the frontend renderer (bloom-frontend/flower-prototype.html)
reads. The model decides the emotions, the species and the colours. This module only parses and sanitises
what it says, so that nothing malformed or oversized is ever stored or sent to a browser.

The system prompt lives in prompts/flower_spec_system.txt and is shared with the dev tool
bloom-frontend/scripts/spec-lab.mjs, so the lab and production can never drift apart.
"""

import json
import os
import random
import re
from functools import lru_cache

import replicate

SCHEMA = "bloom.flower/1"
_MODEL = "meta/meta-llama-3-70b-instruct"
_PROMPT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts", "flower_spec_system.txt")

# Species the renderer draws well. Hydrangea is held back until it has real floret clusters.
SPECIES = ("sunflower", "peony", "poppy", "cherry", "lotus", "anemone", "jasmine")
_PALETTE_KEYS = ("primary", "secondary", "surreal", "stem", "centre")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


@lru_cache(maxsize=1)
def _system_prompt() -> str:
    with open(_PROMPT_PATH, encoding="utf-8") as fh:
        return fh.read()


def _user_prompt(emotion_text: str, poem_lines: list[str]) -> str:
    poem = "Poem:\n" + "\n".join(poem_lines) + "\n" if poem_lines else "Poem: (none)\n"
    return f'Person wrote: "{emotion_text}"\n{poem}Reply:'


def _call_model(prompt: str) -> str:
    output = replicate.run(
        _MODEL,
        input={
            "prompt": prompt,
            "system_prompt": _system_prompt(),
            "temperature": 0.8,
            "top_p": 0.9,
            "max_tokens": 1500,
        },
    )
    return "".join(output).strip()


# ── Parsing ──────────────────────────────────────────────────────────────────


def extract_json(raw: str) -> dict:
    """Pull the first JSON object out of a model reply: tolerant of code fences, prose, trailing commas and truncation."""
    s = re.sub(r"```(?:json)?", "", raw, flags=re.IGNORECASE)
    start = s.find("{")
    if start < 0:
        raise ValueError("no JSON object in reply")

    depth, in_str, esc = 0, False, False
    for i in range(start, len(s)):
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return json.loads(re.sub(r",\s*([}\]])", r"\1", s[start : i + 1]))

    # Truncated reply: close any open string and brackets, then see whether it parses.
    t = re.sub(r",\s*$", "", s[start:])
    stack, in_str, esc = [], False, False
    for c in t:
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == "{":
            stack.append("}")
        elif c == "[":
            stack.append("]")
        elif c in "}]" and stack:
            stack.pop()
    repaired = (t + '"' if in_str else t)
    repaired = re.sub(r",\s*$", "", repaired) + "".join(reversed(stack))
    try:
        return json.loads(repaired)
    except json.JSONDecodeError as exc:
        raise ValueError("unterminated JSON object") from exc


# ── Sanitising ───────────────────────────────────────────────────────────────


def _num(v, lo, hi, default):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    if n != n:  # NaN
        return default
    return max(lo, min(hi, n))


def _text(v, limit):
    return v.strip()[:limit] if isinstance(v, str) else ""


def sanitize(parsed: dict, poem_lines: list[str]) -> dict:
    """Validate and clamp the model's answer into a complete, safe spec. Raises ValueError if it is unusable."""
    if not isinstance(parsed, dict):
        raise ValueError("reply is not a JSON object")
    interp_in = parsed.get("interpretation") if isinstance(parsed.get("interpretation"), dict) else {}
    flower_in = parsed.get("flower") if isinstance(parsed.get("flower"), dict) else {}

    emotions = []
    for e in (interp_in.get("emotions") or [])[:4]:
        if isinstance(e, dict) and _text(e.get("name"), 40):
            emotions.append({"name": _text(e.get("name"), 40), "weight": max(0.0, _num(e.get("weight"), 0, 1, 0.0))})
    if not emotions:
        raise ValueError("no emotions in the interpretation")
    total = sum(e["weight"] for e in emotions) or float(len(emotions))
    for e in emotions:
        e["weight"] = round((e["weight"] or 1.0) / total, 3)

    species = _text(flower_in.get("species"), 20).lower()
    if species not in SPECIES:
        raise ValueError(f"unknown species {species!r}")

    traits_in = flower_in.get("traits") if isinstance(flower_in.get("traits"), dict) else {}
    palette_in = flower_in.get("palette") if isinstance(flower_in.get("palette"), dict) else {}
    palette = {k: palette_in[k] for k in _PALETTE_KEYS if isinstance(palette_in.get(k), str) and _HEX.match(palette_in[k])}

    imagery = [_text(x, 40) for x in (interp_in.get("imagery") or []) if isinstance(x, str)][:4]

    return {
        "schema": SCHEMA,
        "seed": random.randint(1, 2_000_000_000),
        "interpretation": {
            "summary": _text(interp_in.get("summary"), 300),
            "emotions": emotions,
            "valence": round(_num(interp_in.get("valence"), -1, 1, 0.0), 3),
            "arousal": round(_num(interp_in.get("arousal"), 0, 1, 0.5), 3),
            "imagery": [x for x in imagery if x],
            "season": _text(interp_in.get("season"), 30),
            "timeOfDay": _text(interp_in.get("timeOfDay"), 30),
        },
        "flower": {
            "species": species,
            "intensity": round(_num(flower_in.get("intensity"), 0, 1, 0.6), 3),
            "traits": {
                "openness": round(_num(traits_in.get("openness"), 0, 1, 0.6), 3),
                "fragility": round(_num(traits_in.get("fragility"), 0, 1, 0.4), 3),
                "tension": round(_num(traits_in.get("tension"), 0, 1, 0.5), 3),
            },
            "palette": palette,
        },
        "poem": {"form": "haiku", "lines": poem_lines},
        "rationale": _text(parsed.get("rationale"), 400),
    }


# ── Public entry point ───────────────────────────────────────────────────────


def generate_flower_spec(emotion_text: str, poem_text: str) -> dict:
    """Ask the model for a flower spec. One repair retry; raises RuntimeError if it still cannot be read."""
    poem_lines = [ln.strip() for ln in poem_text.splitlines() if ln.strip()][:6]
    base = _user_prompt(emotion_text, poem_lines)

    last_error = "unknown"
    prompt = base
    for _attempt in range(2):
        raw = _call_model(prompt)
        try:
            return sanitize(extract_json(raw), poem_lines)
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            prompt = (
                f"{base}\n\nYour previous reply could not be used ({last_error}). "
                "Reply again with ONLY the JSON object, using exactly the species ids and fields described."
            )
    raise RuntimeError(f"Flower spec generation failed: {last_error}")
