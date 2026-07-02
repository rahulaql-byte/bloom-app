# BLOOM — BUILD BRIEF FOR ANTIGRAVITY

You are building **Bloom**, an emotional art system. A person describes how
they're feeling in plain language. The system turns that into a haiku, then
into a translucent, soft-focus flower image. The flower lives in an infinite
foggy 3D garden, ages visibly over days, and eventually disappears forever.
Nothing is saved or recoverable once it dies — that's the entire point.

This is a contemplative art piece, not a productivity tool. Every decision —
color, pacing, copy, animation — should read as *soft, slow, and Japanese in
sensibility* (mono no aware: the beauty of impermanence). Avoid anything that
feels like a SaaS dashboard: no bright colors, no snappy micro-interactions,
no gamification.

Build this as two deliverables: a **Flask backend** and a **single-file HTML
frontend** (no build step — this is deployed by editing one file directly in
GitHub and letting Vercel auto-deploy the static file; Railway auto-deploys
the backend the same way on push). Then deploy both and verify the live
result in a real browser before handing back. Do not consider this done
until you have created a bloom end-to-end against your own running backend
and watched it render in the garden.

---

## 1. BACKEND (Flask + Neon Postgres + Replicate)

### Two-stage AI pipeline

**Stage 1 — emotion text → haiku**, via Replicate, model
`meta/meta-llama-3-70b-instruct` (use 405B instead only if you have
confirmed account access to it):

```
You are a contemplative poet. A person has shared how they're feeling:

"{emotion_text}"

Write a haiku (5-7-5 syllable structure) that captures the essence of this feeling. The haiku should be:
- Subtle, not obvious
- Evocative, not explanatory
- Sensory, grounded in image
- Tender, not dramatic
- Japanese aesthetic (nature imagery, seasonal reference)

The haiku will be used to generate a flower image, so let the emotion emerge through natural metaphor.

Respond with ONLY the haiku, three lines, no preamble, no quotation marks, no title.
```
Params: temperature 0.7, max_tokens 80, top_p 0.9.

**Stage 2 — haiku → flower image**, via Replicate, model
`black-forest-labs/flux-dev`:

```
Translucent frosted glass and silk, soft gradient pastels, but in Japanese style, minimal, in fog, soft Fujifilm Pro 400H film grain, extreme soft focus with blurred edges, diffused natural lighting, minimal contemplative composition, ethereal dreamlike quality.

dEPICT AN EMOTION based on this haiku:
{haiku}

TECHNICAL: Professional flat gradient filled render, scattering, rim lighting, depth of field blur, smooth color transitions.

COMPOSITION: Single flower with delicate stem, vertical orientation, pure gradient background (no ground, no leaves, no additional elements), centered subject, breathing space around flower.

FORBIDDEN: Sharp focus, photorealistic details, multiple flowers, leaves, ground plane, busy backgrounds, harsh lighting. Let a flower form emerge that embodies this feeling. The flower's shape, petal arrangement, and presence should naturally express this emotional quality.
```
Params: aspect_ratio "2:3", num_outputs 1, output_format "webp", output_quality 90.

Do not alter this wording — it's been iterated on and tested against real
output. Preserve it exactly.

### Data model (Postgres via SQLAlchemy)

One table, `flowers`:
- `id` (UUID, pk)
- `created_at` (timestamp, default now)
- `emotion_text` (text)
- `haiku` (text)
- `emotion_type` (string — see classifier below)
- `flower_image_url` (text)
- `max_age_hours` (float, default 168 = 7 days)
- `position_x`, `position_y`, `position_z` (floats — random on creation:
  x ∈ [-10,10], y ∈ [-5,5], z ∈ [15,30])
- `session_id` (string, optional)

**Important:** don't store or update "age" as a column. Compute it on every
read from `created_at` vs now, and derive `age_progress = age_hours /
max_age_hours` (clamped 0-1) and `is_dead = age_progress >= 1.0`. This avoids
needing a cron job just to keep ages accurate.

### Emotion classifier (no extra API call)

Simple keyword match across `emotion_text + haiku` against 8 categories:
joy, sadness, tenderness, loneliness, fear, anger, contentment, anxiety.
Score by keyword hits, default to "contentment" if nothing matches. This only
drives which color family the frontend uses — keep it cheap and local.

### API

