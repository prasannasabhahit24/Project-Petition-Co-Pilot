"""Spoken-language check for the microphone (/api/voice/language, app/voice.py).

The decision rules are tested with given language-ID results (no model needed). The model itself is tested
only for what can be checked without real speech (silence, bad audio) and is skipped when it is not installed.
"""
import base64
import io
import wave

import pytest
from fastapi.testclient import TestClient

from app import config, main, voice

client = TestClient(main.app)


def lid(lang, conf, duration=4.0, reason=None):
    return {"language": lang, "confidence": conf, "duration": duration, "reason": reason,
            "confident": lang is not None and conf >= config.VOICE_LID_THRESHOLDS.get(lang, 0.8)}


# ---------------------------------------------------------------- decision rules
def test_kannada_heard_by_english_recogniser_switches():
    # measured in Chrome: Kannada speech into en-IN came back as confident English-looking words
    d = voice.decide(lid("kn", 0.99), "en", "Nanhe Saro Ravi Kumar", 0.89)
    assert d == {"action": "switch", "language": "kn", "reason": "audio"}


def test_english_and_hindi_switches():
    assert voice.decide(lid("en", 0.86), "kn", "ಮೈ ನೇಮ್ ಈಸ್ ರವಿ", 0.8)["action"] == "switch"
    assert voice.decide(lid("hi", 0.99), "en", "Mera naam Ravi hai", 0.9)["language"] == "hi"


def test_indian_english_scored_partly_hindi_does_not_switch():
    # measured: Indian-accented English often gets hi ~0.55-0.75 among en/hi/kn. Switching to Hindi needs 0.9.
    d = voice.decide(lid("hi", 0.72), "en", "My name is Ravi Kumar and I live in Hebbal", 0.92)
    assert d["action"] == "keep"


def test_same_language_keeps():
    assert voice.decide(lid("kn", 0.97), "kn", "ನನ್ನ ಹೆಸರು ರವಿ", 0.8)["action"] == "keep"


def test_selected_language_is_a_preference_not_a_lock():
    # the writer picked English: a fairly confident Kannada score (0.87) is not enough...
    assert voice.decide(lid("kn", 0.87), "en", "Nanhe Saro Ravi Kumar", 0.89, preferred="en")["action"] != "switch"
    # ...but a clear one still switches
    assert voice.decide(lid("kn", 0.98), "en", "Nanhe Saro Ravi Kumar", 0.89, preferred="en")["action"] == "switch"


def test_unclear_language_asks_again_never_guesses():
    # audio leans to Kannada but not enough, and the "English" text has no English words: do not use it
    d = voice.decide(lid("kn", 0.6), "en", "Nanhe Saro Ravi Kumar", 0.89)
    assert d == {"action": "unclear", "reason": "transcript_not_in_language"}
    # speech was heard but nothing was transcribed (a recogniser in the wrong language often returns nothing)
    assert voice.decide(lid("hi", 0.6), "kn", "", None)["reason"] == "nothing_transcribed"
    # Kannada into en-IN that looks like English words ("how to say", measured): fewer than two English words
    assert voice.decide(lid("hi", 0.58, 2.2), "en", "how to say", 0.88)["reason"] == "transcript_not_in_language"
    # audio leans elsewhere and the transcript is weak
    assert voice.decide(lid("en", 0.6), "hi", "मुख्य सड़क पर", 0.5)["reason"] == "low_confidence"


def test_silence_is_an_ordinary_repeat():
    assert voice.decide(lid(None, 0.0, 0.5, "too_short"), "en", "", None)["reason"] == "nothing_heard"
    assert voice.decide(lid(None, 0.0, 3.0, "silence"), "kn", "", None)["reason"] == "nothing_heard"


def test_short_answers_are_kept():
    # names, numbers, "yes": too short for the audio check, and no English words: keep the recogniser's text
    assert voice.decide(lid(None, 0.0, 0.8, "too_short"), "en", "Ravi Kumar", 0.9)["action"] == "keep"
    assert voice.decide(lid(None, 0.0, 0.8, "too_short"), "en", "Hebbal Bangalore 560024 Karnataka", 0.9)["action"] == "keep"


def test_without_the_model_the_transcript_decides():
    assert voice.decide(None, "en", "my name is Ravi", 0.9)["action"] == "keep"
    # Latin English from a Kannada recogniser, English in Devanagari from a Hindi one: switch to English
    assert voice.decide(None, "kn", "My name is Ravi Kumar and I live here", 0.9) == {"action": "switch", "language": "en", "reason": "transcript"}
    assert voice.decide(None, "hi", "माय नेम इस रवि कुमार थे स्ट्रीट लाइट", 0.89)["language"] == "en"
    # romanised Hindi from an English recogniser: switch to Hindi
    assert voice.decide(None, "en", "mera naam Ravi Kumar hai", 0.89)["language"] == "hi"
    # real Hindi in Devanagari is not mistaken for transliterated English
    assert voice.decide(None, "hi", "इस गाँव में मेरा घर है और मैं यहाँ रहता हूँ", 0.9)["action"] == "keep"
    assert voice.decide(None, "en", "", None)["reason"] == "nothing_heard"


