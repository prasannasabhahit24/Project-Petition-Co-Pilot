"""OpenAI calls: field extraction from speech transcripts, and wording for the final document.

Design rules (also stated to the model):
  * never invent facts: a field not stated is returned as null / omitted
  * keep names as spoken; the code, not the model, normalises numbers, phones and ages
  * if the configured model is unknown or retired, fall back through OPENAI_FALLBACK_MODELS
"""
import json
import logging
from typing import Optional

from . import config
from .docs import DOC_TYPES, FIELDS, LANG_NAME_FOR_LLM, doc_keys
from .validate import ascii_digits, digit_runs

log = logging.getLogger("petition.llm")


class LLMUnavailable(Exception):
    """Raised when the AI service cannot be reached or every model failed."""


def available() -> bool:
    """True only when a key is configured and OpenAI is not switched off. Every call site checks this first,
    so without a key no OpenAI request is attempted and the local (demo) logic is used."""
    return bool(config.OPENAI_API_KEY) and config.USE_OPENAI


_client = None
_working_model: Optional[str] = None


def _get_client():
    global _client
    if _client is None:
        try:  # the package is only needed when a key is set
            from openai import OpenAI
        except ImportError as e:
            raise LLMUnavailable("OPENAI_API_KEY is set but the 'openai' package is not installed") from e

        _client = OpenAI(
            api_key=config.OPENAI_API_KEY,
            base_url=config.OPENAI_BASE_URL,
            timeout=config.LLM_TIMEOUT_SECONDS,
            max_retries=1,
        )
    return _client


def _model_candidates() -> list[str]:
    order = ([_working_model] if _working_model else []) + [config.OPENAI_MODEL] + config.OPENAI_FALLBACK_MODELS
    seen, out = set(), []
    for m in order:
        if m and m not in seen:
            seen.add(m)
            out.append(m)
    return out


def _chat_json(system: str, user: str, schema_name: str, schema: dict) -> dict:
    """Structured-output chat call with model fallback. Returns the parsed JSON object."""
    global _working_model
    client = _get_client()
    import openai

    last_err: Optional[Exception] = None
    for model in _model_candidates():
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": schema_name, "strict": True, "schema": schema},
                },
            )
            content = resp.choices[0].message.content or "{}"
            _working_model = model
            return json.loads(content)
        except (openai.NotFoundError, openai.BadRequestError, openai.PermissionDeniedError) as e:
            log.warning("model %s rejected the request (%s); trying next", model, type(e).__name__)
            last_err = e
            continue
        except openai.AuthenticationError as e:
            raise LLMUnavailable("The OpenAI API key was rejected. Check OPENAI_API_KEY.") from e
        except (openai.APIError, json.JSONDecodeError) as e:
            raise LLMUnavailable(f"AI service error: {type(e).__name__}") from e
    raise LLMUnavailable(f"No usable OpenAI model (tried {', '.join(_model_candidates())}): {last_err}")


def _fields_schema(keys: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "fields": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "key": {"type": "string", "enum": keys},
                        "value": {"type": ["string", "null"]},
                        "confidence": {"type": "number"},
                        "source_quote": {"type": ["string", "null"]},
                    },
                    "required": ["key", "value", "confidence", "source_quote"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["fields"],
        "additionalProperties": False,
    }


EXTRACT_SYSTEM = """You fill in fields of an Indian legal document from what a citizen said out loud.
The text is a speech-recognition transcript in Kannada, Hindi or English (often mixed, sometimes Hindi or Kannada written in Latin letters). It may contain recognition errors.

STRICT RULES
1. Use ONLY what the citizen actually said. If a field is not stated, return null for it. NEVER guess or invent names, numbers, dates, addresses, relations or reasons.
2. Keep names, places and document names exactly as spoken, in the same script as the transcript.
3. Convert spoken numbers and native-script digits into ASCII digits (phone numbers, ages, PIN codes, house/survey numbers).
4. Only return fields from the list you are given. Do not touch fields listed as locked.
5. confidence is 0 to 1: how sure you are that the value is exactly what the citizen meant, given possible recognition errors. Use lower values for names, numbers and ambiguous wording.
6. source_quote is the exact words from the transcript that support the value (or null).
7. If the message says the citizen was asked about a specific field, their reply is the answer to that field; it may also contain other fields: return every field the reply states (for example both names and both documents of a name mismatch), each under its own key.
8. Return only the value itself, never the whole sentence ("In my Aadhaar card it is Ravi K" gives name "Ravi K" and document "Aadhaar card"). Keep the citizen's own words and script; do not translate a Kannada or Hindi answer into English.
9. If the reply does not clearly give the asked field (it is unclear which name or document is meant, or it answers something else), return null for that field instead of guessing; the citizen will be asked again.
10. If the message says the citizen is correcting something, return only the corrected fields with their new values.
Return JSON only."""