- `POST /api/create-bloom` — body `{emotion_text, session_id?, max_age_hours?}`.
  Validate emotion_text is non-empty and ≤500 chars. Run both AI stages, save
  the row, return the full flower object (id, haiku, emotion_type,
  flower_image_url, position, age_hours, max_age_hours, age_progress,
  is_dead). Return 502 with an error message if either AI call fails —
  don't save a partial row.
- `GET /api/flowers` — return all flowers where `is_dead` is false, newest
  first.
- `GET /api/flowers/<id>` — single flower or 404.
- `POST /api/flowers/cleanup` — hard-delete any row where age_progress ≥ 1.0.
  This is a maintenance endpoint, meant to be hit by a daily Railway cron —
  it is not required for correctness since dead flowers are already excluded
  from `/api/flowers`.
- `GET /health` — `{"status": "ok"}`.

CORS: allow the deployed frontend origin (env var `FRONTEND_URL`), or `*`
while testing.

`DATABASE_URL` should fall back to a local SQLite file when unset, so the
backend runs with zero config for local testing. Normalize `postgres://` →
`postgresql://` if Neon/Railway hands you the old scheme.

### Deployment

Railway, via `Procfile`: `web: gunicorn app:app --bind 0.0.0.0:$PORT`. Env
vars needed: `REPLICATE_API_TOKEN`, `DATABASE_URL` (Neon), `FRONTEND_URL`.

---

## 2. FRONTEND (single `index.html`, Three.js via CDN, no build step)

### Art direction — read this before building anything

**This is not a website with a hero section and a button. It is a slow
defocus-to-focus reveal, like a camera racking focus through fog, that
never fully resolves into "normal UI."** Reference screenshots of the
actual live site establish the language precisely — build to match these,
not to generic landing-page conventions:

1. **Everything starts over-blurred and slowly sharpens.** The "Bloom"
   wordmark itself is illegible at first (heavy `filter: blur(20-30px)`),
   and resolves toward legible-but-still-soft over several seconds —
   never crisp, never fully in focus. Apply this same defocus→partial-focus
   treatment to every piece of text and every shape that appears, not just
   on page load but any time new content enters (a modal opening, a flower
   appearing, the generating-state copy changing).
2. **Layered, color-separated glow — not a flat blur.** The reference orb
   shot (dark green core, pink halo offset to one side, orange/gold halo
   offset to another) is achieved with 2-3 overlapping radial-gradient
   blobs of *different* colors, each independently blurred and slightly
   offset in position, composited with `mix-blend-mode: screen` or
   `multiply`. Do not use a single Gaussian blur on one shape — the
   chromatic offset between layers is what reads as "artistic" rather than
   "just blurry."
3. **Dawn-sky gradient background**, full-bleed, slowly shifting: pale blue
   at the top through lavender-grey through warm peach/cream at the
   bottom (`#B8C8D8` → `#E0D4CC` → `#F5E6D3` roughly). This gradient
   should drift almost imperceptibly over the course of minutes — not a
   static CSS background.
4. **Suspended grain/dust, not falling rain.** Small colored specks (soft
   pink, gold, white — 1-3px, low opacity, irregular placement) scattered
   across the entire viewport, drifting extremely slowly, more like dust
   suspended in light than rain falling. Independent of the fog-particle
   system in the 3D garden — this dust layer belongs to the 2D page shell
   itself and should persist across every state (landing, modal,
   generating, garden).
5. **Minimal chrome, emerging rather than placed.** No navbar, no visible
   button until it's earned — in the reference, the only fixed UI is a
   small mute/sound toggle (top-right) and a single soft loading dot. Any
   button or input should fade/sharpen into being through the same
   defocus-reveal treatment as everything else, not simply appear.
6. **Ambient sound is part of the piece.** The mute/unmute icon implies a
   soft ambient audio bed (wind, distant rain, very quiet drone) plays by
   default. Include a real toggle wired to an `<audio>` element (loopable
   ambient track — a placeholder silent/soft loop is fine if no final
   asset exists yet), muted state persisted in memory for the session.
7. **Pacing is slow on purpose.** The reveal from illegible → readable
   should take several seconds, not milliseconds. Resist the urge to
   "snap" anything into place. If in doubt, slow it down further.

