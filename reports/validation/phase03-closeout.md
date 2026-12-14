# YuLong 0.0.3 · Phase 03.1 收束复审

2026-12-14 · **技术验收通过**。P31 必验 9/9 通过，P3 必验 23/23 通过。真人无脚本体验及独立 Agent 接力未执行。当前交付在本地分支，尚未发布或合并。

首次报告记录了 23 PASS。复核时发现 P3-T23 的 Git + SSH 只覆盖迁移，缺少同一次实验中并行运行的连续基线。旧五步用时 10.738 秒不能与当时的 CLI 43.057 秒、源码 GUI 52.609 秒或安装版 GUI 50.078 秒换算加速比。本次以**九次等价工作流和新包双机复跑**重新判定该项。Git + SSH 脚本在这个短任务中用时最少。尚无真人效率结论。

[首次报告](phase03.md) · [验收与测试证据](phase03-closeout.json) · [九次对照逐轮数据](phase03-closeout-compare.json) · [机器交接](phase03-closeout-handoff.json)

## 1. 接手记录与版本

| 角色 | 实际提交 |
| --- | --- |
| 远端 main 与合并基线 | `88bfcf89dcf5ebb1fd9276417c3c80f4ac870f5a` |
| 首次 S5 测试源码 | `65afd9305e1df7e124d8a1c6dd53f38af97dd8d4` |
| 首次 S6 报告与远端 phase03 | `c9ef8ccf84a5070866da0ff57968f7ecb3a48eef` |
| 接手时 phase03-closeout 的 R1 | `8c152defcd1e5bcba2a4c62775c6f73b02fee44d`，另有 6 个改动文件和新增 ADR 013 |
| R2 容量、身份和契约回归 | `eaf269ce59f6e1a255a9ede454b08f8beb946b2c` |
| R3 最终源码与 R4 构建目标 | `44fc527e740f693f307c6c74df01f578c076ce0c` |
| R4 验证记录 | `00ed5662e2f62ebee95458fa1d883515bf683acf` |
| R5 报告提交 | 见[交接文件](phase03-closeout-handoff.json)的 `report_commit`，后续只登记报告 SHA |

用 `git log -1 --format=%H -- reports/validation/phase03-closeout.md` 取报告提交，用 `git diff --exit-code 44fc527 HEAD -- src tests examples pyproject.toml` 检查受测代码。私有 delivery.json 另记登记后的 HEAD。复审未改版本号，安装包须核对摘要。

本机 Ubuntu 24.04.5 LTS、Python 3.12.3、SQLite 3.45.1、Git 2.43.0、OpenSSH 9.6p1、pytest 8.3.4、ruff 0.9.10、PySide6 6.8.3。真实 Wayland 会话 2160×1440，缩放 1.0，逻辑 96 dpi。两台不同 Linux 实例使用 Python 3.12.3 和 PyTorch 2.5.1+cu124，各训练进程 CPU 单线程。没有使用 GPU。

## 2. C01–C03 的发现与处理

**C01 接手。** 保留工作区差异和用户新增决策，核对 Git 祖先、文件树、历史 wheel 与源码。S5、S6、R1 的产品源码一致。私有基线 closeout-baseline.xml 62 项、closeout-baseline-gui.xml 3 项通过。接手时的未提交版本在独立目录得到 63 通过、2 失败，offscreen 3 项通过。下面两项保留失败记录 current.xml，修复后 R2.xml 定向 21/21，最终又分别在源码和冷装验证。

- `test_direct_cli_capacity_and_idempotency` 只做对账就断言执行成功。此时合法状态为 ready。改为先确认未创建 attempt，再执行一次调度 tick，最后检查真实终态。
- `test_workflow_migration_approval` 的 source 夹具已有一次运行，加上分段共两次。现在记录确切的两个 Run ID，复制后断言集合不变且没有迁移 attempt，二次批准后仅对账仍无新 Run。模拟恢复缺少证明时拦截为 RECOVERY_UNVERIFIED，真实恢复成功另由双机验证。

