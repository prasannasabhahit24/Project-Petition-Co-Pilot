# Petition Co-Pilot

**A voice-first co-pilot for petition writers.** A citizen explains their problem out loud in Kannada, Hindi or English. The co-pilot works out which language they speak and which document they need. It replies in their language and asks only for what is missing, one question at a time. Then it reads the key details back for confirmation and produces a print-ready PDF, written entirely in one language, for the petition writer to review and approve.

Built for the Wispr x Scaler Hackathon (theme: voice-first products for India).

> **Prepares documents only. It does not give legal advice.** Hackathon prototype: the Hindi and Kannada legal
> wording still needs review by a native-speaking advocate. **Use made-up details only on the public demo.**

## Live demo

* **App (frontend, Vercel):** https://project-petition-co-pilot.vercel.app. Open it in **Chrome or Edge**, allow the microphone and start speaking. **No login and no access code.**
* **API (backend, Render):** https://project-petition-co-pilot.onrender.com. Health check: [`/api/health`](https://project-petition-co-pilot.onrender.com/api/health).
* The backend runs on Render's **free** plan. After about 15 minutes without use it sleeps, so the **first request can take about a minute** while it wakes up.
* The demo runs in **local mode** (no OpenAI key) with the small `tiny` voice-language model.
* **Saved petitions on the demo are temporary and public:** anyone who opens the site sees the same history, and it is erased whenever the server restarts, sleeps or is redeployed.

## What works

* **Speak, don't fill forms.** The citizen tells the story by voice in Kannada, Hindi or English (or types it). The spoken language and the document needed are worked out automatically.
* **Three documents:** name-mismatch affidavit, address declaration, and government application / complaint.
* **Only what is missing is asked**, one question at a time, in the citizen's language. Names, ages and phone numbers are understood in all three languages, including number words.
* **Read-back and confirmation:** numbers digit by digit, uncertain names spelled out, corrections by voice. Nothing becomes a document until the citizen confirms and the petition writer approves.
* **One document, one language:** every value is translated into the document language. Mixed-language text is flagged and blocks the PDF.
* **Print-ready A4 PDF** with correct Kannada and Devanagari shaping and a document ID.
* **Saved petitions** (draft, confirmed, approved) that can be reopened and continued.
* **Installable app (PWA)** on Android and desktop Chrome / Edge.
* **Works with no API key** (local mode); an OpenAI key optionally improves extraction and translation.

## Optional services

Each one switches on only when it is configured. Without any of them the app still runs end to end.

| Service | What it adds | Without it |
|---|---|---|
| OpenAI (`OPENAI_API_KEY`) | Extraction of fields from free speech, full translation into the document language, tie-breaking classification | Built-in rules and translator; untranslatable text is flagged, never guessed |
| Local voice-language check (`requirements-voice.txt`, `VOICE_LID`) | Detects which language was actually spoken from the audio and re-transcribes in that language | Transcript checks and the language selector only |
| WeasyPrint (in the Docker image) | Server-side PDF | **Print / Save as PDF** from the browser, same A4 document |
| Persistent disk (`PETITION_DB` on a disk) | Saved petitions survive restarts and redeploys | History is temporary (`HISTORY_TEMPORARY=1`) or off (`PETITION_DB=`) |

```
Citizen: "ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ. ನಾನು ದೂರು ಸಲ್ಲಿಸಬೇಕು."
Co-pilot: "ನಿಮ್ಮ ದೂರನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪೂರ್ಣ ಹೆಸರನ್ನು ತಿಳಿಸಿ."
          (Kannada detected, complaint detected, problem already captured, so it asks for the name next)
```

## Run it

```bash
git clone https://github.com/prasannasabhahit24/Project-Petition-Co-Pilot.git
cd Project-Petition-Co-Pilot
docker compose up --build
```

Open **http://localhost:3000** in **Chrome or Edge**. These browsers are needed for speech recognition; `localhost` counts as a secure origin, so the microphone works.

That is all: **no `.env` file and no API key are needed.** With no configuration the app runs in **local mode** (see "Demo mode vs live mode" below) and never contacts OpenAI. `GET /api/health` reports `"openai_key": "not set (local mode, no API key needed)"`.

Optional: to change a setting or switch on AI extraction and translation, copy the template and edit it. Every variable is listed in `.env.example` with a safe default:

