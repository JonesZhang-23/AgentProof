# 区块链课程设计

Agent 在任务期间依次产生可关联的事件。后台用事务保存有序清单，将规范 JSON 的 Keccak-256 摘要构成 Merkle 树。Solidity 按项目管理写入者、顺序追加批次，保存根、记录数量和前序关联。最小链上信息便于独立验证，并限制隐私暴露。

## 答辩顺序

1. 注册并创建项目、API Key、退款审批策略。
2. 跑运维追踪和模拟退款，观察实时事件、调用树与审批恢复。
3. 存证并在 Merkle Explorer 查看某叶节点的路径，在 Verification 对比双根。
4. 使用独立验证器核验证明文件。隔离演示用 acceptance.py --enable-local-demo 定位被改事件。
5. 执行审计 Agent 并展示引用，导出报告。说明本地链和漏报的信任边界。

详见 [数据库](database.md)、[验收](acceptance.md)、[实测基准](benchmark.md)。
