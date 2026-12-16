# Python SDK 接入

SDK 仅依赖 Python 3.11 及以上与 HTTPX。使用独立项目环境，在仓库根目录执行以下命令。只需要基础功能时省略方括号与其中的内容。

```sh
python -m pip install "./sdk[langchain,langgraph,otel]"
agentproof --endpoint http://localhost:8000 init
agentproof status
```

在控制台创建项目并获取项目 API Key，通过进程环境变量 `AGENTPROOF_API_KEY` 注入。仅采集需要 write，查询需要 read，审批与审计按需授权 control 和 audit。CLI 的 init 仅保存服务地址，SDK 从构造器或环境变量 `AGENTPROOF_ENDPOINT` 读取，默认 http://localhost:8000。远程部署应使用 HTTPS。

```python
import asyncio
from agentproof import AgentProof, trace

@trace(name="lookup")
async def lookup(term):
    return {"result": term.upper()}

async def main():
    with AgentProof() as client:
        async with client.task("检索", metadata={"agent": "retriever"}) as task:
            task.output = await asyncio.gather(lookup("redis"), lookup("mysql"))
        print(task.trace_id, await client.aflush(timeout=10))

asyncio.run(main())
```

同步函数也支持同一装饰器与 `with client.task(...)`。只有活动任务中的调用会被采集。可以嵌套调用，`asyncio` 任务继承 ContextVar，新建的线程若需要继承上下文，使用 `asyncio.to_thread` 或 `copy_context().run`。退出根任务前应等待所有子调用完成。业务异常原样抛出，追踪只存异常类型。手工记录用量可调用 `client.llm("model", input_tokens=100, output_tokens=25, cost=0.002)`。金额单位需在项目中保持一致。

## 故障与数据边界

- 每个事件在本地 SQLite 队列持久化，后台线程每 0.5 秒或满 50 条发送。可配置 interval、batch_size、timeout、spool_path。队列默认位于用户目录下的 .agentproof/queue，可通过 AGENTPROOF_SPOOL_PATH 调整，Windows 推荐使用短路径。
- 按服务地址与 API Key 摘要分区。断线后采用指数退避和抖动，最长间隔 30 秒。下次使用相同地址与密钥启动会重送原 event_id，服务端幂等处理。轮换密钥前应先排空队列。单个进程推荐复用一个客户端。
- `flush()` 表示已收到上报响应，链上确认需另查。返回 False 时检查 `client.delivery.failure` 及 `client.delivery.dropped`。永久性拒收会阻塞该队列，需修正配置并监控磁盘。队列目录不可多人共享，数据未加密，生产环境应使用加密卷。
- 输入输出按字段、常见凭据模式与 `AgentProof(secrets=[...])` 指定内容脱敏，超过 8192 字符的输入用截断标记替代，递归对象限制深度和节点总数。无法识别所有业务隐私。敏感上下文应在应用边界移除。受控调用需传递真实业务参数用于授权，切勿将认证凭据作为工具入参。

## 受控工具与适配器

```python
from agentproof import AgentProof, ControlDenied

def simulated_refund(order_id, amount):
    return {"simulated": True, "order_id": order_id, "amount": amount}

with AgentProof() as client, client.task("退款"):
    try:
        client.controlled("refund_order", simulated_refund,
                          {"order_id": "10086", "amount": 500}, wait=120)
    except ControlDenied:
        print("工具未执行")
```

工具须为同步函数，参数为 JSON 对象，异步应用可通过 asyncio.to_thread 调用。默认 wait=0，收到待审批时抛出 ApprovalPending，包含 approval_id。在同一任务下用相同参数与 approval_id 恢复。未获服务端明确授权时禁止回退到直接调用。将工具真实执行能力保持在受控边界内。被动追踪不会拦截其他调用路径。

LangChain 与 LangGraph 在活动任务内调用 `graph.invoke(state, config={"callbacks": [AgentProofCallback(client)]})`，回调从 `agentproof.langchain` 导入。通过 input_per_million 和 output_per_million 传入每百万 Token 单价，默认单价为零。OpenTelemetry 使用 `from agentproof.otel import AgentProofSpanProcessor`，随后 `provider.add_span_processor(AgentProofSpanProcessor(client))`。避免对同一工具同时启用多种自动追踪。

## 执行示例

从仓库根目录运行。运维示例使用本地模拟监控值，退款示例使用模拟订单，不会转账。

```sh
python examples/basic-agent/main.py
python examples/rag-agent/main.py
python examples/langchain-agent/main.py
python examples/langgraph-agent/main.py
python examples/approval-agent/main.py
python examples/basic-agent/anomalies.py
```

退款演示前请为 refund_order 配置超过 100 元审批的策略，在审批中心通过；异常演示时拒绝请求并设置合适的预算。示例使用内存检查点，需保持进程运行。异常演示中的 Token 与费用为明确标注的合成事件。

使用上报得到的 Trace ID 替换下方 UUID。

```sh
agentproof traces
agentproof verify UUID
agentproof audit UUID
agentproof export UUID -o proof.json
```

验证失败时命令返回 1。导出命令拒绝覆盖已存在的文件。参与开发可执行 `cd sdk`、`uv sync --locked --all-extras`、`uv run --all-extras pytest --cov=agentproof` 和 `uv build`。



## 独立安装与集成验收

在 sdk 目录运行 `uv build --wheel`，将生成的 Wheel 安装到另一个空虚拟环境，安装时启用 langchain、langgraph、otel 三个 extra。在仓库根目录使用该环境运行 `python sdk/tests/live_examples.py`。此脚本仅连接 127.0.0.1:8000，须先启动专用测试服务和 Anvil。它创建独立账号、项目、临时 Key 及退款策略，模拟管理员对两次审批作相反决定，运行六个示例并逐条调用提交、验证和导出接口，最后撤销临时 Key。账号和事件保留在测试数据库中。

2026-12-15 验收使用 Python 3.13.13，独立单测 16 项通过，覆盖率 92%。单测通过 HTTPX MockTransport 控制响应，覆盖离线重送、并行上下文、审批拒绝、异常输入和集成适配器。另在本机 MySQL 与 Anvil 环境运行上述集成脚本，真实 API 接收了六条 Trace，均通过链上验证。订单、运维数据和异常用量为模拟数据。
