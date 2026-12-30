"""
flower_spec.py: turns a person's words and the poem made from them into a structured flower spec.

The spec follows schema "bloom.flower/1", which the frontend renderer (bloom-frontend/index.html)
reads. The model decides the emotions, the species and the colours. This module only parses and sanitises
what it says, so that nothing malformed or oversized is ever stored or sent to a browser.

The system prompt lives in prompts/flower_spec_system.txt and is shared with the dev tool
bloom-frontend/scripts/spec-lab.mjs, so the lab and production can never drift apart.
"""

import hashlib
import json
import os
import random
import re
from datetime import datetime, timezone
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


# ── The open flower ──────────────────────────────────────────────────────────
# Nothing here says which form or colour goes with which feeling, and no species is offered. The model sees only the
# person's words (not the poem, whose style is ours) and sets the numbers the renderer draws with.
# An incomplete answer is refused, never filled in, so whatever is drawn was chosen by the model.

_OPEN_PROMPT_PATH = os.path.join(os.path.dirname(_PROMPT_PATH), "flower_open_system.txt")
_OPEN_TEMPERATURE = 1.0
_LAYER_FIELDS = ("length", "width", "widest", "point", "openness", "curl", "notch")
_COLOUR_ROLES = {"petalTip": "primary", "petalBase": "secondary", "petalEdge": "surreal", "stem": "stem", "heart": "centre"}


@lru_cache(maxsize=1)
def _open_prompt() -> str:
    with open(_OPEN_PROMPT_PATH, encoding="utf-8") as fh:
        return fh.read()


def _call_open(prompt: str) -> str:
    output = replicate.run(
        _MODEL,
        input={"prompt": prompt, "system_prompt": _open_prompt(), "temperature": _OPEN_TEMPERATURE, "top_p": 0.95, "max_tokens": 1500},
    )
    return "".join(output).strip()


def _need(box, key, lo, hi, where, whole=False):
    """A number the model must have given. Out-of-range is held at the limit; missing is an error."""
    v = box.get(key) if isinstance(box, dict) else None
    try:
        n = float(v)
    except (TypeError, ValueError):
        n = float("nan")
    if n != n or isinstance(v, bool):
        raise ValueError(f"{where}.{key} is missing or not a number")
    n = max(lo, min(hi, n))
    return int(round(n)) if whole else round(n, 3)


def sanitize_open(parsed: dict, poem_lines: list[str]) -> dict:
    """Check the model's own form and pass it on. Raises ValueError if any part of it is missing."""
    fl = parsed.get("flower") if isinstance(parsed, dict) else None
    if not isinstance(fl, dict):
        raise ValueError("flower is missing")
    rings = fl.get("layers")
    if not isinstance(rings, list) or not rings:
        raise ValueError("flower.layers is missing")
    layers = []
    for i, ring in enumerate(rings[:5]):
        layer = {"petals": _need(ring, "petals", 1, 34, f"layers[{i}]", whole=True)}
        layer.update({k: _need(ring, k, 0, 1, f"layers[{i}]") for k in _LAYER_FIELDS})
        layers.append(layer)
    colours, palette = fl.get("colours", fl.get("colors")), {}
    for theirs, ours in _COLOUR_ROLES.items():
        c = colours.get(theirs) if isinstance(colours, dict) else None
        c = "#" + c.strip().lstrip("#") if isinstance(c, str) else ""  # the same colour, however the "#" was written
        if not _HEX.match(c):
            raise ValueError(f"colours.{theirs} is missing or is not # followed by six hex digits")
        palette[ours] = c.lower()
    return {
        "schema": SCHEMA,
        "seed": random.randint(1, 2_000_000_000),
        "interpretation": {"summary": _text(parsed.get("reading"), 400)},
        "flower": {
            "form": {
                "layers": layers,
                "heart": {"size": _need(fl.get("heart"), "size", 0, 1, "heart"), "threads": _need(fl.get("heart"), "threads", 0, 30, "heart", whole=True)},
                "leaves": {"count": _need(fl.get("leaves"), "count", 0, 3, "leaves", whole=True),
                           "length": _need(fl.get("leaves"), "length", 0, 1, "leaves"), "width": _need(fl.get("leaves"), "width", 0, 1, "leaves")},
                "stem": {"height": _need(fl.get("stem"), "height", 0, 1, "stem"), "lean": _need(fl.get("stem"), "lean", -1, 1, "stem")},
                "facing": _need(fl, "facing", 0, 1, "flower"),
                "irregularity": _need(fl, "irregularity", 0, 1, "flower"),
            },
            "intensity": _need(fl, "scale", 0, 1, "flower"),
            "palette": palette,
        },
        "poem": {"form": "haiku", "lines": poem_lines},
        "rationale": _text(parsed.get("why"), 400),
    }


class OpenFlowerRefused(RuntimeError):
    """Neither reply could be drawn. `refused` holds both replies and what was wrong with each."""

    def __init__(self, refused: list[dict]):
        super().__init__("Open flower generation failed: " + "; then: ".join(r["problem"] for r in refused))
        self.refused = refused


def generate_open_flower(emotion_text: str, poem_text: str) -> dict:
    """Let the model shape a flower from the words alone. One retry. How it was made is kept with it, privately, for research."""
    poem_lines = [ln.strip() for ln in poem_text.splitlines() if ln.strip()][:6]
    base = f"They wrote:\n{json.dumps(emotion_text, ensure_ascii=False)}"
    prompt, refused = base, []
    for _attempt in range(2):
        raw = _call_open(prompt)
        try:
            spec = sanitize_open(extract_json(raw), poem_lines)
        except (ValueError, json.JSONDecodeError) as exc:
            refused.append({"problem": str(exc), "reply": raw[:6000]})
            prompt = f"{base}\n\nYour previous reply could not be used ({exc}). Reply again with the complete JSON object only."
            continue
        spec["made"] = {
            "mode": "open", "model": _MODEL, "temperature": _OPEN_TEMPERATURE, "prompt_sha256": hashlib.sha256(_open_prompt().encode()).hexdigest(),
            "at": datetime.now(timezone.utc).isoformat(), "reply": raw[:6000], "refused": refused,
        }
        return spec
    raise OpenFlowerRefused(refused)
