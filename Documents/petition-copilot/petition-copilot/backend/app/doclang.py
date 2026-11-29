"""One document, one language.

* `language_issues` checks every value that goes into the document (fields, place, office) and reports any value
  that is not written in the document language. Allowed: digits, identifiers / acronyms in capitals (PAN, MG),
  punctuation. Not allowed: Kannada or Latin words in a Hindi document, Devanagari or Latin words in a Kannada
  document, Indic script in an English document. Preview reports the issues; PDF refuses until they are fixed or
  the writer explicitly accepts them (e.g. an official name that must stay as written).
* `demo_translate` is the no-API-key translator. It is deliberately limited and never guesses:
    - a phrase table of every sample-story value and common document names, aligned en / hi / kn
    - an address glossary (village, taluk, district, house number, known places) applied word by word; a value is
      translated only if every word is known
    - "Month YYYY" dates
    - Devanagari <-> Kannada transliteration of personal names (the two scripts are parallel Unicode blocks)
  Anything else is left as captured and reported by `language_issues`, so the writer can fix it.
"""
import re
import unicodedata
from typing import Optional

from .docs import FIELDS

_KN = re.compile(r"[ಀ-೿]")
_DEV = re.compile(r"[ऀ-ॿ]")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z']*")
_ZW = re.compile(r"[​-‍﻿]")
LANG_NAME = {"en": "English", "hi": "Hindi", "kn": "Kannada"}
_NO_TEXT_TYPES = ("number", "phone", "choice")


# --------------------------------------------------------------------------- validation
def value_issue(doc_lang: str, value: str, ftype: str = "text") -> Optional[str]:
    """None if the value fits a document in doc_lang, else a short explanation."""
    if not value or ftype in _NO_TEXT_TYPES:
        return None
    found = []
    if doc_lang != "kn" and _KN.search(value):
        found.append("Kannada")
    if doc_lang != "hi" and _DEV.search(value):
        found.append("Hindi")
    if doc_lang != "en":
        # capitals-only tokens (PAN, MG, PIN) are identifiers; any other Latin word is English text
        words = [w for w in _LATIN_WORD.findall(value) if not (w.isupper() and len(w) <= 6)]
        if words:
            found.append("English")
    if not found:
        return None
    return f"Not in {LANG_NAME[doc_lang]}: contains {' and '.join(found)} text. Translate it, or edit it by hand."


def language_issues(doc_type_keys: list[str], doc_lang: str, doc_fields: dict[str, str], place: str = "",
                    office_other: Optional[str] = None) -> dict[str, str]:
    out = {}
    for k in doc_type_keys:
        msg = value_issue(doc_lang, doc_fields.get(k) or "", FIELDS[k]["type"])
        if msg:
            out[k] = msg
    if (msg := value_issue(doc_lang, place or "")):
        out["_place"] = msg
    if (msg := value_issue(doc_lang, office_other or "")):
        out["_office"] = msg
    return out


