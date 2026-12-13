# 命令行

`yulong [--state-dir DIR] <命令> [--json]`。默认使用 XDG_DATA_HOME 下 yulong 或 ~/.local/share/yulong，支持 YULONG_STATE_DIR。成功返回 0，错误返回非零。init 创建或迁移状态，doctor 列出工具，project add --name NAME [--description TEXT] 注册项目，project list 查询。

## 资源

`resource add --alias lab (--ssh-alias trusted-name | --host HOST --port 22 --user USER) [--provider LABEL] [--instance ID]`。别名须为安全 ASCII 名称，连接端口 1–65535。使用 ssh -G 解析实际配置，支持用户配置中的 ProxyJump。YULONG_SSH_CONFIG 指定独立的 ssh -F 文件，否则优先 XDG 配置目录下 yulong/ssh_config，再用标准 OpenSSH。首次由用户在可信终端核对身份并登录。可用 ssh-keygen -t ed25519 -f 新路径 和经授权的 ssh-copy-id -i 公钥路径 配置独立密钥，注意不要覆盖现有密钥。程序不改用户 SSH 文件。

`resource list` 或 `resource show|inspect|refresh|history lab`。第一次远程操作前先 inspect。发现身份变化后停止访问，人工复核后为新实例另起别名。`resource mark-released|retire lab --reason TEXT` 只在本地停用，原因不写入事件正文。
