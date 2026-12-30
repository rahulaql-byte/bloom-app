"""No endpoint may return a person's own words, session id or the AI's notes about them (offline: temporary database, AI calls stubbed).

Run from bloom-backend:   python -m unittest tests.test_privacy -v
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp = tempfile.TemporaryDirectory()
with mock.patch.dict(os.environ, {"DATABASE_URL": "sqlite:///" + os.path.join(_tmp.name, "test.db")}):
    import app as bloom  # noqa: E402

WORDS, SESSION, NOTE = "zebra-words nobody else should read", "secret-session-42", "private-reading-of-the-person"
DRAWING = {"schema": "bloom.flower/1", "seed": 1, "flower": {"species": "cherry"}, "poem": {"lines": ["a", "b", "c"]}}
SPEC = {**DRAWING, "interpretation": {"summary": NOTE, "imagery": [NOTE]}, "rationale": NOTE}


class Privacy(unittest.TestCase):
    def setUp(self):
        self.client = bloom.app.test_client()
        for name, value in (("generate_haiku", "a\nb\nc"), ("generate_flower_spec", SPEC), ("generate_flower_image", "http://x/y.webp")):
            p = mock.patch.object(bloom, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_private_things_are_stored_but_never_returned(self):
        body = {"emotion_text": WORDS, "session_id": SESSION}
        for create in ("/api/create-bloom", "/api/v2/create-bloom"):
            made = self.client.post(create, json=body)
            self.assertEqual(made.status_code, 201)
            flower_id = made.get_json()["id"]
            replies = [made] + [self.client.get(u) for u in ("/api/flowers", "/api/flowers?spec=1", f"/api/flowers/{flower_id}")]
            for reply in replies:
                self.assertIn(reply.status_code, (200, 201))
                text = reply.get_data(as_text=True)
                for secret in (WORDS, SESSION, NOTE, "emotion_text", "session_id", "interpretation", "rationale"):
                    self.assertNotIn(secret, text)
            with bloom.app.app_context():
                row = bloom.db.session.get(bloom.Flower, flower_id)
                self.assertEqual((row.emotion_text, row.session_id), (WORDS, SESSION))
                if "v2" in create:
                    self.assertEqual(row.spec, SPEC)
            if "v2" in create:
                self.assertEqual(made.get_json()["spec"], DRAWING)          # everything the page draws with is still there

    def test_an_open_flower_is_unlabelled_and_its_making_stays_private(self):
        spec = {**SPEC, "flower": {"form": {"facing": 1}}, "made": {"model": "secret-model", "reply": NOTE}}
        with mock.patch.object(bloom, "generate_open_flower", return_value=spec), mock.patch.object(bloom, "generate_open_haiku", return_value=("a\nb\nc", {"reply": NOTE})), mock.patch.object(bloom, "classify_emotion") as label:
            made = self.client.post("/api/v2/create-bloom", json={"emotion_text": WORDS, "flower_mode": "open"})
        label.assert_not_called()
        self.assertEqual((made.status_code, made.get_json()["emotion_type"]), (201, ""))
        for secret in (WORDS, NOTE, "secret-model", "made"):
            self.assertNotIn(f'"{secret}"' if secret == "made" else secret, made.get_data(as_text=True))
        self.assertEqual(made.get_json()["spec"]["flower"], spec["flower"])

    def test_cleanup_is_closed_without_the_right_token(self):
        with bloom.app.app_context():
            dead = bloom.Flower(emotion_text=WORDS, haiku="a", flower_image_url="", position_x=0, position_y=0, position_z=0, max_age_hours=0.0001, created_at=bloom.datetime(2020, 1, 1, tzinfo=bloom.timezone.utc))
            bloom.db.session.add(dead)
            bloom.db.session.commit()
            dead_id = dead.id

        def call(setting, headers=None):
            with mock.patch.dict(os.environ, {"CLEANUP_TOKEN": setting}):
                reply = self.client.post("/api/flowers/cleanup", headers=headers or {})
            with bloom.app.app_context():
                return reply.status_code, bloom.db.session.get(bloom.Flower, dead_id) is not None

        for setting, headers in (("", None), ("", {"X-Cleanup-Token": ""}), ("right", None), ("right", {"X-Cleanup-Token": "wrong"}), ("right", {"X-Cleanup-Token": "\u00e9"})):
            self.assertEqual(call(setting, headers), (403, True))
        self.assertEqual(call("right", {"X-Cleanup-Token": "right"}), (200, False))


class DatabaseAddress(unittest.TestCase):
    def test_postgres_addresses_name_the_installed_driver(self):
        for given in ("postgres://u:p@h/d?sslmode=require", "postgresql://u:p@h/d?sslmode=require", " postgresql://u:p@h/d?sslmode=require\n"):
            self.assertEqual(bloom.database_url(given), "postgresql+psycopg2://u:p@h/d?sslmode=require")

    def test_missing_or_empty_falls_back_to_a_local_file(self):
        for given in (None, "", "  "):
            self.assertTrue(bloom.database_url(given).startswith("sqlite:///"))


def tearDownModule():
    with bloom.app.app_context():
        bloom.db.session.remove()
        bloom.db.engine.dispose()
    _tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
