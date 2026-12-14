# 数据契约

schema v1 见 src/yulong/db/__init__.py，SQLite user_version 在 BEGIN IMMEDIATE 中升级。WAL、10 秒忙等待、每连接启用外键。UUID 为身份，UTC ISO 8601 时间，容量为字节，耗时为毫秒。业务写入与事件在同一事务完成。历史对象用状态留存，CLI 不提供级联删除。

- Project → Task → Run，Run 关联 Resource，可追溯来源 Run。Resource → Endpoint 保存私有 SSH 引用。
- Project → Artifact，可选关联 Run。描述为声明，内容摘要按远端观测固定。Location 在同一产物、资源、路径上唯一。
- Transfer 同时绑定 Artifact、来源 Location、目标 Resource 与路径，完成时关联校验后的目标 Location。非终态目标受部分唯一索引保护。
- Event 仅留对象 ID、时间、操作、级别和筛选后的字段。最近探测与散列可在私有数据库查看。

## user_version 2

在原表上增量升级，DDL 与事务内备份在 src/yulong/db/v2.py。init 的 schema=1 保持旧输出，数据库版本看 database_version 和 PRAGMA user_version。升级在取得写锁后先做含 WAL 的 SQLite 备份，再迁移、核验 FK 并设置版本。旧版遇到 v2 拒绝。回退前按 ADR 003 验证备份，保留原库供后续核对。

- binding 按 project、可空 resource 和绝对根路径唯一。snapshot 指向 environment，记录 Git 提交、dirty、显式配置哈希和来源证据。不可变记录变更时新建。
- experiment 属于 task，绑定源快照。spec_digest 去重，同名变更增加 revision。dependency 引用同项目 artifact。run.kind 旧记录默认为 manual。managed 的 request_id、migration_id 各自唯一，恢复关联父 Run 并使用目标 snapshot。
- checkpoint 按 run、step 唯一。member 保存 Artifact、角色及加载入口。byte_integrity 的读取结果按每个成员最新位置计算，resume_validation 表示协议证明的历史验证结果。成功后清理仍保留原证据。
- migration 固定快照、来源、依赖、风险与计划摘要。stage 按 ordinal 顺序执行。transfer.stage_id 唯一，按同一 Transfer 记录实测发送量和最近验证的偏移。无法可靠计量的字段保留 null。

## user_version 3

在写锁（`BEGIN IMMEDIATE`）内做含 WAL 的 `before-v3-*.sqlite3` 备份并校验后增量升级，见 [src/yulong/db/v3.py](../src/yulong/db/v3.py) 与 ADR 009。

- resource 新增 `max_managed_slots`（默认 1，范围 1–64）；run 新增 `declared_slots`（默认 0），不覆盖既有 `task.status` 手工语义。
- `workflow` 在项目内按名称唯一；`revision` 保存不可变 DAG 规格与摘要；`node` 和 `edge` 通过 `(revision_id, id/key)` 复合外键约束版本一致性与无自环。
- `flow` 记录批准计划、摘要、幂等 `request_id` 与整体状态；`item` 对应节点执行实例与阻塞/观测；`attempt` 通过部分唯一索引限制单节点同时至多一个活动尝试并关联 `run_id` 或 `migration_id`；`reservation` 通过 `released_at IS NULL` 部分索引加速查找有效占用。跨项目容量在 BEGIN IMMEDIATE 事务内按槽位求和检查。
- `approval` 记录计划批准、人工门控与工作流迁移双审批；`controller` 记录当前执行控制器属主、代数（generation）与心跳；`guard_*` 触发器保护不可变计划与标识外键不被改写或删除。

## SQLite v4

原项目、任务、运行、版本、检查点与位置标识保持不变。record 以项目和对象 UUID 索引当前状态，record_revision 保存不可变快照及父修订。旧 task.status 继续服务工作流，产品任务审查状态独立。全局资源、存储和服务不属于单一项目。session 可独立存在，execution 可先无归属后显式绑定。package 按会话保留预览、范围和摘要，Prepared 与用户确认的 Delivered 有独立修订。

receipt 记录请求摘要和结果。外部副作用先持久化 intent，只有 intent 而无最终结果的请求需要核对现场。reminder 与 reminder_event 追踪重复事件和阅读状态。draft 存储编辑器草稿，metric 按项目和运行查询，带单位、拆分、来源与观测时间。

从 v3 升级前触发 SQLite 一致备份并验证完整性和外键。旧版会拒绝 v4。恢复步骤见 GUI_GUIDE，升级失败不得直接改 user_version。
