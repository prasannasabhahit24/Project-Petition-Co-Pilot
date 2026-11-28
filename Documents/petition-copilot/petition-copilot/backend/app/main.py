import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from . import config, llm, render, service
from .docs import (DOC_TYPES, FIELDS, LANGS, MESSAGES, NO_WORDS, OFFICES, SPEECH_LANG, YES_WORDS, doc_keys,
                   required_keys)
from .models import (DocumentRequest, ExtractRequest, FieldsResponse, FinalizeRequest, FinalizeResponse,
                     ReadbackRequest, ReadbackResponse, RefreshRequest)
from .samples import SAMPLES

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("petition")

app = FastAPI(title="Petition Co-Pilot API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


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
    out = {"status": "ok", "mode": _mode(), "model": config.OPENAI_MODEL if llm.available() else None}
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
    _check_doc(req.doc_type)
    values = {k: st.value for k, st in req.fields.items() if st.value and k in doc_keys(req.doc_type)}
    notes: dict[str, list[str]] = {}
    out = dict(values)
    if llm.available():
        try:
            out, notes = llm.finalize(req.doc_type, req.spoken_language, req.doc_language, values)
        except llm.LLMUnavailable as e:  # never block the writer: keep the citizen's own wording
            log.warning("finalize fell back to original wording: %s", e)
            notes = {"_": ["AI re-wording was unavailable, so the wording is as captured. Please edit as needed."]}
    elif req.spoken_language != req.doc_language:
        notes = {"_": ["Demo mode: values are not translated into the document language. Edit them or set an API key."]}
    return FinalizeResponse(doc_fields=out, notes=notes, mode=_mode())  # type: ignore[arg-type]


def _render(req: DocumentRequest):
    _check_doc(req.doc_type)
    return render.render_html(req.doc_type, req.doc_language, req.office, req.office_other, req.place, req.date,
                              req.doc_fields)


@app.post("/api/preview")
def preview(req: DocumentRequest):
    html_str, ident = _render(req)
    return {"html": html_str, "doc_id": ident}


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
    html_str, ident = _render(req)
    data = render.render_pdf(html_str)
    return Response(content=data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{ident}.pdf"', "X-Document-Id": ident,
                             "Access-Control-Expose-Headers": "X-Document-Id, Content-Disposition"})
