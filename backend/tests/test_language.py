"""Language detection, conversational follow-ups and end-to-end flows in English, Hindi and Kannada (demo mode)."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config, detect, llm, main
from app.samples import SAMPLES

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    yield


# The three example conversations from the product spec.
EXAMPLES = {
    "en": ("There is no streetlight in our village. I want to submit a complaint.",
           "I can help you prepare the complaint. May I know your full name?"),
    "hi": ("हमारे गाँव में सड़क की लाइट खराब है। मुझे शिकायत लिखनी है।",
           "मैं आपकी शिकायत तैयार करने में मदद करूँगा। कृपया अपना पूरा नाम बताइए।"),
    "kn": ("ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ. ನಾನು ದೂರು ಸಲ್ಲಿಸಬೇಕು.",
           "ನಿಮ್ಮ ದೂರನ್ನು ಸಿದ್ಧಪಡಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತೇನೆ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪೂರ್ಣ ಹೆಸರನ್ನು ತಿಳಿಸಿ."),
}

ANSWERS = {  # follow-up answers per language for the street-light complaint
    "en": {"full_name": "Mahesh Gowda", "address": "Kodihalli village, Channapatna taluk, 562160",
           "phone": "98765 43210"},
    "hi": {"full_name": "महेश गौड़ा", "address": "कोडिहल्ली गाँव, चन्नपटना तहसील, 562160", "phone": "९८७६५४३२१०"},
    "kn": {"full_name": "ಮಹೇಶ್ ಗೌಡ", "address": "ಕೋಡಿಹಳ್ಳಿ ಗ್ರಾಮ, ಚನ್ನಪಟ್ಟಣ ತಾಲ್ಲೂಕು, 562160", "phone": "೯೮೭೬೫೪೩೨೧೦"},
}


def post(path, **body):
    r = client.post(path, json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- detection
@pytest.mark.parametrize("sid", list(SAMPLES))
def test_every_sample_detects_its_language_and_document(sid):
    doc, lang = sid.split(":")
    d = post("/api/detect", text=SAMPLES[sid]["transcript"])
    assert d["language"] == lang and d["doc_type"] == doc


@pytest.mark.parametrize("text,lang", [
    ("mera naam Ramesh hai aur mujhe shikayat likhni hai", "hi"),  # romanised Hindi
    ("nanna hesaru Ramesh, nanage dooru beku", "kn"),  # romanised Kannada
    ("ನನ್ನ Aadhaar card ನಲ್ಲಿ ಹೆಸರು ತಪ್ಪಾಗಿದೆ", "kn"),  # code-mixed
    ("मेरे Aadhaar card में नाम गलत है", "hi"),
    ("I am the son", "en"),
])
def test_language_detection(text, lang):
    assert detect.detect_language(text)[0] == lang


@pytest.mark.parametrize("text", ["Ramesh Kumar", "12 Gandhi Nagar Tumakuru", "34", "572101"])
def test_names_and_numbers_have_no_language(text):
    assert detect.detect_language(text)[0] is None


def test_unclear_story_has_no_doc_type_and_choice_answer_resolves_it():
    d = post("/api/detect", text="I need some help with a document")
    assert d["doc_type"] is None
    for said, doc in [("the address one", "address_declaration"), ("शिकायत", "govt_application"),
                      ("ಹೆಸರಿನ ವ್ಯತ್ಯಾಸ", "name_mismatch"), ("3", "govt_application")]:
        assert post("/api/detect", text=said, mode="doc_choice")["doc_type"] == doc, said


@pytest.mark.parametrize("text,lang", [
    ("Please write the complaint in Hindi.", "hi"),
    ("मुझे यह आवेदन कन्नड़ में चाहिए।", "kn"),
    ("ದೂರನ್ನು ಇಂಗ್ಲಿಷ್‌ನಲ್ಲಿ ಬರೆಯಿರಿ.", "en"),
    ("My name in English is written as Ramesh.", None),  # describes a document, not a request
])
def test_requested_document_language(text, lang):
    assert detect.requested_doc_language(text) == lang


def test_live_mode_classifier_is_used_only_when_keywords_fail(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    calls = []

    def fake_chat(system, user, name, schema):
        calls.append(json.loads(user))
        return {"language": "en", "doc_type": "address_declaration"}

    monkeypatch.setattr(llm, "_chat_json", fake_chat)
    assert post("/api/detect", text="I need some help with a document")["doc_type"] == "address_declaration"
    assert post("/api/detect", text=EXAMPLES["en"][0])["doc_type"] == "govt_application"
    assert len(calls) == 1  # the clear story never reached the model


# ---------------------------------------------------------------- conversational follow-ups
@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_spec_example_first_question(lang):
    story, expected = EXAMPLES[lang]
    d = post("/api/detect", text=story)
    assert d["language"] == lang and d["doc_type"] == "govt_application" and d["complaint"]
    res = post("/api/extract", doc_type=d["doc_type"], language=d["language"], utterance=story, mode="story",
               auto_language=True)
    q = res["next_question"]
    assert f'{q["ack"]} {q["text"]}' == expected
    # what the citizen already said is not asked again
    assert res["fields"]["request_details"]["value"] and res["fields"]["subject"]["value"]
    assert "subject" not in res["missing_required"] and "request_details" not in res["missing_required"]
    # "I want to submit a complaint" is intent, not part of the problem description
    assert not detect.is_complaint(res["fields"]["request_details"]["value"])


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_full_conversation_to_document(lang):
    story, _ = EXAMPLES[lang]
    res = post("/api/extract", doc_type="govt_application", language=lang, utterance=story, mode="story",
               auto_language=True)
    asked = []
    while res["next_question"]:
        q = res["next_question"]
        assert detect.detect_language(q["text"])[0] == lang  # every question stays in the citizen's language
        assert q["key"] not in asked  # never asked twice
        asked.append(q["key"])
        res = post("/api/extract", doc_type="govt_application", language=res["language"],
                   utterance=ANSWERS[lang][q["key"]], mode="answer", focus_field=q["key"], fields=res["fields"],
                   asked_keys=asked, followups_done=len(asked), auto_language=True)
        assert res["language"] == lang and not res["language_switched"]
        if res["next_question"]:
            assert res["next_question"]["ack"]  # acknowledges the answer before the next question
    assert asked == ["full_name", "address", "phone"]
    assert res["missing_required"] == [] and res["fields"]["phone"]["value"] == "9876543210"

    rb = post("/api/readback", doc_type="govt_application", language=lang, fields=res["fields"])
    assert detect.detect_language(rb["text"])[0] == lang and "9 8 7 6 5 4 3 2 1 0" in rb["text"]

    confirmed = {k: {**v, "status": "CONFIRMED"} if v["value"] else v for k, v in res["fields"].items()}
    fin = post("/api/finalize", doc_type="govt_application", spoken_language=lang, doc_language=lang,
               fields=confirmed)
    assert fin["doc_fields"]["full_name"] == ANSWERS[lang]["full_name"]
    assert fin["doc_fields"]["request_details"] == res["fields"]["request_details"]["value"]  # facts preserved
    prev = post("/api/preview", doc_type="govt_application", doc_language=lang, office="tahsildar", place="",
                date="2026-11-29", doc_fields=fin["doc_fields"])
    assert ANSWERS[lang]["full_name"] in prev["html"]
    assert {"en": "Subject", "hi": "विषय", "kn": "ವಿಷಯ"}[lang] in prev["html"]  # document in the citizen's language


def test_skip_is_never_written_into_a_field():
    for said in ("skip", "छोड़ दीजिए", "ಬಿಡಿ", "not applicable"):
        res = post("/api/extract", doc_type="govt_application", language="en", utterance=said, mode="answer",
                   focus_field="enclosures", asked_keys=["enclosures"], followups_done=1)
        assert res["skipped"] and res["fields"]["enclosures"]["value"] is None, said


def test_language_switch_mid_conversation():
    res = post("/api/extract", doc_type="govt_application", language="en", mode="answer", focus_field="request_details",
               utterance="ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ", asked_keys=["request_details"], followups_done=1,
               auto_language=True)
    assert res["language"] == "kn" and res["language_switched"]
    assert detect.detect_language(res["next_question"]["text"])[0] == "kn"


def test_short_answer_in_another_script_does_not_switch():
    for said in ("Ramesh Kumar", "ರಮೇಶ್ ಕುಮಾರ್", "9876543210"):
        res = post("/api/extract", doc_type="govt_application", language="hi", mode="answer", focus_field="full_name",
                   utterance=said, asked_keys=["full_name"], followups_done=1, auto_language=True)
        assert res["language"] == "hi" and not res["language_switched"], said


def test_no_switch_without_auto_language():
    res = post("/api/extract", doc_type="govt_application", language="en", mode="answer", focus_field="request_details",
               utterance="ನಮ್ಮ ಊರಿನಲ್ಲಿ ಬೀದಿ ದೀಪ ಕೆಲಸ ಮಾಡುತ್ತಿಲ್ಲ", asked_keys=["request_details"], followups_done=1)
    assert res["language"] == "en" and not res["language_switched"]


def test_demo_free_speech_extracts_only_what_was_said():
    story = ("My name is Asha Rao. I am 41 years old. I live at 7 MG Road, Mysuru, 570001. My phone is 98450 12345. "
             "The drainage near my house is blocked. Please write it in Kannada.")
    res = post("/api/extract", doc_type="govt_application", language="en", utterance=story, mode="story")
    vals = {k: v["value"] for k, v in res["fields"].items() if v["value"]}
    assert vals == {"full_name": "Asha Rao", "address": "7 MG Road, Mysuru, 570001", "phone": "9845012345",
                    "subject": "The drainage near my house is blocked",
                    "request_details": "The drainage near my house is blocked."}
    assert all(res["fields"][k]["low_confidence"] for k in vals)  # flagged for read-back, not trusted blindly
    assert post("/api/detect", text=story)["doc_language_requested"] == "kn"
    # address declaration: age and since-when
    res = post("/api/extract", doc_type="address_declaration", language="hi", mode="story",
               utterance="मेरा नाम लक्ष्मी देवी है। मेरी उम्र 30 साल है। मैं जनवरी 2019 से यहाँ रह रही हूँ।")
    vals = {k: v["value"] for k, v in res["fields"].items() if v["value"]}
    assert vals == {"full_name": "लक्ष्मी देवी", "age": "30", "residing_since": "जनवरी 2019"}
    assert res["next_question"]["key"] == "father_or_spouse_name"  # nothing invented for the rest


def test_demo_answer_sentence_keeps_only_the_value():
    for lang, said, want in [("en", "I live at Kodihalli village, Channapatna taluk, 562160", "Kodihalli village, Channapatna taluk, 562160"),
                             ("hi", "मेरा नाम महेश गौड़ा है", "महेश गौड़ा"),
                             ("kn", "ಮಹೇಶ್ ಗೌಡ", "ಮಹೇಶ್ ಗೌಡ")]:
        key = "address" if lang == "en" else "full_name"
        res = post("/api/extract", doc_type="govt_application", language=lang, utterance=said, mode="answer",
                   focus_field=key, asked_keys=[key], followups_done=1)
        assert res["fields"][key]["value"] == want, said
