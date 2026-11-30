"""Core case logic: merge extracted values into fields, validate, pick the next question, build the read-back."""
import logging
import re
from typing import Optional

import regex  # grapheme-aware splitting for spelling out names

from . import config, detect, llm, samples
from .docs import ACKS, FIELDS, HELP_INTRO, MESSAGES, doc_keys, required_keys
from .models import (ExtractRequest, FieldsResponse, FieldState, Question, ReadbackLine, ReadbackRequest,
                     ReadbackResponse, RefreshRequest)
from .validate import ascii_digits, cross_validate, validate_field

log = logging.getLogger("petition.service")

# --------------------------------------------------------------------------- demo-mode extraction
_RELATION_WORDS = [  # longest / most specific first (Kannada "ಮಗಳು" contains "ಮಗ")
    ("D/o", ["daughter", "ಮಗಳು", "पुत्री", "बेटी"]),
    ("W/o", ["wife", "husband", "ಪತ್ನಿ", "ಹೆಂಡತಿ", "ಗಂಡ", "ಪತಿ", "पत्नी", "बीवी", "पति"]),  # "my husband": W/o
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


# Document names a citizen typically compares (name mismatch). Matched spans are kept exactly as spoken.
_DOC_EN = (r"(?:aadhaa?r|adhaa?r|pan|passport|ration|voter(?:\s+id)?|election|driving\s+licen[cs]e|"
           r"(?:school\s+(?:leaving\s+|transfer\s+)?|birth\s+|caste\s+|income\s+)certificate|sslc|marks?\s*card|"
           r"(?:bank\s+)?pass\s?book)(?:\s+(?:card|certificate))?")
_DOC_HI = (r"(?:आधार|पैन|पासपोर्ट|राशन|वोटर(?:\s+आईडी)?|मतदाता\s+पहचान\s+पत्र|ड्राइविंग\s+लाइसेंस|"
           r"(?:स्कूल|जन्म|जाति|आय)\s+प्रमाण\s?पत्र|मार्कशीट|अंकपत्र|(?:बैंक\s+)?पासबुक)(?:\s+(?:कार्ड|प्रमाणपत्र))?")
_DOC_KN = (r"(?:ಆಧಾರ್|ಪ್ಯಾನ್|ಪಾಸ್‌?ಪೋರ್ಟ್|ರೇಷನ್|ಪಡಿತರ\s+ಚೀಟಿ|ಮತದಾರರ\s+ಗುರುತಿನ\s+ಚೀಟಿ|ಓಟರ್\s+ಐಡಿ|"
           r"ಡ್ರೈವಿಂಗ್\s+ಲೈಸೆನ್ಸ್|(?:ಶಾಲಾ|ಜನನ|ಜಾತಿ|ಆದಾಯ)\s+ಪ್ರಮಾಣ\s?ಪತ್ರ|ಎಸ್‌?ಎಸ್‌?ಎಲ್‌?ಸಿ|ಅಂಕಪಟ್ಟಿ|"
           r"(?:ಬ್ಯಾಂಕ್\s+)?ಪಾಸ್‌?ಬುಕ್)(?:\s*ಕಾರ್ಡ(?:್|ಿ))?")
_DOC_ANY = re.compile(f"{_DOC_EN}|{_DOC_HI}|{_DOC_KN}", re.I)
_NAME_STOP = r"(?=\s+(?:and|but|in|on|while|whereas)\b|[.,;!?।]|$)"
# "In my Aadhaar card it is Ravi K", "आधार में मेरा नाम रवि के लिखा है", "ಆಧಾರ್‌ನಲ್ಲಿ ನನ್ನ ಹೆಸರು ರವಿ ಕೆ ಎಂದು ಇದೆ".
# Speech recognition writes the Kannada case ending as a separate word ("ಆಧಾರ್ ಕಾರ್ಡ್ ನಲ್ಲಿ"): allowed.
_VARIANT_RES = [
    re.compile(rf"\b(?:in|on)\s+(?:my\s+|the\s+)?(?P<doc>{_DOC_EN})\s*,?\s*(?:(?:my|the)\s+name\s+)?"
               rf"(?:it\s+is|it's|is\s+written\s+as|is\s+spelt|is\s+spelled|is|says|reads|shows|as)\s+(?P<name>[^.,;!?।]+?){_NAME_STOP}",
               re.I),
    re.compile(rf"(?P<name>(?:[A-Z][\w.]*\s+){{1,5}}?)(?:in|on)\s+(?:my\s+|the\s+)?(?P<doc>{_DOC_EN})\b"),
    re.compile(rf"(?P<doc>{_DOC_HI})\s*(?:में|मे|पर)\s+(?:मेरा\s+)?नाम\s+(?P<name>[^,।.!?]+?)\s+(?:लिखा\s+(?:हुआ\s+)?)?(?:है|हैं)"),
    re.compile(rf"(?P<doc>{_DOC_EN})\s*(?:mein|me|par)\s+(?:mera\s+)?naam\s+(?P<name>[^,.!?]+?)\s+(?:likha\s+)?hai\b", re.I),
    re.compile(rf"(?P<doc>{_DOC_KN})[‌\s]?(?:ನಲ್ಲಿ|ದಲ್ಲಿ|ಯಲ್ಲಿ|ಲ್ಲಿ)\s+(?:ನನ್ನ\s+)?ಹೆಸರು\s+(?P<name>[^,।.!?]+?)\s*"
               r"(?:ಎಂದು\s*)?(?:ಇದೆ|ಬರೆದಿದೆ|ಬರೆಯಲಾಗಿದೆ|ಆಗಿದೆ)"),
    # the second half of "in A it is X, but in B it is Y" usually drops the word "name": then "written" is needed
    # ("ಪ್ಯಾನ್ ಕಾರ್ಡ್‌ನಲ್ಲಿ ಆರ್ ಕುಮಾರ್ ಎಂದು ಇದೆ", "पैन कार्ड में आर कुमार लिखा है", "PAN card mein R Kumar likha hai")
    re.compile(rf"(?P<doc>{_DOC_KN})[‌\s]?(?:ನಲ್ಲಿ|ದಲ್ಲಿ|ಯಲ್ಲಿ|ಲ್ಲಿ)\s+(?P<name>[^,।.!?]+?)\s+ಎಂದು\s*"
               r"(?:ಇದೆ|ಬರೆದಿದೆ|ಬರೆಯಲಾಗಿದೆ)"),
    re.compile(rf"(?P<doc>{_DOC_HI})\s*(?:में|मे|पर)\s+(?P<name>[^,।.!?]+?)\s+लिखा\s+(?:हुआ\s+)?(?:है|हैं)"),
    re.compile(rf"(?P<doc>{_DOC_EN})\s*(?:mein|me|par)\s+(?P<name>[^,.!?]+?)\s+likha\s+hai\b", re.I),
]
# "I am the son of Ramesh Gowda", "मैं रमेश का बेटा हूँ", "ನಾನು ರಾಮಪ್ಪ ಅವರ ಮಗ".
_PARENT_RES = [
    re.compile(r"\b(?P<rel>son|daughter|wife)\s+of\s+(?:mr\.?\s+|shri\s+|sri\s+|late\s+)?"
                rf"(?P<name>[^.,;!?]+?)(?=\s+(?:and|i|my|aged?)\b|[.,;!?]|$)", re.I),
    re.compile(r"\bmy\s+(?P<rel>father|husband)(?:'s)?\s+(?:name\s+)?is\s+(?:mr\.?\s+|shri\s+|sri\s+|late\s+)?"
                r"(?P<name>[^.,;!?]+?)(?=\s+(?:and|i|my)\b|[.,;!?]|$)", re.I),
    re.compile(r"(?:मैं\s+)?(?:श्री\s+)?(?P<name>[^,।.!?]+?)\s+(?:का|की|के)\s+(?P<rel>बेटा|बेटी|पुत्र|पुत्री|पत्नी)(?=\s|[,।.!?]|$)"),
    re.compile(r"(?:मेरे\s+)?(?P<rel>पिता|पिताजी|पति)\s+का\s+नाम\s+(?:श्री\s+)?(?P<name>[^,।.!?]+?)\s+है"),
    re.compile(r"(?:ನಾನು\s+)?(?:ಶ್ರೀ\s+)?(?P<name>[^,।.!?]+?)\s*(?:ಅವರ|ರವರ)?\s+(?P<rel>ಮಗಳು|ಮಗ|ಪತ್ನಿ|ಹೆಂಡತಿ)(?=\s|[,।.!?]|$)"),
    re.compile(r"(?:ನನ್ನ\s+)?(?P<rel>ತಂದೆಯ|ತಂದೆ|ಗಂಡನ|ಪತಿಯ)\s+ಹೆಸರು\s+(?:ಶ್ರೀ\s+)?(?P<name>[^,।.!?]+?)(?=\s*(?:ಆಗಿದೆ|ಎಂದು|[.,।!?]|$))"),
]
_REL_CODE = {"son": "S/o", "daughter": "D/o", "wife": "W/o", "husband": "W/o",
             "बेटा": "S/o", "पुत्र": "S/o", "बेटी": "D/o", "पुत्री": "D/o", "पत्नी": "W/o", "पति": "W/o",
             "ಮಗ": "S/o", "ಮಗಳು": "D/o", "ಪತ್ನಿ": "W/o", "ಹೆಂಡತಿ": "W/o", "ಗಂಡನ": "W/o", "ಪತಿಯ": "W/o"}
# Lead-ins around a bare answer: "It is Ravi K." -> "Ravi K", "रवि के है" -> "रवि के", "ರವಿ ಕೆ ಆಗಿದೆ" -> "ರವಿ ಕೆ".
_LEAD_IN = re.compile(r"^(?:(?:it\s+is|it's|its|that\s+is|that's|this\s+is|the\s+name\s+is|"
                      r"my\s+(?:full\s+)?name\s+is|(?:full\s+)?name\s+is|i\s+am|i'm|yes,?|"
                      r"मेरा\s+(?:पूरा\s+)?नाम|ನನ್ನ\s+(?:ಪೂರ್ಣ\s+)?ಹೆಸರು|मैं|मै|ನಾನು|main|naanu|nanu)\s+)+", re.I)
# a name answer ends where the next clause starts: "Ravi Kumar, son of Mohan Kumar", "रवि कुमार है, मैं ..."
_NAME_END = re.compile(r"[,;।]|\s+(?:son\s+of|daughter\s+of|wife\s+of|[sdw]/o)\b", re.I)
_NAME_END_AFTER_LEAD_IN = re.compile(r"\s+(?:and|but)\b", re.I)  # only after "my name is ...": not a guess
_TRAIL = re.compile(r"\s*(?:है|हैं|हूँ|हूं|ಆಗಿದೆ|ಎಂದು\s+ಇದೆ|ಇದೆ|ಅಂತ|ಅಂತಾ|ಎಂದು)?\s*[.।!?]*\s*$")
# a respectful word after a name is not part of it: "रवि कुमार जी", "ರವಿ ಕುಮಾರ್ ಅವರು", "Ravi ji"
_HONORIFIC_AFTER = re.compile(r"\s+(?:जी|ji|ಅವರು)\s*[.।!?]*\s*$", re.I)


def _spelled(name: str) -> str:
    """A name spelled letter by letter ("R A V I", "R. A. V. I.") -> "Ravi". Said and then spelled
    ("Ravi, R A V I"): the spelling. Anything else is returned as it is."""
    toks = [t for t in re.split(r"[\s,.\-]+", name) if t]
    letters = []
    for t in reversed(toks):  # the trailing letter-by-letter part
        if len(t) == 1 and t.isalpha() and t.isascii():
            letters.insert(0, t)
        else:
            break
    if len(letters) < 2:
        return name
    return "".join(letters).capitalize()


# "the name is different" describes the problem; it is not a name
_NOT_A_NAME = re.compile(r"(?:^|\s)(?:different|wrong|not\s+same|mismatch|alag|galat|अलग|भिन्न|गलत|ग़लत|"
                         r"ಬೇರೆ|ವಿಭಿನ್ನ|ತಪ್ಪು|ತಪ್ಪಾಗಿ)(?:\s|$|-)", re.I)


def _clean_name(v: str) -> str:
    v = re.sub(r"^(?:and|but|it\s+is|it's)\s+", "", v.strip(" ,"), flags=re.I)
    v = re.sub(r"(?:ನವರ|ರವರ|ಅವರ)$", "", v)  # "ರಾಮಪ್ಪನವರ" (Ramappa's) -> "ರಾಮಪ್ಪ"
    v = v.strip(" ,")
    return "" if _NOT_A_NAME.search(v) else v


def name_variants(text: str) -> list[tuple[str, str, int, int]]:
    """(document, name, start, end) for each "name as written in document" the citizen said, in spoken order."""
    out: list[tuple[str, str, int, int]] = []
    for r in _VARIANT_RES:
        for m in r.finditer(text):
            name = _clean_name(m.group("name"))
            overlaps = any(m.start() < e and s < m.end() for _, _, s, e in out)
            if name and len(name.split()) <= 5 and not overlaps:
                out.append((m.group("doc").strip(), name, m.start(), m.end()))
    return sorted(out, key=lambda t: t[2])


_VARIANT_SLOTS = [("name_variant_a", "document_a"), ("name_variant_b", "document_b")]


def _assign_variants(pairs: list, keys: set, existing: dict[str, Optional[str]],
                     focus: Optional[str]) -> dict[str, str]:
    """Map (document, name) pairs onto the first / second document slots of the selected document type.

    Two pairs fill both slots in the order spoken. One pair goes to the slot being asked about, or the slot whose
    document it names, or the first empty slot. If that contradicts the other slot's document, nothing is filled
    (the citizen is asked again rather than a value being put in the wrong place)."""
    slots = [s for s in _VARIANT_SLOTS if s[0] in keys and s[1] in keys]
    if not slots or not pairs:
        return {}
    same = lambda a, b: bool(a and b) and a.casefold().replace(" card", "") == b.casefold().replace(" card", "")
    if len(pairs) >= 2:
        chosen = list(zip(slots, pairs))
    else:
        doc, name = pairs[0][0], pairs[0][1]
        by_doc = [s for s in slots if same(existing.get(s[1]), doc)]
        by_focus = [s for s in slots if focus in s]
        if by_focus and by_doc and by_doc[0] != by_focus[0]:
            return {}  # "first document" asked, but they named the second one: ambiguous
        pick = (by_focus or by_doc or [s for s in slots if not existing.get(s[0])] or [None])[0]
        if pick is None:
            return {}
        chosen = [(pick, pairs[0])]
    out = {}
    for (name_key, doc_key), (doc, name, *_) in chosen:
        out[name_key], out[doc_key] = name, doc
    return out


def parent_relation(text: str) -> tuple[Optional[str], Optional[str]]:
    """(father / husband name, relation code) from a sentence; either may be None."""
    for r in _PARENT_RES:
        m = r.search(text)
        if m:
            name = _clean_name(m.group("name"))
            rel = _REL_CODE.get(m.group("rel").lower())
            return (name if name and len(name.split()) <= 5 else None), rel
    return None, None


def _structured_details(doc_type: str, text: str, existing: dict[str, Optional[str]],
                        focus: Optional[str]) -> tuple[dict[str, str], str]:
    """Name variants and father / relation found in text. Returns (values, text with those parts removed)."""
    keys = set(doc_keys(doc_type))
    found: dict[str, str] = {}
    pairs = name_variants(text)
    found.update(_assign_variants(pairs, keys, existing, focus))
    for *_, s, e in reversed(pairs):  # so "my name is X in Aadhaar" is not also read as the full name
        text = text[:s] + " . " + text[e:]
    if "father_or_spouse_name" in keys or "relation" in keys:
        for sent in _SENT.split(text):
            parent, rel = parent_relation(sent)
            if parent and "father_or_spouse_name" in keys:
                found.setdefault("father_or_spouse_name", parent)
            if rel and "relation" in keys:
                found.setdefault("relation", rel)
    return found, text


def parent_relation(text: str) -> tuple[Optional[str], Optional[str]]:
    """(father / husband name, relation code) from a sentence; either may be None."""
    for r in _PARENT_RES:
        m = r.search(text)
        if m:
            name = _clean_name(m.group("name"))
            rel = _REL_CODE.get(m.group("rel").lower())
            return (name if name and len(name.split()) <= 5 else None), rel
    return None, None


def _first(res: list, text: str) -> Optional[str]:
    for r in res:
        m = r.search(text)
        if m:
            return m.group(1).strip(" ,")
    return None


def demo_story_fields(doc_type: str, text: str, existing: Optional[dict[str, Optional[str]]] = None,
                      focus: Optional[str] = None) -> list[dict]:
    """Free speech without an API key: pick out only what simple patterns can find with confidence."""
    keys = set(doc_keys(doc_type))
    found, rest = _structured_details(doc_type, text, existing or {}, focus)
    t = ascii_digits(rest)
    if (v := _first(_NAME_RES, t)) and len(v.split()) <= 5:
        found["full_name"] = v
    if "age" in keys and (v := _first(_AGE_RES, t)):
        found["age"] = v
    if "phone" in keys and (m := _PHONE_RE.search(t)):
        found["phone"] = m.group(1)
    elif "phone" in keys and len(valid := [r for r in number_runs(rest) if _valid_phone(r)]) == 1:
        found["phone"] = valid[0]  # said digit by digit, in any of the three languages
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


def _relation_code(text: str) -> Optional[str]:
    low = text.lower().replace("ಗಂಡು", "")  # "ಗಂಡು ಮಗ" (a male child) is not "ಗಂಡ" (husband)
    words = set(re.findall(r"\w+", low))
    for code, options in _RELATION_WORDS:
        # whole words for English ("person" is not "son"); Indic words also inside a phrase ("ಮಗಳು")
        if any((w in words) if w.isascii() else (w in low) for w in options):
            return code
    return None


def _bare(text: str) -> str:
    """A short answer without its lead-in: "It is Ravi K." -> "Ravi K"."""
    return _TRAIL.sub("", _HONORIFIC_AFTER.sub("", _TRAIL.sub("", _LEAD_IN.sub("", text.strip())))).strip(" ,")


# Numbers said as words. Recognisers usually write digits, but a phone number said digit by digit often comes back
# as words ("nine eight double four ..."), and an age sometimes does ("forty two").
# Each language's own words, the English digit words as a Hindi / Kannada recogniser writes them ("ज़ीरो", "ನೈನ್":
# people often say phone digits in English whatever language they speak), and romanised Hindi / Kannada (what an
# English recogniser writes for them).
_DIGIT_WORDS = {
    "zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9,
    "शून्य": 0, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6, "छै": 6,
    "सात": 7, "आठ": 8, "नौ": 9,
    "ज़ीरो": 0, "जीरो": 0, "वन": 1, "टू": 2, "थ्री": 3, "फोर": 4, "फ़ोर": 4, "फाइव": 5, "फ़ाइव": 5, "सिक्स": 6,
    "सेवन": 7, "एट": 8, "एइट": 8, "नाइन": 9,
    "ಸೊನ್ನೆ": 0, "ಶೂನ್ಯ": 0, "ಒಂದು": 1, "ಎರಡು": 2, "ಮೂರು": 3, "ನಾಲ್ಕು": 4, "ಐದು": 5, "ಆರು": 6, "ಏಳು": 7, "ಎಂಟು": 8,
    "ಒಂಬತ್ತು": 9, "ಒಂಭತ್ತು": 9,
    "ಜೀರೋ": 0, "ಝೀರೋ": 0, "ಒನ್": 1, "ಟೂ": 2, "ತ್ರೀ": 3, "ಥ್ರೀ": 3, "ಫೋರ್": 4, "ಫೈವ್": 5, "ಸಿಕ್ಸ್": 6, "ಸೆವೆನ್": 7,
    "ಸೆವನ್": 7, "ಎಯ್ಟ್": 8, "ಏಟ್": 8, "ಎಟ್": 8, "ನೈನ್": 9,
    "shunya": 0, "sunya": 0, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chhah": 6, "che": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9,
    "sonne": 0, "ondu": 1, "eradu": 2, "yeradu": 2, "mooru": 3, "muru": 3, "naalku": 4, "nalku": 4, "aidu": 5,
    "aidhu": 5, "aaru": 6, "aru": 6, "elu": 7, "yelu": 7, "entu": 8, "ombattu": 9, "ombhattu": 9,
}
# Also ordinary English words: they count as a digit only next to another number ("do" in "I do not know" is not 2)
_WEAK_DIGIT_WORDS = {"oh", "do", "teen", "sat", "che", "ath", "aru"}
_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
          "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
         "ninety": 90}