def test_cross_script_markers():
    from app.detect import cross_script_language as cross
    # measured Chrome output for the wrong recogniser language
    assert cross("माय नेम इस रवि कुमार थे स्ट्रीट लाइट इन और विलेज", "hi") == "en"
    assert cross("रवि कुमार सन ऑफ़ मोहन कुमार", "hi") == "en"
    assert cross("ಮೈ ನೇಮ್ ಈಸ್ ರವಿಕುಮಾರ್", "kn") == "en"
    assert cross("ಮೇರಾ ನಾಮ್ ರವಿಕುಮಾರ್", "kn") == "hi"
    assert cross("नानू बेंगलुरु", "hi") == "kn"
    # real Hindi / Kannada is left alone
    assert cross("इस गाँव में मेरा घर है और मैं यहाँ रहता हूँ", "hi") is None
    assert cross("ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್, ನಾನು ಹೈ ಸ್ಕೂಲ್ ಹತ್ತಿರ ಇರುತ್ತೇನೆ", "kn") is None
    assert cross("मई 2020 से मैं यहाँ रहता हूँ", "hi") is None


# ---------------------------------------------------------------- endpoint
def body(**kw):
    b = {"recognizer_language": "en", "transcript": "", "audio_b64": ""}
    b.update(kw)
    return b


def test_endpoint_uses_the_audio_check(monkeypatch):
    seen = {}

    def fake(data):
        seen["bytes"] = data
        return {**lid("kn", 0.97), "probabilities": {"en": 0.02, "hi": 0.01, "kn": 0.97}}

    monkeypatch.setattr(voice, "identify", fake)
    r = client.post("/api/voice/language", json=body(audio_b64=base64.b64encode(b"webm-bytes").decode(),
                                                     transcript="Nanhe Saro Ravi Kumar", stt_confidence=0.89))
    assert r.status_code == 200, r.text
    j = r.json()
    assert seen["bytes"] == b"webm-bytes"
    assert (j["action"], j["language"], j["available"]) == ("switch", "kn", True)
    assert j["probabilities"]["kn"] == 0.97


def test_re_transcription_is_checked_with_the_same_audio_result(monkeypatch):
    def never(data):
        raise AssertionError("the audio must not be identified twice")

    monkeypatch.setattr(voice, "identify", never)
    first = {**lid("hi", 0.58, 2.2), "probabilities": {"en": 0.3, "hi": 0.58, "kn": 0.12}}
    # Kannada "yes" into hi-IN came back as "हाउ टू स्टडी" -> switched to English -> "how to say": not accepted
    j = client.post("/api/voice/language", json=body(audio_result=first, recognizer_language="en",
                                                     transcript="how to say", stt_confidence=0.88)).json()
    assert j["action"] == "unclear"
    # a good re-transcription is kept
    good = {**lid("kn", 0.97), "probabilities": {"en": 0.02, "hi": 0.01, "kn": 0.97}}
    j = client.post("/api/voice/language", json=body(audio_result=good, recognizer_language="kn",
                                                     transcript="ನನ್ನ ಹೆಸರು ರವಿ ಕುಮಾರ್", stt_confidence=0.79)).json()
    assert (j["action"], j["available"]) == ("keep", True)


def test_endpoint_without_model_falls_back_to_transcript(monkeypatch):
    def unavailable(data):
        raise voice.VoiceUnavailable("faster-whisper is not installed")

    monkeypatch.setattr(voice, "identify", unavailable)
    j = client.post("/api/voice/language", json=body(audio_b64=base64.b64encode(b"x").decode(),
                                                     transcript="my name is Ravi")).json()
    assert (j["action"], j["available"]) == ("keep", False)


def test_endpoint_rejects_bad_base64_and_survives_bad_audio(monkeypatch):
    assert client.post("/api/voice/language", json=body(audio_b64="not base64!!")).status_code == 422

    def bad(data):
        raise voice.BadAudio("not audio")

    monkeypatch.setattr(voice, "identify", bad)
    r = client.post("/api/voice/language", json=body(audio_b64=base64.b64encode(b"junk").decode(), transcript="hello there"))
    assert r.status_code == 200 and r.json()["action"] == "keep"


