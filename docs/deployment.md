# 部署

## Docker Compose

Windows、Linux、macOS 均可从仓库根目录运行 `python scripts/start-demo.py`。脚本在项目 .local 保存 Compose 实例所需的随机凭据，后续运行复用。常规部署从 .env.example 获取变量清单，使用各不相同的 URL 安全秘密，并设置外部模型的环境变量。执行 `docker compose up -d --build`，等待初始化迁移与合约部署结束。卷保留数据库、Redis、Anvil 状态及注册表。API_PORT、MCP_PORT、WEB_PORT、ANVIL_PORT 允许在宿主机更换绑定端口。

## 无 Docker 的开发

准备本地 MySQL、Redis、Anvil。设置 DATABASE_URL、REDIS_URL、JWT_SECRET、AGENTPROOF_RPC_URL 和 AGENTPROOF_CHAIN_DIR。Windows 的 scripts/local-db.ps1 针对本机独立演示数据库，先核对其安装路径和端口。在 Linux 和 macOS 用本地工具启动服务。安装 `uv sync --frozen` 后设置 PYTHONPATH，Windows 为 backend;mcp-server;sdk/src;verifier，其他系统使用冒号分隔。分别运行以下命令。

```
uv run alembic -c backend/alembic.ini upgrade head
uv run python -m app.blockchain
uv run uvicorn app.main:app --port 8000
uv run celery -A app.workers:celery worker --pool solo
uv run celery -A app.workers:celery beat
uv run python -m audit_mcp --http
```

在 frontend 执行 `npm ci` 与 `npm run dev`。AUDIT_MODE=live 时设置 OPENAI_API_KEY、OPENAI_BASE_URL、AUDIT_MODEL。模型调用会接收审计所需的脱敏证据摘要。

Compose 的 seed 服务在 Demo Mode 创建合成数据。可用 "docker cp agentproof-seed-1:/demo/account.json .local/demo-account.json" 取回账号。文件只用于当前本机实例。


## 账号注册

注册使用邮箱和密码。密码为 8–20 位，英文字母、数字、ASCII 特殊符号至少包含两类，区分大小写。邮箱校验格式，现阶段未接入验证邮件。已有账号按原密码登录。项目管理员可在项目设置中按邮箱添加成员并分配角色。
