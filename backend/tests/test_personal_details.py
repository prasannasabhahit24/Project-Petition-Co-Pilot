"""Names and phone numbers are independent of the conversation language.

A name is kept exactly as it was said (its words and script), never translated or replaced by a guess. A phone
number is read as digits from whatever language it was said in, stored as 10 ASCII digits, and never completed,
shortened or joined across a word that could not be read. Switching language never changes either.
"""
import pytest
from fastapi.testclient import TestClient

from app import config, llm, main, voice
from app.docs import MESSAGES
from app.service import grounded, number_runs, phone_from_speech

client = TestClient(main.app, headers={"X-Petition-Session": "s" * 43})  # one browser session
PHONE = "9844567890"


@pytest.fixture(autouse=True)
def local_mode(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "")
    monkeypatch.setattr(config, "PETITION_DB", str(tmp_path / "petitions.db"))


def extract(utterance, focus=None, lang="en", mode="answer", fields=None, doc="govt_application", **kw):
    body = dict(doc_type=doc, language=lang, utterance=utterance, mode=mode, focus_field=focus,
                fields=fields or {}, asked_keys=[], followups_done=1, auto_language=True, **kw)
    r = client.post("/api/extract", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def value(res, key):
    return res["fields"][key]["value"]


# name and address already given: the phone is the next question in the fixed order
BEFORE_PHONE = {"full_name": {"value": "Ravi Kumar", "status": "UNCONFIRMED"},
                "address": {"value": "Hebbal 560024", "status": "UNCONFIRMED"}}


# ---------------------------------------------------------------- phone numbers, any language
@pytest.mark.parametrize("lang, said", [
    ("en", "nine eight four four five six seven eight nine zero"),
    ("en", "my number is 98445 67890"),
    ("en", "98445-67890"),
    ("en", "+91 98445 67890"),
    ("en", "ninety eight forty four fifty six seventy eight ninety"),
    ("hi", "नौ आठ चार चार पांच छह सात आठ नौ शून्य"),
    ("hi", "मेरा नंबर 98445 67890 है"),
    ("hi", "९८४४५ ६७८९०"),  # Devanagari digits
    ("hi", "नाइन एट फोर फोर फाइव सिक्स सेवन एट नाइन ज़ीरो"),  # English digits, as hi-IN writes them
    ("en", "nau aath char char paanch chhe saat aath nau shunya"),  # Hindi, as en-IN writes it
    ("kn", "ಒಂಬತ್ತು ಎಂಟು ನಾಲ್ಕು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಸೊನ್ನೆ"),
    ("kn", "ನನ್ನ ನಂಬರ್ 98445 67890"),
    ("kn", "೯೮೪೪೫೬೭೮೯೦"),  # Kannada digits
    ("kn", "ನೈನ್ ಎಯ್ಟ್ ಫೋರ್ ಫೋರ್ ಫೈವ್ ಸಿಕ್ಸ್ ಸೆವೆನ್ ಎಯ್ಟ್ ನೈನ್ ಜೀರೋ"),  # English digits, as kn-IN writes them
    ("en", "ombattu entu naalku naalku aidu aaru elu entu ombattu sonne"),  # Kannada, as en-IN writes it
    ("kn", "nine eight ನಾಲ್ಕು ನಾಲ್ಕು 5 6 seven eight नौ zero"),  # mixed
])
def test_phone_said_in_any_language_is_stored_as_ten_digits(lang, said):
    res = extract(said, "phone", lang)
    assert value(res, "phone") == PHONE
    assert res["fields"]["phone"]["issues"] == []


def test_phone_double_triple_and_digit_by_digit():
    assert value(extract("double nine eight four triple five two one zero", "phone"), "phone") == "9984555210"
    assert value(extract("डबल नौ आठ चार ट्रिपल पांच दो एक शून्य", "phone", "hi"), "phone") == "9984555210"
    assert value(extract("ಡಬಲ್ ಒಂಬತ್ತು ಎಂಟು ನಾಲ್ಕು ಟ್ರಿಪಲ್ ಐದು ಎರಡು ಒಂದು ಸೊನ್ನೆ", "phone", "kn"), "phone") == "9984555210"


def test_incomplete_phone_is_flagged_and_asked_again_digit_by_digit():
    res = extract("nine eight four four five", "phone", fields=BEFORE_PHONE)
    assert value(res, "phone") == "98445" and res["fields"]["phone"]["issues"]  # shown as heard, never completed
    assert res["next_question"]["key"] == "phone"
    assert res["next_question"]["ack"] == MESSAGES["clarify_number"]["en"]
    assert res["missing_required"].count("phone") == 1  # cannot reach the read-back like this


def test_a_word_that_could_not_be_read_is_never_dropped_from_a_phone_number():
    # an unknown word in the middle: joining both halves would silently remove a digit
    for said in ("nine eight four four five hmm six seven eight nine zero",
                 "nine eight four four five six seven eight nine banana one"):
        res = extract(said, "phone", fields=BEFORE_PHONE)
        assert value(res, "phone") is None
        assert res["next_question"]["key"] == "phone"
        assert res["next_question"]["ack"] == MESSAGES["clarify_number"]["en"]


def test_no_number_is_never_stored_as_a_phone_number():
    for said in ("I don't know the number", "मुझे याद नहीं", "ಗೊತ್ತಿಲ್ಲ"):
        assert value(extract(said, "phone"), "phone") is None


def test_ordinary_words_are_not_digits():
    assert number_runs("I do not know") == []  # "do" is Hindi 2 only next to other numbers
    assert phone_from_speech("do you need it? it is 98445 67890") == PHONE
    assert phone_from_speech("98445 67890 and I am 42 years old") == PHONE  # the one valid number


def test_phone_said_as_words_in_the_story_is_found_only_when_complete():
    story = ("My name is Ravi Kumar. The street light near my house is broken for two weeks. "
             "My number is nine eight four four five six seven eight nine zero.")
    assert value(extract(story, mode="story"), "phone") == PHONE
    res = extract("The street light is broken for two weeks, call me on nine eight four.", mode="story")
    assert value(res, "phone") is None


# ---------------------------------------------------------------- names, as said
@pytest.mark.parametrize("lang, said, name", [
    ("en", "Ravi Kumar", "Ravi Kumar"),
    ("en", "my name is Ravi Kumar", "Ravi Kumar"),
    ("en", "I am Lakshmi Devi", "Lakshmi Devi"),
    ("hi", "रवि कुमार", "रवि कुमार"),
    ("hi", "मेरा नाम रवि कुमार है", "रवि कुमार"),
    ("hi", "मैं लक्ष्मी देवी हूँ", "लक्ष्मी देवी"),
    ("hi", "रवि कुमार जी", "रवि कुमार"),
    ("kn", "ರವಿ ಕುಮಾರ್", "ರವಿ ಕುಮಾರ್"),
    ("kn", "ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್", "ರವಿ ಕುಮಾರ್"),
    ("kn", "ರವಿ ಕುಮಾರ್ ಅಂತ", "ರವಿ ಕುಮಾರ್"),
    ("kn", "ನಾನು ಲಕ್ಷ್ಮಿ ದೇವಿ", "ಲಕ್ಷ್ಮಿ ದೇವಿ"),
    ("en", "mera naam Ravi Kumar hai", "Ravi Kumar"),
    ("en", "nanna hesaru Ravi Kumar", "Ravi Kumar"),
])
def test_name_is_kept_as_said_in_its_own_script(lang, said, name):
    assert value(extract(said, "full_name", lang), "full_name") == name


def test_name_in_another_script_than_the_conversation_is_not_translated():
    # Kannada conversation, name said in Latin letters (and the other way round): kept, and no language switch
    res = extract("Ravi Kumar", "full_name", "kn")
    assert value(res, "full_name") == "Ravi Kumar" and res["language"] == "kn" and not res["language_switched"]
    res = extract("ರವಿ ಕುಮಾರ್", "full_name", "en")
    assert value(res, "full_name") == "ರವಿ ಕುಮಾರ್" and res["language"] == "en" and not res["language_switched"]
    res = extract("रवि कुमार", "full_name", "kn")
    assert value(res, "full_name") == "रवि कुमार" and res["language"] == "kn"


def test_spelled_name():
    assert value(extract("R A V I", "full_name"), "full_name") == "Ravi"
    assert value(extract("Ravi, R. A. V. I.", "full_name"), "full_name") == "Ravi"


def test_unclear_name_asks_to_repeat_or_spell():
    for lang, said in [("en", "I am 42 years old"), ("hi", "पता नहीं मुझे इसके बारे में ठीक से याद नहीं है अभी")]:
        res = extract(said, "full_name", lang)
        assert value(res, "full_name") is None  # never a guess
        assert res["next_question"]["key"] == "full_name"
        assert res["next_question"]["ack"] == MESSAGES["clarify_name"][lang]


# ---------------------------------------------------------------- language switches never touch them
def test_switching_language_keeps_names_and_phone_numbers():
    fields = {}
    res = extract("ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್", "full_name", "kn", fields=fields)
    fields = res["fields"]
    res = extract("ಒಂಬತ್ತು ಎಂಟು ನಾಲ್ಕು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಸೊನ್ನೆ", "phone", "kn", fields=fields)
    fields = res["fields"]
    # Kannada -> English mid-conversation (a whole English sentence: the conversation follows)
    res = extract("I live at number 12, 3rd cross, Hebbal, Bengaluru 560024 near the bus stand", "address", "kn",
                  fields=fields)
    assert res["language_switched"] and res["language"] == "en"
    assert value(res, "full_name") == "ರವಿ ಕುಮಾರ್" and value(res, "phone") == PHONE
    fields = res["fields"]
    # English -> Hindi, a story-like answer that mentions other details: still unchanged
    res = extract("सड़क की बत्ती तीन हफ्ते से खराब है कृपया इसे जल्दी ठीक करवा दीजिए", "subject", "en", fields=fields)
    assert res["language"] == "hi"
    assert value(res, "full_name") == "ರವಿ ಕುಮಾರ್" and value(res, "phone") == PHONE
    # a later story mentioning another name / number never overwrites the captured ones
    res = extract("My name is Ravi Sharma and my number is 9123456780", mode="story", fields=res["fields"])
    assert value(res, "full_name") == "ರವಿ ಕುಮಾರ್" and value(res, "phone") == PHONE


def test_confirmed_details_survive_a_correction_of_another_field():
    fields = {"full_name": {"value": "ರವಿ ಕುಮಾರ್", "status": "CONFIRMED"},
              "phone": {"value": PHONE, "status": "CONFIRMED"}}
    res = extract("change the address to 12 Gandhi Nagar Tumakuru 572101", mode="correction", fields=fields)
    assert value(res, "address").startswith("12 Gandhi Nagar")
    assert value(res, "full_name") == "ರವಿ ಕುಮಾರ್" and value(res, "phone") == PHONE
    assert res["fields"]["full_name"]["status"] == "CONFIRMED"


# ---------------------------------------------------------------- corrections
def test_corrections_to_phone_and_name_in_three_languages():
    fields = {"full_name": {"value": "Ravi Kumar", "status": "CONFIRMED"},
              "phone": {"value": PHONE, "status": "CONFIRMED"}}
    res = extract("change the phone number to nine nine eight eight seven seven six six five five", mode="correction",
                  fields=fields)
    assert value(res, "phone") == "9988776655" and res["updated_keys"] == ["phone"]
    res = extract("मोबाइल नंबर 91234 56780 कर दीजिए", lang="hi", mode="correction", fields=fields)
    assert value(res, "phone") == "9123456780"
    res = extract("ಮೊಬೈಲ್ ನಂಬರ್ 9123456780 ಎಂದು ಬದಲಾಯಿಸಿ", lang="kn", mode="correction", fields=fields)
    assert value(res, "phone") == "9123456780"
    res = extract("change the name to Ravi Kumar Sharma", mode="correction", fields=fields)
    assert value(res, "full_name") == "Ravi Kumar Sharma" and value(res, "phone") == PHONE
    # a corrected value starts unconfirmed again: it is read back before the document
    assert res["fields"]["full_name"]["status"] == "UNCONFIRMED"


# ---------------------------------------------------------------- the AI model may not translate or invent them
def test_model_values_must_be_in_what_was_said():
    assert grounded("name", "रवि कुमार", "मेरा नाम रवि कुमार है")
    assert not grounded("name", "Ravi Kumar", "मेरा नाम रवि कुमार है")  # transliterated: not as said
    assert not grounded("name", "Suresh", "my name is Ravi")  # invented
    assert grounded("name", "ರವಿಕುಮಾರ್", "ನಾನು ರವಿಕುಮಾರ್‌ಗೆ ಬರೆದಿದ್ದೇನೆ")  # case ending + zero-width joiner
    assert grounded("name", "Ravi", "R A V I")  # spelled
    assert grounded("phone", PHONE, "nine eight four four five six seven eight nine zero")
    assert grounded("phone", PHONE, "+91 98445 67890")
    assert not grounded("phone", "9844567891", "98445 67890")  # a digit changed
    assert not grounded("phone", PHONE, "98445 hmm 67890")  # joined across an unclear word


def test_translated_or_invented_details_from_the_model_are_refused(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "extract", lambda *a, **k: [
        {"key": "full_name", "value": "Ravi Kumar", "confidence": 0.9, "source_quote": None},  # transliterated
        {"key": "phone", "value": "9844567891", "confidence": 0.9, "source_quote": None},  # a digit made up
        {"key": "address", "value": "Hebbal", "confidence": 0.9, "source_quote": None},  # reworded fields are fine
    ])
    res = extract("ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್, ಹೆಬ್ಬಾಳ, ನಂಬರ್ 98445 67890", mode="story", lang="kn")
    assert value(res, "full_name") is None and value(res, "phone") is None  # asked again instead
    assert value(res, "address") == "Hebbal"
    monkeypatch.setattr(llm, "extract", lambda *a, **k: [
        {"key": "full_name", "value": "ರವಿ ಕುಮಾರ್", "confidence": 0.9, "source_quote": None},
        {"key": "phone", "value": PHONE, "confidence": 0.9, "source_quote": None},
    ])
    res = extract("ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್, ನಂಬರ್ ಒಂಬತ್ತು ಎಂಟು ನಾಲ್ಕು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಸೊನ್ನೆ",
                  mode="story", lang="kn")
    assert value(res, "full_name") == "ರವಿ ಕುಮಾರ್" and value(res, "phone") == PHONE


# ---------------------------------------------------------------- the voice language check
def lid(lang, conf, duration=2.0):
    return {"language": lang, "confidence": conf, "duration": duration, "reason": None,
            "confident": conf >= config.VOICE_LID_THRESHOLDS.get(lang, 0.8)}


def test_a_name_or_number_answer_never_switches_language_or_is_asked_again():
    # Whisper often hears Indian names and digits said in English as Hindi: before, these were "unclear"
    assert voice.decide(lid("hi", 0.7), "en", "Ravi Kumar Sharma", 0.9)["action"] == "unclear"  # without the type
    assert voice.decide(lid("hi", 0.7), "en", "Ravi Kumar Sharma", 0.9, field_type="name")["action"] == "keep"
    assert voice.decide(lid("kn", 0.99), "en", "Nanjundappa", 0.9, field_type="name")["action"] == "keep"
    assert voice.decide(lid("hi", 0.7, 4.0), "en", "98445 67890", 0.9, field_type="phone")["action"] == "keep"
    # but a whole sentence in another language still switches, and garbled digits are transcribed again
    assert voice.decide(lid("en", 0.9), "hi", "माय नेम इस रवि कुमार", 0.9, field_type="name")["action"] == "switch"
    assert voice.decide(lid("hi", 0.99, 4.0), "en", "no at char char", 0.6, field_type="phone")["action"] == "switch"


def test_voice_endpoint_takes_the_field_type(monkeypatch):
    monkeypatch.setattr(voice, "identify", lambda data: {**lid("hi", 0.7), "probabilities": {}})
    body = {"audio_b64": "eA==", "recognizer_language": "en", "transcript": "Ravi Kumar Sharma", "stt_confidence": 0.9}
    assert client.post("/api/voice/language", json=body).json()["action"] == "unclear"
    j = client.post("/api/voice/language", json={**body, "field_type": "name"}).json()
    assert j["action"] == "keep" and j["language"] == "en"


# ---------------------------------------------------------------- document, read-back, saved petitions
def finalize(doc_lang, name, monkeypatch=None, model=None):
    body = dict(doc_type="govt_application", spoken_language="kn", doc_language=doc_lang,
                fields={"full_name": {"value": name, "status": "CONFIRMED"},
                        "phone": {"value": PHONE, "status": "CONFIRMED"}})
    r = client.post("/api/finalize", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_document_keeps_the_name_and_the_phone_digits():
    j = finalize("kn", "ರವಿ ಕುಮಾರ್")
    assert j["doc_fields"]["full_name"] == "ರವಿ ಕುಮಾರ್" and j["doc_fields"]["phone"] == PHONE
    j = finalize("hi", "ರವಿ ಕುಮಾರ್")  # Kannada -> Devanagari: letter by letter, and said so
    assert j["doc_fields"]["full_name"] == "रवि कुमार" and j["notes"]["full_name"]
    assert j["doc_fields"]["phone"] == PHONE  # digits are never "translated" into another script


def test_model_never_sees_a_name_already_in_the_document_script(monkeypatch):
    seen = []

    def fake_chat(system, user, name, schema):
        seen.append(user)
        return {"fields": []}

    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm, "_chat_json", fake_chat)
    j = finalize("en", "Ravi Kumar")
    assert j["doc_fields"]["full_name"] == "Ravi Kumar" and not any("Ravi Kumar" in u for u in seen)
    j = finalize("hi", "ರವಿ ಕುಮಾರ್")  # Kannada -> Hindi needs no model either
    assert j["doc_fields"]["full_name"] == "रवि कुमार" and not any("ರವಿ" in u for u in seen)


def test_model_transliteration_of_a_name_is_checked_and_flagged(monkeypatch):
    monkeypatch.setattr(config, "OPENAI_API_KEY", "sk-test")
    reply = {"value": "Sun God Kumar"}  # a "translation": words added
    monkeypatch.setattr(llm, "_chat_json", lambda *a, **k: {"fields": [
        {"key": "full_name", "value": reply["value"], "confidence": 1, "source_quote": None}]})
    j = finalize("en", "सूरज कुमार")
    assert j["doc_fields"]["full_name"] == "सूरज कुमार"  # kept as said, and the language check marks it
    assert any("kept as said" in n for n in j["notes"]["full_name"])
    reply["value"] = "Suraj Kumar"  # a transliteration: used, with a note to check the spelling
    j = finalize("en", "सूरज कुमार")
    assert j["doc_fields"]["full_name"] == "Suraj Kumar"
    assert any("check the spelling" in n for n in j["notes"]["full_name"])


def test_preview_prints_the_name_and_phone_exactly():
    for lang, name in (("en", "Ravi Kumar"), ("hi", "रवि कुमार"), ("kn", "ರವಿ ಕುಮಾರ್")):
        body = dict(doc_type="govt_application", doc_language=lang, place="Hebbal",
                    doc_fields={"full_name": name, "phone": PHONE, "address": "Hebbal 560024",
                                "subject": "x", "request_details": "x"})
        html = client.post("/api/preview", json=body).json()["html"]
        assert name in html and PHONE in html


def test_read_back_spells_the_phone_and_keeps_the_name():
    rb = client.post("/api/readback", json=dict(doc_type="govt_application", language="hi", fields={
        "full_name": {"value": "ರವಿ ಕುಮಾರ್", "status": "UNCONFIRMED"},
        "phone": {"value": PHONE, "status": "UNCONFIRMED"}})).json()
    lines = {ln["key"]: ln for ln in rb["lines"]}
    assert lines["full_name"]["value"] == "ರವಿ ಕುಮಾರ್"  # the Hindi read-back does not change the name
    assert lines["phone"]["spoken"] == "9 8 4 4 5 6 7 8 9 0"  # digit by digit, to be confirmed aloud


def test_saved_petition_keeps_names_and_phone_numbers_exactly():
    data = {"setup": {"docType": "auto", "spoken": "auto", "docLang": "auto"},
            "cur": {"lang": "en", "docType": "govt_application", "docLang": "hi"},
            "fields": {"full_name": {"value": "ರವಿ ಕುಮಾರ್", "status": "CONFIRMED"},
                       "father_or_spouse_name": {"value": "मोहन कुमार", "status": "CONFIRMED"},
                       "phone": {"value": PHONE, "status": "CONFIRMED"}},
            "docFields": {"full_name": "रवि कुमार", "phone": PHONE}}
    p = client.post("/api/petitions", json={"status": "confirmed", "data": data}).json()
    assert client.get(f"/api/petitions/{p['id']}").json()["data"] == data
    assert p["title"] == "ರವಿ ಕುಮಾರ್"
