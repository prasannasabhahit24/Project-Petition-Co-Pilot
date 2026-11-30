import base64
import binascii
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from . import config, doclang, llm, render, service, store, voice
from .docs import (DOC_TYPES, FIELDS, LANGS, MESSAGES, NO_WORDS, OFFICES, SPEECH_LANG, YES_WORDS, doc_keys,
                   required_keys)
from .models import (DetectRequest, DetectResponse, DocumentRequest, ExtractRequest, FieldsResponse, FinalizeRequest,
                     FinalizeResponse, Petition, PetitionSave, PetitionSummary, ReadbackRequest, ReadbackResponse,
                     RefreshRequest, VoiceLanguageRequest, VoiceLanguageResponse)
from .samples import SAMPLES

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("petition")


@asynccontextmanager
async def lifespan(_app):
    voice.preload()  # local spoken-language check: load the model in the background (no-op if not installed)
    yield


app = FastAPI(title="Petition Co-Pilot API", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def access_code(request: Request, call_next):
    """ACCESS_CODE set (public hosting): the API answers only requests that carry it. Registered before CORS, so
    CORS wraps it: a refusal still has the CORS headers and the app can read it (and ask for the code)."""
    path = request.url.path
    open_path = path == "/api/health" and "deep" not in request.query_params  # for the platform's health check
    if config.ACCESS_CODE and path.startswith("/api") and not open_path and request.method != "OPTIONS":
        given = request.headers.get("x-access-code", "")
        if not hmac.compare_digest(given.encode(), config.ACCESS_CODE.encode()):
            return JSONResponse(status_code=401, content={"detail": {
                "code": "ACCESS_REQUIRED", "message": "This Petition Co-Pilot needs its access code."}},
                headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    if path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-store")  # petitions and documents: never cached
    return response


app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Content-Type", "X-Access-Code"], expose_headers=["X-Document-Id", "Content-Disposition"])


@app.get("/")
def root():
    return {
        "project": "Petition Co-Pilot",
        "description": "A voice-first co-pilot for petition writers",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
        "health": "/api/health"
    }


def _check_doc(doc_type: str) -> None:
    if doc_type not in DOC_TYPES:
        raise HTTPException(404, detail={"code": "UNKNOWN_DOC_TYPE", "message": f"Unknown document type: {doc_type}"})


def _mode() -> str:
    return "live" if llm.available() else "demo"


@app.get("/api/health")
def health(deep: bool = False):
    out = {"status": "ok", "mode": _mode(), "model": config.OPENAI_MODEL if llm.available() else None,
           # never the key itself: only whether one is configured
           "openai_key": "set" if config.OPENAI_API_KEY else "not set (local mode, no API key needed)",
           "voice_language_check": voice.status()}
    if deep:
        if not llm.available():
            out["llm_check"] = "skipped: OPENAI_API_KEY not set (demo mode)"
        else:
            try:
                out["llm_check"] = "ok"
                out["model"] = llm.ping()
            except llm.LLMUnavailable as e:
                out["llm_check"] = f"failed: {e}"
    return out


@app.get("/api/config")
def get_config():
    doc_types = {}
    for dt, d in DOC_TYPES.items():
        doc_types[dt] = {
            "kind": d["kind"], "title": d["title"], "summary": d["summary"],
            "fields": [
                {"key": k, "required": req, "type": FIELDS[k]["type"], "label": FIELDS[k]["label"],
                 "options": FIELDS[k].get("options")}
                for k, req in d["fields"]
            ],
        }
    samples = {sid: s["transcript"] for sid, s in SAMPLES.items()}
    return {
        "mode": _mode(), "model": config.OPENAI_MODEL if llm.available() else None,
        "langs": LANGS, "speech_lang": SPEECH_LANG, "doc_types": doc_types, "offices": OFFICES,
        "voice": voice.status(),
        "history": store.enabled(),  # saved petitions (local SQLite)
        "history_temporary": store.enabled() and config.HISTORY_TEMPORARY,  # lost when the server restarts
        "questions": {k: f["q"] for k, f in FIELDS.items()},
        "messages": MESSAGES, "yes_words": YES_WORDS, "no_words": NO_WORDS, "samples": samples,
        "rules": {
            "max_followups": config.MAX_FOLLOWUPS, "stt_min_confidence": config.STT_MIN_CONFIDENCE,
            "low_confidence_threshold": config.LOW_CONFIDENCE_THRESHOLD,
        },
    }


def _llm_guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except llm.LLMUnavailable as e:
        log.error("LLM unavailable: %s", e)
        raise HTTPException(503, detail={"code": "LLM_UNAVAILABLE", "message": str(e)})


@app.post("/api/detect", response_model=DetectResponse)
def detect_endpoint(req: DetectRequest):
    """Spoken language, document type and requested document language. Deterministic; works in demo mode."""
    return service.detect_story(req.text, req.mode)


@app.post("/api/voice/language", response_model=VoiceLanguageResponse)
def voice_language(req: VoiceLanguageRequest):
    """Which language was spoken in this recording, and what to do with the browser's transcript.

    Browser speech recognition cannot detect the language (it transcribes in the one it is set to, and other
    languages come back as confident wrong-language text), so the recording is checked here with a local model.
    Key-free. The audio is decoded in memory and discarded. Without the local model the answer is based on the
    transcript alone and `available` is false."""
    lid = None
    if req.audio_result is not None:  # re-check of a re-transcription: the audio was already identified
        keys = ("language", "confidence", "confident", "duration", "reason", "probabilities", "support")
        lid = {k: req.audio_result.get(k) for k in keys if k in req.audio_result} or None
    elif req.audio_b64:
        try:
            data = base64.b64decode(req.audio_b64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, detail={"code": "BAD_AUDIO", "message": "audio_b64 is not valid base64"})
        try:
            lid = voice.identify(data)
        except voice.VoiceUnavailable:
            lid = None
        except voice.BadAudio as e:
            log.info("voice language check: unreadable audio (%s)", e)
            lid = None
    d = voice.decide(lid, req.recognizer_language, req.transcript, req.stt_confidence, req.preferred_language,
                     req.field_type)
    lid = lid or {}
    return VoiceLanguageResponse(
        available=bool(lid) if (req.audio_b64 or req.audio_result is not None) else voice.status()["available"], action=d["action"],  # type: ignore[arg-type]
        language=d.get("language") or lid.get("language"), confidence=lid.get("confidence", 0.0),
        reason=d.get("reason") if d["action"] != "keep" else (lid.get("reason") or d.get("reason")),
        duration=lid.get("duration"), probabilities=lid.get("probabilities") or {}, audio_result=lid or None)


# --------------------------------------------------------------------------- saved petitions (history)
def _store(fn, *a):
    """Run a store operation; saving switched off or a broken database is a clear error, never a crash."""
    try:
        return fn(*a)
    except store.StoreDisabled as e:
        raise HTTPException(503, detail={"code": "STORE_DISABLED", "message": str(e)})
    except Exception as e:  # sqlite errors: disk full, read-only volume, ...
        log.exception("petition store failed")
        raise HTTPException(503, detail={"code": "STORE_ERROR", "message": f"The petition could not be saved: {e}"})


def _valid_id(pid: str) -> str:
    if not (1 <= len(pid) <= 64) or not all(c.isalnum() or c in "-_" for c in pid):
        raise HTTPException(422, detail={"code": "BAD_ID", "message": "Invalid petition id"})
    return pid


@app.get("/api/petitions", response_model=list[PetitionSummary])
def list_petitions():
    return _store(store.list_all)


@app.post("/api/petitions", response_model=PetitionSummary)
def create_petition(req: PetitionSave):
    return _store(store.save, req.data, req.status)


@app.put("/api/petitions/{pid}", response_model=PetitionSummary)
def update_petition(pid: str, req: PetitionSave):
    return _store(store.save, req.data, req.status, _valid_id(pid))


@app.get("/api/petitions/{pid}", response_model=Petition)
def get_petition(pid: str):
    p = _store(store.get, _valid_id(pid))
    if not p:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "No saved petition with this id"})
    return p


