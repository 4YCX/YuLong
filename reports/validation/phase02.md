# Phase 02 阶段记录

S0 · 基线 8a18300。main 干净，与 GitHub 一致，仓库当前 public。Python 3.12.3，SQLite 3.45.1，Git 2.43.0，OpenSSH 9.6p1，pytest 8.3.4，ruff 0.9.10。隔离可编辑安装、lint、format 通过，原 29 项 5.65 s 全通过。旧实机证据是历史快照。真实测试需新的身份和范围授权。尚无 Phase 02 恢复结论。
S1 · 31 项测试通过（10.45 s），包含真实 v1 DDL、WAL 备份、注错回滚、重开、immutable 约束、dirty、缺包和拒绝覆盖。两端重新核验身份后，在独立会话目录部署同一批准样例，Git commit、配置摘要一致，指定解释器与 torch 探测成功。
S2 · 34 项通过（19.32 s）。双机各 8 步，注入 A 启动后 ACK 丢失，现有意图重连后两端均 running。关闭发起 CLI 后新进程确认两端均 step 8、exit 0，日志独立、总共 2 Run，目录已清理。