This art direction governs the **entire page shell** — landing, modal,
generating state, and the transition into the garden — not just the 3D
scene. The Three.js garden (fog, particles, flowers) described below is
the destination; everything above is how you arrive there.

**Implementation sketch** (adapt, don't copy verbatim — but this is the
right technique, not just the right vibe):

```css
/* Defocus-reveal: applied to text/panels as they enter */
.defocus-reveal {
  filter: blur(28px);
  opacity: 0;
  transition: filter 3.5s ease-out, opacity 2.5s ease-out;
}
.defocus-reveal.settled {
  filter: blur(2px);   /* never fully sharp */
  opacity: 1;
}

/* Layered color-separated glow orb, like the reference screenshot */
.glow-orb {
  position: absolute;
  border-radius: 50%;
  filter: blur(40px);
  mix-blend-mode: screen;
}
.glow-orb--core   { background: #2f4a3d; width: 140px; height: 140px; }
.glow-orb--pink   { background: #ffb3c6; width: 180px; height: 180px;
                     transform: translate(-30px, -40px); }
.glow-orb--amber  { background: #f0b060; width: 160px; height: 160px;
                     transform: translate(40px, 30px); }

/* Dawn-sky gradient, slowly drifting */
body {
  background: linear-gradient(180deg, #B8C8D8 0%, #E0D4CC 55%, #F5E6D3 100%);
  background-size: 100% 200%;
  animation: sky-drift 180s ease-in-out infinite alternate;
}
@keyframes sky-drift {
  from { background-position: 0% 0%; }
  to   { background-position: 0% 15%; }
}
```

Add the `.settled` class via JS after a short delay (or on next frame) to
trigger the transition rather than starting settled. Reuse `.glow-orb`
compositions behind the wordmark, behind the emotion-input panel, and as
ambient background motion during the generating state — it's a recurring
motif, not a one-off hero decoration.

### Flow

1. **Landing state**: the dawn-gradient background is visible immediately;
   the "Bloom" wordmark and a one-line poetic tagline defocus-reveal in
   per the art direction above, taking several seconds to settle. Once
   settled, a single soft button — "Create your first bloom" — resolves
   into view the same way (not a hard fade, a soft focus-pull).
2. **Emotion input**: clicking that button opens a centered panel — not a
   hard-edged modal box, keep it borderless/translucent, consistent with
   the rest of the shell — with a textarea (max 300 chars), placeholder
   like "I feel a quiet joy, like morning light through curtains...", and
   a "Let it bloom" submit button. The panel itself should defocus-reveal
   in rather than pop.
3. **Generating state**: while waiting on `POST /api/create-bloom` (takes
   15-20 real seconds), keep the dust/gradient/glow shell running
   underneath and cycle soft text — "Listening... / Imagining... /
   Growing..." — every ~2.5s, each transition using the same defocus
   treatment rather than a hard cut. No progress bar — the wait is
   deliberate, not a bug to hide.
4. **Garden**: on success, the 2D shell's blur/gradient/dust dissolves
   into the infinite foggy 3D space — treat this as a continuation of the
   same defocus language (the 2D fog literally becomes the 3D fog), not a
   scene cut. Camera auto-drifts forward continuously. The new flower —
   and any others already returned by `GET /api/flowers` — appear as real
   AI-generated images (billboarded planes facing the camera), not
   procedural geometry.
5. **Ongoing**: poll `GET /api/flowers` every ~25s to pick up new/aging/dead
   flowers without a reload. A floating "+" button (bottom-right) reopens the
   emotion input once at least one bloom exists — same emergence treatment,
   not a static fixed icon.
6. **Interaction**: click a flower → raycast, select it, increase its
   opacity/glow, dim the rest, show its haiku in a centered text overlay
   using the same defocus-reveal as everything else. Click empty space or
   press Escape → deselect. Mouse movement → subtle camera parallax
   (~±5°). Scroll → temporarily triples drift speed for ~0.5s (a gentle
   "push forward" gesture), then eases back.

### Rendering details

- `THREE.FogExp2`, color `0xF5E6D3`, density `0.12`.
- Ambient light only (`0xFFE8D6`, intensity ~0.8) — no directional lights,
  everything stays diffused.
- Each flower: `PlaneGeometry` with the generated image as a texture
  (`MeshBasicMaterial`, transparent, `depthWrite: false`). Correct the plane's
  aspect ratio once the texture loads (images come back ~2:3).
