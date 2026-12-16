from datetime import timedelta
from decimal import Decimal
from app.models import now


def evaluate(rules, trace, request, history):
    # 拒绝优先，审批不能覆盖预算和次数限制。只接受已知条件。
    decision = "allow"
    reason = "No blocking rule"
    spent = [x for x in history if x.status == "consumed"]
    for p in rules:
        c = p.condition
        if request.tool_name in c.get("blacklist", []):
            return "deny", p.name
        if "whitelist" in c and request.tool_name not in c["whitelist"]:
            return "deny", p.name
        if p.tool not in ("*", request.tool_name):
            continue
        if "max_calls" in c and len(spent) >= c["max_calls"]:
            return "deny", p.name
        if "max_tokens" in c and trace.tokens >= c["max_tokens"]:
            return "deny", p.name
        if "max_budget" in c and Decimal(trace.cost) >= Decimal(str(c["max_budget"])):
            return "deny", p.name
        if (
            "per_minute" in c
            and sum(
                x.tool_name == request.tool_name and x.created_at >= now() - timedelta(minutes=1)
                for x in spent
            )
            >= c["per_minute"]
        ):
            return "deny", p.name
        if not set(c).issubset(
            {"max_calls", "max_tokens", "max_budget", "per_minute", "whitelist", "blacklist"}
        ):
            if "amount_gt" in c:
                value = request.input.get("amount")
                if type(value) not in (int, float) or value < 0:
                    return "deny", "Invalid amount"
                if Decimal(str(value)) <= Decimal(str(c["amount_gt"])):
                    continue
            if "equals" in c and not all(request.input.get(k) == v for k, v in c["equals"].items()):
                continue
        elif c:
            continue
        if p.action == "deny":
            return "deny", p.name
        if p.action == "require_approval":
            decision, reason = "pending", p.name
    return decision, reason
