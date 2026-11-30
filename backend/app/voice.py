"""Key-free spoken-language identification, run locally on the server.

Why this exists: browser speech recognition (Web Speech API) does not detect the spoken language. It transcribes
in the one language it is told to use (`rec.lang`), and speech in another language comes back as wrong-language
text (Kannada heard as English words) or as nothing. So, while the browser transcribes, it also records the same
utterance (in memory only) and sends it here. A local Whisper model (faster-whisper, CPU, no API key, no
network after the model is downloaded once) tells which of the supported languages was spoken. The browser then
switches its recogniser to that language and asks the citizen to say it again, so the text is always transcribed
by a recogniser in the right language and script.

Only language identification runs here, not transcription: browser recognition of Kannada and Hindi is much
better than a small local Whisper model. Audio is decoded in memory and discarded; nothing is written to disk.
If faster-whisper is not installed or the model cannot be loaded, `status()` says so and the app works as before
(language from the selector and from the transcribed text).
"""
import io
import logging
import re
import threading
import time
from typing import Optional

from . import config

log = logging.getLogger("petition.voice")

SUPPORTED = ("en", "hi", "kn")
# Whisper reports spoken Hindi as Urdu quite often: the two are the same spoken language.
_MERGE = {"ur": "hi"}
RATE = 16000
MAX_SECONDS = 60  # decoded at most (Whisper judges 30 s of speech; leading silence is trimmed first)

_model = None
_error: Optional[str] = None
_lock = threading.Lock()


def _load(wait: bool = True):
    """Load the model once (thread-safe). Returns it, or None with _error set.

    wait=False (a request): while another thread is still loading (the start-up preload, or a first-run
    download of the model) return None at once instead of holding the citizen's utterance for that long."""
    global _model, _error
    if _model is not None or _error is not None:
        return _model
    if not _lock.acquire(blocking=wait):
        return None  # still loading in another thread
    try:
        if _model is not None or _error is not None:
            return _model
        if not config.VOICE_LID:
            _error = "switched off (VOICE_LID=0)"
            return None
        try:
            from faster_whisper import WhisperModel  # optional dependency
        except ImportError:
            _error = "faster-whisper is not installed (pip install -r requirements-voice.txt)"
            return None
        t = time.time()
        opts = dict(device="cpu", compute_type="int8", download_root=config.VOICE_LID_MODEL_DIR or None,
                    cpu_threads=config.VOICE_LID_THREADS)
        try:  # the local copy first (baked into the Docker image / cached): no network request at all
            _model = WhisperModel(config.VOICE_LID_MODEL, local_files_only=True, **opts)
        except Exception:
            try:  # first run outside Docker: download once (~140 MB for "base") into the cache
                _model = WhisperModel(config.VOICE_LID_MODEL, **opts)
            except Exception as e:  # offline, corrupt cache, ...
                _error = f"model {config.VOICE_LID_MODEL!r} could not be loaded: {e}"
                log.warning("voice language ID unavailable: %s", _error)
                return None
        log.info("voice language-ID model %s loaded in %.1fs", config.VOICE_LID_MODEL, time.time() - t)
        return _model
    finally:
        _lock.release()


def preload() -> None:
    """Load the model in the background at start-up so the first utterance is not slow."""
    if config.VOICE_LID:
        threading.Thread(target=_load, name="voice-lid-preload", daemon=True).start()


def status() -> dict:
    if _model is not None:
        return {"available": True, "model": config.VOICE_LID_MODEL}
    if _error is not None:
        return {"available": False, "reason": _error}
    if not config.VOICE_LID:
        return {"available": False, "reason": "switched off (VOICE_LID=0)"}
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return {"available": False, "reason": "faster-whisper is not installed"}
    return {"available": True, "model": config.VOICE_LID_MODEL, "loading": True}


class VoiceUnavailable(Exception):
    pass


class BadAudio(Exception):
    pass