**C02 事实校正。** 更新架构、CLI、数据模型、GUI 指南和首次报告的修订说明及机器清单。核对原 S3 提交、远端状态、重复声明、调度生命周期和完成条件。当前只接受 manual_approval 与 experiment_target。test_unsupported_completion_contract 对片段目标和未知目标返回 INVALID_GATE 或 INVALID_NODE，且 workflow 和 flow 均为空。可选 segment_target 继续延期。

**C03 正确性。** 主要变更在 [controller.py](../../src/yulong/orchestration/controller.py)、[migrate.py](../../src/yulong/orchestration/migrate.py)、[CLI](../../src/yulong/cli.py) 和 [集成测试](../../tests/integration/test_controller.py)。以下结果均由最终源码复验，旧行为单独注明。

| 判定 | 复现、处理及主要证据 |
| --- | --- |
| FIXED · 直接启动 | 在 c9ef8cc 归档用两个连接同步完成预检，1 槽、无预留时直接启动两次都获准。属 ADR 010 原兼容条款。沿用并补强接手改动，在 BEGIN IMMEDIATE 最终检查 used + 1 ≤ capacity。工作流已计入预留，不重复加一。test_direct_race_and_reservation 现只放行一个，另一个返回 RESOURCE_CAPACITY。见 [ADR 013](../../docs/decisions/013-capacity-guard.md)。 |
| FIXED · 目标复验 | 写入前复查注册状态及身份异常，迁移决定也检查身份。test_frozen_revision_and_identity_fence、test_stale_capacity_and_identity、test_target_drift_rejected 覆盖冻结旧修订、新修订错误批准、容量和目标变化。旧修订的授权仍按原目标有效性判断。 |
| CONFIRMED · 预算 | test_competing_and_crash 两项目仅一个预留。test_declared_and_direct、test_direct_cli_capacity_and_idempotency 验证外部声明、直接占用、缩容拒绝和稳定请求复用。双机另拒绝两次冲突。未知不释放，不抢占运行。 |
| CONFIRMED · 幂等与依赖 | test_intent、test_competing_and_crash、test_reconcile_after_lost_terminal、test_ack_unknown_pause、test_no_progress_not_a_success 验证重入、持久化断点、未知保留、无进度及终态保护。双机丢回执后对账未重复，GUI 与 CLI 并发得到 CONTROLLER_BUSY。 |
| CONFIRMED · 迁移 | test_workflow_migration_approval 覆盖过期摘要、错序、旧接口绕过及两次审批。test_unavailable_input、test_copy_corruption 与实机禁访覆盖缺输入、损坏和独立复验。达标前 COMPARE 保持等待。 |
| DOCUMENTED_LIMIT · 范围 | 同一 SQLite 的声明预算。外部运行按用户声明计入，无跨库锁、无动态 GPU 遥测。只取消拥有且可验证的进程。未测试物理断网、异构 GPU 或多卡恢复。 |

## 3. C04 等价四节点对照

使用 [同一复跑协议](../../examples/phase03_demo/README.md)。gitssh、cli、gui 轮换顺序为 ABC、BCA、CAB。每次重新建独立目录，实际检查两机身份、训练 Git 版本、配置、环境摘要和每步 0.14 秒注入延迟，训练输出不复用。Git + SSH 的 [dag_control.py](../../tests/e2e/dag_control.py) 复用部署、身份、传输接收器和清理代码，独立发起并行命令、检查进度和控制依赖，不启动受管 Run 或工作流控制器。命令行走 phase03.py，桌面走 desktop_compare.py 的实际 Qt 控件。measure.py 用单调时钟，compare_results.py 复核九份独立会话与结果。

PREPARE 核验开始至 COMPARE 最终确认，包含训练等待、监控、双机传输、目标复验和恢复。每行的三次用时按该方法轮次排序。秒为单位。

