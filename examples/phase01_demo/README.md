# 两机实机演示

使用已核对主机身份且允许非交互连接的两个 SSH alias，确保两个 HOME 下的测试路径互相独立。需要 Linux、Python 3（建议 3.11+）及 sha256sum。见 [测试协议](../../docs/TEST_PROTOCOL.md) 和 [传输 ADR](../../docs/decisions/002-transfers.md)。

```bash
. .venv/bin/activate
proof="$(mktemp -d)"
python tests/e2e/phase01.py --a lab-a --b lab-b --evidence "$proof" --mode direct
```

默认要求已有跨服务器 SSH 认证。若临时互访需要受限密钥，只有确认可以在两端的空授权位置创建临时文件后才可加 `--temporary-peer-keys "$TRUSTED_KNOWN_HOSTS"`。若决定用本地网络中转，显式改用 `--mode relay` 且不要附带密钥选项。每次运行在证据目录下创建独立会话，生成 8 MiB 随机测试文件，保留测量与脱敏交接，正常结束时清理测试文件。非零退出时核查私有 fixture.jsonl 和 peer-*.json，不能自动删除未知文件。
