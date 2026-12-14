# V0.1 · S0 工程映射

设计文件由用户提供。原件只在本机归档。按 UIUX Markdown 裁决尺寸和行为差异。以下为 S0 差距与断言索引，分项证据见最终覆盖表。

- YuLong_UIUX_V0.1.md · 60209e43191743afb0650e81bbe706458fcbff97232ee5375ea3ae95461ac416
- YuLong_Desktop_Prototype_V0.1.html · 6a311b511768526d884df5ab9e130ce2140cde99e556b441b3ecc7bdb5a6ffc9
- YuLong_Phase04_Development_Spec.md · abc3c4279354611766ab185a60bbbb2258bfc483af4f371ed94af1979e2c2939

| ID | 页面与动作 | 复用模块 | 阶段 | 断言 |
|---|---|---|---|---|
| SH01 | shell · 顶栏 48 | gui/console | S1/S6 | 全局搜索、通知、面板开关 / 窗口控制遵循系统平台 / 拖动区不覆盖交互控件 |
| SH02 | shell · 左侧导航 224，最小 176，可收起至 52 | gui/console | S1/S6 | Global/Project 导航 / 固定项目/最近项目 / 右键或更多菜单 / 不依赖 hover 才可操作 |
| SH03 | shell · 主工作区剩余宽度 | gui/console | S1/S6 | 面包屑、页面标题、主操作、页面独立滚动 / 列表和详情适配 |
| SH04 | shell · 右侧 Inspector 320，可调 260–480，默认关闭 | gui/console | S1/S6 | 单击列表选中对象打开/更新 / 可固定、关闭、打开完整详情 / 跨项目不显示错误上下文 |
| SH05 | shell · 底部 Utility 240 高，可调 140–窗口可用高度 60%，默认关闭 | gui/console | S1/S6 | Terminal、Logs、Output、Sessions / 支持多会话、明确归属与重连 |
| SH06 | shell · 状态栏 26 | gui/console | S1/S6 | Core 在线/异常/启动中、资源在线摘要、运行数、项目上下文、最后同步 / 点击跳详情 |
| H01 | home · Quick Actions | reporting/projection | S1/S2/S3/S4 | New Project 创建/导入 / Connect Server 打开连接流程 / New Task 先选择项目 / 全局命令面板可调用同类操作 |
| H02 | home · Continue Working | reporting/projection | S1/S2/S3/S4 | 项目名、当前目标、上次活动、时间、活跃任务、资源摘要、Resume Target / 卡片进项目，Resume 恢复具体现场 / All projects → Projects |
| H03 | home · Needs Attention | reporting/projection | S1/S2/S3/S4 | 未解决且需用户行动的事件：断连、任务异常、授权、额度、资产不可访问、结果待审、未同步 / 详情、处理、稍后提醒 / 处理状态不等于原始事件已消失 |
| H04 | home · Running Now | reporting/projection | S1/S2/S3/S4 | Agent / Compute / Infrastructure 独立实体 / 显示项目、服务/主机、真实状态、可用进度或运行时间 / 点开详情，View activity → Activity |
| H05 | home · Infrastructure Summary | reporting/projection | S1/S2/S3/S4 | Servers 在线/已注册、AI Services 就绪/已配置、GPU 使用中/在线 / 点击跳资源或服务页面 / 不可知项显示 Unknown |
| GP01 | projects · 项目筛选与视图 | db | S2 | 名称/标签/目标搜索 / 活动/归档过滤 / 默认最近活动 / 卡片/表格记忆偏好 |
| GP02 | projects · Project List | db | S2 | 项目名、类型/标签、目标、最近活动、运行数、资源状态 / 选择详情，双击打开 / 卡片同字段不重复存储 |
| GP03 | projects · Create Project | db | S2 | 名称必填 / 描述、类型（General/AI Research/Software/Custom）、本地根目录可选 / 可新建目录或使用现有目录 / 不要求绑定远端或 Git |
| GP04 | projects · Import Project | db | S2 | 选择现有本地目录、Git 仓库链接或已登记远端目录 / 预览识别内容及冲突 / 导入只建立项目索引，显式选择 clone/传输时才复制 |
| GP05 | projects · Lifecycle & Inspector | db | S2 | 重命名、固定、归档、恢复、导出元数据、解除登记 / 有运行时显示影响 / 归档默认不停止运行，活动仍可见 |
| GA01 | activity · 类型与筛选 | reporting/projection | S3 | 运行实体和事件历史分视图 / 按项目、主机、服务、状态、时间过滤，默认当前活跃 |
| GA02 | activity · Execution Table | reporting/projection | S3 | 稳定 ID、类型、任务/实验、执行者、状态、观测时间、运行时间、真实进度 / 未关联标记 Unassigned |
| GA03 | activity · Execution Detail | reporting/projection | S3 | 原始 ID/PID/作业 ID（若可获得）、启动方式、日志、时间线、来源、退出码 / 跳转所属项目 / 外部导入可手动关联 |
| GA04 | activity · Actions | reporting/projection | S3 | 查看日志、连接会话、重试、取消/停止（只在 adapter 支持且有权限时） / 停止前展示作用域、远端身份和潜在影响 / 无权限给原因 |
| GA05 | activity · Event Timeline / Inbox | reporting/projection | S3 | 事件级别、发生时间、观测时间、来源、原始证据 / 未解决事件可进入 Attention / 确认、忽略或稍后处理不篡改历史 |
| GR01 | resources · Resource inventory | resources | S3 | 主机 alias、类型、本地/远程、实例身份、连接状态、生命周期、最后观测、关联项目 / 可按当前/历史筛选 |
| GR02 | resources · Connection Wizard | resources | S3 | 从 SSH config 选择或新增配置 / 选择认证方式引用，核验 host key，测试连接，探测环境 / 预览并登记 / 凭据不进入项目记忆 |
| GR03 | resources · Resource Detail | resources | S3 | Summary、Hardware、Environment、Processes、Projects、History / GPU 列表（型号/显存/利用率/温度，来源时间）、CPU/RAM/Disk / 无 GPU 主机正常展示 |
| GR04 | resources · Network / Tunnels | resources | S3 | SSH profile、代理与反向隧道状态、端口绑定、用途、启动/停止/日志 / 变更显示影响 / 默认不修改系统全局代理配置 |
| GR05 | resources · Storage Registry | resources | S3 | 本地路径、已授权远端路径或外部存储端点 / 能力（读/写/传输）、状态、凭据引用、可用容量如可测 / 可测试和解除关联 |
| GR06 | resources · History / Lifecycle | resources | S3 | 已释放/不可达/解除登记的实例历史 / 保留项目/实验/资产引用，明确实例与当前 alias 关系 / 释放操作不是普通断开 |
| GS01 | ai-services · Service Registry | - | S4 | 提供者、用户账户/配置别名、adapter、认证状态、健康、可选执行位置 / 卡片不虚构额度 |
| GS02 | ai-services · Add Service | - | S4 | 选已实现 adapter 或通用外部工具 / 检测本地 CLI/应用 / 引导官方认证 / 选择凭据引用 / 能力测试 / 用户可只添加外部入口 |
| GS03 | ai-services · Capability Matrix | - | S4 | launch、sendPrompt、stream、resume、readHistory、cancel、toolApproval、usage、remote 等逐项 supported/unsupported/unknown / 来源及最后检测 |
| GS04 | ai-services · Authentication & Usage | - | S4 | 官方授权状态、过期提示、重新认证 / 额度只展示官方可获得数据或用户手工记录并标注来源 / 不读取未授权凭据、不绕过额度 |
| GS05 | ai-services · Environment Binding | - | S4 | 本地/指定远端可执行路径、版本、网络配置引用 / 每个环境独立测试 / 展示会话是否可接入/可恢复 |
| GS06 | ai-services · Diagnostics | - | S4 | 测试连接、查看脱敏日志、解除服务配置 / 已有会话历史仍保留引用，活动执行不被悄悄终止 |
| GT01 | settings · General / Appearance | - | S6 | 语言、系统/亮/暗主题、字号、界面密度、快捷键、启动进入 Home 或恢复上次页面 |
| GT02 | settings · Workspace & Data | - | S6 | 元数据根目录、存储用量、备份/导出/导入、保留策略 / 明确不默认备份远端实体和密钥 |
| GT03 | settings · Permissions | - | S6 | 文件、主机、网络、Agent 启动及写入授权 / 查看来源、范围、到期时间、撤销 / 敏感操作默认最小权限 |
| GT04 | settings · Background Services | - | S6 | Core 自启动、关闭窗口行为、轮询频率、重连策略、通知 / 显示当前真实能力和影响 |
| GT05 | settings · Network / Integrations | - | S6 | 代理 profile、SSH 配置来源、外部工具路径、默认打开方式 / 连接配置按用途应用 |
| GT06 | settings · Diagnostics | - | S6 | Core 版本、适配器版本、日志、健康检查、导出脱敏诊断包、恢复布局 / 不输出密钥/完整敏感 prompt |
| PO01 | overview · Objective & Stage | reporting/projection | S2/S3 | 项目描述、当前目标、阶段、验收标准、更新时间 / 编辑保存版本 / 不强制研究项目字段 |
| PO02 | overview · Resume & Next Steps | reporting/projection | S2/S3 | 最近有效工作现场、用户标记的下一步和待分配任务 / 继续进入原对象，目标不可用则提供交接或恢复选项，不自动换 Agent |
| PO03 | overview · Project Attention | reporting/projection | S2/S3 | 与项目关联的未解决事项 / 同全局 Attention ID，处理状态跨页同步 |
| PO04 | overview · Active Work & Runs | reporting/projection | S2/S3 | 项目当前任务、会话与独立执行的摘要，点进 Work/Experiments / 无可靠百分比时显示运行时间 |
| PO05 | overview · Resource Readiness | reporting/projection | S2/S3 | 项目已关联主机、环境、AI 服务、阻塞状态 / 跳项目 Resources 或全局服务详情 |
| PO06 | overview · Recent Findings & Assets | reporting/projection | S2/S3 | 最新确认/候选知识与产物、证据来源、资产可访问性 / 跳 Knowledge/Assets |
| PO07 | overview · Project Activity | reporting/projection | S2/S3 | 项目事件时间线、更新来源与时间 / 跳 Global Activity 已筛选状态 |
| PW01 | work · Task List / Board | orchestration | S2/S4 | 任务名、阶段、优先级（可空）、负责人、活动执行、阻塞、最后更新 / 默认列表，Board 是同数据投影 / 拖动状态按状态转换规则 |
| PW02 | work · Task Composer | orchestration | S2/S4 | 目标必填、描述、验收条件、关联知识/资产可选 / 执行方式 Manual / Agent / External / 先创建草稿，再根据用户选择启动 |
| PW03 | work · Execution Configuration | orchestration | S2/S4 | 选择已有 AI Service 或手工，选择本地/已关联远端环境和交互方式，能力校验 / 预览上下文与授权 / 选择「仅创建」或「启动」 |
| PW04 | work · Task Detail | orchestration | S2/S4 | Overview、Sessions、Executions、Results、History / 记录计划、变更、真实产物、用户审批 / 独立运行状态不由任务状态覆盖 |
| PW05 | work · Session Registry | orchestration | S2/S4 | 标题、Agent、项目、可选 taskId、环境、native session ID（可空）、来源、最后活动、可用动作 / 可创建独立会话、关联现有任务、打开原生或内置会话 |
| PW06 | work · Session View | orchestration | S2/S4 | 按 adapter 能力显示历史、输入、事件、工具请求、输出 / L0 可仅显示外部链接与记录 / 不支持发送时不伪造可用输入框 |
| PW07 | work · Review & Handoff | orchestration | S2/S4 | 查看成果/证据、标记待审、通过、退回 / 预览交接包并创建新 Session/Execution，原会话保留历史 |
| PE01 | experiments · Experiment Registry | experiments | S3/S5 | 名称、研究目的/假设、标签、基线关系、配置模板、Run 数 / 新建/归档，不停止运行 |
| PE02 | experiments · Run Registry | experiments | S3/S5 | Run ID、关联实验、版本/dirty snapshot ref、环境与数据集版本、启动时间、运行状态、指标摘要、来源 / 可登记外部 run |
| PE03 | experiments · Run Overview | experiments | S3/S5 | 真实进度/elapsed、执行身份、参数、资源、退出状态、配置/日志/资产链接 / 重跑必须预览目标环境及命令 |
| PE04 | experiments · Metrics | experiments | S3/S5 | 选择指标、step/epoch/time 横轴、过滤和平滑（显示原始值切换） / 显示采集时间与来源 / 无指标显示未接入而非虚构曲线 |
| PE05 | experiments · Compare | experiments | S3/S5 | 选择多个 Run、统一指标口径、配置差异和结果表 / 缺失值保持空白，指标单位/数据 split 不兼容给提示 |
| PE06 | experiments · Logs & Artifacts | experiments | S3/S5 | 日志尾部/历史、过滤、下载用户选择的轻量内容 / checkpoint、报告、可视化引用 Assets / 大型实体按需访问 |
| PE07 | experiments · Rerun / Resume | experiments | S3/S5 | 选择旧配置或 checkpoint，检查身份、路径、依赖及可用性 / Resume 是新的 Run 并有 parentRunId/resumeAssetId / 取消仅针对可控运行 |
| PK01 | knowledge · Collections & Search | - | S2/S4 | 全部/Inbox、目标、假设、结论、决策、失败、参考、交接 / 支持自定义标签/类型 / 全文搜索已索引文本 |
| PK02 | knowledge · Knowledge List | - | S2/S4 | 标题、类型、状态、来源、更新时间、关联任务/实验 / 可筛 Draft/Candidate/Confirmed/Superseded |
| PK03 | knowledge · Markdown Editor / Reader | - | S2/S4 | 编辑、预览、保存、版本历史 / 可链接任务/运行/资产 / 未保存草稿保护 |
| PK04 | knowledge · Evidence & Provenance | - | S2/S4 | 来源对象 ID、路径/版本、原始内容位置、作者/Agent、时间 / 缺失证据明确提示 / 点击返回来源 |
| PK05 | knowledge · Memory Inbox | - | S2/S4 | Agent 建议总结、用户导入内容 / 对比已有知识、确认、修改、拒绝 / 未经确认不写成事实 |
| PK06 | knowledge · Context Selection | - | S2/S4 | 为任务/交接勾选知识范围，显示来源与预计体积（估计标注） / 可移除敏感条目 / 生成可审查包 |
| PA01 | assets · Asset Registry | artifacts | S3/S5 | 名称、类型、资产 ID、描述、版本、大小/校验和（如可得）、来源、可访问性、位置数 / 分类筛选 |
| PA02 | assets · Register Asset | artifacts | S3/S5 | 本地/远端路径/Git ref/授权存储 URI / 绑定 resource instance，选择类型和来源 / 检测信息但不默认复制 |
| PA03 | assets · Locations | artifacts | S3/S5 | 同一资产多个副本，分别记录 URI、resourceId/instanceId、状态、检查时间、hash/大小 / 检查可达性，标记旧位置 |
| PA04 | assets · File Explorer / Preview | artifacts | S3/S5 | 轻量目录和文件查看、按需读取、Markdown/文本/图像预览（大小限制） / 代码可打开外部 IDE / 大文件默认只展示元数据 |
| PA05 | assets · Transfer Wizard | artifacts | S3/S5 | 选源副本、目标端点、容量和权限、冲突策略、传输路径、估计大小 / 预览并确认 / 进度来自真实传输，校验后登记新副本 |
| PA06 | assets · Provenance / Actions | artifacts | S3/S5 | 关联 Run、代码版本、配置、知识 / 复制路径、打开、重新核验、解除登记 / 删除实体另行显式确认，默认不提供批量远端删除 |
| PR01 | environments · Attached Resources | workspace/bindings | S3/S4/S5 | 引用全局 resourceId，项目角色、工作目录、可用性、默认/历史状态 / 可从全局资源选择，新增资源走全局 wizard |
| PR02 | environments · Environment Profile | workspace/bindings | S3/S4/S5 | OS/架构、解释器、虚拟环境、CUDA/驱动、依赖描述、启动命令、代码/数据位置 / 已探测字段与手填字段区分 |
| PR03 | environments · Readiness Checks | workspace/bindings | S3/S4/S5 | SSH、权限、工作目录、依赖、数据、checkpoint、Agent 可用性 / 针对拟运行任务检查，不把未检查当 ready |
| PR04 | environments · AI Bindings | workspace/bindings | S3/S4/S5 | 项目偏好的 AI 服务与执行方式 / 默认仅建议，不强制自动选择 / 显示对应环境的 adapter 能力 |
| PR05 | environments · Resource History | workspace/bindings | S3/S4/S5 | 过去实例、时间、运行与产物、迁移记录 / 已释放资源保留引用，解除关联不删除远端目录 |
| PR06 | environments · Migration Wizard | workspace/bindings | S3/S4/S5 | 选择目标、迁移清单与冲突策略、预检、执行、校验、切换项目默认环境 / 不自动释放旧主机 |
| SS01 | shared · Command Palette / Search | gui/operations | S1–S6 | 顶栏入口 / 命令/项目/任务/知识/资产分类 / 显示归属及动作 / 键盘上下选择、Enter 跳转或确认动作 |
| SS02 | shared · Notifications / Attention | gui/operations | S1–S6 | 顶栏铃铛 / Unread / All / Attention / 事件详情、来源、已读、处理、稍后 / 全局与项目视图同步 |
| SS03 | shared · Context Inspector | gui/operations | S1–S6 | 右侧详情 / 对象摘要、关系、来源、时间、动作 / Open full detail、pin、close |
| SS04 | shared · Terminal | gui/operations | S1–S6 | 底部多标签 PTY / 标签名「project · host · workdir」 / 新建明确本地或远端 / 复制、搜索、断线提示、关闭 / 可弹到主区 |
| SS05 | shared · Logs / Output | gui/operations | S1–S6 | 底部多来源标签 / 目标运行/时间/级别、暂停自动滚动、搜索、复制/按需导出、断点续读（支持时） |
| SS06 | shared · Agent Session | gui/operations | S1–S6 | 可停靠或完整主区 / 标题显示服务、项目、任务、执行位置、连接状态 / 渲染真实消息/工具请求 / 输入和操作按 adapter capability |
| SS07 | shared · File Explorer | gui/operations | S1–S6 | 项目或资源根目录 / 树、路径、刷新、预览、Open in IDE/Terminal / 显示远端身份 |
| SS08 | shared · Git Diff | gui/operations | S1–S6 | 仅项目存在 Git 且授权时显示 / 工作区、提交、文件 diff、版本来源 / 打开外部 IDE |
| SS09 | shared · Markdown Editor | gui/operations | S1–S6 | Knowledge/Reports 复用 / 编辑/预览、明确保存、草稿、链接及版本 |
| SS10 | shared · Permission Review | gui/operations | S1–S6 | 显示请求来源、命令/读写范围、目标主机、风险、有效期 / 允许一次/授权范围内持续/拒绝（取决于 adapter） |
| SS11 | shared · Handoff / Migration Wizard | gui/operations | S1–S6 | 多步计划、资源预检、内容预览、用户确认、实际进度、结果及失败详情 |

## 旧入口保留清单

从项目 Work 打开高级工作流窗口，按原项目 ID 选择。保留原六页及全部 CLI 处理器。以下为接手时的页面方法，含读取与内部动作。

- console · __init__, act, alias, approve, build, call, changed, choose_node, closeEvent, control_text, draw, edit_graph, enable, gate, last_selection, node_action, node_detail, note, page, plan, projects, reload, remember_selection, render, section, stop, tick, to_node, to_resource, transition, validate, watch
- operations · activity, add_artifact, artifact_detail, artifacts_view, bind, cancel_run, capacity, edit_manual, edit_task, history, import_exp, jump, locations, logs, manual, migrate, migration_action, new_project, new_task, observe, older, other_pages, pool_box, register, release, resource_action, resource_detail, run_detail, show_events, show_runs, snapshot, snapshots, source_node, split, stage_detail, task_export, task_runs, to_artifact, transfer, verify
- graph · __init__, add_edge, details, draw, edit, experiments, mousePressEvent, preselect, remove_edge, remove_node, save, save_node, sync