_REPEAT = {"double": 2, "triple": 3, "dabal": 2, "दबल": 2, "डबल": 2, "ट्रिपल": 3, "ಡಬಲ್": 2, "ಟ್ರಿಪಲ್": 3}


def spoken_digits(text: str) -> str:
    """Runs of number words -> digits: "nine eight double four" -> "9844", "forty two" -> "42".
    Anything else in the text is left as it is."""
    out, run, value, rep = [], [], None, 1

    def flush():
        nonlocal run, value
        if run:
            out.append("".join(run))
        elif value is not None:
            out.append(str(value))
        run, value = [], None

    for tok in re.split(r"(\s+|-)", text):
        w = tok.strip().lower().strip(".,")
        if not w or tok.isspace() or tok == "-":
            if not (run or value is not None):
                out.append(tok)
            continue
        if w in _REPEAT:
            rep = _REPEAT[w]
        elif w in _DIGIT_WORDS and value is not None and value % 10 == 0 and value >= 20 and not run:
            value += _DIGIT_WORDS[w]  # "forty two"
        elif w in _DIGIT_WORDS:
            if value is not None:
                flush()
            run.append(str(_DIGIT_WORDS[w]) * rep)
            rep = 1
        elif w in _TENS or w in _TEENS:
            flush()
            value = _TENS.get(w) or _TEENS.get(w)
        elif w == "hundred" and (run or value is not None):
            base = int("".join(run)) if run else value
            run, value = [], base * 100
        else:
            flush()
            if out and not out[-1].isspace():
                out.append(" ")
            out.append(tok)
            rep = 1
    flush()
    return "".join(out).strip()


