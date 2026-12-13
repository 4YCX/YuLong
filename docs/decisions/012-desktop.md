# ADR 012 · Qt 桌面控制台

**Context** 用户需要可操作的本地项目视图。旧版 CLI 在独立无图形环境也要可用。

**Options** Tk 部署取决于系统包，Web 服务暴露新的认证界面，Qt Widgets 可以在既有 Wayland 会话运行。

**Decision** 新增可选 gui extra。Qt 主线程仅处理交互和小型投影。QProcess 以参数数组调用当前解释器中同版 CLI，无 shell。编辑器通过 stdin 交付 JSON。每窗口至多一个变更请求，选择变化丢弃旧回执，数据库仍执行并发保护。停止轮询保留正在进行的一轮，退出等待已发操作。默认无 SSH。

**Consequences** PySide6-Essentials、shiboken6 6.8.3 下载量分别为 95,088,226 与 204,730 B，包元数据许可 LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only。按平台另核对 Qt 组件许可，未内嵌 Qt 分发。进程启动有开销，避免常驻网络服务。本地日志按需尾读，控制字符仅按文本渲染。导出显式选择新文件。

**Evidence** Ubuntu 真实 Wayland 3 项交互通过，100 节点 200 边 20 次刷新 p95 346 ms。无显示测试 3 项通过，p95 321 ms。慢连接期间仍有 UI 心跳，切项目后旧应答未覆盖新项目。

**Status** S4 采纳。
