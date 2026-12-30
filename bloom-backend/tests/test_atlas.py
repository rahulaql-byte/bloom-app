import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import flower_spec  # noqa: E402
import make_atlas  # noqa: E402
from chance import chance_flower  # noqa: E402


class ChanceFlower(unittest.TestCase):
    def test_repeats_and_is_valid(self):
        self.assertEqual(chance_flower("a|1"), chance_flower("a|1"))
        self.assertNotEqual(chance_flower("a|1")["flower"], chance_flower("a|2")["flower"])
        for i in range(200):
            chance_flower(str(i))  # refuses anything incomplete


class Atlas(unittest.TestCase):
    def run_it(self, out, *args, typed=""):
        # main() swaps in its own caller; put the real one back afterwards
        with mock.patch.object(flower_spec, "_call_open", flower_spec._call_open), mock.patch("sys.argv", ["x", "--dry-run", "--out", out, *args]), \
                mock.patch("sys.stdin", io.StringIO(typed)), contextlib.redirect_stdout(io.StringIO()) as said:
            return make_atlas.main(), said.getvalue()

    def test_grows_without_asking_again_and_hides_nothing_from_the_ai_side(self):
        with tempfile.TemporaryDirectory() as out:
            self.assertEqual(self.run_it(out, "--count", "3", typed="two </script> cups\na secret meaning\n")[0], 0)
            folder = Path(out) / (Path(out) / "latest.txt").read_text()
            first = {p.name: p.read_bytes() for p in (folder / "answers").iterdir()}
            for name, body in first.items():
                if name != "about.json":
                    self.assertNotIn(b"secret meaning", body)
            self.assertEqual(self.run_it(out, "--count", "5")[0], 0)
            self.assertEqual({n: (folder / "answers" / n).read_bytes() for n in first}, first)
            text = (folder / "data.js").read_text(encoding="utf-8")
            self.assertNotIn("</script>", text)
            data = json.loads(text[len("window.ATLAS = "):].rstrip().rstrip(";"))
            self.assertEqual((len(data["answers"]), len(data["chance"]), data["meant"]), (5, 5, "a secret meaning"))
            self.assertTrue((folder / "flower.html").exists())

    def test_words_are_counted_once_per_answer(self):
        self.assertEqual(make_atlas.words_said(["Excess and excess, revelry", "a night of excess", "calm"]), [["excess", 2]])


if __name__ == "__main__":
    unittest.main()
