# Bloom — Engineering Handoff (Lifecycle & Real Garden)

> **Since this was written:** the pixel-flower page is now the home page. `flower-prototype.html` was renamed `index.html` (its old address redirects, keeping shared links alive), and the original `index.html` is now `original.html`, served at `/original`. File names below are the old ones.

This document hands off the **Bloom** repository on branch `feat/flower-prototype` so you can build the next two milestones:

1. **24-hour visual lifecycle** (mature → ageing/drooping/petal fall/desaturation → dissolve)
2. **Real multi-flower garden** (fetching live flowers from `GET /api/flowers?spec=1` instead of demo presets)

---

## 1. Project & Creative Direction

**Bloom** is an experimental, poetic, Japanese-inspired computational garden where a person's words become a haiku and a living, generative pixel-art flower that blooms and fades over 24 hours.

- **Visual references:** *Her (2013)*, Björk's *Utopia*, Refik Anadol, FutureDeluxe, Fujifilm grain, *komorebi*, wabi-sabi.
- **Not a corporate website:** Do not add commercial nav bars, hero templates, marketing sections, or progress bars.
- **Pixel aesthetic (approved):** Crisp 1-pixel-per-cell rendering on a 4 px grid (`3 px` square + `1 px` gap, `?px=` configurable), front-most particle wins per cell, light film grain overlay, smooth CSS ground mist (`#fog`), rising horizontal pixel motes, and italic EB Garamond poem lines arranged in open air around the flower with hairline pointers.
- **AI philosophy (user decision):** The LLM chooses the mixed emotions, species, traits, and colours freely. Do **not** replace model-chosen colours with a fixed palette lookup table. Keep the opt-in frontend legibility guards (deepening petals that blend into the dawn sky, calming neon greens on stems) so model choices stay readable.

---

## 2. Repository & Deployment State

- **Repo:** `https://github.com/rahulaql-byte/bloom-app.git`
- **Active branch:** `feat/flower-prototype` (pushed to `origin` for Vercel preview; `master` is untouched)
- **Live Render backend:** `https://bloom-backend-s4r8.onrender.com` (free tier; sleeps after 15 min inactivity)
- **Original app (`bloom-frontend/index.html`):** Left untouched on this branch. All new work is in `bloom-frontend/flower-prototype.html` and additive backend files.

### Important Deployment Notes
- `bloom-frontend/vercel.json` sets `"buildCommand": "npm run build"` and `"outputDirectory": "dist"`.
- `bloom-backend/Procfile` currently lacks `--timeout 120` (gunicorn defaults to 30s). Before merging to `master` for Render, add `--timeout 120` to `Procfile` so cold starts + two Replicate calls don't time out.
- `bloom-backend/.env` is git-ignored and holds `REPLICATE_API_TOKEN` locally. Never commit or print it.

---

## 3. File Map

### Frontend (`bloom-frontend/`)
| File | Purpose |
|---|---|
| `flower-prototype.html` | Self-contained single-file app: Canvas 2D pixel-flower renderer, `resolveSpec` validator, `Bloom.plant(spec)` seam, poem layout, feeling input box, API wiring, demo garden, glyphs mode, optional Web Audio chimes, `?dev=1` spec harness. |
| `index.html` | Original Three.js frontend. **Do not break.** |
| `vercel.json` | Vercel build (`npm run build` → `dist/`) and rewrite config. |
| `package.json` | Scripts: `build`, `preview`, `test`. |
| `scripts/build.mjs` | Validates inline JS syntax (excluding `module`/`importmap`) and copies `.html` files to `dist/`. |
| `scripts/preview.mjs` | Local static server for `dist/` on `http://127.0.0.1:4173`. |
| `scripts/golden.mjs` | Regression test: verifies 384 particle-buffer hashes (8 emotions × 3 intensities × 2 sizes × 8 timestamps) match `scripts/golden.json`, `spec` path == legacy path, and 10 hostile specs never throw or emit NaNs. |
| `scripts/load-page.mjs` | Loads `flower-prototype.html` in a Node VM with a stubbed DOM for `golden.mjs` and `spec-lab.mjs`. |
| `scripts/spec-lab.mjs` | CLI harness to test LLM spec generation across 10 feelings (`--dry-run` or live via Replicate) and output an HTML gallery. |
| `scripts/shoot-wait.mjs` | Headless Chrome CDP screenshot helper that waits real wall-clock time for async API calls + animation. |

