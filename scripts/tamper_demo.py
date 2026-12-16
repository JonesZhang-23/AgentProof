"""Demonstrate detection in a fresh SQLite copy or a specially marked local MySQL demo."""

import argparse
import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def local_copy(file):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.blockchain import connect, verify

    require(connect().eth.chain_id == 31337, "Use local Anvil only")
    doc = json.loads(file.read_text(encoding="utf-8-sig"))
    bundle, events = doc["bundle"], doc["events"]
    require(verify(bundle, events)["valid"], "Input was not intact")
    with sqlite3.connect(":memory:") as db:
        db.execute(
            "CREATE TABLE demo_events (idx INTEGER PRIMARY KEY, payload TEXT NOT NULL)"
        )
        db.executemany(
            "INSERT INTO demo_events VALUES (?,?)", enumerate(map(json.dumps, events))
        )
        i = len(events) // 2
        target = events[i]
        changed = {**target, "output": {"demo_changed": True}}
        db.execute(
            "UPDATE demo_events SET payload=? WHERE idx=?", (json.dumps(changed), i)
        )
        current = [
            json.loads(x[0])
            for x in db.execute("SELECT payload FROM demo_events ORDER BY idx")
        ]
        result = verify(bundle, current)
        require(
            {"type": "modified", "event_id": target["event_id"]} in result["issues"],
            "Detection failed",
        )
        return result


async def mysql_demo(trace, event):
    url = make_url(os.environ["DATABASE_URL"])
    require(
        (url.drivername, url.host, url.port, url.database)
        == ("mysql+asyncmy", "127.0.0.1", 13307, "agentproof_demo")
        and not url.query,
        "Refusing non-demo database",
    )
    project = str(UUID(os.environ["AGENTPROOF_PROJECT_ID"]))
    headers = {
        "Authorization": "Bearer " + os.environ["AGENTPROOF_API_KEY"],
        "X-Project-ID": project,
    }
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8000/api/",
        headers=headers,
        trust_env=False,
        timeout=120,
    ) as client:
        endpoint = f"traces/{trace}/verify"
        before = (await client.post(endpoint)).raise_for_status().json()
        require(before["valid"], "Trace must be committed and intact")
        export = (await client.get(f"traces/{trace}/export")).raise_for_status().json()
        require(export["bundle"]["chain_id"] == 31337, "Only Anvil demo permitted")
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                where = {"pid": project, "tid": str(trace), "eid": str(event)}
                # 仅允许修改完全匹配已验证快照且明确标记为演示数据的单条记录。
                row = (
                    await conn.execute(
                        text("""
                    SELECT e.payload, b.root FROM execution_events e
                    JOIN commitment_batches b ON b.trace_id=e.trace_id AND b.project_id=e.project_id
                    WHERE e.project_id=:pid AND e.trace_id=:tid AND e.id=:eid FOR UPDATE
                """),
                        where,
                    )
                ).one()
                payload = json.loads(row.payload)
                require(
                    row.root == before["root"] and payload in export["events"],
                    "Wrong dataset",
                )
                require(
                    payload.get("metadata", {}).get("tamper_demo") is True,
                    "Missing tamper_demo marker",
                )
                payload["output"] = {"demo_changed": True, "original_event": str(event)}
                changed = await conn.execute(
                    text("""
                    UPDATE execution_events SET payload=:payload
                    WHERE project_id=:pid AND trace_id=:tid AND id=:eid
                """),
                    {**where, "payload": json.dumps(payload)},
                )
                require(changed.rowcount == 1, "Expected exactly one changed event")
        finally:
            await engine.dispose()
        result = (await client.post(endpoint)).raise_for_status().json()
        require(
            {"type": "modified", "event_id": str(event)} in result["issues"],
            "Detection failed",
        )
        report = (
            (
                await client.post(
                    "audit",
                    json={
                        "trace_id": str(trace),
                        "question": "请验证日志完整性，调查异常并引用具体事件生成审计报告。",
                    },
                )
            )
            .raise_for_status()
            .json()
        )
        return {"before": before, "after": result, "report_id": report.get("id")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enable-local-demo", action="store_true", required=True)
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--trace", type=UUID)
    parser.add_argument("--event", type=UUID)
    args = parser.parse_args()
    if args.file and not args.trace and not args.event:
        result = local_copy(args.file)
    elif args.trace and args.event and not args.file:
        result = asyncio.run(mysql_demo(args.trace, args.event))
    else:
        parser.error("Specify a file or both --trace and --event")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