# --------------------------------------------------------------------------- demo translation tables
# Whole values (sentences, names, document names). Every row says the same facts in en / hi / kn.
_PHRASES = [
    # people in the sample stories
    ("Ramesh Kumar", "रमेश कुमार", "ರಮೇಶ್ ಕುಮಾರ್"),
    ("Ramesha K", "रमेशा के", "ರಮೇಶ ಕೆ"),
    ("Sunita Devi", "सुनीता देवी", "ಸುನೀತಾ ದೇವಿ"),
    ("Sunita Kumari", "सुनिता कुमारी", "ಸುನಿತಾ ಕುಮಾರಿ"),
    ("Lakshmi Devi", "लक्ष्मी देवी", "ಲಕ್ಷ್ಮಿ ದೇವಿ"),
    ("Venkatappa", "वेंकटप्पा", "ವೆಂಕಟಪ್ಪ"),
    ("Mahesh Gowda", "महेश गौड़ा", "ಮಹೇಶ್ ಗೌಡ"),
    # documents
    ("Aadhaar card", "आधार कार्ड", "ಆಧಾರ್ ಕಾರ್ಡ್"),
    ("PAN card", "पैन कार्ड", "ಪ್ಯಾನ್ ಕಾರ್ಡ್"),
    ("ration card", "राशन कार्ड", "ಪಡಿತರ ಚೀಟಿ"),
    ("voter ID card", "मतदाता पहचान पत्र", "ಮತದಾರರ ಗುರುತಿನ ಚೀಟಿ"),
    ("school certificate", "स्कूल प्रमाणपत्र", "ಶಾಲಾ ಪ್ರಮಾಣಪತ್ರ"),
    ("birth certificate", "जन्म प्रमाणपत्र", "ಜನನ ಪ್ರಮಾಣಪತ್ರ"),
    ("passport", "पासपोर्ट", "ಪಾಸ್ಪೋರ್ಟ್"),
    ("driving licence", "ड्राइविंग लाइसेंस", "ಚಾಲನಾ ಪರವಾನಗಿ"),
    # purposes
    ("passport application", "पासपोर्ट आवेदन", "ಪಾಸ್ಪೋರ್ಟ್ ಅರ್ಜಿ"),
    ("for opening a bank account", "बैंक खाता खोलने के लिए", "ಬ್ಯಾಂಕ್ ಖಾತೆ ತೆರೆಯಲು"),
    ("gas connection", "गैस कनेक्शन", "ಗ್ಯಾಸ್ ಸಂಪರ್ಕ"),
    # addresses written as one phrase in the samples
    ("Gandhi Nagar, Tumakuru", "गांधी नगर, तुमकूरु", "ತುಮಕೂರಿನ ಗಾಂಧಿ ನಗರ"),
    # complaints / requests
    ("Request to repair the street light on the village road", "गाँव की सड़क पर स्ट्रीट लाइट ठीक करवाने हेतु",
     "ಗ್ರಾಮದ ರಸ್ತೆಯ ಬೀದಿ ದೀಪ ಸರಿಪಡಿಸುವ ಬಗ್ಗೆ"),
    ("There has been no street light on our village road for three months and it is dangerous at night",
     "हमारे गाँव की सड़क पर तीन महीने से स्ट्रीट लाइट बंद है और रात में खतरा रहता है",
     "ನಮ್ಮ ಗ್ರಾಮದ ರಸ್ತೆಯಲ್ಲಿ ಮೂರು ತಿಂಗಳಿಂದ ಬೀದಿ ದೀಪ ಇಲ್ಲ, ರಾತ್ರಿ ಅಪಾಯವಾಗುತ್ತದೆ"),
    ("I request that it be fixed", "कृपया इसे ठीक करवाइए", "ದಯವಿಟ್ಟು ಇದನ್ನು ಸರಿಪಡಿಸಿ"),
    ("There is no streetlight in our village", "हमारे गाँव में स्ट्रीट लाइट नहीं है", "ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಇಲ್ಲ"),
    ("The street light in our village is not working", "हमारे गाँव में सड़क की लाइट खराब है",
     "ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ"),
    ("There is no street light on our village road", "हमारे गाँव की सड़क पर स्ट्रीट लाइट नहीं है",
     "ನಮ್ಮ ರಸ್ತೆಯಲ್ಲಿ ಬೀದಿ ದೀಪ ಇಲ್ಲ"),
    ("The drainage near my house is blocked", "मेरे घर के पास की नाली बंद है", "ನನ್ನ ಮನೆಯ ಬಳಿಯ ಚರಂಡಿ ಕಟ್ಟಿಕೊಂಡಿದೆ"),
]

# Address words and place names, matched word by word (longest first). Extra spellings after the first per language.
_GLOSSARY = [
    (["house number", "house no", "door number"], ["मकान नंबर", "मकान नं"], ["ಮನೆ ಸಂಖ್ಯೆ"]),
    (["village"], ["गाँव", "गांव", "ग्राम"], ["ಗ್ರಾಮ"]),
    (["taluk", "taluka", "tehsil"], ["तहसील", "तालुक", "तालुका"], ["ತಾಲ್ಲೂಕು", "ತಾಲೂಕು"]),
    (["district"], ["ज़िला", "जिला"], ["ಜಿಲ್ಲೆ"]),
    (["ward"], ["वार्ड"], ["ವಾರ್ಡ್"]),
    (["road"], ["रोड"], ["ರಸ್ತೆ"]),
    (["street"], ["गली"], ["ಬೀದಿ"]),
    (["Gandhi Nagar"], ["गांधी नगर", "गाँधी नगर"], ["ಗಾಂಧಿ ನಗರ"]),
    (["MG Road"], ["एमजी रोड"], ["ಎಂಜಿ ರಸ್ತೆ"]),
    (["Tumakuru", "Tumkur"], ["तुमकूरु", "तुमकुर"], ["ತುಮಕೂರು"]),
    (["Kodihalli"], ["कोडिहल्ली"], ["ಕೋಡಿಹಳ್ಳಿ"]),
    (["Channapatna"], ["चन्नपटना"], ["ಚನ್ನಪಟ್ಟಣ"]),
    (["Ramanagara"], ["रामनगर"], ["ರಾಮನಗರ"]),
    (["Hosakote"], ["होसकोटे"], ["ಹೊಸಕೋಟೆ"]),
    (["Bengaluru Rural"], ["बेंगलुरु ग्रामीण"], ["ಬೆಂಗಳೂರು ಗ್ರಾಮಾಂತರ"]),
    (["Bengaluru", "Bangalore"], ["बेंगलुरु", "बैंगलोर"], ["ಬೆಂಗಳೂರು"]),
    (["Mysuru", "Mysore"], ["मैसूरु", "मैसूर"], ["ಮೈಸೂರು"]),
    (["Jaipur"], ["जयपुर"], ["ಜೈಪುರ"]),
    (["Karnataka"], ["कर्नाटक"], ["ಕರ್ನಾಟಕ"]),
]

