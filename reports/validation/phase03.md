# YuLong Phase 03 Development Report

> **修订说明（Phase 03.1 定向复审，2026-12-14）**：本文件保留 Phase 03 首次收口（`phase03` 分支 `c9ef8cc`）的历史记录；后续复审修复、等价四节点 DAG 对照与最终核验结论见 [phase03-closeout.md](phase03-closeout.md) 及 [phase03-closeout-compare.json](phase03-closeout-compare.json)。修正三处事实口径：（1）第 3 节所列 `segment_target` 尚未在代码中实现（当前仅支持 `manual_approval` 与 `experiment_target`，`segment_target` 暂缓）；（2）第 1 节“未推送远端”为首次提交前状态，随后 `origin/phase03` 已推送至 `c9ef8cc`；（3）第 10 节 `control.py` 仅覆盖 B→A 迁移辅助对照，完整等价四节点 DAG 对照已于 Phase 03.1 补齐。

2026-12-14 · **Phase 03 必验项全部通过（23 PASS，0 FAIL，0 BLOCKED，1 NOT_RUN）**。在两台已授权独立 Linux 实例与本机 Ubuntu 24.04.5 Wayland 桌面会话上，完成四节点 DAG 并行调度、断联保留、故障重试、工作流内双审批迁移恢复（30→31→100）、GUI/CLI/Git+SSH 对照，以及无 GUI 依赖 CLI 与 `[gui]` 独立 wheel 冷安装双机复跑。可选的独立第二 Agent 接力（P3-T24）未获单独授权，标注 `NOT_RUN`。

## 1. 版本、基线、已交付功能与未完成事项

- **目标版本与基线**：`0.0.3`（`pyproject.toml`、`yulong --version`、`yulong init` 一致）；基线为公开 `main` 提交 `88bfcf89dcf5ebb1fd9276417c3c80f4ac870f5a`。运行环境为 Ubuntu 24.04.5（Wayland/XWayland）、Python 3.12.3、SQLite 3.45.1、Git 2.43.0、OpenSSH 9.6p1、pytest 8.3.4、ruff 0.9.10。
- **里程碑与测试基线**：

| 里程碑 | 提交 | 验证内容 |
| --- | --- | --- |
| S0 | `5845b02` | 基线 45 项回归（48.77 s）、两台实例与桌面边界确认、ADR 008 |
| S1 | `3053925` | SQLite v3 增量迁移、DAG 校验、不可变修订与审批，定向 12 项（4.48 s）、ADR 009 |
| S2 | `a37ab2d` | 容量槽位、有界控制器与崩溃对账，11 项集成（26.01 s）及双机 6 Run 故障测试、ADR 010 |
| S3 | `6665a72` | 一致本地投影 `ProjectView`、`activity`、工作流内迁移双审批，7 项集成（15.89 s）及 CLI 双机、ADR 011 |
| S4 | `a22bc1d` | 可选 `PySide6-Essentials==6.8.3` 桌面控制台、编辑器与泳道，Wayland 3 项（18.23 s）及无显示 3 项（17.11 s）、ADR 012 |
| S5 | `65afd93` | 进度保护、`PLAN_STALE` 与审批加固、`GUI_GUIDE.md`，62 项（55.67 s）、Wayland 3 项（13.91 s）、`desktop_live.py`（52.609 s）、`phase03.py`（43.057 s）、`queue_live.py`（13.951 s）、`control.py`（5 步共 10,738 ms） |
| S6 | 测试代码 `65afd93` | `yulong_infra-0.0.3-py3-none-any.whl`（90,664 B）headless CLI 冷安装 62 项（54.72 s）与 `[gui]` 冷安装 Wayland 3 项（14.80 s）+ 双机 `desktop_live.py`（50.078 s） |

- **未完成事项（不影响 P0）**：P3-T24 独立第二 Agent 接力尚未单独授权执行；真实无脚本人类用户多次重复计时未执行（当前 GUI 数据由 `tests/gui/driver.py` 自动化驱动采集）；P1 增强（工作流模板复制、自动推荐、动态 GPU 遥测、常驻用户服务）与 `relay` 偏移续传保持延后；本分支提交留在本机，未推送远端（等待用户授权）。

## 2. schema v3 迁移及 Phase 01/02 回归

