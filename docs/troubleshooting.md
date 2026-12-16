# 排查

| 现象 | 检查 |
|---|---|
| Compose 无法连接引擎 | 查看 docker version 与 Docker Desktop 状态 |
| 服务启动但无表 | 查 init 容器日志，核对连接字符串和 Alembic revision |
| 无法验证链记录 | 检查 RPC 链 ID、合约地址、registry 卷与测试链状态是否一致 |
| 审计返回 503 | 确认 API 到 MCP 地址可达并检查 MCP 到 API 的访问 |
| SDK 上报滞后 | 调用 flush 查看是否成功，并检查 spool、API endpoint 与权限 |
