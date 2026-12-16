from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Text, JSON, UniqueConstraint, ForeignKey, Index, Numeric
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column as col


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def uid():
    return str(uuid4())


class Base(DeclarativeBase):
    type_annotation_map = {str: String(128), dict: JSON, list: JSON}
    id: Mapped[str] = col(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = col(default=now, index=True)


class Scoped(Base):
    __abstract__ = True
    project_id: Mapped[str] = col(ForeignKey("projects.id"), index=True)


class Linked(Scoped):
    __abstract__ = True
    trace_id: Mapped[str] = col(ForeignKey("traces.id"), index=True)


class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = col(String(254), unique=True)
    password_hash: Mapped[str] = col(String(255))


class Session(Base):
    __tablename__ = "sessions"
    user_id: Mapped[str] = col(ForeignKey("users.id"))
    refresh: Mapped[str]
    active: Mapped[bool] = col(default=True)


class Project(Base):
    __tablename__ = "projects"
    name: Mapped[str]
    description: Mapped[str] = col(Text, default="")
    archived: Mapped[bool] = col(default=False)
    next_batch: Mapped[int] = col(default=1)


class Member(Scoped):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)
    user_id: Mapped[str] = col(ForeignKey("users.id"))
    role: Mapped[str]


class Key(Scoped):
    __tablename__ = "api_keys"
    name: Mapped[str]
    digest: Mapped[str] = col(unique=True)
    prefix: Mapped[str]
    scopes: Mapped[list]
    revoked: Mapped[bool] = col(default=False)


class Agent(Scoped):
    __tablename__ = "agents"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    name: Mapped[str]


class Trace(Scoped):
    __tablename__ = "traces"
    __table_args__ = (Index("ix_trace_query", "project_id", "status", "created_at"),)
    name: Mapped[str]
    agent_id: Mapped[str | None] = col(ForeignKey("agents.id"))
    status: Mapped[str] = col(default="running")
    event_count: Mapped[int] = col(default=0)
    latency_ms: Mapped[int] = col(default=0)
    tokens: Mapped[int] = col(default=0)
    cost: Mapped[float] = col(Numeric(18, 8), default=0)
    sealed: Mapped[bool] = col(default=False)


class Span(Linked):
    __tablename__ = "spans"
    span_id: Mapped[str]
    parent_span_id: Mapped[str | None]
    tool_name: Mapped[str | None]
    __table_args__ = (UniqueConstraint("trace_id", "span_id"),)


class Event(Linked):
    __tablename__ = "execution_events"
    sequence: Mapped[int]
    event_type: Mapped[str]
    tool_name: Mapped[str | None]
    payload: Mapped[dict]
    __table_args__ = (
        UniqueConstraint("trace_id", "sequence"),
        Index("ix_event_tool", "project_id", "tool_name"),
    )


class Usage(Linked):
    __tablename__ = "token_usage"
    event_id: Mapped[str] = col(ForeignKey("execution_events.id"), unique=True)
    tokens: Mapped[int]
    cost: Mapped[float] = col(Numeric(18, 8))


class Batch(Linked):
    __tablename__ = "commitment_batches"
    __table_args__ = (UniqueConstraint("project_id", "batch"), UniqueConstraint("trace_id"))
    batch: Mapped[int]
    status: Mapped[str] = col(default="queued")
    root: Mapped[str | None]
    tx_hash: Mapped[str | None]
    event_count: Mapped[int]
    bundle: Mapped[dict | None]


class Item(Linked):
    __tablename__ = "commitment_items"
    batch_id: Mapped[str] = col(ForeignKey("commitment_batches.id"))
    event_id: Mapped[str] = col(unique=True)
    sequence: Mapped[int]
    snapshot: Mapped[dict]


class Tx(Scoped):
    __tablename__ = "blockchain_transactions"
    batch_id: Mapped[str] = col(ForeignKey("commitment_batches.id"), index=True)
    tx_hash: Mapped[str | None]
    status: Mapped[str]


class Proof(Scoped):
    __tablename__ = "merkle_proofs"
    item_id: Mapped[str] = col(ForeignKey("commitment_items.id"), unique=True)
    proof: Mapped[dict] = col(JSON)


class Check(Linked):
    __tablename__ = "verification_records"
    valid: Mapped[bool]
    issues: Mapped[list]


class Policy(Scoped):
    __tablename__ = "policies"
    name: Mapped[str]
    tool: Mapped[str]
    condition: Mapped[dict]
    action: Mapped[str]
    enabled: Mapped[bool] = col(default=True)


class Approval(Linked):
    __tablename__ = "approval_requests"
    tool_name: Mapped[str]
    input: Mapped[dict]
    binding: Mapped[str]
    actor: Mapped[str]
    status: Mapped[str]
    reason: Mapped[str] = col(Text, default="")
    expires_at: Mapped[datetime]
    reviewer: Mapped[str | None]


class Anomaly(Linked):
    __tablename__ = "anomalies"
    __table_args__ = (UniqueConstraint("trace_id", "kind", "event_id"),)
    kind: Mapped[str]
    severity: Mapped[str]
    event_id: Mapped[str]
    evidence: Mapped[str] = col(Text)
    suggestion: Mapped[str] = col(Text)
    status: Mapped[str] = col(default="open")


class Chat(Scoped):
    __tablename__ = "audit_sessions"
    actor: Mapped[str]


class Message(Scoped):
    __tablename__ = "audit_messages"
    session_id: Mapped[str] = col(ForeignKey("audit_sessions.id"))
    role: Mapped[str]
    content: Mapped[str] = col(Text)


class Report(Scoped):
    __tablename__ = "audit_reports"
    session_id: Mapped[str] = col(ForeignKey("audit_sessions.id"))
    summary: Mapped[str] = col(Text)
    steps: Mapped[list]
    evidence: Mapped[list]
    details: Mapped[dict]


class Outbox(Linked):
    __tablename__ = "outbox_events"
    __table_args__ = (UniqueConstraint("trace_id"), Index("ix_jobs", "status", "due"))
    status: Mapped[str] = col(default="queued")
    attempts: Mapped[int] = col(default=0)
    due: Mapped[datetime] = col(default=now)
    error: Mapped[str | None]


class Log(Base):
    __tablename__ = "operation_logs"
    project_id: Mapped[str | None] = col(ForeignKey("projects.id"), index=True)
    actor: Mapped[str]
    action: Mapped[str]
    subject: Mapped[str]
