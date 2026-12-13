# Phase 01 历史记录 · 0.0.1

先读 README、产品原则、安全边界和测试协议。私有环境清单不进入版本库。

- S0 已实测，见 reports/environment/phase01.md。SSH 认证成功，互访认证待验，GitHub 初始未登录。
- S1 已完成。隔离安装与 doctor 成功，pytest -q 为 1 passed，验证重启、幂等、事件、权限和 FK。下一步是 S2 实机登记。
- S2 已完成。8 项本地测试通过。两端 SSH 注册、刷新、私有目录标记隔离均通过。见环境报告与 tests/e2e/fixture.py。下一步 S3。
- S3 完成，9 项本地测试通过，A 端真实 8 MiB 文件登记通过。见 reports/validation/phase01.md。下一步 S4。
- S4 完成。17 项本地测试通过。实机双向认证、8 MiB 直传与中转、64 MiB 受控中断并从头重试、冲突与崩溃恢复已验证。见 ADR 002、环境与验证报告。
- S5 完成。18 项本地测试通过。实机并行记录、隔离库模拟释放、B 独立复验及新进程交接通过，未执行真正的第二 Agent。
- S6 验收。自动化 29 项通过，真实双机 E2E 脚本先后使用可编辑包和独立 wheel 复跑，两次均成功并清理。实测 T01–T16 逐项边界见 reports/validation/phase01.md 与 phase01.json。
- GitHub 同步已完成。设备授权后创建私有仓库 `YuLong`，推送 S0–S6 的 7 个提交。远端 main 的 S6 提交为 `1e73e6abdd085c369cc403f8ec819df1058b4d48`，提交与文件树均与本地一致。同步前复跑 29 项自动化测试，全部通过。

## Phase 01 交接（历史）

main，版本 0.0.1，S0–S5 为过程记录，以上 S6 结论优先。最终提交用 git rev-parse HEAD 核对。所有测试会话目录、临时授权与连接已清理。原始证据仅保存在本机 XDG 数据目录下的 yulong-phase01（独立于默认产品状态）。其中 state 是清理后的主测试库，offline-simulation 与 acceptance 内 simulation 是历史快照，不能将其当作实时可用性。用 yulong --state-dir "$HOME/.local/share/yulong-phase01/state" status --project demo 查看。真实端点配置不得提交。

Phase 01 初次同步到私有仓库。Phase 02 复核时已公开，禁止擅改可见性和强推。若复测，先获取新授权并检查指纹，使用 examples/phase01_demo 中的独立会话。当前限制包括短期 SSH 连接、手工任务记录、稳定单文件、两后端从头重试，以及没有训练恢复或第二 Agent 实测。后续优先验证可续传后端和更广文件系统兼容性，再讨论 Phase 02。

# Phase 02 · 0.0.2

以本节为准。S0 核实基线 8a18300，29 项通过，详见 reports/validation/phase02.md 和 ADR 003。按 S1 数据库与工作区、S2 运行、S3 封存及续传、S4 恢复、S5 实验与交接、S6 复现顺序推进。按用户授权范围使用本机可信认证，私有清单与证据留在本机。未获授权不得发布。
- S1 继 2ee29cf。事务升级、备份和双机快照通过。下一步受管进程。
- S2 继 5dc17b8。受管运行与观测已实测，下一步集合与偏移续传。
- S3 继 4ba8ce2。已实测封存、变化拒绝和 64 MiB 偏移续传。下一步迁移计划与恢复。
- S4 继 fdc7795。跨资源计划与执行可对账，下一步 PyTorch 恢复与交接。
- S5 继 fe5de9a。45 项通过。两次独立实机 PyTorch CPU 恢复 30→31→100 与全程对照精确一致。首轮差异和数值设置见 ADR 007。Project、Task、Experiment 身份不变，两个 Run 独立可查，交接经多个新进程解析。后续在 S6 用干净 wheel 重测，原端口已出现连接拒绝，旧证据不能替代本次安装实测。
