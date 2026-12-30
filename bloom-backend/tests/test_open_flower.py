"""The open flower: whatever is drawn was chosen by the model, and we never tell it which form suits which feeling (offline).

Run from bloom-backend:   python -m unittest tests.test_open_flower -v
"""

import copy
import json
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flower_spec as fs  # noqa: E402

RING = {"petals": 7, "length": 0.4, "width": 0.2, "widest": 0.6, "point": 0.9, "openness": 0.3, "curl": 0.1, "notch": 0}
GOOD = {"reading": "made-up reading", "why": "made-up reason", "flower": {
    "layers": [RING, {**RING, "petals": 3}], "heart": {"size": 0.2, "threads": 4}, "leaves": {"count": 1, "length": 0.5, "width": 0.3},
    "stem": {"height": 0.7, "lean": -0.4}, "facing": 0.5, "irregularity": 0.6, "scale": 0.8,
    "colours": {"petalBase": "#102030", "petalTip": "#AABBCC", "petalEdge": "#445566", "stem": "#223311", "heart": "#998877"}}}


class OpenFlower(unittest.TestCase):
    def test_the_models_choices_arrive_unchanged(self):
        flower = fs.sanitize_open(copy.deepcopy(GOOD), ["a"])["flower"]
        self.assertEqual(flower["form"]["layers"], GOOD["flower"]["layers"])
        self.assertEqual(flower["form"]["stem"], GOOD["flower"]["stem"])
        self.assertEqual(flower["palette"], {"primary": "#aabbcc", "secondary": "#102030", "surreal": "#445566", "stem": "#223311", "centre": "#998877"})
        self.assertEqual(flower["intensity"], 0.8)
        self.assertNotIn("species", flower)

    def test_nothing_missing_is_filled_in_for_it(self):
        def drop(path):
            bad = copy.deepcopy(GOOD)
            box = bad["flower"]
            for step in path[:-1]:
                box = box[step]
            del box[path[-1]]
            return bad
        for path in (["layers"], ["layers", 0, "curl"], ["heart", "size"], ["leaves"], ["stem", "lean"], ["facing"], ["scale"], ["colours", "petalEdge"]):
            with self.assertRaises(ValueError, msg=str(path)):
                fs.sanitize_open(drop(path), [])

    def test_out_of_range_is_held_at_the_limit(self):
        wild = copy.deepcopy(GOOD)
        wild["flower"]["layers"] = [{**RING, "petals": 9999, "length": -3}] * 40
        form = fs.sanitize_open(wild, [])["flower"]["form"]
        self.assertEqual((len(form["layers"]), form["layers"][0]["petals"], form["layers"][0]["length"]), (5, 34, 0))

    def test_it_sees_the_words_and_not_the_poem_and_its_making_is_recorded(self):
        replies = ["not json", json.dumps(GOOD)]
        with mock.patch.object(fs, "_call_open", side_effect=replies) as call:
            spec = fs.generate_open_flower('they said "hi"', "poem-line-one\nline two")
        self.assertNotIn("poem-line-one", "".join(c.args[0] for c in call.call_args_list))
        self.assertEqual(spec["poem"]["lines"], ["poem-line-one", "line two"])
        self.assertEqual((spec["made"]["model"], spec["made"]["reply"], len(spec["made"]["refused"])), (fs._MODEL, replies[1], 1))

    def test_a_colour_without_its_hash_is_the_same_colour(self):
        bare = copy.deepcopy(GOOD)
        bare["flower"]["colors"] = {k: v.lstrip("#") for k, v in bare["flower"].pop("colours").items()}
        self.assertEqual(fs.sanitize_open(bare, [])["flower"]["palette"], fs.sanitize_open(copy.deepcopy(GOOD), [])["flower"]["palette"])
        bare["flower"]["colors"]["heart"] = "salmon"
        with self.assertRaises(ValueError):
            fs.sanitize_open(bare, [])

    def test_two_bad_replies_fail_instead_of_drawing_a_default(self):
        with mock.patch.object(fs, "_call_open", return_value="{}"), self.assertRaises(RuntimeError):
            fs.generate_open_flower("x", "")

    def test_the_prompt_offers_no_species_feelings_or_colours_to_copy(self):
        prompt = fs._open_prompt().lower()
        words = set(re.findall(r"[a-z]+", prompt))
        self.assertFalse(words & {*fs.SPECIES, "rose", "lily", "tulip", "daisy", "joy", "sad", "sadness", "happy", "anger", "angry", "fear", "love", "grief", "calm", "hope", "lonely", "tender", "red", "blue", "yellow"})
        self.assertIsNone(re.search(r"#[0-9a-f]{6}", prompt))


if __name__ == "__main__":
    unittest.main()
