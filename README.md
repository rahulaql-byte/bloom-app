# Bloom

> *Where feeling becomes flower. Where flower becomes memory. Where memory dissolves into fog.*

An emotional art system. You describe how you're feeling; Bloom writes a haiku and generates a translucent FLUX flower image that lives in an infinite 3D garden for seven days — then disappears forever.

---

## Structure

```
bloom-backend/      Flask API (Railway)
bloom-frontend/     index.html is the pixel-flower page; original.html is the first version, served at /original (Vercel)
```

## Backend — local dev

```bash
cd bloom-backend
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
cp .env.example .env          # fill in REPLICATE_API_TOKEN
python app.py
```

`GET http://localhost:5000/health` → `{"status":"ok"}`

## Frontend — local dev

Open `bloom-frontend/index.html` directly in a browser, or serve with:

```bash
npx serve bloom-frontend
```

The frontend calls `http://localhost:5000` by default.  
To point it at Railway, add before the importmap:

```html
<script>window.BLOOM_API_URL = "https://your-app.railway.app";</script>
```

## Deploy

**Backend → Railway**
1. Push this repo to GitHub
2. New Railway project → "Deploy from GitHub repo" → select `bloom-backend/` root
3. Add env vars: `REPLICATE_API_TOKEN`, `DATABASE_URL` (Neon), `FRONTEND_URL`

**Frontend → Vercel**
1. New Vercel project → import this repo → set root directory to `bloom-frontend`
2. Deploy — no build command needed

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| POST | `/api/create-bloom` | Run LLaMA + FLUX pipeline |
| GET | `/api/flowers` | All live flowers |
| GET | `/api/flowers/<id>` | Single flower |
| POST | `/api/flowers/cleanup` | Permanently delete dead flowers and their words. Needs the `X-Cleanup-Token` header to match `CLEANUP_TOKEN`; closed when that is unset |

## Art direction

Built to the *mono no aware* aesthetic from the brief: defocus-reveal on all content, layered chromatic glow orbs, dawn-sky gradient, suspended dust, Three.js fog garden. Nothing is sharp. Nothing snaps. Everything dissolves.
