# 本地性能验收

本次测试于 2026-12-15 在 Windows 11、24 个逻辑核心、约 15.78 GiB 内存的开发机上运行。Python 3.13.13，Locust 2.48.0，Web3.py 7.16.0。API 使用 MySQL 8.0.44、Redis 5 和本地 Anvil，未启动 Celery Worker。测试前手动提交并核验一条种子 Trace，后续反复验证该 Trace。混合负载中有等待时间，本次测量仅供开发回归使用。各项数据不代表独占服务器的峰值处理能力或生产 SLA。

## 复现

在仓库根目录运行。先安装根项目开发依赖。链上测试需要可执行的 Anvil，可使用 PATH 中的版本或在 contracts 运行 npm ci 安装项目固定版本。API 压测需先启动本地测试服务，并为测试使用独立数据库和本地链。脚本限制 HTTP 目的地为本机。

```sh
uv sync --locked
uv run python benchmarks/run.py local --seconds 10 --stack "SQLite WAL + MockTransport"
uv run python benchmarks/run.py chain --seconds 15 --stack "Ephemeral Anvil + Web3.py"
uv run python benchmarks/run.py api --users 2 --seconds 8 --verify --stack "MySQL 8.0.44 + Redis 5 + FastAPI + Anvil, manual commit"
```

API 模式未指定 AGENTPROOF_API_KEY 时自动创建一次性测试用户、项目和临时 Key，结束时撤销临时 Key 并退出会话。用户和项目及事件留在测试库中。若指定该环境变量，请仅使用测试项目授予 read、write 的密钥。不要在命令行传入凭据。去掉 --verify 可在无需链上验证的环境中仅测采集和查询。

## 实测结果

| 场景 | 样本数 | P50 毫秒 | P95 毫秒 | P99 毫秒 | 错误率 |
|---|---:|---:|---:|---:|---:|
| 单条事件上报 | 92 | 9.91 | 21.79 | 27.56 | 0% |
| 10 条批量上报 | 46 | 13.04 | 24.97 | 667.83 | 0% |
| Trace 列表 | 46 | 5.06 | 9.26 | 10.31 | 0% |
| Trace 详情 | 46 | 4.88 | 9.67 | 668.54 | 0% |
| 通过 HTTP 验证种子 Trace | 46 | 31.57 | 51.76 | 124.75 | 0% |
| 构建 64 叶 Merkle 树及全部证明 | 241 | 1.71 | 3.14 | 3.95 | 0% |
| 单条链上提交 | 168 | 48.90 | 74.64 | 97.08 | 0% |
| 8 条合并链上提交 | 21 | 53.83 | 67.38 | 68.59 | 0% |
| 独立读取链上根并核验 8 条记录 | 21 | 12.51 | 21.33 | 24.47 | 0% |

- [HTTP 双用户结果](../benchmarks/results/20261215T012431309500Z-api/report.md) 的活动窗口为 8.210 秒。共 276 次请求，约 33.62 QPS，其中共写入 552 条事件，约 67.23 条/秒。每次迭代两次单条上报、一次 10 条批量上报、两次查询和一次验证。批量与详情的 P99 出现约 668 毫秒长尾。样本较少，46 个样本的最近秩 P99 就是最大值。
- [SDK 与 Merkle 结果](../benchmarks/results/20261215T012852295763Z-local/report.md) 在相同计算上比较每组 20 次函数调用。每组中位数从 0.1593 毫秒变为 9.5131 毫秒，按两组中位数之差折合每次调用增加 0.4677 毫秒。包含任务建立、装饰器与 SQLite 持久化成本，发送使用 HTTPX MockTransport，flush 在计时窗口外执行。此处排除了真实网络耗时。
- [独立临时 Anvil 结果](../benchmarks/results/20261215T012423945104Z-chain/report.md) 按 8 次单条提交与 1 次 8 条批量提交交替执行。真实回执 Gas 均摊每条从 125110.14 降到 15638.43。Gas 只计 commitRoot 交易，不含部署、项目注册或授权。临时链在退出时关闭，样本中保留交易哈希与 Gas，用复现命令可在新链重新测量。
- HTTP、SDK、Anvil 三次测试对应整机 CPU 峰值分别为 65.9%、52.4%、60.3%，整机已用内存峰值为 11025.79、13362.42、11025.98 MiB，Locust 进程树 RSS 峰值为 64.41、70.45、96.10 MiB。每 250 毫秒采样。开发机存在其他进程，链上和 API 两次测试时段部分重叠，整机资源无法归因于某个单独服务。

## 原始记录和口径

每次写入 `benchmarks/results/<UTC>-<mode>/`。environment.json 记录环境，samples.csv 保留逐请求耗时、状态、事件数和适用时的交易信息，resources.csv 记录资源，locust_*.csv 为 Locust 原始输出。report.md 根据成功样本按最近秩计算分位数，QPS 使用所有完成请求数除以活动窗口，吞吐量只计成功项目。Locust 自带表对耗时做分桶取整，数值会略有差异。

保留了首次导入路径错误的空样本目录 20261215T012249203516Z-local，已修复并重跑。012319 与 012335 两轮预运行仅统计 Windows 启动器的内存，后续改用完整进程树。SDK 加入循环输入保护后已重新测量，最终数据使用 012852 本地批次、012423 链上批次与 012431 HTTP 批次。


