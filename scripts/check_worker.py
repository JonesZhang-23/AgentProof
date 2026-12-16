"""Smoke-test a real Redis broker, Celery solo worker and local Anvil in isolation."""

import argparse
import asyncio
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


async def populate(url, project):
    from app.models import Base, Event, Outbox, Project, Trace

    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine)() as db:
        db.add(Project(id=project, name="Isolated worker test"))
        db.add(
            Trace(
                id="probe", project_id=project, name="probe", sealed=True, event_count=2
            )
        )
        for i, kind in enumerate(("task_started", "task_completed"), 1):
            key = str(uuid4())
            data = {
                "event_id": key,
                "event_type": kind,
                "sequence": i,
                "project_id": project,
                "trace_id": "probe",
            }
            db.add(
                Event(
                    id=key,
                    project_id=project,
                    trace_id="probe",
                    event_type=kind,
                    sequence=i,
                    payload=data,
                )
            )
        db.add(Outbox(project_id=project, trace_id="probe"))
        await db.commit()
    await engine.dispose()


def wait_for(check, timeout=35):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.25)
    raise TimeoutError("Worker smoke test timed out")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--redis-port", type=int, default=26379)
    parser.add_argument("--enable-local-demo", action="store_true", required=True)
    args = parser.parse_args()
    port = args.redis_port
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    if not shutil.which("redis-server"):
        raise SystemExit("redis-server is required on PATH")
    from app.blockchain import connect

    if connect().eth.chain_id != 31337 or os.getenv("AGENTPROOF_SIGNING_KEY"):
        raise SystemExit(
            "Requires a local Anvil development node without a custom signing key"
        )
    project = str(uuid4())
    run_dir = ROOT / ".local" / ("worker-smoke-" + project)
    run_dir.mkdir(parents=True)
    file = run_dir / "check.db"
    url = "sqlite+aiosqlite:///" + file.as_posix()
    asyncio.run(populate(url, project))
    os.environ.update(
        PYTHONPATH=str(ROOT / "backend"),
        DATABASE_URL=url,
        REDIS_URL=f"redis://127.0.0.1:{port}/0",
    )
    from app.workers import flush, reconcile
    from redis import Redis
    from redis.exceptions import RedisError

    queue = "probe-" + project
    redis = Redis(host="127.0.0.1", port=port, socket_connect_timeout=1)

    def alive():
        try:
            return redis.ping()
        except RedisError:
            return False

    children = []
    with (run_dir / "worker.log").open("w") as log, sqlite3.connect(file) as db:

        def spawn(argv):
            children.append(
                subprocess.Popen(
                    argv,
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            )

        try:
            spawn(
                [
                    "redis-server",
                    "--bind",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--dir",
                    str(run_dir),
                ]
            )
            wait_for(alive, 10)
            if children[0].poll() is not None:
                raise RuntimeError("Test Redis startup failed")
            spawn(
                [
                    sys.executable,
                    "-m",
                    "celery",
                    "-A",
                    "app.workers:celery",
                    "worker",
                    "-P",
                    "solo",
                    "-c",
                    "1",
                    "-Q",
                    queue,
                    "--without-gossip",
                    "--without-mingle",
                    "--loglevel=INFO",
                ]
            )
            flush.apply_async(queue=queue)
            wait_for(
                lambda: (
                    db.execute("SELECT status FROM outbox_events").fetchone()[0]
                    == "done"
                )
            )
            reconcile.apply_async(queue=queue)
            wait_for(
                lambda: db.execute(
                    "SELECT count(*) FROM verification_records"
                ).fetchone()[0]
            )
            valid = db.execute("SELECT valid FROM verification_records").fetchone()[0]
            tx = db.execute(
                "SELECT tx_hash FROM commitment_batches WHERE status='confirmed'"
            ).fetchone()
            if not valid or not tx or not tx[0]:
                raise RuntimeError("Incomplete or invalid chain receipt")
            print(
                json.dumps(
                    {"project": project, "tx_hash": tx[0], "verified": bool(valid)}
                )
            )
        finally:
            redis.close()
            for child in reversed(children):
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=10)


if __name__ == "__main__":
    main()
