import asyncio
import contextvars
import inspect
import json
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import wraps
from uuid import uuid4

import httpx

from .redaction import clean
from .transport import Delivery

_current = contextvars.ContextVar("agentproof_span", default=None)
_default = contextvars.ContextVar("agentproof_client", default=None)


def new_id():
    return str(uuid4())


def as_dict(obj):
    return obj if isinstance(obj, dict) else {"value": obj}


@dataclass
class Run:
    trace_id: str = field(default_factory=new_id)
    counter: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)


class Span:
    def __init__(self, client, name, kind, inputs, parent=None, metadata=None):
        self.client = client
        self.run = parent.run if parent else Run()
        self.span_id = new_id()
        self.parent_span_id = parent.span_id if parent else None
        self.trace_id = self.run.trace_id
        self.name, self.kind = name, kind
        self.inputs, self.output, self.metadata = inputs, {}, metadata or {}
        self.started = time.monotonic()

    def event(
        self, event_type, status="success", *, inputs=None, output=None, usage=None, metadata=None
    ):
        try:
            with self.run.lock:
                # 序号分配与持久化在同一个临界区，避免并行工具事件乱序。
                payload = {
                    "event_id": new_id(),
                    "trace_id": self.trace_id,
                    "span_id": self.span_id,
                    "parent_span_id": self.parent_span_id,
                    "sequence": self.run.counter + 1,
                    "event_type": event_type,
                    "tool_name": self.name,
                    "input": as_dict({} if inputs is None else inputs),
                    "output": as_dict({} if output is None else output),
                    "status": status,
                    "latency_ms": max(0, int((time.monotonic() - self.started) * 1000)),
                    "timestamp": datetime.now(UTC)
                    .isoformat(timespec="milliseconds")
                    .replace("+00:00", "Z"),
                    "token_usage": usage or {},
                    "metadata": {**self.metadata, **(metadata or {})},
                }
                if self.client.project_id:
                    payload["project_id"] = self.client.project_id
                for key in ("tool_name", "input", "output", "metadata", "token_usage"):
                    payload[key] = clean(payload[key], self.client.secrets)
                if isinstance(payload["tool_name"], str):
                    payload["tool_name"] = payload["tool_name"][:128]
                # 保留协议字段与计量，超大负载用标记替代，避免阻塞整个待上报队列。
                if len(json.dumps(payload, ensure_ascii=False).encode()) > 510000:
                    payload["input"] = {"__truncated__": True}
                    payload["output"] = {"__truncated__": True}
                    payload["metadata"] = {"__truncated__": True}
                if self.client.delivery.append(payload):
                    self.run.counter += 1
        except (
            httpx.HTTPError,
            LookupError,
            AttributeError,
            TypeError,
            ValueError,
            RuntimeError,
            ArithmeticError,
            OSError,
        ):
            self.client.delivery.dropped += 1

    def start(self):
        self.started = time.monotonic()
        self.event(self.kind + "_started", "running", inputs=self.inputs)
        return self

    def finish(self, error=None, usage=None):
        if error is not None:
            self.event("exception", "failed", metadata={"error_type": type(error).__name__})
            if self.kind != "llm":
                self.event(self.kind + "_failed", "failed")
        else:
            self.event(self.kind + "_completed", output=self.output, usage=usage)

    def __enter__(self):
        self.token = _current.set(self)
        return self.start()

    def __exit__(self, exc_type, exc, tb):
        try:
            self.finish(exc)
        finally:
            _current.reset(self.token)

    async def __aenter__(self):
        return self.__enter__()

    async def __aexit__(self, *args):
        self.__exit__(*args)


class ControlDenied(PermissionError):
    """The tool was not authorized and must not be called."""


class ApprovalPending(ControlDenied):
    def __init__(self, approval_id):
        self.approval_id = approval_id
        super().__init__("Awaiting approval")


