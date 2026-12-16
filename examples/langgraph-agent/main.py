from typing import TypedDict

from agentproof import AgentProof
from agentproof.langchain import AgentProofCallback
from langgraph.graph import END, START, StateGraph


class State(TypedDict, total=False):
    used: int
    capacity: int
    warning: bool


graph = StateGraph(State)
graph.add_node(
    "inspect", lambda state: {"warning": state["used"] > 0.9 * state["capacity"]}
)
graph.add_edge(START, "inspect")
graph.add_edge("inspect", END)
with AgentProof() as client:
    with client.task("LangGraph health check") as task:
        task.output = graph.compile().invoke(
            {"used": 95, "capacity": 100},
            config={"callbacks": [AgentProofCallback(client)]},
        )
        print(task.output)
    print(task.trace_id, client.flush())
