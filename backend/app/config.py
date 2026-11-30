"""Runtime configuration, all from environment variables (see .env.example)."""
import os


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() not in ("0", "false", "no", "off")


OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
# OpenAI is optional. With no key (the default) everything runs locally and no request is ever made.
# USE_OPENAI=0 forces local mode even when a key happens to be set in the environment.
USE_OPENAI = _bool("USE_OPENAI", True)
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "").strip() or "gpt-4o-mini"
# Tried in order if OPENAI_MODEL is unknown / retired for this account.
OPENAI_FALLBACK_MODELS = [
    m.strip()
    for m in (os.getenv("OPENAI_FALLBACK_MODELS", "") or "gpt-6-luna,gpt-5.4-mini").split(",")
    if m.strip()
]
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "").strip() or None
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "25"))

# Product rules (starting values, tune against real test audio)
MAX_FOLLOWUPS = int(os.getenv("MAX_FOLLOWUPS", "10"))
LOW_CONFIDENCE_THRESHOLD = float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.85"))
STT_MIN_CONFIDENCE = float(os.getenv("STT_MIN_CONFIDENCE", "0.6"))
STT_LOW_CONFIDENCE = float(os.getenv("STT_LOW_CONFIDENCE", "0.75"))

PDF_FOOTER_NOTE = _bool("PDF_FOOTER_NOTE", True)

# Saved petitions (history): a local SQLite file. Empty = saving off. Holds personal details: keep it on this machine.
_DEFAULT_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "petitions.db")
PETITION_DB = os.getenv("PETITION_DB", _DEFAULT_DB).strip()

# Spoken-language identification for the microphone (local Whisper via faster-whisper; no key, no paid service).
# Browsers cannot tell which language is spoken, so each utterance is also checked here. 0 = off (the language
# then comes from the selector and the transcribed text only). Optional dependency: requirements-voice.txt.
VOICE_LID = _bool("VOICE_LID", True)
VOICE_LID_MODEL = os.getenv("VOICE_LID_MODEL", "").strip() or "base"  # tiny | base | small (bigger = better, slower)
VOICE_LID_MODEL_DIR = os.getenv("VOICE_LID_MODEL_DIR", "").strip()  # empty = the Hugging Face cache
VOICE_LID_THREADS = int(os.getenv("VOICE_LID_THREADS", "2"))
# Share of the probability (among en / hi / kn) needed before the recogniser is switched to that language.
# Per language: Indian-accented English is often scored as part Hindi, so switching *to* Hindi needs more.
VOICE_LID_THRESHOLDS = {
    k.strip(): float(v) for k, v in (p.split("=") for p in
                                     (os.getenv("VOICE_LID_THRESHOLDS", "") or "en=0.75,hi=0.9,kn=0.85").split(",")
                                     if "=" in p)
}
VOICE_LID_MIN_SUPPORT = float(os.getenv("VOICE_LID_MIN_SUPPORT", "0.2"))
VOICE_LID_MIN_SECONDS = float(os.getenv("VOICE_LID_MIN_SECONDS", "1.0"))  # shorter clips (a name, "yes"): no claim

# Browsers reach the API through the same origin (nginx in Docker, the Vite proxy in development), so CORS is
# only needed if another site calls the API directly. Comma-separated origins; "*" allows any (not recommended
# for public hosting). Default: the two local development origins.
# The saved petitions are on storage that does not last (a free host without a persistent disk: they are lost when
# the server restarts, sleeps or is redeployed). 1 = the app says so next to the saved petitions instead of
# "Saved on this computer". Only the wording changes; saving works the same.
HISTORY_TEMPORARY = _bool("HISTORY_TEMPORARY", False)

# Access code for the whole API (public hosting, where the frontend and the backend are on different sites and
# no proxy password can sit in front of both). Set: every /api request except the plain health check must carry it
# in the X-Access-Code header; the app asks for it once. Empty (default): no code, as on one's own computer.
# The saved petitions hold personal details and have no other login, so never host the API publicly without it.
ACCESS_CODE = os.getenv("ACCESS_CODE", "").strip()

CORS_ORIGINS = [o.strip() for o in (os.getenv("CORS_ORIGINS", "") or "http://localhost:5173,http://localhost:3000")
                .split(",") if o.strip()]