def number_runs(text: str) -> list[str]:
    """The groups of digits in what was said, digits and number words alike, in order. A group is broken by any
    other word, so "nine eight four four five <unclear word> six seven eight nine zero" is two groups: a word that
    could not be read never just disappears from the middle of a phone number. "+91 98445 67890" is one group."""
    runs: list[str] = []
    cur: list[str] = []
    weak_only = True
    tens: Optional[int] = None
    rep = 1

    def close():
        nonlocal cur, weak_only, tens
        if tens is not None:
            cur.append(str(tens))
        if cur and not (weak_only and len(cur) == 1):  # a lone "do" / "oh" is an ordinary word
            runs.append("".join(cur))
        cur, weak_only, tens = [], True, None

    for tok in re.split(r"[\s,]+|(?<=\S)-(?=\S)", ascii_digits(text)):
        w = tok.strip().lower().strip(".;:!?।()\"'")
        if not w:
            continue
        if w.lstrip("+").isdigit():
            if tens is not None:
                cur.append(str(tens))
                tens = None
            cur.append(w.lstrip("+"))
            weak_only = False
        elif w in _REPEAT:
            rep = _REPEAT[w]
        elif w in _DIGIT_WORDS:
            d = _DIGIT_WORDS[w]
            if tens is not None and rep == 1 and d:  # "forty two"
                cur.append(str(tens + d))
                tens = None
            else:
                if tens is not None:
                    cur.append(str(tens))
                    tens = None
                cur.append(str(d) * rep)
            rep = 1
            weak_only = weak_only and w in _WEAK_DIGIT_WORDS
        elif w in _TENS or w in _TEENS:
            if tens is not None:
                cur.append(str(tens))
            tens = _TENS.get(w) or _TEENS.get(w)
            if w in _TEENS:
                cur.append(str(tens))
                tens = None
            weak_only = False
        else:
            close()
            rep = 1
    close()
    return runs


