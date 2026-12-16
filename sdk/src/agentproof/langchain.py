"""LangChain & LangGraph callback. Pass callbacks=[AgentProofCallback(client)] in config."""

from threading import RLock

from langchain_core.callbacks import BaseCallbackHandler

from .client import Span


class AgentProofCallback(BaseCallbackHandler):
    run_inline = True
    raise_error = False

    def __init__(self, client, *, input_per_million=0, output_per_million=0):
        self.client = client
        self.input_rate = input_per_million
        self.output_rate = output_per_million
        self.runs = {}
        self.lock = RLock()

    def _start(
        self,
        kind,
        serialized,
        inputs,
        run_id,
        parent_run_id=None,
        name=None,
        metadata=None,
        **kwargs,
    ):
        with self.lock:
            parent = self.runs.get(parent_run_id) or self.client.current()
            if parent is None:
                return
            label = (
                name
                or (serialized or {}).get("name")
                or (metadata or {}).get("langgraph_node")
                or kind
            )
            self.runs[run_id] = Span(
                self.client, label, kind, inputs, parent, {"run_id": str(run_id)}
            ).start()

    def _end(self, run_id, output=None, error=None, usage=None, **kwargs):
        with self.lock:
            child = self.runs.pop(run_id, None)
            if child:
                child.output = output
                child.finish(error, usage)

    def on_chain_start(self, serialized, inputs, **kwargs):
        self._start("tool", serialized, inputs, **kwargs)

    def on_tool_start(self, serialized, input_str, *, inputs=None, **kwargs):
        self._start("tool", serialized, inputs if inputs is not None else input_str, **kwargs)

    def on_llm_start(self, serialized, prompts, **kwargs):
        self._start("llm", serialized, {"prompt": prompts}, **kwargs)

    def on_chat_model_start(self, serialized, messages, **kwargs):
        self._start("llm", serialized, {"prompt": messages}, **kwargs)

    def on_llm_end(self, response, *, run_id, **kwargs):
        gens = [g for batch in response.generations for g in batch]
        usage = (response.llm_output or {}).get("token_usage") or {}
        if not usage:
            message_usage = [
                getattr(getattr(g, "message", None), "usage_metadata", {}) or {} for g in gens
            ]
            usage = {
                key: sum(row.get(key, 0) for row in message_usage)
                for key in ("input_tokens", "output_tokens")
            }
        i, o = (
            usage.get("input_tokens", usage.get("prompt_tokens", 0)),
            usage.get("output_tokens", usage.get("completion_tokens", 0)),
        )
        self._end(
            run_id,
            output=[g.text for g in gens],
            usage={
                "input_tokens": i,
                "output_tokens": o,
                "total_tokens": i + o,
                "cost": (self.input_rate * i + self.output_rate * o) / 1_000_000,
            },
        )

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        self._end(run_id, output=outputs)

    def on_tool_end(self, output, *, run_id, **kwargs):
        self._end(run_id, output=output)

    def on_chain_error(self, error, *, run_id, **kwargs):
        self._end(run_id, error=error)

    on_tool_error = on_chain_error
    on_llm_error = on_chain_error

    def on_retry(self, retry_state, *, run_id, **kwargs):
        with self.lock:
            if child := self.runs.get(run_id):
                child.event("retry", "running", metadata={"attempt": retry_state.attempt_number})
