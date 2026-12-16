"""AgentProof v1 — deterministic ordered, domain-separated binary Merkle trees."""

from typing import Any

import rfc8785
from eth_hash.auto import keccak


def hex32(raw: bytes) -> str:
    return "0x" + raw.hex()


def leaf(event: dict[str, Any]) -> bytes:
    # 规范化前不剔除任何字段。输入必须是脱敏后落库的 JSON 快照。
    return keccak(b"\x00" + rfc8785.dumps(event))


def parent(left: bytes, right: bytes) -> bytes:
    return keccak(b"\x01" + left + right)


def build(events: list[dict]) -> dict:
    if not events:
        raise ValueError("Empty batch")
    seen = set()
    for event in events:
        key = event["event_id"]
        if not key or key in seen:
            raise ValueError("Missing or duplicate event_id")
        seen.add(key)
    levels = [[leaf(item) for item in events]]
    while len(levels[-1]) > 1:
        row = levels[-1]
        # 保持 sequence 顺序，最后一个节点缺兄弟时复制自身。
        levels.append(
            [parent(row[i], row[min(i + 1, len(row) - 1)]) for i in range(0, len(row), 2)]
        )
    rows = [[hex32(node) for node in row] for row in levels]
    proofs = []
    for index, event in enumerate(events):
        i, siblings = index, []
        for row in rows[:-1]:
            siblings.append(row[min(i ^ 1, len(row) - 1)])
            i //= 2
        proofs.append(
            {
                "index": index,
                "sequence": event["sequence"],
                "event_id": event["event_id"],
                "leaf": rows[0][index],
                "siblings": siblings,
            }
        )
    return {
        "version": 1,
        "root": rows[-1][0],
        "count": len(events),
        "levels": rows,
        "proofs": proofs,
    }


def verify_path(node: bytes, index: int, count: int, siblings: list[str], root: str) -> bool:
    if not 0 <= index < count:
        return False
    for encoded in siblings:
        other = bytes.fromhex(encoded.removeprefix("0x"))
        if len(other) != 32 or count <= 1 or ((index ^ 1) >= count and other != node):
            return False
        node = parent(other, node) if index % 2 else parent(node, other)
        index //= 2
        count = (count + 1) // 2
    return count == 1 and hex32(node) == root
