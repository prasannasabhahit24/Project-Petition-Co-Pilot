"""Core case logic: merge extracted values into fields, validate, pick the next question, build the read-back."""
import re
from typing import Optional

import regex  # grapheme-aware splitting for spelling out names

from . import config, llm, samples
from .docs import DOC_TYPES, FIELDS, MESSAGES, doc_keys, required_keys
from .models import (ExtractRequest, FieldsResponse, FieldState, Question, ReadbackLine, ReadbackRequest,
                     ReadbackResponse, RefreshRequest)
from .validate import cross_validate, validate_field

# --------------------------------------------------------------------------- demo-mode extraction
_RELATION_WORDS = [  # longest / most specific first (Kannada "ಮಗಳು" contains "ಮಗ")
    ("D/o", ["daughter", "ಮಗಳು", "पुत्री", "बेटी"]),
    ("W/o", ["wife", "ಪತ್ನಿ", "ಹೆಂಡತಿ", "पत्नी", "बीवी"]),
    ("S/o", ["son", "ಮಗ", "पुत्र", "बेटा"]),
]


def _demo_extract(req: ExtractRequest) -> tuple[list[dict], Optional[str]]:
    """No API key: canned fields for the built-in samples; typed/spoken answers go straight into the asked field."""
    if req.mode == "story" and req.sample_id:
        return samples.canned_extraction(req.sample_id), None
    if req.mode in ("answer", "correction") and req.focus_field in FIELDS:
        text = req.utterance.strip()
        value = text
        if req.focus_field == "relation":
            low = text.lower()
            value = next((code for code, words in _RELATION_WORDS if any(w in low for w in words)), "")
        return ([{"key": req.focus_field, "value": value, "confidence": 0.9, "source_quote": text}] if value else []), None
    if req.mode == "story":
        return [], ("Demo mode: no OPENAI_API_KEY is set, so free speech cannot be analysed. "
                    "Use a sample story, or answer the questions one by one. Add an API key for full extraction.")
    return [], None


# --------------------------------------------------------------------------- field maintenance
def _blank_fields(doc_type: str, given: dict[str, FieldState]) -> dict[str, FieldState]:
    out = {}
    for k in doc_keys(doc_type):
        st = given.get(k, FieldState()).model_copy(deep=True)
        if not st.value:
            st.value, st.status = None, "MISSING"
        out[k] = st
    return out


def revalidate(doc_type: str, fields: dict[str, FieldState]) -> None:
    for k, st in fields.items():
        if st.value:
            v, issues, notes = validate_field(FIELDS[k]["type"], st.value)
            st.value, st.issues, st.notes = v, issues, notes
            st.low_confidence = st.low_confidence or bool(issues)
            if st.status == "MISSING":
                st.status = "UNCONFIRMED"
        else:
            st.issues, st.notes, st.status = [], [], "MISSING"
    cross_validate(doc_type, fields)


def missing_required(doc_type: str, fields: dict[str, FieldState]) -> list[str]:
    return [k for k in required_keys(doc_type) if fields[k].status == "MISSING" or fields[k].issues]


def next_question(doc_type: str, lang: str, fields: dict[str, FieldState], asked: list[str],
                  followups_done: int) -> tuple[Optional[Question], str]:
    need = missing_required(doc_type, fields)
    if not need:
        return None, "complete"
    if followups_done >= config.MAX_FOLLOWUPS:
        return None, "limit"
    for k in need:  # fixed per-document order
        if k not in asked:
            return Question(key=k, text=FIELDS[k]["q"][lang], label=FIELDS[k]["label"][lang]), "ask"
    return None, "nothing_askable"


def _response(doc_type: str, lang: str, fields: dict[str, FieldState], updated: list[str],
              asked: list[str], followups_done: int, notice: Optional[str] = None) -> FieldsResponse:
    q, reason = next_question(doc_type, lang, fields, asked, followups_done)
    return FieldsResponse(
        fields=fields, updated_keys=updated, next_question=q, question_reason=reason,  # type: ignore[arg-type]
        missing_required=missing_required(doc_type, fields),
        mode="live" if llm.available() else "demo", notice=notice,
    )


