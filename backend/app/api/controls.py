from datetime import timedelta
from typing import Literal
import hashlib, rfc8785
from fastapi import APIRouter
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, update
from app.core.security import Auth, DBDep, need, public, owned, save
from app.models import Policy, Approval, Anomaly, Trace, now, uid, Project
from app.api.traces import scrub
from app.policies import evaluate

router = APIRouter()


class Conditions(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    amount_gt: float | None = Field(None, ge=0)
    equals: dict | None = None
    whitelist: list[str] | None = None
    blacklist: list[str] | None = None
    max_calls: int | None = Field(None, ge=0)
    max_tokens: int | None = Field(None, ge=0)
    max_budget: float | None = Field(None, ge=0)
    per_minute: int | None = Field(None, ge=1)


class Rule(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    tool: str = Field(min_length=1, max_length=128)
    action: Literal["allow", "deny", "require_approval"]
    condition: Conditions = Conditions()
    enabled: bool = True


class Patch(BaseModel):
    enabled: bool | None = None
    name: str | None = Field(None, min_length=1, max_length=128)
    tool: str | None = Field(None, min_length=1, max_length=128)
    action: Literal["allow", "deny", "require_approval"] | None = None
    condition: Conditions | None = None


async def latest(db, a, cls, tid=None):
    a.check("read")
    q = select(cls).filter_by(project_id=a.pid)
    if tid:
        q = q.filter_by(trace_id=tid)
    return [public(r) for r in await db.scalars(q.order_by(cls.created_at.desc()).limit(500))]


@router.get("/policies")
async def policies(a: Auth, db: DBDep):
    return await latest(db, a, Policy)


@router.post("/policies")
async def create(rule: Rule, a: Auth, db: DBDep):
    a.check("admin")
    p = Policy(id=uid(), project_id=a.pid, **rule.model_dump(exclude_none=True))
    db.add(p)
    await save(db, a, "policy.create", p.id)
    return public(p)


@router.patch("/policies/{id}")
async def edit(id: str, body: Patch, a: Auth, db: DBDep):
    p = await owned(db, Policy, a, id, "admin", True)
    for key, v in body.model_dump(exclude_none=True).items():
        setattr(p, key, v)
    await save(db, a, "policy.edit", id)
    return public(p)


class Request(BaseModel):
    trace_id: str
    tool_name: str = Field(min_length=1, max_length=128)
    input: dict
    approval_id: str | None = None


@router.post("/control")
async def control(body: Request, a: Auth, db: DBDep):
    a.check("control")
    t = await owned(db, Trace, a, body.trace_id, "control", True)
    need(not t.sealed and t.status == "running", 409, "Trace closed")
    try:
        binding = hashlib.sha256(
            rfc8785.dumps([a.pid, a.id, t.id, body.tool_name, body.input])
        ).hexdigest()
    except ValueError:
        need(False, 422, "Invalid parameters")
    rules = list(
        await db.scalars(select(Policy).filter_by(project_id=a.pid, enabled=True).with_for_update())
    )
    history = list(
        await db.scalars(
            select(Approval).filter_by(project_id=a.pid, trace_id=t.id).with_for_update()
        )
    )
    decision, reason = evaluate(rules, t, body, history)
    if body.approval_id:
        row = next((r for r in history if r.id == body.approval_id), None)
        if not row or row.binding != binding:
            return dict(decision="deny", reason="Approval mismatch")
        if row.status in ("approved", "pending") and row.expires_at <= now():
            row.status = "expired"
        if row.status == "pending" and decision != "deny":
            decision = "pending"
        elif row.status == "approved" and decision != "deny":
            # 条件更新确保竞争的请求中最多一个可以获得授权。
            result = await db.execute(
                update(Approval)
                .where(
                    Approval.id == row.id,
                    Approval.status == "approved",
                    Approval.expires_at > now(),
                )
                .values(status="consumed")
            )
            decision = "allow" if result.rowcount == 1 else "deny"
        else:
            decision = "deny"
        reason = row.reason or row.status
    else:
        row = Approval(
            id=uid(),
            project_id=a.pid,
            trace_id=t.id,
            actor=a.id,
            tool_name=body.tool_name,
            input=scrub(body.input),
            binding=binding,
            status={"allow": "consumed", "deny": "rejected", "pending": "pending"}[decision],
            reason=reason,
            expires_at=now() + timedelta(minutes=15),
        )
        db.add(row)
    await save(db, a, "control." + decision, row.id)
    return dict(decision=decision, reason=reason, approval_id=row.id)


@router.get("/approvals")
async def approvals(a: Auth, db: DBDep, trace_id: str | None = None):
    a.check("read")
    rows = await latest(db, a, Approval, trace_id)
    for r in rows:
        if r["status"] in ("approved", "pending") and r["expires_at"] < now().isoformat() + "Z":
            r["status"] = "expired"
    return rows


class Decision(BaseModel):
    approved: bool
    reason: str = Field(min_length=1, max_length=1000)


@router.post("/approvals/{id}")
async def review(id: str, body: Decision, a: Auth, db: DBDep):
    row = await owned(db, Approval, a, id, "admin", True)
    status = "approved" if body.approved else "rejected"
    changed = await db.execute(
        update(Approval)
        .where(Approval.id == id, Approval.status == "pending", Approval.expires_at > now())
        .values(reviewer=a.id, status=status, reason=body.reason)
    )
    need(changed.rowcount == 1, 409, "Expired or already decided")
    await save(db, a, "approval." + status, id)
    return public(row)


@router.get("/anomalies")
async def anomalies(a: Auth, db: DBDep, trace_id: str | None = None):
    return await latest(db, a, Anomaly, trace_id)


class Resolve(BaseModel):
    status: Literal["open", "ignored", "resolved"]


@router.patch("/anomalies/{id}")
async def resolve(id: str, body: Resolve, a: Auth, db: DBDep):
    row = await owned(db, Anomaly, a, id, "manage", True)
    row.status = body.status
    await save(db, a, "anomaly." + body.status, id)
    return public(row)
