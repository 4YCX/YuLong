# Phase 01 验证记录

S3 实测 T07。A 的独立目录生成 8388608 字节随机普通文件。artifact register --kind checkpoint --hash 成功，返回 verified。SHA-256 为 `420624ab5a5c02efa599a352cc35f27119558210f93c97c5e1d08c96bc3d36da`。仅传回 JSON 元数据。

S4 实机。8 MiB auto 选择 direct，两处独立 sha256sum 与 T07 一致，start 墙钟 1245 ms，内部 1207 ms。隔离状态目录从 153699 到 310799 字节（含 WAL 与审计）。同一 ID 两处 Location。另测显式 relay，墙钟 1761 ms，内部 1712 ms，176098 到 345557 字节，散列一致。

64 MiB direct 限速 4096 KiB/s。在观测到 2883584 字节时发 SIGINT，控制器退出 1 并记录 TRANSFER_INTERRUPTED。远端随后继续写到 67108864 字节，锁释放，正式目标仍不存在。reconcile 标记 interrupted，retry 从零复制耗时 2971 ms，两端 SHA-256 为 `6f09395bd9cc74163ffdb7eddbe7ac198c1441cf103d69eaf459125ad8d5e246`。未实现偏移续传。

目标冲突与同大小替换源分别报 TARGET_CONFLICT、SOURCE_CHANGED，未覆盖。另用 8 MiB relay 在发布后、事务前注入退出码 73，重启时 verifying，reconcile 116 ms 校验后登记为 completed，再次执行保持幂等。两端一次性授权、读写配置、密钥与受限接收器撤销后均核验不存在。
