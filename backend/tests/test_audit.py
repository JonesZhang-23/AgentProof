import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
import secrets
import pytest
from fastapi.testclient import TestClient
from app import agents
from app.main import app
from app.agents import demo_plan, interval
from app.services.report import render
from audit_mcp import mcp

cases = json.loads(open("evaluations/cases.json", encoding="utf-8").read())


@pytest.mark.parametrize(
    "case",
    [c for c in cases if c["scope"] in {"recent", "failed", "cost"}],
    ids=lambda c: str(c["id"]),
)
def test_demo_routes(case):
    plan = demo_plan(case["question"])
    assert plan.scope == case["scope"]
    if "yesterday" in case["question"].lower() or "昨天" in case["question"]:
        assert interval(plan)["start"] < interval(plan)["end"]


@pytest.mark.asyncio
async def test_mcp_tools():
    tools = await mcp.list_tools()
    assert len(tools) == 15
    assert all(t.description and t.inputSchema for t in tools)


def test_export():
    report = {"id": "test", "summary": "核对证据", "evidence": ["[1] verify_trace"]}
    assert render(report, "pdf").body.startswith(b"%PDF")
    assert json.loads(render(report, "json").body) == report
    assert "核对证据" in render(report, "md").body.decode()


def test_streamed_audit_resumes_after_mcp_failure(monkeypatch):
    class StubSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def initialize(self):
            if not connected:
                raise ConnectionError()

        async def call_tool(self, name, arguments):
            data = {"result": []}
            if name == "get_cost_summary":
                data = {"tokens": 0, "cost": "0"}
            return SimpleNamespace(isError=False, structuredContent=data)

    @asynccontextmanager
    async def transport(*args, **kwargs):
        yield None, None, None

    connected = False
    monkeypatch.setattr(agents, "streamable_http_client", transport)
    monkeypatch.setattr(agents, "ClientSession", lambda *_: StubSession())
    with TestClient(app) as client:
        auth = client.post(
            "/api/auth/register",
            json={
                "email": "audit-" + secrets.token_hex(6) + "@example.org",
                "password": "Ap7!" + secrets.token_hex(8),
            },
        ).json()
        client.headers["Authorization"] = "Bearer " + auth["access_token"]
        client.headers["X-Project-ID"] = client.post(
            "/api/projects", json={"name": "audit"}
        ).json()["id"]
        stream = client.get("/api/audit/stream", params={"question": "Check cost"})
        messages = [
            json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")
        ]
        session = messages[0]["session_id"]
        assert messages[-1]["error"] == "Audit workflow unavailable"
        connected = True

        def unexpected_plan(question):
            raise AssertionError("Expected persisted plan")

        monkeypatch.setattr(agents, "demo_plan", unexpected_plan)
        result = client.post("/api/audit", json={"session_id": session, "question": "Check cost"})
        assert result.status_code == 200, result.text
        report = result.json()
        assert report["session_id"] == session
        assert [item["tool"] for item in report["steps"]] == ["list_traces", "get_cost_summary"]
        assert client.get("/api/reports").json()[0]["id"] == report["id"]
        assert client.get(f"/api/reports/{report['id']}/export?format=pdf").content.startswith(
            b"%PDF"
        )
