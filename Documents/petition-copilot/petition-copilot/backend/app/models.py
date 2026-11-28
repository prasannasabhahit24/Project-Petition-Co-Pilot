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
    text: str
    label: str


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


class FinalizeResponse(BaseModel):
    doc_fields: dict[str, str]
    notes: dict[str, list[str]] = Field(default_factory=dict)
    mode: Literal["live", "demo"] = "demo"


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
