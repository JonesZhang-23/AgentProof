"""Local integration check. Launch manually against the isolated demo stack."""

import os
import runpy
import secrets
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "http://127.0.0.1:8000"


def run():
    with httpx.Client(base_url=ORIGIN + "/api/", timeout=30, trust_env=False) as api:

        def post(path, **body):
            result = api.post(path, json=body)
            result.raise_for_status()
            return result.json()

        login = post(
            "auth/register",
            email=f"sdk-{uuid4().hex}@example.org",
            password="Ap7!" + secrets.token_hex(8),
        )
        api.headers["Authorization"] = "Bearer " + login["access_token"]
        project = post("projects", name="Local SDK acceptance " + uuid4().hex[:8])
        api.headers["X-Project-ID"] = project["id"]
        post(
            "policies",
            name="approval",
            action="require_approval",
            tool="refund_order",
            condition={"amount_gt": 100},
        )
        key = post("keys", name="integration", scopes=["read", "write", "control"])
        os.environ["AGENTPROOF_API_KEY"] = key["key"]
        os.environ["AGENTPROOF_ENDPOINT"] = ORIGIN
        os.environ["AGENTPROOF_SPOOL_PATH"] = str(ROOT / ".local" / "sdk-acceptance")

        def review(approved):
            for _ in range(150):
                response = api.get("approvals")
                response.raise_for_status()
                for request in response.json():
                    if request["status"] == "pending":
                        post(
                            "approvals/" + request["id"],
                            approved=approved,
                            reason="Local test reviewer",
                        )
                        return
                time.sleep(0.2)
            raise TimeoutError("Approval not requested")

        def scenario(relative):
            return runpy.run_path(str(ROOT / "examples" / (relative + ".py")), run_name="__main__")

        try:
            for name in ["basic", "rag", "langchain", "langgraph"]:
                scenario(name + "-agent/main")
            with ThreadPoolExecutor(max_workers=1) as executor:
                for approved, script in [
                    (True, "approval-agent/main"),
                    (False, "basic-agent/anomalies"),
                ]:
                    review_job = executor.submit(review, approved)
                    scenario(script)
                    review_job.result()
            tasks = api.get("traces").raise_for_status().json()
            assert len(tasks) == 6 and sum(row["status"] == "failed" for row in tasks) == 1
            approvals = api.get("approvals").raise_for_status().json()
            assert sorted(item["status"] for item in approvals) == ["consumed", "rejected"]
            for trace in tasks:
                prefix = f"traces/{trace['id']}"
                post(prefix + "/commit")
                assert post(prefix + "/verify")["valid"]
                assert api.get(prefix + "/export").raise_for_status().json()
            print("6 traces verified. Both approval outcomes passed.")
        finally:
            post("keys/" + key["id"] + "/revoke")
            post("auth/logout")
            os.environ.pop("AGENTPROOF_API_KEY", None)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    run()