- **非破坏性增量迁移**：见 [src/yulong/db/v3.py](../../src/yulong/db/v3.py)、[DATA_MODEL.md](../../docs/DATA_MODEL.md) 与 [ADR 009](../../docs/decisions/009-plan.md)。在 `BEGIN IMMEDIATE` 写锁内制作含 WAL 的 `before-v3-*.sqlite3` 备份并执行 `integrity_check` 与 `foreign_key_check`；支持新库、v1→v2→v3 与 v2→v3；旧版拒绝打开 v3；`init --json` 保留 `schema=1` 契约输出并以 `database_version=3` 区分真实 schema。
- **兼容性与回归**：`workflow`、`revision`、`node`、`edge`、`flow`、`item`、`attempt`、`reservation`、`approval`、`controller` 与原有 18 张表共存，不改写原 `task.status` 手工语义或已有 `dependency`（Experiment→Artifact）契约；`guard_*` 触发器阻止改写不可变计划与外键。源码全套（62 项 / 55.67 s）与 headless wheel 全套（62 项 / 54.72 s）均全部通过。

## 3. Workflow DAG、计划版本、分配与容量模型

- **DAG 与计划冻结**：[plans.py](../../src/yulong/orchestration/plans.py) 与 GUI 编辑器共享 JSON 校验 schema（UTF-8 JSON 上限 128 KiB、200 节点、1000 边），支持 `manual_gate`（`manual_approval`）与 `managed_experiment`（`experiment_target` / `segment_target`）。Kahn 拓扑排序拒绝环路、自环、重复键与跨项目引用；按优先级降序与声明顺序稳定排队。修改图、实验、绑定或容量后，旧批准立即因 `PLAN_STALE` 失效。
- **分配与容量预算**：`resource.max_managed_slots` 默认 1；跨项目通过 `reservation(released_at IS NULL)` 部分唯一索引统计占用；旧 CLI 直接 `run start` 通过 `controller.guard` 纳入容量边界并在冲突时拒绝，未登记外部进程仅记录 `declared_slots` 声明值，不宣称全系统 GPU 独占。主机身份异常触发 `HOST_IDENTITY_MISMATCH` 阻塞。

## 4. Controller 状态机、幂等、并发与崩溃恢复证据

- **并发与幂等**：`controller.tick` 对激活执行使用单机进程 Linux `flock` 与 `controller` 表 owner/generation 记录，多控制器争抢返回 `CONTROLLER_BUSY`；GUI 按钮禁用重复触发；`attempt.request_id` 与 `run.request_id` 唯一索引防止重复启动。
- **崩溃与边界**：在 `test_competing_and_crash`、`test_reconcile_after_lost_terminal`、`test_no_progress_not_a_success` 与双机 `queue_live.py`（13,951 ms）中验证：
  - 丢弃 `launch` 回执后节点先进入 `uncertain`，对账后恢复为 `running`，全流程无重复 Run；
  - 禁访节点（`YULONG_ALLOWED_RESOURCES` 排除）保持 `uncertain` 与 `reserved=1`，不误标失败或提前释放槽位；
  - 进程无进度（`step is None` 且 `exit 0`）或步数倒退（`INVALID_PROGRESS`）均按失败处理且不覆盖已有终态；
  - 独立节点 `exit 19` 阻塞下游 `review`，无关分支 `independent` 继续完成，用户确认 `node-retry` 后生成 `attempt_no=2` 并解锁下游；`pause` 只停止新派发，活动运行继续且可受控取消。

## 5. ProjectView、真实观测、进度与事件语义

- **单一读事务投影**：`reporting/projection.py` 提供 `view_version=1` 的 `project` 视图与基于 `event` 序号分页的 `activity` 视图，查询本地只读、零 SSH。
- **进度与诚实状态**：受管 Run 仅在声明进度协议与目标时显示 `step / target`（分段 30/100 标为 `needs_recovery`），无目标或超时/断联保留 `未知` 或 `上次 step / target`，外部手工声明标为 `manual 声明`；日志尾部按需读取并限制 32 KiB / 200 行，控制字符转义为纯文本。

## 6. GUI 架构、安装、实际交互、页面与已知限制

