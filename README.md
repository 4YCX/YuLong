# YuLong 玉龙 · 0.0.1

用户持有的个人 AI 基础设施，Phase 01 工程验证版。用小型 SQLite 数据库追踪远端资源、任务、产物、迁移和证据。离线资源仍有历史，唯一实体被销毁后无法从索引恢复。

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
