# AgentProof

AgentProof 为 Python Agent 记录每次任务调用了哪些工具、各步骤耗时多久，以及操作经过了谁的审批。开发时可以从控制台追查一次失败，审计时可以导出记录，核对它是否与提交时的存证一致。

例如，Agent 收到「检查 Redis 内存」后调用检索工具。接入 SDK 后，这次任务会出现在控制台，点开即可查看调用、参数和结果。需要控制退款等操作时，可以给工具加人工审批。

## 快速开始

需要 Git、Python 3.11 或更新版本，以及正在运行的 Docker 和 Compose。首次启动会下载镜像，Demo 模式无需模型 API Key。

### 1. 启动本地服务

```bash
git clone https://github.com/JonesZhang-23/AgentProof.git
cd AgentProof
python scripts/start-demo.py
```

如果系统使用 `python3` 命令，请把启动命令中的 `python` 换成 `python3`。等待命令执行完毕，打开 [AgentProof 控制台](http://localhost:3000)。后端默认监听 `http://localhost:8000`。端口冲突或启动失败时，可查看 [部署指南](docs/deployment.md)。

### 2. 创建项目与密钥

1. 在控制台使用邮箱注册并登录。
2. 打开 **项目管理（Projects）**，点击 **新建项目**，为示例创建一个项目。创建后点击 **进入项目**。
3. 打开 **API Keys**，点击 **新建 API Key**，勾选 `write`，保存并复制密钥。它用于 SDK 写入执行记录。接下来在控制台查看记录时使用已登录的账户。

### 3. 运行第一个示例

在仓库根目录执行。输入密钥时使用刚在控制台复制的值。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install ./sdk
$key = Read-Host "AgentProof API Key" -AsSecureString
$env:AGENTPROOF_API_KEY = [System.Net.NetworkCredential]::new("", $key).Password
.\.venv\Scripts\python.exe examples/basic-agent/main.py
```

**Bash（Linux 或 macOS）**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install ./sdk
read -rs -p 'AgentProof API Key: ' AGENTPROOF_API_KEY
echo
export AGENTPROOF_API_KEY
.venv/bin/python examples/basic-agent/main.py
```

示例执行一次模拟知识检索，最后打印任务 ID 和上传状态。回到刚创建的项目，在 **执行追踪（Traces）** 中找到「Redis 故障分析」。打开详情后，可以看到 `search_knowledge` 调用及结果。如果状态是 `delivery unconfirmed`，先确认密钥属于当前项目且有 `write` 权限，再检查后端地址。使用非默认端口时，在运行示例前设置 `AGENTPROOF_ENDPOINT`。

### 4. 核对完整性

在任务详情点击 **验证**，然后点击 **开始校验**。如果该任务还未存证，回到已完成的任务详情点击 **存证**，提交完成后再校验。验证页面会显示链上根与按当前记录重算的根，也可导出证明。

## 接入自己的 Python Agent

给要记录的工具加上 `@trace`，再用 `client.task()` 包住一次业务任务。SDK 从当前进程读取上面设置的密钥。下面的示例可以放进现有 Agent 的入口。

```python
from agentproof import AgentProof, trace


@trace(name="lookup_order")
def lookup_order(order_id):
    return {"order_id": order_id, "status": "paid"}


with AgentProof() as client:
    with client.task("查询订单"):
        lookup_order("demo-001")
    if not client.flush():
        print("上传暂未确认，请检查服务连接")
```

替换函数前，先决定哪些参数和返回值适合记录。要让实际退款先经过审批，应使用 SDK 的受控调用接口并配置策略。接入步骤和示例见 [SDK 指南](docs/sdk-guide.md)。

## 记录怎样变成证据

SDK 将执行记录发给后端，后端保存记录并安排异步存证。链上登记的是一批记录的摘要（Merkle 根）及批次信息，事件正文、工具参数和报告保存在链下。核验会重算摘要，与链上的值比较。它能发现提交后发生的记录变化，原始输入的真实性和采集是否完整仍需业务证据。Demo 使用本地开发链。

## 项目目录

| 入口 | 查看内容 |
| --- | --- |
| [`sdk/`](sdk/) 与 [`examples/`](examples/) | Python SDK、接入样例与审批演示 |
| [`frontend/`](frontend/) 与 [`backend/`](backend/) | 控制台、API、记录存储、审批和异步任务 |
| [`contracts/`](contracts/) 与 [`verifier/`](verifier/) | 存证合约、独立证明校验 |
| [`mcp-server/`](mcp-server/) | 审计工作流查询执行记录与证据的工具服务 |
| [`deploy/`](deploy/) 与 [`scripts/`](scripts/) | 容器启动文件、面向开发者的启动和复验脚本 |
| [`docs/`](docs/) | 部署、架构、核验协议和测试记录 |

下一步可查看 [部署指南](docs/deployment.md)、[系统架构](docs/architecture.md) 或 [独立核验协议](docs/verification-protocol.md)。代码采用 [Apache 2.0 许可证](LICENSE)。
