# 四节点 CPU 连续性示例

依赖图为 PREPARE → BASELINE、METHOD → COMPARE。两条分支均依赖 PREPARE，COMPARE 需要两条分支都达标。METHOD 使用相同训练代码与固定配置，用于验证恢复一致性。

1. 使用 [桌面指南](../../docs/GUI_GUIDE.md) 准备独立项目、两台已授权资源和同一代码的两个快照。训练文件沿用 [Phase 02](../phase02_demo/README.md)。分别创建两个核验任务和两个实验任务。
2. 可以直接在图编辑器里选择任务和目标，或复制 workflow.example.json 到私有目录，用真实逻辑 ID 替换大写占位值。task_id、experiment_id、binding_id 和 snapshot_id 从本机项目视图取得。两个实验 target_steps 都为 100，第二个 segment_steps 为 30，必须声明 checkpoint 及 state-hashes-v1 契约。测试脚本的 experiment_spec 展示完整参数。
3. 依次校验、生成计划、审核资源和命令、批准、启动、通过 PREPARE、开启调度。A 与 B 各有一个槽位。B 封存后需等 A 空闲。选择检查点，规划 B 到 A，分别确认复制和恢复。等 METHOD 达到 100 且证据一致后再批准 COMPARE。
4. 复验自动化入口见 [测试协议](../../docs/TEST_PROTOCOL.md)。每次试验均新建项目和 UUID 目录，真实脚本不在默认测试集中。禁访是应用层控制。确认本机窗口可用后才运行真实桌面测试。

样例 JSON 不含主机、路径或可执行脚本。在替换占位值之前不会通过引用校验。

## 03.1 同口径复跑

仅限已核验且已授权的两台独立测试实例。以下从仓库根目录执行，A 为空闲接收端，B 为片段源。先在仓库外 0700 目录准备可信 SSH 配置、已核准的明文 known_hosts 记录以及 a-preflight.json 和 b-preflight.json。两个 JSON 的 expected 字段由各自核验后的独立资源 identity_evidence 提供。夹具不会改写现有 authorized_keys。测试会真正执行训练，首次认证由可信终端完成。不要把示例接到生产状态库。

```bash
set -euo pipefail
umask 077
export YULONG_SSH_CONFIG="$PRIVATE/config"
common=(--a "$ALIAS_A" --b "$ALIAS_B" --expected-dir "$PRIVATE" --temporary-peer-keys "$PRIVATE/known_hosts" --delay 0.14)
run_comparison() {
  local item program
  for item in "$@"; do
    local extra=()
    case "$item" in
      gitssh*) program=dag_control ;;
      cli*) program=phase03; extra+=(--comparison) ;;
      gui*) program=desktop_compare ;;
      *) return 2 ;;
    esac
    python "tests/e2e/$program.py" "${common[@]}" --evidence "$PRIVATE/$item" "${extra[@]}"
  done
}
run_comparison gitssh1 cli1 gui1 cli2 gui2 gitssh2 gui3 gitssh3 cli3
python tests/e2e/compare_results.py "$PRIVATE" --rounds 3 > "$PRIVATE/aggregate.json"
```

只跑第一轮时按 gitssh1、cli1、gui1 的顺序，汇总参数用 --rounds 1。目录不可复用。三条路径各自重新核验身份、部署、校验进度和完整状态。GUI 必须连接真实桌面。该组不混入关窗、失联或丢回执测试。常规 CLI 与双机故障脚本单独执行。

```bash
python tests/e2e/queue_live.py "${common[@]}" --evidence "$PRIVATE/fault"
python tests/e2e/phase03.py "${common[@]}" --evidence "$PRIVATE/control"
python tests/e2e/desktop_live.py "${common[@]}" --evidence "$PRIVATE/desktop"
```

冷安装复跑在新环境中用相同 desktop_live.py，另设新的 --evidence。任何错误均先核对对应测试目录、Run、SSH 授权归属和现场；未知状态不得直接删除。
