# ADR 003 · 保留原有身份并升级工作空间

**Context**　审阅与实际 HEAD 均为 8a18300，S6 为 1e73e6a。原数据库 user_version=1，九张表，Run.status 的 CHECK 不含 starting/cancelled。原 init 的 schema=1 被已有接口测试使用。没有实验或持久目录约束。旧版只支持 retry，手工进度无法证明远端执行。

**Options**　重建 Run 主表会影响外键。新建第二套实体会割裂历史。选择增量表与原表扩展。

**Decision**　事务内迁移到 user_version=2，init 保持原输出契约 schema=1，另返回 database_version。保留所有旧 ID、事件、Task/Run 和 Transfer，Run 增加 manual 默认与 managed 引用，独立字段表示执行和观测状态。每次迁移前通过独立读连接进行 SQLite backup，写锁覆盖版本判断和升级。按绑定保存不可变 Git、配置和环境摘要；实验、checkpoint、迁移步骤复用旧实体。默认用已经显式准备并可独立校验的干净 Git 工作树，缺失时拒绝，不覆盖目标。受信代码与受信远端 UID 是前提。

**Consequences**　旧程序拒绝新库。恢复时先停止所有写入，在新建的私有 state-dir 中将升级前备份复制为 yulong.sqlite3，执行 PRAGMA integrity_check、foreign_key_check 和 user_version 后以旧版打开。不可用旧 WAL 覆盖备份。保留新库以便对账新增事件。升级不负责远端字节备份。

**Evidence**　P2-T01 基线测试通过，后续见 phase02 验收矩阵。

**Status**　S0 设计采纳。
