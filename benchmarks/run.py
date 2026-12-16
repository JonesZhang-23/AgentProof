"""Repeatable loopback-only benchmark. Never persist test credentials."""

import argparse
import csv
import importlib.metadata
import json
import math
import os
import platform
import secrets
import shutil
import socket
import statistics
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sdk/src"))


@contextmanager
def fixture(args, env, run):
    if args.mode == "local":
        yield
        return
    if args.mode == "chain":
        binary = shutil.which("anvil") or next(
            (ROOT / "contracts/node_modules/@foundry-rs").glob("*/bin/anvil*")
        )
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env["AGENTPROOF_RPC_URL"] = f"http://127.0.0.1:{port}"
        env["AGENTPROOF_CHAIN_DIR"] = str(ROOT / ".local" / "bench-chain" / run.name)
        for key in (
            "AGENTPROOF_SIGNING_KEY",
            "AGENTPROOF_REGISTRY",
            "AGENTPROOF_CONFIRMATIONS",
        ):
            env.pop(key, None)
        process = subprocess.Popen(
            [str(binary), "--silent", "--port", str(port), "--host", "127.0.0.1"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            for _ in range(60):
                if process.poll() is not None:
                    raise RuntimeError("Anvil startup failed")
                with socket.socket() as test:
                    test.settimeout(0.1)
                    if not test.connect_ex(("127.0.0.1", port)):
                        break
                time.sleep(0.1)
            else:
                raise TimeoutError("Anvil not ready")
            yield
        finally:
            process.terminate()
            process.wait(timeout=10)
        return
    from agentproof import AgentProof

    with httpx.Client(
        base_url=args.host + "/api/", timeout=60, trust_env=False
    ) as client:

        def post(path, **data):
            result = client.post(path, json=data)
            result.raise_for_status()
            return result.json()

        admin = None
        key = os.getenv("AGENTPROOF_API_KEY")
        if not key:
            login = post(
                "auth/register",
                email=f"bench-{uuid4().hex}@example.org",
                password="Ap7!" + secrets.token_hex(8),
            )
            client.headers["Authorization"] = "Bearer " + login["access_token"]
            project = post("projects", name="Load test " + run.name)
            client.headers["X-Project-ID"] = project["id"]
            created = post("keys", name="Locust", scopes=["read", "write"])
            key = created["key"]
            admin = created["id"]
        env["AGENTPROOF_API_KEY"] = key
        try:
            with AgentProof(
                args.host, key, spool_path=ROOT / ".local" / "bench-queue"
            ) as sdk:
                with sdk.task("Load test seed") as trace:
                    sdk.trace("seed")(sum)([1, 2])
                if not sdk.flush():
                    raise RuntimeError("Seed ingestion failed")
                if args.verify:
                    sdk.delivery.request(
                        "POST", f"traces/{trace.trace_id}/commit", timeout=90
                    )
                    check = sdk.delivery.request(
                        "POST", f"traces/{trace.trace_id}/verify"
                    )
                    if not check["valid"]:
                        raise RuntimeError("Seed verification failed")
                    env["BENCH_VERIFIED_TRACE"] = trace.trace_id
            yield
        finally:
            if admin:
                post(f"keys/{admin}/revoke")
                post("auth/logout")


def report(run):
    with (run / "samples.csv").open(encoding="utf8") as file:
        rows = list(csv.DictReader(file))
    with (run / "resources.csv").open(encoding="utf8") as file:
        resources = list(csv.DictReader(file))
    if not rows:
        raise RuntimeError("No completed operations")
    interval = max(
        0.001,
        float(rows[-1]["timestamp"])
        - float(rows[0]["timestamp"])
        + float(rows[0]["ms"]) / 1000,
    )
    lines = [
        "# AgentProof benchmark",
        "",
        f"Active measurement window {interval:.3f} s",
        "",
        "| Operation | Samples | Error % | QPS | Successful items/s | P50 ms | P95 ms | P99 ms | Gas/item |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    by_name = {}
    for name in sorted({r["name"] for r in rows}):
        group = [r for r in rows if r["name"] == name]
        valid = [r for r in group if not r["error"]]
        count = sum(int(r["events"]) for r in valid)
        ms = sorted(float(r["ms"]) for r in valid)
        by_name[name] = ms
        quantiles = [
            f"{ms[math.ceil(p * len(ms)) - 1]:.4f}" if ms else "—"
            for p in (0.5, 0.95, 0.99)
        ]
        gas = sum(int(r["gas"] or 0) for r in valid)
        cost = f"{gas / count:.2f}" if gas and count else "—"
        lines.append(
            f"| {name} | {len(group)} | {100 * (1 - len(valid) / len(group)):.2f} | {len(group) / interval:.2f} | {count / interval:.2f} | "
            + " | ".join(quantiles)
            + f" | {cost} |"
        )
    if by_name.get("sdk-20") and by_name.get("plain-20"):
        overhead = (
            statistics.median(by_name["sdk-20"])
            - statistics.median(by_name["plain-20"])
        ) / 20
        lines.extend(
            [
                "",
                f"Median SDK overhead per call including 1/20 task setup {overhead:.4f} ms",
            ]
        )
    for label in ("host_cpu_pct", "host_used_mib", "locust_rss_mib"):
        lines.extend(
            ["", f"Peak {label} {max(float(r[label]) for r in resources):.2f}"]
        )
    (run / "report.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["local", "chain", "api"])
    parser.add_argument("--seconds", default=10, type=int)
    parser.add_argument("--users", default=1, type=int)
    parser.add_argument("--host", default="http://127.0.0.1:8000")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--stack", default="Unspecified")
    args = parser.parse_args()
    url = httpx.URL(args.host)
    if (
        url.scheme != "http"
        or url.host not in ("localhost", "127.0.0.1")
        or url.userinfo
        or url.path != "/"
        or url.query
        or url.fragment
    ):
        parser.error("Only a loopback HTTP origin is accepted")
    if not 1 <= args.users <= 32 or not 3 <= args.seconds <= 300:
        parser.error("Use 1-32 users over 3-300 seconds")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    run = HERE / "results" / f"{stamp}-{args.mode}"
    env = dict(os.environ, BENCH_MODE=args.mode, BENCH_DIR=str(run), PYTHONUTF8="1")
    env.pop("BENCH_VERIFIED_TRACE", None)
    with fixture(args, env, run):
        run.mkdir(parents=True)
        meta = dict(
            vars(args),
            python=sys.version,
            os=platform.platform(),
            cpu=platform.processor(),
            logical_cores=psutil.cpu_count(),
            ram_bytes=psutil.virtual_memory().total,
            versions={
                p: importlib.metadata.version(p)
                for p in ["locust", "web3", "psutil", "httpx"]
            },
        )
        (run / "environment.json").write_text(
            json.dumps(meta, indent=2), encoding="utf8"
        )
        command = [
            sys.executable,
            "-m",
            "locust",
            "-f",
            str(HERE / "locustfile.py"),
            "--headless",
            "-u",
            str(args.users),
            "-r",
            str(args.users),
            "--run-time",
            str(args.seconds) + "s",
            "--host",
            args.host,
            "--only-summary",
            "--loglevel",
            "WARNING",
            "--stop-timeout",
            "15",
            "--csv",
            str(run / "locust"),
        ]
        with (
            (run / "resources.csv").open("x", encoding="utf8", newline="") as f,
            subprocess.Popen(command, env=env) as job,
        ):
            proc = psutil.Process(job.pid)
            samples = csv.writer(f)
            samples.writerow(
                ["timestamp", "host_cpu_pct", "host_used_mib", "locust_rss_mib"]
            )
            psutil.cpu_percent()
            while job.poll() is None:
                time.sleep(0.25)
                try:
                    samples.writerow(
                        [
                            time.time(),
                            psutil.cpu_percent(),
                            psutil.virtual_memory().used / 2**20,
                            sum(
                                p.memory_info().rss
                                for p in [proc, *proc.children(recursive=True)]
                            )
                            / 2**20,
                        ]
                    )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break
            code = job.wait()
        report(run)
        return code


if __name__ == "__main__":
    raise SystemExit(main())
