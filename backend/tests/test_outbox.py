"""Real chain integration against an isolated in-memory SQL database."""

import os
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import blockchain, workers
from app.core.security import Actor
from app.models import Anomaly, Base, Batch, Event, Outbox, Project, Proof, Trace, Tx, now, uid


@pytest.fixture
async def setup_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(workers, "DB", factory)
    pid = uid()
    async with factory() as db:
        db.add(Project(id=pid, name="demo"))
        db.add(Trace(id="task", project_id=pid, name="task", event_count=3, sealed=True))
        for i in range(1, 4):
            key = uid()
            record = {
                "project_id": pid,
                "trace_id": "task",
                "event_id": key,
                "sequence": i,
                "event_type": "task_started",
            }
            db.add(
                Event(
                    id=key,
                    trace_id="task",
                    project_id=pid,
                    sequence=i,
                    event_type="task_started",
                    payload=record,
                )
            )
        db.add(Outbox(trace_id="task", project_id=pid))
        await db.commit()
    yield factory, pid
    await engine.dispose()


async def test_dead_letter_and_access(setup_db, monkeypatch):
    factory, pid = setup_db

    def unavailable(*_):
        raise TimeoutError("offline")

    monkeypatch.setattr(blockchain, "commit", unavailable)
    async with factory() as db:
        person = Actor("x", "elsewhere", "key", {"read", "write"})
        with pytest.raises(HTTPException) as error:
            await workers.export_trace("task", person, db)
        assert error.value.status_code == 404
        job = await db.scalar(select(Outbox))
        job.attempts = 5
        await db.commit()
        with pytest.raises(HTTPException) as error:
            await workers.process(db, pid, "task")
        assert error.value.status_code == 503
        assert job.status == "dead"
        assert job.error == "TimeoutError"
        with pytest.raises(HTTPException) as error:
            await workers.process(db, pid, "task")
        assert error.value.status_code == 409
        with pytest.raises(HTTPException) as error:
            await workers.process(db, pid, "task", manual=True)
        assert error.value.status_code == 503 and job.attempts == 1


async def test_lease_and_incomplete(setup_db):
    factory, pid = setup_db
    actor = Actor("x", pid, "key", {"read", "write"})
    async with factory() as db:
        assert not (await workers.verify_trace("task", actor, db))["valid"]
        row = await db.scalar(select(Event))
        assert not (await workers.verify_event("task", row.id, actor, db))["valid"]
        job = await db.scalar(select(Outbox))
        job.status = "sending"
        job.due = now() + timedelta(minutes=1)
        await db.commit()
        with pytest.raises(HTTPException) as error:
            await workers.process(db, pid, "task")
        assert error.value.detail == "Commit in progress"
        job.due = now() - timedelta(seconds=1)
        db.add(Batch(project_id=pid, trace_id="other", batch=1, event_count=1, status="failed"))
        await db.commit()
        with pytest.raises(HTTPException) as error:
            await workers.process(db, pid, "task")
        assert error.value.detail == "Earlier commitment pending"


@pytest.mark.skipif(os.getenv("AGENTPROOF_ANVIL_TEST") != "1", reason="Requires isolated Anvil")
async def test_recovery(setup_db, monkeypatch):
    assert blockchain.connect().eth.chain_id == 31337
    factory, pid = setup_db
    submit = blockchain.commit

    def lose_receipt(*args):
        submit(*args)
        raise TimeoutError("receipt lost")

    with monkeypatch.context() as patch:
        patch.setattr(blockchain, "commit", lose_receipt)
        await workers.scan()
    async with factory() as db:
        job = await db.scalar(select(Outbox))
        assert job.status == "retry"
        job.due = now() - timedelta(seconds=1)
        await db.commit()
    await workers.scan()
    await workers.scan(True)
    actor = Actor("me", pid, "admin", {"read", "write"})
    async with factory() as db:
        assert (await db.scalar(select(Outbox))).status == "done"
        assert await db.scalar(select(func.count(Batch.id))) == 1
        assert await db.scalar(select(func.count(Tx.id))) == 2
        assert await db.scalar(select(func.count(Proof.id))) == 3
        proof = await workers.export_trace("task", actor, db)
        assert len(proof["events"]) == 3
        assert proof["bundle"] == await workers.commit_trace("task", actor, db)
        assert (await workers.batches(actor, db, 10, 0))[0]["root"] == proof["bundle"]["root"]
        assert (await workers.verify_trace("task", actor, db))["valid"]
        target = await db.scalar(select(Event).filter_by(sequence=2))
        target.payload = {**target.payload, "status": "modified"}
        await db.commit()
        result = await workers.verify_trace("task", actor, db)
        assert not result["valid"]
        assert (await db.scalar(select(Anomaly))).event_id == target.id
        good_id = proof["events"][0]["event_id"]
        assert (await workers.verify_event("task", good_id, actor, db))["valid"]
        assert not (await workers.verify_event("task", target.id, actor, db))["valid"]
        assert not (await workers.verify_event("task", "unknown", actor, db))["exists"]
        target.sequence = 9
        await db.commit()
        assert (await workers.verify_event("task", target.id, actor, db))["issues"][0][
            "type"
        ] == "index_mismatch"
        assert any(
            x["type"] == "index_mismatch"
            for x in (await workers.verify_trace("task", actor, db))["issues"]
        )

        def offline(*args):
            raise TimeoutError("offline")

        monkeypatch.setattr(blockchain, "verify", offline)
        with pytest.raises(HTTPException) as error:
            await workers.verify_trace("task", actor, db)
        assert error.value.status_code == 503
