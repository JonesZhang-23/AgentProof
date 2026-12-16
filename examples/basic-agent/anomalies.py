"""Generate local anomalies. Deny or reject refund_order from the approval console."""

from agentproof import AgentProof, ControlDenied, trace


@trace
def check_service():
    raise TimeoutError("simulated timeout")


def fake_order(**params):
    return {"simulated": True}


with AgentProof() as client:
    try:
        with client.task(
            "演示 · 循环、失败、预算与审批", metadata={"simulation": True}
        ) as task:
            print("Trace", task.trace_id, flush=True)
            for _ in range(12):
                try:
                    check_service()
                except TimeoutError:
                    continue
            client.llm(
                "simulated-usage", input_tokens=95000, output_tokens=12000, cost=1000
            )
            try:
                client.controlled(
                    "refund_order",
                    fake_order,
                    {"order_id": "10086", "amount": 500},
                    wait=120,
                )
            except ControlDenied as exc:
                print(type(exc).__name__)
            raise RuntimeError("simulated incident")
    except RuntimeError as exc:
        print(exc)
    print("delivered", client.flush())
