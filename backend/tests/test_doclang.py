"""One document, one language: translation of captured values, validation, and the PDF gate (demo + API mode)."""
import json
import re

import pytest
from fastapi.testclient import TestClient

from app import config, doclang, llm, main
from app.docs import DOC_TYPES
from app.samples import SAMPLES

client = TestClient(main.app)
LANGS = ["en", "hi", "kn"]


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    yield


def confirmed(values: dict) -> dict:
    return {k: {"value": v, "status": "CONFIRMED"} for k, v in values.items()}


def finalize(doc, doc_lang, values, **kw):
    r = client.post("/api/finalize", json=dict(doc_type=doc, spoken_language="en", doc_language=doc_lang,
                                               fields=confirmed(values), **kw))
    assert r.status_code == 200, r.text
    return r.json()


def visible_text(html: str) -> str:
    html = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    html = re.sub(r"<title>.*?</title>", " ", html, flags=re.S)
    return re.sub(r"<[^>]+>", " ", html)


def foreign_words(text: str, lang: str) -> list[str]:
    """Words in the rendered document that belong to another language (document ID / capitals excepted)."""
    text = re.sub(r"PC-[0-9A-F]{8}", " ", text)
    out = []
    if lang != "kn":
        out += re.findall(r"[ಀ-೿]+", text)
    if lang != "hi":
        out += re.findall(r"[ऀ-ॿ]+", text)
    if lang != "en":
        out += [w for w in re.findall(r"[A-Za-z]+", text) if not w.isupper()]
    return out


def preview(doc, lang, doc_fields, place="", **kw):
    p = dict(doc_type=doc, doc_language=lang, office="tahsildar", place=place, date="2026-11-29",
             doc_fields=doc_fields, statuses={k: "CONFIRMED" for k in doc_fields}, citizen_confirmed=True,
             writer_approved=True, **kw)
    return p, client.post("/api/preview", json=p).json()


# ---------------------------------------------------------------- the reported bug
def test_reported_bug_kannada_and_english_values_in_a_hindi_document():
    """Story in Kannada, an answer in English, citizen then speaks Hindi, document set to Hindi."""
    values = {"subject": "ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ", "request_details": "ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ.",
              "address": "I live at Kodihalli village in Channapatna taluk and the PIN is 562160",
              "full_name": "ಮಹೇಶ್ ಗೌಡ", "phone": "9876543210"}
    fin = finalize("govt_application", "hi", values, place="Channapatna")
    assert fin["language_issues"] == {}
    assert fin["doc_fields"]["address"] == "कोडिहल्ली गाँव, चन्नपटना तहसील, 562160"  # facts and PIN kept
    assert fin["doc_fields"]["full_name"] == "महेश गौड़ा" and fin["doc_fields"]["phone"] == "9876543210"
    assert fin["place"] == "चन्नपटना"
    _, prev = preview("govt_application", "hi", fin["doc_fields"], fin["place"])
    assert prev["language_issues"] == {}
    assert foreign_words(visible_text(prev["html"]), "hi") == []


@pytest.mark.parametrize("sid", list(SAMPLES))
@pytest.mark.parametrize("doc_lang", LANGS)
def test_every_sample_renders_entirely_in_the_document_language(sid, doc_lang):
    doc = sid.split(":")[0]
    fin = finalize(doc, doc_lang, SAMPLES[sid]["fields"], place="Tumakuru")
    assert fin["language_issues"] == {}, fin["doc_fields"]
    for k, v in SAMPLES[sid]["fields"].items():  # digits are never altered
        assert sorted(re.findall(r"\d+", v)) == sorted(re.findall(r"\d+", fin["doc_fields"][k])), k
    _, prev = preview(doc, doc_lang, fin["doc_fields"], fin["place"])
    assert foreign_words(visible_text(prev["html"]), doc_lang) == []


def test_template_wording_has_no_foreign_words():
    for doc in DOC_TYPES:
        for lang in LANGS:
            _, prev = preview(doc, lang, {})
            assert foreign_words(visible_text(prev["html"]), lang) == [], (doc, lang)


# ---------------------------------------------------------------- never silently accept a mixed document
def test_untranslatable_value_is_flagged_not_hidden():
    fin = finalize("govt_application", "hi", {"full_name": "महेश गौड़ा", "request_details": "Our water pipe is broken."})
    assert "request_details" in fin["language_issues"]
    assert fin["notes"]["_"] and "Local mode" in fin["notes"]["_"][0]
    assert fin["doc_fields"]["request_details"] == "Our water pipe is broken."  # unchanged, never invented


def test_pdf_refuses_mixed_language_unless_writer_accepts():
    fields = dict(full_name="महेश गौड़ा", address="कोडिहल्ली गाँव, 562160", phone="9876543210",
                  subject="ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಇಲ್ಲ", request_details="हमारे गाँव में स्ट्रीट लाइट नहीं है।")
    p, prev = preview("govt_application", "hi", fields, "Tumakuru")
    assert set(prev["language_issues"]) == {"subject", "_place"}
    r = client.post("/api/pdf", json=p)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "MIXED_LANGUAGE"
    assert set(r.json()["detail"]["fields"]) == {"subject", "_place"}