### Backend (`bloom-backend/`)
| File | Purpose |
|---|---|
| `app.py` | Flask + SQLAlchemy app. Additive `spec_json` column (auto-migrated with idempotent `ALTER TABLE` on startup), `POST /api/v2/create-bloom`, and `GET /api/flowers?spec=1`. |
| `flower_spec.py` | Calls `meta/meta-llama-3-70b-instruct` via Replicate with `prompts/flower_spec_system.txt`, parses/repairs JSON (1 retry), and sanitises/clamps into `bloom.flower/1`. |
| `prompts/flower_spec_system.txt` | Single source of truth for the botanical interpreter system prompt (shared with `spec-lab.mjs`). |
| `ai_pipeline.py` | Original Stage 1 haiku (`meta-llama-3-70b-instruct`) and Stage 2 FLUX image (`black-forest-labs/flux-dev`). **Do not edit `_HAIKU_PROMPT` or `_FLOWER_PROMPT`.** |
| `classifier.py` | Local keyword emotion classifier (kept for legacy `emotion_type` column). |
| `tests/test_flower_spec.py` | 14 offline unit tests for JSON extraction, clamping, species validation, and prompt sync. |

---

## 4. API & Spec Contract

### Backend Endpoints
- `POST /api/v2/create-bloom`
  - Request: `{ "emotion_text": "...", "max_age_hours": 24, "session_id": "..." }`
  - Pipeline: Stage 1 `generate_haiku(emotion_text)` → Stage 2 `generate_flower_spec(emotion_text, haiku)` → save row with `flower_image_url = ""`, `spec_json = json.dumps(spec)`, `max_age_hours = 24.0` (clamped `1..168`).
  - Response `201`:
    ```json
    {
      "id": "uuid",
      "created_at": "2026-12-26T15:53:15.962002",
      "haiku": "line 1\nline 2\nline 3",
      "emotion_type": "sadness",
      "flower_image_url": "",
      "max_age_hours": 24.0,
      "position": { "x": 6.78, "y": -2.51, "z": 23.35 },
      "age_hours": 0.0,
      "age_progress": 0.0,
      "is_dead": false,
      "spec": { /* bloom.flower/1 */ }
    }
    ```
  - No endpoint returns `emotion_text`, `session_id`, or the spec's `interpretation` and `rationale`: they are stored, but responses are public. The returned `spec` holds only `schema`, `seed`, `flower` and `poem`.
- `GET /api/flowers?spec=1`
  - Returns all live (`!is_dead`) flowers, newest first, including spec-only flowers (`flower_image_url == ""`).
  - Without `?spec=1`, spec-only flowers are excluded so the legacy image garden never breaks.
- `GET /api/flowers/<id>`
  - Returns a single flower (including `spec`, `age_hours`, `age_progress`, `is_dead`).

