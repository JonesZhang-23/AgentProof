"""Read-only tools delegated to the project's authenticated API."""

import os
import httpx
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings

mcp = FastMCP(
    "AgentProof",
    host=os.getenv("MCP_HOST", "127.0.0.1"),
    port=8001,
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["localhost:*", "127.0.0.1:*", "mcp:*"],
        allowed_origins=["http://localhost:*", "http://127.0.0.1:*"],
    ),
)
API = os.getenv("AGENTPROOF_INTERNAL_API", "http://127.0.0.1:8000") + "/api"


async def query(ctx, path, method="GET", params=None):
    request = ctx.request_context.request
    headers = {}
    for key, env in (
        ("Authorization", "AGENTPROOF_API_KEY"),
        ("X-Project-ID", "AGENTPROOF_PROJECT_ID"),
    ):
        value = request.headers.get(key) if request else os.getenv(env)
        if value:
            headers[key] = (
                "Bearer " + value
                if request is None and key == "Authorization"
                else value
            )
    async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
        response = await client.request(
            method, API + path, headers=headers, params=params
        )
        if not response.is_success:
            raise ValueError(f"AgentProof API returned HTTP {response.status_code}")
        return response.json()


from uuid import UUID


@mcp.tool()
async def list_projects(ctx: Context) -> list[dict]:
    """List the projects visible to the current credential."""
    return await query(ctx, "/projects")


@mcp.tool()
async def list_traces(
    ctx: Context,
    status: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> list[dict]:
    """List up to 30 recent traces, with optional status and UTC time bounds."""
    return await query(
        ctx,
        "/traces",
        params={
            k: v
            for k, v in dict(status=status, start=start, end=end, limit=30).items()
            if v is not None
        },
    )


@mcp.tool()
async def get_failed_tasks(
    ctx: Context, start: str | None = None, end: str | None = None
) -> list[dict]:
    """List failed traces in an optional UTC interval."""
    return await list_traces(ctx, "failed", start, end)


@mcp.tool()
async def get_trace(ctx: Context, trace_id: UUID) -> dict:
    """Read execution details for a trace in the selected project."""
    return await query(ctx, f"/traces/{trace_id}")


@mcp.tool()
async def get_spans(ctx: Context, trace_id: UUID) -> list[dict]:
    """Read the span tree edges."""
    return (await get_trace(ctx, trace_id))["spans"]


@mcp.tool()
async def get_tool_calls(ctx: Context, trace_id: UUID) -> list[dict]:
    """Get recorded tool call status and evidence identifiers."""
    return [
        {
            k: e.get(k)
            for k in ("event_id", "sequence", "tool_name", "event_type", "latency_ms")
        }
        for e in (await get_trace(ctx, trace_id))["events"]
        if e["event_type"].startswith("tool_")
    ]


@mcp.tool()
async def verify_trace(ctx: Context, trace_id: UUID) -> dict:
    """Recompute and verify the trace against the on-chain commitment."""
    return await query(ctx, f"/traces/{trace_id}/verify", "POST")


@mcp.tool()
async def verify_event(ctx: Context, trace_id: UUID, event_id: UUID) -> dict:
    """Find the selected event and report its integrity issues."""
    return await query(ctx, f"/traces/{trace_id}/events/{event_id}/verify", "POST")


@mcp.tool()
async def get_commitment(ctx: Context, trace_id: UUID) -> dict:
    """Read the archived commitment metadata for a trace."""
    export = await query(ctx, f"/traces/{trace_id}/export")
    return {
        k: v
        for k, v in (export.get("bundle") or {}).items()
        if k not in ("proofs", "levels")
    }


@mcp.tool()
async def get_approval_history(ctx: Context, trace_id: UUID) -> list[dict]:
    """Read approval outcomes for a trace."""
    rows = await query(ctx, "/approvals", params={"trace_id": str(trace_id)})
    return [
        {k: r.get(k) for k in ("id", "tool_name", "status", "created_at")} for r in rows
    ]


@mcp.tool()
async def detect_anomalies(ctx: Context, trace_id: UUID) -> list[dict]:
    """Read detected anomalies and evidence from the rules engine."""
    return await query(ctx, "/anomalies", params={"trace_id": str(trace_id)})


@mcp.tool()
async def get_token_usage(ctx: Context, trace_id: UUID) -> dict:
    """Read aggregate trace token consumption and cost."""
    trace = await get_trace(ctx, trace_id)
    return {k: trace[k] for k in ("id", "tokens", "cost")}


@mcp.tool()
async def get_cost_summary(ctx: Context) -> dict:
    """Read aggregate project cost and token consumption."""
    return await query(ctx, "/metrics")


@mcp.tool()
async def compare_traces(ctx: Context, first: UUID, second: UUID) -> dict:
    """Compare the usage of two traces in the same project."""
    a = await get_token_usage(ctx, first)
    b = await get_token_usage(ctx, second)
    return dict(first=a, second=b, token_delta=b["tokens"] - a["tokens"])


@mcp.tool()
async def generate_audit_report(ctx: Context, trace_id: UUID) -> dict:
    """Assemble deterministic facts without invoking an LLM."""
    return dict(
        usage=await get_token_usage(ctx, trace_id),
        anomalies=await detect_anomalies(ctx, trace_id),
        integrity=await verify_trace(ctx, trace_id),
    )


if __name__ == "__main__":
    import sys

    mcp.run(transport="streamable-http" if "--http" in sys.argv else "stdio")