def _decode(data: bytes):
    """Any browser recording (webm/opus, ogg, mp4/aac, wav) -> mono float32 at 16 kHz, in memory."""
    import av
    import numpy as np
    chunks: list = []
    try:
        with av.open(io.BytesIO(data), mode="r") as box:
            stream = next(s for s in box.streams if s.type == "audio")
            res = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            n = 0
            for frame in box.decode(stream):
                frame.pts = None
                for f in res.resample(frame):
                    chunks.append(f.to_ndarray().reshape(-1))
                    n += chunks[-1].size
                if n > MAX_SECONDS * RATE:  # enough for the check (leading silence is trimmed later)
                    break
            for f in res.resample(None):  # flush: the last few milliseconds held inside the resampler
                chunks.append(f.to_ndarray().reshape(-1))
    except Exception as e:  # not audio / unsupported container; a cut-off end is fine once audio was read
        if not chunks:
            raise BadAudio(str(e)) from e
    if not chunks:
        raise BadAudio("no audio samples")
    return np.concatenate(chunks).astype(np.float32) / 32768.0


FRAME = int(0.02 * RATE)  # 20 ms energy frames
SPEECH_FLOOR = 0.0015  # frame RMS (full scale = 1.0): measured speech peaks at -30 dBFS still give ~0.005
MIN_VOICED_SECONDS = 0.3


def _speech_span(audio):
    """(start, end) sample indices of the speech in the clip, or None when there is none (silence / hiss only).

    Judged per 20 ms frame, not on the whole clip: a quiet speaker, or a long recording that is mostly pauses,
    has a low average level although the speech in it is clear (whole-clip RMS called -30 dBFS speech "silence").
    A frame is voiced when it is above an absolute floor and clearly above the clip's own noise floor."""
    import numpy as np
    n = len(audio) // FRAME
    if n == 0:
        return None
    rms = np.sqrt(np.mean(np.square(audio[: n * FRAME].reshape(n, FRAME)), axis=1))
    voiced = rms > max(SPEECH_FLOOR, 3.0 * float(np.percentile(rms, 10)))
    if voiced.sum() * FRAME < MIN_VOICED_SECONDS * RATE:
        return None
    idx = np.flatnonzero(voiced)
    pad = int(0.2 * RATE)  # keep a little context around the speech
    return max(0, idx[0] * FRAME - pad), min(len(audio), (idx[-1] + 1) * FRAME + pad)


def identify(data: bytes) -> dict:
    """Which supported language is spoken in this audio clip (webm/ogg/mp4/wav/mp3 bytes)?

    Returns language (or None), confidence (share of the supported languages, 0..1), confident (bool),
    duration (s) and reason when no language is given ("too_short", "silence", "other_language").
    """
    model = _load(wait=False)
    if model is None:
        raise VoiceUnavailable(_error or "voice language ID is still loading")

    audio = _decode(data)
    duration = len(audio) / RATE
    out = {"language": None, "confidence": 0.0, "confident": False, "duration": round(duration, 2)}
    if duration < config.VOICE_LID_MIN_SECONDS:
        return {**out, "reason": "too_short"}
    span = _speech_span(audio)
    if span is None:
        return {**out, "reason": "silence"}
    # Judge only the speech: leading / trailing silence (the citizen started late, or paused before "stop")
    # dilutes Whisper's first 30 s window. The reported duration is the speech, which is what the rules weigh.
    audio = audio[span[0]: span[1]]
    out["duration"] = round(len(audio) / RATE, 2)
    if len(audio) / RATE < config.VOICE_LID_MIN_SECONDS:
        return {**out, "reason": "too_short"}

    _, _, probs = model.detect_language(audio=audio[: 30 * RATE])
    ours: dict[str, float] = {}
    for code, p in probs:
        code = _MERGE.get(code, code)
        if code in SUPPORTED:
            ours[code] = ours.get(code, 0.0) + p
    support = sum(ours.values())
    if support <= 0:
        return {**out, "reason": "other_language"}
    lang = max(ours, key=ours.get)
    conf = ours[lang] / support
    out.update(language=lang, confidence=round(conf, 3), support=round(support, 3),
               probabilities={k: round(v / support, 3) for k, v in sorted(ours.items())})
    # "support" = how much of the model's belief is in our three languages at all. Very low means the speech is
    # probably some other language (or noise): then no language is claimed.
    if support < config.VOICE_LID_MIN_SUPPORT:
        return {**out, "language": None, "reason": "other_language"}
    out["confident"] = conf >= config.VOICE_LID_THRESHOLDS.get(lang, 0.8)
    return out


