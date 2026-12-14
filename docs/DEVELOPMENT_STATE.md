# Phase 01 历史记录 · 0.0.1

先读 README、产品原则、安全边界和测试协议。私有环境清单不进入版本库。

- S0 已实测，见 reports/environment/phase01.md。SSH 认证成功，互访认证待验，GitHub 初始未登录。
- S1 已完成。隔离安装与 doctor 成功，pytest -q 为 1 passed，验证重启、幂等、事件、权限和 FK。下一步是 S2 实机登记。
- S2 已完成。8 项本地测试通过。两端 SSH 注册、刷新、私有目录标记隔离均通过。见环境报告与 tests/e2e/fixture.py。下一步 S3。
- S3 完成，9 项本地测试通过，A 端真实 8 MiB 文件登记通过。见 reports/validation/phase01.md。下一步 S4。
- S4 完成。17 项本地测试通过。实机双向认证、8 MiB 直传与中转、64 MiB 受控中断并从头重试、冲突与崩溃恢复已验证。见 ADR 002、环境与验证报告。
- S5 完成。18 项本地测试通过。实机并行记录、隔离库模拟释放、B 独立复验及新进程交接通过，未执行真正的第二 Agent。
- S6 验收。自动化 29 项通过，真实双机 E2E 脚本先后使用可编辑包和独立 wheel 复跑，两次均成功并清理。实测 T01–T16 逐项边界见 reports/validation/phase01.md 与 phase01.json。
- GitHub 同步已完成。设备授权后创建私有仓库 `YuLong`，推送 S0–S6 的 7 个提交。远端 main 的 S6 提交为 `1e73e6abdd085c369cc403f8ec819df1058b4d48`，提交与文件树均与本地一致。同步前复跑 29 项自动化测试，全部通过。

## Phase 01 交接（历史）

main，版本 0.0.1，S0–S5 为过程记录，以上 S6 结论优先。最终提交用 git rev-parse HEAD 核对。所有测试会话目录、临时授权与连接已清理。原始证据仅保存在本机 XDG 数据目录下的 yulong-phase01（独立于默认产品状态）。其中 state 是清理后的主测试库，offline-simulation 与 acceptance 内 simulation 是历史快照，不能将其当作实时可用性。用 yulong --state-dir "$HOME/.local/share/yulong-phase01/state" status --project demo 查看。真实端点配置不得提交。

Phase 01 初次同步到私有仓库。Phase 02 复核时已公开，禁止擅改可见性和强推。若复测，先获取新授权并检查指纹，使用 examples/phase01_demo 中的独立会话。当前限制包括短期 SSH 连接、手工任务记录、稳定单文件、两后端从头重试，以及没有训练恢复或第二 Agent 实测。后续优先验证可续传后端和更广文件系统兼容性，再讨论 Phase 02。

# Phase 02 · 0.0.2

以本节为准。S0 核实基线 8a18300，29 项通过，详见 reports/validation/phase02.md 和 ADR 003。按 S1 数据库与工作区、S2 运行、S3 封存及续传、S4 恢复、S5 实验与交接、S6 复现顺序推进。按用户授权范围使用本机可信认证，私有清单与证据留在本机。未获授权不得发布。
- S1 继 2ee29cf。事务升级、备份和双机快照通过。下一步受管进程。
- S2 继 5dc17b8。受管运行与观测已实测，下一步集合与偏移续传。
- S3 继 4ba8ce2。已实测封存、变化拒绝和 64 MiB 偏移续传。下一步迁移计划与恢复。
- S4 继 fdc7795。跨资源计划与执行可对账，下一步 PyTorch 恢复与交接。
- S5 继 fe5de9a。45 项通过。两次独立实机 PyTorch CPU 恢复 30→31→100 与全程对照精确一致。首轮差异和数值设置见 ADR 007。Project、Task、Experiment 身份不变，两个 Run 独立可查，交接经多个新进程解析。后续在 S6 用干净 wheel 重测，原端口已出现连接拒绝，旧证据不能替代本次安装实测。
- S6 首次交付 5eeafb7 继 7f82b1f。当时核心实机通过，P2-T20 双机冷安装复跑受阻。源码与 wheel 各 45/45，冷安装单机 CPU 训练通过。两端原 SSH 端口均在认证前拒绝连接。未新购或重启实例。独立 Agent 与 Git + SSH 人工对照未执行。全项判定、各提交与证据范围见 [验收报告](../reports/validation/phase02.md)、[矩阵](../reports/validation/phase02.json)及[交接](../reports/validation/phase02-handoff.json)。