| 方法 | 第 1 / 2 / 3 轮 | 中位数 | 最小–最大 | 并行重叠范围 | 核心本机 SSH 次数 |
| --- | --- | ---: | --- | --- | ---: |
| Git + SSH | 32.2392 / 32.0231 / 31.7959 | 32.0231 | 31.7959–32.2392 | 6.9849–8.3401 | 32 |
| YuLong CLI | 38.3577 / 36.3307 / 35.7336 | 36.3307 | 35.7336–38.3577 | 7.0208–7.1241 | 108–110 |
| YuLong GUI | 40.6205 / 40.6515 / 40.5299 | 40.6205 | 40.5299–40.6515 | 6.9570–7.1210 | 106 |

每次 A 跑连续 100 步参考，B 跑至 30/100 后等待，确认 A 空闲才 B→A 直传 9,596 B 并校验摘要。撤销互访，应用层限制仅可访问 A，验证 B 被拒后从 30 加载、首步 31、终步 100。父运行与恢复结果关联，片段未解锁 COMPARE。模型、优化器、调度器、随机状态、全局步与数据游标六组摘要逐一相同，loss 为 0.24377945471631238，lr 为 0.0027249052503906246。九次均无非预期错误、重复训练、重试或遗留阻塞。

**操作与结果整理。** 每条路径每轮由一条脚本驱动，引用由夹具提供，无须人手重复输入路径、ID 或命令。人工动作和耗时未测。三类自动化时长覆盖范围不同。

- Git + SSH 并行提交动作 0.486–0.698 ms。每次可查一份结果摘要，跨次关联依赖脚本和日志。编写脚本、部署工具及首次认证未单独计时。
- CLI 核心 24–25 次子命令，全程 33–34 次。核心创建进程累计 14.352–16.273 ms。一次项目视图可核对全局，另可导出交接。
- GUI 核心 20 次点击、2–3 次选择、3 次填入（两份门控依据及一次互访配置），自动控件动作 0.1798–0.2153 s，含嵌套确认。全程 67–68 个控件事件。窗口内部调用 CLI 为核心 44 次、全程 61 次。夹具额外 CLI 核心 1 次禁访检查、全程 4 次。一次刷新可看全局，时间线另有交接导出。预览、批准、恢复校验仍需保留。
- 额外开销可见于工作流状态持久化、持续对账、投影及界面子进程。三轮不足以拆分各因素的因果贡献。没有依据宣称人类节省时间。

**资源口径。** 逐轮 setup 1.958–2.376 s，清理 0.691–0.796 s，复用可信连接。登录、夹具部署、建图、后续导出和扫描与核心计时分开。SSH 统计本机命令含配置查询，不含机器间调用。含清理总次数分别为 80、156–158、154。Linux ru_maxrss 主进程峰值中位数分别为 23,488、23,184、167,692 KiB，子进程最大值在 JSON 单列，不相加。核心期数据库主文件增量均为 0 B，逻辑增量分别为 0、49,152、49,152 B。含 WAL 文件增量中位数分别为 0、2,163,000、2,134,160 B。按文件名及同大小文件 SHA-256 检查源树、该轮证据和隔离临时目录，每轮 5,281–5,293 个文件，未见训练实体。扫描不覆盖整台电脑。

## 4. C05 实际桌面与试用

按[桌面指南](../../docs/GUI_GUIDE.md)在独立状态库使用。实际窗口验证了项目与任务、建图及审批、并行泳道和日志、资源及历史、产物双审批、事件和交接。注册与身份核验使用已授权夹具，复杂实验 JSON 和首次可信登录仍需用户准备。慢 SSH 是本机延迟模拟，切项目后旧响应未覆盖选择。真实双机另核对暂停、重新打开、未知、分段阻塞、复制、恢复、完成等状态与 CLI 一致。

