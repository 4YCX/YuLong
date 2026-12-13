# 验收

默认 pytest 只运行本地单元与集成测试。实机需另行显式启动。每次用独立数据库和远端 UUID 目录，先核实指纹、身份与目录隔离。记录双向拓扑、校验、耗时、空间变化、失败和清理。中转需明确授权。默认 8 MiB 与 64 MiB，无真实训练内容。模拟释放只修改测试库。

记录 T01–T16 的环境、复现步骤、PASS / FAIL / BLOCKED / NOT_RUN，不能用模拟通过代替实机或将历史观测当作在线保证。

## 复现层级

1. 依 README 隔离安装。执行 `ruff check src tests`、`ruff format --check src tests` 和 `pytest -q`。tests/integration 中的远端工作器通过本地 sh 子进程执行，网络入口被替换。真实文件系统验证排他发布、xattr 归属、flock、进程退出码与 SQLite 并发。tests/unit 覆盖 SSH 配置与错误分类。
2. 真实环境使用 [示例](../examples/phase01_demo/README.md)。会话证据在用户传入目录下，包括 fixture.jsonl、observations.json、handoff.json、主数据库、模拟释放快照。simulation 是清理前的历史副本。实机脚本通过受信 alias 进入两台机器，在各自 HOME 下 .local/share/yulong-test 的新 UUID 目录内操作。若使用临时授权，known_hosts 必须含已核对的明文端点 ED25519 条目。已有 authorized_keys 时不会写入。
3. 手工扩展 T10。在同样的会话目录用测试夹具 `fixture(db, session, "a", "generate", "recovery.pt", 64)` 生成源文件。register --hash，transfer plan 后对返回的 UUID 执行 start --limit-kib 4096。另一终端 status --refresh 观察到正字节数后中断本地 start。等待 remote_busy 为 false，检查只存在 partial。reconcile 后 retry，分别用 sha256sum 复核。任何一次中断均须核对剩余文件，禁止删除他人任务。
4. T11 / T14 本地复现用 `pytest -q tests/integration/test_transfer.py`。实机故障注入只在隔离控制进程中将 engine.commit 替换为退出码 73 的进程退出，保持其他流程不变。再启动新 CLI 执行 reconcile 两次。不要对生产任务使用故障注入。
5. 清理时先核对本次创建的文件名、大小、哈希与标记，逐个移除，复查 Location 为 missing，保留事件。对比临时授权摘要后撤销，确认各端会话目录不存在，关闭测试专用 SSH 控制连接。无权或无法确认归属时停止清理并记录。

## Phase 02

先按 README 运行旧回归与新增测试，再按 examples/phase02_demo 复现。受管进程测试在启动返回后丢弃 ACK，检查相同请求只产生一个目录。迁移测试在 move 成功、stage 记账前结束进程，重开后 reconcile、execute，再次核对 Transfer 唯一。offset-only 令真实发送器写入 16 MiB 后关闭流，确认未发布且无旧写锁，翻转首字节应拒绝，复原再续传，核对 48 MiB 发送计数和独立 sha256sum。

实机每轮确认两侧目录不共享，再比较 Git 和解释器。记录 setup、reference、source、migration、recovery、handoff 和 cleanup 耗时。性能时段排除用户登录等待。复核 state、TMPDIR、项目、wheel 和归档是否有完整载荷。私有 observations、命令日志和 SQLite 不进 Git。目录清理要求检查标记和工作树内容，撤销授权后检查目录不存在，记录 Location 缺失。对账只用私有状态，不复活已清理文件。

Git + SSH 辅助对照使用 tests/e2e/control.py，按 setup、source、copy、resume、cleanup 逐个执行，指定同一全新 --evidence 目录。setup 另传 --a、--b、--expected-dir，copy 另传 --temporary-peer-keys。沿用安全夹具和受限数据通道，手工串接训练和复制，无受管 Run 或恢复计划。应另记实际人工等待和纠错。此脚本不能代替真实用户计时。未执行就标注 NOT_RUN。

## Phase 03

1. 先按 [README](../README.md) 隔离安装，执行 `ruff check src tests`、`ruff format --check src tests` 和 `pytest -q`；安装 `[gui]` 后可用 `QT_QPA_PLATFORM=offscreen pytest -q tests/gui/test_console.py` 运行无显示 GUI 自动化，再在真实桌面会话运行不带 offscreen 的 `tests/gui/test_console.py`。
2. 真实双机测试使用 [examples/phase03_demo/README.md](../examples/phase03_demo/README.md)、`tests/e2e/phase03.py`（CLI 控制）、`tests/e2e/desktop_live.py`（真实 Qt + 双机两段重启与 CLI 一致性核对）、`tests/e2e/queue_live.py`（回执丢失、断联 unknown、取消与 exit 19 失败重试）和 `tests/e2e/control.py`（Git + SSH 辅助对照）。私有证据、截图与数据库只留仓库外独立目录，不提交或外发。
