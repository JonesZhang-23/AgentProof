"""Web3 gateway for Anvil and explicitly configured Sepolia deployments."""

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from requests.exceptions import RequestException
from web3 import Web3
from web3.exceptions import TimeExhausted, TransactionNotFound

from app.merkle import build, hex32, leaf, verify_path

ARTIFACT = json.loads(Path(__file__).with_name("registry.json").read_text())
_LOCK = threading.Lock()
ZERO = "0x" + "00" * 20


def directory():
    return Path(
        os.getenv("AGENTPROOF_CHAIN_DIR") or Path(__file__).resolve().parents[3] / ".local/chain"
    )


@contextmanager
def _exclusive():
    """串行化同一广播账户的 nonce 分配。所有写进程必须挂载相同本地卷。"""
    directory().mkdir(parents=True, exist_ok=True)
    with _LOCK, (directory() / "writer.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def connect():
    w3 = Web3(
        Web3.HTTPProvider(
            os.getenv("AGENTPROOF_RPC_URL") or "http://127.0.0.1:8545",
            request_kwargs={"timeout": 10},
        )
    )
    chain = w3.eth.chain_id
    if chain not in (31337, 11155111):
        raise ValueError("Only Anvil (31337) and Sepolia (11155111) are supported")
    return w3


def _writer(w3):
    key = os.getenv("AGENTPROOF_SIGNING_KEY")
    if key:
        return w3.eth.account.from_key(key).address
    if w3.eth.chain_id != 31337:
        raise RuntimeError("Testnet requires a dedicated signer")
    return w3.eth.accounts[0]


def _send(w3, operation):
    account = _writer(w3)
    params = {"from": account, "nonce": w3.eth.get_transaction_count(account, "pending")}
    key = os.getenv("AGENTPROOF_SIGNING_KEY")
    if key:
        signed = w3.eth.account.sign_transaction(operation.build_transaction(params), key)
        tx = w3.eth.send_raw_transaction(signed.raw_transaction)
    else:
        tx = operation.transact(params)
    receipt = w3.eth.wait_for_transaction_receipt(tx, timeout=90, poll_latency=0.25)
    if receipt.status != 1:
        raise RuntimeError(f"Transaction reverted {Web3.to_hex(tx)}")
    return receipt


def registry(w3, deploy=False):
    path = directory() / f"registry-{w3.eth.chain_id}.txt"
    address = os.getenv("AGENTPROOF_REGISTRY")
    if not address and path.exists():
        address = path.read_text().strip()
    if not address:
        if not deploy or w3.eth.chain_id != 31337:
            raise RuntimeError("Trusted registry address required")
        factory = w3.eth.contract(abi=ARTIFACT["abi"], bytecode=ARTIFACT["bytecode"])
        address = _send(w3, factory.constructor()).contractAddress
        tmp = path.with_suffix(".tmp")
        tmp.write_text(address)
        tmp.replace(path)
    address = Web3.to_checksum_address(address)
    if Web3.to_hex(w3.eth.get_code(address)) != ARTIFACT["runtime"]:
        raise RuntimeError("Unexpected registry bytecode or lost chain state")
    return w3.eth.contract(address=address, abi=ARTIFACT["abi"])


def deploy_registry():
    with _exclusive():
        return registry(connect(), deploy=True).address


def _commit(project, batch, tree):
    with _exclusive():
        w3 = connect()
        contract = registry(w3, deploy=True)
        f = contract.functions
        pid = Web3.keccak(text=project)
        account = _writer(w3)
        if f.administrators(pid).call() == ZERO:
            _send(w3, f.registerProject(pid, account))
        if not f.writers(pid, account).call():
            # 撤权后不可自动重新授权。只有尚未发出权限变更事件的新项目可初始化。
            if contract.events.WriterChanged.get_logs(
                from_block=0, argument_filters={"project": pid}
            ):
                raise PermissionError("Writer revoked or not authorized")
            _send(w3, f.authorizeWriter(pid, account))
        previous = f.getCommitment(pid, batch - 1).call()[0]
        root, _, count, _ = f.getCommitment(pid, batch).call()
        if not count:
            _send(w3, f.commitRoot(pid, batch, tree["root"], tree["count"], previous))
        elif hex32(root) != tree["root"] or count != tree["count"]:
            raise ValueError("Conflicting immutable commitment")
        # 重试及进程崩溃恢复均从链上事件重建回执，避免重新提交已确认批次。
        logs = contract.events.Committed.get_logs(
            from_block=0, argument_filters={"project": pid, "batch": batch}
        )
        if len(logs) != 1:
            raise RuntimeError("Missing or ambiguous on-chain receipt")
        tx = logs[0].transactionHash
        receipt = w3.eth.get_transaction_receipt(tx)
        confirmations = max(1, int(os.getenv("AGENTPROOF_CONFIRMATIONS", "1")))
        deadline = time.monotonic() + 90
        while w3.eth.block_number - receipt.blockNumber + 1 < confirmations:
            if time.monotonic() > deadline:
                raise TimeExhausted("Pending confirmations")
            time.sleep(1)
        if w3.eth.get_transaction_receipt(tx).blockHash != receipt.blockHash or receipt.status != 1:
            raise RuntimeError("Receipt was reorganized")
        return dict(
            **tree,
            project=project,
            batch=batch,
            previous=hex32(previous),
            chain_id=w3.eth.chain_id,
            contract=contract.address,
            tx_hash=Web3.to_hex(tx),
            block=receipt.blockNumber,
            gas_used=receipt.gasUsed,
            timestamp=f.getCommitment(pid, batch).call()[3],
        )


def commit(project: str, batch: int, events: list[dict]) -> dict:
    if batch < 1 or not project:
        raise ValueError("Project and positive batch number required")
    tree = build(events)
    for i, event in enumerate(events, 1):
        if str(event.get("project_id", project)) != project or event["sequence"] != i:
            raise ValueError("Wrong project or non-contiguous sequence")
        if event.get("trace_id") != events[0].get("trace_id"):
            raise ValueError("Mixed traces")
    for attempt in range(3):
        try:
            return _commit(project, batch, tree)
        except (RequestException, TimeExhausted, TransactionNotFound):
            if attempt == 2:
                raise
            time.sleep(0.5 * 2**attempt)


def verify_event(project: str, batch: int, event: dict, proof: dict) -> dict:
    """单独向已固定的合约查询验证路径，不使用同批次其他事件的当前内容。"""
    w3 = connect()
    f = registry(w3).functions
    pid = Web3.keccak(text=project)
    root, _, count, _ = f.getCommitment(pid, batch).call()
    index = event["sequence"] - 1
    digest = leaf(event)
    issues = []
    if not count:
        issues.append({"type": "uncommitted"})
    elif (
        proof.get("index") != index
        or event.get("project_id") != project
        or proof.get("sequence") != index + 1
        or proof.get("event_id") != event["event_id"]
        or proof.get("leaf") != hex32(digest)
    ):
        issues.append({"type": "modified", "event_id": event["event_id"]})
    elif not verify_path(digest, index, count, proof["siblings"], hex32(root)) or not (
        f.verifyProof(pid, batch, digest, index, proof["siblings"]).call()
    ):
        issues.append({"type": "invalid_proof", "event_id": event["event_id"]})
    return {"exists": True, "valid": not issues, "issues": issues, "root": hex32(root)}


def verify(bundle: dict, events: list[dict]) -> dict:
    """独立读取可信配置，禁止将证明文件指向的合约用作信任锚。"""
    w3 = connect()
    contract = registry(w3)
    pid = Web3.keccak(text=bundle["project"])
    batch = bundle["batch"]
    root, previous, count, timestamp = contract.functions.getCommitment(pid, batch).call()
    issues = []
    expected = {
        "version": 1,
        "root": hex32(root),
        "count": count,
        "previous": hex32(previous),
        "chain_id": w3.eth.chain_id,
        "contract": contract.address,
        "timestamp": timestamp,
    }
    for name, value in expected.items():
        if bundle.get(name) != value:
            issues.append({"type": "commitment_mismatch", "field": name})
    if not count:
        return {"valid": False, "issues": [{"type": "uncommitted"}]}
    logs = contract.events.Committed.get_logs(
        from_block=0, argument_filters={"project": pid, "batch": batch}
    )
    if len(logs) != 1 or Web3.to_hex(logs[0].transactionHash) != bundle.get("tx_hash"):
        issues.append({"type": "transaction_mismatch"})
    proofs = bundle.get("proofs", [])
    records = {event["event_id"]: event for event in events}
    if len(proofs) != count or len(events) != count or len(records) != count:
        issues.append({"type": "count_mismatch", "expected": count, "actual": len(events)})
    for index, proof in enumerate(proofs):
        key = proof["event_id"]
        record = records.get(key)
        if record is None:
            issues.append({"type": "missing", "event_id": key})
            continue
        if (
            proof["index"] != index
            or proof["sequence"] != index + 1
            or record["sequence"] != index + 1
            or events[index : index + 1] != [record]
        ):
            issues.append({"type": "order", "event_id": key})
        digest = leaf(record)
        if hex32(digest) != proof["leaf"]:
            issues.append({"type": "modified", "event_id": key})
        try:
            ok = verify_path(digest, index, count, proof["siblings"], expected["root"])
        except (ValueError, TypeError, AttributeError):
            ok = False
        if not ok:
            issues.append({"type": "invalid_proof", "event_id": key})
    # 整批重算，不允许伪造清单掩盖替换或重复事件。
    computed_root = None
    if events and len(records) == len(events):
        tree = build(events)
        computed_root = tree["root"]
        if tree["root"] != expected["root"]:
            issues.append({"type": "root_mismatch"})
        if tree["levels"] != bundle.get("levels"):
            issues.append({"type": "tree_mismatch"})
    return {
        "valid": not issues,
        "issues": issues,
        "root": expected["root"],
        "computed_root": computed_root,
        "count": count,
    }
