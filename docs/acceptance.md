# AgentProof 本机验收

| 范围 | 实测 |
|---|---|
| 初始化与认证 | MySQL 8.0.44 执行 Alembic upgrade、check 无差异。注册、登录、刷新、登出、密钥轮换和项目隔离通过。 |
| SDK 与样例 | 独立 Wheel 安装，6 个示例实际提交到本地 API。SDK 16 项测试通过，92% 覆盖率。 |
| 链与独立验证 | Anvil 实际写入。执行记录原样验证通过，修改后定位到事件。Python 与 Solidity 验证、状态重启恢复和幂等通过。 |
| 审批 | 500 元模拟退款暂停，经管理员通过后 SDK 恢复。修改审批参数被拒，两次竞争消费只有一次获得许可。 |
| 审计与报告 | 通过 MCP 调查并生成引用。JSON、Markdown、PDF 导出实测。 |
| 浏览器 | Edge 实测登录、项目、密钥、主题、页面导航、实时事件、审批、审计、导出、Merkle 路径及验证。 |
| 并发压测 | 2 用户共 276 次 API 请求全部成功，另记录链上 Gas 原始数据。详见 benchmark.md。 |

本机隔离演示的 8 条事件链上根为 `0x99bdbbf4f0f281ee8018d56b6d10acf49b2bed31abb955a4fed38d54c443869d`。修改事件 `2d73ea06-8796-4fbd-b85e-9c75834ee9e4` 后，链下重算根为 `0x23a442cf9a36fcfbe1b1913163beb94d80f21b7414c2b84010717f5bece3c930`。审计报告 ID 为 `fbabc9a0-caf0-4d73-84e1-f75c68d0ffef`。这些标识对应本机临时 MySQL 与 Anvil 状态。

完整复验运行 `python scripts/acceptance.py`，并按部署文档配置 PYTHONPATH 和 AGENTPROOF_RPC_URL。仅在独立本地演示库启用 `--enable-local-demo`。另加 `--evaluate .local/demo-results.json` 可运行 50 个 Demo 评测场景。

## 2026-12-15 Compose 联调

Docker Engine 29.10.1。Compose 完成容器构建、私有 MySQL CA 与服务端证书生成、TLS 连接校验、自动迁移、注册表部署和种子数据填充。Celery 自动提交的 4 个种子批次全部通过链上验证。容器 API 端到端用例生成 5 个 MCP 证据步骤并通过三种格式导出。Edge 对容器前端的 4 项浏览器 E2E 全部通过。

50 条 Demo 评测全部通过，平均 10.1 次工具调用，平均耗时 1.70 秒。7 条带标签的篡改检测用例中 Precision、Recall 和 F1 均为 1.00。公开的回归样例见 [Demo 基准结果](../evaluations/baselines/demo-results.json)，该样本用于回归验证。

本机并行验收用前端端口 13000、API 18000、MCP 18001、Anvil 18546。默认 Compose 配置使用 3000、8000、8001、8545。

## 验收限制

- 当前环境没有配置真实模型密钥，模型路径只完成接入及配置，50 条评测使用 Demo 模型。
- 全量 Python 测试 74 项通过，语句覆盖率 81%。SDK 92%，链、Merkle 和 Worker 合计 88%。
- 编写了 GitHub Actions 工作流。本机运行了对应的主要检查，未在 GitHub 托管环境执行。
- 浏览器分析图按最多最近 500 条聚合。实时列表和链上列表采用有限窗口。验收使用 Windows 和本地 Anvil，未测公网测试网。

