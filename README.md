# AgentProof

AgentProof 帮你看清 Python Agent 一次任务里调用了哪些工具、在哪里失败，以及哪一步经过人工批准。执行结束后，可以核对导出的记录是否与当时的存证一致。

例如，跑一次 Redis 故障分析后，你可以在控制台展开任务，查看工具调用顺序和结果。如果接入模拟退款工具，还可以让高金额请求先等管理员批准。

## 本地试用

需要 Python 3.11 及以上版本和正在运行的 Docker Compose 环境。在仓库根目录执行：

```bash
python scripts/start-demo.py
```

打开 [控制台](http://localhost:3000)，注册并登录，创建一个项目。这个启动脚本使用 Demo 模式，可以查看示例数据、存证和审计流程，无需模型 API Key。

## 记录一次自己的调用

在项目的 **API Keys** 页面创建一个包含 `write` 权限的密钥。把密钥设置到当前终端的 `AGENTPROOF_API_KEY` 环境变量。SDK 默认连接 `http://localhost:8000`，使用其他地址时可设置 `AGENTPROOF_ENDPOINT`。

在仓库根目录用同一个 Python 环境安装 SDK、运行样例：

```bash
python -m pip install ./sdk
python examples/basic-agent/main.py
```

脚本会打印任务 ID。回到控制台的 **Traces** 页面，打开对应的任务看调用详情。在自己的程序里，可以用 `with client.task(...)` 包住一次任务，再给想记录的函数加上 `@trace(...)`。审批需要接入受控工具调用，具体示例见 [SDK 指南](docs/sdk-guide.md)。

## 查看存证

在 **Verification** 中选择已完成存证的任务，核对链上存证与当前记录。完整记录留在数据库，链上保存每批记录的摘要和批次信息。这能检查已提交的记录是否后来发生变化。原始输入的真实性和采集是否遗漏仍需业务证据。

## 从哪里读代码

| 目录 | 内容 |
| --- | --- |
| [`sdk/`](sdk/) 和 [`examples/`](examples/) | 在 Python 项目中记录调用，运行接入和审批示例 |
| [`frontend/`](frontend/) | 浏览器控制台 |
| [`backend/`](backend/) 和 [`mcp-server/`](mcp-server/) | 接收执行记录、处理审批和存证，为审计提供查询工具 |
| [`contracts/`](contracts/) 和 [`verifier/`](verifier/) | 链上存证合约，以及核对导出证明的独立工具 |

[部署指南](docs/deployment.md) · [架构说明](docs/architecture.md) · [独立验证](docs/verification-protocol.md) · [Apache 2.0 许可证](LICENSE)