- **实现架构**：可选 `gui` extra（`PySide6-Essentials==6.8.3`、`shiboken6==6.8.3`，共约 95.3 MB wheel），核心 CLI 保持零第三方依赖。Qt 主线程通过 `QProcess` 调用 `python -I -m yulong.cli --state-dir ... --json`，不在 UI 线程执行 SSH，不维护第二份业务状态。详见 [GUI_GUIDE.md](../../docs/GUI_GUIDE.md) 与 [ADR 012](../../docs/decisions/012-desktop.md)。
- **六页信息架构**：`01 项目概览`、`02 工作流`（分层 DAG 图 + 编辑对话框 + 审批/控制栏）、`03 运行记录`（按资源分组并行泳道 + 真实进度 + 日志尾部）、`04 计算资源`（在线/历史/全局池 + 槽位 + 绑定/快照）、`05 产物与恢复`（checkpoint + 迁移双审批控制）、`06 活动时间线`（筛选/翻页/跳转/交接导出）。
- **已知限制**：首次 SSH 指纹与密钥/Agent 解锁、复杂实验 JSON 编写及临时 `peer_config` 密钥部署仍需在可信终端或高级 CLI 辅助完成；100 节点 200 边 20 次本地刷新实测 Wayland `p95 = 346 ms`（offscreen `321 ms`）。

## 7. 真实双机 DAG：并行时间区间、依赖解锁与失败处理

在两台独立 Linux 实例（`a`、`b`，PyTorch `2.5.1+cu124` CPU 单线程）上运行四节点菱形工作流 `PREPARE → BASELINE(a, 100), METHOD(b, 30/100) → COMPARE`：
- **并行重叠**：S5 CLI `phase03.py` 测得真实重叠区间 `7.253 s`；S5 GUI `desktop_live.py` 测得 `7.323 s`；S6 `[gui]` wheel 冷安装 `desktop_live.py` 测得 `7.115 s`（`2026-12-13T17:29:01.550346Z` 至 `2026-12-13T17:29:08.664880Z`），均确认 `BASELINE` 与 `METHOD` 在 `PREPARE` 人工门控通过后同时在两台服务器运行，且均未超出每机 1 槽位预算。
- **GUI 持久化与断联**：在并行运行第 16–17 步时 `pause` 并关闭第一个 GUI 进程；第二个 GUI 进程重启读回同一 `execution` 后 `reconcile` 观测到 `BASELINE` 推进至第 38 步、`METHOD` 已完成 30 步片段；随后禁访源 `a`，GUI 与 CLI 一致显示 `BASELINE` 为 `uncertain`、`上次 38 / 100`，恢复访问后继续跑满 100 步。

## 8. 工作流内迁移：双审批、30→31→100、产物校验及逻辑身份

- **片段不早解下游**：`METHOD` 在 `b` 完成 30/100 步并封存 checkpoint 后进入 `needs_recovery`，即使 `BASELINE` 已达 100 步，`COMPARE` 仍保持 `waiting_dependency`。
- **双审批与禁访源恢复**：在 GUI `05 产物与恢复`（及 CLI 对照）中先规划 B→A 迁移并执行第一次批准复制（直传 `9,596 B`，S6 耗时 `1,316 ms`），撤销临时互访密钥后将控制器限制为仅访问 `a`（CLI 验证访问 `b` 返回 `RESOURCE_DENIED`），在 `a` 独立校验副本后执行第二次批准恢复，由控制器发起新 Run 从 30 加载、首步 31 跑至 100，仅此时 `COMPARE` 解锁为 `ready`。
- **血缘与数值一致**：`Project`、`Task`、`Experiment` 与 `NodeExecution` 身份保持不变，新 Run 通过 `resumed_from_run_id` 与 `migration_id` 关联源 Run；6 组状态（`model`、`optimizer`、`scheduler`、`rng`、`global_step`、`data_cursor`）、最终 `loss = 0.24377945471631238` 与 `lr = 0.0027249052503906246` 与独立 100 步参考 `BASELINE` 完全一致（误差 0）。

## 9. Phase 03 验收矩阵（P0/P1，PASS/FAIL/BLOCKED/NOT_RUN）

总计 **23 PASS、0 FAIL、0 BLOCKED、1 NOT_RUN**（P0 23 项全部通过；P1 增强未列入本矩阵强制项；P3-T24 为可选第二 Agent 接力）。逐项明细与机器字段见 [phase03.json](phase03.json)。

