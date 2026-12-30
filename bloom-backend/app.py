"""
app.py — Bloom Flask backend.

Routes:
  GET  /health
  POST /api/create-bloom
  POST /api/v2/create-bloom   (poem + AI flower spec, no image; added for the pixel-flower renderer)
  GET  /api/flowers           (?spec=1 also lists spec-only flowers)
  GET  /api/flowers/<id>
  POST /api/flowers/cleanup

DATABASE_URL falls back to local SQLite when unset.
postgres:// is normalized to postgresql:// for Neon/Railway compatibility.
"""

import hmac
import json
import os
import random
import uuid
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()  # picks up .env for local dev; no-op in production

from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

from ai_pipeline import generate_flower_image, generate_haiku
from classifier import classify_emotion
from flower_spec import generate_flower_spec, generate_open_flower

# ── App setup ────────────────────────────────────────────────────────────────

app = Flask(__name__)

# ── Database ─────────────────────────────────────────────────────────────────

def database_url(value):
    """The address SQLAlchemy should use. Hosts hand out postgres:// or postgresql://; the driver is named because its default differs between versions."""
    value = (value or "").strip()
    if not value:  # local file: fine on a laptop, but on a host like Render it is wiped on every restart
        return "sqlite:///" + os.path.join(os.path.dirname(os.path.abspath(__file__)), "bloom.db")
    for scheme in ("postgres://", "postgresql://"):
        if value.startswith(scheme):
            return "postgresql+psycopg2://" + value[len(scheme):]
    return value


app.config["SQLALCHEMY_DATABASE_URI"] = database_url(os.environ.get("DATABASE_URL"))
# A hosted database drops idle connections when it goes to sleep, so each one is checked before it is used.
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 300}
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

# ── CORS ─────────────────────────────────────────────────────────────────────

_frontend_url = os.environ.get("FRONTEND_URL", "*")
CORS(
    app,
    origins=_frontend_url,
    allow_headers=["Content-Type", "Authorization"],
    methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    supports_credentials=False,
)

# ── Model ─────────────────────────────────────────────────────────────────────


class Flower(db.Model):
    __tablename__ = "flowers"

    id               = db.Column(db.String(36), primary_key=True,
                                 default=lambda: str(uuid.uuid4()))
    created_at       = db.Column(db.DateTime(timezone=True),
                                 default=lambda: datetime.now(timezone.utc), nullable=False)
    emotion_text     = db.Column(db.Text, nullable=False)
    haiku            = db.Column(db.Text, nullable=False)
    emotion_type     = db.Column(db.String(50), nullable=False, default="contentment")
    flower_image_url = db.Column(db.Text, nullable=False)
    max_age_hours    = db.Column(db.Float, default=168.0, nullable=False)
    position_x       = db.Column(db.Float, nullable=False)
    position_y       = db.Column(db.Float, nullable=False)
    position_z       = db.Column(db.Float, nullable=False)
    session_id       = db.Column(db.String(255), nullable=True)
    # JSON flower spec (schema bloom.flower/1). Null for flowers made by the original image pipeline.
    spec_json        = db.Column(db.Text, nullable=True)

    # ── Computed properties (never stored) ──────────────────────────────────

    @property
    def age_hours(self) -> float:
        now = datetime.now(timezone.utc)
        created = self.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return (now - created).total_seconds() / 3600.0

    @property
    def age_progress(self) -> float:
        """Clamped 0-1. Derived from age_hours / max_age_hours each read."""
        return min(1.0, max(0.0, self.age_hours / self.max_age_hours))

    @property
    def is_dead(self) -> bool:
        return self.age_progress >= 1.0

    @property
    def spec(self):
        if not self.spec_json:
            return None
        try:
            return json.loads(self.spec_json)
        except ValueError:
            return None

    @property
    def public_spec(self):
        """Only what is needed to draw the flower. The AI's reading of the person (interpretation, rationale) stays in the database."""
        spec = self.spec
        if not isinstance(spec, dict):
            return None
        return {k: spec[k] for k in ("schema", "seed", "flower", "poem") if k in spec}

    def to_dict(self) -> dict:
        """The public view of a flower. Anyone can read it, so it leaves out the person's own words, session id and the AI's notes."""
        return {
            "id":               self.id,
            "created_at":       self.created_at.isoformat(),
            "haiku":            self.haiku,
            "emotion_type":     self.emotion_type,
            "flower_image_url": self.flower_image_url,
            "max_age_hours":    self.max_age_hours,
            "position": {
                "x": self.position_x,
                "y": self.position_y,
                "z": self.position_z,
            },
            "age_hours":    round(self.age_hours, 4),
            "age_progress": round(self.age_progress, 6),
            "is_dead":      self.is_dead,
            "spec":         self.public_spec,
        }


# Create tables on first run (SQLite locally; Neon in prod handles migrations)
with app.app_context():
    try:
        db.create_all()
    except Exception:  # two workers starting on an empty database can both try; carry on if the other one made the table
        db.session.rollback()
        if not inspect(db.engine).has_table("flowers"):
            raise

    # create_all() never alters an existing table, so add the new nullable column once if it is missing (idempotent).
    try:
        if "spec_json" not in {c["name"] for c in inspect(db.engine).get_columns("flowers")}:
            db.session.execute(text("ALTER TABLE flowers ADD COLUMN spec_json TEXT"))
            db.session.commit()
    except Exception as exc:  # never block startup on a migration hiccup
        db.session.rollback()
        app.logger.error("spec_json column check failed: %s", exc)

# ── Routes ────────────────────────────────────────────────────────────────────


