from agentproof import AgentProof
from agentproof.langchain import AgentProofCallback
from langchain_core.runnables import RunnableLambda

pipeline = RunnableLambda(lambda x: x.strip().lower()) | RunnableLambda(
    lambda x: {"found": x == "redis"}
)
with AgentProof() as client:
    with client.task("LangChain knowledge lookup") as task:
        task.output = pipeline.invoke(
            "Redis", config={"callbacks": [AgentProofCallback(client)]}
        )
        print(task.output)
    print(task.trace_id, client.flush())
