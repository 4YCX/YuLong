# 数据契约

schema v1 见 src/yulong/db/__init__.py，SQLite user_version 在 BEGIN IMMEDIATE 中升级。WAL、10 秒忙等待、每连接启用外键。UUID 为身份，UTC ISO 8601 时间，容量为字节，耗时为毫秒。业务写入与事件在同一事务完成。历史对象用状态留存，CLI 不提供级联删除。

- Project → Task → Run，Run 关联 Resource，可追溯来源 Run。Resource → Endpoint 保存私有 SSH 引用。
- Project → Artifact，可选关联 Run。描述为声明，内容摘要按远端观测固定。Location 在同一产物、资源、路径上唯一。
- Transfer 同时绑定 Artifact、来源 Location、目标 Resource 与路径，完成时关联校验后的目标 Location。非终态目标受部分唯一索引保护。
- Event 仅留对象 ID、时间、操作、级别和筛选后的字段。最近探测与散列可在私有数据库查看。