def extract(doc_type: str, language: str, utterance: str, mode: str, focus_field: Optional[str],
            existing: dict[str, Optional[str]], locked: list[str]) -> list[dict]:
    keys = doc_keys(doc_type)
    spec = [{"key": k, "meaning": FIELDS[k]["desc"], "type": FIELDS[k]["type"]} for k in keys]
    payload = {
        "document": DOC_TYPES[doc_type]["title"]["en"],
        "spoken_language": LANG_NAME_FOR_LLM[language],
        "fields": spec,
        "already_filled": {k: v for k, v in existing.items() if v},
        "locked_fields": locked,
        "mode": mode,
        "citizen_was_asked_about": focus_field,
        "citizen_said": utterance,
    }
    data = _chat_json(EXTRACT_SYSTEM, json.dumps(payload, ensure_ascii=False), "field_extraction", _fields_schema(keys))
    out = []
    for item in data.get("fields", []):
        if item.get("key") in keys and item.get("value"):
            try:
                conf = float(item.get("confidence", 0.5))
            except (TypeError, ValueError):
                conf = 0.5
            out.append({"key": item["key"], "value": str(item["value"]).strip(),
                        "confidence": max(0.0, min(1.0, conf)), "source_quote": item.get("source_quote")})
    return out


FINALIZE_SYSTEM = """You prepare the values that will be inserted into an Indian legal document.
The WHOLE document is written in {lang}. The fixed wording of the document is already in {lang}; every value you return is inserted into it, so EVERY value must be written ENTIRELY in {lang}, in {lang}'s script.
The values were captured from a citizen's speech. Each value may be in English, Hindi or Kannada, or a mix, whatever language the citizen happened to use at that moment. Do not assume they are already in {lang}.

STRICT RULES
1. Descriptive values (document names, purpose, subject, problem and request, period of residence, addresses, office): translate them fully into {lang} in a simple, formal, polite register. No word of another language may remain. Official or brand names with no translation are written in {lang}'s script (e.g. "Aadhaar card" is "आधार कार्ड" in Hindi, "ಆಧಾರ್ ಕಾರ್ಡ್" in Kannada, "Aadhaar card" in English).
2. Personal names and place names: transliterate into {lang}'s script (Latin letters for English). Never translate their meaning, never change the person or place.
3. Addresses: return only the address itself (e.g. "I live at Kodihalli village in Channapatna taluk and the PIN is 562160" becomes the {lang} form of "Kodihalli village, Channapatna taluk, 562160"). The document adds the surrounding sentence.
4. Do NOT add or remove any fact, name, date, number or reason. Do not add legal conclusions.
5. Keep every digit sequence (PIN codes, house numbers, years, phone numbers) exactly, in ASCII digits. Their order may change only where {lang} grammar requires it.
6. A value that is already fully in {lang} and formal is returned unchanged.
Return JSON only, one entry per key given."""

_RETRY = ("Your previous answer for these values still contained words in another language or script. "
          "Rewrite each value COMPLETELY in {lang}, following every rule.")

_REWORD_TYPES = ("name", "text", "longtext", "address")
EXTRA_MEANING = {  # non-field values that are also printed in the document
    "_place": "Town or village where the document is signed",
    "_office": "Name of the office or authority the document is addressed to",
}


