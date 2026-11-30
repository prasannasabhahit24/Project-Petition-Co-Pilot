import json

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from app import config, doclang, llm, main
from app.detect import detect_language
from app.docs import DOC_TYPES, required_keys
from app.samples import SAMPLES

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    yield


def extract(doc="name_mismatch", lang="en", utterance="x", mode="story", fields=None, **kw):
    body = dict(doc_type=doc, language=lang, utterance=utterance, mode=mode, fields=fields or {}, **kw)
    r = client.post("/api/extract", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def sample_story(doc, lang):
    sid = f"{doc}:{lang}"
    return extract(doc, lang, SAMPLES[sid]["transcript"], sample_id=sid)


# ---------------------------------------------------------------- flow / follow-ups
def test_health_and_config():
    assert client.get("/api/health").json()["mode"] == "demo"
    cfg = client.get("/api/config").json()
    assert set(cfg["doc_types"]) == {"name_mismatch", "address_declaration", "govt_application"}
    assert len(cfg["samples"]) == 9
    assert cfg["rules"]["max_followups"] == config.MAX_FOLLOWUPS


def test_sample_story_leaves_gaps_and_asks_in_fixed_order():
    res = sample_story("name_mismatch", "en")
    f = res["fields"]
    assert f["full_name"]["value"] == "Ramesh Kumar" and f["full_name"]["status"] == "UNCONFIRMED"
    assert f["father_or_spouse_name"]["status"] == "MISSING"
    assert res["missing_required"] == ["father_or_spouse_name", "relation", "age"]
    assert res["next_question"]["key"] == "father_or_spouse_name"
    assert res["question_reason"] == "ask"


def test_follow_up_answers_then_complete():
    res = sample_story("name_mismatch", "en")
    asked = []
    for key, said in [("father_or_spouse_name", "Venkatappa Gowda"), ("relation", "I am the son"), ("age", "34")]:
        assert res["next_question"]["key"] == key
        asked.append(key)
        res = extract(utterance=said, mode="answer", focus_field=key, fields=res["fields"], asked_keys=asked,
                      followups_done=len(asked))
    assert res["missing_required"] == [] and res["question_reason"] == "complete"
    assert res["fields"]["relation"]["value"] == "S/o"
    assert res["fields"]["age"]["value"] == "34"


def test_followup_limit_is_enforced():
    res = extract("name_mismatch", "en", "nothing useful", fields={})
    assert res["question_reason"] == "ask"
    res = client.post("/api/refresh", json=dict(doc_type="name_mismatch", language="en", fields={},
                                                 asked_keys=["a"], followups_done=config.MAX_FOLLOWUPS)).json()
    assert res["next_question"] is None and res["question_reason"] == "limit"


def test_already_asked_field_is_not_asked_again():
    res = client.post("/api/refresh", json=dict(doc_type="govt_application", language="kn", fields={},
                                                 asked_keys=["full_name"], followups_done=1)).json()
    assert res["next_question"]["key"] == "address"
    assert detect_language(res["next_question"]["text"])[0] == "kn"  # question comes back in the citizen's language


def test_free_speech_in_demo_mode_gives_honest_notice():
    res = extract(utterance="some free speech")
    assert res["notice"] and "Local mode" in res["notice"] and "asked as a question" in res["notice"]
    assert res["updated_keys"] == []


# ---------------------------------------------------------------- validation
def test_native_digits_and_validation():
    res = extract("govt_application", "kn", "೯೮೭೬೫೪೩೨೧೦", mode="answer", focus_field="phone")
    assert res["fields"]["phone"]["value"] == "9876543210" and not res["fields"]["phone"]["issues"]
    bad = extract("govt_application", "en", "12345", mode="answer", focus_field="phone")
    assert bad["fields"]["phone"]["issues"] and bad["fields"]["phone"]["low_confidence"]
    age = extract("name_mismatch", "hi", "३४", mode="answer", focus_field="age")
    assert age["fields"]["age"]["value"] == "34"
    age = extract("name_mismatch", "en", "340", mode="answer", focus_field="age")
    assert age["fields"]["age"]["issues"]


@pytest.mark.parametrize("lang,said", [
    ("en", "nine eight seven six five four three two one zero"),
    ("en", "my number is nine eight double seven six five four three two one"),
    ("hi", "नौ आठ सात छह पांच चार तीन दो एक शून्य"),
    ("kn", "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ"),
])
def test_phone_said_as_number_words(lang, said):
    # a mobile number said digit by digit often comes back from the recogniser as words
    r = extract("govt_application", lang, said, mode="answer", focus_field="phone")
    v = r["fields"]["phone"]["value"]
    assert v in ("9876543210", "9877654321") and not r["fields"]["phone"]["issues"]


@pytest.mark.parametrize("said,age", [("forty two", "42"), ("I am forty two years old", "42"), ("42 साल", "42"),
                                      ("೪೨ ವರ್ಷ", "42")])
def test_short_spoken_age_answers(said, age):
    assert extract("address_declaration", "en", said, mode="answer", focus_field="age")["fields"]["age"]["value"] == age


@pytest.mark.parametrize("said,code", [("husband", "W/o"), ("he is my husband", "W/o"), ("पति", "W/o"),
                                       ("ಗಂಡ", "W/o"), ("ಅವರ ಗಂಡು ಮಗ", "S/o"), ("son", "S/o"), ("बेटी", "D/o")])
def test_short_spoken_relation_answers(said, code):
    r = extract("address_declaration", "en", said, mode="answer", focus_field="relation")
    assert r["fields"]["relation"]["value"] == code


def test_relation_answer_that_does_not_say_son_daughter_or_wife_is_asked_again():
    # "father" does not say whether the speaker is the son or the daughter: never guessed
    r = extract("address_declaration", "en", "father", mode="answer", focus_field="relation")
    assert not r["fields"]["relation"]["value"]
    assert "relation" in r["missing_required"]


@pytest.mark.parametrize("doc,key,said", [
    ("address_declaration", "address", "what?"),
    ("address_declaration", "address", "Sorry, can you repeat that please?"),
    ("address_declaration", "full_name", "hmm"),
    ("address_declaration", "full_name", "ok"),
    ("address_declaration", "full_name", "मुझे नहीं पता"),      # "I don't know", other word order
    ("address_declaration", "full_name", "हाँ जी"),
    ("address_declaration", "full_name", "ಏನು?"),               # "what?"
    ("address_declaration", "address", "ಮತ್ತೆ ಹೇಳಿ"),           # "say it again"
    ("address_declaration", "residing_since", "I don't remember"),
    ("address_declaration", "age", "not sure"),
    ("govt_application", "phone", "I don't have one"),           # was stored as phone "1"
])
def test_non_answers_are_never_stored(doc, key, said):
    # unclear speech must not become a value: the field stays empty and the question can be asked again
    r = extract(doc, "en", said, mode="answer", focus_field=key)
    assert not r["fields"][key]["value"]
    assert key in r["missing_required"] or key not in required_keys(doc)


@pytest.mark.parametrize("said", ["Ravi", "No. 12 MG Road", "Sorry Ravi"])
def test_real_short_answers_are_not_taken_for_non_answers(said):
    assert extract("address_declaration", "en", said, mode="answer", focus_field="address")["fields"]["address"]["value"]


@pytest.mark.parametrize("doc,lang,said,key,value", [
    ("address_declaration", "en", "the name should be Ravi Kumar K", "full_name", "Ravi Kumar K"),
    ("govt_application", "en", "no the phone is nine eight seven six five four three two one one", "phone", "9876543211"),
    ("address_declaration", "en", "my father's name is Mohan Rao", "father_or_spouse_name", "Mohan Rao"),
    ("address_declaration", "kn", "ಹೆಸರು ರವಿ ಕುಮಾರ್ ಎಂದು ಬದಲಾಯಿಸಿ", "full_name", "ರವಿ ಕುಮಾರ್"),
])
def test_read_back_corrections_in_everyday_words(doc, lang, said, key, value):
    fields = {"full_name": {"value": "Ravi"}, "phone": {"value": "9876543210"}}
    r = extract(doc, lang, said, mode="correction", fields={k: v for k, v in fields.items() if k in required_keys(doc)})
    assert r["updated_keys"] == [key] and r["fields"][key]["value"] == value


def test_correction_of_the_father_never_changes_the_citizens_name():
    r = extract("address_declaration", "hi", "मेरे पिता जी का नाम मोहन राव है", mode="correction",
                fields={"full_name": {"value": "रवि"}})
    assert r["fields"]["full_name"]["value"] == "रवि"


def test_house_number_is_not_taken_for_a_phone_correction():
    r = extract("govt_application", "hi", "पता मकान नंबर 12 कर दीजिए", mode="correction",
                fields={"phone": {"value": "9876543210"}})
    assert r["fields"]["phone"]["value"] == "9876543210" and r["updated_keys"] == ["address"]


def test_pin_code_note_and_identical_names_issue():
    res = sample_story("name_mismatch", "hi")
    assert any("PIN" in n for n in res["fields"]["address"]["notes"])  # soft warning, not a blocker
    res = extract("name_mismatch", "en", "Ramesh Kumar", mode="answer", focus_field="name_variant_b",
                  fields=sample_story("name_mismatch", "en")["fields"])
    assert any("identical" in i for i in res["fields"]["name_variant_b"]["issues"])


def test_writer_edit_is_never_overwritten():
    res = sample_story("name_mismatch", "en")
    fields = res["fields"]
    fields["full_name"].update(value="Ramesh K Kumar", locked=True)
    res2 = extract(utterance="my name is Somebody Else", mode="correction", focus_field="full_name", fields=fields)
    assert res2["fields"]["full_name"]["value"] == "Ramesh K Kumar"


def test_low_stt_confidence_flags_value():
    res = extract("govt_application", "en", "Mahesh Gowda", mode="answer", focus_field="full_name",
                  stt_confidence=0.5)
    assert res["fields"]["full_name"]["low_confidence"] is True


# ---------------------------------------------------------------- read-back
def test_readback_reads_numbers_digit_by_digit_and_spells_uncertain_names():
    res = sample_story("name_mismatch", "en")
    fields = res["fields"]
    fields["address"]["value"] = "12, Gandhi Nagar, Tumakuru, 572101"
    fields["full_name"]["low_confidence"] = True
    rb = client.post("/api/readback", json=dict(doc_type="name_mismatch", language="en", fields=fields)).json()
    assert "5 7 2 1 0 1" in rb["text"]
    assert "R a m e s h" in rb["text"]  # spelled out
    assert rb["text"].startswith("I have prepared a draft based on what you told me")
    assert rb["text"].endswith("Is this correct?")


def test_readback_in_kannada_and_only_changed_keys():
    res = sample_story("address_declaration", "kn")
    rb = client.post("/api/readback", json=dict(doc_type="address_declaration", language="kn", fields=res["fields"],
                                                 only_keys=["relation"])).json()
    assert [ln["key"] for ln in rb["lines"]] == ["relation"]
    assert "ಮಗಳು" in rb["text"] and "D/o" not in rb["text"]
    assert rb["text"].endswith("ಇದು ಸರಿಯೇ?")


# ---------------------------------------------------------------- documents and approval gate
def doc_payload(doc, doc_lang="en", **over):
    fields = {
        "name_mismatch": dict(full_name="Ramesh Kumar", name_variant_a="Ramesh Kumar", document_a="Aadhaar card",
                              name_variant_b="Ramesha K", document_b="school certificate",
                              father_or_spouse_name="Venkatappa", relation="S/o", age="34",
                              address="12, Gandhi Nagar, Tumakuru, 572101", purpose="passport application"),
        "address_declaration": dict(full_name="Lakshmi Devi", father_or_spouse_name="Venkatappa", relation="D/o",
                                    age="30", address="45, Ward 3, Hosakote, 562114", residing_since="January 2019",
                                    purpose="gas connection"),
        "govt_application": dict(full_name="Mahesh Gowda", address="Kodihalli, 562160", phone="9876543210",
                                 subject="Request to repair the street light on the village road",
                                 request_details="There is no street light on our village road."),
    }[doc]
    place = "Tumakuru"
    if doc_lang != "en":  # a Hindi / Kannada document is filled with Hindi / Kannada values
        fields = {k: doclang.demo_translate(k, v, doc_lang)[0] for k, v in fields.items()}
        place = doclang.demo_translate("_place", place, doc_lang)[0]
        assert not doclang.language_issues(list(fields), doc_lang, fields, place), fields
    p = dict(doc_type=doc, doc_language=doc_lang, office="tahsildar", place=place, date="2026-11-28",
             doc_fields=fields, statuses={k: "CONFIRMED" for k in fields}, citizen_confirmed=True, writer_approved=True)
    p.update(over)
    return p


def test_pdf_refused_without_both_confirmations():
    for over in (dict(citizen_confirmed=False), dict(writer_approved=False)):
        r = client.post("/api/pdf", json=doc_payload("name_mismatch", **over))
        assert r.status_code == 409 and r.json()["detail"]["code"] == "APPROVAL_REQUIRED"


def test_pdf_refused_when_fields_missing_or_unconfirmed():
    p = doc_payload("name_mismatch")
    p["doc_fields"]["age"] = ""
    r = client.post("/api/pdf", json=p)
    assert r.status_code == 409 and r.json()["detail"]["fields"] == ["age"]
    p = doc_payload("name_mismatch")
    p["statuses"]["address"] = "UNCONFIRMED"
    r = client.post("/api/pdf", json=p)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "UNCONFIRMED_FIELDS"


def _pdf_engine_missing() -> bool:
    try:
        import weasyprint  # noqa: F401  (needs Pango/GTK system libraries: present in Docker, often not on Windows)
        return False
    except (ImportError, OSError):
        return True


@pytest.mark.skipif(_pdf_engine_missing(), reason="WeasyPrint system libraries not installed (use Docker for PDFs)")
@pytest.mark.parametrize("doc", list(DOC_TYPES))
@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_pdf_renders_for_every_document_and_language(doc, lang):
    r = client.post("/api/pdf", json=doc_payload(doc, lang))
    assert r.status_code == 200, r.text
    assert r.content[:5] == b"%PDF-" and len(r.content) > 3000
    assert r.headers["x-document-id"].startswith("PC-")


def test_pdf_without_engine_is_a_clear_503_not_a_crash(monkeypatch):
    from app import render

    def missing(_html):
        raise OSError("cannot load library 'libgobject-2.0-0'")
    monkeypatch.setattr(render, "render_pdf", missing)
    r = client.post("/api/pdf", json=doc_payload("name_mismatch", "kn"))
    assert r.status_code == 503 and r.json()["detail"]["code"] == "PDF_ENGINE_UNAVAILABLE"
    assert r.json()["detail"]["doc_id"].startswith("PC-")
    bad = {**doc_payload("name_mismatch", "kn"), "writer_approved": False}
    assert client.post("/api/pdf", json=bad).status_code == 409  # the approval gate still comes first


def test_preview_escapes_html_and_is_deterministic():
    p = doc_payload("govt_application")
    p["doc_fields"]["subject"] = "<script>alert(1)</script>"
    a = client.post("/api/preview", json=p).json()
    b = client.post("/api/preview", json=p).json()
    assert "<script>alert" not in a["html"] and "&lt;script&gt;" in a["html"]
    assert a["doc_id"] == b["doc_id"]
    p["doc_fields"]["subject"] = "Changed"
    assert client.post("/api/preview", json=p).json()["doc_id"] != a["doc_id"]


def test_optional_paragraph_only_when_field_present():
    p = doc_payload("address_declaration")
    assert "previous address" not in client.post("/api/preview", json=p).json()["html"]
    p["doc_fields"]["previous_address"] = "12 MG Road"
    assert "previous address" in client.post("/api/preview", json=p).json()["html"]


# ---------------------------------------------------------------- OpenAI path (fake client, no network)
def test_llm_extraction_merge_and_validation(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    calls = {}

    def fake_chat(system, user, name, schema):
        calls["payload"] = json.loads(user)
        return {"fields": [
            {"key": "full_name", "value": "Ramesh Kumar", "confidence": 0.95, "source_quote": "Ramesh Kumar"},
            {"key": "age", "value": "३४", "confidence": 0.9, "source_quote": "34"},
            {"key": "phone", "value": "bogus", "confidence": 0.9, "source_quote": None},  # not a field of this doc
            {"key": "purpose", "value": None, "confidence": 0.0, "source_quote": None},
        ]}

    monkeypatch.setattr(llm, "_chat_json", fake_chat)
    fields = {"address": dict(value="Old address 560001", locked=True, status="UNCONFIRMED")}
    res = extract(utterance="I am Ramesh Kumar, 34", fields=fields)
    assert res["mode"] == "live"
    assert res["fields"]["full_name"]["value"] == "Ramesh Kumar" and res["fields"]["age"]["value"] == "34"
    assert res["fields"]["purpose"]["status"] == "MISSING"
    assert calls["payload"]["locked_fields"] == ["address"]
    assert "phone" not in res["fields"]


def test_finalize_never_lets_the_model_change_numbers(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")

    def fake_chat(system, user, name, schema):
        return {"fields": [
            {"key": "address", "value": "ತುಮಕೂರು, 572102", "confidence": 1, "source_quote": None},  # digit changed
            {"key": "purpose", "value": "ಪಾಸ್ಪೋರ್ಟ್ ಅರ್ಜಿ", "confidence": 1, "source_quote": None},
        ]}

    monkeypatch.setattr(llm, "_chat_json", fake_chat)
    body = dict(doc_type="name_mismatch", spoken_language="en", doc_language="kn", fields={
        "address": dict(value="Tumakuru, 572101", status="CONFIRMED"),
        "purpose": dict(value="passport application", status="CONFIRMED"),
        "age": dict(value="34", status="CONFIRMED"),
    })
    out = client.post("/api/finalize", json=body).json()
    # the model's answer (572102) is rejected; the built-in translator then gives Kannada with the original digits
    assert out["doc_fields"]["address"] == "ತುಮಕೂರು, 572101"
    assert out["notes"]["address"]
    assert out["doc_fields"]["purpose"] == "ಪಾಸ್ಪೋರ್ಟ್ ಅರ್ಜಿ"
    assert out["doc_fields"]["age"] == "34"


def test_finalize_falls_back_when_ai_down(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_chat_json", lambda *a, **k: (_ for _ in ()).throw(llm.LLMUnavailable("down")))
    # (a name already in the document's script is never sent to the AI; the Hindi subject is)
    body = dict(doc_type="govt_application", spoken_language="en", doc_language="en",
                fields={"full_name": dict(value="Mahesh", status="CONFIRMED"),
                        "subject": dict(value="गली की बत्ती खराब है", status="CONFIRMED")})
    r = client.post("/api/finalize", json=body)
    assert r.status_code == 200 and r.json()["doc_fields"]["full_name"] == "Mahesh" and r.json()["notes"]["_"]


def test_extract_falls_back_to_local_when_ai_down(monkeypatch):
    """A key that is rejected / out of credits / offline must not block the citizen: local extraction takes over."""
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_chat_json", lambda *a, **k: (_ for _ in ()).throw(llm.LLMUnavailable("down")))
    r = client.post("/api/extract", json=dict(doc_type="name_mismatch", language="en", utterance="My name is Ravi Kumar"))
    assert r.status_code == 200
    assert r.json()["fields"]["full_name"]["value"] == "Ravi Kumar" and "not reachable" in r.json()["notice"]
    r = client.post("/api/extract", json=dict(doc_type="name_mismatch", language="en", utterance="Ravi K", mode="answer",
                                              focus_field="name_variant_a"))
    assert r.status_code == 200 and r.json()["fields"]["name_variant_a"]["value"] == "Ravi K"


def test_no_key_means_no_openai_request(monkeypatch):
    """Without a key (or with USE_OPENAI=0) the OpenAI client is never created, on any endpoint."""
    def boom(*a, **k):
        raise AssertionError("OpenAI must not be called without a key")
    monkeypatch.setattr(llm, "_get_client", boom)
    monkeypatch.setattr(llm, "_chat_json", boom)
    for key, use in (("", True), ("sk-test", False)):
        monkeypatch.setattr(config, "OPENAI_API_KEY", key)
        monkeypatch.setattr(config, "USE_OPENAI", use)
        assert client.get("/api/health?deep=true").json()["mode"] == "demo"
        assert client.get("/api/config").json()["mode"] == "demo"
        assert client.post("/api/detect", json=dict(text="hello there")).status_code == 200
        r = client.post("/api/extract", json=dict(doc_type="name_mismatch", language="kn", mode="story",
                                                  utterance="ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್."))
        assert r.status_code == 200 and r.json()["fields"]["full_name"]["value"] == "ರವಿ ಕುಮಾರ್"
        fields = {"full_name": dict(value="Ravi Kumar", status="CONFIRMED")}
        assert client.post("/api/readback", json=dict(doc_type="name_mismatch", language="hi",
                                                      fields=fields)).status_code == 200
        r = client.post("/api/finalize", json=dict(doc_type="name_mismatch", spoken_language="en", doc_language="en",
                                                   fields=fields))
        assert r.status_code == 200 and r.json()["mode"] == "demo"


def test_model_fallback_when_default_is_retired(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(config, "OPENAI_MODEL", "retired-model")
    monkeypatch.setattr(config, "OPENAI_FALLBACK_MODELS", ["new-model"])
    monkeypatch.setattr(llm, "_working_model", None)
    tried = []

    class FakeCompletions:
        def create(self, model, **kw):
            tried.append(model)
            if model == "retired-model":
                req = httpx.Request("POST", "http://x")
                raise openai.NotFoundError("model not found", response=httpx.Response(404, request=req), body=None)
            msg = type("M", (), {"content": json.dumps({"fields": []})})
            return type("R", (), {"choices": [type("C", (), {"message": msg})]})

    fake = type("C", (), {"chat": type("Ch", (), {"completions": FakeCompletions()})})
    monkeypatch.setattr(llm, "_get_client", lambda: fake)
    llm.extract("name_mismatch", "en", "hi", "story", None, {}, [])
    assert tried == ["retired-model", "new-model"]
    llm.extract("name_mismatch", "en", "hi", "story", None, {}, [])
    assert tried[-1] == "new-model" and tried.count("retired-model") == 1  # remembered the working model


def test_every_required_field_has_questions_in_all_languages():
    from app.docs import FIELDS
    for dt in DOC_TYPES:
        for k in required_keys(dt):
            assert all(FIELDS[k]["q"].get(l) for l in ("en", "hi", "kn")), k
            assert all(FIELDS[k]["label"].get(l) for l in ("en", "hi", "kn")), k