def _valid_phone(d: str) -> bool:
    return not validate_field("phone", d)[1]


def phone_from_speech(text: str) -> Optional[str]:
    """The phone number in an answer, as digits, or None when it cannot be told for certain (nothing said as a
    number, or several separate groups of digits, none of which alone is a valid mobile number). Never joins
    groups across a word it could not read, and never fills in a digit."""
    runs = number_runs(text)
    if len(runs) == 1:
        return runs[0]  # validation flags it if it is not a full mobile number
    valid = [r for r in runs if _valid_phone(r)]
    return valid[0] if len(valid) == 1 else None  # "98445 67890, and I am 42": the one valid number


def _demo_answer(doc_type: str, focus: str, text: str, existing: dict[str, Optional[str]]) -> list[dict]:
    """The citizen answered the question about `focus`. The reply may also carry other details: they are filled
    too (but never over a value that is already there; extract() enforces that). If the reply does not clearly
    give the asked value, the asked field is left empty so the question is asked again instead of guessed."""
    ftype = FIELDS[focus]["type"]
    if ftype == "phone":  # read as a number whatever the conversation language, never as words
        phone = phone_from_speech(text)
        extra = {f["key"]: f["value"] for f in demo_story_fields(doc_type, text, existing, focus)
                 if f["key"] not in ("subject", "request_details", focus)}
        out = [{"key": focus, "value": phone, "confidence": 0.9, "source_quote": text}] if phone else []
        return out + [{"key": k, "value": v, "confidence": 0.7, "source_quote": v if v in text else None}
                      for k, v in extra.items() if not existing.get(k)]
    if ftype == "number":
        text = spoken_digits(text)
    extra = {f["key"]: f["value"] for f in demo_story_fields(doc_type, text, existing, focus)
             if f["key"] not in ("subject", "request_details") or f["key"] == focus}
    value: Optional[str] = extra.pop(focus, None)
    if not value:
        if ftype == "choice":
            value = _relation_code(text) if focus == "relation" else None
        elif ftype == "name":
            said = text.strip()
            rest = _LEAD_IN.sub("", said)
            head = _NAME_END.split(rest, 1)[0]
            if rest != said:  # "my name is Ravi Kumar and I live in ..."
                head = _NAME_END_AFTER_LEAD_IN.split(head, 1)[0]
            bare = _spelled(_bare(head))
            # a long sentence is not a name, and names have no digits ("I am 42 years old" to "your name?"):
            # leave it empty and ask again rather than store a wrong value
            value = bare if bare and len(bare.split()) <= 5 and not re.search(r"\d", bare) else None
        elif focus in ("document_a", "document_b"):
            m = _DOC_ANY.search(text)
            value = m.group(0).strip() if m else _bare(text)
        elif ftype in ("text", "number"):
            value = _bare(text) or text
        else:  # address, longtext: as said
            value = text
    out = [{"key": focus, "value": value, "confidence": 0.9, "source_quote": text}] if value else []
    out += [{"key": k, "value": v, "confidence": 0.7, "source_quote": v if v in text else None}
            for k, v in extra.items() if not existing.get(k)]
    return out