def finalize(doc_type: str, spoken_language: str, doc_language: str,
             values: dict[str, str]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Return (values in document language, per-field notes). Numbers/relations are never sent to the model.

    Values still not in the document language after the first answer are sent once more with an explicit retry
    instruction. Whatever is still wrong after that is reported by the caller's language check, never hidden."""
    from .doclang import transliterate_name, value_issue

    def meaning(k: str) -> str:
        return EXTRA_MEANING.get(k) or FIELDS[k]["desc"]

    def ftype(k: str) -> str:
        return "text" if k in EXTRA_MEANING else FIELDS[k]["type"]

    todo = {k: v for k, v in values.items() if v and (k in EXTRA_MEANING or FIELDS[k]["type"] in _REWORD_TYPES)}
    out = dict(values)
    notes: dict[str, list[str]] = {}
    # Personal names are never translated or "corrected". Already in the document's script: unchanged, the model
    # never sees them. Kannada <-> Devanagari: letter by letter, exactly (the two scripts are parallel). Only a
    # change between Latin and an Indic script is left to the model, and checked below.
    for k in [k for k in todo if ftype(k) == "name"]:
        if value_issue(doc_language, todo[k], "name") is None:
            del todo[k]
        elif t := transliterate_name(todo[k], doc_language):
            out[k] = t
            notes.setdefault(k, []).append("Name written letter by letter in the document's script. "
                                           "Please check the spelling with the citizen.")
            del todo[k]
    if not todo:
        return out, notes
    lang = LANG_NAME_FOR_LLM[doc_language]
    system = FINALIZE_SYSTEM.replace("{lang}", lang)

    def ask(items: dict[str, str], retry: bool) -> None:
        payload = {
            "document_language": lang,
            "values": [{"key": k, "meaning": meaning(k), "value": v} for k, v in items.items()],
        }
        if retry:
            payload["instruction"] = _RETRY.replace("{lang}", lang)
        data = _chat_json(system, json.dumps(payload, ensure_ascii=False), "document_wording",
                          _fields_schema(list(items)))
        for item in data.get("fields", []):
            k, new = item.get("key"), (item.get("value") or "").strip()
            if k not in items or not new:
                continue
            # Guard: the model may not change any number (the order may change with the grammar).
            if sorted(digit_runs(new)) != sorted(digit_runs(todo[k])):
                notes.setdefault(k, []).append("AI re-wording changed a number, so the original was kept")
                continue
            if ftype(k) == "name":
                if len(new.split()) != len(todo[k].split()):  # words added, dropped or merged: not a transliteration
                    notes.setdefault(k, []).append("AI changed the words of the name, so it was kept as said")
                    continue
                msg = f"Name written in {lang} script by the AI. Please check the spelling with the citizen."
                if msg not in notes.get(k, []):
                    notes.setdefault(k, []).append(msg)
            out[k] = ascii_digits(new)

    ask(todo, retry=False)
    leftover = {k: out[k] for k in todo if value_issue(doc_language, out[k], ftype(k))}
    if leftover:
        ask(leftover, retry=True)
    return out, notes


CLASSIFY_SYSTEM = """Classify what a citizen in India said to a petition writer.
language: the language they are speaking: "en" (English), "hi" (Hindi, also Hindi written in Latin letters) or "kn" (Kannada, also Kannada written in Latin letters); null if it cannot be told.
doc_type: which document they need, or null if it is not clear:
  "name_mismatch"       - their name is spelled differently in two documents
  "address_declaration" - a declaration of where they live and since when
  "govt_application"    - an application, request or complaint to a government office (e.g. broken street light, road, water)
Do not guess. Return JSON only."""


def classify(text: str) -> dict:
    """{"language": en|hi|kn|None, "doc_type": key|None}. Used only when the keyword rules could not decide."""
    schema = {
        "type": "object",
        "properties": {
            "language": {"type": ["string", "null"], "enum": ["en", "hi", "kn", None]},
            "doc_type": {"type": ["string", "null"], "enum": [*DOC_TYPES.keys(), None]},
        },
        "required": ["language", "doc_type"],
        "additionalProperties": False,
    }
    data = _chat_json(CLASSIFY_SYSTEM, json.dumps({"citizen_said": text}, ensure_ascii=False), "classify", schema)
    return {"language": data.get("language") if data.get("language") in ("en", "hi", "kn") else None,
            "doc_type": data.get("doc_type") if data.get("doc_type") in DOC_TYPES else None}


def ping() -> str:
    """Tiny call used by /api/health?deep=true to prove the key and model work."""
    data = _chat_json(
        "Reply with JSON only.", '{"say": "ok"}', "ping",
        {"type": "object", "properties": {"say": {"type": "string"}}, "required": ["say"], "additionalProperties": False},
    )
    return _working_model or config.OPENAI_MODEL if data else ""
