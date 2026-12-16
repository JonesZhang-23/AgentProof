import asyncio, json, re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from itertools import groupby
from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func
import rfc8785
from app.core.db import DB, cache
from app.core.security import Auth, DBDep, need, owned, public
from app.models import Project, Trace, Event, Span, Usage, Outbox, Agent, now
from app.schemas.events import Ingest
from app.repositories.events import records
from app.services.analysis import scan
from redis.exceptions import RedisError

router = APIRouter()
private = re.compile(
    "password|secret|authorization|api[_-]?key|access_token|refresh_token|private_key|cookie", re.I
)


def scrub(x):
    if isinstance(x, dict):
        return {k: "[REDACTED]" if private.search(k) else scrub(v) for k, v in x.items()}
    if isinstance(x, list):
        return [scrub(v) for v in x]
    if isinstance(x, str):
        return re.sub(r"(?i)(?:Bearer\s+|ap_|sk-)[\w.-]{16,}", "[REDACTED]", x)
    return x


def amount(usage):
    try:
        n = int(
            usage.get(
                "total_tokens",
                int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0)),
            )
        )
        cost = Decimal(str(usage.get("cost", 0)))
        need(0 <= n <= 10**8 and cost.is_finite() and 0 <= cost <= 10**7, 422, "Invalid usage")
        return n, cost.quantize(Decimal(".00000001"))
    except (TypeError, ValueError, InvalidOperation):
        need(False, 422, "Invalid usage")


@router.post("/events")
async def ingest(body: Ingest, a: Auth, db: DBDep):
    a.check("write")
    # 项目行锁保证同一批重传与并发创建不会重复计费。
    await db.scalar(select(Project).filter_by(id=a.pid).with_for_update())
    count = 0
    for tid, group in groupby(
        sorted(body.events, key=lambda x: (x.trace_id, x.sequence)), key=lambda x: str(x.trace_id)
    ):
        group = list(group)
        t = await db.scalar(select(Trace).filter_by(id=tid).with_for_update())
        if not t:
            agent_name = str(group[0].metadata.get("agent", "default"))[:128]
            agent = await db.scalar(select(Agent).filter_by(project_id=a.pid, name=agent_name))
            if not agent:
                agent = Agent(project_id=a.pid, name=agent_name)
                db.add(agent)
                await db.flush()
            t = Trace(
                id=tid, project_id=a.pid, name=group[0].tool_name or "Agent", agent_id=agent.id
            )
            db.add(t)
            await db.flush()
        need(t.project_id == a.pid, 409, "Conflicting trace")
        ids = [str(e.event_id) for e in group]
        prior = {
            r.id: r.payload
            for r in await db.scalars(select(Event).filter(Event.id.in_(ids)).with_for_update())
        }
        spans = set(
            await db.scalars(select(Span.span_id).filter_by(trace_id=tid).with_for_update())
        )
        changed = False
        for e in group:
            need(not e.project_id or str(e.project_id) == a.pid)
            e.timestamp = e.timestamp.astimezone(timezone.utc)
            d = scrub(e.model_dump(mode="json"))
            d["project_id"] = a.pid
            try:
                need(len(rfc8785.dumps(d)) <= 524288, 413, "Event too large")
            except ValueError:
                need(False, 422, "Unsupported JSON")
            eid = d["event_id"]
            if eid in prior:
                need(prior[eid] == d, 409, "Conflicting event")
                continue
            need(not t.sealed, 409, "Trace closed")
            prior[eid] = d
            count += 1
            changed = True
            common = dict(project_id=a.pid, trace_id=tid)
            db.add(
                Event(
                    **common,
                    id=eid,
                    sequence=e.sequence,
                    event_type=e.event_type,
                    tool_name=e.tool_name,
                    payload=d,
                )
            )
            if d["span_id"] not in spans:
                db.add(
                    Span(
                        **common,
                        span_id=d["span_id"],
                        parent_span_id=d["parent_span_id"],
                        tool_name=d["tool_name"],
                    )
                )
                spans.add(d["span_id"])
            t.event_count += 1
            if e.token_usage:
                n, cost = amount(e.token_usage)
                t.tokens += n
                t.cost = Decimal(t.cost) + cost
                db.add(Usage(**common, event_id=eid, tokens=n, cost=cost))
            if not e.parent_span_id:
                if e.event_type == "task_started":
                    t.name = d["tool_name"] or "Agent"
                if e.event_type in ("task_completed", "task_failed"):
                    t.status = e.event_type.split("_")[1]
                    t.latency_ms = e.latency_ms
        if changed and t.status != "running":
            await db.flush()
            rows = await records(db, a.pid, tid)
            if (
                len(rows) == rows[-1]["sequence"]
                and rows[-1]["event_type"] in ("task_completed", "task_failed")
                and not rows[-1]["parent_span_id"]
            ):
                t.sealed = True
                db.add(Outbox(project_id=a.pid, trace_id=tid))
            await scan(db, t, rows)
    await db.commit()
    if cache:
        try:
            await cache.incr("revision:" + a.pid)
        except RedisError:
            pass
    return dict(accepted=count, duplicates=len(body.events) - count)


