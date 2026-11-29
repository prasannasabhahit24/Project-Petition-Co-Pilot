"""Deterministic language / document-type / intent detection (works in demo mode, no API key needed).

* Language: by script (Kannada, Devanagari, Latin). Latin text is checked for romanised Hindi / Kannada
  ("mera naam ... hai", "nanna hesaru ...") and for English function words. A Latin string with no such
  evidence (a bare name, an address, a number) is "unknown", so a short answer never flips the language.
* Document type: keyword scoring over en / hi / kn (and common romanised words). A tie or no hit is
  "unknown", and the caller asks the citizen which document they need.
* Requested document language: "write it in Hindi", "ಕನ್ನಡದಲ್ಲಿ ಬರೆಯಿರಿ", ...
* Skip phrases: "skip", "छोड़ें", "ಬಿಡಿ", ...
"""
import re
from typing import Optional

_KN = re.compile(r"[ಀ-೿]")
_DEV = re.compile(r"[ऀ-ॿ]")
_LAT = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[A-Za-z']+")

_EN_WORDS = {
    "i", "my", "me", "mine", "we", "our", "us", "you", "your", "the", "a", "an", "is", "am", "are", "was", "were",
    "be", "been", "in", "on", "at", "of", "for", "to", "and", "but", "or", "there", "this", "that", "it", "its",
    "not", "have", "has", "had", "want", "need", "please", "with", "from", "since", "live", "living", "name",
    "village", "complaint", "application", "street", "light", "working", "problem", "written", "son", "daughter",
    "wife", "years", "old", "would", "like", "help", "do", "does", "did", "no", "yes", "can", "will", "here",
}
_HI_ROMAN = {
    "hai", "hain", "mera", "meri", "mere", "mujhe", "hamare", "hamara", "hamari", "humare", "humara", "gaon",
    "gaav", "gav", "naam", "nahi", "nahin", "kripya", "chahiye", "karna", "karni", "karo", "raha", "rahi",
    "rehta", "rehti", "rahta", "rahti", "mein", "aur", "liye", "kyunki", "sadak", "bijli", "pani", "shikayat",
    "likhna", "likhni", "ghar", "wala", "wali", "kya", "hoon", "hun", "tha", "thi", "bhi", "lekin", "ko", "se",
    "ka", "ki", "ke", "khatarnak", "kharab", "batti", "beta", "beti", "patni", "pita", "umar", "saal",
}
_KN_ROMAN = {
    "nanna", "nanu", "naanu", "nange", "nanage", "namma", "nimma", "hesaru", "beku", "beda", "illa", "ide",
    "ive", "alli", "nalli", "dalli", "ooralli", "ooru", "oorina", "dayavittu", "maadi", "madi", "kelsa",
    "maadtilla", "madtilla", "agide", "agilla", "mane", "raste", "deepa", "beedi", "neeru", "dooru", "sari",
    "saripadisi", "yenu", "enu", "hege", "yaake", "aadre", "adre", "mattu", "magalu", "maga", "hendati",
    "vayassu", "varsha", "vaasa", "irodu", "barediddare", "ondu", "eradu",
}


def _latin_language(text: str) -> tuple[Optional[str], float]:
    words = [w.lower() for w in _WORD.findall(text)]
    if not words:
        return None, 0.0
    en = sum(w in _EN_WORDS for w in words)
    hi = sum(w in _HI_ROMAN for w in words)
    kn = sum(w in _KN_ROMAN for w in words)
    conf = lambda hits: min(0.95, 0.55 + 0.15 * hits)  # noqa: E731
    best_roman, roman_hits = ("hi", hi) if hi >= kn else ("kn", kn)
    if roman_hits >= 2 and roman_hits > en:
        return best_roman, conf(roman_hits)
    if en >= 1 and en >= roman_hits:
        return "en", conf(en)
    return None, 0.0


def detect_language(text: str) -> tuple[Optional[str], float]:
    """Return (language code or None, confidence 0..1)."""
    kn, dv, lat = len(_KN.findall(text)), len(_DEV.findall(text)), len(_LAT.findall(text))
    total = kn + dv + lat
    if total == 0:
        return None, 0.0
    native, code = (kn, "kn") if kn >= dv else (dv, "hi")
    if native and native / total >= 0.3:  # Indic script, possibly with English words ("Aadhaar card") mixed in
        return code, round(0.7 + 0.3 * native / total, 2)
    return _latin_language(text)


# A browser recogniser set to the wrong language writes the speech phonetically in its own script. Measured in
# Chrome: English into hi-IN -> "माय नेम इस रवि कुमार", into kn-IN -> "ಮೈ ನೇಮ್ ಈಸ್ ರವಿಕುಮಾರ್"; Hindi into kn-IN ->
# "ಮೇರಾ ನಾಮ್ ರವಿಕುಮಾರ್"; Kannada into hi-IN -> "नानू बेंगलुरु", "नन्ना हेसरू". Strong markers are words of the
# spoken language that do not occur in the script's own language; weak ones are also real words there (Hindi इस /
# इन / थे / आई / सन, Kannada ಹೈ as in "ಹೈ ಸ್ಕೂಲ್") and count half.
_CROSS_SCRIPT = {  # (script / recogniser language, spoken language): (strong, weak)
    ("hi", "en"): ({"माय", "नेम", "एंड", "ऑफ", "ऑफ़", "हस", "हैज़", "बीन", "फॉर", "लिव", "विलेज", "स्ट्रीट", "नॉट",
                    "आवर", "योर", "दिस", "दैट", "वाज़", "द", "ईज़", "इज़", "वर्किंग", "मंथ्स", "हियर", "विद", "राइटन",
                    "माई", "हाउ", "टू"},
                   {"इस", "इन", "थे", "आई", "सन", "यू"}),
    ("kn", "en"): ({"ಮೈ", "ನೇಮ್", "ಈಸ್", "ಇಸ್", "ಇನ್", "ಅಂಡ್", "ಆಫ್", "ಲಿವ್", "ವಿಲೇಜ್", "ಸ್ಟ್ರೀಟ್", "ನಾಟ್",
                    "ಹ್ಯಾಸ್", "ಬೀನ್", "ಫಾರ್", "ಯುವರ್", "ದಿಸ್", "ದಟ್", "ವಾಸ್", "ವರ್ಕಿಂಗ್", "ಹಿಯರ್", "ರಿಟನ್"},
                   {"ದ", "ಸನ್", "ಯೂ", "ಇಟ್", "ಬಟ್", "ಆಸ್"}),
    ("kn", "hi"): ({"ಮೇರಾ", "ಮೇರಿ", "ಮೇರೆ", "ನಾಮ್", "ಹೈಂ", "ಹಮಾರೆ", "ಹಮಾರಾ", "ಲಿಖಾ", "ಲೇಕಿನ್", "ಮೇಂ", "ರಹತಾ"},
                   {"ಹೈ", "ಮೇ", "ಕೀ", "ಕಾ"}),
    ("hi", "kn"): ({"नन्ना", "नानू", "नानु", "हेसरू", "हेसरु", "नम्मा", "इदे", "इल्ला", "बेकु", "माडि", "ऊरिन",
                    "अल्लि", "नल्लि", "आदरे", "मत्तु", "वासिसुत्तेने"},
                   {"ऊरु"}),
}
_TOKEN = re.compile(r"[\wऀ-ॿಀ-೿]+")


def cross_script_language(text: str, recognizer: str) -> Optional[str]:
    """The language that was really spoken, if the transcript is another language written phonetically in the
    recogniser's script (see _CROSS_SCRIPT). None if there is no clear sign of that."""
    words = _TOKEN.findall(text)
    if not words:
        return None
    for (script_lang, spoken), (strong, weak) in _CROSS_SCRIPT.items():
        if script_lang != recognizer:
            continue
        score = sum(1.0 if w in strong else 0.5 if w in weak else 0.0 for w in words)
        share = score / len(words)
        if (score >= 2 and share >= 0.25) or (score >= 1.5 and share >= 0.2) or (score >= 1 and share >= 0.34):
            return spoken
    return None


def english_word_count(text: str) -> int:
    return sum(w.lower() in _EN_WORDS for w in _WORD.findall(text))


def switch_language(current: str, text: str, focus_type: Optional[str] = None, mode: str = "answer") -> Optional[str]:
    """The language to switch to, or None to stay. Short answers (names, numbers) never switch."""
    lang, conf = detect_language(text)
    if not lang or lang == current:
        return None
    words = len(text.split())
    if mode == "story":
        return lang if conf >= 0.6 else None
    min_words = 5 if focus_type in ("name", "number", "phone", "address", "choice") else 3
    return lang if conf >= 0.8 and words >= min_words else None


# --------------------------------------------------------------------------- document type
_DOC_KEYWORDS = {
    "govt_application": [
        r"\bcomplain(t|ts)?\b", r"\bapplication\b", r"\bapply\b", r"\brequest\b", r"\brepair", r"\bfix",
        r"\bnot working\b", r"\bbroken\b", r"\bstreet ?lights?\b", r"\broads?\b", r"\bwater\b", r"\bdrainage\b",
        r"\belectricity\b", r"\bgarbage\b", r"\bpotholes?\b", r"\bshikayat\b", r"\barzi\b", r"\bsadak\b",
        r"\bbijli\b", r"\bdooru\b", r"\barji\b", r"\bdeepa\b",
        "शिकायत", "आवेदन", "अर्ज़ी", "अर्जी", "ठीक कर", "ठीक करवा", "मरम्मत", "लाइट", "बत्ती", "सड़क", "पानी", "नाली",
        "बिजली", "कचरा", "खराब",
        "ದೂರು", "ಅರ್ಜಿ", "ಸರಿಪಡಿಸ", "ದೀಪ", "ರಸ್ತೆ", "ನೀರು", "ಚರಂಡಿ", "ವಿದ್ಯುತ್", "ಕಸ", "ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ",
    ],
    "name_mismatch": [
        r"\bmismatch", r"\bspelling\b", r"\bdifferent names?\b", r"\bname is (different|wrong)\b",
        r"\bwrong name\b", r"\bwritten\b", r"\btwo names\b", r"\bnaam (alag|galat)\b", r"\bhesaru bere\b",
        "नाम में अंतर", "अलग नाम", "नाम अलग", "नाम गलत", "गलत नाम", "वर्तनी", "लिखा है", "लिखा हुआ",
        "ಹೆಸರಿನ ವ್ಯತ್ಯಾಸ", "ಹೆಸರು ಬೇರೆ", "ಬೇರೆ ಬೇರೆ", "ತಪ್ಪಾಗಿ", "ಎಂದು ಇದೆ", "ಎಂದು ಬರೆದಿದೆ",
    ],
    "address_declaration": [
        r"\b(living|lived|staying|residing) (here )?since\b", r"\bresid(ing|ence)\b", r"\baddress proof\b",
        r"\baddress declaration\b", r"\bdeclaration\b", r"\bse yahan reh",
        "से यहाँ रह", "से यहां रह", "से रह रह", "निवास", "पते की घोषणा", "पता प्रमाण", "घोषणा",
        "ಇಂದ ಇಲ್ಲಿ", "ರಿಂದ ಇಲ್ಲಿ", "ಯಿಂದ ಇಲ್ಲಿ", "ವಿಳಾಸ ಘೋಷಣೆ", "ವಿಳಾಸ ಪುರಾವೆ", "ಘೋಷಣೆ",
    ],
}
_COMPILED = {dt: [re.compile(p, re.I) for p in pats] for dt, pats in _DOC_KEYWORDS.items()}


def doc_type_scores(text: str) -> dict[str, int]:
    return {dt: sum(len(p.findall(text)) for p in pats) for dt, pats in _COMPILED.items()}


def detect_doc_type(text: str) -> tuple[Optional[str], float]:
    """(doc_type or None, confidence). None when nothing matches or two types tie."""
    scores = sorted(doc_type_scores(text).items(), key=lambda kv: kv[1], reverse=True)
    (best, s1), (_, s2) = scores[0], scores[1]
    if s1 == 0 or s1 == s2:
        return None, 0.0
    return best, round(min(0.95, 0.5 + 0.15 * (s1 - s2)), 2)


_CHOICE = {
    # "one / two / three" are left out on purpose: "the address one" must not count as option 1.
    "name_mismatch": [r"\bname\b", r"\bfirst\b", r"^\s*1\s*$", r"\bnaam\b", r"\bhesaru\b",
                      "नाम", "पहला", "ಹೆಸರು", "ಹೆಸರಿನ", "ಮೊದಲ"],
    "address_declaration": [r"\baddress\b", r"\bsecond\b", r"^\s*2\s*$", r"\bpata\b", r"\bvilasa\b",
                            "पता", "पते", "दूसरा", "ವಿಳಾಸ", "ಎರಡನೇ"],
    "govt_application": [r"\bapplication\b", r"\bcomplain", r"\bthird\b", r"^\s*3\s*$",
                         r"\bshikayat\b", r"\bdooru\b", "आवेदन", "शिकायत", "तीसरा", "ಅರ್ಜಿ", "ದೂರು", "ಮೂರನೇ"],
}
_CHOICE_RE = {dt: [re.compile(p, re.I) for p in pats] for dt, pats in _CHOICE.items()}


def parse_doc_choice(text: str) -> Optional[str]:
    """Answer to "which document do you need?" -> doc type, or None if unclear."""
    hits = {dt: sum(bool(p.search(text)) for p in pats) for dt, pats in _CHOICE_RE.items()}
    ranked = sorted(hits.items(), key=lambda kv: kv[1], reverse=True)
    if ranked[0][1] and ranked[0][1] > ranked[1][1]:
        return ranked[0][0]
    return detect_doc_type(text)[0]


_COMPLAINT = re.compile(r"\bcomplain(t|ts)?\b|\bshikayat\b|\bdooru\b|शिकायत|ದೂರು", re.I)


def is_complaint(text: str) -> bool:
    return bool(_COMPLAINT.search(text or ""))


# --------------------------------------------------------------------------- requested document language
_DOC_LANG = {
    "en": [r"\bin english\b", r"\benglish\s*(me|mein|alli|nalli|dalli)\b", "अंग्रेज़ी में", "अंग्रेजी में",
           "इंग्लिश में", "ಇಂಗ್ಲಿಷ್", "ಆಂಗ್ಲ"],
    "hi": [r"\bin hindi\b", r"\bhindi\s*(me|mein|alli|nalli|dalli)\b", "हिंदी में", "हिन्दी में", "ಹಿಂದಿ"],
    "kn": [r"\bin kannada\b", r"\bkannada\s*(me|mein|dalli)\b", "कन्नड़ में", "कन्नड में", "ಕನ್ನಡದಲ್ಲಿ",
           "ಕನ್ನಡ ದಲ್ಲಿ"],
}
_DOC_LANG_RE = {l: [re.compile(p, re.I) for p in pats] for l, pats in _DOC_LANG.items()}
# Words that mean "write / prepare / I need" a document. Past-tense "written / लिखा है" is left out on purpose:
# "my name in English is written as ..." describes a document, it is not a request.
_WRITE_RE = re.compile(
    r"\b(write|prepare|draft|make|want|need|should be|affidavit|application|complaint|document|letter|petition|"
    r"likh(o|na|ni|iye|en|ein|denge|dijiye))\b|लिखिए|लिखें|लिखो|लिखना|लिखनी|लिख दो|लिख दीजिए|बनाइए|बना दो|तैयार|"
    r"चाहिए|ಬರೆಯಿರಿ|ಬರೆದುಕೊಡಿ|ಬರೆಯಬೇಕು|ಸಿದ್ಧಪಡಿಸಿ|ಬೇಕು",
    re.I,
)


def requested_doc_language(text: str) -> Optional[str]:
    for sentence in re.split(r"[.?!।\n]+", text or ""):
        if not _WRITE_RE.search(sentence):
            continue
        hits = [l for l, pats in _DOC_LANG_RE.items() if any(p.search(sentence) for p in pats)]
        if len(hits) == 1:
            return hits[0]
    return None


# --------------------------------------------------------------------------- skip
_SKIP = [
    r"\bskip\b", r"\bnot applicable\b",r"\bdon'?t know\b", r"\bno idea\b", r"\bpass\b",
    r"\bdo not know\b", r"\bdon'?t remember\b", r"\bdo not remember\b", r"\bnot sure\b",
    r"\bdon'?t have\b", r"\bdo not have\b",  # "I don't have one" (a phone number, a document)
    r"\bchhod", r"\bpata nahi\b", r"\bgottilla\b", r"\bbidi\b",
    "छोड़", "छोड़", "लागू नहीं", "पता नहीं", "मालूम नहीं", "कोई नहीं",
    "नहीं पता", "नहीं मालूम", "याद नहीं",  # "मुझे नहीं पता" (word order), "I don't remember"
    "ಬಿಡಿ", "ಬಿಟ್ಟುಬಿಡಿ", "ಅನ್ವಯಿಸುವುದಿಲ್ಲ", "ಗೊತ್ತಿಲ್ಲ", "ಯಾವುದೂ ಇಲ್ಲ",
    "ಗೊತ್ತು ಇಲ್ಲ", "ನೆನಪಿಲ್ಲ",  # "I don't remember"
]
_SKIP_RE = [re.compile(p, re.I) for p in _SKIP]


# A reply that is not an answer at all: a request to repeat, a filler, an acknowledgement. Matched against the
# WHOLE reply only (after dropping punctuation and "please"), so a real answer that contains such a word is kept.
# Nothing is written into the field and the same question is asked again, never stored as the value.
_NON_ANSWER = {
    # English
    "uh", "um", "umm", "hmm", "hm", "huh", "ah", "oh", "ok", "okay", "yes", "yeah", "no", "what", "sorry", "pardon",
    "repeat", "again", "wait", "one minute", "one second", "say again", "say that again", "say it again",
    "come again", "repeat that", "repeat it", "can you repeat", "can you repeat that", "could you repeat that",
    "i didn't understand", "i did not understand", "i don't understand", "what did you say", "sorry what",
    # Hindi
    "क्या", "हाँ", "हां", "हाँ जी", "हां जी", "हम्म", "अच्छा", "ठीक है", "जी", "जी हाँ", "नहीं", "फिर से", "दोबारा", "फिर से बोलिए",
    "दोबारा बोलिए", "फिर से बताइए", "समझ नहीं आया", "एक मिनट", "रुकिए", "क्या कहा", "माफ़ कीजिए",
    # Kannada
    "ಏನು", "ಏನ್", "ಹಾಂ", "ಹೌದು", "ಇಲ್ಲ", "ಸರಿ", "ಓಕೆ", "ಮತ್ತೆ ಹೇಳಿ", "ಮತ್ತೊಮ್ಮೆ ಹೇಳಿ", "ಅರ್ಥ ಆಗಲಿಲ್ಲ",
    "ಅರ್ಥವಾಗಲಿಲ್ಲ", "ಒಂದು ನಿಮಿಷ", "ಏನು ಹೇಳಿದಿರಿ", "ಕ್ಷಮಿಸಿ",
}
_LEAD_SORRY = re.compile(r"^(?:sorry|excuse me|माफ़ कीजिए|माफ कीजिए|ಕ್ಷಮಿಸಿ)\s+")
_POLITE = re.compile(r"\b(?:please|sir|madam|ma'am)\b|कृपया|ಜೀ|ದಯವಿಟ್ಟು|\bji\b", re.I)


def is_non_answer(text: str) -> bool:
    """True when the whole reply is a filler or a request to repeat ("what?", "sorry, can you repeat that",
    "क्या?", "ಮತ್ತೆ ಹೇಳಿ"), not a value for the question."""
    t = _POLITE.sub(" ", (text or "").lower())
    t = re.sub(r"[.,!?।;:'\"“”‘’…-]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = t.replace("didn t", "didn't").replace("don t", "don't")
    t = _LEAD_SORRY.sub("", t).strip() or t  # "sorry, can you repeat that" -> "can you repeat that"
    return bool(t) and t in _NON_ANSWER


def is_skip(text: str) -> bool:
    """A short reply that means "skip this question / not applicable"."""
    t = (text or "").strip()
    return bool(t) and len(t.split()) <= 4 and any(p.search(t) for p in _SKIP_RE)
