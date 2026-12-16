"""Local simulated order. Configure refund_order approval before running."""

from typing import TypedDict

from agentproof import AgentProof, ApprovalPending, ControlDenied, trace
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    order_id: str
    amount: int
    approval_id: str
    result: dict


@trace
def lookup_order(order_id):
    return {"order_id": order_id, "refundable": 600, "currency": "CNY"}


def refund_order(order_id, amount):
    return {"order_id": order_id, "simulated_refund": amount, "currency": "CNY"}


def request(state):
    order = lookup_order(state["order_id"])
    if not 0 < state["amount"] <= order["refundable"]:
        raise ValueError("Amount outside refundable range")
    try:
        return {"result": client.controlled("refund_order", refund_order, dict(state))}
    except ApprovalPending as pending:
        return {"approval_id": pending.approval_id}


def resume(state):
    # 暂停点独立成节点。恢复时只重放该节点，并由服务端校验审批是否通过。
    interrupt({"approval_id": state["approval_id"]})
    params = {key: state[key] for key in ("order_id", "amount")}
    return {
        "result": client.controlled(
            "refund_order",
            refund_order,
            params,
            approval_id=state["approval_id"],
            wait=120,
        )
    }


graph = StateGraph(State)
graph.add_node("request", request)
graph.add_node("resume", resume)
graph.add_edge(START, "request")
graph.add_conditional_edges(
    "request", lambda s: "resume" if s.get("approval_id") else END
)
graph.add_edge("resume", END)
workflow = graph.compile(checkpointer=InMemorySaver())
with AgentProof() as client:
    try:
        with client.task(
            "为订单 10086 申请退款 500 元", metadata={"simulation": True}
        ) as task:
            config = {"configurable": {"thread_id": task.trace_id}}
            result = workflow.invoke(
                {"order_id": "10086", "amount": 500}, config=config
            )
            if result.get("__interrupt__"):
                client.flush()
                print("等待审批中心处理", result["approval_id"], flush=True)
                result = workflow.invoke(Command(resume=True), config=config)
            task.output = result["result"]
            print(task.output)
    except ControlDenied as exc:
        print("未执行退款", type(exc).__name__)
    print(task.trace_id, client.flush())
