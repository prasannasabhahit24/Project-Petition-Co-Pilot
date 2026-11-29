# Petition Co-Pilot

**A voice-first co-pilot for petition writers.** A citizen explains their problem out loud in Kannada, Hindi or English. The app drafts the affidavit or application, asks for anything missing, reads the key details back for confirmation, and produces a print-ready PDF that the petition writer reviews and approves.

Built for the Wispr x Scaler Hackathon (theme: voice-first products for India).

## Run it

```bash
git clone <this repo> && cd petition-copilot
docker compose up --build
```

Open **http://localhost:3000** in **Chrome or Edge** (needed for browser speech recognition; `localhost` counts as a secure origin, so the microphone works).

That is all. With no configuration the app starts in **demo mode** (see below). To switch on full AI extraction:

```bash
cp .env.example .env      # then put your key in OPENAI_API_KEY=
docker compose up --build
```

### Environment variables

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `OPENAI_API_KEY` | No | empty | Enables live extraction from free speech and translation / transliteration into the document language. Empty = demo mode. |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Model for extraction and wording. |
| `OPENAI_FALLBACK_MODELS` | No | `gpt-6-luna,gpt-5.4-mini` | Tried in order if `OPENAI_MODEL` is unknown or retired. |
| `LLM_TIMEOUT_SECONDS` | No | `25` | Per-request timeout. |
| `MAX_FOLLOWUPS` | No | `5` | Maximum follow-up questions per round. |
| `PDF_FOOTER_NOTE` | No | `1` | `0` removes the "Prepared with AI assistance" line from the PDF footer. |

Check your key and model: `curl "http://localhost:3000/api/health?deep=true"`.

### Demo mode vs live mode

| | Demo mode (no key) | Live mode (`OPENAI_API_KEY` set) |
|---|---|---|
| Flow, UI, voice prompts, read-back, validation, PDF | Works | Works |
| "Try a sample story" buttons | Fill fields from built-in samples | Run through the real model |
| Free speech | Not analysed (shown honestly in a banner). Questions are answered one by one and each answer goes straight into the asked field | Extracted into fields by the model |
| Translation into the document language | Not done (a note is shown; values stay as spoken and are editable) | Names transliterated, descriptions translated and formalised |

## The flow

1. **Setup.** Writer picks the document (name-mismatch affidavit, address declaration, government application), the spoken language, the document language, the office and the place. The citizen's consent is shown in their own language and must be ticked.
2. **Speak.** The citizen tells the story (microphone, typing, or a sample). The live transcript is editable. Fields appear on the right, each marked *To confirm*, *Check* or *Missing*.
3. **Follow-up questions.** Required fields still empty are asked one at a time, in a fixed order, in the citizen's language, spoken aloud and shown in large text. At most 5 per round.
4. **Read-back.** The app reads the important details aloud: numbers digit by digit, uncertain names spelled out. The citizen says yes, no, or what to change ("change the address to ..."); a correction is applied and only the changed details are read again.
5. **Review.** The petition writer sees the formal wording, edits any field, sees a live preview, ticks the approval box and generates the A4 PDF.

### Language and document detection

* **Spoken language** is detected from what the citizen says, by script, plus romanised Hindi / Kannada word lists (`backend/app/detect.py`). The co-pilot replies in that language. If the citizen switches mid-conversation, it follows them and asks, in the new language, whether the document should switch too. Short answers such as names and numbers never trigger a switch.
* **Document type** is picked from the story ("no streetlight… I want to submit a complaint" → application / complaint). If it is unclear, the citizen is asked which document they need.
* **Document language** follows the citizen unless they ask for one ("write it in Hindi") or the writer picks one.
* The writer can still fix any of these by hand in setup or on the capture screen. Browser speech recognition cannot detect languages by itself, so the microphone starts in the device language and follows once the language is known.
* Saying "skip" / "छोड़ें" / "ಬಿಡಿ" skips a question. The word is never written into the field.

### When things go wrong