# How people name a field when correcting it, besides its label ("the name should be ...", "the phone is ...").
# No bare "number" / "नंबर" (it would catch "house number"). The bare word for "name" is used only when the
# sentence is not about the father / husband, so "my father's name is X" never changes the citizen's own name.
_CORRECTION_ALIASES = {
    "full_name": ["name", "my name", "the name", "नाम", "मेरा नाम", "ಹೆಸರು", "ನನ್ನ ಹೆಸರು"],
    "father_or_spouse_name": ["father's name", "father name", "husband's name", "husband name", "पिता का नाम",
                              "पति का नाम", "ತಂದೆಯ ಹೆಸರು", "ಗಂಡನ ಹೆಸರು", "ಪತಿಯ ಹೆಸರು"],
    "phone": ["phone", "phone number", "mobile", "mobile no", "contact number", "फ़ोन नंबर", "फोन नंबर", "मोबाइल",
              "ಫೋನ್ ನಂಬರ್", "ಮೊಬೈಲ್", "ಮೊಬೈಲ್ ನಂಬರ್"],
}
_NOT_OWN_NAME = re.compile(r"father|husband|पिता|पति|ತಂದೆ|ಗಂಡ|ಪತಿ", re.I)


def _demo_correction(doc_type: str, text: str, existing: dict[str, Optional[str]]) -> list[dict]:
    """Read-back correction without a known field: "change the address to X", "पता X कर दीजिए",
    "ವಿಳಾಸವನ್ನು X ಎಂದು ಬದಲಾಯಿಸಿ". The field is found by its label in any of the three languages."""
    keys = doc_keys(doc_type)
    names = [(lbl, k) for k in keys for lbl in FIELDS[k]["label"].values()]
    for k, aliases in _CORRECTION_ALIASES.items():
        if k in keys:
            names += [(a, k) for a in aliases
                      if not (k == "full_name" and _NOT_OWN_NAME.search(text))]
    labels = sorted(names, key=lambda t: -len(t[0]))
    for lbl, k in labels:
        core = re.escape(lbl.split(" (")[0])
        for pat in (rf"\bchange\s+(?:the\s+|my\s+)?{core}\s+(?:to|as)\s+(?P<v>.+)",
                    rf"\b{core}\s+(?:should\s+be|is)\s+(?P<v>.+)",
                    rf"{core}\s+(?:को\s+)?(?P<v>.+?)\s+(?:कर\s+दीजिए|कर\s+दें|करें|कीजिए|है)",
                    rf"{core}(?:ವನ್ನು|ನ್ನು)?\s+(?P<v>.+?)\s+(?:ಎಂದು\s+)?(?:ಬದಲಾಯಿಸಿ|ಮಾಡಿ|ಆಗಿದೆ)"):
            m = re.search(pat, text, re.I)
            if m and (v := m.group("v").strip(" .।")):
                return _demo_answer(doc_type, k, v, {**existing, k: None})
    return [{**f, "confidence": 0.7} for f in demo_story_fields(doc_type, text, existing)]


