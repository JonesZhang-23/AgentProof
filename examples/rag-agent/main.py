"""Offline retrieval against a local runbook and simulated monitoring snapshot."""

from agentproof import AgentProof, trace

RUNBOOK = {
    "Redis 内存占用过高": "检查大键、过期时间、淘汰策略及写流量变化。",
    "Redis 连接超时": "检查连接池、网络延迟和慢查询。",
}


@trace
def retrieve(question):
    return RUNBOOK[max(RUNBOOK, key=lambda topic: len(set(question) & set(topic)))]


@trace
def monitor():
    return {
        "used_mib": 3920,
        "capacity_mib": 4096,
        "persistent_cache_keys": 80000,
        "eviction_policy": "noeviction",
    }


@trace
def diagnose(metrics, guide):
    usage = metrics["used_mib"] / metrics["capacity_mib"]
    findings = []
    if usage > 0.9 and metrics["persistent_cache_keys"]:
        findings.append("缓存键未设置过期时间，疑似持续积累。")
    if metrics["eviction_policy"] == "noeviction":
        findings.append("内存耗尽时新写入有失败风险。")
    return {"usage": f"{usage:.1%}", "findings": findings, "guide": guide}


@trace
def report(result):
    return f"Redis 使用率 {result['usage']}。{''.join(result['findings'])}{result['guide']} 建议先抽样确认业务要求，再为临时缓存配置 TTL。"


with AgentProof() as client:
    with client.task(
        "检查 Redis 内存占用过高的原因，并生成处理建议。", metadata={"simulation": True}
    ) as task:
        knowledge = retrieve(task.name)
        task.output = report(diagnose(monitor(), knowledge))
        print(task.output)
    print(task.trace_id, client.flush())
