"""A flower nobody thought of: every number the AI may set is drawn evenly from its whole range, and every colour from all
colours. The rule is fixed and the draw repeats exactly for the same key, so it can be published with the work."""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import flower_spec  # noqa: E402


def chance_flower(key: str) -> dict:
    rnd = random.Random("bloom chance flower: " + key)
    part = rnd.random
    drawn = {
        "layers": [{"petals": rnd.randint(1, 34), **{k: part() for k in flower_spec._LAYER_FIELDS}} for _ in range(rnd.randint(1, 5))],
        "heart": {"size": part(), "threads": rnd.randint(0, 30)},
        "leaves": {"count": rnd.randint(0, 3), "length": part(), "width": part()},
        "stem": {"height": part(), "lean": rnd.uniform(-1, 1)},
        "facing": part(), "irregularity": part(), "scale": part(),
        "colours": {k: f"#{rnd.randrange(1 << 24):06x}" for k in flower_spec._COLOUR_ROLES},
    }
    spec = flower_spec.sanitize_open({"reading": "", "why": "Every number was drawn by chance, without AI.", "flower": drawn}, [])
    spec["seed"] = rnd.randint(1, 2_000_000_000)
    return spec
