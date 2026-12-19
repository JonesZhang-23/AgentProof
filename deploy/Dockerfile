FROM ghcr.io/astral-sh/uv:0.13.15 AS uv
FROM python:3.13-slim
WORKDIR /opt/agentproof
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
ENV PATH="/opt/agentproof/.venv/bin:$PATH" PYTHONPATH="/opt/agentproof/backend:/opt/agentproof/mcp-server:/opt/agentproof/sdk/src:/opt/agentproof/verifier"
COPY backend backend
COPY mcp-server mcp-server
COPY sdk/src sdk/src
COPY verifier verifier
COPY deploy/bootstrap deploy/bootstrap
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
