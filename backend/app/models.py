from typing import Literal, Optional

from pydantic import BaseModel, Field

Lang = Literal["en", "hi", "kn"]
Status = Literal["MISSING", "UNCONFIRMED", "CONFIRMED"]


class FieldState(BaseModel):
    value: Optional[str] = None
    confidence: float = 0.0
    source_quote: Optional[str] = None
    status: Status = "MISSING"
    locked: bool = False  # edited by the writer: the AI may not overwrite it
    low_confidence: bool = False
    issues: list[str] = Field(default_factory=list)  # hard problems: re-ask / must fix
    notes: list[str] = Field(default_factory=list)  # soft warnings


class Question(BaseModel):
    key: str
    text: str  # the question itself
    label: str
    ack: Optional[str] = None  # short lead-in spoken before it ("I can help you prepare the complaint.")


class ExtractRequest(BaseModel):
    doc_type: str
    language: Lang
    utterance: str
    mode: Literal["story", "answer", "correction"] = "story"
    focus_field: Optional[str] = None
    fields: dict[str, FieldState] = Field(default_factory=dict)
    stt_confidence: Optional[float] = None
    sample_id: Optional[str] = None
    asked_keys: list[str] = Field(default_factory=list)
    followups_done: int = 0
    # Detect the language of each reply and continue the conversation in it if the citizen switches.
    auto_language: bool = False


class RefreshRequest(BaseModel):
    doc_type: str
    language: Lang
    fields: dict[str, FieldState] = Field(default_factory=dict)
    asked_keys: list[str] = Field(default_factory=list)
    followups_done: int = 0


class FieldsResponse(BaseModel):
    fields: dict[str, FieldState]
    updated_keys: list[str] = Field(default_factory=list)
    next_question: Optional[Question] = None
    question_reason: Literal["ask", "complete", "limit", "nothing_askable"] = "complete"
    missing_required: list[str] = Field(default_factory=list)
    mode: Literal["live", "demo"] = "demo"
    notice: Optional[str] = None
    language: Lang = "en"  # conversation language in effect (may differ from the request if auto-detected)
    language_switched: bool = False
    skipped: bool = False  # the citizen said "skip" / "not applicable"


class DetectRequest(BaseModel):
    text: str
    mode: Literal["story", "doc_choice"] = "story"


class DetectResponse(BaseModel):
    language: Optional[Lang] = None
    language_confidence: float = 0.0
    doc_type: Optional[str] = None
    doc_type_confidence: float = 0.0
    doc_language_requested: Optional[Lang] = None
    complaint: bool = False
    mode: Literal["live", "demo"] = "demo"


class VoiceLanguageRequest(BaseModel):
    """One utterance from the microphone: the recording (base64, in memory only) and what the browser heard."""
    audio_b64: str = Field("", max_length=1_400_000)  # ~1 MB of audio; the browser sends at most ~30 s
    recognizer_language: Lang  # the language the browser recogniser was set to
    transcript: str = ""
    stt_confidence: Optional[float] = None
    preferred_language: Optional[Lang] = None  # chosen by the writer in the selector (a preference, not a lock)
    # The audio result of an earlier call for the same recording (checking its re-transcription): no audio needed.
    audio_result: Optional[dict] = None
    # the type of the field this utterance answers ("name", "phone", ...): a name or a number never switches language
    field_type: Optional[str] = Field(None, max_length=20)


class VoiceLanguageResponse(BaseModel):
    available: bool  # is the local audio language check installed and loaded
    action: Literal["keep", "switch", "unclear"]
    language: Optional[Lang] = None  # language to switch to (action "switch") / detected language
    confidence: float = 0.0
    reason: Optional[str] = None
    duration: Optional[float] = None
    probabilities: dict[str, float] = Field(default_factory=dict)
    audio_result: Optional[dict] = None  # pass back with the re-transcription of the same recording


class ReadbackRequest(BaseModel):
    doc_type: str
    language: Lang
    fields: dict[str, FieldState]
    only_keys: Optional[list[str]] = None


class ReadbackLine(BaseModel):
    key: str
    label: str
    value: str
    spoken: str


class ReadbackResponse(BaseModel):
    text: str
    lines: list[ReadbackLine]


class FinalizeRequest(BaseModel):
    doc_type: str
    spoken_language: Lang
    doc_language: Lang
    fields: dict[str, FieldState]
    # also printed in the document, so they are translated too
    place: str = ""
    office: str = "tahsildar"
    office_other: Optional[str] = None


class FinalizeResponse(BaseModel):
    doc_fields: dict[str, str]
    notes: dict[str, list[str]] = Field(default_factory=dict)
    mode: Literal["live", "demo"] = "demo"
    place: str = ""
    office_other: Optional[str] = None
    # values still not in the document language: key -> explanation ("_place", "_office" for those two)
    language_issues: dict[str, str] = Field(default_factory=dict)


class DocumentRequest(BaseModel):
    doc_type: str
    doc_language: Lang
    office: str = "tahsildar"
    office_other: Optional[str] = None
    place: str = ""
    date: Optional[str] = None  # ISO yyyy-mm-dd
    doc_fields: dict[str, str]
    statuses: dict[str, Status] = Field(default_factory=dict)
    citizen_confirmed: bool = False
    writer_approved: bool = False
    # the writer has seen the language warnings and keeps these values as written (e.g. an official name)
    allow_mixed_language: bool = False


# --------------------------------------------------------------------------- saved petitions (history)
class PetitionSave(BaseModel):
    """The whole case as the browser holds it (setup, fields, story, document wording, ...), saved as is."""
    status: Literal["draft", "confirmed", "approved"] = "draft"
    data: dict


class PetitionSummary(BaseModel):
    id: str
    created_at: str
    updated_at: str
    status: str
    doc_type: Optional[str] = None
    language: Optional[str] = None
    doc_language: Optional[str] = None
    title: str = ""


class Petition(PetitionSummary):
    data: dict
