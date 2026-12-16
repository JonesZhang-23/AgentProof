# 存证链路实测记录

日期为 2026-12-14 至 2026-12-15。Windows x64，Python 3.13.13，Web3.py 7.16.0，Solidity 0.8.30，Foundry 1.7.1，OpenZeppelin 5.4.0。全部交易发生在本机 Anvil 开发链，chain ID 31337。每次重新执行会创建新的项目 ID 和交易。

| 测试 | 结果 |
| --- | --- |
| Foundry 合约 | 4 项通过，含 256 轮有序节点模糊测试 |
| Python Merkle、Registry 及 Outbox | 13 项通过，含真实 Anvil、故障注入、重复投递、授权撤销及单事件验证 |
| 覆盖率 | 456 条语句，56 条未覆盖，合计 88%，包含 2 个命令行入口 |
| 独立验证器 | wheel 0.1.0 安装到无后端依赖的独立环境，完整验证 3 条，单条模式验证第 3 条 |
| Celery | 独立 Redis 5.0.14.1、solo worker、SQLite 与 Anvil，真实投递存证和定时对账任务，确认结果为真 |

在完成 [本地部署](blockchain.md) 后，确保 `AGENTPROOF_ANVIL_TEST=1` 且 Python 与 Worker 使用同一个本地链目录，执行以下命令重测。

```sh
uv run pytest -c pyproject.toml backend/tests/test_registry.py backend/tests/test_outbox.py --cov=app.blockchain --cov=app.workers --cov=app.merkle --cov-report=term-missing
uv run python scripts/check_worker.py --enable-local-demo
uv build verifier --wheel --out-dir .local/verifier-dist
```

Worker 测试的事务为 `0x7838e98108b1bdd89f7fa5c77675ded831b7b931f165d703b61ea72d26f52162`，项目为 `d0e4b56b-409a-4006-94d4-3170e73f6385`。测试使用短期的本地隔离节点，公网浏览器无法查询此交易。Redis 5 的 RESP3 协商会回退到 RESP2。pytest 运行时出现 websockets.legacy 弃用警告。

## 重新加载链状态

在独立 Anvil 的 28545 端口向项目 `8d4f72b2-9207-4ad4-a9a0-a737900acc2a` 提交 3 条测试事件。待状态写入磁盘后，将同一时间点的 anvil.json 与 registry-31337.txt 复制到另一目录，并由 28546 端口的全新 Anvil 进程加载。新进程读出的合约代码、存证、事件日志和交易收据均通过验证。重复提交原批次返回相同回执。

- 合约为 `0x5FbDB2315678afecb367f032d93F642f64180aa3`。
- 第一批存证交易为 `0xcf4f2545e118268ab6c4ec514b192fa90fee0dcadfeed25429eaf41698824f4e`。
- 此笔 commitRoot 交易消耗 121928 Gas，不包含部署、注册和授权。
- 原始根为 `0x2583aa6d82bc707551283bb41b11c5e60381144ed1a6e014af04328fbb71761d`。
- 修改隔离 SQLite 副本中的中间事件后，新根为 `0x0c2241ccdfc1cd34ddb0c080ee446fff2c82b0c96f9eb7a397586bac2aefcd0d`，定位的事件 ID 为 `6472cba8-775a-48ab-bc30-667521fe7de0`。

本项测试覆盖快照恢复、回执读取和重复投递，不覆盖任意断电时间点、网络重组、Sepolia 或多主机签名协调。以上覆盖率只对应列明的三个模块。

