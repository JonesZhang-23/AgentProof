"""Bounded best-effort event sanitization. Unknown objects never invoke repr()."""

import math
import re
from itertools import islice

PRIVATE = re.compile(
    r"secret|pass(word|wd)?$|api[_-]?key|token$|cookie|authorization|private[_-]?key|"
    r"credential|jwt|prompt|身份证|密码|密钥|手机号",
    re.IGNORECASE,
)
INLINE = re.compile(
    r"(?i)(?:bearer\s+\S+|(?:api[_-]?key|password|token|secret)\s*[:=]\s*[^\s,;]+|"
    r"(?:sk-|ap_)[a-z0-9_-]{8,}|(?<![\w.+-])[\w.+-]+@[\w.-]+\.\w+|(?<!\d)1[3-9]\d{9}(?!\d))"
)


def clean(value, secrets=(), depth=0, budget=None):
    if budget is None:
        budget = [4096, 65536]
    # 同一字段共享节点和字符预算，避免循环引用放大成指数级递归。
    budget[0] -= 1
    if depth > 10 or budget[0] < 0 or budget[1] <= 0:
        return "[TRUNCATED]"
    if isinstance(value, str):
        if len(value) > min(8192, budget[1]):
            return "[TRUNCATED]"
        budget[1] -= len(value)
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        return INLINE.sub("[REDACTED]", value)[:8192].encode("utf8", "replace").decode()
    if isinstance(value, dict):
        result = {}
        for key, item in islice(value.items(), 128):
            if budget[0] <= 0 or budget[1] <= 0:
                result["__truncated__"] = True
                break
            if isinstance(key, str):
                safe_key = clean(key, secrets, depth + 1, budget)
                result[safe_key] = (
                    "[REDACTED]"
                    if len(key) > 8192 or PRIVATE.search(key)
                    else clean(item, secrets, depth + 1, budget)
                )
        return result
    if isinstance(value, (tuple, list)):
        result = []
        for item in value[:128]:
            if budget[0] <= 0 or budget[1] <= 0:
                result.append("[TRUNCATED]")
                break
            result.append(clean(item, secrets, depth + 1, budget))
        return result
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, int) and abs(value) > 2**53 - 1:
        return str(value)
    if value is None or isinstance(value, (bool, int)):
        return value
    return "[UNSERIALIZED]"
