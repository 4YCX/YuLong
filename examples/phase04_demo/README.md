# YuLong 0.0.4 体验入口

项目内容使用合成数据。示例只通过正式 Core 接口在一个全新私有目录中登记项目、任务、会话、待审查知识、实验、本地索引和手工服务。没有自动连接、虚拟服务器或预填运行结果。

从已安装 GUI 的仓库根目录执行

```bash
umask 077
demo="$(mktemp -d)"
python examples/phase04_demo/preview.py "$demo/state"
yulong --state-dir "$demo/state" gui
```

1. 从 Home 打开星图项目，在 Work 建立任务或独立会话。点击 Handoff，预览后修改目标，重新审查，再保存。
2. 在新会话中打开 Review package。可导出最小包。只在确实自行交付后确认，取消即可保留 Prepared。
3. 在 Knowledge 的 Inbox 查看候选条目，确认或退回。通过 History 核验旧版本。到 Assets 验证索引，在项目资源页检查本机环境。
4. 在 Settings 修改语言和界面，选择 Restore。退出后用同一条 GUI 命令重开。启动空库时不会出现示例项目。

可选的自动演示只抓取这个脚本自己创建的合成窗口。生成的帧和测试数据库应保存在仓库以外。

```bash
python examples/phase04_demo/walkthrough.py "$demo/walk"
ffmpeg -nostdin -framerate 5 -i "$demo/walk/frame-%04d.png" -c:v libx264 -pix_fmt yuv420p "$demo/walk.mp4"
```
