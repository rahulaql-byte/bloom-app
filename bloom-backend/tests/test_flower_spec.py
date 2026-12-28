"""Offline tests for flower_spec parsing and sanitising (no network, no model calls).

Run from bloom-backend:   python -m unittest tests.test_flower_spec -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flower_spec as fs  # noqa: E402

GOOD = {
    "interpretation": {
        "summary": "Relief and guilt in one hand.",
        "emotions": [{"name": "relief", "weight": 0.4}, {"name": "guilt", "weight": 0.35}, {"name": "hope", "weight": 0.25}],
        "valence": 0.1, "arousal": 0.5, "imagery": ["open door", "an empty chair"], "season": "autumn", "timeOfDay": "dusk",
    },
    "flower": {
        "species": "cherry", "intensity": 0.6, "traits": {"openness": 0.4, "fragility": 0.7, "tension": 0.5},
        "palette": {"primary": "#b9788a", "secondary": "#e6b8a2", "surreal": "#7aa0b8", "stem": "#5d6b4f", "centre": "#c9a05a"},
    },
    "rationale": "A cherry blossom is lovely and brief.",
}
POEM = ["steam on the window", "two shadows keep slow time", "the kettle forgets"]


class ExtractJson(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(fs.extract_json(json.dumps(GOOD))["flower"]["species"], "cherry")

    def test_fenced_with_prose(self):
        raw = "Here you go:\n```json\n" + json.dumps(GOOD) + "\n```\nHope that helps!"
        self.assertEqual(fs.extract_json(raw)["flower"]["species"], "cherry")

    def test_trailing_comma(self):
        self.assertEqual(fs.extract_json('{"a": [1, 2,], "b": 1,}'), {"a": [1, 2], "b": 1})

    def test_braces_inside_strings(self):
        self.assertEqual(fs.extract_json('{"a": "x } y { z"}'), {"a": "x } y { z"})

    def test_truncated_is_repaired(self):
        raw = json.dumps(GOOD)[:-30]
        parsed = fs.extract_json(raw)
        self.assertEqual(parsed["flower"]["species"], "cherry")

    def test_no_json(self):
        with self.assertRaises(ValueError):
            fs.extract_json("I am sorry, I cannot do that.")


class Sanitize(unittest.TestCase):
    def test_good_spec_roundtrip(self):
        spec = fs.sanitize(GOOD, POEM)
        self.assertEqual(spec["schema"], "bloom.flower/1")
        self.assertEqual(spec["flower"]["species"], "cherry")
        self.assertEqual(spec["poem"]["lines"], POEM)
        self.assertAlmostEqual(sum(e["weight"] for e in spec["interpretation"]["emotions"]), 1.0, places=2)
        self.assertEqual(len(spec["flower"]["palette"]), 5)
        self.assertIsInstance(spec["seed"], int)

    def test_unknown_species_rejected(self):
        bad = json.loads(json.dumps(GOOD)); bad["flower"]["species"] = "orchid"
        with self.assertRaises(ValueError):
            fs.sanitize(bad, POEM)

    def test_held_back_species_rejected(self):
        bad = json.loads(json.dumps(GOOD)); bad["flower"]["species"] = "hydrangea"
        with self.assertRaises(ValueError):
            fs.sanitize(bad, POEM)

    def test_no_emotions_rejected(self):
        bad = json.loads(json.dumps(GOOD)); bad["interpretation"]["emotions"] = []
        with self.assertRaises(ValueError):
            fs.sanitize(bad, POEM)

    def test_numbers_clamped_and_junk_dropped(self):
        bad = json.loads(json.dumps(GOOD))
        bad["flower"]["intensity"] = 9
        bad["flower"]["traits"] = {"openness": -4, "fragility": "x", "tension": None}
        bad["flower"]["palette"] = {"primary": "red", "secondary": "#12345", "stem": "#3a5a4a", "evil": "#ffffff"}
        bad["interpretation"]["valence"] = 50
        spec = fs.sanitize(bad, POEM)
        self.assertEqual(spec["flower"]["intensity"], 1.0)
        self.assertEqual(spec["flower"]["traits"]["openness"], 0.0)
        self.assertEqual(spec["flower"]["traits"]["fragility"], 0.4)       # default for junk
        self.assertEqual(spec["flower"]["palette"], {"stem": "#3a5a4a"})   # only valid hex survives, no extra keys
        self.assertEqual(spec["interpretation"]["valence"], 1.0)

    def test_long_text_truncated_and_emotions_capped(self):
        big = json.loads(json.dumps(GOOD))
        big["interpretation"]["summary"] = "x" * 5000
        big["rationale"] = "y" * 5000
        big["interpretation"]["emotions"] = [{"name": f"e{i}", "weight": 0.2} for i in range(12)]
        spec = fs.sanitize(big, POEM)
        self.assertLessEqual(len(spec["interpretation"]["summary"]), 300)
        self.assertLessEqual(len(spec["rationale"]), 400)
        self.assertEqual(len(spec["interpretation"]["emotions"]), 4)

    def test_not_an_object(self):
        with self.assertRaises(ValueError):
            fs.sanitize([1, 2, 3], POEM)


class PromptFile(unittest.TestCase):
    def test_prompt_lists_every_allowed_species_and_not_hydrangea(self):
        text = fs._system_prompt()
        for name in fs.SPECIES:
            self.assertIn(f"- {name}:", text)
        self.assertNotIn("- hydrangea:", text)


if __name__ == "__main__":
    unittest.main()
