import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from agentproof import AgentProof, ApprovalPending, ControlDenied, trace


@pytest.fixture
def setup(tmp_path):
    events = []
    decisions = []

    def handle(req):
        body = json.loads(req.content)
        assert req.headers["authorization"] == "Bearer test-credential"
        if req.url.path == "/api/events":
            events.extend(body["events"])
            return httpx.Response(200, json={"ok": True})
        assert req.url.path == "/api/control"
        return httpx.Response(200, json=decisions.pop(0))

    with AgentProof(
        api_key="test-credential",
        transport=httpx.MockTransport(handle),
        spool_path=tmp_path,
        interval=0.05,
    ) as c:
        yield c, events, decisions


def test_nested_and_failure(setup):
    c, e, _ = setup

    @trace
    def nested(password):
        return {
            "ok": True,
            "nested": ["test-credential", "someone@example.com", float("nan")],
            "obj": object(),
        }

    @c.trace(name="outer")
    def outer():
        assert nested("must-be-removed")["ok"]
        raise ValueError("exception must not leak")

    with pytest.raises(ValueError), c.task("test"):
        outer()
    assert c.flush()
    assert [x["event_type"] for x in e] == [
        "task_started",
        "tool_started",
        "tool_started",
        "tool_completed",
        "exception",
        "tool_failed",
        "exception",
        "task_failed",
    ]
    assert e[2]["parent_span_id"] == e[1]["span_id"]
    assert e[3]["output"]["nested"] == ["[REDACTED]", "[REDACTED]", None]
    assert e[2]["input"] == {"password": "[REDACTED]"}
    assert all(
        t not in json.dumps(e) for t in ["test-credential", "exception must", "must-be-removed"]
    )
    assert nested("outside task")["ok"]


def test_async(setup):
    c, e, _ = setup

    @trace(name="double")
    async def double(n):
        await asyncio.sleep(0.005)
        return 2 * n

    async def run(n):
        async with c.task(str(n)):
            assert await asyncio.gather(double(n), double(n)) == [2 * n, 2 * n]

    async def all_runs():
        await asyncio.gather(*map(run, range(20)))
        assert await c.aflush()

    asyncio.run(all_runs())
    groups = {x["trace_id"] for x in e}
    assert len(groups) == 20
    for trace_id in groups:
        rows = [x for x in e if x["trace_id"] == trace_id]
        assert [x["sequence"] for x in rows] == list(range(1, 7))
        assert all(x["parent_span_id"] == rows[0]["span_id"] for x in rows[1:-1])


def test_control(setup):
    c, e, d = setup
    calls = []

    def tool(amount):
        calls.append(amount)
        return amount

    approval = str(uuid4())
    d.extend(
        [
            {"decision": "pending", "approval_id": approval},
            {"decision": "allow", "approval_id": approval},
            {"decision": "deny"},
            {"decision": "pending", "approval_id": approval},
            {"decision": "allow", "approval_id": approval},
        ]
    )
    with pytest.raises(ControlDenied):
        c.controlled("refund", tool, {"amount": 5})
    with c.task("approval"):
        with pytest.raises(ApprovalPending) as pending:
            c.controlled("refund", tool, {"amount": 5})
        assert not calls
        assert (
            c.controlled("refund", tool, {"amount": 5}, approval_id=pending.value.approval_id) == 5
        )
        with pytest.raises(ControlDenied):
            c.controlled("refund", tool, {"amount": 5}, approval_id=approval)
        assert c.controlled("refund", tool, {"amount": 6}, wait=1, poll=0.1) == 6
    assert calls == [5, 6]
    assert c.flush()
    assert {x["event_type"] for x in e} >= {
        "approval_requested",
        "approval_granted",
        "approval_rejected",
    }


def test_recovery(tmp_path):
    failed = []

    def offline(req):
        failed.append(json.loads(req.content))
        raise httpx.ConnectError("offline")

    kw = {"api_key": "recovery-test", "spool_path": tmp_path, "interval": 0.05}
    c = AgentProof(**kw, transport=httpx.MockTransport(offline))
    with c.task("fail"):
        assert c.trace()(lambda: 42)() == 42
    assert not c.close(0.27)
    assert len(failed) >= 2 and failed[0] == failed[1]

    def online(req):
        assert json.loads(req.content) == failed[0]
        return httpx.Response(200, json={})

    with AgentProof(**kw, transport=httpx.MockTransport(online)) as c:
        assert c.flush()


def test_broken_disk(tmp_path):
    bad = tmp_path / "file"
    bad.write_text("file")
    with AgentProof(spool_path=bad) as client:
        with client.task("offline"):
            assert trace(lambda: 2)() == 2
            with pytest.raises(ControlDenied):
                client.controlled("boom", lambda: pytest.fail("must never execute"), {})
        assert not client.flush()


def test_langchain(setup):
    pytest.importorskip("langchain_core")
    from langchain_core.outputs import Generation, LLMResult
    from langchain_core.runnables import RunnableLambda

    from agentproof.langchain import AgentProofCallback

    c, e, _ = setup
    callback = AgentProofCallback(c, input_per_million=1, output_per_million=2)
    with c.task("lc"):
        assert RunnableLambda(lambda x: x + 1).invoke(3, config={"callbacks": [callback]}) == 4
        rid = uuid4()
        callback.on_llm_start({}, ["private prompt"], run_id=rid)
        callback.on_llm_end(
            LLMResult(
                generations=[[Generation(text="result")]],
                llm_output={"token_usage": {"prompt_tokens": 50, "completion_tokens": 100}},
            ),
            run_id=rid,
        )
        c.llm("demo", input_tokens=1, output_tokens=2, cost=0.2)
    assert c.flush()
    assert e[1]["event_type"] == "tool_started"
    assert e[3]["input"]["prompt"] == "[REDACTED]"
    assert e[4]["token_usage"]["cost"] == 0.00025
    assert e[6]["token_usage"]["total_tokens"] == 3


def test_otel(setup):
    pytest.importorskip("opentelemetry.sdk")
    from opentelemetry.sdk.trace import TracerProvider

    from agentproof.otel import AgentProofSpanProcessor

    c, e, _ = setup
    provider = TracerProvider(shutdown_on_exit=False)
    provider.add_span_processor(AgentProofSpanProcessor(c))
    tracer = provider.get_tracer("test")
    with (
        c.task("otel"),
        tracer.start_as_current_span("outer"),
        tracer.start_as_current_span("inner"),
    ):
        pass
    provider.shutdown()
    assert e[2]["parent_span_id"] == e[1]["span_id"]
    assert e[2]["metadata"]["otel_trace_id"] == e[1]["metadata"]["otel_trace_id"]


def test_cyclic_input_and_oversized_event(setup):
    c, e, _ = setup
    loop = []
    loop.extend([loop] * 128)

    @trace
    def produce(value):
        return {"blob": "a" * 20000, "credential": "sensitive", "sample": "ap_samplecredential"}

    with c.task("x" * 200):
        assert len(produce(loop)["blob"]) == 20000
    assert c.flush()
    assert len(e[0]["tool_name"]) == 128
    assert e[2]["output"] == {
        "blob": "[TRUNCATED]",
        "credential": "[REDACTED]",
        "sample": "[REDACTED]",
    }
    assert "[TRUNCATED]" in json.dumps(e[1])


def test_incomplete_approval_response(setup):
    c, _, decisions = setup
    decisions.append({"decision": "allow"})
    with c.task("authorization"), pytest.raises(ControlDenied):
        c.controlled("danger", lambda: pytest.fail("never execute"), {}, approval_id=str(uuid4()))
