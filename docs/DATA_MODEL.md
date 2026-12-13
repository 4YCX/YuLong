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
