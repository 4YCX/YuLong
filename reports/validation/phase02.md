# Phase 02 阶段记录

S0 · 基线 8a18300。main 干净，与 GitHub 一致，仓库当前 public。Python 3.12.3，SQLite 3.45.1，Git 2.43.0，OpenSSH 9.6p1，pytest 8.3.4，ruff 0.9.10。隔离可编辑安装、lint、format 通过，原 29 项 5.65 s 全通过。旧实机证据是历史快照。真实测试需新的身份和范围授权。尚无 Phase 02 恢复结论。
S1 · 31 项测试通过（10.45 s），包含真实 v1 DDL、WAL 备份、注错回滚、重开、immutable 约束、dirty、缺包和拒绝覆盖。两端重新核验身份后，在独立会话目录部署同一批准样例，Git commit、配置摘要一致，指定解释器与 torch 探测成功。
S2 · 34 项通过（19.32 s）。双机各 8 步，注入 A 启动后 ACK 丢失，现有意图重连后两端均 running。关闭发起 CLI 后新进程确认两端均 step 8、exit 0，日志独立、总共 2 Run，目录已清理。
S3 · 本机套件 37 项通过。实机发现集合显示字段重复，修正后复核 verified，再改变成员触发 SOURCE_CHANGED。另测 direct 64 MiB，16 MiB 中断，损坏一字节被 RESUME_PREFIX_MISMATCH 拒绝，恢复字节后续传实际 50331648 B，3325 ms。独立 sha256sum 一致，重复 resume 幂等，临时授权与目录均清理。
S4 · 40 项通过（39.31 s）。实机在传输完成、计划步骤提交前注入进程退出 73，对账与再次审批后仅一个 Transfer，撤销互访并限制控制器仅访问 B，样例恢复 1→2 成功。授权和会话目录已清理。
