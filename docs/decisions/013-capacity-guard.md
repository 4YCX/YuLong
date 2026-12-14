# ADR 013 · 直接受管运行与统一容量围栏

**Context** ADR 010 在 `controller.guard()` 中保留了 `not pool["reserved"] or pool["used"] < pool["capacity"]` 的兼容分支：当资源尚无工作流 `reservation` 时，两条直接通过旧 CLI（`yulong run start`）发起的受管运行仍可能在同一 1-slot 资源上并发超出 `max_managed_slots`。此外，在 `bindings.validate` 与写事务落库之间若发生资源 `identity_mismatch` 标记，也需要在 `BEGIN IMMEDIATE` 内进行最终检查。

**Options** （1）维持 `not pool["reserved"]` 旁路并仅在文档提示；（2）在 `controller.guard()` 的写事务内对所有非工作流受管新启动统一执行 `pool["used"] + 1 <= pool["capacity"]`，并在两条路径均校验 `lifecycle == "registered"` 与 `connectivity != "identity_mismatch"`。

**Decision** 采纳选项（2），替代 ADR 010 中关于无 `reservation` 时直接 CLI 可超配该资源的兼容条款。`execution.start` 在进入 `guard()` 之前已按 `request_id` 完成幂等检查并返回既有运行的 `refresh`，因此稳定 `request_id` 的重复调用仍保持幂等，已运行的任务不被中止，`queue.capacity` 仍禁止将容量调低至当前 `used` 以下。超出本地单库预算的外部进程与跨数据库实例仍只计用户声明槽位 `declared_slots`。

**Consequences** 同一本地 SQLite 控制平面内，所有新增受管启动（工作流派发、直接 `run start` 与 `migration resume-run`）与手工声明共同受 `max_managed_slots` 约束；预算满时返回结构化 `RESOURCE_CAPACITY` 与可操作提示。不破坏旧数据、旧库升级或稳定 `request_id` 幂等语义；仍不宣称操作系统级或跨机器 GPU 独占锁。

**Evidence** `tests/integration/test_controller.py::test_direct_cli_capacity_and_idempotency`、`test_frozen_revision_and_identity_fence` 和 test_direct_race_and_reservation。c9ef8cc 两连接同步预检后 1 槽放行 2 个，修复后放行 1 个且拒绝 1 个，定向 21 项通过。双机与冷装结论单列于收束报告。

**Status** R2 采纳（Supersedes ADR 010 直接 CLI 无 reservation 超配条款）。
