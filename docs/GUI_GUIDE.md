# YuLong 玉龙 · 桌面控制台指南（0.0.4）

本地 Qt 桌面控制台与 CLI 共用同一私有 SQLite（v4）与领域服务，不建立第二套状态，不在主线程执行 SSH，也不默认在后台自动发起调度。

## 工作区与高级控制台

从 Home 进入普通项目或使用 Resume 恢复已保存的对象。全局区有 Home、Projects、Activity、Resources、AI Services、Settings。项目区有 Overview、Work、Experiments、Knowledge、Assets、Resources。全局资源管理实例，项目资源管理绑定。Ctrl+K 搜索，Ctrl+B 切换侧栏，Ctrl+J 开关底部工具。Settings 可修改这些组合键。

- Work 的任务、会话可独立建立。Open External 仅在明确请求后尝试打开本地程序。命令行交互工具请在 Terminal 中手动启动。会话不会自动读取供应商历史。
- 用 Handoff 选择任务和引用，预览、编辑和复查。保存后到新会话的 Review package 导出。若自行完成交付再确认。登记交接不会替你发送数据。
- 从 Experiments 的 Runs 选中运行，Record finding 写入候选。确认候选只记录审查决定。指标可手填或从小型 JSONL 导入，Compare 展示当前项目的实测点。
- Assets 支持显式目录下的本地文件、Git 对象和 SSH 文件登记。Git 内容按提交固定，有 16 MiB 读取限制。文本预览上限 64 KiB。传输限定已验证的 SSH 位置和远端环境，直传失败可在 Activity 中对账。仅登记索引不会复制实体。
- Work → Workflows、Experiments → Managed runs、Assets → Checkpoints 和项目资源 → Migrate 打开同一高级控制台的对应页面。以下原六页操作说明适用于该窗口。高级窗口独立控制派发，停止派发或关闭该窗口不终止独立远端作业。迁移完成后另行选择默认环境，既有会话保持原绑定。
- Settings 的 Workspace & Data 提供数据库快照，偏好另行导出。快照不包含终端输出、SSH 密钥、外部文件或模型实体。更换状态根请重启并显式指定新目录。

## 升级、恢复和卸载

升级前退出各窗口，保存工作，备份旧库。首次以 0.0.4 打开 v3 库时生成 before-v4 备份。升级失败请保留现场。恢复时在新建的 0700 目录中验证私有快照，不要让旧 WAL 与恢复文件混用。用与备份匹配的版本读库，旧版无法打开 v4。

```bash
umask 077
recovered="$(mktemp -d)"
install -m 600 "$BACKUP" "$recovered/yulong.sqlite3"
printf '%s\n' '{"op":"diagnostics"}' | yulong --state-dir "$recovered" desk --json
yulong --state-dir "$recovered" gui
```

上面的诊断命令适用于 0.0.4。回退到旧程序时选择升级前备份，避免在验证前使用新版命令升级该副本。卸载当前虚拟环境中的程序使用 `python -m pip uninstall yulong-infra`，保留项目数据和备份。