**中等影响的操作问题已修复。** 两项目、多次执行时，选择第二个项目的早期执行，正常关窗后再开会落回第一个项目。test_restore_selected_project_and_execution 在 Wayland 修改前失败，修改后通过。[控制台](../../src/yulong/gui/console.py) 以 QSaveFile 私有保存两个逻辑 ID，重开按当前库校验，不恢复计时器。最后正常关闭的窗口决定选择。先读本地，再显式对账，继续派发需开启调度。未改 Qt 框架及数据库协议，见 [ADR 014](../../docs/decisions/014-comparison.md)。导入报错的行列定位仍可改善，当前指南提供本地检查方法。

| 实测 | 首次交付参考 | 本次源码 | 本次安装版 |
| --- | ---: | ---: | ---: |
| Wayland 100 节点 200 边刷新 p95，20 次，ms | 346 | 98 | 94 |
| desktop_live 脚本秒数 | 50.078（安装版） | 43.046 | 42.332 |
| 清理前 SSH / 空闲 SSH | 140 / 0（安装版） | 150 / 0 | 150 / 0 |
| 首段空闲 / 活动 RSS，KiB | 151,500 / 172,196（安装版） | 140,852 / 162,600 | 144,908 / 166,724 |
| worker 最大心跳间隔，ms | 204.1（安装版） | 49.72 | 81.16 |
| 含同步测试动作最大间隔，ms | 630.4（安装版） | 304.62 | 314.84 |

本次 offscreen p95 为 101 ms，三种环境均低于 1 s。两次 desktop_live 分别有 92 次 Qt 事件，包含故障与重启，和第 3 节的纯流程分开。主机、环境和采样时点有差异，历史值仅供参考。

在本机用户数据目录的 yulong-phase03 下，latest-closeout 指向本轮私有证据。运行其中的 preview.sh 可从 cold-gui 打开 demo 独立副本。该库来自安装版实机清理后的 SQLite 备份，样例启动器已限制资源访问。实际连开两次，六页均可浏览，调度关闭，4 节点完成、3 次运行、历史恢复 verified、现有字节 unavailable。可查看 DAG、泳道、迁移血缘和事件。历史资源不用于再次派发。其他机器可在已安装 GUI 的仓库终端运行以下命令创建空白库。

```bash
umask 077
demo_dir="$(mktemp -d)"
yulong --state-dir "$demo_dir" init --json
yulong --state-dir "$demo_dir" gui
```

## 5. C06 完整回归、冷装和实机

[测试协议](../../docs/TEST_PROTOCOL.md)给出归档、安装、导入和命令上下文。[机器矩阵](phase03-closeout.json)列出逐项命令、预期、实际、证据层级和剩余问题。私有 JUnit 按文件名定位，不公开原始日志。

| 验证 | 实测 | 私有证据 |
| --- | --- | --- |
| 源码 unit / integration | 66/66，31.353 s | source-core.xml |
| 源码 offscreen / Wayland | 各 4/4，6.274 / 6.907 s | source-gui-offscreen.xml、source-gui.xml |
| 无 Qt 独立 CLI | 66/66，29.852 s | cold-cli.xml |
| 含 Qt 独立桌面 | 4/4，6.656 s | cold-gui.xml |
| 双机故障 queue_live | 17.479 s，7 Run，丢回执、失联保留、取消 1 次、独立分支完成、退出 19 重试为 0，无重复 | fault |
| 双机 CLI phase03 | 39.218 s，重叠 7.022 s | control |
| 双机桌面 desktop_live | 源码 43.046 s，重叠 7.022 s。新包 42.332 s，重叠 7.009 s | desktop、wheel-desktop |

按 JUnit 类名及用例名比较，原 45 项包含于 62 项，62 项全部保留。新增完成契约、直接容量与幂等、冻结版本与身份、直接并发竞争共 4 项。桌面保留 3 项，新增重启选择 1 项。v1/v2→v3、WAL 备份、外键和回滚、旧命令与 JSON 契约通过。执行 `ruff check --no-cache src tests` 和 `ruff format --check --no-cache src tests` 通过，69 个文件。