def refresh(req: RefreshRequest) -> FieldsResponse:
    fields = _blank_fields(req.doc_type, req.fields)
    revalidate(req.doc_type, fields)
    return _response(req.doc_type, req.language, fields, [], req.asked_keys, req.followups_done)


def extract(req: ExtractRequest) -> FieldsResponse:
    fields = _blank_fields(req.doc_type, req.fields)
    notice = None
    if llm.available():
        found = llm.extract(
            req.doc_type, req.language, req.utterance, req.mode, req.focus_field,
            existing={k: s.value for k, s in fields.items()},
            locked=[k for k, s in fields.items() if s.locked],
        )
    else:
        found, notice = _demo_extract(req)

    updated: list[str] = []
    stt_low = req.stt_confidence is not None and req.stt_confidence < config.STT_LOW_CONFIDENCE
    for item in found:
        k = item["key"]
        if k not in fields:
            continue
        st = fields[k]
        if st.locked:  # the writer's edit always wins
            continue
        may_overwrite = (not st.value) or req.mode == "correction" or k == req.focus_field
        if not may_overwrite:
            continue
        value, issues, notes = validate_field(FIELDS[k]["type"], item["value"])
        if not value or value == st.value:
            continue
        st.value, st.issues, st.notes = value, issues, notes
        st.confidence = float(item.get("confidence", 0.5))
        st.source_quote = item.get("source_quote")
        st.low_confidence = st.confidence < config.LOW_CONFIDENCE_THRESHOLD or stt_low or bool(issues)
        st.status = "UNCONFIRMED"  # every value must be confirmed aloud at read-back
        updated.append(k)

    revalidate(req.doc_type, fields)
    followups = req.followups_done
    return _response(req.doc_type, req.language, fields, updated, req.asked_keys, followups, notice)


# --------------------------------------------------------------------------- read-back
def _spell(value: str) -> str:
    words = value.split()
    return ", ".join(" ".join(regex.findall(r"\X", w)) for w in words)


_RELATION_SPOKEN = {
    "en": {"S/o": "son", "D/o": "daughter", "W/o": "wife"},
    "hi": {"S/o": "पुत्र", "D/o": "पुत्री", "W/o": "पत्नी"},
    "kn": {"S/o": "ಮಗ", "D/o": "ಮಗಳು", "W/o": "ಪತ್ನಿ"},
}


def spoken_value(key: str, value: str, low_conf: bool, lang: str = "en") -> str:
    spec = FIELDS[key]
    s = value
    if key == "relation":  # "D/o" would be read out as "D slash o"
        return _RELATION_SPOKEN[lang].get(value, value)
    if spec["type"] == "name" and low_conf:
        return _spell(value)  # uncertain name: spell it out so the citizen can check it
    if spec["digits"]:
        s = re.sub(r"\d{3,}", lambda m: " ".join(m.group()), s)  # 562114 -> 5 6 2 1 1 4
    return s


def readback(req: ReadbackRequest) -> ReadbackResponse:
    lang = req.language
    lines = []
    for k in doc_keys(req.doc_type):
        st = req.fields.get(k)
        if not st or not st.value:
            continue
        if req.only_keys is not None and k not in req.only_keys:
            continue
        spoken = spoken_value(k, st.value, st.low_confidence, lang)
        lines.append(ReadbackLine(key=k, label=FIELDS[k]["label"][lang], value=st.value, spoken=spoken))
    intro = MESSAGES["updated_readback" if req.only_keys is not None else "intro_readback"][lang]
    body = " ".join(f"{ln.label}: {ln.spoken}." for ln in lines)
    return ReadbackResponse(text=f"{intro} {body} {MESSAGES['is_correct'][lang]}", lines=lines)
