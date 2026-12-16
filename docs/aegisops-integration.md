# AegisOps 接入

先在独立的 Python 环境安装 SDK，按照 [SDK 接入指南](sdk-guide.md) 注入项目级密钥。以下示例只依赖公开 Python 接口，不需要 AegisOps 仓库。接入实际系统时，把对应函数替换为 AegisOps 的工具入口。

```python
from agentproof import AgentProof, trace

@trace(name="query_metrics")
def query_metrics(service):
    return {"service": service, "used_mib": 3920, "limit_mib": 4096}

@trace(name="diagnose_memory")
def diagnose(service):
    m = query_metrics(service)
    return {"ratio": m["used_mib"] / m["limit_mib"]}

with AgentProof() as client:
    with client.task("Redis incident", metadata={"agent": "AegisOps"}) as incident:
        incident.output = diagnose("redis")
    print(incident.trace_id, client.flush())
```

1. 每个服务进程复用一个 AgentProof 客户端，每次运维请求建立独立 task。只传递允许记录的业务标识，避免传入完整工单和凭据。
2. 在知识库、监控和诊断函数添加 trace，或者将 AgentProofCallback 传给 LangGraph。用 `python examples/rag-agent/main.py` 检查完整运维演示。
3. 将有副作用的动作封装为受控工具，部署相应项目策略。使用 `client.controlled`，待审批时保存请求引用，在原任务内恢复。审批服务不可用时停止操作。示例见 `examples/approval-agent/main.py`。
4. 在控制台对照调用树和时间线，等待存证确认，再用 CLI 验证并导出证明。用独立验证器对照受信的本地合约地址核验。链上摘要只能证明已提交的记录是否发生变化。