_MONTHS = [
    (["january", "jan"], "जनवरी", "ಜನವರಿ"), (["february", "feb"], "फ़रवरी", "ಫೆಬ್ರವರಿ"),
    (["march", "mar"], "मार्च", "ಮಾರ್ಚ್"), (["april", "apr"], "अप्रैल", "ಏಪ್ರಿಲ್"), (["may"], "मई", "ಮೇ"),
    (["june", "jun"], "जून", "ಜೂನ್"), (["july", "jul"], "जुलाई", "ಜುಲೈ"), (["august", "aug"], "अगस्त", "ಆಗಸ್ಟ್"),
    (["september", "sep", "sept"], "सितंबर", "ಸೆಪ್ಟೆಂಬರ್"), (["october", "oct"], "अक्टूबर", "ಅಕ್ಟೋಬರ್"),
    (["november", "nov"], "नवंबर", "ನವೆಂಬರ್"), (["december", "dec"], "दिसंबर", "ಡಿಸೆಂಬರ್"),
]
_IDX = {"en": 0, "hi": 1, "kn": 2}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", _ZW.sub("", s or ""))
    return re.sub(r"\s+", " ", s).strip().strip(".।!?").strip().casefold()


_PHRASE_LOOKUP: dict[str, tuple] = {}
for _row in _PHRASES:
    for _v in _row:
        _PHRASE_LOOKUP[_norm(_v)] = _row

_GLOSS_LOOKUP: dict[str, tuple] = {}
for _row in _GLOSSARY:
    for _forms in _row:
        for _f in _forms:
            _GLOSS_LOOKUP[_norm(_f)] = _row
_GLOSS_MAX = max(len(k.split()) for k in _GLOSS_LOOKUP)


def _end_punct(lang: str) -> str:
    return "।" if lang == "hi" else "."


def _phrase(value: str, lang: str) -> Optional[str]:
    row = _PHRASE_LOOKUP.get(_norm(value))
    return row[_IDX[lang]] if row else None


def _translate_sentences(value: str, lang: str) -> Optional[str]:
    """Every sentence must be in the phrase table, or the whole value is left alone."""
    parts = [p for p in re.split(r"(?<=[.।!?])\s+", value.strip()) if p.strip()]
    if not parts:
        return None
    out = []
    for p in parts:
        t = _phrase(p, lang)
        if t is None:
            return None
        ended = bool(re.search(r"[.।!?]\s*$", p))
        out.append(t + (_end_punct(lang) if ended else ""))
    return " ".join(out)


def _month_year(value: str, lang: str) -> Optional[str]:
    v = _norm(value)
    year = re.search(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)", v)
    if not year:
        return None
    rest = v[:year.start()] + " " + v[year.end():]
    words = [re.sub(r"(ಯಿಂದ|ರಿಂದ|ಇಂದ)$", "", w) for w in re.split(r"[\s,]+", rest) if w]
    words = [w for w in words if w and w not in ("ರ", "से", "since", "from")]
    if not words:
        return {"en": year.group(1), "hi": year.group(1), "kn": year.group(1)}[lang]
    if len(words) != 1:
        return None
    for en, hi, kn in _MONTHS:
        if words[0] in en or words[0] == _norm(hi) or words[0] == _norm(kn):
            y = year.group(1)
            return {"en": f"{en[0].title()} {y}", "hi": f"{hi} {y}", "kn": f"{y} ರ {kn}"}[lang]
    return None


def clean_address(value: str) -> str:
    """'I live at X in Y and the PIN is 562160' -> 'X, Y, 562160' (English phrasing only; facts unchanged)."""
    v = value.strip().rstrip(".।")
    v, n1 = re.subn(r"^(?:i\s+(?:live|stay|reside)\s+(?:at|in)|my\s+address\s+is)\s+", "", v, flags=re.I)
    v, n2 = re.subn(r"\s*,?\s+(?:and\s+)?(?:the\s+|my\s+)?pin(?:\s*code)?\s*(?:is|:|-)\s*(?=\d)", ", ", v, flags=re.I)
    if not (n1 or n2):  # a plain address is left exactly as written
        return value
    v = re.sub(r"\s+(?:in|at)\s+", ", ", v, flags=re.I)  # spoken sentence: "X in Y" -> "X, Y"
    return re.sub(r"\s*,\s*(,\s*)*", ", ", v).strip(" ,")