使用 git archive 导出受测提交，在仓库外生成 `yulong_infra-0.0.3-py3-none-any.whl`，91,301 B，SHA-256 为 `b8f0922b5e805c1c5dcdc0dc3f43bf41b1712f507a16c9a39a6b09566dba116d`。35 个 Python 文件与提交逐字节一致。两套新 venv 隔离安装，清除 PYTHONPATH，核实导入来自各自 site-packages。无 Qt 版 init JSON schema=1、database_version=3，doctor 和版本查询正常，gui --json 按预期返回 GUI_UNAVAILABLE。安装版两次桌面进程均核对包来源。

## 6. 验收映射与安全

| 复审 | 对应 P3-T | 结果与主要依据 |
| --- | --- | --- |
| P31-T01 | 01、02 | PASS · 旧用例保留与数据库兼容 |
| P31-T02 | 03、04、14、21 | PASS · 契约负例和事实校正 |
| P31-T03 | 05、07、12 | PASS · 本机并发与实机冲突 |
| P31-T04 | 04、06、08、09、14 | PASS · 审批、幂等、注错与依赖 |
| P31-T05 | 10–16、20 | PASS · 故障及双机双审批 |
| P31-T06 | 17–22 | PASS · 真实六页与本机模拟慢连接 |
| P31-T07 | 23 | PASS · 九次独立双机对照 |
| P31-T08 | 01、17、23 | PASS · 两套冷装与安装版双机桌面 |
| P31-T09 | 16、22、23 | PASS · 在线清理及提交扫描 |
| P31-T10 | 产品体验 | NOT_RUN · 无真人无脚本反馈 |
| P31-T11 | 24 | NOT_RUN · 独立产品接力待另行授权 |

所有会话对主机公钥和实例身份分别核验。两机的公钥相同，实例证据不同，重新识别发生变化的资源。13 次会话在线复查 26 个 UUID 目录均不存在，12 次受限临时授权均撤销，已有授权文件未改动。34 个受管 Run 的 68 组进程号与出生标记无活动残留，普通 SSH 对照等待子进程退出。无未释放预留，18 条位置记录均保留 missing。已关闭测试连接，未释放或销毁实例。

逐次核对暂存差异、跟踪文件、相对 origin/phase03 的新增 Git 对象、wheel 和源码归档。受检私有路径、端点、实例信息、认证材料、令牌及敏感文件类型零命中。原始数据库、日志、连接信息和截图仅存本机独占目录。私有 final.scan 和 delivery.json 记录登记后的结果。对照及恢复只证明本次 CPU 与应用层限制。大文件 direct 偏移续传仍以 Phase 02 实机证据为准。

## 7. Git 与下一阶段入口

只读核对远端 main 与 phase03，左右提交数为 0/7，phase03 树为 `2443a5d549d7a17d72f1d5e7f8fdb2de1ed2d00f`。旧分支已推送，尚未合并。远端无 phase03-closeout。本次未推送、创建 PR、合并或改变可见性。若另获授权，先复核远端和敏感信息，再普通推送收束分支，向 main 提交可审查的草稿 PR，明确包含原 7 个提交，合并另行确认。

下一位开发者先读[开发状态](../../docs/DEVELOPMENT_STATE.md)、[ADR 015](../../docs/decisions/015-delivery.md)和机器交接。保留 Project、Task、Experiment、Workflow、Run、Artifact 的逻辑 ID、版本化计划、事件、观测时间、ProjectView 和私有与脱敏交接边界。Phase 04 可基于这些入口评审结构化项目记忆。当前未实现记忆库、LLM 自动摘要、路由或常驻服务。产品侧优先补真人操作反馈，独立 Agent 验收另行授权。
