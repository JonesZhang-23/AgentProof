# MCP

Streamable HTTP 使用 http://127.0.0.1:8001/mcp。设置 Authorization 为 Bearer 加项目密钥，设置 X-Project-ID 为项目 UUID。需要 read 权限。通过 stdio 启动时，设置 PYTHONPATH 指向 mcp-server，运行 `python -m audit_mcp` 并在宿主进程环境中供应 AGENTPROOF_API_KEY 和 AGENTPROOF_PROJECT_ID。设 AGENTPROOF_INTERNAL_API 指向平台 API 根地址。

工具通过授权查询项目、失败任务、调用树、工具调用、审批、异常和成本。verify_event 检查单事件证明，verify_trace 对照链上数据并登记验证结果。generate_audit_report 组合现有证据。