### `bloom.flower/1` Spec Shape
```json
{
  "schema": "bloom.flower/1",
  "seed": 1383413333,
  "interpretation": {
    "summary": "Nostalgic longing with a hint of sadness and a sense of loss.",
    "emotions": [
      { "name": "nostalgia", "weight": 0.5 },
      { "name": "sadness", "weight": 0.3 },
      { "name": "loss", "weight": 0.2 }
    ],
    "valence": 0.2,
    "arousal": 0.4,
    "imagery": ["grandmother's kitchen", "wooden spoons", "plum bloom"],
    "season": "autumn",
    "timeOfDay": "afternoon"
  },
  "flower": {
    "species": "cherry",
    "intensity": 0.4,
    "traits": { "openness": 0.4, "fragility": 0.6, "tension": 0.1 },
    "palette": {
      "primary": "#ffa07a",
      "secondary": "#e4d6f5",
      "surreal": "#c9c2b6",
      "stem": "#8b9467",
      "centre": "#ffd7be"
    }
  },
  "poem": {
    "form": "haiku",
    "lines": ["Autumn's faint scent clings", "Whispers of worn wooden spoons", "Forgotten plum bloom"]
  },
  "rationale": "A cherry flower holds fleeting beauty and nostalgia..."
}
```
- **Allowed species:** `sunflower`, `peony`, `poppy`, `cherry`, `lotus`, `anemone`, `jasmine`. (`hydrangea` exists in `SPECIES` for legacy presets, but is held back from the AI until real floret clusters are implemented.)
- **Frontend entry point:** `window.Bloom.plant(spec, { restart })` calls `resolveSpec(spec, { legibility: true })`, updates state, and rebuilds.

---

## 5. Renderer Internals (`flower-prototype.html`)

- **Phases (`PH`):** `sprout: [0, 1.5]`, `stem: [1.2, 5.2]`, `leaf: [4.2, 9]`, `bud: [8.4, 13]`, `bloom: [13, 21]`, `breathe: 21`.
- **Seed-hold while waiting:** When `state.waiting` is true, `state.t` clamps at `1.1` (just before the stem starts). Once `/api/v2/create-bloom` returns, `showFlower(data)` calls `plant(data.spec, { restart: false })` and resumes smoothly from `t = 1.1`.
- **Geometry:** `Flower.build()` creates a flat particle array `this.ps` with regions `seed | stem | leaf | sepal | petal | disc`, plus `this.dust` (rising pixel motes). Every particle has deterministic seeded randomness via `mulberry(this.seed)`.
- **Frame step:** `Flower.step(t, sway, out, DPR)` is a pure function of `t` — it computes `(x, y, r, g, b, alpha, size)` and `depth` into `out.d` and `out.z`.
- **Pixel grid & draw:** `draw()` depth-sorts `out`, writes the front-most particle index per 4 px cell into `cellOwner`, and draws `3×3` squares. Ground mist is a CSS layer (`#fog`, `.deep` in garden mode) so it never bands.
- **Poem layout:** `layoutPoem()` places up to 6 lines as real DOM `<p class="pl">` elements around the flower's computed head radius and stem curve, revealing them at `POEM_AT = [10, 13.5, 17, 20.5, 23.5, 26]` seconds (or instantly if `?t=` is set).

---

## 6. Next Objectives (What to Build)

### Objective 1: 24-Hour Visual Lifecycle
Right now, `age_progress` (`0.0` → `1.0`, computed by the backend from `created_at` and `max_age_hours: 24`) is returned by the API but **ignored** by the renderer. After `t = 21s`, flowers breathe forever.

**What to implement:**
1. **Decouple ritual time from lifecycle age:**
   - Extend `Flower.step(t, sway, out, DPR, ageProgress = 0)` (default `0` so all 384 golden hashes stay identical!).
   - Define stages along `ageProgress` (`0..1`):
     - `0.00 – 0.01` (`ritual`): newly created flower plays the 21s growth ritual in real time.
     - `0.01 – 0.60` (`mature`): full bloom, gentle breathing.
     - `0.60 – 0.90` (`ageing`): progressive, subtle wabi-sabi decay:
       - **Stem droop:** head tilts and stem curves slightly downward.
       - **Desaturation & warmth shift:** petal colours gradually mute/sepia slightly.
       - **Seeded petal fall:** individual petals detach one by one in deterministic seeded order (using `pet.idx` + `this.seed`), drifting down and fading into the ground mist — so reloading the page shows the exact same remaining petals.
       - **Slower sway:** breathing slows as energy fades.
     - `0.90 – 1.00` (`dissolve`): remaining particles loosen from their home positions and drift upward/outward like motes, fading to zero at `1.0`.
