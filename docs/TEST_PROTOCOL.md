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

## Phase 03.1 收束

用 git rev-parse HEAD 核对测试目标，保持工作树和打包目录分离。先核验资料里的源码提交、报告提交、分支和远端祖先关系，再看提交后改动。工作目录与测试现场不可混用。以下在仓库根目录执行，所有网络及工具安装应在允许范围内，亦可使用经校验的离线 wheel 缓存。

```bash
set -euo pipefail
umask 077
out="$(mktemp -d)"
export YULONG_STATE_DIR="$out/state"
unset PYTHONPATH
ruff check src tests
ruff format --check src tests
python -m pytest -q --junitxml="$out/source.xml"
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/gui
python -m pytest -sq tests/gui
mkdir "$out/source"
git archive HEAD | tar -x -C "$out/source"
cd "$out/source"
python -m pip wheel . --no-deps -w "$out/wheel"
for variant in cli gui; do
  python3 -m venv "$out/$variant"
done
package="$out/wheel/yulong_infra-0.0.3-py3-none-any.whl"
"$out/cli/bin/python" -m pip install "$package" pytest==8.3.4
"$out/gui/bin/python" -m pip install "${package}[gui]" pytest==8.3.4
(
  export PATH="$out/cli/bin:$PATH"
  export YULONG_STATE_DIR="$out/cli-state"
  python -I -c 'import yulong,importlib.util as u; print(yulong.__file__); assert u.find_spec("PySide6") is None'
  yulong init --json
  yulong doctor --json
  yulong --version
  if yulong gui --json 2>"$out/no-gui.json"; then exit 1; fi
  grep GUI_UNAVAILABLE "$out/no-gui.json"
  python -m pytest -q --junitxml="$out/cli.xml"
)
export PATH="$out/gui/bin:$PATH"
export YULONG_STATE_DIR="$out/gui-state"
python -I -c 'import yulong,PySide6;print(yulong.__file__,PySide6.__version__)'
python -m pytest -sq tests/gui --junitxml="$out/gui.xml"
```

确认两个 yulong 模块路径均属于对应环境的 site-packages。使用 [四节点复跑说明](../examples/phase03_demo/README.md) 的新 UUID、显式审批及隔离目录。先在源码跑三路径，再单独跑 queue_live、phase03 和 desktop_live。使用 GUI 冷安装解释器和归档中的脚本再次运行 desktop_live，不复用输出目录。保存聚合结果，逐项核对控制器丢回执与失败重试、禁访源、目标复验、所有授权撤销和远端目录不存在。对照脚本只用于确定性 CPU 样例。

区分负例的预期错误与非预期失败。GUI 的刻意重启、CLI 竞争及禁访注错时间不纳入等价 DAG 主流程。覆盖此类注错的 desktop_live 总用时不能与 desktop_compare 核心用时直接比较。真实用户调研和独立 Agent 产品接力分别标记；换开发工具没有验证产品接力。

## Phase 04 · 独立冷装

先记录被测代码 SHA 和 wheel SHA-256，在仓库外对该 SHA 的归档构建。分别创建两个全新 venv，安装同一 wheel 和 pytest，第二套选择 wheel 的 [gui] extra。先运行 pip check 以及 init、doctor、--version。无 Qt 环境运行 gui 应给出 GUI_UNAVAILABLE。在两套环境分别运行对应的命令，保留独立 JUnit。不要从用户日常库运行。

```bash
umask 077
export YULONG_STATE_DIR="$(mktemp -d)"
python -m pytest -q
# 以下仅在 GUI 环境执行
export YL_CAPTURE="$(mktemp -d)"
python -m pytest tests/gui -q -s
unset YL_CAPTURE
QT_QPA_PLATFORM=offscreen python -m pytest tests/gui -q
QT_SCALE_FACTOR=1.5 python -m pytest tests/gui/test_shell.py -q
YL_DESKTOP4=1 python -m pytest tests/gui/test_console.py::test_scale -q -s
```

真实 SSH 测试需在已获授权的两台主机和已锁定身份的私有 SSH 配置上执行。沿用 Phase 03.1 的预检与限制，使用新证据目录和每次生成的 UUID。先检查原有授权文件，存在时禁止写入，只有另一方向同样获准且无冲突时才可对调角色并同步对调预检材料。以下变量均为操作者私有配置。

```bash
export YL_DESKTOP4=1
pair=(--a "$SRC" --b "$DST" --expected-dir "$PINS" --temporary-peer-keys "$TRUST")
python tests/e2e/desktop_pty.py "$INSPECTED_TEST_STATE" "$PINS"
python tests/e2e/desktop_live.py "${pair[@]}" --evidence "$EVIDENCE/live"
python tests/e2e/desktop_compare.py "${pair[@]}" --evidence "$EVIDENCE/compare"
# 续传接收端为第二个角色。必要时交换角色和预检目录
python tests/e2e/phase02.py --a "$DST" --b "$SRC" --expected-dir "$REVERSED_PINS" --temporary-peer-keys "$TRUST" --offset-only --evidence "$EVIDENCE/offset"
```

退出后核实每轮测试目录和授权已移除，再关闭本轮控制连接。单窗口对照和含故障恢复、重启、知识审查的场景分别报告。操作者评审与脚本计时分列。

补充验收在安装最终 GUI wheel 的独立环境运行 `python tests/e2e/product_review.py`。它在临时库内验证交接包边界、首页和项目页聚合提醒、Activity Inbox、Markdown 资源隔离及偏好冲突，使用受控文件选择与确认结果。示例内容和画面采集步骤见 examples/phase04_demo/README.md。
