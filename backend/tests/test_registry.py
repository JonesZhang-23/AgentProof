import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

import pytest
from agentproof_verify import validate
from web3 import Web3

from app.blockchain import commit, connect, registry, verify
from app.merkle import build, hex32, leaf, verify_path


def sample(project, count):
    return [
        {
            "event_id": str(uuid4()),
            "trace_id": "trace",
            "project_id": project,
            "sequence": i,
            "output": {"sample": "例子", "price": 3.5},
        }
        for i in range(1, count + 1)
    ]


@pytest.mark.parametrize("count", [1, 2, 3, 4, 5, 17, 64])
def test_merkle(count):
    events = sample("test", count)
    tree = build(events)
    for i, proof in enumerate(tree["proofs"]):
        node = leaf(events[i])
        assert verify_path(node, i, count, proof["siblings"], tree["root"])
        assert not verify_path(node, count, count, proof["siblings"], tree["root"])
        assert not verify_path(node, i, count, proof["siblings"] + [hex32(node)], tree["root"])
        assert not verify_path(
            leaf(dict(events[i], status="x")), i, count, proof["siblings"], tree["root"]
        )


def test_jcs():
    assert leaf({"b": 1, "a": None}) == Web3.keccak(b'\x00{"a":null,"b":1}')
    with pytest.raises(ValueError):
        build([])
    with pytest.raises(ValueError):
        build([{"event_id": "same", "sequence": 1}] * 2)
    with pytest.raises(ValueError):
        commit("p", 1, sample("q", 1))
    with pytest.raises(ValueError):
        commit("p", 0, sample("p", 1))
    mixed = sample("p", 2)
    mixed[1]["trace_id"] = "different"
    with pytest.raises(ValueError):
        commit("p", 1, mixed)


@pytest.mark.skipif(os.getenv("AGENTPROOF_ANVIL_TEST") != "1", reason="Requires isolated Anvil")
def test_web3_verifier():
    assert connect().eth.chain_id == 31337
    project = str(uuid4())
    events = sample(project, 5)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: commit(project, 1, events), range(2)))
    bundle = results[0]
    assert bundle == results[1]
    assert verify(bundle, events)["valid"]
    with pytest.raises(ValueError):
        commit(project, 1, sample(project, 5))
    second = commit(project, 2, sample(project, 1))
    assert second["previous"] == bundle["root"]
    options = {
        "rpc": connect().provider.endpoint_uri,
        "chain_id": 31337,
        "project": project,
        "contract": registry(connect()).address,
        "batch": 1,
    }
    doc = {"events": events, "bundle": bundle}
    assert validate(doc, **options)["verified"] == 5
    for i in range(5):
        assert validate(doc, index=i, **options)["verified"] == 1
        modified = deepcopy(events)
        modified[i]["output"]["price"] = 404
        issues = verify(bundle, modified)["issues"]
        assert {"type": "modified", "event_id": events[i]["event_id"]} in issues
        with pytest.raises(ValueError):
            validate(dict(doc, events=modified), **options)
    assert not verify(bundle, events[:-1])["valid"]
    assert not verify(bundle, events[::-1])["valid"]
    assert not verify(dict(bundle, tx_hash="0x00"), events)["valid"]
    with pytest.raises(ValueError):
        validate(dict(doc, events=events[:1]), **options)
    with pytest.raises(ValueError):
        validate(doc, **dict(options, batch=2))
    corrupted = deepcopy(bundle)
    corrupted["proofs"][0]["siblings"][0] = "not-a-hash"
    assert not verify(corrupted, events)["valid"]
    assert not verify(dict(bundle, version=2), events)["valid"]
    assert not verify(dict(bundle, batch=3), events)["valid"]
    with pytest.raises(ValueError):
        validate(dict(doc, bundle=dict(bundle, tx_hash=second["tx_hash"])), **options)


@pytest.mark.skipif(os.getenv("AGENTPROOF_ANVIL_TEST") != "1", reason="Requires isolated Anvil")
def test_revoke_and_restart(tmp_path, monkeypatch):
    from app.blockchain import deploy_registry

    w3 = connect()
    assert w3.eth.chain_id == 31337
    if os.getenv("AGENTPROOF_SIGNING_KEY") or os.getenv("AGENTPROOF_REGISTRY"):
        pytest.skip("Requires a fresh local registry")
    monkeypatch.setenv("AGENTPROOF_CHAIN_DIR", str(tmp_path))
    with pytest.raises(RuntimeError, match="Trusted registry"):
        registry(w3)
    address = deploy_registry()
    assert deploy_registry() == address
    project = str(uuid4())
    events = sample(project, 1)
    bundle = commit(project, 1, events)
    f = registry(w3).functions
    sender = w3.eth.accounts[0]
    tx = f.revokeWriter(Web3.keccak(text=project), sender).transact({"from": sender})
    assert w3.eth.wait_for_transaction_receipt(tx).status == 1
    with pytest.raises(PermissionError):
        commit(project, 2, sample(project, 1))
    assert verify(bundle, events)["valid"]
    monkeypatch.setenv("AGENTPROOF_REGISTRY", sender)
    with pytest.raises(RuntimeError, match="bytecode"):
        registry(w3)
