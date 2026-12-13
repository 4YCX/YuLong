# 命令行

`yulong [--state-dir DIR] <命令> [--json]`。默认使用 XDG_DATA_HOME 下 yulong 或 ~/.local/share/yulong，支持 YULONG_STATE_DIR。成功返回 0，错误返回非零。init 创建或迁移状态，doctor 列出工具，project add --name NAME [--description TEXT] 注册项目，project list 查询。
