# 系统架构

```mermaid
flowchart LR
    A[Agent SDK] --> B[FastAPI]
    UI[Vue] --> B
    B --> SQL[(MySQL)]
    B --> R[(Redis)]
    SQL --> W[Outbox worker]
    W --> C[Anvil Registry]
    B --> G[LangGraph]
    G --> M[MCP tools]
    M --> B
    V[Independent verifier] --> C
```

后端是模块化单体。独立 SDK 只依赖公开 API。采集事务内同时写事件、聚合数据和 Outbox。Worker 领取批次租约后在事务之外发送链上交易。MCP 通过原调用者凭据访问平台，并复用项目授权。前端对验证结果分别展示链上根与链下重建根。