- Breathing animation: scale oscillates ±3% on a 6-8s sine cycle, phase
  randomized per flower so they don't pulse in sync.
- Opacity = f(distance from camera, age_progress): fades with distance
  (visible range ~15 units) and fades further as age_progress crosses 0.5
  and 0.8, floor at 0.05 so nothing hard-cuts.
- Respawn logic: when a flower's z drops more than 5 units behind the
  camera, reposition it 25 units ahead at a new random x/y — this maintains
  the "infinite" feeling without infinite geometry.
- ~200 fog particles (fewer, ~80-90, on mobile — sniff `navigator.userAgent`),
  drifting toward the camera and respawning ahead, additive blending, low
  opacity (~0.15).
- Post-processing: `UnrealBloomPass` (strength 0.5, radius 0.8, threshold
  0.3) for the soft glow on selection, plus a small custom film-grain
  `ShaderPass` (temporal noise, amount ~0.025) for the Fujifilm Pro 400H
  texture. Keep both subtle — this should read as "soft light," not "VHS
  filter."

### Color system (for UI chrome, not the flowers themselves — those come from FLUX)

```
Atmosphere:   #F5E6D3 (fog/background)
Sepia (death, all emotions converge here): #A8968A

joy:         #FFB899 → #FFD4B3 → #D4A88E → #A8968A
sadness:     #A8B8CC → #C4C8D8 → #9B9BA8 → #A8968A
tenderness:  #FFCCBB → #FFE0CC → #D4B3A0 → #A8968A
loneliness:  #B8C4CC → #D4DCE0 → #9BA3A8 → #A8968A
fear:        #B8D4CC → #C4E0D8 → #9BB3AA → #A8968A
anger:       #CC8877 → #B8909E → #998877 → #A8968A
contentment: #D4CCB8 → #E8E0CC → #B3A894 → #A8968A
anxiety:     #C4B8CC → #D8CCD4 → #A89BA3 → #A8968A
```

Text color: warm dark brown (`#6b5d52`), never pure black. Typography:
serif (EB Garamond, Georgia fallback), generous line-height, italics for
tagline/haiku text.

### Config

Top of the script:
```js
const CONFIG = {
  API_BASE_URL: window.BLOOM_API_URL || "http://localhost:5000",
  POLL_INTERVAL_MS: 25000,
  DRIFT_SPEED: 0.015,
};
```
Set `window.BLOOM_API_URL` to the deployed Railway URL before this script
tag runs, once deployed.

### Deployment

Static `index.html`, no build step. Push to the repo, Vercel serves it as-is.

---

## 3. SELF-TESTING — DO NOT SKIP

Before handing this back, verify all of the following yourself:

1. **Backend boots** and `GET /health` returns 200.
2. **Validation works**: `POST /api/create-bloom` with empty `emotion_text`
   returns 400 with a clear error, and does *not* call either AI model.
3. **Full pipeline works for real**: create a bloom with real text (e.g. "I
   feel a quiet joy, like morning light through curtains"), using a real
   `REPLICATE_API_TOKEN`. Confirm the response contains a 3-line haiku and a
   working `flower_image_url` that actually loads an image when opened
   directly in a browser tab.
4. **Emotion classification is sane**: the above input should classify as
   "joy" or "contentment," not "anger" or "fear."
5. **Frontend renders the real image**: open the deployed (or local)
   frontend in an actual browser, create a bloom, and visually confirm the
   flower plane shows the real generated image — not a placeholder, not a
   broken-image icon — correctly proportioned, fading in fog, breathing.
6. **Polling works**: leave the garden open, create a second bloom via a
   direct API call, confirm it appears in the garden within ~25s without a
   page reload.
7. **Click interaction works**: click the flower, confirm it glows and its
   haiku appears in text; click empty space, confirm it deselects.
8. **Aging math is sane**: manually query a flower shortly after creation
   and confirm `age_progress` is a small positive number, not 0 forever and
   not something absurd like negative or >1.
9. **Mobile viewport**: resize/emulate a mobile width and confirm the layout
   doesn't break and fog particle count visibly drops (check the network/perf
   tab, not just visually).

Report back with: what you verified, any deviations you made from this brief
and why, and the live URLs for both the backend and frontend once deployed.
