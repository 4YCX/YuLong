# 四节点 CPU 连续性示例

依赖图为 PREPARE → BASELINE、METHOD → COMPARE。两条分支均依赖 PREPARE，COMPARE 需要两条分支都达标。METHOD 使用相同训练代码与固定配置，用于验证恢复一致性。

1. 使用 [桌面指南](../../docs/GUI_GUIDE.md) 准备独立项目、两台已授权资源和同一代码的两个快照。训练文件沿用 [Phase 02](../phase02_demo/README.md)。分别创建两个核验任务和两个实验任务。
2. 可以直接在图编辑器里选择任务和目标，或复制 workflow.example.json 到私有目录，用真实逻辑 ID 替换大写占位值。task_id、experiment_id、binding_id 和 snapshot_id 从本机项目视图取得。两个实验 target_steps 都为 100，第二个 segment_steps 为 30，必须声明 checkpoint 及 state-hashes-v1 契约。测试脚本的 experiment_spec 展示完整参数。
3. 依次校验、生成计划、审核资源和命令、批准、启动、通过 PREPARE、开启调度。A 与 B 各有一个槽位。B 封存后需等 A 空闲。选择检查点，规划 B 到 A，分别确认复制和恢复。等 METHOD 达到 100 且证据一致后再批准 COMPARE。
4. 复验自动化入口见 [测试协议](../../docs/TEST_PROTOCOL.md)。每次试验均新建项目和 UUID 目录，真实脚本不在默认测试集中。禁访是应用层控制。确认本机窗口可用后才运行真实桌面测试。

样例 JSON 不含主机、路径或可执行脚本。在替换占位值之前不会通过引用校验。
