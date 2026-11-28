# Walkthrough video script (about 2:45) and submission checklist

## Before you record
- Run `docker compose up --build`, open http://localhost:3000 in Chrome, allow the microphone.
- Close other tabs. Use a quiet room. Record the screen with your voice (OBS, or Windows Game Bar / QuickTime).
- Use demo mode (no key) if you have no OpenAI key; say so on camera. With a key, say "live mode".

## Script

**0:00 – 0:20  Problem (face or title slide)**
"Outside every tehsil, court and sub-registrar office in India, a petition writer types affidavits for people who cannot read the form. It takes 30 to 45 minutes, and one wrong digit in a name or Aadhaar number can get the paper rejected. Our project is Petition Co-Pilot: a voice co-pilot for that petition writer."

**0:20 – 0:35  How to run it (terminal)**
"The whole thing starts with one command: docker compose up. Backend, frontend, nothing else to set up. The README lists the one optional variable, OPENAI_API_KEY."
(Show the terminal running `docker compose up`, then the browser at localhost:3000.)

**0:35 – 1:35  Live demo: Kannada name-mismatch affidavit**
1. Pick Kannada and "Name mismatch affidavit". Click Start. Speak (or tap a sample story): the citizen's name is spelled differently on Aadhaar and on the school certificate.
2. "It picked up the name, both spellings and the document types. It did not guess the rest: it now asks me, by voice, for the missing detail." Answer the question by voice.
3. Point at a field flagged "Unsure": "Low confidence values are marked, not hidden."
4. Say "repeat" test: mumble once, show "please repeat that part".

**1:35 – 2:05  Read-back and approval**
"Before anything is printed, it reads the details back. Numbers are read digit by digit. The citizen says yes or corrects it. Then the writer approves." Click Confirm, then try the PDF button before approval if easy: "Without approval the server refuses, HTTP 409."

**2:05 – 2:25  The PDF**
Open the generated PDF. "Print-ready, Kannada shaping correct, a document ID in the footer. The legal wording is fixed text, not written by AI. The AI only extracts and re-words facts, and it cannot change a digit."

**2:25 – 2:45  What is real and what is next**
"Voice today is the browser speech API, so it is free and zero-setup. Hindi and Kannada wording needs advocate review. Next: a dedicated Indic speech provider, more languages, and a pilot with real petition writers. Thank you."

## Submission checklist (deadline 30 Nov 2026, 11:59 PM, no late entries)
- [ ] `docker compose up --build` works from a clean clone (do this in a fresh folder, not your dev copy).
- [ ] Compare with the organisers' Docker Compose template (ports, service names, layout). Adapt if it differs. If the app does not start, the entry is not scored.
- [ ] README lists the env vars (already: OPENAI_API_KEY and optional tuning variables).
- [ ] `.env` is NOT committed (only `.env.example`).
- [ ] Public GitHub repo created and pushed; open it in a private window to confirm it is public.
- [ ] Record the video, upload to YouTube as Public (or Unlisted only if allowed), check it plays logged out.
- [ ] Deck: fill "[add teammates]", "[repo link]", "[video link]" on the cover/closing slide; export to PDF/PPTX if the form asks for a file, or share the link with view access.
- [ ] Deck matches the code: 3 documents × 3 languages, approval gate (409), demo mode, no database, no stored audio, 31 tests.
- [ ] Optional: deployed link (not required).
- [ ] Submit on the portal, save the confirmation.