@app.get("/health")
def health():
    return jsonify({"status": "ok"})


@app.post("/api/create-bloom")
def create_bloom():
    data = request.get_json(silent=True) or {}
    emotion_text = (data.get("emotion_text") or "").strip()

    # Validation — must happen before any AI call
    if not emotion_text:
        return jsonify({"error": "emotion_text is required and cannot be empty"}), 400
    if len(emotion_text) > 500:
        return jsonify({"error": "emotion_text must be 500 characters or fewer"}), 400

    session_id    = data.get("session_id")
    max_age_hours = float(data.get("max_age_hours", 168.0))

    # Stage 1 — haiku
    try:
        haiku = generate_haiku(emotion_text)
    except Exception as exc:
        app.logger.error("Haiku generation failed: %s", exc)
        return jsonify({"error": f"Haiku generation failed: {exc}"}), 502

    # Stage 2 — flower image (only reached if haiku succeeded)
    try:
        flower_image_url = generate_flower_image(haiku)
    except Exception as exc:
        app.logger.error("Image generation failed: %s", exc)
        return jsonify({"error": f"Image generation failed: {exc}"}), 502

    # Classify emotion (local, no API call)
    emotion_type = classify_emotion(f"{emotion_text} {haiku}")

    flower = Flower(
        emotion_text     = emotion_text,
        haiku            = haiku,
        emotion_type     = emotion_type,
        flower_image_url = flower_image_url,
        max_age_hours    = max_age_hours,
        position_x       = random.uniform(-10, 10),
        position_y       = random.uniform(-5, 5),
        position_z       = random.uniform(15, 30),
        session_id       = session_id,
    )
    db.session.add(flower)
    db.session.commit()

    return jsonify(flower.to_dict()), 201


@app.post("/api/v2/create-bloom")
def create_bloom_v2():
    """
    Poem + AI-written flower spec, no image. The spec drives the frontend's animated pixel flower.
    Same validation and error shape as /api/create-bloom. max_age_hours defaults to 24.
    """
    data = request.get_json(silent=True) or {}
    emotion_text = (data.get("emotion_text") or "").strip()

    if not emotion_text:
        return jsonify({"error": "emotion_text is required and cannot be empty"}), 400
    if len(emotion_text) > 500:
        return jsonify({"error": "emotion_text must be 500 characters or fewer"}), 400

    session_id = data.get("session_id")
    try:
        max_age_hours = max(1.0, min(168.0, float(data.get("max_age_hours", 24.0))))
    except (TypeError, ValueError):
        return jsonify({"error": "max_age_hours must be a number"}), 400

    # Stage 1: poem (unchanged prompt and model)
    try:
        haiku = generate_haiku(emotion_text)
    except Exception as exc:
        app.logger.error("Haiku generation failed: %s", exc)
        return jsonify({"error": f"Haiku generation failed: {exc}"}), 502

    # Stage 2: the model reads the person's words and the poem, and describes the flower
    try:
        # "open": the model shapes the flower itself, with no species or emotion guide. Anything else is the guided flower.
        is_open = data.get("flower_mode") == "open"
        spec = (generate_open_flower if is_open else generate_flower_spec)(emotion_text, haiku)
    except Exception as exc:
        app.logger.error("Flower spec generation failed: %s", exc)
        return jsonify({"error": f"Flower spec generation failed: {exc}"}), 502

    flower = Flower(
        emotion_text     = emotion_text,
        haiku            = haiku,
        emotion_type     = "" if is_open else classify_emotion(f"{emotion_text} {haiku}"),  # an open flower is not given a label
        flower_image_url = "",  # no image in this flow; the pixel renderer draws the flower from the spec
        max_age_hours    = max_age_hours,
        position_x       = random.uniform(-10, 10),
        position_y       = random.uniform(-5, 5),
        position_z       = random.uniform(15, 30),
        session_id       = session_id,
        spec_json        = json.dumps(spec),
    )
    db.session.add(flower)
    db.session.commit()

    return jsonify(flower.to_dict()), 201


@app.get("/api/flowers")
def list_flowers():
    """Return all live flowers, newest first. Dead flowers excluded.

    Flowers made without an image (spec-only) are left out unless ?spec=1 is passed, so the
    original image-based garden never receives a flower it cannot draw.
    """
    include_spec_only = request.args.get("spec") == "1"
    flowers = Flower.query.order_by(Flower.created_at.desc()).all()
    return jsonify([
        f.to_dict() for f in flowers
        if not f.is_dead and (include_spec_only or f.flower_image_url)
    ])


@app.get("/api/flowers/<flower_id>")
def get_flower(flower_id: str):
    flower = db.session.get(Flower, flower_id)
    if flower is None:
        return jsonify({"error": "Flower not found"}), 404
    return jsonify(flower.to_dict())


@app.post("/api/flowers/cleanup")
def cleanup():
    """Hard-delete any row where age_progress >= 1.0, the person's words included. There is no undo.

    Needs the header "X-Cleanup-Token" to match CLEANUP_TOKEN. With no CLEANUP_TOKEN set, it is closed to everyone.
    """
    expected = os.environ.get("CLEANUP_TOKEN", "").strip()
    given = request.headers.get("X-Cleanup-Token", "")
    if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
        return jsonify({"error": "Not allowed"}), 403
    all_flowers = Flower.query.all()
    deleted = 0
    for f in all_flowers:
        if f.age_progress >= 1.0:
            db.session.delete(f)
            deleted += 1
    db.session.commit()
    return jsonify({"deleted": deleted})


if __name__ == "__main__":
    app.run(debug=True, port=5000)
