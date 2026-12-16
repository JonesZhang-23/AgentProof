import json
import runpy
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from agentproof import cli


@pytest.fixture
def service(monkeypatch, tmp_path):
    requests = []
    events = []
    approval = str(uuid4())

    def handle(request):
        requests.append(request)
        path = request.url.path
        if path == "/api/control":
            body = json.loads(request.content)
            assert body["tool_name"] == "refund_order"
            assert body["input"] == {"order_id": "10086", "amount": 500}
            if body["approval_id"] is None:
                return httpx.Response(200, json={"decision": "pending", "approval_id": approval})
            assert body["approval_id"] == approval
            return httpx.Response(200, json={"decision": "allow", "approval_id": approval})
        if path == "/api/events":
            events.extend(json.loads(request.content)["events"])
        return httpx.Response(200, json={"valid": True})

    original = httpx.Client

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handle)
        return original(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("AGENTPROOF_API_KEY", uuid4().hex)
    monkeypatch.delenv("AGENTPROOF_ENDPOINT", raising=False)
    monkeypatch.setenv("AGENTPROOF_SPOOL_PATH", str(tmp_path / "queue"))
    return requests, events


def test_cli(service, monkeypatch, tmp_path):
    requests, _ = service
    identifier = str(uuid4())

    def call(*args):
        monkeypatch.setattr(sys, "argv", ["agentproof", *args])
        assert cli.main() == 0

    call("--endpoint", "http://127.0.0.1:8000", "init")
    call("status")
    call("traces")
    call("verify", identifier)
    call("audit", identifier)
    output = tmp_path / "proof.json"
    call("export", identifier, "-o", str(output))
    assert json.loads(output.read_text())["valid"]
    assert [req.url.path for req in requests] == [
        "/api/me",
        "/api/traces",
        f"/api/traces/{identifier}/verify",
        "/api/audit",
        f"/api/traces/{identifier}/export",
    ]
    assert all(req.url.host == "127.0.0.1" for req in requests)
    with pytest.raises(SystemExit):
        call("export", identifier, "-o", str(output))


@pytest.mark.parametrize(
    "relative",
    [
        "basic-agent/main",
        "basic-agent/anomalies",
        "rag-agent/main",
        "approval-agent/main",
        "langchain-agent/main",
        "langgraph-agent/main",
    ],
)
def test_examples(service, relative):
    if relative.startswith(("approval", "langgraph")):
        pytest.importorskip("langgraph")
    if relative.startswith("langchain"):
        pytest.importorskip("langchain_core")
    _, events = service
    path = Path(__file__).resolve().parents[2] / "examples" / (relative + ".py")
    runpy.run_path(str(path), run_name="__main__")
    types = [row["event_type"] for row in events]
    assert types[0] == "task_started" and "tool_started" in types
    assert types[-1] == ("task_failed" if relative.endswith("anomalies") else "task_completed")
    if relative.startswith("approval"):
        assert types.index("approval_requested") < types.index("approval_granted")
        assert events[-1]["output"]["simulated_refund"] == 500
