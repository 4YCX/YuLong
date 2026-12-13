# 验收

默认 pytest 只运行本地单元与集成测试。实机需另行显式启动。每次用独立数据库和远端 UUID 目录，先核实指纹、身份与目录隔离。记录双向拓扑、校验、耗时、空间变化、失败和清理。中转需明确授权。默认 8 MiB 与 64 MiB，无真实训练内容。模拟释放只修改测试库。

记录 T01–T16 的环境、复现步骤、PASS / FAIL / BLOCKED / NOT_RUN，不能用模拟通过代替实机或将历史观测当作在线保证。

## 复现层级

1. 依 README 隔离安装。执行 `ruff check src tests`、`ruff format --check src tests` 和 `pytest -q`。tests/integration 中的远端工作器通过本地 sh 子进程执行，网络入口被替换。真实文件系统验证排他发布、xattr 归属、flock、进程退出码与 SQLite 并发。tests/unit 覆盖 SSH 配置与错误分类。
2. 真实环境使用 [示例](../examples/phase01_demo/README.md)。会话证据在用户传入目录下，包括 fixture.jsonl、observations.json、handoff.json、主数据库、模拟释放快照。simulation 是清理前的历史副本。实机脚本通过受信 alias 进入两台机器，在各自 HOME 下 .local/share/yulong-test 的新 UUID 目录内操作。若使用临时授权，known_hosts 必须含已核对的明文端点 ED25519 条目。已有 authorized_keys 时不会写入。
3. 手工扩展 T10。在同样的会话目录用测试夹具 `fixture(db, session, "a", "generate", "recovery.pt", 64)` 生成源文件。register --hash，transfer plan 后对返回的 UUID 执行 start --limit-kib 4096。另一终端 status --refresh 观察到正字节数后中断本地 start。等待 remote_busy 为 false，检查只存在 partial。reconcile 后 retry，分别用 sha256sum 复核。任何一次中断均须核对剩余文件，禁止删除他人任务。
4. T11 / T14 本地复现用 `pytest -q tests/integration/test_transfer.py`。实机故障注入只在隔离控制进程中将 engine.commit 替换为退出码 73 的进程退出，保持其他流程不变。再启动新 CLI 执行 reconcile 两次。不要对生产任务使用故障注入。
5. 清理时先核对本次创建的文件名、大小、哈希与标记，逐个移除，复查 Location 为 missing，保留事件。对比临时授权摘要后撤销，确认各端会话目录不存在，关闭测试专用 SSH 控制连接。无权或无法确认归属时停止清理并记录。