## S6 补测完成 · 当前状态

Phase 02 必验项全部通过。用户提供两台新实例后，对已核对的主机密钥和新实例身份分别复查，在新建虚拟环境安装原 wheel，完成 P2-T20。双机 PyTorch 30→31→100 与独立 100 步参考精确一致，断流后仅补传 48 MiB。Git + SSH 分步辅助对照通过，45 项回归再次全部通过。共 19 PASS、0 BLOCKED、0 FAIL、1 NOT_RUN。独立 Agent 接力为可选项，尚未单独授权。真实用户手工计时未执行。

新实例按独立资源验证。将已有授权文件的机器用作源端，临时授权只放到另一端。新增六个 UUID 目录和三次授权已清理并在线复核。两批共 20 个目录及 8 次授权均已清理。公开仓库 YuLong 的 main 已同步 Phase 02 的 8 个提交。GitHub 返回的 S6 补测提交 `b7f05a279909708986a7bf391c1985b9f4a46634` 与文件树均与本地一致。同步核验记录另行提交。

## 接手入口

1. 使用 git status -sb，git log -9 以及 git log -1 --format=%H --grep='^S6: ' 核对提交。S6 是报告提交，代码测试目标为 7f82b1f318cb1160afdca2fccf5686c27d257545。从 GitHub 接手时，可用 `git merge-base --is-ancestor b7f05a2 HEAD` 核实当前分支包含此次交付。
2. 本机私有证据位于用户数据目录的 yulong-phase02。latest-real 指向 S5 末轮实机状态库目录。其 handoff.json 是清理前快照，post-clean-handoff.json 是清理后观测。使用冷安装 CLI 和显式 --state-dir 查询 status --project demo --json。历史可查，实机测试文件已移除。不要在默认生产状态库注错。
3. 原始 JUnit 为 baseline.xml、s1.xml 至 s5.xml、final.xml、wheel-suite.xml。s1-live 覆盖 S1 与 S2，s3-live、s3-set 和 s4-live 分别记录续传、集合及迁移中断。real 下按 UUID 保留首轮差异和两次通过的观察；local-cold 是本机隔离训练。交付提交由私有 delivery.json 核对。
4. 私有 replay-root 指向补测证据目录。其下 train、offset、compare 分别为新双机训练、续传、分步对照，rechecked.json 保存清理后在线检查，post-clean-handoff.json 保存最新清理后交接，wheel-suite.xml 为补测回归。交付提交及新状态目录可从私有 delivery.json 解析。CLI 查询应指定 train 内对应会话的独立状态目录。
5. 下一步可评估 Phase 03 依赖与任务可视化。额外权限、真实用户对照、第二 Agent 或新资源按用户授权范围推进，历史样例文件已经清理。

# Phase 03 · 0.0.3 · phase03