@app.delete("/api/petitions/{pid}")
def delete_petition(pid: str):
    if not _store(store.delete, _valid_id(pid)):
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "No saved petition with this id"})
    return {"deleted": pid}


@app.post("/api/extract", response_model=FieldsResponse)
def extract(req: ExtractRequest):
    _check_doc(req.doc_type)
    if not req.utterance.strip():
        raise HTTPException(422, detail={"code": "EMPTY", "message": "Nothing to analyse"})
    return _llm_guard(service.extract, req)


@app.post("/api/refresh", response_model=FieldsResponse)
def refresh(req: RefreshRequest):
    _check_doc(req.doc_type)
    return service.refresh(req)


@app.post("/api/readback", response_model=ReadbackResponse)
def readback(req: ReadbackRequest):
    _check_doc(req.doc_type)
    return service.readback(req)


@app.post("/api/finalize", response_model=FinalizeResponse)
def finalize(req: FinalizeRequest):
    """Every value that goes into the document, in the document language.

    Each value is checked on its own: values can be in any language, whatever the citizen spoke at that moment
    (the conversation language says nothing about an earlier answer). API mode: the model translates, with one
    retry for anything still mixed. Demo mode / AI down: the built-in translator. Whatever is still not in the
    document language is returned in language_issues; preview shows it and the PDF refuses it."""
    _check_doc(req.doc_type)
    lang = req.doc_language
    keys = doc_keys(req.doc_type)
    values = {k: st.value for k, st in req.fields.items() if st.value and k in keys}
    if req.place.strip():
        values["_place"] = req.place.strip()
    if req.office == "other" and (req.office_other or "").strip():
        values["_office"] = req.office_other.strip()
    notes: dict[str, list[str]] = {}
    out = dict(values)
    if llm.available():
        try:
            out, notes = llm.finalize(req.doc_type, req.spoken_language, lang, values)
        except llm.LLMUnavailable as e:  # never block the writer: fall back to the built-in translator
            log.warning("finalize fell back to the built-in translator: %s", e)
            notes = {"_": ["AI translation was unavailable. Values were translated where possible; "
                           "check the fields marked as not in the document language."]}
    for k, v in list(out.items()):  # built-in translator: demo mode, and a safety net after the model
        new, note = doclang.demo_translate(k, v, lang)
        if new != v:
            out[k] = new
            if note:
                notes.setdefault(k, []).append(note)
    place, office_other = out.pop("_place", req.place), out.pop("_office", req.office_other)
    issues = doclang.language_issues(keys, lang, out, place, office_other)
    if issues and not llm.available():
        notes.setdefault("_", []).append(
            f"Local mode: the built-in translator could not put {len(issues)} value(s) into "
            f"{doclang.LANG_NAME[lang]}. They are marked below: rewrite them in {doclang.LANG_NAME[lang]}, or tick "
            "\"Keep these values as written\". (An optional OpenAI key adds full translation.)")
    return FinalizeResponse(doc_fields=out, notes=notes, mode=_mode(), place=place,  # type: ignore[arg-type]
                            office_other=office_other, language_issues=issues)


