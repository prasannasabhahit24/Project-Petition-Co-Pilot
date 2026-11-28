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
    return bool(config.OPENAI_API_KEY)


_client = None
_working_model: Optional[str] = None


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI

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
    import openai

    client = _get_client()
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
The text is a speech-recognition transcript in Kannada, Hindi or English (often mixed). It may contain recognition errors.

STRICT RULES
1. Use ONLY what the citizen actually said. If a field is not stated, return null for it. NEVER guess or invent names, numbers, dates, addresses, relations or reasons.
2. Keep names, places and document names exactly as spoken, in the same script as the transcript.
3. Convert spoken numbers and native-script digits into ASCII digits (phone numbers, ages, PIN codes, house/survey numbers).
4. Only return fields from the list you are given. Do not touch fields listed as locked.
5. confidence is 0 to 1: how sure you are that the value is exactly what the citizen meant, given possible recognition errors. Use lower values for names, numbers and ambiguous wording.
6. source_quote is the exact words from the transcript that support the value (or null).
7. If the message says the citizen was asked about a specific field, their reply is the answer to that field; it may also contain other fields.
8. If the message says the citizen is correcting something, return only the corrected fields with their new values.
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


FINALIZE_SYSTEM = """You prepare the final wording for an Indian legal document. The values below were captured from a citizen's speech.
Write each value in the DOCUMENT LANGUAGE given.

STRICT RULES
1. Personal names and place names: transliterate into the document language's script. Do not translate their meaning.
2. Descriptive fields (document names, purpose, subject, request details, residing-since, addresses): translate into the document language in simple, formal, polite register. Keep exactly the same meaning.
3. Do NOT add or remove any fact, name, date, number or reason. Do not add legal conclusions.
4. Keep every digit sequence (PIN codes, house numbers, years, phone numbers) exactly as given, in ASCII digits.
5. If a value is already in the document language and formal, return it unchanged.
Return JSON only, one entry per key given."""

_REWORD_TYPES = ("name", "text", "longtext", "address")


def finalize(doc_type: str, spoken_language: str, doc_language: str,
             values: dict[str, str]) -> tuple[dict[str, str], dict[str, list[str]]]:
    """Return (values in document language, per-field notes). Numbers/relations are never sent to the model."""
    todo = {k: v for k, v in values.items() if v and FIELDS[k]["type"] in _REWORD_TYPES}
    out = dict(values)
    notes: dict[str, list[str]] = {}
    if not todo:
        return out, notes
    keys = list(todo.keys())
    payload = {
        "document_language": LANG_NAME_FOR_LLM[doc_language],
        "spoken_language": LANG_NAME_FOR_LLM[spoken_language],
        "values": [{"key": k, "meaning": FIELDS[k]["desc"], "value": v} for k, v in todo.items()],
    }
    data = _chat_json(FINALIZE_SYSTEM, json.dumps(payload, ensure_ascii=False), "document_wording", _fields_schema(keys))
    for item in data.get("fields", []):
        k, new = item.get("key"), (item.get("value") or "").strip()
        if k not in todo or not new:
            continue
        # Guard: the model may not change any number.
        if digit_runs(new) != digit_runs(todo[k]):
            notes.setdefault(k, []).append("AI re-wording changed a number, so the original was kept")
            continue
        out[k] = ascii_digits(new)
    return out, notes


def ping() -> str:
    """Tiny call used by /api/health?deep=true to prove the key and model work."""
    data = _chat_json(
        "Reply with JSON only.", '{"say": "ok"}', "ping",
        {"type": "object", "properties": {"say": {"type": "string"}}, "required": ["say"], "additionalProperties": False},
    )
    return _working_model or config.OPENAI_MODEL if data else ""
