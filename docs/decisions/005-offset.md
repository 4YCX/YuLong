# ADR 005 · 续传与训练证据

**Context**　旧流式后端的接收进程在控制连接中断后可能继续，partial 的长度不能证明前缀正确。
**Options**　rsync 需要重新定义受限命令和续传证据。沿用受限 SSH 流可显式计数。基线 spike 已证明 xattr、flock、link 与目录 fsync 可用。
**Decision**　direct 延用 Transfer UUID、partial 所属 UUID，另计尝试数。先取锁检查身份和长度，再在两端分别计算前缀，接收方重新持锁复核后才追加。源端显式 seek 并计数写入 SSH 的有效数据。最终仍核验全量。relay 只支持 retry。按归属试建能力探针只在执行时运行。
**Consequences**　校验需要额外磁盘读取；传输量不含 SSH 协议头。哈希通过与训练脚本证明加载分别记账。
**Evidence**　见 P2-T09 至 P2-T11。
**Status**　S3 实施前选定。
