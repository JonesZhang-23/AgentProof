"""Third-party Python integration with no framework dependencies."""

from agentproof import AgentProof, trace


@trace(name="search_knowledge")
def search_knowledge(question: str):
    return {"question": question, "result": "检查键空间与过期时间分布"}


if __name__ == "__main__":
    with AgentProof() as client:
        with client.task("Redis 故障分析") as task:
            task.output = search_knowledge("Redis 内存占用过高")
            print(task.output)
        print(task.trace_id, "delivered" if client.flush() else "delivery unconfirmed")