S0 继 88bfcf8。基线与远端一致，Ubuntu 24.04.5 Wayland/XWayland 2160×1440，Python 3.12.3、SQLite 3.45.1、Git 2.43、OpenSSH 9.6p1、pytest 8.3.4、ruff 0.9.10。隔离开发安装、lint、format、45 项回归通过。原始证据在本机独占的 yulong-phase03 数据目录，baseline.xml 保存全部名称。沿用已授权双机 CPU 与受限互访测试，按本次身份验证结果新建会话。下一步为工作流与 schema v3，见 ADR 008。未授权发布本阶段代码。
- S1 继 5845b02。12 项定向通过，18 个旧表在隔离副本中原值一致，见 ADR 009。下一步为跨项目容量、控制器与故障对账。
- S2 继 3053925。队列、槽位、控制器与人工门控通过 11 项集成测试和双机故障场景。下一步为投影、交接和恢复。
- S3 继 a37ab2d。7 项定向通过，CLI 主流程成功，私有 s3-live 保存原始证据。下一步为桌面交互与测量。
- S4 继 6665a72。可选 Qt 控制台、编辑器、真实窗口和无显示交互各 3 项通过，见 ADR 012。下一步为 GUI 双机全程与证据对照。
- S5 继 a22bc1d。补齐 `process_started_at`、无进度/步数倒退拦截、`PLAN_STALE`、工作流审批约束与 [桌面指南](GUI_GUIDE.md)。`ruff`、62 项单元与集成测试、3 项 Wayland GUI 通过；真实 Wayland 双机主流程（`desktop_live.py` 52.609 s，并行重叠 7.323 s，B→A 直传 9,596 B 禁访 B 恢复 30→31→100）、CLI 对照（`phase03.py` 43.057 s）、双机故障工作流（`queue_live.py` 13.951 s，6 Run）与 Git+SSH 辅助对照（`control.py` B→A 分步 10,738 ms）均通过并清理。
- S6 验收完成。以 `65afd93` 构建 `yulong_infra-0.0.3-py3-none-any.whl`（90,664 B，SHA-256 `0d45d096ec3f978228f8fbc2957178d3633dbfff8255a20f289f42c1ffb9f6fe`）。无 Qt 依赖 `s6-venv-cli` 冷安装验证 `yulong gui --json` 返回 `GUI_UNAVAILABLE` 且 62 项单元与集成测试全部通过（54.72 s）；`[gui]` 冷安装 `s6-venv-gui` 通过真实 Wayland 3 项 GUI 自动化（14.80 s）并复跑双机桌面主流程（`desktop_live.py` 50.078 s，并行重叠 7.115 s，清理已复核）。Phase 03 矩阵共 **23 PASS、0 FAIL、0 BLOCKED、1 NOT_RUN**（P3-T24 独立第二 Agent 接力未单独授权）。详见 [Phase 03 报告](../reports/validation/phase03.md)、[矩阵](../reports/validation/phase03.json) 与 [交接](../reports/validation/phase03-handoff.json)。

## Phase 03 首次交接（历史快照）

1. 当前分支为 `phase03`，测试目标代码提交为 `65afd9305e1df7e124d8a1c6dd53f38af97dd8d4`（S6 报告另行提交，未修改核心代码与测试逻辑），尚未向 GitHub 推送，待用户明确授权后同步。
2. 私有证据位于本机用户数据目录 `yulong-phase03`，含 `s6-dist` wheel、`s6-venv-cli` / `s6-venv-gui` 冷安装环境、`s6-wheel-cli.xml`、`s6-wheel-gui.xml`、`s5-*` 与 `s6-gui-live` 会话日志、快照和数据库；实机测试目录与临时授权均已清理并复核。
3. 下一步按用户授权处理远端同步，随后可在既有稳定逻辑 ID、事件流与只读投影 DTO 基础上评估 Phase 04 受控项目记忆。

## Phase 03.1 收束 · phase03-closeout

