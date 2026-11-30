# Petition Co-Pilot

**Speak your problem. Get a print-ready petition.**

Petition Co-Pilot is a voice-first assistant for petition writers in India. A citizen explains their problem out
loud in **Kannada, Hindi or English**, the way they would to a person. The co-pilot works out which language they
are speaking and which document they need. It asks only for the details that are still missing, one question at a
time, in the citizen's own language. It reads the key details back for confirmation, and it produces a print-ready
A4 PDF written entirely in one language, for the petition writer to review and approve.

Built for the **Wispr x Scaler Hackathon** (theme: voice-first products for India).

> **Prepares documents only. It does not give legal advice.** This is a hackathon prototype: the Hindi and Kannada
> legal wording still needs review by a native-speaking advocate. **Use made-up details only on the public demo.**

```
Citizen:  "ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ. ನಾನು ದೂರು ಸಲ್ಲಿಸಬೇಕು."
          (The street light in our village is not working. I need to file a complaint.)
Co-pilot: "ನಿಮ್ಮ ದೂರನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪೂರ್ಣ ಹೆಸರನ್ನು ತಿಳಿಸಿ."
          (I will help you prepare your complaint. Please tell me your full name.)
          → Kannada detected, complaint detected, the problem is already captured, so it asks for the name next.
```

---

## Contents

