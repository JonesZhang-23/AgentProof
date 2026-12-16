# 独立验证协议

项目管理员通过独立渠道给出可信的 RPC、chain ID、合约地址、项目 ID 与批次号。若这些坐标全部来自待检查文件，攻击者可以把文件重定向到自己部署的合约。证明文件无需 API 密钥，可能含业务信息，请只在授权范围内共享。

从 `GET /api/traces/{id}/export` 下载 JSON。顶层的 `events` 为事件原文数组，`bundle` 为存证清单。未提交时 `bundle` 为空，不能给出通过结论。完整文件还包含展示用的 Trace 元数据，此部分不受事件根保护。

## 不安装后端的验证流程

在 Python 3.11+ 虚拟环境中运行以下命令。请把尖括号参数换成实际可信坐标。

```sh
pip install ./verifier
agentproof-verify proof.json --rpc http://127.0.0.1:8545 --chain-id 31337 --contract <registry> --project <uuid> --batch 1
agentproof-verify proof.json --rpc http://127.0.0.1:8545 --chain-id 31337 --contract <registry> --project <uuid> --batch 1 --index 2
```

已安装项目 Python 依赖时，可直接使用 `python verifier/agentproof_verify.py` 替代命令名。Windows 独立启动脚本默认端口为 18545。

验证器按以下顺序检查。

1. 比较指定网络和 RPC 返回的链 ID。合约键为 `keccak256(UTF8(project_id))` 和连续递增的 uint64 批次编号。使用可信合约的 `getCommitment` 读取根、上一根、事件数、时间戳。
2. 检查版本、承诺字段、交易收据、合约事件、区块和 Gas。验证器不使用后端返回的 valid 标志。调用方需选择已达到所需确认数的批次，节点应保留收据。
3. 默认逐条按 [v1 规则](merkle-tree.md) 计算并验证路径，事件数、顺序和唯一性也必须匹配。未参与验证的 `levels` 只供可视化。成功退出码为 0，JSON 返回 `verified` 条数。失败退出码非 0。
4. `--index` 使用零基下标，可提供完整导出或只保留目标事件和对应证明。除了本地验算，还通过 eth_call 调用链上 `verifyProof`。单条模式不声明同批次其他事件完整。

## 授权内的篡改演示

只在可信的本地演示链中进行。以下第一种模式使用导出文件创建 SQLite 内存副本，进程结束释放内存，原文件和后端数据库保持原样。

```sh
python scripts/tamper_demo.py --enable-local-demo proof.json
```

第二种模式会实际改变隔离 MySQL 演示库的一条记录，便于在审计面板中复现。要求本地 8000 端口运行 API，MCP 可用，环境中已设置 `AGENTPROOF_PROJECT_ID`、有 read 和 audit 范围的 `AGENTPROOF_API_KEY` 和 `DATABASE_URL`。只接受 mysql+asyncmy 驱动、127.0.0.1、13307 端口、数据库 agentproof_demo，不接受 URL 额外选项。创建专用测试事件时在 metadata 中显式写入 JSON 布尔值 `"tamper_demo": true`，完成封存和存证。

```sh
python scripts/tamper_demo.py --enable-local-demo --trace <trace-uuid> --event <event-uuid>
```

脚本验证完整性并锁定指定项目和事件，对照已验证导出与数据库记录，修改 output 后验证出现目标事件的 modified 问题，并请求审计报告。若报告服务不可用，修改依旧保留，可单独在控制台重试审计。另建新测试任务即可重复演示。