def _render(req: DocumentRequest):
    _check_doc(req.doc_type)
    return render.render_html(req.doc_type, req.doc_language, req.office, req.office_other, req.place, req.date,
                              req.doc_fields)


def _language_issues(req: DocumentRequest) -> dict[str, str]:
    office_other = req.office_other if req.office == "other" else None
    return doclang.language_issues(doc_keys(req.doc_type), req.doc_language, req.doc_fields, req.place, office_other)


@app.post("/api/preview")
def preview(req: DocumentRequest):
    html_str, ident = _render(req)
    return {"html": html_str, "doc_id": ident, "language_issues": _language_issues(req)}


@app.post("/api/pdf")
def pdf(req: DocumentRequest):
    """Print-ready PDF. Refused unless the citizen confirmed AND the writer approved (enforced here, not only in the UI)."""
    _check_doc(req.doc_type)
    if not (req.citizen_confirmed and req.writer_approved):
        raise HTTPException(409, detail={"code": "APPROVAL_REQUIRED",
                                         "message": "The citizen must confirm the read-back and the petition writer must approve."})
    need = required_keys(req.doc_type)
    missing = [k for k in need if not (req.doc_fields.get(k) or "").strip()]
    if missing:
        raise HTTPException(409, detail={"code": "MISSING_FIELDS", "message": "Required fields are empty", "fields": missing})
    unconfirmed = [k for k in need if req.statuses.get(k) != "CONFIRMED"]
    if unconfirmed:
        raise HTTPException(409, detail={"code": "UNCONFIRMED_FIELDS", "message": "Some fields are not confirmed",
                                         "fields": unconfirmed})
    issues = _language_issues(req)
    if issues and not req.allow_mixed_language:  # one document, one language: never print a mixed document silently
        raise HTTPException(409, detail={"code": "MIXED_LANGUAGE",
                                         "message": f"Some values are not in {doclang.LANG_NAME[req.doc_language]}",
                                         "fields": list(issues), "issues": issues})
    html_str, ident = _render(req)
    try:
        data = render.render_pdf(html_str)
    except (ImportError, OSError) as e:  # WeasyPrint's Pango/GTK libraries are missing (e.g. Windows without Docker)
        log.warning("PDF engine unavailable: %s", e)
        raise HTTPException(503, detail={
            "code": "PDF_ENGINE_UNAVAILABLE", "doc_id": ident,
            "message": "The PDF engine is not installed on this computer. The document is approved: print it "
                       "from the browser instead (choose \"Save as PDF\" as the printer)."})
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{ident}.pdf"', "X-Document-Id": ident,
                             "Access-Control-Expose-Headers": "X-Document-Id, Content-Disposition"})
