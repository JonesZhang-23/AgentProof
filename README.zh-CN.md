# AgentProof

基于区块链的 AI Agent 可信执行追踪与智能审计平台。使用独立 Python SDK 接入宿主应用，在控制台查看调用链、Token 和成本、处理高风险操作审批、核验链上存证并导出审计报告。

本机启动 Docker Desktop 后执行 `python scripts/start-demo.py`，然后访问 [管理控制台](http://localhost:3000)。注册后新建项目并生成 API Key，按 [SDK 指南](docs/sdk-guide.md) 接入。

![Merkle 树](docs/screenshots/merkle.png)

- [快速上手](docs/quickstart.md) · [架构](docs/architecture.md) · [部署](docs/deployment.md)
- [课设设计与答辩](docs/course-design.md) · [验收记录](docs/acceptance.md) · [性能测试](docs/benchmark.md)
- [验证协议](docs/verification-protocol.md) · [审计流程](docs/agent-workflow.md) · [威胁模型](docs/threat-model.md)