| ID | 目标 | 判定 | 证据层级与主要依据 |
| --- | --- | --- | --- |
| P3-T01 | 基线与回归 | PASS | 本机 · 原 45 项保留，源码与 headless wheel 各 62 项通过 |
| P3-T02 | DB v3 演进 | PASS | 本机集成 · v1/v2→v3 备份、注错回滚、触发器保护、保留旧 UUID/FK |
| P3-T03 | DAG 校验 | PASS | 本机单测 · 四节点菱形图排序与环路/自环/跨项目/超限拒绝 |
| P3-T04 | 计划版本化 | PASS | 本机单测/集成 · 变更节点/容量/绑定触发 `PLAN_STALE`，旧批准拒派发 |
| P3-T05 | 分配与容量 | PASS | 本机集成 · 双项目竞争 1 slot 不超配，旧 CLI 边界与外部声明明确 |
| P3-T06 | 依赖解锁 | PASS | 本机集成 + 实机 · 失败/未知/无进度不解锁，独立分支与门控来源明确 |
| P3-T07 | 双机并发 | PASS | 实机 · S5/S6 两机并行重叠 7.115–7.323 s，各 1 slot 不超配 |
| P3-T08 | 启动幂等 | PASS | 本机集成 + 实机 · `CONTROLLER_BUSY`、禁重点击、丢回执无重复 Run |
| P3-T09 | 崩溃恢复 | PASS | 本机注错 + 实机 · intent/回执丢失/终态丢失注 73 退后对账恢复 |
| P3-T10 | 暂停恢复 | PASS | 实机 · `pause` 阻新派发不停活动 Run，`continue` 后继续解锁 |
| P3-T11 | 失败重试 | PASS | 本机 + 实机 `queue_live.py` · exit 19 阻塞下游，`node-retry` 后 2 尝试通过 |
| P3-T12 | 失联与未知 | PASS | 实机 + 受控模拟 · 禁访 `a` 后 `observation=unknown`、`reserved=1`，不误判 |
| P3-T13 | 安全取消 | PASS | 本机 + 实机 + GUI · 待执行/活动受管取消走身份校验，外部运行拒取消 |
| P3-T14 | 完成契约 | PASS | 实机 · 30/100 片段 exit 0 停在 `needs_recovery`，达 100 才解锁 `COMPARE` |
| P3-T15 | 工作流迁移 | PASS | 实机 · 双审批直传 9,596 B，撤权并禁访源后目标独立恢复 30→31→100 |
| P3-T16 | 产物与风险 | PASS | 本机 + 实机 · 缺副本阻塞、清理后副本 `unavailable` 而 `resume_validation` 留存 |
| P3-T17 | GUI 安装 | PASS | 本机 + 真实桌面 · 无 GUI wheel 正常且 `gui` 报 `GUI_UNAVAILABLE`，`[gui]` Wayland 可运行 |
| P3-T18 | GUI 编排 | PASS | GUI 自动化 + 实机桌面 · `Editor` 建图改边、审批、启停、门控与错误定位 |
| P3-T19 | GUI 观测 | PASS | 实机 + GUI · 并行泳道、断联/日志、`view project` 与 GUI 状态逐字段一致 |
| P3-T20 | GUI 持久性 | PASS | 本机 + 实机 · 慢 SSH 下 `beats` 心跳不断、切项目不串包、关窗重启对账继续 |
| P3-T21 | 交接与外部任务 | PASS | 本机 + 实机 · `manual` 声明标注、私有/脱敏导出分离、无 `/` 路径泄漏 |
| P3-T22 | 安全与性能 | PASS | 本机 + 实机 · 受控输入、暂存脱敏扫描、清理复查、RSS/心跳/SSH 实测 |
| P3-T23 | 对照与冷安装 | PASS | 实机 + 桌面 · CLI/Git+SSH/GUI 对照、独立 wheel 冷安装双机主流程通过 |
| P3-T24 | 独立 Agent 接力 | NOT_RUN | 可选 · 未收到第二 Agent 单独授权，保留 `NOT_RUN` |

## 10. GUI / CLI 对照、用户操作数与实际开销

