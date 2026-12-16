"""Check an exported batch against a caller-supplied RPC and trusted coordinates."""

import argparse
import json
from pathlib import Path

import rfc8785
from eth_abi.exceptions import DecodingError, EncodingError
from web3 import Web3
from web3.exceptions import Web3Exception


def unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return record


def _read(w3, contract, signature, types, values, outputs):
    selector = Web3.keccak(text=signature)[:4]
    payload = selector + w3.codec.encode(types, values)
    response = w3.eth.call({"to": contract, "data": payload})
    return w3.codec.decode(outputs, response)


def validate(document, *, rpc, chain_id, contract, project, batch, index=None):
    # 可信坐标只从调用者传入。禁止根据证明文件更改 RPC 或合约。
    w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 10}))
    contract = Web3.to_checksum_address(contract)
    bundle = document.get("bundle") or document.get("commitment") or document
    events = document["events"]
    pid = Web3.keccak(text=project)
    if chain_id != w3.eth.chain_id:
        raise ValueError("Unexpected network")
    root, previous, count, timestamp = _read(
        w3,
        contract,
        "getCommitment(bytes32,uint64)",
        ["bytes32", "uint64"],
        [pid, batch],
        ["bytes32", "bytes32", "uint64", "uint64"],
    )
    if not count:
        raise ValueError("Uncommitted batch")
    expected = {
        "project": project,
        "batch": batch,
        "version": 1,
        "chain_id": chain_id,
        "contract": contract,
        "root": Web3.to_hex(root),
        "count": count,
        "previous": Web3.to_hex(previous),
        "timestamp": timestamp,
    }
    for field, value in expected.items():
        if bundle.get(field) != value:
            raise ValueError(f"Commitment mismatch: {field}")
    receipt = w3.eth.get_transaction_receipt(bundle["tx_hash"])
    topics = [
        Web3.keccak(text="Committed(bytes32,uint64,bytes32,bytes32,uint64)"),
        pid,
        batch.to_bytes(32, "big"),
    ]
    if not (
        receipt.status == 1
        and receipt.to == contract
        and receipt.blockNumber == bundle["block"]
        and receipt.gasUsed == bundle["gas_used"]
        and any(
            log.address == contract
            and list(log.topics) == topics
            and bytes(log.data) == root + previous + count.to_bytes(32, "big")
            for log in receipt.logs
        )
    ):
        raise ValueError("Commitment transaction mismatch")
    if index is None:
        if count != len(events) or len(bundle["proofs"]) != count:
            raise ValueError("Incomplete batch")
        indices = range(count)
    elif 0 <= index < count:
        indices = [index]
    else:
        raise IndexError("Event index out of bounds")
    seen = set()
    for i in indices:
        # 单条模式也允许仅导出目标事件和对应路径。
        event = events[0 if len(events) == 1 else i]
        paths = bundle["proofs"]
        proof = paths[0 if len(paths) == 1 else i]
        key = event["event_id"]
        if (
            key in seen
            or event["sequence"] != i + 1
            or event.get("project_id", project) != project
        ):
            raise ValueError(f"Duplicate, unordered or misplaced event: {key}")
        seen.add(key)
        digest = Web3.keccak(b"\x00" + rfc8785.dumps(event))
        if (proof["index"], proof["event_id"], proof["sequence"], proof["leaf"]) != (
            i,
            key,
            i + 1,
            Web3.to_hex(digest),
        ):
            raise ValueError(f"Modified event or proof: {key}")
        node, width, pos = digest, count, i
        siblings = [Web3.to_bytes(hexstr=x) for x in proof["siblings"]]
        for sibling in siblings:
            if (
                width <= 1
                or len(sibling) != 32
                or ((pos ^ 1) >= width and sibling != node)
            ):
                raise ValueError(f"Invalid branch: {key}")
            pair = node + sibling if pos % 2 == 0 else sibling + node
            node = Web3.keccak(b"\x01" + pair)
            pos //= 2
            width = (width + 1) // 2
        if node != root or width != 1:
            raise ValueError(f"Proof mismatch: {key}")
        if index is not None:
            (passed,) = _read(
                w3,
                contract,
                "verifyProof(bytes32,uint64,bytes32,uint256,bytes32[])",
                ["bytes32", "uint64", "bytes32", "uint256", "bytes32[]"],
                [pid, batch, digest, i, siblings],
                ["bool"],
            )
            if not passed:
                raise ValueError("Solidity rejected proof")
    return {
        "valid": True,
        "root": Web3.to_hex(root),
        "verified": len(indices),
        "batch": batch,
        "project": project,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--rpc", required=True)
    parser.add_argument("--chain-id", type=int, required=True)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--batch", type=int, required=True)
    parser.add_argument("--index", type=int)
    options = vars(parser.parse_args())
    try:
        doc = json.loads(
            options.pop("file").read_text(encoding="utf-8-sig"),
            object_pairs_hook=unique_fields,
        )
        result = validate(doc, **options)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        OverflowError,
        Web3Exception,
        EncodingError,
        DecodingError,
    ) as exc:
        # 避免把含令牌的 RPC 地址打印到日志。
        message = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(json.dumps({"valid": False, "error": message}))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
