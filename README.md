# AgentProof

Trace and audit AI Agent runs with independently verifiable commitments. The standalone Python SDK sends execution records to a FastAPI service. MySQL stores redacted records. Anvil and Solidity anchor ordered Merkle roots, and a LangGraph workflow uses authenticated MCP tools to collect evidence.

## Run the demo

With Python 3.11+ and Docker Compose running, execute:

```sh
python scripts/start-demo.py
```

Open the [console](http://localhost:3000) and register an account. Create a project and issue a key with read and write scopes. The API docs are at [port 8000](http://localhost:8000/docs), MCP at [port 8001](http://localhost:8001/mcp), and the local RPC at port 8545.

```sh
python -m pip install ./sdk
```

```python
import os
from agentproof import AgentProof, trace

with AgentProof(endpoint="http://localhost:8000", api_key=os.environ["AGENTPROOF_API_KEY"]) as client:
    @trace(name="lookup")
    def lookup():
        return {"result": "available"}

    with client.task("Example trace"):
        lookup()
    assert client.flush()
```

![Trace details](docs/screenshots/trace.png)

See the [architecture](docs/architecture.md), [deployment](docs/deployment.md), [verification protocol](docs/verification-protocol.md), [benchmark](docs/benchmark.md), [MCP setup](docs/mcp-guide.md), [Chinese guide](README.zh-CN.md), and [contribution guide](CONTRIBUTING.md).

A commitment proves correspondence to the records presented for anchoring. It cannot establish that the original observations were accurate or that all actions were observed before anchoring. For independent validation, use a trusted RPC endpoint and a separately obtained registry address. Anvil is intended for local development.