- R0 远端只读核对 2026-12-14。main 88bfcf8，phase03 c9ef8cc，差异 0/7，未合并。原 65afd93 与 S6、R1 的 src 文件和原 wheel 一致。私有 closeout-baseline 记录 62+3 通过。接手 8c152de 及 6 个修改文件和新增 ADR 013，保留原始差异。在隔离目录复跑接手工作区 63 通过 2 失败，offscreen 3 通过。
- R1 8c152de 补契约负例与架构。本次修订同步信息、S3 完整 SHA 和先前误写的等价对照状态。旧矩阵的 23 PASS 只代表历史报告。对账不派发，恢复还须实际调度。
- R2 见 ADR 013。复现并验证直接受管启动在同一库内的预算加固。修正仅对账未派发及夹具已有 Run 的断言。21 项定向通过。下一步为实际桌面复核、等价对照和冷装。保持原版号及数据库版本，不推送合并。
- R3 继 eaf269c。Wayland 实测重启丢项目，新增选择恢复测试修复前失败、修复后通过。按 ABC / BCA / CAB 完成 9 次独立双机 DAG，PREPARE 至 COMPARE 中位数分别 32.0231、36.3307、40.6205 秒。各轮六状态与最终指标相等，9 次互访撤销、18 个远端目录在线复查均不存在。见 ADR 014。下一步按当前代码做冷装、故障及独立 GUI 双机复跑。
- R4 验证 44fc527。源码与独立无 Qt wheel 各 66/66，offscreen、Wayland 和安装版 Wayland 各 4/4。35 个打包模块一致，lint 和格式检查通过。双机故障 7 Run，无重复。安装版桌面 42.332 s，重叠 7.009 s。13 次会话共 26 个目录及 12 次授权均已清理，68 组 PID 与出生标记无活动残留。见 ADR 015。下一步登记报告与交付状态。
- R5 继 00ed566。P31-T01–09 与 P3-T01–23 均通过，旧 P3-T23 证据缺口已用同等 DAG 和新 wheel 补齐。真人体验 P31-T10 和独立接力 P31-T11 / P3-T24 未执行。技术验收通过，产品体验待签收。R5 验收时旧 phase03 已推送，收束分支尚在本地。

- 2026-12-14 经用户授权推送 phase03-closeout。GitHub 读回交付提交 `7d6b8bca986c900daa493d0793dc0df94c4ecc33` 与树 `f2b23304fb5d2df12162bab8658a1fe5c6ac6eca`，均与本地一致。main 和 phase03 未变，未创建 PR 或合并。R5 报告保留验收时的状态，本条和机器交接登记其后的推送。同步记录不改受测代码。

### 当前交接

1. 查阅[复审报告](../reports/validation/phase03-closeout.md)、[矩阵](../reports/validation/phase03-closeout.json)、[逐轮指标](../reports/validation/phase03-closeout-compare.json)和[机器交接](../reports/validation/phase03-closeout-handoff.json)。按 ADR 013–015 区分兼容性变更、对照范围及报告 SHA。用 `git status -sb`、`git log -6 --oneline` 及 `git diff --exit-code 44fc527 HEAD -- src tests examples pyproject.toml` 核对。
2. 私有 yulong-phase03 数据目录内 latest-closeout 指向本轮证据。delivery.json 记录交付 HEAD。source-* 与 cold-* 保存 JUnit，control、fault、desktop 和 wheel-desktop 保存独立实测，三路径各有 3 个对照目录。cleanup.json 与 final.scan 记录复查。不要把原件提交到 Git。
3. 本机 preview.sh 使用隔离的 demo 历史副本和 GUI 冷安装环境，调度关闭。两次实际开窗确认 4 节点完成、3 个 Run、恢复已验证但字节不可用。真实复跑须另建状态和已核验的授权会话，不能复用清理后的互访配置。
4. 收束分支已推送。创建 PR 与合并须另获授权。Phase 04 尚未启动，可从版本化计划、逻辑 ID、事件、真实观测与分级交接接口评审下一阶段设计。

## Phase 04 · codex/phase04 · 0.0.4

- S0 · 继承 2721605，与远端一致。设计哈希匹配，基线 baseline.xml 66/66、baseline-ui.xml Wayland 4/4，ruff 通过。用户已授权复核上一轮两台测试机，本期另验实例。下一步为 12 页 Shell。

- S1 · SH01–06、H01–05 顺序、双向导航、独立布局与命令面板。修复 Knowledge 分类元组索引和显示等待后，Wayland S1.xml 2/2，两个尺寸和两套主题共 48 张窗口截图。此时仅接入原项目查询，后续替换页面操作。

- S2 · v4 保留旧表。新增不可变修订、请求收据和提醒，独立普通项目、任务、会话及知识审查通过。S2.xml 18 项含 Wayland 开窗录入和迁移回滚。旧 v1 升级断言随终点改为 4，保留备份和关系核对。下一步为实际资源与终端。