@router.get("/traces")
async def traces(
    a: Auth,
    db: DBDep,
    status: str | None = None,
    tool: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    a.check("read")
    q = select(Trace).filter_by(project_id=a.pid)
    if status:
        q = q.where(Trace.status == status)
    if tool:
        q = q.where(
            Trace.id.in_(select(Event.trace_id).filter_by(project_id=a.pid, tool_name=tool))
        )
    for when, after in [(start, True), (end, False)]:
        if when:
            value = when.astimezone(timezone.utc).replace(tzinfo=None) if when.tzinfo else when
            q = q.where(Trace.created_at >= value if after else Trace.created_at < value)
    return [
        public(t)
        for t in await db.scalars(
            q.order_by(Trace.created_at.desc(), Trace.id).offset(offset).limit(limit)
        )
    ]


@router.get("/traces/{id}")
async def detail(id: str, a: Auth, db: DBDep):
    t = await owned(db, Trace, a, id)
    return dict(
        public(t),
        events=await records(db, a.pid, id),
        spans=[public(s) for s in await db.scalars(select(Span).filter_by(trace_id=id))],
    )


@router.get("/metrics")
async def metrics(a: Auth, db: DBDep):
    a.check("read")
    key = None
    if cache:
        try:
            key = "metrics:" + a.pid + ":" + str(await cache.get("revision:" + a.pid))
            hit = await cache.get(key)
            if hit:
                return json.loads(hit)
        except RedisError:
            key = None
    count, tokens, cost = (
        await db.execute(
            select(func.count(), func.sum(Trace.tokens), func.sum(Trace.cost)).where(
                Trace.project_id == a.pid
            )
        )
    ).one()
    result = dict(count=count, tokens=int(tokens or 0), cost=str(cost or 0))
    if key:
        try:
            await cache.setex(key, 15, json.dumps(result))
        except RedisError:
            pass
    return result


@router.get("/stream")
async def stream(request: Request, a: Auth, db: DBDep):
    a.check("read")
    await db.commit()

    async def generate():
        seen = set()
        for i in range(600):
            if await request.is_disconnected():
                break
            async with DB() as conn:
                rows = list(
                    await conn.scalars(
                        select(Event)
                        .filter_by(project_id=a.pid)
                        .order_by(Event.created_at.desc(), Event.id.desc())
                        .limit(500)
                    )
                )
            for row in reversed(rows):
                if row.id not in seen:
                    yield "data: " + json.dumps(row.payload, ensure_ascii=False) + "\n\n"
            seen = {r.id for r in rows}
            if i % 15 == 0:
                yield ": heartbeat\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(
        generate(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )
