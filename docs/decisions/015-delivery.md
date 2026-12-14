# ADR 015 · 收束验收与版本追溯

**Context** 版本号 0.0.3 同时出现在首次交付和复审构建中。旧 Git + SSH 对照未执行完整菱形依赖，旧安装包也未包含本轮准入与窗口修复。

**Options** 可以仅标注版本号，或冻结源码提交、对比打包内容并另记报告提交。前者无法区分两个 wheel，也无法判断复测覆盖了哪次修改。

**Decision** 从 44fc527 归档构建。独立无 Qt CLI 和带 Qt GUI 两套环境从 site-packages 导入。源码、自动化和真实桌面双机分别留证。技术验收同时要求三路径等价对照及冷装实机复跑。报告与后续 SHA 登记仅改文档和脱敏数据。以 git log -1 --format=%H -- reports/validation/phase03-closeout.md 确认报告提交，交接清单引用该提交。最终交付 HEAD 由本机私有 delivery.json 和 Git 核对。

**Consequences** 安装时按源码提交和文件摘要区分同名包。清理后的本地样例只供浏览历史，验证通过不代表仍有副本。用户体验与独立 Agent 接力分别验收。缺少发布授权时仅完成本地交付。

**Evidence** 35 个 Python 模块与归档一致。源码及独立 CLI 各 66 项，三种 GUI 运行各 4 项通过。13 次双机试验覆盖三路径各三次、故障、常规 CLI、桌面与冷装桌面。复跑入口见 [测试协议](../TEST_PROTOCOL.md)。

**Status** R4 采纳。
