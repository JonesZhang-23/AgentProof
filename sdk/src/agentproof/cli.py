import argparse
import json
import os
from pathlib import Path
from uuid import UUID

import httpx


def main():
    parser = argparse.ArgumentParser(prog="agentproof")
    parser.add_argument(
        "--endpoint", help="AgentProof origin (defaults to AGENTPROOF_ENDPOINT or saved origin)"
    )
    subs = parser.add_subparsers(dest="command", required=True)
    for cmd in ["init", "status", "traces", "verify", "audit", "export"]:
        sub = subs.add_parser(cmd)
        if cmd in ("verify", "audit", "export"):
            sub.add_argument("trace_id", type=UUID)
        if cmd == "export":
            sub.add_argument("-o", "--output", type=Path)
        if cmd == "audit":
            sub.add_argument("--question", default="请验证执行完整性并分析异常，列出事件证据。")
    args = parser.parse_args()
    config = Path.home() / ".agentproof" / "endpoint"
    endpoint = (
        args.endpoint
        or os.getenv("AGENTPROOF_ENDPOINT")
        or (
            config.read_text(encoding="utf8").strip()
            if config.exists()
            else "http://localhost:8000"
        )
    )
    url = httpx.URL(endpoint)
    if (
        url.scheme not in ("https", "http")
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        parser.error("Provide a valid HTTP(S) endpoint without credentials")
    if args.command == "init":
        config.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        config.write_text(endpoint, encoding="utf8")
        print("Endpoint saved. Supply AGENTPROOF_API_KEY via the environment.")
        return 0
    key = os.getenv("AGENTPROOF_API_KEY")
    if not key:
        parser.error("Set AGENTPROOF_API_KEY first")
    trace_id = str(getattr(args, "trace_id", ""))
    path = {
        "status": "me",
        "traces": "traces",
        "audit": "audit",
        "export": f"traces/{trace_id}/export",
        "verify": f"traces/{trace_id}/verify",
    }[args.command]
    try:
        with httpx.Client(
            base_url=endpoint.rstrip("/") + "/api/",
            timeout=90,
            trust_env=False,
            headers={"Authorization": f"Bearer {key}"},
        ) as client:
            if args.command == "audit":
                result = client.post(path, json={"trace_id": trace_id, "question": args.question})
            elif args.command == "verify":
                result = client.post(path)
            else:
                result = client.get(path)
            result.raise_for_status()
            data = result.json()
            output = json.dumps(data, ensure_ascii=False, indent=2)
            if args.command == "export" and args.output:
                with args.output.open("x", encoding="utf8") as f:
                    f.write(output)
            else:
                print(output)
            if args.command == "verify" and data.get("valid") is not True:
                return 1
            return 0
    except httpx.HTTPStatusError as exc:
        parser.error(f"Server returned HTTP {exc.response.status_code}")
    except (httpx.HTTPError, OSError, ValueError) as exc:
        parser.error(type(exc).__name__)


if __name__ == "__main__":
    raise SystemExit(main())
