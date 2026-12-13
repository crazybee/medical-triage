"""Shared data contracts for the triage agent pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Urgency(str, Enum):
    """How quickly a patient needs to be seen."""

    EMERGENCY = "emergency"
    URGENT = "urgent"
    STANDARD = "standard"
    SELF_CARE = "self_care"


class Channel(str, Enum):
    """Where the triage request came from."""

    WEB = "web"
    PHONE = "phone"
    CHAT = "chat"


class Gender(str, Enum):
    """Sex recorded at intake. Omitted when the caller does not know it."""

    FEMALE = "female"
    MALE = "male"
    OTHER = "other"
    UNKNOWN = "unknown"


class TriageRequest(BaseModel):
    """One patient encounter submitted to the pipeline."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "patient_id": "p-100",
                "symptoms": "Sudden slurred speech and face drooping",
                "age": 66,
                "gender": "female",
                "channel": "web",
                "history": ["takes an anticoagulant"],
            }
        }
    )

    patient_id: str = Field(min_length=1, max_length=64)
    symptoms: str = Field(min_length=3, max_length=4000)
    age: int | None = Field(default=None, ge=0, le=130)
    gender: Gender | None = None
    channel: Channel = Channel.WEB
    history: list[str] = Field(default_factory=list)


class AgentTrace(BaseModel):
    """Audit record for a single agent execution."""

    agent: str
    duration_ms: float
    notes: str = ""
    data: dict[str, Any] = Field(default_factory=dict)


class TriageDecision(BaseModel):
    """The pipeline's answer for one request."""

    patient_id: str
    urgency: Urgency
    specialty: str
    rationale: str
    actions: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    escalation_required: bool = False
    reviewed: bool = False
    trace: list[AgentTrace] = Field(default_factory=list)
    correlation_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
