"""Transactional outbox consumer, chain reconciliation and proof API."""

import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import structlog
from celery import Celery
from fastapi import APIRouter, HTTPException, Query
from requests.exceptions import RequestException
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from web3.exceptions import Web3Exception

from app import blockchain
from app.core.db import DB, engine
from app.core.security import Auth, DBDep, need, owned, public, save
from app.models import (
    Anomaly,
    Batch,
    Check,
    Event,
    Item,
    Outbox,
    Project,
    Proof,
    Trace,
    Tx,
    now,
    uid,
)

router = APIRouter()
log = structlog.get_logger()
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chain")
CHAIN_ERRORS = (
    Web3Exception,
    RequestException,
    OSError,
    ValueError,
    RuntimeError,
    IndexError,
    KeyError,
    TypeError,
    OverflowError,
)
celery = Celery("agentproof", broker=os.getenv("REDIS_URL") or "redis://127.0.0.1:6379/0")
celery.conf.update(
    # 不开放远程 worker 管理队列。Redis 5 不支持其临时绑定依赖的 ZADD GT。
    worker_enable_remote_control=False,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    beat_schedule={
        "flush-outbox": {"task": "agentproof.flush", "schedule": 5.0, "options": {"expires": 10}},
        "reconcile": {
            "task": "agentproof.reconcile",
            "schedule": 300.0,
            "options": {"expires": 300},
        },
    },
)


async def events_for(db, pid, tid):
    statement = select(Event).filter_by(project_id=pid, trace_id=tid).order_by(Event.sequence)
    return list((await db.scalars(statement)).all())


async def batch_for(db, pid, tid, lock=False):
    statement = select(Batch).filter_by(project_id=pid, trace_id=tid)
    return await db.scalar(statement.with_for_update() if lock else statement)


async def _prepare(db, pid, tid, manual):
    # 短事务分配项目级批次号、冻结清单、领取租约。网络调用必须在提交之后执行。
    project = await db.scalar(select(Project).filter_by(id=pid).with_for_update())
    need(project and not project.archived, 403)
    trace = await db.scalar(select(Trace).filter_by(id=tid, project_id=pid).with_for_update())
    need(trace, 404)
    need(trace.sealed, 409, "Trace has not been sealed")
    job = await db.scalar(select(Outbox).filter_by(project_id=pid, trace_id=tid).with_for_update())
    need(job, 409, "Missing outbox entry")
    batch = await batch_for(db, pid, tid, lock=True)
    if batch and batch.status == "confirmed":
        return batch, None, None
    if job.status == "sending" and job.due > now():
        raise HTTPException(409, "Commit in progress")
    if not manual and (job.status == "dead" or job.due > now()):
        raise HTTPException(409, "Not due")
    if batch is None:
        pending = await db.scalar(
            select(Batch.id)
            .filter(Batch.project_id == pid, Batch.status != "confirmed")
            .limit(1)
            .with_for_update()
        )
        if pending:
            job.due = now() + timedelta(seconds=10)
            await db.commit()
            raise HTTPException(409, "Earlier commitment pending")
        events = await events_for(db, pid, tid)
        need(len(events) == trace.event_count and events, 409, "Incomplete event list")
        batch = Batch(
            id=uid(),
            project_id=pid,
            trace_id=tid,
            batch=project.next_batch,
            event_count=len(events),
        )
        project.next_batch += 1
        db.add(batch)
        await db.flush()
        items = [
            Item(
                id=uid(),
                project_id=pid,
                trace_id=tid,
                batch_id=batch.id,
                sequence=e.sequence,
                event_id=e.id,
                snapshot=e.payload,
            )
            for e in events
        ]
        db.add_all(items)
    else:
        items = list(
            await db.scalars(
                select(Item).filter_by(batch_id=batch.id, project_id=pid).order_by(Item.sequence)
            )
        )
        # 崩溃后只重用初次封存的快照。过期尝试的迟到结果不得覆盖新租约。
        await db.execute(
            update(Tx).filter_by(batch_id=batch.id, status="sending").values(status="expired")
        )
    need(
        len(items) == batch.event_count
        and all(
            (item.event_id, tid, pid, index)
            == (
                item.snapshot.get("event_id"),
                item.snapshot.get("trace_id"),
                item.snapshot.get("project_id"),
                item.snapshot.get("sequence"),
            )
            and item.sequence == index
            for index, item in enumerate(items, 1)
        ),
        409,
        "Invalid commitment snapshot",
    )
    if manual and job.status == "dead":
        job.attempts = 0
    job.attempts += 1
    job.status = batch.status = "sending"
    job.due = now() + timedelta(minutes=8)
    tx = Tx(id=uid(), project_id=pid, batch_id=batch.id, status="sending")
    db.add(tx)
    await db.commit()
    return batch, items, (tx.id, job.attempts)