@pytest.mark.parametrize("lang,value,ok", [
    ("hi", "राम कुमार, PAN ABCDE1234F", True),  # capitals = identifier
    ("hi", "आधार card", False),
    ("kn", "ರಮೇಶ್ ಕುಮಾರ್", True),
    ("kn", "रमेश", False),
    ("en", "Ramesh Kumar", True),
    ("en", "ರಮೇಶ್", False),
])
def test_value_check(lang, value, ok):
    assert (doclang.value_issue(lang, value) is None) == ok


def test_numbers_and_choices_are_never_flagged():
    assert doclang.value_issue("hi", "9876543210", "phone") is None
    assert doclang.value_issue("kn", "S/o", "choice") is None


def test_name_transliteration_between_kannada_and_hindi():
    assert doclang.demo_translate("full_name", "ಸುರೇಶ್ ಪಾಟೀಲ್", "hi")[0] == "सुरेश पाटील"
    t, note = doclang.demo_translate("full_name", "सुरेश पाटील", "kn")
    assert t == "ಸುರೇಶ್ ಪಾಟೀಲ್" and note  # flagged for the writer to check the spelling
    assert doclang.demo_translate("full_name", "Suresh Patil", "hi")[0] == "Suresh Patil"  # not guessed


def test_plain_english_address_is_not_rewritten():
    assert doclang.demo_translate("address", "House in front of the temple, 562160", "en")[0] == \
        "House in front of the temple, 562160"
    assert doclang.demo_translate("address", "I live at 7 MG Road and my PIN is 570001", "en")[0] == \
        "7 MG Road, 570001"


# ---------------------------------------------------------------- API mode
def test_api_mode_prompt_demands_the_whole_document_language_and_retries(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    calls = []

    def fake_chat(system, user, name, schema):
        payload = json.loads(user)
        calls.append((system, payload))
        if len(calls) == 1:  # first answer still leaks Kannada into the subject
            return {"fields": [
                {"key": "subject", "value": "ನಮ್ಮ ಊರಿನ ಬೀದಿ ದೀಪ", "confidence": 1, "source_quote": None},
                {"key": "address", "value": "कोडिहल्ली गाँव, चन्नपटना तालुक, 562160", "confidence": 1, "source_quote": None},
                {"key": "_place", "value": "चन्नपटना", "confidence": 1, "source_quote": None},
            ]}
        return {"fields": [{"key": "subject", "value": "गाँव की स्ट्रीट लाइट खराब होने के संबंध में", "confidence": 1,
                            "source_quote": None}]}

    monkeypatch.setattr(llm, "_chat_json", fake_chat)
    fin = finalize("govt_application", "hi", {"subject": "ಇದೊಂದು ವಿಷಯ", "full_name": "Mahesh Gowda",
                                              "address": "I live at Kodihalli village in Channapatna taluk and the PIN is 562160"},
                   place="Channapatna")
    system, first = calls[0]
    assert "ENTIRELY in Hindi" in system and "Do not assume they are already in Hindi" in system
    assert {v["key"] for v in first["values"]} == {"subject", "full_name", "address", "_place"}
    assert len(calls) == 2 and [v["key"] for v in calls[1][1]["values"]] == ["subject", "full_name"]
    assert "COMPLETELY in Hindi" in calls[1][1]["instruction"]
    assert fin["doc_fields"]["subject"] == "गाँव की स्ट्रीट लाइट खराब होने के संबंध में"
    assert fin["doc_fields"]["address"] == "कोडिहल्ली गाँव, चन्नपटना तालुक, 562160"
    assert fin["place"] == "चन्नपटना"
    # the model never returned full_name: the built-in translator fills it in, and nothing is left mixed
    assert fin["doc_fields"]["full_name"] == "महेश गौड़ा" and fin["language_issues"] == {}


def test_api_mode_digit_order_may_change_but_digits_may_not(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    answers = iter([
        {"fields": [{"key": "address", "value": "ಗಾಂಧಿ ನಗರ ಮನೆ 12, ತುಮಕೂರು 572101", "confidence": 1, "source_quote": None}]},
    ])
    monkeypatch.setattr(llm, "_chat_json", lambda *a, **k: next(answers))
    fin = finalize("name_mismatch", "kn", {"address": "Tumakuru 572101, house 12, Gandhi Nagar"})
    assert fin["doc_fields"]["address"] == "ಗಾಂಧಿ ನಗರ ಮನೆ 12, ತುಮಕೂರು 572101"  # reordered: accepted


def test_api_mode_falls_back_to_builtin_translator_when_ai_down(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_chat_json", lambda *a, **k: (_ for _ in ()).throw(llm.LLMUnavailable("down")))
    fin = finalize("govt_application", "kn", {"full_name": "Mahesh Gowda", "request_details": "Water pipe broken"})
    assert fin["doc_fields"]["full_name"] == "ಮಹೇಶ್ ಗೌಡ"
    assert "request_details" in fin["language_issues"] and fin["notes"]["_"]