| 路径 | 实测耗时（墙钟） | 主动操作 / CLI 调用 | 并行重叠 | 传输与校验 | 本机峰值 RSS / DB |
| --- | --- | --- | --- | --- | --- |
| Git+SSH 辅助对照（`control.py` B→A） | 5 步合计 `10.738 s`（不含人工等待与依赖整理） | 手工分段调用 5 步 | 无 DAG 并行编排 | `9,596 B` 直传（1,055 ms）、5,189 本地文件扫描 | `405,504 B` DB |
| YuLong CLI 工作流（`phase03.py`） | `43.057 s`（setup `2.383 s`，cleanup `0.881 s`） | CLI 共 `35` 次（写/tick `32` 次），`132` 次 SSH | `7.253 s` | `9,596 B` 直传（1,364 ms）、5,161 本地文件扫描 | 子进程 `25,092 KiB` / `471,040 B` DB |
| YuLong GUI S5（`desktop_live.py` 源码） | `52.609 s`（setup `2.444 s`，cleanup `0.849 s`） | GUI 动作两段合计 `91` 次（主动交互 `1.58 s`）、`140` 次 SSH | `7.323 s` | `9,596 B` 直传（1,364 ms）、5,216 本地文件扫描 | 首段 `227,960 KiB` / 次段 `179,184 KiB` / `471,040 B` DB |
| YuLong GUI S6（`desktop_live.py` 冷安装 wheel） | `50.078 s`（setup `2.609 s`，cleanup `0.904 s`） | GUI 动作两段合计 `92` 次（`53 + 39`，主动交互 `1.47 s`）、`140` 次 SSH | `7.115 s` | `9,596 B` 直传（1,316 ms）、5,241 本地文件扫描 | 首段 `172,204 KiB` / 次段 `175,572 KiB` / `471,040 B` DB |

- **口径说明**：以上 GUI 操作数与主动操作用时来自 `tests/gui/driver.py` 自动化驱动，不冒充真实无脚本人类用户计时；GUI 空闲时均观测到 `idle_ssh = 0`；GUI 慢操作期间心跳间隔最大 `630.4 ms`（第一段 `283.1 ms`），worker 采样最大间隔 `204.1 ms` / `49.9 ms`，无 UI 冻结；100 节点 200 边本地刷新在真实 Wayland 下 `p95 = 346 ms`（≤ 1 s）。

## 11. 冷安装、实机复跑、权限清理、公开仓库脱敏

- **独立 wheel 验证**：在仓库外私目录构建 `yulong_infra-0.0.3-py3-none-any.whl`（`90,664 B`，SHA-256 `0d45d096ec3f978228f8fbc2957178d3633dbfff8255a20f289f42c1ffb9f6fe`）。在无 PySide6 的 `s6-venv-cli` 中验证 `yulong --version`（`0.0.3`）、`init --json`（`database_version=3`）、`doctor --json` 与 `gui --json` 返回 `GUI_UNAVAILABLE`，并跑通 62 项测试（`54.72 s`）。在安装 `[gui]` extra 的 `s6-venv-gui` 中，真实 Wayland `tests/gui/test_console.py` 3 项通过（`14.80 s`），且 `desktop_live.py` 确认加载 `s6-venv-gui` 站点包并完成双机复跑（`50.078 s`）。
- **清理与安全核对**：所有实机试验均在各自独立 UUID 目录完成并在结束前移除代码树与会话目录、撤销临时 `authorized_keys` 与 `peer` 密钥，复核本地数据库无活动 Run 与未释放 reservation、`PRAGMA foreign_key_check` 为空、checkpoint 副本转为 `unavailable` 而历史 `resume_validation` 保留为 `verified`。工作区私有清单未暂存、未提交、未回显；仓库新增与修改文本已检查无端点 IP、绝对私路径、密钥或原始日志。

## 12. 技术决策与规格差异、风险、Phase 04 接手入口

- **关键决策与差异**：全部结构化决策见 [ADR 008–012](../../docs/decisions/008-phase03.md)：沿用 `argparse` + SQLite + 标准库（无 HTTP 服务、无常驻守护进程）；GUI 仅在窗口激活期间以 2.5 s 定时器触发 `controller tick`；`workflow migrate / copy / sync-copy / resume-run` 作为工作流级封装衔接现有 `migration` 双审批契约；`tests/e2e/control.py` 因目标端已有授权文件限制，在辅助对照中按 `replay-b → replay-a` 拓扑运行。
- **边界与风险**：`YULONG_ALLOWED_RESOURCES` 仅用于控制器应用层测试隔离，不提供系统级沙箱；训练示例固定使用确定性 CPU `float64` 路径，未验证 GPU/多卡分布式或 `relay` 偏移续传；未授权推送到远端仓库（目前仅保留在本地 `phase03` 分支）。
- **Phase 04 接手入口**：核心代码测试提交为 `65afd9305e1df7e124d8a1c6dd53f38af97dd8d4`；本机私有全套 JUnit、截图、数据库与冷安装环境位于用户数据目录的 `yulong-phase03`；后续可先按用户授权推送 `phase03` / 合并，并在保留稳定逻辑 ID、事件流与只读投影 DTO 的基础上规划 Phase 04 受控项目记忆。
