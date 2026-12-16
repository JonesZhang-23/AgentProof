from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, AwareDatetime, ConfigDict


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    event_id: UUID
    project_id: UUID | None = None
    trace_id: UUID
    span_id: UUID
    parent_span_id: UUID | None = None
    sequence: int = Field(gt=0, lt=2147483647)
    event_type: Literal[
        "task_started",
        "task_completed",
        "task_failed",
        "llm_started",
        "llm_completed",
        "llm_failed",
        "tool_started",
        "tool_completed",
        "tool_failed",
        "approval_requested",
        "approval_granted",
        "approval_rejected",
        "policy_violation",
        "retry",
        "exception",
    ]
    tool_name: str | None = Field(None, max_length=128)
    input: dict = {}
    output: dict = {}
    status: str = Field(max_length=32)
    latency_ms: int = Field(0, ge=0, le=2147483647)
    token_usage: dict = {}
    timestamp: AwareDatetime
    metadata: dict = {}


class Ingest(BaseModel):
    events: list[Record] = Field(min_length=1, max_length=500)