async def process(db, pid, tid, manual=False):
    batch, items, lease = await _prepare(db, pid, tid, manual)
    if lease is None:
        await db.commit()
        return batch.bundle
    tx_id, attempt = lease
    failure = None
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            pool, blockchain.commit, pid, batch.batch, [item.snapshot for item in items]
        )
    except CHAIN_ERRORS as exc:
        failure = type(exc).__name__
        log.warning("commit_failed", trace=tid, attempt=attempt, category=failure)
    # 旧租约的迟到结果不能覆盖重试结果。
    job = await db.scalar(
        select(Outbox)
        .filter_by(project_id=pid, trace_id=tid)
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    tx = await db.get(Tx, tx_id, populate_existing=True, with_for_update=True)
    if job.attempts != attempt or job.status != "sending" or tx.status != "sending":
        raise HTTPException(409, "Expired worker lease")
    job.error = failure
    if failure:
        job.status = "dead" if attempt >= 6 else "retry"
        job.due = now() + timedelta(seconds=min(300, 2**attempt))
        batch.status = tx.status = "failed"
        await db.commit()
        raise HTTPException(503, f"Chain submission failed ({failure})")
    batch.bundle = result
    batch.root = result["root"]
    tx.tx_hash = batch.tx_hash = result["tx_hash"]
    tx.status = batch.status = "confirmed"
    job.status = "done"
    db.add_all(
        [
            Proof(project_id=pid, item_id=item.id, proof=proof)
            for item, proof in zip(items, result["proofs"], strict=True)
        ]
    )
    await db.commit()
    return result


async def check_trace(db, pid, tid):
    batch = await batch_for(db, pid, tid)
    if not batch or not batch.bundle:
        return {"valid": False, "root": None, "count": 0, "issues": [{"type": "uncommitted"}]}
    records = await events_for(db, pid, tid)
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            pool, blockchain.verify, batch.bundle, [e.payload for e in records]
        )
    except (KeyError, TypeError, IndexError, ValueError):
        result = {"valid": False, "root": None, "issues": [{"type": "invalid_manifest"}]}
    except CHAIN_ERRORS as exc:
        log.warning("verification_unavailable", trace=tid, category=type(exc).__name__)
        raise HTTPException(503, "Chain verification unavailable") from exc
    problems = result["issues"]
    if (batch.root, batch.batch, batch.tx_hash, pid, batch.event_count) != tuple(
        batch.bundle.get(name) for name in ("root", "batch", "tx_hash", "project", "count")
    ):
        problems.append({"type": "manifest_mismatch"})
    for event in records:
        p = event.payload
        if (
            p.get("event_id"),
            p.get("trace_id"),
            p.get("sequence"),
            p.get("project_id"),
            p.get("event_type"),
            p.get("tool_name"),
        ) != (
            event.id,
            tid,
            event.sequence,
            pid,
            event.event_type,
            event.tool_name,
        ):
            problems.append({"type": "index_mismatch", "event_id": event.id})
    result["valid"] = not problems
    if problems:
        await db.scalar(select(Trace.id).filter_by(id=tid, project_id=pid).with_for_update())
        affected = {issue["event_id"] for issue in problems if issue.get("event_id")} or {tid}
        for key in affected:
            where = {"project_id": pid, "trace_id": tid, "event_id": key, "kind": "integrity"}
            existing = await db.scalar(select(Anomaly).filter_by(**where).with_for_update())
            if not existing:
                existing = Anomaly(
                    **where,
                    severity="CRITICAL",
                    suggestion="冻结受影响数据并对照链上承诺及原始采集清单。",
                )
                db.add(existing)
            existing.status = "open"
            existing.evidence = json.dumps(
                [x for x in problems if x.get("event_id", key) == key], ensure_ascii=False
            )
    db.add(Check(project_id=pid, trace_id=tid, valid=result["valid"], issues=problems))
    await db.commit()
    return result


@router.post("/traces/{id}/commit")
async def commit_trace(id: str, a: Auth, db: DBDep):
    await owned(db, Trace, a, id, "write")
    await save(db, a, "commit_requested", id)
    # 自动消费者与手动请求可能同时领取同一任务。短暂等待消费者完成，禁止重复广播。
    for attempt in range(21):
        try:
            return await process(db, a.pid, id, manual=True)
        except HTTPException as exc:
            if attempt == 20 or exc.detail not in (
                "Commit in progress",
                "Earlier commitment pending",
            ):
                raise
            await db.rollback()
            await asyncio.sleep(0.25)


@router.post("/traces/{id}/verify")
async def verify_trace(id: str, a: Auth, db: DBDep):
    await owned(db, Trace, a, id)
    return await check_trace(db, a.pid, id)