- S3 · 接入资源、SSH 隧道、本地/远端存储、项目环境与分项就绪检查、统一 Execution 与未归属绑定、实验与有界指标（`metric`）、文件浏览、只读 Git 差异、真实 PTY 多标签终端、`MetricChart` 对比及 Phase 03 工作流桥接。本机单元测试与集成测试 75 项通过、Wayland GUI 测试 8 项通过（11.03 s）。两台远端测试实例当前非交互 `BatchMode=yes` 返回 `AUTH_REQUIRED`，暂标待用户可信终端认证后补测。下一步为 S4 AI 服务注册、能力矩阵与可编辑交接包。

- S4 · 保留接手版本的 S3 和 S4 界面。交接绑定来源、目标、环境和版本，编辑须重新预览，保存 Prepared 后可独立导出，只有用户明确声明已送达才记录 Delivered。登记只查路径和文件身份，不运行工具。打开进程不代表执行中。实际 Wayland/本机测试 11 项通过，含真实独立进程读取、无害工具启动、失败保留、跨项目拒绝。官方深度适配及第二 Agent 未授权未测试。两端重新核对身份与 PTY 成功，原方向因存在授权文件停止并清理，反向 64 MiB 断流续传通过，待新 GUI 双机验证。

- S5 · 本地和 Git 多位置按内容核验，SSH 复用 Artifact 和直传，迁移复用原两次审批。Wayland 新入口双机 43.331 秒，关闭后继续，模拟不可达并恢复，禁访源机后从 31 到 100，六状态一致，审查候选，清理 verified。测试驱动早期心跳计时异常已修，计时待冷装复测。两台真实内嵌 PTY 切页退出成功。新规划/对账/恢复接口反向实测 64 MiB，坏前缀拒绝、核验 16 MiB、补传 48 MiB，清理通过。12 项本地与模拟测试及独立 Qt 项目选择测试通过。默认环境显式切换，不自动恢复分布式或 relay。待 S6 冷装及覆盖审计。

- S6 · 验收候选，尚未封版。八页设置、只读诊断、私有数据库备份、偏好冲突校验、撤销入口、可选本地刷新、PTY 重连重新核验、双语布局及独立合成项目。本机设置与备份等 8 项通过，中文深色窄窗 150% 字号重启成功。无常驻服务、系统代理或账户变更。待从此代码提交构建独立 wheel、复测并按 P4 矩阵判断。

- S6.1 · 首轮冷装两种环境各 81 项、Wayland 和 offscreen 各 11 项，实机和直传清理通过。额外 1.5 显示缩放两项失败，桌面自动最大化为 1396 宽。按可用屏幕比例设置初始尺寸，原两个尺寸断言均已复跑通过。Compare 按当前项目异步查询并验证曲线实际点值。补齐跨项目手工关联、已阻塞环境、提醒和版本替代的验证。重建 wheel 复跑。

- S6.2 · 验收复查发现快照历史缺少逐行对比。补充内容与证据变更视图，旧编辑冲突可另存为独立候选并关联最新版，引用版本变化在审查和交接包中标明。6 项定向测试通过。后续重打包并独立重跑本地测试，双机测试的代码提交单独标记。

- S6-report · 工程候选未最终签收。产品 cc74896 冷装两套各 82 项，Wayland 与离屏各 12 项，1.5 系统缩放 8 项，附加产品走查通过。实机 5c03671 双机续跑、64 MiB 断流续传和 PTY 通过。11 组 UUID 已清理，10 个临时授权均已撤销，连接关闭。26/32 测试项有通过证据，P0 的 T05、T28–31 和条件 T32 仍未完整验收。接手见 reports/validation/phase04-handoff.json。仅本地提交，不发布、合并或进入 Phase 05。

- 第四阶段同步 · 2026-12-14T18:46:16+08:00 根据用户授权推送 [codex/phase04](https://github.com/4YCX/YuLong/tree/codex/phase04)。回读核验工程与报告提交 `1e0b7d25e8ac60600217f2a62afb22a0740a55ec`、文件树 `32039f0412e131b8a0030c504d4cb17056c46615` 一致。本条为单独的同步回执，未创建 PR、未合并，验收仍为 PARTIAL。