```bash
cp .env.example .env      # optional; e.g. FRONTEND_PORT=8080, or OPENAI_API_KEY=<your key>
docker compose up --build
```

`.env` is git-ignored. Never commit it.

### Hosting it publicly

* Only the web container is published (`FRONTEND_PORT`, default 3000). nginx serves the app and proxies `/api` to the backend container, so the browser talks to a single origin; the backend port is not exposed.
* Put it behind **HTTPS** (a TLS-terminating reverse proxy or your platform's HTTPS). Browsers allow the microphone only on `https://` or `localhost`.
* The backend runs as an unprivileged user; nginx sends security headers (CSP, `nosniff`, frame and permissions policies) and limits request size.
* `CORS_ORIGINS` only matters if another site calls the API directly; the app itself does not need it. Avoid `*`.
* **Saved petitions are stored on the server** (SQLite, the `petitions` volume) and the history has **no login**: anyone who can open the site can list, open and delete them. On a public host, either set `PETITION_DB=` (empty: saving and history off, cases then live only in the browser's local draft) or put the whole site behind authentication (for example your reverse proxy's basic auth or SSO).
* Audio is never stored: each microphone utterance is sent to the backend once for the language check, decoded in memory and discarded.

### Deploying online

**Vercel (frontend) + Render (backend)**, as used for the live demo. Full guide:
**[docs/DEPLOYMENT_AND_PROJECT_REPORT.md](docs/DEPLOYMENT_AND_PROJECT_REPORT.md)**.

* **Frontend (Vercel):** root directory `frontend`, configured by `frontend/vercel.json`. Set `VITE_API_BASE` to `https://<render-service>.onrender.com/api`; it is a build-time value, so redeploy after changing it.
* **Backend (Render, Docker):** root directory `backend`, health check `/api/health`. Set:
  * `CORS_ORIGINS`: the exact Vercel URL.
  * `VOICE_LID_THREADS=1`.
  * `HISTORY_TEMPORARY=1` on the free plan.
  * Optionally `VOICE_LID_MODEL=tiny` and `OPENAI_API_KEY`.
* **No access code:** the API is open, so anyone with the link can use the app and see the saved petitions.
* **Free plan vs paid:** Render's free plan has no persistent disk, so saved petitions are lost on restart or redeploy. `render.yaml` is a Blueprint for the paid Starter plan with a 1 GB disk, which keeps them.

**Alternative, one server:** [DEPLOY.md](DEPLOY.md): one Linux server with Docker, `docker-compose.prod.yml` adds Caddy in front (automatic HTTPS
certificate, one password for the whole site because the saved petitions have no login of their own). The database
stays in the `petitions` Docker volume across redeploys. Step-by-step instructions, checklist, updates and backups.

### Installing it as an app (Android, PWA)

The website is also an installable app (a Progressive Web App): the same site, no separate Android project. On Android Chrome the **⬇ Install app** button in the header shows Chrome's own install prompt; where the browser does not offer one it shows short instructions instead (Chrome menu ⋮ → *Install app* / *Add to Home screen*). Inside the installed app the button is hidden.

* **HTTPS is required.** Browsers offer installation (and the microphone) only on `https://` or `localhost`. Serve the site from your own domain with a valid certificate (a TLS-terminating reverse proxy such as Caddy, Traefik or nginx with Let's Encrypt, or your hosting platform's HTTPS) in front of the frontend container. Opened over plain `http://` on another device, the install button explains why it cannot install.
* Serve the app at the **root of its domain** (`https://your-domain/`): the manifest's `start_url` and `scope` are `/`, and the service worker is `/sw.js`.
* The proxy must pass `/sw.js` and `/manifest.webmanifest` through unchanged; `frontend/nginx.conf` already serves them with `Cache-Control: no-cache` so installed apps pick up new versions, and the CSP already allows the same-origin worker and manifest.
* **What is cached on the device:** only the app's own files (page, JS, CSS, icons, manifest). Everything under `/api/` (petitions, transcripts, voice recordings, PDFs, saved history) bypasses the service worker and is sent with `Cache-Control: no-store`. The app does **not** work offline: without the server it opens and says it cannot reach it.
* **Updates:** the page is fetched network-first, so an online launch always runs the newest version against the current backend. A version installed while the app is open is announced with a *Reload* banner.
* Icons are in `frontend/public/icons/` (192 / 512 px, plus maskable versions for Android's adaptive icons).

### Without Docker (development)

```bash
# backend (Python 3.13), port 8000
cd backend && pip install -r requirements.txt
pip install -r requirements-voice.txt   # optional: spoken-language detection (downloads a ~140 MB model once)
uvicorn app.main:app --reload --port 8000

# frontend, port 5173 (proxies /api to :8000)
cd frontend && npm install && npm run dev
```

On Windows, double-click `run_backend.bat` and then `run_frontend.bat` in the project root and open http://localhost:5173 in Chrome or Edge. On first run they create `backend\venv` and install the Python and npm packages themselves. **No API key, no credits and no Docker are needed**: without `OPENAI_API_KEY` the app runs in local mode and never contacts OpenAI.

PDF generation needs WeasyPrint's Pango/GTK libraries. These are installed in the Docker image but are usually missing on Windows. Without them, "Generate PDF" still checks every approval gate, then offers **Print / Save as PDF from the browser**, which prints the same A4 document. Everything else works natively.

### Environment variables

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `OPENAI_API_KEY` | No | empty | Optional. Enables model extraction from free speech and full translation into the document language. Empty = local (demo) mode: no OpenAI request is ever made. |
| `USE_OPENAI` | No | `1` | `0` forces local mode even if a key is set in the environment. |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Model for extraction, classification and wording. |
| `OPENAI_FALLBACK_MODELS` | No | `gpt-6-luna,gpt-5.4-mini` | Tried in order if `OPENAI_MODEL` is unknown or retired. |
| `LLM_TIMEOUT_SECONDS` | No | `25` | Per-request timeout. |
| `MAX_FOLLOWUPS` | No | `10` | Maximum follow-up questions per round. |
| `PDF_FOOTER_NOTE` | No | `1` | `0` removes the "Prepared with AI assistance" line from the PDF footer. |
| `VOICE_LID` | No | `1` | Spoken-language detection for the microphone (local Whisper model, no key). `0` = off. Also a Docker build argument: `VOICE_LID=0 docker compose up --build` builds a smaller image without it. |
| `VOICE_LID_MODEL` | No | `base` | `tiny` (75 MB, fastest), `base` (140 MB) or `small` (460 MB, about 6× slower on CPU). |
| `VOICE_LID_THRESHOLDS` | No | `en=0.75,hi=0.9,kn=0.85` | Confidence needed to switch the conversation to that language. |
| `VOICE_LID_THREADS` | No | CPU-based | CPU threads for the voice-language model. Use `1` on small hosts (Render). |
| `PETITION_DB` | No | `backend/data/petitions.db` (Docker: `/srv/data/petitions.db`) | Saved petitions (SQLite). Empty = saving and history off. |
| `HISTORY_TEMPORARY` | No | `0` | `1` on hosts without a persistent disk: the history says its petitions are temporary instead of "Saved on this computer". |
| `CORS_ORIGINS` | No | `http://localhost:5173,http://localhost:3000` | Sites allowed to call the API directly (comma-separated). On Vercel + Render: the exact Vercel URL. |
| `VITE_API_BASE` | No (frontend, build time) | `/api` | Backend address when the frontend is hosted separately, e.g. `https://<service>.onrender.com/api`. Never put a secret in a `VITE_` variable. |

Check your key and model: `curl "http://localhost:3000/api/health?deep=true"`.

### Demo mode vs live mode

| | Demo mode (no key) | Live mode (`OPENAI_API_KEY` set) |
|---|---|---|
| Flow, UI, voice prompts, follow-ups, read-back, validation, PDF | Works | Works |
| Language and document-type detection | Works (keyword and script rules) | Same rules; the model decides only when they cannot |
| "Try a sample story" buttons | Fill fields from built-in samples | Run through the real model |
| Free speech | Scanned for simple details: name, age, phone, address, since-when, and the problem in the citizen's own words. The rest is asked as questions | Extracted into fields by the model |
| Translation into the document language | Built-in translator: sample phrases, common document names, address words and known places, dates, Kannada ↔ Hindi script for names. Anything else is **flagged**, never guessed | Every value translated by the model, retried once if still mixed |

## The flow

1. **Setup.** By default, the spoken language, the document type and the document language are all automatic. The writer can fix any of them instead: name-mismatch affidavit, address declaration, or government application / complaint; English, हिन्दी or ಕನ್ನಡ. They also pick the office and the place. The citizen's consent is shown in their language (all three when automatic) and must be ticked.
2. **Speak.** The citizen tells the story (microphone, typing, or a sample). The transcript is editable. The co-pilot detects the language and the document. If the document is unclear, it asks "Which document do you need?" on screen, with buttons; the answer can be spoken or clicked. Fields appear on the right, each marked *To confirm*, *Check* or *Missing*.
3. **Follow-up questions.** Only required fields that are still empty are asked, one at a time, in a fixed order, in the citizen's language. Each is shown in large text and the microphone listens for the answer; nothing is spoken unless someone presses **🔊 Read aloud**. The first question opens with a line such as "I can help you prepare the complaint.". Later questions start by acknowledging the previous answer. The citizen can answer by voice or typing, or skip ("skip" / "छोड़ें" / "ಬಿಡಿ"). There are at most `MAX_FOLLOWUPS` questions per round.
4. **Read-back.** The app shows the important details (and reads them aloud when **🔊 Read aloud** is pressed): numbers digit by digit, uncertain names spelled out. The citizen says yes, no, or what to change ("change the address to ..."). Yes and no are accepted in any of the three languages. A correction is applied and only the changed details are read again.
5. **Review.** Every value is translated into the document language: the fields, the place and the office. The petition writer sees the wording, edits any field and watches a live preview. Values not in the document language are marked. The writer can switch the document language here (the whole document is re-translated), ticks the approval box and generates the A4 PDF.
6. **Saved petitions.** Every case is saved as it changes (a moment after each change) in a local SQLite database on the server, with its status: *Draft* (still being collected), *Confirmed by citizen* (read-back accepted) or *Approved, PDF made*. The setup screen lists them; **Open** continues a draft where it stopped or reopens a confirmed document in the review (the writer approves again before a new PDF; editing an approved document makes it *Confirmed* again), and **Delete** (click twice) removes one for good. The database holds personal details and never leaves the machine. In Docker it lives in the `petitions` volume, so it survives restarts and rebuilds; `docker compose down -v` deletes it.

### Microphone use

* **Speak first.** Starting a case switches the microphone on; the citizen just talks. It stops by itself after a short pause and fills the fields (or press **Stop and fill fields**). The transcript stays editable; **Fill fields from text** uses the edited text. Typing is always possible instead.
* **Short answers** to questions are understood in all three languages: names ("my name is ...", "मेरा नाम ... है", "ನನ್ನ ಹೆಸರು ..."), ages and phone numbers in digits, Devanagari / Kannada digits or number words ("nine eight double four ...", "forty two", "नौ आठ ...", "ಒಂಬತ್ತು ಎಂಟು ..."), and son / daughter / wife / husband in any of the languages. An answer that does not give the asked value (for example "father" to "son, daughter or wife?") is asked again, never guessed.
* **Nothing is lost** when recognition stops or fails: what was heard stays in the text box and in the local draft (also before any field is filled), and the case is saved on the server.
* **Errors are explained:** a blocked microphone, no microphone, no internet (Chrome and Edge send the audio to their own online speech service) or an unsupported language each give a plain message, and typing takes over. If the browser never starts the recording (an unanswered permission prompt), listening still begins after 4 seconds, and **Type instead** works at once.

### Language handling

* **Spoken language** is detected from each utterance (`backend/app/detect.py`). It uses the script (Kannada, Devanagari, Latin), romanised Hindi and Kannada word lists ("mera naam … hai", "nanna hesaru …"), and English function words. Code-mixed speech ("ನನ್ನ Aadhaar card ನಲ್ಲಿ …") is detected by its main language.
* **Switching mid-conversation:** the co-pilot follows the citizen. Its next question comes in the new language. Short answers (names, numbers, a bare address) never trigger a switch.
* **Document language** is set once: by the writer, by an explicit request ("write it in Hindi", "ಕನ್ನಡದಲ್ಲಿ ಬರೆಯಿರಿ"), or from the first detected language. After that it **never changes by itself**. If the citizen switches language, the co-pilot asks in the new language whether the document should switch too.
* **Microphone:** see "Spoken-language detection" below. The citizen just speaks; nobody has to choose a language first.
* **Language selector:** optional. A language picked at setup (or with "Microphone listens in") is where the microphone *starts*, a preference rather than a lock: a clearly detected other language is still followed (switching away from a picked language needs a stronger signal). Typed text is always detected.
* **Starting language:** a browser recogniser must be given *some* language before anyone speaks. Without a selection it starts with the language last heard on this device (else the browser's language list), shows "Language: detecting from the voice", and treats it only as a guess until the voice check confirms or corrects it.
* **Voice output is off by default.** Nothing is spoken when the app opens, a case starts, a question is asked or the details are read back: everything is shown as text. **🔊 Read aloud** on the question, the read-back and the document-language prompt speaks it on request (press again to stop). The microphone works without text-to-speech; while something is read aloud, a waiting question's microphone pauses so it does not hear the app, then listens again.

### Spoken-language detection (microphone)

Browser speech recognition (the Web Speech API) **cannot detect the spoken language**. It transcribes in the one language it is set to, and speech in another language comes back as *confident* wrong-language text. Measured in Chrome with the same Kannada sentence: an `en-IN` recogniser returned "Nanhe Saro Ravi Kumar" with confidence 0.89, a `hi-IN` recogniser returned Devanagari gibberish (0.89), and only `kn-IN` returned the right Kannada text. The recogniser's confidence cannot reveal the mismatch.

So each utterance is checked, key-free and locally:

1. While the browser transcribes, the same utterance is recorded in memory (`MediaRecorder`).
2. `POST /api/voice/language` runs a small **local Whisper model** (`faster-whisper`, `base`, CPU, int8; no PyTorch, no API key, no network after the model is downloaded once, at Docker build time) that only *identifies* the language among English, Hindi and Kannada (`backend/app/voice.py`).
3. The transcript is checked too: a recogniser in the wrong language writes the speech phonetically, for example romanised Hindi from `en-IN` ("mera naam … hai") or English in Devanagari / Kannada script from `hi-IN` / `kn-IN` ("माय नेम इस …", "ಮೈ ನೇಮ್ ಈಸ್ …"); `detect.cross_script_language`.
4. If another language was spoken, the conversation switches to it and the **same recording is transcribed again** in that language (Chrome / Edge 135+ can feed a recorded track into speech recognition), so the citizen does not have to repeat. The new transcript is checked once more. On older browsers the citizen is asked to say it again in the new language.
5. If the language is unclear, nothing is used: the co-pilot asks to repeat, or to choose the language on screen. **Kannada or Hindi is never silently used as English text.**

Switching never resets the case: collected fields, the story and the pending question stay; the next questions come in the new language. Without the model (`VOICE_LID=0`, or not installed outside Docker) the app works as before, using the transcript checks and the selector.

### One document, one language

A Hindi document is entirely in Hindi, and the same goes for Kannada and English. Only proper nouns written in that language's script, digits and capitalised identifiers (PAN, PIN) are allowed through.

* **Template wording** (titles, recipient, salutation, oath, closing, labels) is fixed, reviewed text per language (`backend/app/render.py`).
* **Captured values** can be in any language: whatever the citizen spoke at that moment. `POST /api/finalize` checks **each value on its own** and translates it (`backend/app/doclang.py`):
  * *Live mode:* the prompt names the target language and requires every value to be written entirely in it, in its script. Names are transliterated, never translated. Addresses come back as an address, not a sentence. Values that are still mixed are sent once more with an explicit retry instruction.
  * *Demo mode, or AI down:* the built-in translator, as described above.
* **Validation:** `POST /api/preview` returns `language_issues`, and the review screen shows them on the affected fields. `POST /api/pdf` returns **409 `MIXED_LANGUAGE`** until they are fixed, or until the writer ticks "Keep these values as written" (for an official name that must stay as written).

### When things go wrong

| Situation | What happens |
|---|---|
| Nothing heard / speech confidence below 0.6 | Spoken and on-screen "please repeat that part". After two failed tries a typing box appears, pre-filled with what was heard, so it can be fixed instead of guessed |
| Accent or dialect errors | The transcript is editable; low-confidence values are flagged *Unsure* and spelled out at read-back |
| Code-mixed speech (Kannada + English, Hinglish) | Accepted as one stream and detected by its main language; values are translated into the document language at review |
| Document type unclear from the story | The citizen is asked which document they need (voice or buttons); the writer can also pick it on the right |
| Citizen switches language | Detected from the voice (and the transcript); the same words are re-transcribed in the new language, and the conversation follows. The document language changes only if confirmed |
| Spoken language unclear (noise, very short reply, a language other than the three) | Nothing is filled in. "I could not understand which language you are speaking. Please say it again, or choose your language on the screen." |
| A value cannot be translated (demo mode) | Left as captured, marked on the review screen, PDF blocked until rewritten or explicitly accepted |
| Misheard numbers | Native-script digits are converted, phone / age / PIN are validated in code (not by the model), and numbers are read digit by digit |
| Contradiction (identical names in a *name mismatch* affidavit) | Flagged with an explanation |
| AI service down, key rejected, no credits, or model retired | Model fallback chain. If all fail: extraction and translation fall back to the built-in local logic, with a notice. Nothing is lost |
| No microphone / unsupported browser | Banner; typing and sample stories still work |
| No voice installed for the language | The prompt is shown as text instead (browser voices differ per device) |

### Safety rules enforced in code

* The AI never writes questions or legal boilerplate. Questions, acknowledgements and prompts are fixed, reviewed strings in all three languages (`backend/app/docs.py`), and the legal wording is fixed too (`backend/app/render.py`).
* Nothing is invented: a field not stated is asked, never guessed. "Skip" is never written into a field.
* The model may not change any number when re-wording. The digits must be the same, though their order may change with the grammar; otherwise the original value is kept.
* A value edited by the writer is never overwritten by the AI.
* `POST /api/pdf` returns **409** unless:
  * the citizen confirmed the read-back,
  * the writer approved,
  * every required field is present and confirmed,
  * and the document is in a single language (or the writer accepted the flagged values).
* Each PDF carries a content-derived document ID in the footer.

## Architecture (as built)

```
Browser (React + Vite, served by nginx)
  |  Web Speech API: speech-to-text and text-to-speech (browser-provided)
  |  MediaRecorder: each utterance kept in memory for the language check (and re-transcription)
  |  /api/*  (nginx proxy)
  v
FastAPI backend (Python 3.13)
  |- /api/voice/language  which language was spoken: local Whisper language ID + transcript checks; keep / switch / unclear
  |- /api/detect     spoken language, document type, requested document language   (deterministic; model only as tie-breaker)
  |- /api/extract    fields from speech: OpenAI structured output [demo: samples + simple patterns]; language follow; skip
  |- /api/refresh    validation + next follow-up question (deterministic)
  |- /api/readback   spoken summary (digit-by-digit, spelled names)
  |- /api/finalize   every value -> document language (model or built-in translator), digits guarded, language check
  |- /api/preview    HTML preview + language issues  |  /api/pdf  approval- and language-gated A4 PDF (WeasyPrint + Noto fonts)
```

Two containers (or Vercel + Render online). A case in progress is kept in the browser's `localStorage`, so a refresh does not lose it. It is also saved on the server in a small SQLite database (`backend/app/store.py`, `/api/petitions`) for the saved-petitions history. Audio is never stored.

### Downstream dependencies

| Dependency | Used for | Notes |
|---|---|---|
| Browser Web Speech API (Chrome / Edge) | Speech recognition and read-back voice | In Chrome the audio is processed by Google's speech service |
| faster-whisper (local, optional) | Which language was spoken | Runs in the backend container on CPU; the `base` model (~140 MB) is downloaded at build time. Audio is decoded in memory and discarded, never stored |
| OpenAI API (optional) | Field extraction, document wording and translation, classification when the rules cannot decide | Text only; model configurable |
| WeasyPrint + Noto fonts | PDF rendering with correct Kannada / Devanagari shaping | Runs locally in the backend container |

## Tests

```bash
docker compose run --rm backend python -m pytest -q     # or: cd backend && pip install -r requirements.txt && pytest
cd frontend && npm test                                  # voice layer, installable app, API errors (Node's own test runner)
cd frontend && npm run build                             # production build
```

Last run (30 Nov 2026, Windows, outside Docker): **backend 235 passed, 13 skipped** (PDF and voice-model tests that need system libraries or the optional model), **frontend 46 passed**, build OK.

**CI:** `.github/workflows/ci.yml` runs the backend tests, the frontend tests and build, and checks that the Docker setup builds, on every push and pull request. It needs no API key or secret.

* `test_access.py`: the API works without any access code, cross-site calls from the allowed origin work, other origins are refused, and API responses are never cached.
* `test_personal_details.py`: names and phone numbers captured safely from speech in all three languages.
* `frontend/tests/mic.test.mjs`: microphone permission states and recording clean-up.
* `test_petitions.py`: saved petitions (create, update, list, delete, survives a new connection, invalid input, saving switched off).
* `frontend/tests/pwa.test.mjs`: install button logic (browser prompt, dismissal, success only on `appinstalled`, installed-app detection), the service worker's rules (never caches `/api/` or POSTs, network-first page, offline page, old versions removed) and the manifest and icon sizes. `frontend/tests/api.test.mjs`: clear messages when the connection or the backend is down, timeouts.
* `frontend/tests/speech.test.mjs`: recognition in the given language, no hang when the recording never starts, immediate cancel, errors reported not thrown, continuous listening restarts without losing text, nothing spoken unless asked, missing text-to-speech voice, yes / no in three languages. Browser speech APIs are replaced by fakes, so these test the app's handling, not the browser's recognition.

All tests pass in Docker:

* `test_api.py`:
  * follow-up order and limits
  * validation and read-back
  * the approval gate
  * PDF generation for all 3 documents × 3 languages
  * the OpenAI path with a fake client (model fallback, digit guard)
* `test_language.py`:
  * language and document-type detection for every sample, romanised and code-mixed speech
  * the three spec examples (the first question matches word for word)
  * full conversations to a finished document in en / hi / kn
  * skip, and language switching (including short answers that must *not* switch)
  * demo-mode free-speech extraction
* `test_voice.py`: the spoken-language decision rules (with measured Chrome output), the `/api/voice/language` endpoint with and without the model, and the model on silence / non-audio
* `test_doclang.py`:
  * the mixed-language bug (Kannada + English values in a Hindi document)
  * every sample rendered in every document language with no foreign words in the visible text
  * the `MIXED_LANGUAGE` PDF gate
  * name transliteration
  * API mode: prompt wording, retry, number reordering, fallback when the AI is down

Outside Docker on Windows, the 9 PDF-rendering tests are skipped because WeasyPrint's system libraries are missing; everything else passes (the 2 voice-model tests are skipped when `requirements-voice.txt` is not installed). The tests never call OpenAI.

## Known limits (honest list)

* Hindi and Kannada legal wording, questions and translation tables are a first draft. They must be reviewed by a native-speaking petition writer or advocate before real use.
* The OpenAI path is covered by tests with a fake client; run `/api/health?deep=true` with your own key to confirm it live.
* **Demo mode cannot translate arbitrary sentences.** Text outside its tables stays as spoken and is flagged for the writer. Names typed in Latin letters are not converted into Hindi or Kannada script without a key. Names converted between Kannada and Hindi script carry a "please check the spelling" note.
* Spoken-language detection is tuned and tested on synthetic speech (neural text-to-speech voices for en-IN, hi-IN and kn-IN, clean and with added noise), not yet on real citizens' voices or real microphones. Indian-accented English is the weakest case for the audio check (it scores partly as Hindi); the transcript checks cover most of it, and the rest ends in "please say it again" rather than in wrong text. Replies shorter than about a second (a name, "yes") are not judged by the audio check. Noisy rooms lead to more "please repeat".
* Re-transcribing a recording needs Chrome / Edge 135+; elsewhere the citizen repeats once after a switch. A spoken reply ends at the first pause (as before), so a long answer with a pause may be cut short.
* Recognition quality for Kannada and in noisy rooms varies, which is why every number and name is read back and every field is editable.
* **Speech recognition is the browser's:** Chrome and Edge send the audio to their own online service (no internet, no recognition; Firefox has none). One recognition language must be set before anyone speaks; the language is identified from the voice afterwards by the local check.
* Saved petitions have **no user accounts or access control**: anyone who can open the app can see and delete the history. That includes the public demo, where the history is also temporary (Render free plan). Do not use real citizens' data there, and add a real login before any real deployment.
* The free Render backend sleeps when idle, so the first request after a pause is slow. Voice-language checks are slower on its small CPU than on a PC.
* Tamil and Telugu, multi-writer accounts and offline speech recognition are not built yet.
* The app prepares documents; it does not give legal advice.

## Future endeavours

Planned next steps, roughly in order of priority.

**Trust and safety (before real citizen data)**
* **Real writer accounts:** a proper login (not a demo picker) with roles for petition writer, supervisor and admin. Each writer sees only their own petitions, and an audit log records who opened, changed or deleted one.
* A **data-retention policy:** petitions deleted automatically after a set time, encrypted backups, and a documented restore.
* **Legal review** of the Hindi and Kannada wording, questions and translation tables by native-speaking advocates and petition writers.
* A security review, **rate limiting** (especially on AI calls), and a CSP narrowed to the exact backend URL.

**Languages and voice**
* **More Indian languages:** Tamil, Telugu, Marathi, Bengali and Malayalam first.
* **Indian speech services as optional providers** (for example Bhashini, Sarvam or Gnani), each switched on by its own key, with the browser and typing kept as the clearly labelled fallback.
* Tune the voice-language check on **a reviewed set of real recordings** (real voices, dialects, Indian-accented English, noisy rooms), not only synthetic speech.
* Number words beyond the basics (for example "one hundred and twelve" in Kannada and Hindi), and spoken read-back with natural Indian voices for citizens who cannot read the screen.

**Documents and workflow**
* **More document types:** RTI applications, income / caste / residence certificate requests, police complaints, pension and ration-card applications, land-record corrections.
* **Office-specific templates** per district and department, with the right office suggested from the citizen's address.
* **Document scanning (OCR)** of Aadhaar, ration cards and old certificates to pre-fill names and addresses, with consent.
* Digital signature / e-sign, **QR verification** of the document ID, and submission to government portals where they allow it.
* **WhatsApp, SMS or Telegram updates** that send the finished PDF and the application status to the citizen, with the delivery status saved on the petition.

**Offline and scale**
* **Offline-first drafts:** cases saved in the browser (IndexedDB) and uploaded when the connection returns, with retries that never create a duplicate petition.
* A **persistent, managed database** (PostgreSQL) and an always-on backend, so history survives redeploys and nothing sleeps.
* A **dashboard for NGOs and Common Service Centre operators:** petitions per day, languages and document types, with CSV export and print.
* **Search the history by voice or text** in any of the three languages ("show Ravi's affidavit from last week").
* Uptime monitoring, and a keyless Docker smoke test in CI against the running app.

## More

* [DEPLOY.md](DEPLOY.md): one-server deployment with HTTPS and a password.
* [docs/DEPLOYMENT_AND_PROJECT_REPORT.md](docs/DEPLOYMENT_AND_PROJECT_REPORT.md): Vercel + Render deployment, environment variables, security, rollback.
* [docs/VIDEO_SCRIPT_AND_CHECKLIST.md](docs/VIDEO_SCRIPT_AND_CHECKLIST.md): the demo video script and checklist.
* [docs/Petition_Copilot_Target_Architecture.pdf](docs/Petition_Copilot_Target_Architecture.pdf): target architecture.

## Repository layout

```
docker-compose.yml          one command start
docker-compose.prod.yml     one-server deployment with Caddy (HTTPS + password), see DEPLOY.md
render.yaml                 Render Blueprint for the backend (paid plan with a disk)
.env.example                configuration template (copy to .env; .env is git-ignored)
run_backend.bat             Windows: start the backend dev server (port 8000)
run_frontend.bat            Windows: start the frontend dev server (port 5173)
backend/app/
  main.py                   API endpoints and gates
  service.py                case logic: merge fields, follow-up questions, read-back, demo-mode extraction
  detect.py                 spoken language, document type, requested document language, skip words
  doclang.py                one-language check and built-in translator
  docs.py                   fields, questions, acknowledgements and messages in en / hi / kn
  llm.py                    OpenAI calls: extraction, classification, document wording
  render.py                 legal wording per language, HTML and PDF
  validate.py               numbers, phones, ages, PIN codes, relations (code, not the model)
  voice.py                  local spoken-language check (faster-whisper)
  store.py                  saved petitions (SQLite)
  models.py                 API request / response models
  samples.py                sample stories (one per document and language)
backend/tests/              pytest suite (api, language, doclang, voice, petitions, personal details, access)
frontend/src/               App.jsx (flow) | api.js (backend calls) | speech.js (voice layer) | mic.js (microphone permission) | install.js (installable app) | components.jsx | styles.css
frontend/public/            manifest.webmanifest, sw.js (service worker), icons/
frontend/vercel.json        Vercel build settings, routing and security headers
docs/                       deployment report, architecture PDF, demo video script
```