| Situation | What happens |
|---|---|
| Nothing heard / speech confidence below 0.6 | Spoken and on-screen "please repeat that part"; after two failed tries a typing box appears pre-filled with what was heard, so it can be fixed instead of guessed |
| Accent or dialect errors | The transcript is editable; low-confidence values are flagged *Unsure* and spelled out at read-back |
| Code-mixed speech (Kannada + English, Hinglish) | Accepted as one stream; document names such as "Aadhaar card" stay as spoken |
| Misheard numbers | Native-script digits are converted, phone / age / PIN are validated in code (not by the model), and numbers are read digit by digit |
| Contradiction (identical names in a *name mismatch* affidavit) | Flagged with an explanation |
| AI service down or model retired | Model fallback chain; if all fail, a clear message and the fields can be typed by hand; nothing is lost |
| No microphone / unsupported browser | Banner; typing and sample stories still work |
| No voice installed for the language | The prompt is shown as text instead (browser voices differ per device) |

### Safety rules enforced in code

* The AI never writes questions or legal boilerplate. Both are fixed, reviewed strings (`backend/app/docs.py`, `backend/app/render.py`).
* The model may not change any number when re-wording: if the digits differ, the original value is kept.
* A value edited by the writer is never overwritten by the AI.
* `POST /api/pdf` returns **409** unless the citizen confirmed the read-back, the writer approved, every required field is present and every required field is confirmed.
* Each PDF carries a content-derived document ID in the footer.
* **One document, one language** (`backend/app/doclang.py`). Every value printed in the document is checked against the document language: the fields, the place and a typed office name. Each value is checked separately, whatever language it was captured in. Preview lists anything that doesn't match. `POST /api/pdf` returns **409 `MIXED_LANGUAGE`** unless it is fixed, or the writer ticks "keep these values as written".
* Translation: with an API key, the model is told to write every value entirely in the document language, with one retry for anything still mixed. Without a key, or if the AI is down, a built-in translator covers the sample stories, common document names, address words and known places, and "Month YYYY" dates. It also converts names between Devanagari and Kannada script. Anything else is flagged for the writer, never guessed.

## Architecture (as built)

```
Browser (React + Vite, served by nginx)
  |  Web Speech API: speech-to-text and text-to-speech (browser-provided)
  |  /api/*  (nginx proxy)
  v
FastAPI backend (Python 3.13)
  |- /api/extract    OpenAI structured output (JSON schema) -> fields   [demo mode: samples]
  |- /api/refresh    validation + next follow-up question (deterministic)
  |- /api/readback   spoken summary (digit-by-digit, spelled names)
  |- /api/finalize   re-word / transliterate into the document language, digits guarded
  |- /api/preview    HTML preview  |  /api/pdf  approval-gated A4 PDF (WeasyPrint + Noto fonts)
```

Two containers, no database. A case lives in the browser; a draft is kept in `localStorage` so a refresh does not lose it. The backend is stateless and stores no audio or case data.

### Downstream dependencies

| Dependency | Used for | Notes |
|---|---|---|
| Browser Web Speech API (Chrome / Edge) | Speech recognition and read-back voice | In Chrome the audio is processed by Google's speech service; this app does not record or store audio |
| OpenAI API (optional) | Field extraction, document wording | Text only; model configurable |
| WeasyPrint + Noto fonts | PDF rendering with correct Kannada / Devanagari shaping | Runs locally in the backend container |

## Tests

```bash
docker compose run --rm backend python -m pytest -q     # or: cd backend && pip install -r requirements.txt pytest httpx && pytest
```

31 tests cover follow-up order and limits, validation, read-back, the approval gate, PDF generation for all 3 documents x 3 languages, and the OpenAI code path with a fake client (including model fallback and the digit guard).

## Known limits (honest list)

* Hindi and Kannada legal wording is a first draft and must be reviewed by a native-speaking petition writer or advocate before real use.
* The OpenAI path is covered by tests with a fake client; run `/api/health?deep=true` with your own key to confirm it live.
* Browser speech recognition quality for Kannada and for noisy rooms varies; this is why every number and name is read back and every field is editable.
* Tamil and Telugu, saved case history, multi-writer accounts, a database, and offline speech recognition are not built yet.
* The app prepares documents; it does not give legal advice.

## Repository layout

```
docker-compose.yml          one command start
backend/app/                docs.py (fields, questions, messages) | service.py (case logic) | llm.py | render.py (templates + PDF) | main.py (API)
backend/tests/              pytest suite
frontend/src/               App.jsx (flow) | speech.js (voice layer) | components.jsx | styles.css
docs/                       architecture notes
```