## 1. 安装与启动

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[gui]'
export YULONG_STATE_DIR="$HOME/.local/share/yulong"   # 0700 独立目录
yulong init
yulong gui
```

- 仅需命令行时可省略 `[gui]`（`python -m pip install .`），此时 CLI 完全独立运行；在未安装 GUI 依赖时运行 `yulong gui` 会返回 `GUI_UNAVAILABLE`，无图形会话返回 `DISPLAY_UNAVAILABLE`。
- 启动时只读取本机历史投影，不自动触发 SSH 连接或启动控制器。

## 2. 认证与资源准备

1. **可信终端认证**：首次连接远端服务器前，先在可信终端核对主机指纹并完成密钥/Agent 登录，本程序不自动信任未知指纹、不修改系统 SSH 配置、不在界面持久化密码。
2. **注册与探测**：进入左侧 `04 计算资源`，点击 `注册资源`（推荐输入已核验的 SSH alias，或显式 host/port/user），随后点击 `检查`（`inspect`）固定主机身份，再用 `刷新连接` 检查可达性。
3. **槽位预算**：选中资源后点击 `槽位预算`，配置 `max_managed_slots`（保守默认 1）。槽位仅代表用户授予玉龙的调度预算，未登记的外部进程不计入。勾选顶部 `全局池` 可切换全局资源与当前项目相关资源。
4. **绑定与快照**：使用页面下方 `绑定工作区` 与 `采集快照` 记录已批准的 Git 目录、解释器路径、配置文件及声明包，也可提前在 CLI 完成 `workspace checkout` 与 `experiment add`。

## 3. 创建项目、任务与四节点工作流

1. **项目与任务**：点击顶部 `＋` 新建项目；在 `01 项目概览` 下方用 `新建任务` 创建逻辑任务，选中任务后点击 `导入实验` 加载已准备的实验 JSON（或通过 CLI 注册）。
2. **编辑工作流 DAG**：切到 `02 工作流`：
   - 点击 `新建图` 或 `编辑` 打开修订编辑器，设置名称、最大并发、添加节点（`manual_gate` 人工门控 或 `managed_experiment` 受管实验），选择绑定任务、实验及目标工作区/快照，点击 `分配详情` 可在派发前预检资源、快照与所需输入副本。
   - 添加/删除有向依赖边后保存，即自动生成不可变新版本（`revisions`）。也可直接通过 CLI 导入 JSON：`yulong workflow import --project NAME --spec - --json < workflow.json`。
3. **校验、计划、批准与启动**：
   - 选中版本后依次点击 `校验`、`生成计划`，再点击 `预览并批准` 核对摘要、目标资源、命令与并发预算并确认批准。
   - 点击 `启动` 将执行计划激活，随后点击顶部 `开启调度`（每 2.5 s 推进一轮受控 `controller tick`；点击 `停止轮询` 可暂停窗口轮询）。遇到人工门控节点（如 `PREPARE`）时，在节点表选中该节点点击 `通过门控` 并填写简短依据。
   - 当前版本工作流节点完成契约支持 `manual_approval`（人工门控）与 `experiment_target`（受管实验达标）；`segment_target` 暂缓实现，尚未启用。

## 4. 并行观测、暂停、断联与失败处理

- **分服务器泳道**：切到 `03 运行记录` 可按资源分组查看并行运行、真实 `step / target`（无目标或断联时显示 `未知` 或 `上次 step / target`）、`managed` / `恢复` / `manual 声明` 来源以及最近观测时间。
- **日志与操作**：选中 Run 后可点 `观测`、`日志尾部`（按需尾读最多 32 KiB / 200 行，控制字符仅作文本渲染）、或对受管进程点击 `取消运行`（遵循所有权检查）。
- **暂停与重启**：在 `02 工作流` 点击 `暂停新派发` 只会停止提交新节点，已在远端运行的进程继续独立执行；关闭窗口时也会停止本窗口轮询并等待当前子进程操作返回。重新打开 `yulong gui` 后点击 `对账` 即可恢复最新观测。
- **失败与重试**：上游非零退出或无进度退出会阻塞对应下游，无关分支可继续推进。确认旧进程已终止后，选中节点点击 `重试`（生成新 `attempt`，保留失败历史）。

## 5. 节点内跨服务器迁移与双审批恢复

当分段实验（如 30/100）完成封存但未达全程目标时，节点进入 `needs_recovery`，下游门控仍保持等待：

1. 进入 `05 产物与恢复`，选中已封存的 checkpoint，点击 `规划迁移` 选择目标工作区与传输模式（直传需提供已授权的 `peer_config`；或显式选择经本地网络的中转 `relay`）。计划阶段只读远端。
2. 点击 `批准复制 / 重试` 执行第一次审批，将副本复制到目标机器；若中途中断可点 `迁移对账` 或 `直传续传`（仅 `direct` 模式支持）。
3. 原训练源不可访问或禁访后，若有已验副本，可在选中产物后点击 `验证副本` 在目标端复核完整性。
4. 点击 `批准恢复` 执行第二次审批，随后在顶部点击 `开启调度`（对账只观测，不能启动未发出的恢复），控制器会在目标槽位可用时启动新 Run 续跑并保留原逻辑任务与父 Run 血缘。

## 6. 外部任务、交接导出与卸载

- **外部手工任务**：在 `01 项目概览` 点击 `登记外部运行` 记录非玉龙启动的外部活动（界面明确标注为 `manual 声明`），可在 `03 运行记录` 点击 `更新声明` 更新其进度声明。
- **交接与报告**：在 `01 项目概览` 点击 `私有报告` 导出完整本地投影；在 `06 活动时间线` 可按关键字/ID 筛选事件、翻页加载 `更早` 历史、双击跳转到对应对象，并使用 `任务交接` 或 `执行交接` 预览并导出已脱敏的交接 JSON（外发前仍须人工复核自由文本）。
- **卸载与清理**：退出并确认无残留后台操作后，执行 `python -m pip uninstall yulong-infra`（连同可选 `PySide6-Essentials`）即可移除软件包。本地状态目录 `$YULONG_STATE_DIR` 默认保留历史记录，不自动删除远端文件。

## 7. GUI 与高级 CLI 覆盖边界

- **GUI 已覆盖主流程**：项目/任务创建、实验 JSON 导入、工作区绑定与快照采集、资源注册/探测/槽位/释放、DAG 建图/编辑/校验/计划/审批/启停/暂停/继续/对账/门控/重试/取消、运行泳道与日志尾部、产物登记/验证/迁移规划/双审批恢复、外部任务声明、时间线与报告/交接导出。
- **仍需在可信终端或高级 CLI 处理的操作**：首次 SSH 主机指纹核对与密钥/Agent 解锁、`workspace checkout` 克隆初始化、手写复杂实验 JSON 与 `state-hashes-v1` 契约文件准备、临时 `peer_config` 互访密钥部署与撤销，以及 `transfer` 的底层故障排查/强制取消参数。

## 8. 收束版操作提示

试用时在仓库目录单独创建样例状态库。以下命令不访问默认项目库，初始列表为空。

```bash
. .venv/bin/activate
umask 077
demo_dir="$(mktemp -d)"
yulong --state-dir "$demo_dir" init --json
yulong --state-dir "$demo_dir" gui
```

正常关闭时只把当前项目 ID 和执行 ID 写到该库同级文件 desktop-selection.json。下次用同一个目录启动会恢复选择，不自动继续调度。先核对执行名称、版本和上次观测，再选择“对账”。已有运行可以继续观测，新派发需要“开启调度”。处于 paused 时先“继续”。若已批准恢复，只点“对账”不会创建 Run。

外部运行的槽位由用户声明。直接启动受管 Run 也检查同一库的预算。容量不足时先检查“计算资源”的使用量和预留数，确认旧运行终态后再试。不要因连接暂时中断而假定槽位已释放。

最小实验 JSON 见下。替换为目标工作区真实快照 ID，入口脚本须已纳入该版本的 Git。用于恢复的实验还需完整契约，参见 examples/phase02_demo 和 tests/e2e/phase02.py 中的 experiment_spec。当前导入器只支持准备好的 JSON，解析报错时可先用 python -m json.tool 在本机检查行列。
```json
{"schema_version":1,"name":"baseline","snapshot":"SNAPSHOT_ID","argv":["python","train.py","--steps","100"],"target_steps":100,"progress":"jsonl"}
```
