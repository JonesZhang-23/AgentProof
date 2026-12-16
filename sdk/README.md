# AgentProof Python SDK

Run `python -m pip install ./sdk` from the repository or install a built wheel. The SDK needs Python 3.11+ and httpx, with optional extras `langchain`, `langgraph` and `otel`. Set AGENTPROOF_ENDPOINT and AGENTPROOF_API_KEY in your environment.

```python
from agentproof import AgentProof, trace

client = AgentProof()
client.configure()

@trace(name="lookup")
def lookup(topic):
    return {"topic": topic, "result": "cache saturation"}

with client.task("Redis diagnostics") as task:
    lookup("Redis")
print(task.trace_id, client.flush())
client.close()
```

Passive traces are best effort. Only controlled tool calls request enforcement. See docs/sdk-guide.md in the repository for offline retries, authorization and CLI usage.
