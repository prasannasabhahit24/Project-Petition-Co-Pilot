"""Core case logic: merge extracted values into fields, validate, pick the next question, build the read-back."""
import re
from typing import Optional

import regex  # grapheme-aware splitting for spelling out names

from . import config, detect, llm, samples
from .docs import ACKS, FIELDS, HELP_INTRO, MESSAGES, doc_keys, required_keys
from .models import (ExtractRequest, FieldsResponse, FieldState, Question, ReadbackLine, ReadbackRequest,
                     ReadbackResponse, RefreshRequest)
from .validate import ascii_digits, cross_validate, validate_field

# --------------------------------------------------------------------------- demo-mode extraction
_RELATION_WORDS = [  # longest / most specific first (Kannada "ಮಗಳು" contains "ಮಗ")
    ("D/o", ["daughter", "ಮಗಳು", "पुत्री", "बेटी"]),
    ("W/o", ["wife", "ಪತ್ನಿ", "ಹೆಂಡತಿ", "पत्नी", "बीवी"]),
    ("S/o", ["son", "ಮಗ", "पुत्र", "बेटा"]),
]


# Simple, conservative patterns for free speech in demo mode. Anything not matched is asked as a follow-up;
# nothing is guessed. Values found this way get a lower confidence, so they are flagged "Unsure" and read back.
_SENT = re.compile(r"(?<=[.?!।])\s+|\n+")
_NAME_RES = [
    re.compile(r"\bmy name is\s+([^.,;!?]+?)(?=\s+(?:and|i|from|s/o|d/o|w/o|son|daughter|wife)\b|[.,;!?]|$)", re.I),
    re.compile(r"मेरा नाम\s+([^.,।!?]+?)\s+है"),
    re.compile(r"\bmera naam\s+([^.,;!?]+?)\s+hai\b", re.I),
    re.compile(r"ನನ್ನ ಹೆಸರು\s+([^.,।!?]+?)(?=\s*(?:[.,।!?]|ಆಗಿದೆ|ಎಂದು|$))"),
    re.compile(r"\bnanna hesaru\s+([^.,;!?]+?)(?=\s+(?:nanu|naanu|nanage|nange)\b|[.,;!?]|$)", re.I),
]
_AGE_RES = [
    re.compile(r"\b(\d{1,3})\s*(?:years?|yrs?)\s*old\b", re.I),
    re.compile(r"\b(?:aged?|age is)\s*(?:about\s*)?(\d{1,3})\b", re.I),
    re.compile(r"(?:उम्र|आयु)\s*(?:है\s*)?(\d{1,3})"),
    re.compile(r"(\d{1,3})\s*(?:साल|वर्ष)\s*(?:का|की|के)(?=\s|[.,।]|$)"),
    re.compile(r"ವಯಸ್ಸು\s*(\d{1,3})"),
    re.compile(r"(\d{1,3})\s*ವರ್ಷ(?:ದ|\s*ವಯಸ್ಸು)"),
]
_PHONE_RE = re.compile(r"(?<!\d)((?:\+?91[\s-]?)?[6-9](?:[\s-]?\d){9})(?!\d)")
_ADDR_RES = [
    re.compile(r"\bI (?:live|stay|reside) (?:at|in)\s+(.+?)(?=[.;!?]|$)", re.I),
    re.compile(r"(?:मैं|हम)\s+(.+?)\s+में\s+(?:रहता|रहती|रहते)"),
    re.compile(r"(?:ನಾನು|ನಾವು)\s+(.+?)(?:ದಲ್ಲಿ|ನಲ್ಲಿ|ಯಲ್ಲಿ|ರಲ್ಲಿ)\s+ವಾಸ"),
]
_SINCE_RES = [
    re.compile(r"\bsince\s+((?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+)?\d{4})", re.I),
    re.compile(r"((?:\S+\s+)?\d{4})\s+से\s+(?:यहाँ|यहां|इस)"),
    re.compile(r"(\d{4}\s*ರ\s*\S+?)(?:ಯಿಂದ|ರಿಂದ|ಇಂದ)\s"),
]
# "I want to submit a complaint" is intent, not part of the problem description.
_INTENT_RE = re.compile(
    r"\b(i (want|would like|need|wish)|help me|please help)\b.*\b(complaint|application|letter|petition|complain)\b"
    r"|(शिकायत|आवेदन|अर्जी|पत्र)\s*(लिखनी|लिखना|करनी|करना|देनी|देना|दर्ज)"
    r"|(ದೂರು|ಅರ್ಜಿ|ಪತ್ರ)\s*(ಸಲ್ಲಿಸ|ನೀಡ|ಕೊಡ|ಬರೆ|ಬೇಕು)",
    re.I,
)


def _first(res: list, text: str) -> Optional[str]:
    for r in res:
        m = r.search(text)
        if m:
            return m.group(1).strip(" ,")
    return None


