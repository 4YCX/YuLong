# 架构 · 0.0.4

本地 CLI 与可选 Qt 桌面控制台均将明确请求交给 Python 领域服务。SQLite（`user_version=4`）在本地保存用户私有的元数据、工作流计划、调度意图、事件和单次观测。无头 CLI 仅依赖标准库、Git、OpenSSH 与目标 Python；可选桌面端通过 `PySide6-Essentials` 子进程调用 `python -I -m yulong.cli --json`，不维护第二套状态，也不启动 HTTP 服务或常驻守护进程。

| 服务 | 持久证据与责任 |
| --- | --- |
| db、resources、transport | 事务与 v1/v2/v3 升级（`before-v3` WAL 备份），资源身份、生命周期、连接结果，固定命令和结构化参数 |
| workspace、experiments | 显式工作目录、不可变快照与解释器清单、任务和版本化实验定义 |
| execution | 提交启动意图，远端监督进程创建独立组并记录状态，控制器重新观测与进度校验 |
| artifacts、checkpoints | 远端全量 SHA-256、位置和集合契约，字节完整性与恢复验证分离记录 |
| transfers | 优先 A 直连 B，显式中转使用有界管道，`direct` 受限偏移续传及无覆盖发布 |
| recovery | 只读远端规划，批准复制与依赖准备，逐步对账，`ready` 后二次审批并复验目标 |
| orchestration | `plans`（DAG 校验与冻结修订）、`queue`（全局 `max_managed_slots` 预算与排队）、`controller`（Linux `flock` 推进与 `guard` 最终入场检查）、`migrate`（工作流内双审批恢复衔接） |
| reporting | 同一读事务生成 `ProjectView`、`activity` 分页时间线与经筛选的 `workflow handoff` / `handoff export` |
| gui（可选） | 六页 Qt Widgets 工作台与 DAG 编辑器，仅在窗口开启调度期间轮询，关窗停止新派发而远端运行独立继续 |

## 失败与边界

- **调度与启动**：先写持久 `attempt` / `reservation` 与 `Run`，再发起 SSH；启动超时通过原 `request_id` 对账，状态不可证明时保持 `unknown` 并保留槽位，禁止自动再发。只对拥有的受管子进程组请求停止。
- **容量与遥测**：`max_managed_slots` 是同一本地 SQLite 控制平面内用户声明的并发预算，不代表空闲 GPU 数量或物理独占锁；未接入动态 GPU 遥测，外部手工进程仅记录 `declared_slots`。
- **完成与恢复**：工作流节点目前仅支持 `manual_approval` 与 `experiment_target`（`segment_target` 暂缓实现）；训练片段达到阶段步数进入 `needs_recovery` 而非提前解锁下游。当前训练恢复证据来自固定 CPU 确定性路径示例与 `direct` 续传，尚未外推至任意 GPU 或异构框架。
- **迁移与隐私**：完整路径、配置引用、私有视图与命令仅在本地私有状态解析；活动连接、远端大文件、完整训练日志与模型实体不入库也不打包进 Git。安全与隔离边界见 [SECURITY.md](SECURITY.md) 与 [ADR 003–013](decisions/003-continuity.md)。

## 0.0.4 项目工作区

gui/shell.py 负责两层路由、面板和请求代次。product 通过 desk 的 JSON 标准输入提供查询与命令，视图读取本机投影，远端动作需要明确触发。历史控制台作为独立子窗口沿用原有控制器和迁移契约。主窗口和工作流窗口可分别退出，观察轮询和派发由各自窗口管理。详见 [ADR 016](decisions/016-phase04.md)。