1. [Live demo](#live-demo)
2. [The problem and who it is for](#the-problem-and-who-it-is-for)
3. [Features](#features)
4. [How it works: the flow](#how-it-works-the-flow)
5. [Quick start](#quick-start)
6. [Configuration](#configuration)
7. [Local mode vs AI mode](#local-mode-vs-ai-mode)
8. [Languages and voice](#languages-and-voice)
9. [Safety rules](#safety-rules)
10. [When things go wrong](#when-things-go-wrong)
11. [Architecture](#architecture)
12. [API reference](#api-reference)
13. [Deployment](#deployment)
14. [Installable app (PWA)](#installable-app-pwa)
15. [Privacy and security](#privacy-and-security)
16. [Testing](#testing)
17. [Project structure](#project-structure)
18. [Known limitations](#known-limitations)
19. [Future roadmap](#future-roadmap)
20. [More documentation](#more-documentation)

---

## Live demo

| | |
|---|---|
| **App** | **https://project-petition-co-pilot.vercel.app** |
| **API** | https://project-petition-co-pilot.onrender.com ([health check](https://project-petition-co-pilot.onrender.com/api/health)) |
| **Pitch deck** | [**Download the PDF**](https://github.com/prasannasabhahit24/Project-Petition-Co-Pilot/raw/main/docs/Petition-Co-Pilot_Pitch-Deck_Wispr-x-Scaler-Hackathon.pdf) (14 slides) · [view on GitHub](docs/Petition-Co-Pilot_Pitch-Deck_Wispr-x-Scaler-Hackathon.pdf) |

* Open the app in **Chrome or Edge** on a PC or an Android phone, allow the microphone, and start speaking.
  **No sign-up, no login and no access code.**
* No microphone? Type the story, or press **Try a sample story**.
* The backend runs on Render's **free plan**. It sleeps after about 15 minutes without use, so **the first request
  after a pause can take about a minute** while it wakes up.
* The demo runs in **local mode** (no AI key) with the small `tiny` voice-language model.
* **Saved petitions on the demo are private to each browser, and temporary.** Each browser sees only its own history
  (see [Session isolation](#session-isolation)), and it is erased whenever the server restarts, sleeps or is
  redeployed.

---

## The problem and who it is for

Across India, people who need an affidavit, a declaration or an application to a government office often go to a
**petition writer**: a person outside the Tahsildar's office, the Sub-Registrar's office or the court who drafts
documents for them. Citizens explain their situation by talking, often in Kannada or Hindi, sometimes mixing in
English. The writer has to listen, ask the right questions, get names and numbers exactly right, and produce a formal
document in one language, quickly and many times a day.

Petition Co-Pilot sits between the two:

* **The citizen** just talks, in their own language, and confirms what was understood.
* **The petition writer** gets the details already collected, checked and translated, reviews the wording, approves
  it and prints.

---

## Features

**Voice first**
* The citizen speaks freely: the spoken language and the document needed are detected automatically.
* Code-mixed speech ("ನನ್ನ Aadhaar card ನಲ್ಲಿ …", Hinglish) is understood by its main language.
* If the citizen switches language, the conversation follows them.
* Typing always works as an alternative, and the transcript is always editable.

**Three documents**

| Document | Use |
|---|---|
| **Name-mismatch affidavit** | One person, two spellings of their name on two documents |
| **Address declaration** | Declaring one's current address |
| **Government application / complaint** | A request or complaint to an office (for example a broken street light) |

Offices: Tahsildar, Sub-Registrar, Hon'ble Court, or any other office typed in.

**Smart follow-up questions**
* Only required details that are still missing are asked, one at a time, in a fixed order, in the citizen's language.
* Names, ages and phone numbers are understood in all three languages: digits, Devanagari or Kannada digits, and
  number words ("nine eight double four …", "नौ आठ …", "ಒಂಬತ್ತು ಎಂಟು …").
* An answer that does not give what was asked is asked again, never guessed. "Skip" works in every language.

**Read-back and confirmation**
* The key details are read back: numbers digit by digit, uncertain names spelled out.
* The citizen says yes, no, or what to change ("change the address to …"); only the changed details are read again.

**One document, one language**
* Every value is translated into the document language, including the place and the office.
* Anything still in another language is flagged on the review screen and **blocks the PDF** until it is fixed or
  explicitly accepted.

**Print-ready PDF**
* A4 PDF with correct Kannada and Devanagari text shaping (WeasyPrint with Noto fonts).
* A content-derived document ID in the footer.
* Generated only after the citizen confirmed and the petition writer approved.

**Saved petitions**
* Every case is saved automatically as it changes, with its status: *Draft*, *Confirmed by citizen* or
  *Approved, PDF made*.
* Drafts can be reopened and continued where they stopped; finished documents can be reopened and re-approved.
* **Private to each browser:** another browser or device never sees, opens or deletes them
  ([Session isolation](#session-isolation)).

**Works anywhere**
* **No API key needed:** the whole flow works in local mode. An OpenAI key optionally improves extraction and
  translation.
* **Installable app (PWA)** on Android and desktop Chrome / Edge.
* Voice output is off by default; **🔊 Read aloud** speaks any question or read-back on request.

---

## How it works: the flow

1. **Setup.** The spoken language, document type and document language are automatic by default. The petition
   writer can fix any of them, and picks the office and the place. The citizen's consent is shown in their language
   and must be ticked.
2. **Speak.** The citizen tells their story by microphone, typing, or a sample. The co-pilot detects the language
   and the document. If the document is unclear, it asks "Which document do you need?" with buttons; the answer can
   be spoken or clicked. Fields appear on the right, marked *To confirm*, *Check* or *Missing*.
3. **Follow-up questions.** Only missing required fields are asked, one at a time (at most `MAX_FOLLOWUPS` per
   round). The first question opens with a line such as "I can help you prepare the complaint."; later questions
   acknowledge the previous answer.
4. **Read-back.** The important details are shown (and read aloud on request). The citizen confirms or corrects them
   by voice, in any of the three languages.
5. **Review.** Every value is translated into the document language. The petition writer sees a live preview, can
   edit any field or switch the document language, ticks the approval box and generates the PDF.
6. **Saved petitions.** The setup screen lists the cases saved from this browser. **Open** continues it; **Delete**
   (click twice) removes it for good.

---

## Quick start

### Option 1: Docker (recommended)

```bash
git clone https://github.com/prasannasabhahit24/Project-Petition-Co-Pilot.git
cd Project-Petition-Co-Pilot
docker compose up --build
```

Open **http://localhost:3000** in **Chrome or Edge**. `localhost` counts as a secure origin, so the microphone works.

**No `.env` file and no API key are needed.** The app runs in local mode and never contacts OpenAI.

### Option 2: Without Docker (development)

Requirements: **Python 3.13** and **Node.js 22**.

```bash
# Backend, port 8000
cd backend
pip install -r requirements.txt
pip install -r requirements-voice.txt   # optional: spoken-language detection (downloads a ~140 MB model once)
uvicorn app.main:app --reload --port 8000

# Frontend, port 5173 (proxies /api to port 8000)
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**.

**On Windows:** double-click `run_backend.bat`, then `run_frontend.bat`, in the project folder. The first run creates
`backend\venv` and installs everything by itself.

**PDFs on Windows:** WeasyPrint needs the Pango/GTK libraries, which are usually missing on Windows. Without them,
**Generate PDF** still checks every approval gate and then offers **Print / Save as PDF** from the browser, which
prints the same A4 document. Everything else works natively. Docker includes the libraries.

---

## Configuration

Everything is optional. To change a setting, copy the template and edit it:

```bash
cp .env.example .env      # .env is git-ignored: never commit it
docker compose up --build
```

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | empty | Enables AI extraction and translation. Empty = local mode: no OpenAI request is ever made. |
| `USE_OPENAI` | `1` | `0` forces local mode even if a key is set. |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model for extraction, classification and wording. |
| `OPENAI_FALLBACK_MODELS` | `gpt-6-luna,gpt-5.4-mini` | Tried in order if the main model is unknown or retired. |
| `LLM_TIMEOUT_SECONDS` | `25` | Timeout per AI request. |
| `MAX_FOLLOWUPS` | `10` | Maximum follow-up questions per round. |
| `PDF_FOOTER_NOTE` | `1` | `0` removes the "Prepared with AI assistance" line from the PDF footer. |
| `VOICE_LID` | `1` | Spoken-language detection from the audio. `0` = off. Also a Docker build argument (`VOICE_LID=0 docker compose up --build` builds a smaller image). |
| `VOICE_LID_MODEL` | `base` | `tiny` (75 MB, fastest), `base` (140 MB) or `small` (460 MB, much slower on CPU). |
| `VOICE_LID_THREADS` | automatic | CPU threads for the voice model. Use `1` on small hosts such as Render. |
| `VOICE_LID_THRESHOLDS` | `en=0.75,hi=0.9,kn=0.85` | Confidence needed to switch the conversation to that language. |
| `PETITION_DB` | `backend/data/petitions.db` (Docker: `/srv/data/petitions.db`) | SQLite file for saved petitions. Empty = saving and history off. |
| `HISTORY_TEMPORARY` | `0` | `1` on hosts without a persistent disk: the history says its petitions are temporary. |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Sites allowed to call the API directly (comma-separated). |
| `FRONTEND_PORT` | `3000` | Docker: the port the app is published on. |
| `VITE_API_BASE` | `/api` | **Frontend, build time.** Backend address when the frontend is hosted separately, e.g. `https://<service>.onrender.com/api`. Never put a secret in a `VITE_` variable. |

Check the AI key and model: `curl "http://localhost:3000/api/health?deep=true"`.

---

## Local mode vs AI mode

| | Local mode (no key) | AI mode (`OPENAI_API_KEY` set) |
|---|---|---|
| Flow, UI, follow-ups, read-back, validation, PDF | Works | Works |
| Language and document detection | Keyword and script rules | Same rules; the model decides only when they cannot |
| "Try a sample story" | Fills fields from built-in samples | Runs through the real model |
| Free speech | Picks out simple details (name, age, phone, address, since when, the problem in the citizen's words); the rest is asked as questions | The model extracts every field |
| Translation into the document language | Built-in translator (common phrases, document names, address words, known places, dates, Kannada ↔ Hindi script for names). Anything else is **flagged, never guessed** | Every value translated by the model, retried once if still mixed |

If the AI service is down, the key is rejected, credits run out or the model is retired, the app tries the
fallback models, then falls back to local logic with a notice. Nothing is lost.

---

## Languages and voice

### Spoken language

* Detected from every utterance (`backend/app/detect.py`): the script (Kannada, Devanagari, Latin), romanised Hindi
  and Kannada word lists ("mera naam … hai", "nanna hesaru …") and English function words.
* **Switching mid-conversation:** the next question comes in the new language. Short answers (a name, a number, a
  bare address) never trigger a switch.
* **Language selector (optional):** a picked language is where the microphone *starts*, not a lock. A clearly
  different language is still followed.

### Why the audio itself is checked

The browser's speech recognition (Web Speech API) **cannot detect the spoken language**. It transcribes in whatever
language it is set to, and speech in another language comes back as *confident* wrong text. Measured in Chrome with
the same Kannada sentence: an `en-IN` recogniser returned "Nanhe Saro Ravi Kumar" with confidence 0.89, and only
`kn-IN` returned the right Kannada.

So every utterance is checked locally, with no key:

1. While the browser transcribes, the same audio is recorded in memory.
2. `POST /api/voice/language` runs a small **local Whisper model** (`faster-whisper`, CPU, int8, no PyTorch, no
   network after the one-time download) that only identifies the language among English, Hindi and Kannada
   (`backend/app/voice.py`).
3. The transcript is checked too, for tell-tale signs of the wrong recogniser (romanised Hindi from `en-IN`,
   English written in Devanagari or Kannada script).
4. If another language was spoken, the conversation switches and **the same recording is transcribed again** in
   that language (Chrome / Edge 135+), so the citizen does not have to repeat.
5. If the language is unclear, nothing is used: the co-pilot asks the citizen to repeat or to choose on screen.
   **Kannada or Hindi is never silently treated as English.**

### Document language

* Set once: by the writer, by an explicit request ("write it in Hindi", "ಕನ್ನಡದಲ್ಲಿ ಬರೆಯಿರಿ"), or from the first
  detected language. After that it **never changes by itself**; if the citizen switches language, the co-pilot asks
  whether the document should switch too.
* **One document, one language:** template wording (title, recipient, oath, closing, labels) is fixed, reviewed text
  per language (`backend/app/render.py`). Each captured value is checked and translated on its own
  (`backend/app/doclang.py`). Only proper nouns in that language's script, digits and identifiers such as PAN or PIN
  pass through unchanged.

### Microphone behaviour

* Starting a case switches the microphone on; the citizen just talks. It stops after a short pause and fills the
  fields.
* **Nothing is lost** when recognition stops or fails: what was heard stays in the text box and in the local draft.
* **Errors are explained in plain words:** blocked microphone, no microphone, no internet (Chrome and Edge use an
  online speech service) or an unsupported language. Typing takes over.
* **Voice output is off by default.** Nothing is spoken unless someone presses **🔊 Read aloud**.

---

## Safety rules

These are enforced in code, not left to the AI:

* **The AI never writes questions or legal wording.** Questions, acknowledgements and prompts are fixed, reviewed
  strings in all three languages (`backend/app/docs.py`); legal wording is fixed too (`backend/app/render.py`).
* **Nothing is invented:** a detail that was not stated is asked, never guessed. "Skip" is never written into a
  field.
* **Numbers are protected:** when the AI rewords text it may not change any digit; otherwise the original is kept.
  Phones, ages and PIN codes are validated in code (`backend/app/validate.py`).
* **The writer's edits win:** a value edited by the petition writer is never overwritten by the AI.
* **The PDF is gated.** `POST /api/pdf` returns **409** unless the citizen confirmed the read-back, the writer
  approved, every required field is present and confirmed, and the document is in a single language (or the writer
  accepted the flagged values).

---

## When things go wrong

| Situation | What happens |
|---|---|
| Nothing heard, or low speech confidence | "Please repeat that part." After two failed tries, a typing box appears pre-filled with what was heard |
| Accent or dialect errors | The transcript is editable; uncertain values are marked *Unsure* and spelled out at read-back |
| Code-mixed speech | Accepted and detected by its main language; values are translated at review |
| Document type unclear | The citizen is asked which document they need (voice or buttons) |
| Citizen switches language | Detected from the voice and the transcript; the same words are re-transcribed and the conversation follows |
| Spoken language unclear | Nothing is filled in; the citizen is asked to say it again or choose the language on screen |
| A value cannot be translated (local mode) | Kept as captured, marked on the review screen; the PDF is blocked until it is rewritten or accepted |
| Misheard numbers | Native digits converted, values validated in code, numbers read back digit by digit |
| Contradiction (e.g. identical names in a name-mismatch affidavit) | Flagged with an explanation |
| AI service down / key rejected / model retired | Fallback models, then local logic, with a notice. Nothing is lost |
| No microphone or unsupported browser | A banner explains; typing and sample stories still work |
| Server unreachable | A clear message ("Cannot reach the Petition Co-Pilot server … Nothing entered is lost") with a retry |

---

## Architecture

```
Browser: React 18 + Vite (served by nginx in Docker, by Vercel online)
  │  Web Speech API: speech-to-text, and text-to-speech on request (provided by the browser)
  │  MediaRecorder: each utterance kept in memory for the language check and re-transcription
  │  localStorage: the case in progress (a refresh loses nothing)
  │
  │  /api/*   (nginx proxy in Docker; direct HTTPS call to Render online)
  ▼
FastAPI backend (Python 3.13)
  ├─ detect.py     spoken language, document type, requested document language (rules; AI only as tie-breaker)
  ├─ voice.py      local Whisper language identification (optional)
  ├─ service.py    merge fields, next follow-up question, read-back, local extraction
  ├─ llm.py        OpenAI extraction, classification and wording (optional)
  ├─ doclang.py    one-language check and built-in translator
  ├─ validate.py   phones, ages, PIN codes, relations (code, not the AI)
  ├─ render.py     legal wording per language → HTML preview and A4 PDF (WeasyPrint + Noto fonts)
  └─ store.py      saved petitions (SQLite)
```

**Tech stack:** React 18, Vite 5, FastAPI, Pydantic 2, WeasyPrint, Jinja2, faster-whisper (optional), OpenAI SDK
(optional), SQLite, nginx, Docker.

| External dependency | Used for | Notes |
|---|---|---|
| Browser Web Speech API (Chrome / Edge) | Speech recognition and optional read-aloud | Chrome sends the audio to Google's speech service |
| faster-whisper (local, optional) | Which language was spoken | Runs on the backend's CPU; audio is decoded in memory and discarded |
| OpenAI API (optional) | Extraction, translation, classification tie-breaks | Text only; model configurable |
| WeasyPrint + Noto fonts | PDF with correct Indic text shaping | Runs inside the backend |

---

## API reference

All endpoints are under `/api`. Interactive documentation is served by the backend at `/docs`.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Health check (`?deep=true` also tests the AI key and model) |
| GET | `/api/config` | Languages, document types, offices, fields and messages for the app |
| POST | `/api/detect` | Detect spoken language, document type and requested document language |
| POST | `/api/voice/language` | Identify the spoken language from a recorded utterance |
| POST | `/api/extract` | Extract fields from what the citizen said |
| POST | `/api/refresh` | Validate fields and get the next follow-up question |
| POST | `/api/readback` | Build the read-back summary |
| POST | `/api/finalize` | Translate every value into the document language and check it |
| POST | `/api/preview` | HTML preview plus any language issues |
| POST | `/api/pdf` | Generate the A4 PDF (gated: returns 409 until every check passes) |
| GET / POST | `/api/petitions` | List this session's saved petitions / save a new one |
| GET / PUT / DELETE | `/api/petitions/{id}` | Open / update / delete one of this session's saved petitions |

Every `/api/petitions` call needs the `X-Petition-Session` header (see [Session isolation](#session-isolation)):
without a valid one the answer is `401 NO_SESSION`, and another session's petition answers `404 NOT_FOUND`, exactly
like one that does not exist.

---

## Deployment

### Vercel (frontend) + Render (backend), as used for the live demo

* **Frontend on Vercel:** root directory `frontend` (settings in `frontend/vercel.json`: routing, security headers,
  PWA cache rules). Environment variable `VITE_API_BASE` = `https://<render-service>.onrender.com/api`. It is read at
  build time, so redeploy after changing it.
* **Backend on Render (Docker):** root directory `backend`, Dockerfile `./Dockerfile`, health check path
  `/api/health`. Environment variables:
  * `CORS_ORIGINS`: the exact Vercel URL, e.g. `https://project-petition-co-pilot.vercel.app`
  * `VOICE_LID_THREADS=1`
  * `HISTORY_TEMPORARY=1` (free plan)
  * optional: `VOICE_LID_MODEL=tiny`, `OPENAI_API_KEY`
  * do not set `PORT` (Render sets it)
* **Free plan vs paid:** the free plan has no persistent disk, so saved petitions are lost on every restart or
  redeploy, and the service sleeps when idle. `render.yaml` is a Blueprint for the paid Starter plan with a 1 GB
  disk, which keeps them.
* Pushing to `main` redeploys both (if auto-deploy is on).

Full guide, checks, rollback and logs: **[docs/DEPLOYMENT_AND_PROJECT_REPORT.md](docs/DEPLOYMENT_AND_PROJECT_REPORT.md)**.

### One Linux server

**[DEPLOY.md](DEPLOY.md):** one server with Docker. `docker-compose.prod.yml` adds Caddy in front for automatic HTTPS
and one password for the whole site. Saved petitions stay in the `petitions` Docker volume across redeploys.
Includes a checklist, updates and backups.

### Hosting notes

* The microphone and app installation need **HTTPS** (or `localhost`).
* In Docker, only the web container is published; nginx serves the app and proxies `/api`, so the backend port is
  not exposed.
* Avoid `CORS_ORIGINS=*`.

---

## Installable app (PWA)

The website is also an installable app: the same site, no separate Android project.

* **Android Chrome:** the **⬇ Install app** button in the header (or Chrome menu ⋮ → *Install app*).
* **Desktop Chrome / Edge:** the install icon in the address bar.
* Only the app's own files are cached on the device. Everything under `/api/` (petitions, recordings, PDFs) bypasses
  the service worker and is sent with `Cache-Control: no-store`.
* The app needs a connection to work; offline it opens and says it cannot reach the server.
* Updates arrive automatically (network-first); an open app shows a *Reload* banner when a new version is ready.

---

## Privacy and security

* **Audio is never stored.** Each utterance is sent once for the language check, decoded in memory and discarded.
* **Saved petitions are isolated per browser session**, enforced by the server (details below). There are still no
  user accounts: for real data, add a login as well (for example the Caddy password in `DEPLOY.md`), or set
  `PETITION_DB=` to switch saving off.
* API responses are never cached (`Cache-Control: no-store`), and CORS allows only the configured site.
* The backend runs as an unprivileged user; nginx and Vercel send security headers (CSP, `nosniff`, frame and
  permissions policies).
* Secrets (`OPENAI_API_KEY`) live only in the hosting dashboard or a git-ignored `.env`, never in the repository or
  the frontend.
* With an OpenAI key, the citizen's words (text only, never audio) are sent to OpenAI. Without a key, nothing leaves
  your server except the browser's own speech recognition.

### Session isolation

There is no login, so saved petitions belong to a **browser session** instead of a user:

1. The first time the app runs, the browser creates a **random 256-bit secret** (`crypto.getRandomValues`) and keeps it
   in `localStorage` (`petition-copilot-session`). In a private window where storage is blocked, it lasts for that page.
2. Every API request sends it in the **`X-Petition-Session`** header. A header is used, not a cookie, because the
   Vercel frontend and the Render backend are different sites and browsers block cross-site cookies.
3. The server stores only the **SHA-256 hash** of the secret as each petition's owner, never the secret itself.
4. **Every** list, open, save, update and delete is limited to the caller's own petitions, in the SQL query itself.
   Another session's petition gets the same `404` as one that never existed, so nothing reveals that it exists.
   Saving to another session's id is refused, never taken over. Missing, short or guessable values (such as a device
   id) get `401 NO_SESSION`.
5. **Resume draft** uses the same rules: the local draft is in this browser only, and its saved petition id is
   checked by the server like any other. If the id is not this session's, the app saves to a new petition.
6. Petition responses are `Cache-Control: no-store` and `Vary: X-Petition-Session`; the service worker never caches
   `/api/`.
7. Petitions saved before sessions existed have no owner. They are **deleted** when the server starts, and the log
   says how many.

**What this is not:** it is not authentication. The secret is a bearer token: anyone using **the same browser
profile** (for example a shared office computer) is the same session and sees the same history and draft, and
anyone who copies the secret can act as that session. Clearing the site's data loses the history for good; there is
no recovery. Real per-person separation needs user accounts.

---

## Testing

```bash
# Backend
cd backend && pytest -q                        # or: docker compose run --rm backend python -m pytest -q

# Frontend
cd frontend && npm test && npm run build
```

Last run (30 Nov 2026, Windows, outside Docker): **backend 235 passed, 13 skipped**, **frontend 46 passed**, build OK.
The skipped tests are PDF-rendering tests (need WeasyPrint's system libraries, present in Docker) and voice-model
tests (need `requirements-voice.txt`). The tests never call OpenAI.

**CI:** `.github/workflows/ci.yml` runs the backend tests, the frontend tests and build, and checks that the Docker
setup builds, on every push and pull request. No API key or secret is needed.

| Test file | Covers |
|---|---|
| `test_api.py` | Follow-up order and limits, validation, read-back, the approval gate, PDFs for 3 documents × 3 languages, the OpenAI path with a fake client |
| `test_language.py` | Language and document detection, romanised and code-mixed speech, full conversations in en / hi / kn, skip, language switching |
| `test_doclang.py` | One-language documents, the `MIXED_LANGUAGE` PDF gate, name transliteration, AI retries and fallback |
| `test_voice.py` | Spoken-language decision rules (with measured Chrome output) and `/api/voice/language` |
| `test_personal_details.py` | Names and phone numbers from speech in all three languages |
| `test_petitions.py` | Saved petitions: create, update, list, delete, persistence, saving switched off |
| `test_access.py` | The open API without an access code, CORS for the allowed site only, no caching |
| `test_isolation.py` | Two sessions: neither can list, open, overwrite, delete or resume the other's petitions; the session is required; only its hash is stored; ownerless petitions are deleted |
| `frontend/tests/speech.test.mjs` | The voice layer: recognition, cancel, restarts, errors, yes / no in three languages |
| `frontend/tests/mic.test.mjs` | Microphone permission states and clean-up |
| `frontend/tests/pwa.test.mjs` | Install button, service-worker rules, manifest and icons |
| `frontend/tests/api.test.mjs` | Clear messages when the server or connection is down, timeouts |
| `frontend/tests/session.test.mjs` | The session secret: random, sent with every request, different per browser, kept across reloads |

---

## Project structure

```
Project-Petition-Co-Pilot/
├── backend/
│   ├── app/
│   │   ├── main.py            API endpoints and gates
│   │   ├── config.py          settings from environment variables
│   │   ├── service.py         case logic: fields, follow-up questions, read-back, local extraction
│   │   ├── detect.py          spoken language, document type, skip words
│   │   ├── voice.py           local spoken-language check (faster-whisper)
│   │   ├── llm.py             OpenAI calls (optional)
│   │   ├── doclang.py         one-language check and built-in translator
│   │   ├── docs.py            documents, fields, questions and messages in en / hi / kn
│   │   ├── render.py          legal wording per language, HTML and PDF
│   │   ├── validate.py        numbers, phones, ages, PIN codes, relations
│   │   ├── store.py           saved petitions (SQLite)
│   │   ├── models.py          API request / response models
│   │   └── samples.py         sample stories
│   ├── tests/                 pytest suite
│   ├── Dockerfile, docker-entrypoint.sh
│   └── requirements.txt, requirements-voice.txt
├── frontend/
│   ├── src/                   App.jsx (flow), api.js, speech.js, mic.js, install.js, components.jsx, styles.css
│   ├── public/                manifest.webmanifest, sw.js (service worker), icons/
│   ├── tests/                 Node test runner tests
│   ├── vercel.json            Vercel settings
│   └── Dockerfile, nginx.conf
├── docs/                      deployment report, architecture PDF, demo video script
├── deploy/Caddyfile           HTTPS + password for one-server hosting
├── docker-compose.yml         local start
├── docker-compose.prod.yml    one-server production start
├── render.yaml                Render Blueprint (paid plan with disk)
├── .env.example               every setting with its default
├── run_backend.bat, run_frontend.bat   Windows shortcuts
└── DEPLOY.md
```

---

## Known limitations

* The Hindi and Kannada legal wording, questions and translation tables are a first draft and must be reviewed by a
  native-speaking petition writer or advocate before real use.
* **Local mode cannot translate arbitrary sentences:** text outside its tables is flagged for the writer. Names
  typed in Latin letters are not converted into Hindi or Kannada script without an AI key.
* Spoken-language detection was tuned on synthetic speech, not yet on real citizens' voices or real microphones.
  Indian-accented English is the weakest case; replies shorter than about a second are not judged by the audio
  check; noisy rooms lead to more "please repeat".
* Speech recognition is the browser's: Chrome and Edge only, online only (Firefox has none). Re-transcribing a
  recording needs Chrome / Edge 135+.
* A spoken reply ends at the first pause, so a long answer with a pause may be cut short.
* **No user accounts:** saved petitions are isolated per browser, not per person. Everyone using the same browser
  profile shares one history, and clearing the site's data loses it.
* On the free Render plan, saved petitions are temporary and the first request after a pause is slow.
* The AI path is tested with a fake client; check it live with `/api/health?deep=true` and your own key.
* Only Kannada, Hindi and English, and three document types.
* The app prepares documents; it does not give legal advice.

---

## Future roadmap

**Trust and safety (before real citizen data)**
* Proper accounts with roles (petition writer, supervisor, admin): each writer sees only their own petitions, with
  an audit log of who opened, changed or deleted one.
* A data-retention policy (automatic deletion after a set time), encrypted backups and a tested restore.
* Legal review of all Hindi and Kannada wording by native-speaking advocates.
* A security review, rate limiting (especially on AI calls), and a CSP narrowed to the exact backend.

**Languages and voice**
* More Indian languages: Tamil, Telugu, Marathi, Bengali and Malayalam first.
* Indian speech services as optional providers (for example Bhashini, Sarvam or Gnani), each switched on by its own
  key, with the browser and typing kept as the clearly labelled fallback.
* A reviewed set of real recordings (real voices, dialects, accented English, noisy rooms) to tune and test the
  language check.
* Server-side speech recognition, so the app works beyond Chrome and Edge and on weak connections.
* Natural Indian voices for read-back, for citizens who cannot read the screen.

**Documents and workflow**
* More documents: RTI applications, income / caste / residence certificates, police complaints, pension and
  ration-card applications, land-record corrections.
* Office-specific templates per district and department, with the right office suggested from the address.
* OCR of Aadhaar, ration cards and old certificates to pre-fill details, with consent.
* E-signature, QR verification of the document ID, and submission to government portals where allowed.
* WhatsApp, SMS or Telegram updates that send the finished PDF and application status to the citizen.

**Offline and scale**
* Offline-first drafts stored in the browser (IndexedDB) and uploaded when the connection returns, without
  duplicates.
* A managed database (PostgreSQL) and an always-on backend, so history survives redeploys.
* A dashboard for NGOs and Common Service Centre operators: petitions per day, languages and document types, CSV
  export and print.
* Search the history by voice or text ("show Ravi's affidavit from last week").
* Uptime monitoring and automated end-to-end tests against a staging deployment.

---

## More documentation

* **[Pitch deck (PDF, download)](https://github.com/prasannasabhahit24/Project-Petition-Co-Pilot/raw/main/docs/Petition-Co-Pilot_Pitch-Deck_Wispr-x-Scaler-Hackathon.pdf):** the 14-slide Wispr x Scaler Hackathon deck: problem,
  solution, flow, safety, architecture, status, roadmap and team. [View it on GitHub](docs/Petition-Co-Pilot_Pitch-Deck_Wispr-x-Scaler-Hackathon.pdf).
* **[docs/DEPLOYMENT_AND_PROJECT_REPORT.md](docs/DEPLOYMENT_AND_PROJECT_REPORT.md):** Vercel + Render deployment,
  environment variables, security, rollback, logs.
* **[DEPLOY.md](DEPLOY.md):** one-server deployment with HTTPS and a password.
* **[docs/VIDEO_SCRIPT_AND_CHECKLIST.md](docs/VIDEO_SCRIPT_AND_CHECKLIST.md):** demo video script and checklist.
* **[docs/Petition_Copilot_Target_Architecture.pdf](docs/Petition_Copilot_Target_Architecture.pdf):** target
  architecture.
* **`.env.example`:** every setting with its default.