def demo_story_fields(doc_type: str, text: str) -> list[dict]:
    """Free speech without an API key: pick out only what simple patterns can find with confidence."""
    keys = set(doc_keys(doc_type))
    t = ascii_digits(text)
    found: dict[str, str] = {}
    if (v := _first(_NAME_RES, t)) and len(v.split()) <= 5:
        found["full_name"] = v
    if "age" in keys and (v := _first(_AGE_RES, t)):
        found["age"] = v
    if "phone" in keys and (m := _PHONE_RE.search(t)):
        found["phone"] = m.group(1)
    if "address" in keys and (v := _first(_ADDR_RES, t)) and len(v.split()) <= 20:
        found["address"] = v
    if "residing_since" in keys and (v := _first(_SINCE_RES, t)):
        found["residing_since"] = v
    if "request_details" in keys:
        problem = [s.strip() for s in _SENT.split(text.strip()) if s.strip()
                   and not _INTENT_RE.search(s) and not any(r.search(s) for r in _NAME_RES)
                   and not any(r.search(s) for r in _ADDR_RES) and not _PHONE_RE.search(ascii_digits(s))
                   and not any(r.search(ascii_digits(s)) for r in _AGE_RES)
                   and not detect.requested_doc_language(s)]
        if problem:
            found["request_details"] = " ".join(problem)
            found["subject"] = problem[0].rstrip(".।!?")  # the citizen's own first sentence; the writer can edit it
    return [{"key": k, "value": v, "confidence": 0.7, "source_quote": v if v in text else None}
            for k, v in found.items() if k in keys]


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
        elif req.focus_field in ("full_name", "address", "age", "phone", "residing_since"):
            # a full sentence ("I live at X", "मेरा नाम X है"): keep just X; a bare answer is used as said
            hit = next((f["value"] for f in demo_story_fields(req.doc_type, text) if f["key"] == req.focus_field), None)
            value = hit or text
        return ([{"key": req.focus_field, "value": value, "confidence": 0.9, "source_quote": text}] if value else []), None
    if req.mode == "story":
        return demo_story_fields(req.doc_type, req.utterance), (
            "Demo mode: no OPENAI_API_KEY is set, so free speech is only scanned for simple details (name, age, "
            "phone, address, the problem in the citizen's own words). The rest is asked as questions. "
            "Add an API key for full extraction.")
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
                  followups_done: int, ack: Optional[str] = None) -> tuple[Optional[Question], str]:
    need = missing_required(doc_type, fields)
    if not need:
        return None, "complete"
    if followups_done >= config.MAX_FOLLOWUPS:
        return None, "limit"
    for k in need:  # fixed per-document order
        if k not in asked:
            return Question(key=k, text=FIELDS[k]["q"][lang], label=FIELDS[k]["label"][lang], ack=ack), "ask"
    return None, "nothing_askable"


def _response(doc_type: str, lang: str, fields: dict[str, FieldState], updated: list[str],
              asked: list[str], followups_done: int, notice: Optional[str] = None, ack: Optional[str] = None,
              switched: bool = False, skipped: bool = False) -> FieldsResponse:
    q, reason = next_question(doc_type, lang, fields, asked, followups_done, ack)
    return FieldsResponse(
        fields=fields, updated_keys=updated, next_question=q, question_reason=reason,  # type: ignore[arg-type]
        missing_required=missing_required(doc_type, fields),
        mode="live" if llm.available() else "demo", notice=notice,
        language=lang, language_switched=switched, skipped=skipped,  # type: ignore[arg-type]
    )


def help_intro(doc_type: str, lang: str, story: str) -> str:
    kind = "complaint" if doc_type == "govt_application" and detect.is_complaint(story) else doc_type
    return HELP_INTRO[kind][lang]


def refresh(req: RefreshRequest) -> FieldsResponse:
    fields = _blank_fields(req.doc_type, req.fields)
    revalidate(req.doc_type, fields)
    return _response(req.doc_type, req.language, fields, [], req.asked_keys, req.followups_done)


def extract(req: ExtractRequest) -> FieldsResponse:
    fields = _blank_fields(req.doc_type, req.fields)
    notice = None
    lang, switched = req.language, False
    if req.auto_language:  # the citizen may switch language mid-conversation: follow them
        focus_type = FIELDS[req.focus_field]["type"] if req.focus_field in FIELDS else None
        new = detect.switch_language(lang, req.utterance, focus_type, req.mode)
        if new:
            lang, switched = new, True  # type: ignore[assignment]

    skipped = req.mode == "answer" and detect.is_skip(req.utterance)
    if skipped:  # "skip" / "not applicable": never write the word itself into the field
        found = []
    elif llm.available():
        found = llm.extract(
            req.doc_type, lang, req.utterance, req.mode, req.focus_field,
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
    if req.mode == "story":
        ack = help_intro(req.doc_type, lang, req.utterance)
    elif skipped:
        ack = MESSAGES["skipped"][lang]
    elif req.mode == "answer" and updated:
        ack = ACKS[lang][req.followups_done % len(ACKS[lang])]
    else:
        ack = None
    return _response(req.doc_type, lang, fields, updated, req.asked_keys, req.followups_done, notice, ack,
                     switched, skipped)


def detect_story(text: str, mode: str = "story") -> dict:
    """Language, document type and requested document language of what the citizen said."""
    lang, lconf = detect.detect_language(text)
    if mode == "doc_choice":
        doc = detect.parse_doc_choice(text)
        dconf = 0.9 if doc else 0.0
    else:
        doc, dconf = detect.detect_doc_type(text)
    if (doc is None or lang is None) and llm.available():
        try:  # live mode: let the model settle what the keywords could not
            guess = llm.classify(text)
            if doc is None and guess.get("doc_type"):
                doc, dconf = guess["doc_type"], 0.7
            if lang is None and guess.get("language"):
                lang, lconf = guess["language"], 0.7
        except llm.LLMUnavailable:
            pass
    return dict(language=lang, language_confidence=lconf, doc_type=doc, doc_type_confidence=dconf,
                doc_language_requested=detect.requested_doc_language(text), complaint=detect.is_complaint(text),
                mode="live" if llm.available() else "demo")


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
