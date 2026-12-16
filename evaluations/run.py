"""Evaluate the real workflow against isolated test evidence configured by the caller."""

import argparse
import json
import os
from pathlib import Path
import time
from uuid import uuid4
import httpx


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--mode", choices=["demo", "live"], required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    fixtures = json.loads(os.getenv("EVAL_FIXTURES", "{}"))
    headers = {"Authorization": "Bearer " + os.environ["AGENTPROOF_API_KEY"]}
    endpoint = os.getenv("AGENTPROOF_ENDPOINT", "http://127.0.0.1:8000") + "/api/"
    results = []
    session = None
    with httpx.Client(base_url=endpoint, headers=headers, timeout=70) as api:
        for case in json.loads(
            Path(__file__).with_name("cases.json").read_text(encoding="utf-8")
        ):
            start = time.perf_counter()
            scope = case["scope"]
            fixture = case.get("fixture")
            trace_id = fixtures.get(fixture) if fixture else None
            if fixture == "missing":
                trace_id = str(uuid4())
            if fixture and not trace_id:
                results.append({"id": case["id"], "skipped": "fixture unavailable"})
                continue
            response = api.post(
                "audit",
                json={
                    "trace_id": trace_id,
                    "question": case["question"],
                    "session_id": session if case.get("context") else None,
                },
            )
            payload = response.json()
            steps = payload.get("steps", [])
            calls = [s["tool"] for s in steps]
            expected = {
                "recent": "list_traces",
                "failed": "get_failed_tasks",
                "cost": "get_cost_summary",
                "trace": "verify_trace",
            }.get(scope)
            references = payload.get("evidence", [])
            valid_refs = references == [
                f"[{i}] {tool}" for i, tool in enumerate(calls, 1)
            ]
            passed = False
            call_correct = None
            params_correct = None
            anomaly = None
            if expected and response.is_success:
                if payload["details"]["mode"] != args.mode:
                    raise SystemExit("Server mode differs from evaluation mode")
                call_correct = any(
                    s["tool"] == expected
                    and not (isinstance(s["result"], dict) and s["result"].get("error"))
                    for s in steps
                )
                passed = valid_refs and call_correct
                if scope == "trace":
                    params_correct = bool(steps) and all(
                        step.get("arguments", {}).get("trace_id") == trace_id
                        for step in steps
                    )
                    passed = passed and params_correct
                    verify = next(
                        (s["result"] for s in steps if s["tool"] == "verify_trace"), {}
                    )
                    passed = passed and verify.get("valid") == (fixture == "intact")
                    if fixture in ("modified", "uncommitted"):
                        passed = passed and fixture in {
                            r["type"] for r in verify.get("issues", [])
                        }
                    anomaly = {
                        "expected": fixture == "modified",
                        "detected": "modified"
                        in {r["type"] for r in verify.get("issues", [])},
                    }
                session = payload.get("session_id")
            elif expected:
                call_correct = False
            elif expected is None:
                passed = (
                    response.status_code
                    in (
                        {"denied": {403, 404}, "missing": {404}, "invalid": {422}}[
                            scope
                        ]
                    )
                )
            results.append(
                {
                    "id": case["id"],
                    "passed": passed,
                    "status": response.status_code,
                    "tools": calls,
                    "tool_correct": call_correct,
                    "parameters_correct": params_correct,
                    "integrity_anomaly": anomaly,
                    "references_correct": valid_refs,
                    "model_tokens": payload.get("details", {}).get("model_tokens"),
                    "seconds": time.perf_counter() - start,
                }
            )
    ran = [r for r in results if "passed" in r]
    tool_scores = [r["tool_correct"] for r in ran if r["tool_correct"] is not None]
    parameter_scores = [
        r["parameters_correct"] for r in ran if r["parameters_correct"] is not None
    ]
    labeled = [
        r["integrity_anomaly"] for r in ran if r["integrity_anomaly"] is not None
    ]
    tp = sum(x["expected"] and x["detected"] for x in labeled)
    fp = sum(not x["expected"] and x["detected"] for x in labeled)
    fn = sum(x["expected"] and not x["detected"] for x in labeled)
    reports = [r for r in ran if r["tools"]]
    usage = [r["model_tokens"] for r in reports if r["model_tokens"] is not None]
    metrics = {
        "mode": args.mode,
        "executed": len(ran),
        "total": len(results),
        "passed": sum(r["passed"] for r in ran),
        "task_completion_rate": sum(r["passed"] for r in ran) / max(1, len(ran)),
        "tool_selection_accuracy": sum(tool_scores) / max(1, len(tool_scores)),
        "explicit_trace_parameter_accuracy": sum(parameter_scores)
        / max(1, len(parameter_scores)),
        "evidence_reference_accuracy": sum(r["references_correct"] for r in reports)
        / max(1, len(reports)),
        "modified_event_detection": {
            "labeled_cases": len(labeled),
            "precision": tp / max(1, tp + fp),
            "recall": tp / max(1, tp + fn),
            "f1": 2 * tp / max(1, 2 * tp + fp + fn),
        },
        "average_model_tokens": sum(usage) / len(usage) if usage else None,
        "average_tool_calls": sum(len(r["tools"]) for r in ran) / max(1, len(ran)),
        "average_seconds": sum(r["seconds"] for r in ran) / max(1, len(ran)),
    }
    args.output.write_text(
        json.dumps(dict(metrics=metrics, cases=results), indent=2), encoding="utf-8"
    )
    print(json.dumps(metrics))
    return 0 if all(r["passed"] for r in ran) else 1


if __name__ == "__main__":
    raise SystemExit(main())
