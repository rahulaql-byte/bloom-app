"""The public study: consent, saved answers, withdrawal, and nothing leaking (offline, AI stubbed)."""

import csv
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

_tmp = tempfile.TemporaryDirectory()
with mock.patch.dict(os.environ, {"DATABASE_URL": "sqlite:///" + os.path.join(_tmp.name, "study.db")}):
    # its own copy of the app, so it does not share a database with the other tests
    _spec = importlib.util.spec_from_file_location("bloom_study_app", ROOT / "app.py")
    bloom = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(bloom)

import open_haiku  # noqa: E402
import study_results  # noqa: E402

SPEC = {"schema": "bloom.flower/1", "seed": 1, "flower": {"form": {}}, "poem": {"lines": []},
        "interpretation": {"summary": "private reading"}, "rationale": "private why", "made": {"model": "m", "prompt_sha256": "f" * 64}}
WORDS = "=two cups, still warm"


class Study(unittest.TestCase):
    def setUp(self):
        self.client = bloom.app.test_client()
        for name, value in (("generate_open_haiku", ("a\nb\nc", {"prompt_sha256": "h" * 64})), ("generate_open_flower", SPEC)):
            p = mock.patch.object(bloom, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        for name in ("generate_haiku", "generate_flower_spec"):         # the guided path must not be touched
            p = mock.patch.object(bloom, name, side_effect=AssertionError("guided"))
            p.start()
            self.addCleanup(p.stop)

    def grow(self, **study):
        return self.client.post("/api/v2/create-bloom", json={"emotion_text": WORDS, "session_id": "me", "study": {"place": "cafe", "agreed": True, **study}})

    def row(self, flower_id):
        with bloom.app.app_context():
            return bloom.db.session.get(bloom.StudyAnswer, flower_id)

    def test_no_consent_no_flower(self):
        for agreed in (False, None, "yes", 1):
            self.assertEqual(self.grow(agreed=agreed).status_code, 400)

    def test_closed_on_render_without_a_real_database(self):
        with mock.patch.dict(os.environ, {"RENDER": "true"}):
            self.assertEqual(self.grow().status_code, 503)

    def test_answers_are_kept_in_order_and_stay_out_of_public_view(self):
        made = self.grow()
        self.assertEqual(made.status_code, 201)
        fid, url = made.get_json()["id"], f"/api/study/{made.get_json()['id']}"
        self.assertEqual(made.get_json()["spec"]["poem"]["lines"], ["a", "b", "c"])
        self.assertNotIn("private", made.get_data(as_text=True))
        self.assertEqual(self.client.post(url, json={"poem_close": "far"}).status_code, 400)      # nothing is judged before the feeling
        self.assertEqual(self.client.post(url, json={"feeling": "@calm", "asked_first": "flower"}).status_code, 200)
        self.client.post(url, json={"feeling": "changed my mind"})
        self.assertEqual(self.client.post(url, json={"flower_close": "great"}).status_code, 400)
        self.client.post(url, json={"flower_close": "showed"})
        self.client.post(url, json={"poem_close": "close"})
        self.client.post(url, json={"note": "", "may_quote": False, "finished": True})
        row = self.row(fid)
        self.assertEqual((row.feeling, row.flower_close, row.poem_close, row.may_quote, row.place), ("@calm", "showed", "close", False, "cafe"))
        self.assertIsNotNone(row.finished_at)
        with bloom.app.app_context():
            self.assertIsNone(bloom.db.session.get(bloom.Flower, fid).session_id)
        self.assertNotIn(fid, self.client.get("/api/flowers?spec=1").get_data(as_text=True))

        for setting, headers in (("", {}), ("", {"X-Study-Token": ""}), ("right", {"X-Study-Token": "wrong"})):
            with mock.patch.dict(os.environ, {"STUDY_TOKEN": setting}):
                self.assertEqual(self.client.get("/api/study/export", headers=headers).status_code, 403)
        with mock.patch.dict(os.environ, {"STUDY_TOKEN": "right"}):
            text = self.client.get("/api/study/export", headers={"X-Study-Token": "right"}).get_data(as_text=True)
        got = [r for r in csv.DictReader(io.StringIO(text)) if r["id"] == fid][0]
        self.assertEqual((got["sentence"], got["feeling"], got["may_quote"]), ("'" + WORDS, "'@calm", "no"))          # cannot run as a formula
        self.assertIn("The flower:", study_results.summary([got]))

        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertIsNone(self.row(fid))
        self.assertEqual(self.client.get(f"/api/flowers/{fid}").status_code, 404)

    def test_withdrawal_cannot_delete_ordinary_flowers_and_cleanup_spares_the_study(self):
        ordinary = self.client.post("/api/v2/create-bloom", json={"emotion_text": "x", "flower_mode": "open"}).get_json()["id"]
        self.assertEqual(self.client.delete(f"/api/study/{ordinary}").status_code, 404)
        fid = self.grow().get_json()["id"]
        with bloom.app.app_context():
            bloom.db.session.get(bloom.Flower, fid).created_at = bloom.datetime(2020, 1, 1, tzinfo=bloom.timezone.utc)
            bloom.db.session.commit()
        with mock.patch.dict(os.environ, {"CLEANUP_TOKEN": "t"}):
            self.client.post("/api/flowers/cleanup", headers={"X-Cleanup-Token": "t"})
        self.assertIsNotNone(self.row(fid))
        self.assertEqual(self.client.get(f"/api/flowers/{fid}").status_code, 200)


class OpenHaiku(unittest.TestCase):
    def test_introduction_is_dropped_and_anything_else_refused(self):
        self.assertEqual(open_haiku.three_lines("Here is a haiku:\n\na\nb\nc"), ["a", "b", "c"])
        for bad in ("", "a\nb", "a\nb\nc\nd", "x" * 200 + "\nb\nc"):
            with self.assertRaises(ValueError):
                open_haiku.three_lines(bad)
        with mock.patch.object(open_haiku, "_call", side_effect=["nope", "a\nb\nc"]):
            poem, made = open_haiku.generate_open_haiku("w")
        self.assertEqual((poem, len(made["refused"])), ("a\nb\nc", 1))

    def test_the_prompt_names_no_feelings_or_scenery(self):
        text = open_haiku._prompt().lower()
        for word in ("sad", "joy", "tender", "nature", "japan", "subtle", "gentle", "flower"):
            self.assertNotIn(word, text)


def tearDownModule():
    with bloom.app.app_context():
        bloom.db.session.remove()
        bloom.db.engine.dispose()
    _tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
