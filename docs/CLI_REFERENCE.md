# 命令行

`yulong [--state-dir DIR] <命令> [--json]`。默认使用 XDG_DATA_HOME 下 yulong 或 ~/.local/share/yulong，支持 YULONG_STATE_DIR。成功返回 0，错误返回非零。init 创建或迁移状态，doctor 列出工具，project add --name NAME [--description TEXT] 注册项目，project list 查询。

## 资源

`resource add --alias lab (--ssh-alias trusted-name | --host HOST --port 22 --user USER) [--provider LABEL] [--instance ID]`。别名须为安全 ASCII 名称，连接端口 1–65535。使用 ssh -G 解析实际配置，支持用户配置中的 ProxyJump。YULONG_SSH_CONFIG 指定独立的 ssh -F 文件，否则优先 XDG 配置目录下 yulong/ssh_config，再用标准 OpenSSH。首次由用户在可信终端核对身份并登录。可用 ssh-keygen -t ed25519 -f 新路径 和经授权的 ssh-copy-id -i 公钥路径 配置独立密钥，注意不要覆盖现有密钥。程序不改用户 SSH 文件。

`resource list` 或 `resource show|inspect|refresh|history lab`。第一次远程操作前先 inspect。发现身份变化后停止访问，人工复核后为新实例另起别名。`resource mark-released|retire lab --reason TEXT` 只在本地停用，原因不写入事件正文。

## 产物

`artifact register --project NAME --resource ALIAS --path ABS [--kind checkpoint] [--hash | --metadata-only] [--metadata JSON] [--run ID] [--new-version]`。重复登记按位置查找，变化时报 SOURCE_CHANGED，确认新版本后显式另建身份。仅声明的路径需先 verify。元数据只接受小型 JSON 对象，不放秘密。

`artifact list --project NAME`、`artifact show ID`、`artifact verify ID --resource ALIAS [--path ABS]`。有多个同机位置时须选路径。仅接受规范绝对路径，逐级拒绝符号链接。verified 代表最近一次观测有完整哈希副本，lost 仅针对已登记且全都确认缺失或损坏的位置。

## 传输

- `transfer probe --from A --to B [--peer-config ABS]` 从 A 以 OpenSSH 连接 B，验证身份。peer-config 是 A 上受信的配置文件。需预先具备互访的认证与主机信任。
- `transfer plan ID --from A --to B --target ABS [--source-path ABS] [--mode auto|direct|relay] [--allow-relay] [--peer-config ABS]`。ID 为 Artifact UUID，返回 Transfer UUID。同内容目标是 reuse，未校验的纯声明不能作来源。relay 消耗本地网络。计划只写本地状态。
- `transfer start|retry UUID [--limit-kib N]`。限速只适用于源流。status UUID [--refresh] 可读取远端临时长度。没有可靠数值时为 null。大文件先核实空间与超时限制。
- `transfer reconcile UUID` 检查远端是否已经发布。REMOTE_BUSY 时等待；interrupted 可 retry 从头重传。resume 返回 RESUME_UNSUPPORTED。cancel 用于停止后清理未完成任务，先中断活动控制器并确认目标无写锁。失败时保留归属可核实的临时文件，绝不删除源。
