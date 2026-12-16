"""Locust workloads. Launch via run.py to capture raw data and isolate fixtures."""

import csv
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from locust import HttpUser, User, between, events, task

ROOT = Path(__file__).resolve().parents[1]
sys.path[1:1] = [str(ROOT / "backend"), str(ROOT / "sdk/src")]
MODE = os.environ["BENCH_MODE"]
OUTPUT = Path(os.environ["BENCH_DIR"])
LOG = (OUTPUT / "samples.csv").open("x", encoding="utf8", newline="")
ROWS = csv.writer(LOG)
ROWS.writerow(
    [
        "timestamp",
        "type",
        "name",
        "ms",
        "status",
        "bytes",
        "error",
        "gas",
        "tx_hash",
        "events",
    ]
)


@events.request.add_listener
def sample(
    request_type,
    name,
    response_time,
    response_length,
    exception,
    response=None,
    context=None,
    **kwargs,
):
    extra = context or {}
    ROWS.writerow(
        [
            time.time(),
            request_type,
            name,
            response_time,
            getattr(response, "status_code", ""),
            response_length,
            type(exception).__name__ if exception else "",
            extra.get("gas", ""),
            extra.get("hash", ""),
            extra.get("count", 1),
        ]
    )


@events.quitting.add_listener
def finish(**kwargs):
    LOG.close()


def records(size):
    trace_id, span_id = str(uuid4()), str(uuid4())
    return [
        {
            "event_id": str(uuid4()),
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": None,
            "sequence": i + 1,
            "event_type": "task_started"
            if i == 0
            else ("task_completed" if i == size - 1 else "retry"),
            "tool_name": "bench",
            "input": {},
            "output": {},
            "status": "success" if i == size - 1 else "running",
            "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "latency_ms": i,
            "token_usage": {},
            "metadata": {"synthetic": True},
        }
        for i in range(size)
    ]


class Collector(HttpUser):
    abstract = MODE != "api"
    wait_time = between(0.15, 0.35)

    def on_start(self):
        self.client.trust_env = False
        self.client.headers["Authorization"] = (
            "Bearer " + os.environ["AGENTPROOF_API_KEY"]
        )

    @task
    def cycle(self):
        # 每个用户维护独立 Trace。同一 Trace 的结束事件只在开始事件成功后提交。
        pair = records(2)
        for event in pair:
            if not self.client.post(
                "/api/events", name="single", json={"events": [event]}, timeout=15
            ).ok:
                return
        batch = records(10)
        if not self.client.post(
            "/api/events",
            name="batch-10",
            json={"events": batch},
            timeout=15,
            context={"count": 10},
        ).ok:
            return
        self.client.get("/api/traces", name="trace-list", timeout=15)
        self.client.get(
            "/api/traces/" + batch[0]["trace_id"], name="trace-detail", timeout=15
        )
        if trace := os.getenv("BENCH_VERIFIED_TRACE"):
            with self.client.post(
                f"/api/traces/{trace}/verify",
                name="verify-trace",
                timeout=30,
                catch_response=True,
            ) as result:
                if result.ok and result.json().get("valid") is not True:
                    result.failure("Invalid proof")


def measure(name, operation, count=1):
    started = time.perf_counter()
    error = None
    value = None
    try:
        value = operation()
    except (OSError, RuntimeError, ValueError, LookupError, ArithmeticError) as exc:
        error = exc
        raise
    finally:
        elapsed = (time.perf_counter() - started) * 1000
        info = {"count": count}
        if isinstance(value, dict) and "gas_used" in value:
            info.update(gas=value["gas_used"], hash=value["tx_hash"])
        events.request.fire(
            request_type="LOCAL",
            name=name,
            response_time=elapsed,
            response_length=0,
            exception=error,
            context=info,
        )
    return value


class LocalWork(User):
    abstract = MODE != "local"
    wait_time = between(0.01, 0.03)

    def on_start(self):
        import httpx
        from agentproof import AgentProof
        from app.merkle import build

        self.build = build
        self.data = records(64)
        self.client = AgentProof(
            endpoint="http://localhost:8000",
            api_key=uuid4().hex,
            spool_path=ROOT / ".local" / "bench-queue",
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        )
        self.operation = lambda x: sum(range(x))
        self.wrapped = self.client.trace("sum")(self.operation)

    @task
    def run_local(self):
        measure("merkle-64", lambda: self.build(self.data), 64)
        measure("plain-20", lambda: [self.operation(1000) for _ in range(20)], 20)

        def traced():
            with self.client.task("sdk-benchmark"):
                for _ in range(20):
                    self.wrapped(1000)

        measure("sdk-20", traced, 20)
        if not self.client.flush():
            raise RuntimeError("Local SDK queue failed")

    def on_stop(self):
        self.client.close()


class ChainWork(User):
    abstract = MODE != "chain"
    wait_time = between(0.1, 0.2)

    def on_start(self):
        from app.blockchain import commit, verify

        self.commit = commit
        self.verify = verify
        self.project = str(uuid4())
        self.n = 0
        # 不计入部署、项目注册、首批写入产生的冷启动成本。
        self.submit(1)

    def submit(self, size):
        self.n += 1
        data = records(size)
        bundle = self.commit(self.project, self.n, data)
        return bundle, data

    @task
    def paired(self):
        # 每轮对同样数量的事件分别执行 8 次单条提交和 1 次批量提交。
        for size in (1,) * 8 + (8,):

            def timed_submit(size=size):
                bundle, data = self.submit(size)
                self.events = data
                return bundle

            receipt = measure(f"commit-{size}", timed_submit, size)
            if size == 8:

                def checked(receipt=receipt):
                    if not self.verify(receipt, self.events)["valid"]:
                        raise ValueError("Invalid proof")

                measure("verify-8", checked, 8)
