from app.models import Anomaly, Approval, Policy
from sqlalchemy import select
from collections import Counter


def detect(events, controls=(), budget=10):
    issues = {}
    calls = []
    failed = tokens = 0
    from decimal import Decimal

    cost = Decimal(0)
    approved = Counter(x.tool_name for x in controls if x.status == "consumed")
    for i, e in enumerate(events, 1):
        kind = e["event_type"]
        name = e.get("tool_name")
        usage = e.get("token_usage") or {}
        tokens += int(usage.get("total_tokens", 0))
        cost += Decimal(str(usage.get("cost", 0)))

        def add(rule, level, why, fix):
            issues.setdefault(
                rule,
                dict(
                    kind=rule,
                    severity=level,
                    event_id=e["event_id"],
                    evidence=f"#{e['sequence']} {name} · {why}",
                    suggestion=fix,
                ),
            )

        if e["sequence"] != i:
            add("missing_event", "HIGH", "执行序号不连续", "核对客户端缓冲和批次清单")
        if kind == "tool_started":
            calls.append(name)
            if calls[-5:].count(name) >= 5:
                add("repetition", "MEDIUM", "连续调用 5 次", "设置重试上限")
            if len(calls) >= 8 and calls[-4:] == calls[-8:-4]:
                add("loop", "HIGH", "出现重复调用周期", "增加退出条件")
            if e.get("metadata", {}).get("controlled"):
                if approved[name] > 0:
                    approved[name] -= 1
                else:
                    add("unauthorized", "CRITICAL", "未找到已消费的授权", "暂停受控工具并复核审批")
        if kind == "tool_completed":
            failed = 0
        if kind == "tool_failed":
            failed += 1
            if failed >= 3:
                add("failures", "HIGH", "连续失败 3 次", "检查工具状态和参数")
        if kind in ("policy_violation", "approval_rejected"):
            add("policy", "HIGH", "策略阻止了操作", "复核权限范围")
        if tokens > 50000:
            add("tokens", "MEDIUM", f"{tokens} tokens", "压缩上下文")
        if cost > budget:
            add("budget", "HIGH", f"{cost} > {budget}", "降低任务预算或调整模型")
        if e.get("latency_ms", 0) > 30000:
            add("latency", "LOW", "耗时超过 30 秒", "检查慢调用")
    return list(issues.values())


async def scan(db, t, events):
    old = set(await db.scalars(select(Anomaly.kind).filter_by(trace_id=t.id)))
    controls = list(await db.scalars(select(Approval).filter_by(trace_id=t.id)))
    limits = [
        p.condition["max_budget"]
        for p in await db.scalars(select(Policy).filter_by(project_id=t.project_id, enabled=True))
        if "max_budget" in p.condition
    ]
    for item in detect(events, controls, min(limits, default=10)):
        if item["kind"] not in old:
            db.add(Anomaly(project_id=t.project_id, trace_id=t.id, **item))
