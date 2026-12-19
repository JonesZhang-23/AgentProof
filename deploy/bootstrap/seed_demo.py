"""Seed an isolated demo project. Login is saved on the demo volume."""

import os
import secrets
from pathlib import Path
import time
from datetime import datetime, timezone
from uuid import uuid4
import json
import httpx


def main():
    if os.getenv("AUDIT_MODE", "demo") != "demo":
        return
    path = Path(os.getenv("AGENTPROOF_DEMO_STATE", "/demo/account.json"))
    if path.exists():
        return
    endpoint = os.getenv("AGENTPROOF_INTERNAL_API", "http://127.0.0.1:8000")
    with httpx.Client(base_url=endpoint + "/api/", timeout=10) as api:
        for attempt in range(30):
            try:
                if api.get(endpoint + "/health").is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(2)
        identity = {
            "email": f"local-demo-{secrets.token_hex(4)}@example.org",
            "password": "Ap7!" + secrets.token_hex(8),
        }

        def post(route, **data):
            return api.post(route, json=data).raise_for_status().json()

        api.headers["Authorization"] = (
            "Bearer " + post("auth/register", **identity)["access_token"]
        )
        api.headers["X-Project-ID"] = post(
            "projects",
            name="AgentProof Demo",
            description="Synthetic Redis diagnostics and simulated refund policy",
        )["id"]
        post(
            "policies",
            name="Refund review",
            tool="refund_order",
            condition={"amount_gt": 100},
            action="require_approval",
        )
        for i in range(4):
            tid, root, tool = (str(uuid4()) for _ in range(3))
            events = []
            for seq, (event_type, name, span, parent, output) in enumerate(
                [
                    ("task_started", "Redis diagnostics", root, None, {}),
                    ("tool_started", "inspect_memory", tool, root, {}),
                    (
                        "tool_failed" if i == 0 else "tool_completed",
                        "inspect_memory",
                        tool,
                        root,
                        {"used_mb": 930 + i},
                    ),
                    (
                        "task_failed" if i == 0 else "task_completed",
                        "Redis diagnostics",
                        root,
                        None,
                        {},
                    ),
                ],
                1,
            ):
                events.append(
                    dict(
                        event_id=str(uuid4()),
                        trace_id=tid,
                        span_id=span,
                        parent_span_id=parent,
                        sequence=seq,
                        event_type=event_type,
                        tool_name=name,
                        output=output,
                        metadata={"agent": "demo"},
                        status="failed"
                        if event_type.endswith("failed")
                        else "running"
                        if event_type.endswith("started")
                        else "success",
                        latency_ms=140 * i,
                        timestamp=datetime.now(timezone.utc).isoformat(),
                    )
                )
            post("events", events=events)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(identity, file)


if __name__ == "__main__":
    main()