class AgentProof:
    def __init__(
        self,
        endpoint=None,
        api_key=None,
        *,
        project_id=None,
        spool_path=None,
        batch_size=50,
        interval=0.5,
        timeout=5,
        transport=None,
        secrets=(),
    ):
        endpoint = endpoint or os.getenv("AGENTPROOF_ENDPOINT", "http://localhost:8000")
        spool_path = spool_path or os.getenv("AGENTPROOF_SPOOL_PATH")
        key = api_key or os.getenv("AGENTPROOF_API_KEY", "")
        self.project_id = project_id
        self.secrets = (key, *secrets)
        self.delivery = Delivery(
            endpoint, key, spool_path, batch_size, interval, timeout, transport
        )

    def configure(self):
        _default.set(self)
        return self

    def current(self):
        span = _current.get()
        return span if span and span.client is self else None

    def task(self, name, metadata=None):
        return Span(self, name, "task", {}, self.current(), metadata)

    def trace(self, name=None):
        return trace(name=name, client=self)

    def llm(self, model, *, input_tokens, output_tokens, cost, output=None):
        if parent := self.current():
            child = Span(self, model, "llm", {}, parent).start()
            child.output = output
            child.finish(
                usage={
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": input_tokens + output_tokens,
                    "cost": cost,
                }
            )

    def flush(self, timeout=5):
        return self.delivery.flush(timeout)

    async def aflush(self, timeout=5):
        return await asyncio.to_thread(self.flush, timeout)

    def close(self, timeout=5):
        if _default.get() is self:
            _default.set(None)
        return self.delivery.close(timeout)

    def __enter__(self):
        return self.configure()

    def __exit__(self, *args):
        self.close()

    def _authorize(self, span, params, approval_id):
        try:
            if not self.flush():
                raise ControlDenied("Trace upload failed")
            result = self.delivery.request(
                "POST",
                "control",
                json={
                    "trace_id": span.trace_id,
                    "tool_name": span.name,
                    "input": params,
                    "approval_id": approval_id,
                },
            )
            decision = result["decision"]
            ref = result.get("approval_id")
            if approval_id and ref != approval_id:
                raise ControlDenied("Approval mismatch")
            if decision == "pending" and isinstance(ref, str) and ref:
                if not approval_id:
                    span.event(
                        "approval_requested",
                        "pending",
                        inputs=params,
                        metadata={"approval_id": ref},
                    )
                raise ApprovalPending(ref)
            if decision != "allow":
                raise ControlDenied("Policy denied")
            if approval_id:
                span.event("approval_granted", metadata={"approval_id": approval_id})
        except ApprovalPending:
            raise
        except (
            httpx.HTTPError,
            LookupError,
            AttributeError,
            TypeError,
            ValueError,
            RuntimeError,
            ArithmeticError,
            OSError,
        ):
            span.event(
                "approval_rejected" if approval_id else "policy_violation",
                "denied",
                metadata={"approval_id": approval_id},
            )
            raise ControlDenied("Authorization denied or unavailable") from None

    def controlled(self, name, tool, params, *, approval_id=None, wait=0, poll=1):
        parent = self.current()
        if not parent:
            raise ControlDenied("An active task is required")
        # 复制 JSON 参数。审批等待期间，调用方对原始对象的修改不得改变实际执行内容。
        try:
            frozen = json.loads(json.dumps(params, allow_nan=False))
        except (TypeError, ValueError, OverflowError, RecursionError) as exc:
            raise ControlDenied("Parameters must be JSON objects") from exc
        if not isinstance(frozen, dict) or frozen != params:
            raise ControlDenied("Parameters must be JSON objects")
        span = Span(self, name, "tool", frozen, parent, {"controlled": True})
        deadline = time.monotonic() + wait
        while True:
            try:
                self._authorize(span, frozen, approval_id)
                break
            except ApprovalPending as pending:
                if time.monotonic() >= deadline:
                    raise
                approval_id = pending.approval_id
                time.sleep(min(max(0.1, poll), max(0, deadline - time.monotonic())))
        if approval_id:
            span.metadata["approval_id"] = approval_id
        with span:
            span.output = tool(**frozen)
            return span.output


def trace(name=None, *, client=None):
    def decorate(fn):
        def context(args, kwargs):
            try:
                parent = _current.get()
                active = client or (parent.client if parent else _default.get())
                if active is None or active.current() is None:
                    return None
                params = dict(inspect.signature(fn).bind(*args, **kwargs).arguments)
                params.pop("self", None)
                params.pop("cls", None)
                return Span(active, name or fn.__name__, "tool", params, active.current())
            except (
                httpx.HTTPError,
                LookupError,
                AttributeError,
                TypeError,
                ValueError,
                RuntimeError,
                ArithmeticError,
                OSError,
            ):
                return None

        @wraps(fn)
        def sync(*args, **kwargs):
            span = context(args, kwargs)
            if span is None:
                return fn(*args, **kwargs)
            with span:
                span.output = fn(*args, **kwargs)
                return span.output

        @wraps(fn)
        async def asynchronous(*args, **kwargs):
            span = context(args, kwargs)
            if span is None:
                return await fn(*args, **kwargs)
            with span:
                span.output = await fn(*args, **kwargs)
                return span.output

        return asynchronous if inspect.iscoroutinefunction(fn) else sync

    if callable(name):
        fn = name
        name = None
        return decorate(fn)
    return decorate