def _demo_extract(req: ExtractRequest) -> tuple[list[dict], Optional[str]]:
    """No API key: canned fields for the built-in samples; typed/spoken answers go straight into the asked field."""
    if req.mode == "story" and req.sample_id:
        return samples.canned_extraction(req.sample_id), None
    existing = {k: s.value for k, s in req.fields.items()}
    if req.mode in ("answer", "correction") and req.focus_field in FIELDS:
        return _demo_answer(req.doc_type, req.focus_field, req.utterance.strip(), existing), None
    if req.mode == "correction":
        return _demo_correction(req.doc_type, req.utterance.strip(), existing), None
    if req.mode == "story":
        return demo_story_fields(req.doc_type, req.utterance), (
            "Local mode: free speech is scanned on this computer for the details it can recognise (name, age, "
            "phone, address, names on documents, father / husband, the problem in the citizen's own words). "
            "Anything else is asked as a question.")
    return [], None


# --------------------------------------------------------------------------- personal details stay as said
_ZW = re.compile(r"[​-‍﻿]")  # zero-width joiners (Kannada / Hindi typing)


def _norm_text(s: str) -> str:
    s = _ZW.sub("", s or "").casefold()
    s = regex.sub(r"[^\w\s\p{M}]", " ", s)  # punctuation; Indic vowel signs and viramas (\p{M}) are kept
    return re.sub(r"\s+", " ", s).strip()