2. **First-visit vs revisit:**
   - Newly planted flower (`POST /api/v2/create-bloom`): plays the full 21s growth ritual from the seed.
   - Reopened flower (`?flower=<id>`): if `age_progress > 0.01`, jump straight to `t = 22` (fully grown) and render at its real `age_progress` (and show the poem immediately). If `is_dead` is true, show a quiet poetic note ("this flower has returned to the mist") instead of an error.
3. **Dev & preview controls:**
   - Support `?age=0.75` query param (and an age scrubber in `?dev=1` or subtle UI) so you can preview any hour of the 24-hour lifecycle without waiting.
   - Update the status line to reflect lifecycle stage when `ageProgress > 0.01` (e.g. `MATURE · 6h`, `AGEING · 19h`, `DISSOLVING · 23h`).
4. **Tests:**
   - Keep `node scripts/golden.mjs` passing at `ageProgress = 0`.
   - Add lifecycle checks (e.g. deterministic at `age = 0.75`, finite coordinates, particle count/alpha drops smoothly toward `age = 1.0`).

### Objective 2: Real Multi-Flower Garden
Right now, clicking **Garden** renders 4–7 hardcoded demo flowers.

**What to implement:**
1. **Fetch real flowers:** When entering Garden mode, call `GET {API}/api/flowers?spec=1`.
   - Filter to items that have a valid `spec` (skip or bridge any legacy items without `spec`).
   - Arrange flowers across the viewport with depth layering (scale, x-position, subtle y-offset, atmospheric fade) — use deterministic placement derived from `flower.id` or `spec.seed` so the garden doesn't jump on reload.
   - Render each flower at its real `age_progress` (with gentle live breathing, and any very fresh flower `< 1 min` old can still be finishing its bloom).
   - Cap simultaneous flowers/density so total particles stay smooth on desktop and mobile (e.g. newest 7–10 flowers on desktop, 4–5 on mobile, with density scaled to stay within a smooth frame budget).
2. **Garden interaction:**
   - Hovering or clicking a flower in the garden highlights it softly and shows its poem (or opens its single-flower view with `?flower=<id>` and a "Back to garden" button).
   - Keep the feeling box accessible from the garden so a user can plant a new flower directly into the garden.
3. **Fallbacks & polish:**
   - If the backend returns 0 spec flowers (or is unreachable), fall back gracefully to the demo garden with a quiet note (and keep `?demo=1` available for offline demos).
   - Keep the manual emotion buttons working (can be tucked under a collapsible drawer or `?dev=1` once the user confirms the AI flow is the primary UX — check with the user before removing them).
4. **Performance check:**
   - Measure actual FPS in Chrome for both single-flower (e.g., intense peony) and multi-flower garden. If FPS drops below ~45fps desktop / ~25fps mobile, tune per-flower density or cell-grid projection.

---

## 7. Local Dev & Test Commands (Windows PowerShell)

> Note: PowerShell execution policy on this machine blocks `npm.ps1`. Invoke `node` directly instead of `npm run`.

```powershell
# 1. Start local backend (port 5055, reads bloom-backend/.env for REPLICATE_API_TOKEN)
cd D:\BLOOOM\TECHNICAL\bloom-backend
$env:FRONTEND_URL = "http://127.0.0.1:4173"
.\.venv\Scripts\python.exe -c "from app import app; app.run(port=5055)"

# 2. Build & start local frontend preview (port 4173)
cd D:\BLOOOM\TECHNICAL\bloom-frontend
node scripts/build.mjs
node scripts/preview.mjs

# 3. Open in browser (wired to local backend)
# http://127.0.0.1:4173/?api=http://127.0.0.1:5055

# 4. Run frontend golden + validator regression tests (must stay 100% green)
cd D:\BLOOOM\TECHNICAL\bloom-frontend
node scripts/golden.mjs

# 5. Run backend offline unit tests (14 tests)
cd D:\BLOOOM\TECHNICAL\bloom-backend
.\.venv\Scripts\python.exe -m unittest tests.test_flower_spec -v
```
