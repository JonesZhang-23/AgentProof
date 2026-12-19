# 评测

cases.json 包含 50 条人工场景。运行 `python evaluations/run.py --mode demo --output .local/demo-results.json`，先创建 `.local/` 目录。提供 AGENTPROOF_API_KEY，EVAL_FIXTURES 为 intact、modified、uncommitted、foreign 对应的 Trace UUID 对照 JSON。真实模型使用 --mode live。评测会比较返回的运行模式，逐条记录 HTTP 状态、工具、引用校验与延迟，缺少 fixture 的场景记录为跳过。

2026-12-15 的真实本机 Demo 工作流结果见 [Demo 基准结果](../evaluations/baselines/demo-results.json)。完整执行 50 条。参数准确率针对明确指定 Trace 的用例。篡改检测指标基于 7 条标注用例，样本规模用于回归。