def grounded(ftype: str, value: Optional[str], utterance: str) -> bool:
    """Is this value really in what the citizen said? Checked for names and phone numbers from the AI model:
    a name must appear in the transcript as it was said (same words, same script: never translated or
    transliterated, never a guessed alternative), spelled letter by letter included; a phone number's digits must
    all have been said, in digits or number words of any of the three languages (none added). Other fields are
    reworded by design and not checked here."""
    if not value:
        return False
    if ftype == "name":
        v, u = _norm_text(value), _norm_text(utterance)
        return bool(v) and (v in u or v.replace(" ", "") in u.replace(" ", ""))
    if ftype == "phone":
        d = re.sub(r"\D", "", ascii_digits(value))
        # within ONE group of digits that was said: a number joined across an unclear word does not count
        return bool(d) and any(d in run for run in number_runs(utterance))
    return True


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
    # "what?", "please repeat", "hmm": not an answer. Nothing is written; the question is asked again.
    unanswered = req.mode == "answer" and detect.is_non_answer(req.utterance)
    if skipped or unanswered:  # never write the words themselves into the field
        found = []
    elif llm.available():
        try:
            found = llm.extract(
                req.doc_type, lang, req.utterance, req.mode, req.focus_field,
                existing={k: s.value for k, s in fields.items()},
                locked=[k for k, s in fields.items() if s.locked],
            )
        except llm.LLMUnavailable as e:  # key rejected, no credits, offline: carry on with the local logic
            log.warning("extraction fell back to local mode: %s", e)
            found, _ = _demo_extract(req)
            notice = ("The AI service is not reachable right now, so the built-in local extraction was used. "
                      "Nothing is lost; check the fields on the right.")
    else:
        found, notice = _demo_extract(req)

    updated: list[str] = []
    stt_low = req.stt_confidence is not None and req.stt_confidence < config.STT_LOW_CONFIDENCE
    from_model = llm.available() and not notice  # the local extraction takes values from the words themselves
    for item in found:
        k = item["key"]
        if k not in fields:
            continue
        if from_model and not grounded(FIELDS[k]["type"], item["value"], req.utterance):
            log.info("extraction: %s not taken, it is not in what was said", k)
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
    # The asked field is still empty (or invalid) after a real answer, and the client has not given up on it
    # (it is not in asked_keys): the same question comes next, introduced as a clarification.
    focus_open = (req.mode == "answer" and not skipped and req.focus_field in fields
                  and req.focus_field in missing_required(req.doc_type, fields)
                  and req.focus_field not in req.asked_keys)
    if focus_open:  # only say "let me ask again" if that really is the next question
        nq, _ = next_question(req.doc_type, lang, fields, req.asked_keys, req.followups_done)
        focus_open = bool(nq and nq.key == req.focus_field)
    if req.mode == "story":
        ack = help_intro(req.doc_type, lang, req.utterance)
    elif skipped:
        ack = MESSAGES["skipped"][lang]
    elif focus_open:
        ftype = FIELDS[req.focus_field]["type"]
        ack = MESSAGES["clarify_name" if ftype == "name" else
                       "clarify_number" if ftype in ("phone", "number") else "clarify"][lang]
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
