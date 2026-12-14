# YuLong 玉龙 · 0.0.4

用户持有的个人 AI 基础设施，Phase 04 本地验收候选。用小型本地 SQLite（v4）追踪多服务器资源、任务依赖图、工作流执行、产物、迁移与可验证证据；默认不扫描远端目录或拉取大型模型实体，断联时保留历史与未知状态。

## 体验桌面

安装 GUI 后运行 `yulong gui`。Home 和项目空间共享本机状态。可直接创建无服务器项目，在 Work 管理任务、独立会话和手工交接，在 Knowledge 审查结果。原工作流通过 Work → Workflows 打开。

[合成演示](examples/phase04_demo/README.md) · [验收报告](reports/validation/phase04.md) · [接手记录](reports/validation/phase04-handoff.json)

## 安装与检查

Linux、Python 3.11+、OpenSSH。建议使用独立虚拟环境。

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'          # 仅 CLI 与测试（无 GUI 依赖）
# python -m pip install -e '.[test,gui]'    # 含可选 Qt 桌面控制台
export YULONG_STATE_DIR="$(mktemp -d)"
yulong init
yulong doctor --json
pytest -q
```

缺少 ensurepip 时，可先用 `python3 -m venv --without-pip .venv`，再用 `python3 -m pip --python .venv/bin/python install pip==24.3.1 setuptools==75.6.0 wheel==0.45.1` 引导。核心与无头 CLI 只依赖 Python 标准库。

参阅 [桌面指南](docs/GUI_GUIDE.md)、[CLI](docs/CLI_REFERENCE.md)、[测试协议](docs/TEST_PROTOCOL.md)、[开发状态](docs/DEVELOPMENT_STATE.md)、[安全边界](docs/SECURITY.md)。实机与真实桌面测试独立触发。

## 多服务器编排与本地控制台（Phase 03）

同一项目可在本地建立版本化任务依赖图（DAG），按服务器并发槽位预算在多台已授权机器上并行派发受管实验，并在本地统一投影与可选 Qt 桌面窗口中观察真实进度、阻塞原因、日志尾部与事件时间线；分段训练需要换机续跑时，仍在工作流内执行双审批迁移与目标复验。

- [四节点 CPU 连续性示例](examples/phase03_demo/README.md) · [桌面指南](docs/GUI_GUIDE.md)
- [Phase 03.1 收束复审](reports/validation/phase03-closeout.md) · [验收矩阵](reports/validation/phase03-closeout.json) · [等价对照](reports/validation/phase03-closeout-compare.json) · [接手入口](reports/validation/phase03-closeout-handoff.json)
- [Phase 03 报告与开发记录](reports/validation/phase03.md) · [ADR 008–012](docs/decisions/008-phase03.md)

收束版沿用 0.0.3。直接受管启动与工作流共用同一状态库内的槽位预算，外部占用需手工声明。桌面正常退出后记住项目和执行，重新打开不会自动派发。三路径双机对照验证了固定 CPU 示例的结果一致性，真人操作体验仍待签收。

## 验证实验连续性

同一任务可在不同资源绑定 Git 工作树，固定代码、配置和 Python 依赖，再按实验契约启动受管进程。迁移前先审批复制计划，目标依赖复核后单独审批续跑。在新进程用 handoff 读取各次运行、校验结果和阻塞原因。默认不扫描用户目录或下载远端模型。

- [PyTorch CPU 示例与复现步骤](examples/phase02_demo/README.md)
- [Phase 02 报告](reports/validation/phase02.md) · [测试矩阵](reports/validation/phase02.json) · [交接](reports/validation/phase02-handoff.json)
- [数据库升级与恢复](docs/decisions/003-continuity.md) · [安全边界](docs/SECURITY.md)

## 第一阶段历史验证

- [Phase 01 开发与验收报告](reports/validation/phase01.md) · [机器可读证据](reports/validation/phase01.json) · [实机环境](reports/environment/phase01.md)
- [两机演示](examples/phase01_demo/README.md) · [传输决策与限制](docs/decisions/002-transfers.md)
- 版本 0.0.1 支持直传、显式流式中转与安全重试。暂不支持按字节偏移续传。测试仅验证普通文件，没有恢复训练或自动调用其他 Agent。
