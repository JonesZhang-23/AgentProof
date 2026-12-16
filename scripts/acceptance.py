"""Run against a fresh or dedicated local demo instance."""

import asyncio
import argparse
import time
import subprocess
import sys
from uuid import UUID
import json
import os
import secrets
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import httpx
from agentproof import AgentProof, trace
from agentproof_verify import validate
from tamper_demo import mysql_demo


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--enable-local-demo", action="store_true")
    parser.add_argument("--evaluate", type=Path)
    args = parser.parse_args()
    if args.evaluate and not args.enable_local_demo:
        parser.error("--evaluate requires --enable-local-demo")
    endpoint = os.getenv("AGENTPROOF_ENDPOINT", "http://127.0.0.1:8000")
    for attempt in range(20):
        try:
            if httpx.get(endpoint + "/health", timeout=2, trust_env=False).is_success:
                break
        except httpx.TransportError:
            pass
        time.sleep(1)
    else:
        raise SystemExit("AgentProof API did not become ready")
    with httpx.Client(
        base_url=os.getenv("AGENTPROOF_ENDPOINT", "http://127.0.0.1:8000") + "/api",
        timeout=75,
    ) as api:

        def post(path, body=None):
            r = api.post(path, json=body)
            r.raise_for_status()
            return r.json()

        identity = post(
            "/auth/register",
            {
                "email": f"demo-{secrets.token_hex(6)}@example.org",
                "password": "Ap7!" + secrets.token_hex(8),
            },
        )
        api.headers["Authorization"] = "Bearer " + identity["access_token"]
        project = post("/projects", {"name": "Acceptance · Redis and refund"})["id"]
        api.headers["X-Project-ID"] = project
        key = post(
            "/keys",
            {"name": "Acceptance", "scopes": ["read", "write", "audit", "control"]},
        )["key"]
        post(
            "/policies",
            {
                "name": "Refund review",
                "tool": "refund_order",
                "condition": {"amount_gt": 100},
                "action": "require_approval",
            },
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
            client = AgentProof(
                endpoint=str(api.base_url).removesuffix("/api/"),
                api_key=key,
                spool_path=Path(temp) / "queue.db",
            )
            client.configure()

            @trace(name="inspect_memory")
            def inspect_memory():
                return {"used_mb": 951, "limit_mb": 1024}

            with client.task(
                "Redis memory and simulated refund", metadata={"tamper_demo": True}
            ) as run:
                assert inspect_memory()["used_mb"] == 951
                client.flush()
                target = {
                    "trace_id": run.trace_id,
                    "tool_name": "refund_order",
                    "input": {"amount": 500},
                }
                requested = post("/control", target)
                assert requested["decision"] == "pending"
                target["approval_id"] = requested["approval_id"]
                post(
                    "/approvals/" + target["approval_id"],
                    {"approved": True, "reason": "Simulated order"},
                )
                assert (
                    post("/control", dict(target, input={"amount": 501}))["decision"]
                    == "deny"
                )
                with ThreadPoolExecutor(max_workers=2) as workers:
                    decisions = list(
                        workers.map(
                            lambda _: post("/control", target)["decision"], range(2)
                        )
                    )
                assert sorted(decisions) == ["allow", "deny"], decisions

                def review_pending():
                    for _ in range(60):
                        response = api.get(
                            "/approvals", params={"trace_id": run.trace_id}
                        )
                        response.raise_for_status()
                        waiting = next(
                            (
                                row
                                for row in response.json()
                                if row["status"] == "pending"
                            ),
                            None,
                        )
                        if waiting:
                            post(
                                "/approvals/" + waiting["id"],
                                {"approved": True, "reason": "Simulated refund"},
                            )
                            return
                        time.sleep(0.15)
                    raise AssertionError("Approval never requested")

                with ThreadPoolExecutor(max_workers=1) as reviewer:
                    outcome = reviewer.submit(review_pending)
                    result = client.controlled(
                        "refund_order",
                        lambda amount: {"simulated": amount},
                        {"amount": 500},
                        wait=15,
                        poll=0.15,
                    )
                    outcome.result()
                    assert result == {"simulated": 500}
            assert client.close()
        url = "/traces/" + run.trace_id
        post(url + "/commit")
        verified = post(url + "/verify")
        assert verified["valid"], verified
        export = api.get(url + "/export").json()
        assert export["bundle"] and export["events"]
        report = post(
            "/audit", {"trace_id": run.trace_id, "question": "验证这次任务的执行完整性"}
        )
        assert any(
            s["tool"] == "verify_trace" and s["result"]["valid"]
            for s in report["steps"]
        ), report
        for format in ("json", "md", "pdf"):
            result = api.get(
                f"/reports/{report['id']}/export", params={"format": format}
            )
            result.raise_for_status()
            assert result.content
        b = export["bundle"]
        independent = validate(
            export,
            rpc=os.getenv("AGENTPROOF_RPC_URL", "http://127.0.0.1:18545"),
            chain_id=b["chain_id"],
            contract=b["contract"],
            project=project,
            batch=b["batch"],
        )
        assert independent["valid"], independent
        if args.enable_local_demo:
            os.environ.update(AGENTPROOF_API_KEY=key, AGENTPROOF_PROJECT_ID=project)
            target = next(
                e for e in export["events"] if e["event_type"] == "task_completed"
            )
            tamper = asyncio.run(
                mysql_demo(UUID(run.trace_id), UUID(target["event_id"]))
            )
            assert not tamper["after"]["valid"] and tamper["report_id"], tamper
            print(json.dumps(tamper))
        if args.evaluate:

            def fixture(fixture_key, name):
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
                    with AgentProof(
                        endpoint=str(api.base_url).removesuffix("/api/"),
                        api_key=fixture_key,
                        spool_path=Path(temp) / "queue.db",
                    ) as recorder:
                        with recorder.task(name) as captured:
                            inspect_memory()
                        assert recorder.flush()
                return captured.trace_id

            intact = fixture(key, "Intact evaluation fixture")
            uncommitted = fixture(key, "Uncommitted evaluation fixture")
            post("/traces/" + intact + "/commit")
            api.headers["X-Project-ID"] = post(
                "/projects", {"name": "Foreign evidence fixture"}
            )["id"]
            other = post("/keys", {"name": "Foreign", "scopes": ["read", "write"]})[
                "key"
            ]
            foreign = fixture(other, "Foreign project fixture")
            os.environ["EVAL_FIXTURES"] = json.dumps(
                dict(
                    intact=intact,
                    uncommitted=uncommitted,
                    modified=run.trace_id,
                    foreign=foreign,
                )
            )
            subprocess.run(
                [
                    sys.executable,
                    "evaluations/run.py",
                    "--mode",
                    "demo",
                    "--output",
                    str(args.evaluate),
                ],
                check=True,
            )
        print(
            json.dumps(
                dict(
                    project=project,
                    trace=run.trace_id,
                    root=verified["root"],
                    audit_steps=len(report["steps"]),
                    exports=["json", "md", "pdf"],
                )
            )
        )


if __name__ == "__main__":
    main()
