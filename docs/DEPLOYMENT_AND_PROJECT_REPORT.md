# Petition Co-Pilot: deployment and project report

**Status (30 Nov 2026): prepared and tested locally, not yet deployed.** Deploying needs your Vercel and Render
accounts and the code on GitHub (see [Manual steps](#manual-steps-what-you-need-to-do)). No live URL exists yet;
the URL sections below are filled in once the services are created.

| | |
|---|---|
| Frontend | **Vercel**: React + Vite build, PWA (static files only) |
| Backend | **Render**: the existing FastAPI Docker image (voice check, PDF engine) |
| Database | SQLite on a **Render persistent disk** (`/srv/data/petitions.db`) |
| Frontend URL | *not created yet*: `https://<your-project>.vercel.app` once deployed |
| Backend URL | *not created yet*: `https://<your-service>.onrender.com` once deployed |

This is a **hackathon prototype**. It has not had a security review; do not use it for real citizens' personal data
in production without one (see [Security](#security-considerations)).

---

## 0. Render Free variant (chosen for a 4-day demo, no payment)

Measured on this PC with the real image limited like Render Free (512 MB RAM, **0.1 CPU**), 30 Nov 2026:

| | |
|---|---|
| Start-up | health check answers after ~11 s; voice model loaded after ~20 s (`base`, built into the image) |
| Memory | peak ~350 MB (voice checks + Kannada PDFs): fits in 512 MB, no out-of-memory |
| Voice language check | **`base`: 11–14 s** per spoken answer (the app gives up at 15 s and uses the transcript). **`tiny`: ~5.5 s** (downloaded at each start: start-up ~35–60 s) |
| PDF | first ~8 s (fonts loading), then ~1 s |
| Follow-up answers (names, phones) | instant |

**Render settings:** Docker · branch `main` · Root Directory `backend` · Dockerfile Path `./Dockerfile` ·
region Singapore · Free · Health Check Path `/api/health`. No disk, no Caddy, no `docker-compose.prod.yml`, no
`render.yaml` (that file is only for the paid Blueprint variant below).

**Environment variables (Render Free):** `ACCESS_CODE` (mandatory, long random value), `CORS_ORIGINS` (the
Vercel URL), `VOICE_LID_THREADS=1`, `HISTORY_TEMPORARY=1`; optional `VOICE_LID_MODEL=tiny` (faster, less
tested for Kannada / Hindi), or `VOICE_LID=0` (no audio language check: instant, the language comes from the
selector and the words), or `PETITION_DB=` (empty: no saved history at all). Do not set `PORT`.

**What is lost on Render Free:** the saved-petitions database lives inside the container. It is erased on every
redeploy, restart, environment-variable change, and when the free service sleeps after ~15 minutes without
requests (the next request then takes about a minute to wake it). In-progress drafts are also kept in each
browser (local storage), and finished documents are kept as the downloaded PDFs.

## 1. Deployment architecture

```
Phone / PC browser (Chrome, Edge) ── HTTPS ──▶ Vercel: index.html, JS/CSS, manifest, icons, service worker
        │                                         (vercel.json: SPA routing, security headers, cache rules)
        │
        └── HTTPS, X-Access-Code header ──▶ Render: FastAPI backend (Docker, Starter instance, 512 MB)
                                                ├─ local Whisper voice-language check (CPU)
                                                ├─ WeasyPrint PDF engine with Noto Indic fonts
                                                └─ SQLite on a persistent disk mounted at /srv/data
Speech recognition itself runs in the browser (Chrome / Edge's online speech service), as before.
```

* The frontend calls the backend directly (cross-origin). Its address is set at build time with `VITE_API_BASE`;
  the backend allows only the Vercel site's origin (`CORS_ORIGINS`).
* **Protection:** Vercel's Hobby plan cannot password-protect a production site, and the Render URL is public
  anyway, so anyone could otherwise call `/api/petitions` directly (CORS stops only other websites' pages, not
  scripts). The backend therefore has an **access code** (`ACCESS_CODE`): without it, every `/api` request except
  the plain health check is refused (401). The app asks for the code once per device.
* **Why Render's paid Starter plan:** Free Render web services cannot attach a persistent disk (petitions would be
  lost on every deploy) and sleep when idle. Starter (512 MB RAM, 0.5 CPU) is enough: measured peak **~313 MB**
  with the voice model loaded, voice checks and PDFs in three languages. Cost: Render's Starter price plus $0.25
  per GB-month for the 1 GB disk (check Render's pricing page for current rates).
* **Why SQLite stays:** one backend instance with one disk suits SQLite well; no migration was needed.

## 2. Frontend on Vercel

Configured in `frontend/vercel.json`:

* Build: `npm ci`, `npm run build`, output `dist` (Vite). **Root directory: `frontend`** (set in the Vercel project).
* SPA routing: every path that is not a file is served `index.html` (refresh on any URL works).
* Headers: CSP (`connect-src 'self' https://*.onrender.com`), HSTS, `nosniff`, `X-Frame-Options`, Referrer-Policy,
  `Permissions-Policy: microphone=(self)` (the microphone is allowed for the app itself).
* Cache: hashed `/assets/*` cached for a year (immutable); `index.html`, `/sw.js`, `/manifest.webmanifest`
  `no-cache` so installed apps find new versions; the manifest is served as `application/manifest+json`.
* Environment variable (Vercel project → Settings → Environment Variables, **Production**):
  `VITE_API_BASE=https://<your-service>.onrender.com/api`. It is read **at build time**: redeploy after changing it.

## 3. Backend on Render

Configured in `render.yaml` (a Render Blueprint):

* Docker runtime, `backend/Dockerfile`, context `backend/`, region Singapore (nearest to India), plan `starter`.
* Health check: `GET /api/health` (open, shows only status, mode and whether the voice check is loaded).
* Persistent disk `petitions`, 1 GB, mounted at `/srv/data`; `PETITION_DB=/srv/data/petitions.db`.
* `buildFilter`: only changes under `backend/` redeploy the backend.
* The container listens on Render's `$PORT`; starts as root only to give the app user the disk folder (Render's
  disk may be mounted root-owned), then runs the app as the unprivileged user `app` (process 1).

## 4. Environment variables

| Name | Where | Value | Secret? |
|---|---|---|---|
| `ACCESS_CODE` | Render | generated by the Blueprint (random); copy it from the Render dashboard and give it to the petition writers | **yes** |
| `CORS_ORIGINS` | Render | the Vercel URL, exactly, e.g. `https://petition-copilot.vercel.app` (no trailing slash; several: comma-separated) | no |
| `PETITION_DB` | Render | `/srv/data/petitions.db` (set by the Blueprint) | no |
| `VOICE_LID_THREADS` | Render | `1` (set by the Blueprint: Starter has half a CPU) | no |
| `OPENAI_API_KEY` | Render | optional; empty = local mode. With a key, the citizen's words are sent to OpenAI | **yes** |
| `VITE_API_BASE` | Vercel | `https://<your-service>.onrender.com/api` | no |

All other settings keep their defaults (`.env.example` lists them). Secrets live only in the Render dashboard:
`.env` files are git-ignored, nothing secret is in the repository, and `VITE_*` values end up in the public JS
bundle, so **never put a secret in a `VITE_` variable**.

## 5. Database and persistence

* SQLite file `/srv/data/petitions.db` on the Render disk. It survives deploys, restarts and rebuilds; the
  container's own filesystem does not.
* Not reachable from the internet: only through the API, and only with the access code.
* Render takes daily snapshots of persistent disks (check the disk's page in the dashboard for restore options).
  Manual copy via the service's Shell tab:
  `python -c "import sqlite3; s=sqlite3.connect('/srv/data/petitions.db'); d=sqlite3.connect('/srv/data/backup.db'); s.backup(d); d.close()"`.
* A service with a disk runs as one instance, and Render cannot do zero-downtime deploys for it: expect a short
  interruption during each backend deploy.

## 6. PWA installation

Vercel serves the site over HTTPS with the manifest, icons and service worker, which is what Chrome needs.

* Android Chrome: open the Vercel URL → **⬇ Install app** (Chrome's own prompt) or ⋮ → *Install app*.
* Desktop Chrome / Edge: install icon in the address bar.
* The service worker caches only the app's own files; the API is on another site and is never touched by it.
* Updates: the page is loaded network-first, so the newest version runs when online; an open app shows a
  *Reload* banner when a new version arrives.
* The access code is asked once per device (installed app included) and stored in that browser.

## 7. Files created, modified and deleted

No file was deleted. Everything below is uncommitted on your PC until you approve a commit (see Manual steps).
It includes the work of this session's earlier tasks, which has not been pushed to GitHub yet either.

### For this deployment (Vercel + Render)
| File | Change |
|---|---|
| `render.yaml` *(new)* | Render Blueprint: Docker service, Starter plan, disk, health check, environment variables |
| `frontend/vercel.json` *(new)* | Vercel build settings, SPA routing, security headers, PWA cache rules |
| `backend/docker-entrypoint.sh` *(new)* | gives the app user the database folder if the disk is root-owned, then starts the app as that user |
| `backend/Dockerfile` | uses the entrypoint; listens on `$PORT` (8000 by default, so Docker Compose is unchanged); no `USER app` line any more (the entrypoint drops to `app`) |
| `.gitattributes` *(new)* | keeps `*.sh` files with Linux line endings when checked out on Windows (otherwise the entrypoint breaks) |
| `backend/app/config.py` | `ACCESS_CODE` setting (empty by default: unchanged local behaviour) |
| `backend/app/main.py` | access-code check for `/api` (constant-time compare; plain health check open; CORS still applied to refusals); `Cache-Control: no-store` on API responses; CORS allows the `X-Access-Code` header |
| `frontend/src/api.js` | backend address from `VITE_API_BASE` (default `/api`); sends the stored access code |
| `frontend/src/App.jsx` | asks for the access code when the backend requires it; "That access code is not right" for a wrong one |
| `frontend/src/styles.css` | the code field uses the existing input style |
| `backend/tests/test_access.py` *(new)* | 5 tests: everything locked without the code, works with it, health check open, cross-site refusal readable, no code = unchanged |
| `frontend/tests/api.test.mjs` | 3 more tests: default `/api`, code sent with every request, `ACCESS_REQUIRED` reported |
| `.env.example`, `README.md` | `ACCESS_CODE`, `VITE_API_BASE`; link to this report |
| `docs/DEPLOYMENT_AND_PROJECT_REPORT.md` *(new)* | this report |

### Alternative deployment prepared earlier in this session (kept, still valid)
`docker-compose.prod.yml`, `deploy/Caddyfile`, `DEPLOY.md` (one Linux server, Caddy with HTTPS and a password),
plus a CI step validating it. Not used for Vercel + Render.

### Earlier work in this session (also not on GitHub yet)
* PWA: `frontend/public/` (manifest, service worker, icons), `frontend/src/install.js`, `index.html`, `main.jsx`,
  `vite.config.js`, `nginx.conf`, `components.jsx`, tests `pwa.test.mjs`.
* Names and phone numbers: `backend/app/service.py`, `voice.py`, `llm.py`, `docs.py`, `models.py`, `main.py`,
  tests `test_personal_details.py` (plus two adjusted assertions in `test_api.py`, `test_language.py`).
* Microphone permission: `frontend/src/mic.js`, `App.jsx`, `components.jsx`, `styles.css`, tests `mic.test.mjs`.

## 8. Test results (30 Nov 2026, this PC)

**Automated (all pass):**
* Backend: **238 passed, 9 skipped** (`pytest`). The 9 skipped are PDF-rendering tests that need WeasyPrint's system
  libraries, which this Windows PC lacks; PDFs were tested in Docker instead (below).
* Frontend: **47 passed** (`npm test`), production build OK, `vercel.json` valid JSON, `docker compose config` valid.

**Run by hand here, against the real Docker image configured as on Render** (`PORT=10000`, empty root-owned disk at
`/srv/data`, `ACCESS_CODE` set, 512 MB memory limit):
* Starts and listens on `$PORT`; health check open; `/api/config` refused (401) without the code.
* The root-owned disk is taken over; the database is created on it; the app runs as `app` (process 1); a petition
  saved before survives deleting and recreating the container (as in a Render redeploy).
* Memory: peak ~313 MB (voice checks, PDFs in Kannada, Hindi, English), no out-of-memory.

**Run by hand in Chrome on this PC: real cross-origin split** (frontend built with `VITE_API_BASE` and served from
`localhost:4173`, backend container on `localhost:10000` with `CORS_ORIGINS=http://localhost:4173`):
* The access-code screen appears; a wrong code is refused; the right one loads the app and the saved petitions.
* From that page: a Hindi story → follow-up answers (address; phone said in Hindi words → `9844567890`) → nothing
  missing → document wording → **PDF** (200, `application/pdf`, document-ID header readable) → petition saved and
  read back → `/api/petitions` without the code refused (401).

**Not performed** (need the live services or a device):
* Anything on Vercel or Render, the real URLs, `vercel.json` headers as served by Vercel, Render's disk behaviour.
* Real microphone speech in the deployed app; Android and the installed app.
* PWA install from the live HTTPS site, and the update banner after a live redeploy.

## 9. Limitations

* One shared access code for everyone: no per-user accounts, and everyone with it sees every saved petition.
* The code is stored in each browser that entered it (until site data is cleared).
* No rate limiting on wrong codes. Mitigated by the long random code Render generates.
* CSP allows any `*.onrender.com` backend until it is narrowed to your exact Render URL (see improvements).
* The backend has short downtime during deploys (single instance with a disk), and voice checks are slower on
  Starter's half CPU than on a PC.
* Vercel preview deployments have other URLs and are refused by the backend's CORS (only production is allowed).
* Speech recognition depends on Chrome / Edge's online speech service.

## 10. Redeploy, fix, roll back, logs

* **Redeploy:** push to the connected branch: Vercel rebuilds the frontend; Render rebuilds the backend if
  `backend/` changed. Manual: Vercel → Deployments → *Redeploy*; Render → *Manual Deploy* → *Deploy latest commit*.
  After changing `VITE_API_BASE` on Vercel, redeploy (it is a build-time value).
* **Fix a bug after deployment:** reproduce locally (`docker compose up --build`, or the dev servers), fix, run
  `pytest` and `npm test`, push. Change of a backend setting (e.g. `CORS_ORIGINS`): Render → Environment → save
  (Render redeploys by itself).
* **Roll back:** Vercel → Deployments → a previous deployment → *Promote to Production* (Instant Rollback).
  Render → the service → Events / Deploys → a previous deploy → *Rollback*. Or `git revert` the commit and push.
  Rolling back the code does not roll back the database (restore a disk snapshot only if data was damaged).
* **Logs:** Render → the service → *Logs* (backend requests, errors, start-up, voice-model loading).
  Vercel → the project → *Deployments* → a deployment → build logs. Frontend errors: the browser's DevTools console.
* **Change the access code:** Render → Environment → `ACCESS_CODE` → new value → save; every device then asks
  for the new code.

## Security considerations

* HTTPS on both services (platform certificates); HSTS on the frontend.
* The API refuses everything without the access code, compared in constant time; the code is never logged or
  returned. The plain health check is open for Render and reveals no data.
* CORS allows only the Vercel origin; refusals still carry CORS headers so the app can ask for the code.
* API responses carry `Cache-Control: no-store`; the service worker never caches the API.
* The database is on a private disk, reachable only through the protected API; the container runs the app as an
  unprivileged user.
* Secrets (`ACCESS_CODE`, `OPENAI_API_KEY`) only in the Render dashboard; nothing secret in Git or in the frontend.
* Anyone with Render dashboard access can read the database and the access code: protect that account (2FA).
* Not production-grade: no security review, no user accounts, no audit log, no data-retention policy.

## Future improvements

**High priority (before any real citizen data)**
* A security review; per-user accounts (each writer sees only their own petitions) instead of a shared code.
* Narrow the CSP `connect-src` to the exact Render URL; rate-limit failed access-code attempts.
* A data-retention policy (delete petitions after a set time) and documented backups / restore.

**Medium**
* A custom domain for both services (one site name for users; the code could then move to an HTTP-only cookie).
* An audit log of who opened or deleted a petition.
* Uptime monitoring on `/api/health`.

**Low**
* Automated end-to-end tests against a staging deployment.
* A larger Render instance if voice checks feel slow on half a CPU.

## Manual steps (what you need to do)

1. **Approve putting the code on GitHub.** Nothing is committed yet. Render and Vercel deploy from GitHub; your
   repository can stay private (both can read private repositories once you authorise them).
2. **Render** (needs your account; the Starter plan and the disk are paid, so a card is required):
   1. Sign in at render.com with GitHub and allow access to the repository.
   2. *New* → *Blueprint* → choose the repository. Render reads `render.yaml` and shows the service, plan and disk.
   3. It asks for `CORS_ORIGINS` (enter your planned Vercel URL, or leave it and set it in step 4) and
      `OPENAI_API_KEY` (leave empty for local mode). Apply.
   4. When the deploy is green, note the service URL (`https://….onrender.com`) and open
      `https://….onrender.com/api/health`: it should show `"status":"ok"` and the voice check available.
   5. Environment → copy `ACCESS_CODE` (keep it private; give it only to the petition writers).
3. **Vercel** (free Hobby plan is enough):
   1. Sign in at vercel.com with GitHub → *Add New* → *Project* → import the repository.
   2. **Root Directory: `frontend`** (Vite is detected; `vercel.json` sets the rest).
   3. Environment variable `VITE_API_BASE` = `https://….onrender.com/api` (your Render URL + `/api`). Deploy.
   4. Note the production URL (`https://….vercel.app`).
4. **Connect them:** Render → Environment → `CORS_ORIGINS` = the exact Vercel URL → save (Render redeploys).
5. **Check:** open the Vercel URL, enter the access code, and go through a petition with the microphone on a PC and
   on an Android phone; install the app; generate a PDF; save, redeploy the backend, check the petition is still
   there. Then send me both URLs and I will run the live checks and fill in this report's URL table.
