# YuLong 玉龙 · 0.0.2

用户持有的个人 AI 基础设施，Phase 02 工程验证版。用小型 SQLite 数据库追踪远端资源、任务、产物、迁移和证据。离线资源仍有历史，唯一实体被销毁后无法从索引恢复。

## 安装与检查

Linux、Python 3.11+、OpenSSH。建议使用新环境。

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
export YULONG_STATE_DIR="$(mktemp -d)"
yulong init
yulong doctor --json
pytest -q
```

缺少 ensurepip 时，可先用 `python3 -m venv --without-pip .venv`，再用 `python3 -m pip --python .venv/bin/python install pip==24.3.1 setuptools==75.6.0 wheel==0.45.1` 引导。运行时只依赖标准库。

参阅 [CLI](docs/CLI_REFERENCE.md)、[测试协议](docs/TEST_PROTOCOL.md)、[开发状态](docs/DEVELOPMENT_STATE.md)、[安全边界](docs/SECURITY.md)。实机测试独立触发。

## 验证实验连续性

同一任务可在不同资源绑定 Git 工作树，固定代码、配置和 Python 依赖，再按实验契约启动受管进程。迁移前先审批复制计划，目标依赖复核后单独审批续跑。在新进程用 handoff 读取各次运行、校验结果和阻塞原因。默认不扫描用户目录或下载远端模型。

- [PyTorch CPU 示例与复现步骤](examples/phase02_demo/README.md)
- [Phase 02 报告](reports/validation/phase02.md) · [测试矩阵](reports/validation/phase02.json) · [交接](reports/validation/phase02-handoff.json)
- [数据库升级与恢复](docs/decisions/003-continuity.md) · [安全边界](docs/SECURITY.md)

## 第一阶段历史验证

- [Phase 01 开发与验收报告](reports/validation/phase01.md) · [机器可读证据](reports/validation/phase01.json) · [实机环境](reports/environment/phase01.md)
- [两机演示](examples/phase01_demo/README.md) · [传输决策与限制](docs/decisions/002-transfers.md)
- 版本 0.0.1 支持直传、显式流式中转与安全重试。暂不支持按字节偏移续传。测试仅验证普通文件，没有恢复训练或自动调用其他 Agent。
