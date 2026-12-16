# 本地链与存证服务

AgentProofRegistry 采用 OpenZeppelin Ownable2Step 管理注册权限。部署者注册项目并指定管理员，项目管理员调用 authorizeWriter 和 revokeWriter 管理写入账户。每个项目的 batch 从 1 开始，previous 指向前一根，第一批使用零字节串。合约拒绝空根、零计数、重复根、编号跳跃、前序不匹配和未授权写入。合约没有删除和覆盖承诺的方法。原始 Prompt、工具结果、凭据和证明文件留在链下。

## 构建与测试

仓库附带 `backend/app/blockchain/registry.json`，含 ABI、创建字节码和运行时代码。修改合约后从仓库根执行以下操作。编译脚本使用 solc 0.8.30、Paris EVM、优化 200 次，依赖受 contracts/package-lock.json 锁定。

```sh
cd contracts
npm ci
node script/compile.cjs
forge test
cd ..
```

Windows x64 可将 forge 命令改为 `./node_modules/@foundry-rs/forge-win32-amd64/bin/forge.exe test`。若已下载官方本地编译器，可追加 `--use ../.local/solc.exe`。新字节码与旧部署不一致时应分离链状态和地址目录，保留历史节点与验证环境。

## 独立启动

Windows PowerShell 在仓库根运行以下命令，脚本会启动仅监听回环地址的 Anvil，并为当前终端设置 RPC 和状态目录。已有本项目同一链时直接校验其代码。其它终端必须使用一致的环境。

```powershell
uv sync
npm ci --prefix contracts
./scripts/local-chain.ps1
$env:PYTHONPATH='backend'
$env:AGENTPROOF_ANVIL_TEST='1'
uv run pytest -c pyproject.toml backend/tests/test_registry.py backend/tests/test_outbox.py
```

脚本默认使用 `127.0.0.1:18545` 和 `.local/chain-test`。另建实验时同时指定 `-Port 28545 -Name chain-smoke`。Anvil 状态每 2 秒写入一次。始终为不同节点分配不同目录。环境变量不会写入系统配置。

Linux / macOS 使用本地 Foundry。在仓库根依次运行以下命令，前台运行 Anvil，后续命令放到第二个终端。

```sh
mkdir -p .local/chain
anvil --silent --host 127.0.0.1 --port 8545 --state .local/chain/anvil.json --state-interval 2
```

```sh
export PYTHONPATH=backend
uv run python -m app.blockchain
AGENTPROOF_ANVIL_TEST=1 uv run pytest -c pyproject.toml backend/tests/test_registry.py backend/tests/test_outbox.py
```

默认链为 31337。首次部署将地址原子写入 `registry-31337.txt`，重启时读取地址并比对运行时代码。API、部署进程和 Worker 需要共享 `AGENTPROOF_CHAIN_DIR`，其中 writer.lock 协调本机多进程账户 nonce。若链快照丢失，应用拒绝把新合约当成原始合约。备份时保持数据库、合约地址和链状态一致。突然断电可能丢失最近尚未持久化的出块。定时对账能检测问题，但无法从缺失的链重建可信记录。

## Worker

设置与 API 一致的 DATABASE_URL、REDIS_URL、AGENTPROOF_RPC_URL 和 AGENTPROOF_CHAIN_DIR，在两个独立进程里分别运行以下命令。Windows 建议使用 solo。无 Redis 的开发环境也可使用 `python -m app.workers` 前台轮询。

```sh
uv run celery -A app.workers:celery worker -P solo -c 1 --without-gossip --without-mingle
uv run celery -A app.workers:celery beat --schedule .local/agentproof-beat
```

- 最终事件齐全后，同一数据库事务写入 sealed 标志和 Outbox。Beat 每 5 秒扫描最多 32 个到期任务，单轮并发上限 4。广播前使用项目行锁分配批次、固定快照，在短事务提交后释放数据库锁。
- sending 租约 8 分钟，超时可重新领取。发出交易后等待回执和确认数。重复投递会查询链上状态和 Committed 日志，已有相同根的批次复用原交易，冲突会失败。最多 6 次业务尝试，失败按指数退避，最终进入 dead。该项目后续批次将阻塞，修复原因后由有 write 权限的用户调用 `POST /api/traces/{id}/commit` 重新提交同一批次。
- 每 5 分钟优先核验最久未检查的 32 个 confirmed 批次。发现异常后记录 verification_records 及 CRITICAL 告警。RPC 不可用时 API 返回 503，不将不可用误报为篡改。
- `POST /api/traces/{id}/verify` 验证整批，`POST /api/traces/{id}/events/{event_id}/verify` 验证单条。第三方可使用 [独立验证器](verification-protocol.md)。

在有独立 Anvil 节点和 redis-server 可执行文件的环境中，运行 `uv run python scripts/check_worker.py --enable-local-demo` 可以检测真实的 Celery 队列。脚本在空闲的 26379 回环端口上创建临时 Redis，启动单独的 worker，向隔离 SQLite 文件写入两个测试事件，将存证和对账任务投递到唯一队列，检查交易和验证记录后关闭这两个子进程。证据保留在 `.local/worker-smoke-<uuid>`。Worker 不开放远程管理队列，避免旧版 Redis 不支持管理队列依赖的 ZADD GT 命令。

## 信任与部署边界

本地 Anvil 的账户可公开推导，任何能访问 RPC 的主体都有能力影响本地链。仅用于本机演示，不能抵抗控制节点或重写链状态的管理员。承诺证明存证后数据与摘要是否一致，无法证明输入真实、采集完整或存证前没有伪造。单机文件锁不适用于多台主机独立广播同一账户。

可选 Sepolia 模式要求预先部署同一编译产物，使用测试账户环境变量 AGENTPROOF_SIGNING_KEY、AGENTPROOF_REGISTRY、AGENTPROOF_RPC_URL 和 AGENTPROOF_CONFIRMATIONS。此模式不会自动部署或申请测试币。服务端仅允许链 ID 31337 和 11155111。RPC 需要支持按项目过滤完整历史日志。本项目未在公网上验证测试网模式。

