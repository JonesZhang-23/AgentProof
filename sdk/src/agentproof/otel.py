"""Register this processor on the application's TracerProvider."""

from threading import Lock

from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.trace import StatusCode

from .client import Span


class AgentProofSpanProcessor(SpanProcessor):
    def __init__(self, client):
        self.client = client
        self.lock = Lock()
        self.pending = {}

    def on_start(self, span, parent_context=None):
        try:
            with self.lock:
                ctx = span.get_span_context()
                parent = (
                    self.pending.get((ctx.trace_id, span.parent.span_id)) if span.parent else None
                )
                parent = parent or self.client.current()
                if parent:
                    self.pending[ctx.trace_id, ctx.span_id] = Span(
                        self.client,
                        span.name,
                        "tool",
                        dict(span.attributes or {}),
                        parent,
                        {
                            "otel_trace_id": format(ctx.trace_id, "032x"),
                            "otel_span_id": format(ctx.span_id, "016x"),
                        },
                    ).start()
        except (
            LookupError,
            AttributeError,
            TypeError,
            ValueError,
            RuntimeError,
            ArithmeticError,
            OSError,
        ):
            self.client.delivery.dropped += 1

    def on_end(self, span):
        try:
            with self.lock:
                ctx = span.get_span_context()
                child = self.pending.pop((ctx.trace_id, ctx.span_id), None)
                if child:
                    child.output = dict(span.attributes or {})
                    child.finish(
                        RuntimeError() if span.status.status_code == StatusCode.ERROR else None
                    )
        except (
            LookupError,
            AttributeError,
            TypeError,
            ValueError,
            RuntimeError,
            ArithmeticError,
            OSError,
        ):
            self.client.delivery.dropped += 1

    def force_flush(self, timeout_millis=30000):
        return self.client.flush(timeout_millis / 1000)

    def shutdown(self):
        self.force_flush(5000)
