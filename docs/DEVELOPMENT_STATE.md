# Phase 01 · 0.0.1

先读 README、产品原则、安全边界和测试协议。禁止导入私有环境清单。

- S0 已实测，见 reports/environment/phase01.md。SSH 认证成功，互访认证待验，GitHub 初始未登录。
- S1 已完成。隔离安装与 doctor 成功，pytest -q 为 1 passed，验证重启、幂等、事件、权限和 FK。下一步是 S2 实机登记。
- S2 已完成。8 项本地测试通过。两端 SSH 注册、刷新、私有目录标记隔离均通过。见环境报告与 tests/e2e/fixture.py。下一步 S3。
- S3 完成，9 项本地测试通过，A 端真实 8 MiB 文件登记通过。见 reports/validation/phase01.md。下一步 S4。
- S4 完成。17 项本地测试通过。实机双向认证、8 MiB 直传与中转、64 MiB 受控中断并从头重试、冲突与崩溃恢复已验证。见 ADR 002、环境与验证报告。
- S5 完成。18 项本地测试通过。实机并行记录、隔离库模拟释放、B 独立复验及新进程交接通过，未执行真正的第二 Agent。