@router.post("/traces/{id}/events/{event_id}/verify")
async def verify_event(id: str, event_id: str, a: Auth, db: DBDep):
    await owned(db, Trace, a, id)
    record = await db.scalar(select(Event).filter_by(project_id=a.pid, trace_id=id, id=event_id))
    batch = await batch_for(db, a.pid, id)
    if not record or not batch or not batch.bundle:
        issue = "missing" if not record else "uncommitted"
        return {
            "exists": bool(record),
            "valid": False,
            "root": None,
            "issues": [{"type": issue, "event_id": event_id}],
        }
    proof = await db.scalar(
        select(Proof.proof)
        .join(Item, Proof.item_id == Item.id)
        .filter(
            Item.event_id == event_id,
            Item.project_id == a.pid,
            Item.batch_id == batch.id,
            Item.trace_id == id,
            Proof.project_id == a.pid,
        )
    )
    if not proof or (
        record.payload.get("trace_id"),
        record.payload.get("event_id"),
        record.payload.get("sequence"),
    ) != (id, event_id, record.sequence):
        return {
            "exists": True,
            "valid": False,
            "root": None,
            "issues": [{"type": "index_mismatch", "event_id": event_id}],
        }
    try:
        return await asyncio.get_running_loop().run_in_executor(
            pool, blockchain.verify_event, a.pid, batch.batch, record.payload, proof
        )
    except (ValueError, TypeError, KeyError, IndexError):
        return {
            "exists": True,
            "valid": False,
            "root": None,
            "issues": [{"type": "invalid_proof", "event_id": event_id}],
        }
    except CHAIN_ERRORS as exc:
        raise HTTPException(503, "Chain verification unavailable") from exc


@router.get("/traces/{id}/export")
async def export_trace(id: str, a: Auth, db: DBDep):
    trace = await owned(db, Trace, a, id)
    batch = await batch_for(db, a.pid, id)
    return {
        "trace": public(trace),
        "bundle": batch.bundle if batch else None,
        "events": [row.payload for row in await events_for(db, a.pid, id)],
    }


@router.get("/batches")
async def batches(
    a: Auth, db: DBDep, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)
):
    a.check("read")
    result = []
    rows = list(
        await db.scalars(
            select(Batch)
            .filter_by(project_id=a.pid)
            .order_by(Batch.batch.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    grouped = {row.trace_id: [] for row in rows}
    if rows:
        for event in await db.scalars(
            select(Event)
            .filter(Event.project_id == a.pid, Event.trace_id.in_(grouped.keys()))
            .order_by(Event.sequence)
        ):
            grouped[event.trace_id].append(event.payload)
    for row in rows:
        result.append({**(row.bundle or {}), **public(row), "events": grouped[row.trace_id]})
    return result


async def scan(reconcile=False):
    async with DB() as db:
        if reconcile:
            # 优先检查尚未验证或最久未验证的批次。
            last = (
                select(Check.trace_id, func.max(Check.created_at).label("checked"))
                .group_by(Check.trace_id)
                .subquery()
            )
            query = (
                select(Batch.project_id, Batch.trace_id)
                .outerjoin(last, Batch.trace_id == last.c.trace_id)
                .filter(Batch.status == "confirmed")
                .order_by(last.c.checked, Batch.created_at)
            )
        else:
            query = (
                select(Outbox.project_id, Outbox.trace_id)
                .filter(Outbox.status.in_(["queued", "retry", "sending"]), Outbox.due <= now())
                .order_by(Outbox.due)
            )
        jobs = (await db.execute(query.limit(32))).all()
    bound = asyncio.Semaphore(4)

    # 同一项目按批次依次推进，项目之间允许并发。跨进程正确性由行锁和唯一约束保证。
    groups = {}
    for pid, tid in jobs:
        groups.setdefault(pid, []).append(tid)

    async def run(pid, traces):
        for tid in traces:
            async with bound, DB() as db:
                try:
                    await (check_trace if reconcile else process)(db, pid, tid)
                except HTTPException as exc:
                    log.info("job_deferred", trace=tid, code=exc.status_code)
                except (SQLAlchemyError, *CHAIN_ERRORS) as exc:
                    log.warning("worker_error", trace=tid, category=type(exc).__name__)

    await asyncio.gather(*(run(pid, traces) for pid, traces in groups.items()))


async def _cycle(reconcile):
    try:
        await scan(reconcile)
    finally:
        await engine.dispose()


@celery.task(name="agentproof.flush")
def flush():
    asyncio.run(_cycle(False))


@celery.task(name="agentproof.reconcile")
def reconcile():
    asyncio.run(_cycle(True))