def _transcript_language(recognizer: str, transcript: str) -> Optional[str]:
    """Another language that the transcript itself shows was spoken, or None.

    A recogniser in the wrong language writes the speech phonetically: Hindi into en-IN comes back as romanised
    Hindi ("mera naam Ravi Kumar hai"), English into hi-IN / kn-IN as English in Devanagari / Kannada script
    ("माय नेम इस ..."). Both are recognisable (detect.py). Kannada into en-IN mostly is not ("Nanhe Saro Ravi
    Kumar", confidence 0.89): that needs the audio check.
    """
    from . import detect
    cross = detect.cross_script_language(transcript, recognizer)
    if cross:
        return cross
    lang, conf = detect.detect_language(transcript)
    return lang if lang and lang != recognizer and conf >= 0.7 else None


def decide(lid: Optional[dict], recognizer: str, transcript: str, stt_confidence: Optional[float],
           preferred: Optional[str] = None, field_type: Optional[str] = None) -> dict:
    """What the browser should do with one microphone utterance.

    lid: the audio check (identify()), or None when it is not available.
    keep    - the transcript is in the recogniser's language: use it.
    switch  - another supported language was spoken: switch the recogniser to `language` and transcribe the same
              recording again (or ask the citizen to say it again). This transcript is never used.
    unclear - cannot tell, and the transcript looks unreliable: ask to repeat / use the language selector.
    field_type: the type of the field this utterance answers (a follow-up question), if any.
    """
    from . import detect
    text = (transcript or "").strip()
    heard = lid.get("language") if lid else None
    # 0. A name or a phone number is the same in every language. The answer to such a question says nothing about
    #    the conversation language (Whisper often hears Indian names and digits said in English as Hindi), and it
    #    has no English words to check: it is kept as transcribed, in the recogniser's script. Only the transcript
    #    itself can show that a whole sentence in another language was said ("माय नेम इस रवि कुमार").
    if text and field_type in ("phone", "number"):
        from .service import number_runs
        runs = number_runs(text)
        # a phone answer needs a real run of digits: "no at char char" (Hindi digits heard by an English
        # recogniser) is better transcribed again in the language that was spoken
        if runs and (field_type == "number" or max(map(len, runs)) >= 6):
            return {"action": "keep", "language": recognizer, "reason": "field_number"}
    if text and field_type == "name" and not re.search(r"\d", text):
        if len(text.split()) < 5 or not _transcript_language(recognizer, text):
            return {"action": "keep", "language": recognizer, "reason": "field_name"}
    # 1. the audio clearly says another language
    if heard and heard != recognizer:
        need = config.VOICE_LID_THRESHOLDS.get(heard, 0.8)
        if preferred and preferred == recognizer:  # the writer picked this language: a stronger signal is needed
            need = max(need, 0.9)
        if lid["confidence"] >= need:
            return {"action": "switch", "language": heard, "reason": "audio"}
    # 2. the audio clearly says the recogniser's language
    if heard == recognizer and lid.get("confident"):
        return {"action": "keep", "reason": "audio"}
    # 3. the audio is unsure, too short or not available: the transcript decides
    if not text:
        if not lid or lid.get("reason") in ("silence", "too_short"):
            return {"action": "unclear", "reason": "nothing_heard"}  # an ordinary "please repeat"
        return {"action": "unclear", "reason": "nothing_transcribed"}  # speech, but no text: maybe another language
    other = _transcript_language(recognizer, text)
    if other and not (lid and lid.get("confident") and heard != other):  # unless the audio is sure of another
        return {"action": "switch", "language": other, "reason": "transcript"}
    # "Leans away": the audio was long enough to judge and does not support the recogniser's language.
    leans_away = bool(lid) and lid.get("reason") not in ("too_short", "silence") and heard != recognizer
    # Measured: Kannada into en-IN gave "Nanu Bengaluru", "how to say" (confidence ~0.89). Real English answers
    # have function words ("I live in ...", "son of ..."); names or an address have none, so this only counts
    # when the audio already leans away.
    if leans_away and recognizer == "en" and detect.english_word_count(text) < 2:
        return {"action": "unclear", "reason": "transcript_not_in_language"}
    if (leans_away and (lid.get("duration") or 0) >= 2.5 and stt_confidence is not None
            and stt_confidence < config.STT_LOW_CONFIDENCE):
        return {"action": "unclear", "reason": "low_confidence"}  # audio leans to another language, text is weak
    return {"action": "keep", "reason": "transcript"}