def _glossary(value: str, lang: str) -> Optional[str]:
    """Translate an address-like value word by word; None if any word is unknown."""
    v = clean_address(unicodedata.normalize("NFC", _ZW.sub("", value)))
    segments = [s.strip() for s in re.split(r"[,;]", v) if s.strip()]
    if not segments:
        return None
    out_segments = []
    for seg in segments:
        tokens = seg.split()
        i, out = 0, []
        while i < len(tokens):
            tok = tokens[i]
            if re.fullmatch(r"[\d/\-#.]+", tok) or (tok.isupper() and len(tok) <= 6 and tok.isalpha()):
                out.append(tok)
                i += 1
                continue
            for n in range(min(_GLOSS_MAX, len(tokens) - i), 0, -1):
                row = _GLOSS_LOOKUP.get(_norm(" ".join(tokens[i:i + n])))
                if row:
                    out.append(row[_IDX[lang]][0])
                    i += n
                    break
            else:
                return None
        out_segments.append(" ".join(out))
    return ", ".join(out_segments)


# --------------------------------------------------------------------------- Devanagari <-> Kannada names
_KN_TO_DEV_SPECIAL = {0x0C8E: 0x090F, 0x0C92: 0x0913, 0x0CC6: 0x0947, 0x0CCA: 0x094B, 0x0CB1: 0x0930,
                      0x0CDE: 0x0933}
_DEV_TO_KN_SPECIAL = {0x0949: 0x0CCA, 0x0911: 0x0C92, 0x0945: 0x0CC6, 0x090D: 0x0C8E, 0x0901: 0x0C82}
_DEV_VIRAMA, _KN_VIRAMA = "्", "್"


def _valid(cp: int) -> bool:
    try:
        unicodedata.name(chr(cp))
        return True
    except ValueError:
        return False


def transliterate_name(value: str, lang: str) -> Optional[str]:
    """Kannada <-> Devanagari for personal names. None if the value is not purely in the other Indic script."""
    v = _ZW.sub("", value)
    src = "kn" if _KN.search(v) else "hi" if _DEV.search(v) else None
    if src is None or src == lang or lang == "en" or _LATIN_WORD.search(v):
        return None
    if (src == "kn" and _DEV.search(v)) or (src == "hi" and _KN.search(v)):
        return None
    out = []
    for ch in v:
        cp = ord(ch)
        if src == "kn" and 0x0C80 <= cp <= 0x0CFF:
            new = _KN_TO_DEV_SPECIAL.get(cp, cp - 0x0C80 + 0x0900)
        elif src == "hi" and 0x0900 <= cp <= 0x097F:
            if cp == 0x093C:  # nukta: no Kannada equivalent for names
                continue
            new = _DEV_TO_KN_SPECIAL.get(cp, cp - 0x0900 + 0x0C80)
        else:
            out.append(ch)
            continue
        if not _valid(new):
            return None
        out.append(chr(new))
    text = "".join(out)
    words = []
    for w in text.split(" "):
        if src == "kn" and w.endswith(_DEV_VIRAMA):  # ಮಹೇಶ್ -> महेश (Hindi drops the final halant)
            w = w[:-1]
        elif src == "hi" and w and 0x0C95 <= ord(w[-1]) <= 0x0CB9 and len(w) > 2:  # कुमार -> ಕುಮಾರ್
            w = w + _KN_VIRAMA
        words.append(w)
    return " ".join(words)


# --------------------------------------------------------------------------- entry point
def demo_translate(key: str, value: str, lang: str) -> tuple[str, Optional[str]]:
    """(value for a document in `lang`, note or None). Unchanged if it cannot be translated reliably."""
    ftype = FIELDS.get(key, {}).get("type", "text")
    if value and ftype == "address" and _LATIN_WORD.search(value):
        value = clean_address(value)  # the template already says "residing at": keep only the address
    if not value or value_issue(lang, value, ftype) is None:
        return value, None
    t = _translate_sentences(value, lang)  # whole value or sentence by sentence, keeping the full stops
    if t is not None:
        return t, None
    if key == "residing_since" and (t := _month_year(value, lang)):
        return t, None
    if ftype in ("address", "text") and (t := _glossary(value, lang)):
        return t, None
    if ftype == "name" and (t := transliterate_name(value, lang)):
        return t, "Spelling transliterated automatically. Please check it."
    return value, None
