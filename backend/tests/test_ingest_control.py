from datetime import datetime, timezone
import secrets
from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import app


def test_ingest_and_approval():
    with TestClient(app) as client:

        def send(route, data):
            return client.post("/api/" + route, json=data)

        identity = send(
            "auth/register",
            {
                "email": f"case-{secrets.token_hex(6)}@example.org",
                "password": "Ap7!" + secrets.token_hex(8),
            },
        ).json()
        client.headers["Authorization"] = "Bearer " + identity["access_token"]
        project = send("projects", {"name": "policy tests"}).json()["id"]
        client.headers["X-Project-ID"] = project
        tid, span, eid = (str(uuid4()) for _ in range(3))
        event = {
            "trace_id": tid,
            "span_id": span,
            "event_id": eid,
            "sequence": 1,
            "event_type": "task_started",
            "tool_name": "test",
            "status": "running",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "input": {"api_key": "ephemeral-test", "label": "ok"},
        }
        assert send("events", {"events": [event]}).json()["accepted"] == 1
        assert send("events", {"events": [event]}).json()["duplicates"] == 1
        assert send("events", {"events": [dict(event, tool_name="changed")]}).status_code == 409
        stored = client.get(f"/api/traces/{tid}").json()["events"][0]
        assert stored["input"] == {"api_key": "[REDACTED]", "label": "ok"}
        policy = send(
            "policies",
            {
                "name": "Refund authorization",
                "tool": "refund",
                "condition": {"amount_gt": 100, "max_calls": 1},
                "action": "require_approval",
            },
        )
        assert policy.status_code == 200
        payload = dict(trace_id=tid, tool_name="refund", input={"amount": 500})
        approval = send("control", payload).json()
        assert approval["decision"] == "pending"
        response = send(
            "approvals/" + approval["approval_id"], {"approved": True, "reason": "fake order"}
        )
        assert response.status_code == 200
        payload["approval_id"] = approval["approval_id"]
        assert send("control", dict(payload, input={"amount": 300})).json()["decision"] == "deny"
        assert send("control", payload).json()["decision"] == "allow"
        assert send("control", payload).json()["decision"] == "deny"
        assert send("control", dict(payload, approval_id=None)).json()["decision"] == "deny"
        assert len(client.get("/api/approvals").json()) == 2
        completed = dict(
            event,
            event_id=str(uuid4()),
            sequence=2,
            event_type="task_completed",
            token_usage={"total_tokens": 150, "cost": 0.05},
        )
        assert send("events", {"events": [completed]}).status_code == 200
        assert (
            send("events", {"events": [dict(event, event_id=str(uuid4()), sequence=3)]}).status_code
            == 409
        )
        listing = client.get("/api/traces", params={"status": "completed", "tool": "test"}).json()
        assert [t["id"] for t in listing] == [tid]
        assert listing[0]["tokens"] == 150
        assert client.get("/api/metrics").json()["tokens"] == 150