def test_config_and_health_report_the_voice_check():
    assert "available" in client.get("/api/config").json()["voice"]
    assert "available" in client.get("/api/health").json()["voice_language_check"]
    q = client.get("/api/config").json()["questions"]
    assert q["full_name"]["kn"] and q["full_name"]["hi"]  # the question card can follow a switch


# ---------------------------------------------------------------- the real model (skipped when not installed)
def _silent_wav(n_samples: int) -> bytes:
    """A silent 16 kHz mono WAV, built with the standard library (numpy is only installed with the voice extras)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * n_samples)
    return buf.getvalue()


@pytest.fixture
def model():
    if not voice.status()["available"] or voice._load() is None:
        pytest.skip("local voice language model not installed")


def test_model_silence_and_short_clips(model):
    assert voice.identify(_silent_wav(16000 * 3))["reason"] == "silence"
    assert voice.identify(_silent_wav(8000))["reason"] == "too_short"


def test_model_rejects_non_audio(model):
    with pytest.raises(voice.BadAudio):
        voice.identify(b"this is not audio")


# ---------------------------------------------------------------- speech detection inside a clip (numpy only)
def _bursts(level, seconds, lead=0.0, rate=16000):
    """Speech-like signal: 150 ms noise bursts at `level` RMS with 100 ms gaps, after `lead` s of near silence."""
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(1)
    t = np.arange(int(seconds * rate)) / rate
    on = ((t % 0.25) < 0.15).astype(np.float32)
    sig = rng.normal(0, level, t.size).astype(np.float32) * on
    quiet = rng.normal(0, 0.0002, int(lead * rate)).astype(np.float32)  # a real microphone is never all zeros
    return np.concatenate([quiet, sig])


def test_quiet_speaker_is_not_silence():
    # measured with a synthesised voice: speech peaking at -30 dBFS was called "silence" by the whole-clip RMS
    assert voice._speech_span(_bursts(0.005, 3.0)) is not None


def test_hiss_and_zeros_are_silence():
    np = pytest.importorskip("numpy")
    assert voice._speech_span(np.zeros(16000 * 3, dtype=np.float32)) is None
    hiss = np.random.default_rng(2).normal(0, 0.003, 16000 * 3).astype(np.float32)  # steady fan / line noise
    assert voice._speech_span(hiss) is None


def test_leading_silence_is_trimmed_before_the_check():
    span = voice._speech_span(_bursts(0.05, 2.0, lead=5.0))
    assert span is not None
    assert 4.7 * 16000 <= span[0] <= 5.0 * 16000  # starts at the speech (with ~0.2 s of context)
    assert (span[1] - span[0]) / 16000 < 2.5


def test_a_request_does_not_wait_for_a_model_that_is_still_loading(monkeypatch):
    monkeypatch.setattr(voice, "_model", None)
    monkeypatch.setattr(voice, "_error", None)
    assert voice._lock.acquire(blocking=False)  # the start-up preload / first-run download holds the lock
    try:
        import time
        t = time.time()
        assert voice._load(wait=False) is None
        assert time.time() - t < 0.5
        with pytest.raises(voice.VoiceUnavailable):
            voice.identify(b"anything")
    finally:
        voice._lock.release()


def _wav(samples) -> bytes:
    np = pytest.importorskip("numpy")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def test_model_judges_speech_duration_not_clip_length(model):
    # 6 s of quiet then 0.6 s of sound: too short to judge, although the clip is 6.6 s long
    r = voice.identify(_wav(_bursts(0.05, 0.6, lead=6.0)))
    assert r["reason"] == "too_short" and r["duration"] < 1.5


def test_model_reads_browser_opus_recordings(model):
    # what Chrome's MediaRecorder sends: WebM / Opus at 48 kHz, also cut off mid-stream (truncated upload)
    av = pytest.importorskip("av")
    np = pytest.importorskip("numpy")
    buf = io.BytesIO()
    with av.open(buf, "w", format="webm") as out:
        st = out.add_stream("libopus", rate=48000)
        st.layout = "mono"
        sig = (np.repeat(_bursts(0.1, 3.0), 3) * 32767).astype(np.int16).reshape(1, -1)  # 48 kHz
        fr = av.AudioFrame.from_ndarray(sig, format="s16", layout="mono")
        fr.sample_rate = 48000
        rs = av.AudioResampler(format=st.format.name, layout="mono", rate=48000)
        for f in rs.resample(fr) + rs.resample(None):
            for p in st.encode(f):
                out.mux(p)
        for p in st.encode(None):
            out.mux(p)
    data = buf.getvalue()
    full = voice._decode(data)
    assert abs(len(full) / 16000 - 3.0) < 0.1  # decoded at 16 kHz, full length: no speed / pitch change
    assert len(voice._decode(data[: len(data) // 2])) / 16000 > 1.0  # a cut-off recording still decodes
