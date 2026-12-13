# 从第 30 步恢复

此目录是专用 CPU 实验。只把这里的 train.py 和 config.json 作为批准源。两端各建一个相同、干净的 Git 提交。A 跑独立的 100 步对照，再跑同一配置的 30 步片段。B 将六类状态的加载摘要与 A 的保存摘要比较，继续 70 步。最终六类摘要、loss、学习率的差异必须全为零。见 [ADR 007](../../docs/decisions/007-training.md)。

## 双机复现

使用两个已经核验的、可独立写入的 Linux 测试环境。两端需有 Git、OpenSSH、sha256sum、可用于接收器的 Python 3.11+ 和相同版本 PyTorch。测试会使用远程启动解释器，先确认其已安装 torch。支持 flock、user xattr、hard link 与 fsync。无全局安装。先获得本次训练、传输、临时授权和按 UUID 清理的许可。

在仓库根目录激活已安装的 yulong。设置 A、B 为受信 SSH 别名，YULONG_SSH_CONFIG 指向用户控制的私有配置。KNOWN 指向已核对的明文 ED25519 known_hosts 文件。创建仓库外 0700 目录 EVIDENCE 和 EXPECTED。EXPECTED 下 a-preflight.json 和 b-preflight.json 各含一个 expected 字段，值为上次可信的 resource inspect 返回的 identity_evidence。首次应独立核验实例、SSH 指纹及对应关系后留存。不要用待测端回传值自动替换预期值。

```bash
umask 077
python tests/e2e/phase02.py --a "$A" --b "$B" --expected-dir "$EXPECTED" \
  --evidence "$EVIDENCE" --temporary-peer-keys "$KNOWN"
python tests/e2e/phase02.py --a "$A" --b "$B" --expected-dir "$EXPECTED" \
  --evidence "$EVIDENCE" --temporary-peer-keys "$KNOWN" --offset-only
```

每轮独立 state-dir，日志和物理路径只保留在 EVIDENCE。临时授权只允许固定目标接收，15 分钟时限。目标有已有 authorized_keys 就拒绝写入。计划先检查，审批后直传，撤销互访，再仅允许 B，单独批准恢复。最后复查目录和清理后可用性。出现中断先查私有 lab.json、peer 记录与 fixture.jsonl，核实进程和标记后再按测试协议清理。

## 契约

实验 JSON 由 tests/e2e/phase02.py 的 experiment_spec 生成，样本如下。把 SNAPSHOT 替换为 A 的快照 ID。参考组单独建 Task 和 Experiment，去除 segment_steps 与 checkpoint，训练步数为 100。

```json
{
  "schema_version": 1, "name": "continuity", "snapshot": "SNAPSHOT",
  "argv": ["python", "train.py", "--steps", "30"],
  "progress": "jsonl", "target_steps": 100, "segment_steps": 30,
  "checkpoint": {
    "format": "toy-torch-v1", "validation": "state-hashes-v1",
    "roles": ["model", "optimizer", "scheduler", "rng", "global_step", "data_cursor"],
    "resume_argv": ["python", "train.py", "--steps", "100", "--resume", "{checkpoint_path}"]
  }
}
```

脚本在 YULONG_RUN_DIR 内原子写入 state.pt、manifest.json、result.json。manifest 绑定 run_id、experiment_id、step=30、format 和 sealed，成员含相对路径、角色、字节数、SHA-256 与 entry。只允许此样例产生的可信输入。加载程序检查配置、Experiment、优化器、调度器、游标和六个摘要。工作区命令和审批流程见 [CLI](../../docs/CLI_REFERENCE.md)。

## 本机补充验证

```bash
python tests/e2e/local_cpu.py --python "$TORCH_PYTHON" --evidence "$LOCAL_EVIDENCE"
```

只用于本机具备受信 PyTorch CPU 解释器时的单机验证。两套临时工作目录均在本机，模拟传输端点，训练真实运行。此模式会在本机临时生成合成模型并清理。无法证明双机、SSH 或真实远程部署下本地未落盘。
