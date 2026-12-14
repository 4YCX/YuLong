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
- `transfer reconcile UUID` 检查远端是否已经发布。REMOTE_BUSY 时等待；interrupted 可 retry 从头重传。direct 支持受限偏移 resume，relay 返回 RESUME_UNSUPPORTED。cancel 用于停止后清理未完成任务，先中断活动控制器并确认目标无写锁。失败时保留归属可核实的临时文件，绝不删除源。

## 手工任务与状态

- `task add --project NAME --title TITLE [--objective TEXT]`、`task update ID --status running`、`task list --project NAME`。
- `run add --task ID --resource ALIAS [--agent LABEL] [--summary TEXT] [--cwd ABS] [--resumed-from RUN_ID]`。明确记录已有活动，不执行命令。`run update ID [--status succeeded] [--progress 100] [--evidence REF]`、`run list --task ID`。进度采用手工声明的百分数，未知时不填。结束后续跑用新 Run。
- `status|report --project NAME [--format table|json]` 显示当前状态快照。资源池是全局的，任务与产物按项目过滤。表中 ID 缩写仅用于展示，完整 ID 使用 --json。位置是私有路径。
- `handoff export --project NAME [--task ID]` 输出 JSON。按任务过滤时只含该任务 Run 关联的产物。用 artifact show 解析导出的 Location ID。默认剔除路径、端点和命令，文本过滤为尽力脱敏，外发前仍需核查自由文本。

专用密钥可在注册时传入 `--identity-file PATH`。仅接受当前用户独占的普通文件，数据库只存本地路径引用。受口令保护的密钥先在可信终端用 ssh-add 解锁。若已有合适的 SSH alias，无需此选项。首次认证或密钥部署由用户控制，不会自动修改长期授权。

使用 --json 时，成功结果写入 stdout，失败对象写入 stderr。参数错误退出 2，业务错误退出 1。常见错误码包括 SSH_UNREACHABLE、SSH_TIMEOUT、DNS_FAILED、AUTH_REQUIRED、HOST_KEY_UNKNOWN、HOST_IDENTITY_MISMATCH、SOURCE_CHANGED、TARGET_BUSY、TARGET_CONFLICT、INSUFFICIENT_SPACE、CHECKSUM_MISMATCH、TRANSFER_INTERRUPTED。每次操作使用原业务对象 ID 关联，失败的传输可按 transfer_id 查询。

## Phase 02
版本迁移与命令演进见 ADR 003，Phase 01 命令继续兼容。

0.0.2 的 init 保留 schema=1 作为原命令输出契约，database_version=2 是 SQLite 版本。升级旧库时 state-dir 内自动生成 before-v2 备份。

- workspace bind --project NAME [--resource ALIAS] --path ABS，省略资源表示本地。list --project NAME、show ID、inspect ID 查看。
- workspace snapshot ID --python ABS [--config REL] [--package NAME ...]。仅指定包纳入兼容检查，配置上限 1 MiB。checkout ID --source ABS --commit SHA 只从当前机器的已批准 Git 目录克隆至不存在的绑定路径。脏目录可记录，不能自动执行。

experiment add --task ID --spec FILE、experiment list --task ID、experiment show ID。JSON 至多 16 KiB，schema_version=1，必填 name、snapshot、argv、target_steps。仅接受 python 加 Git 跟踪的入口文件及显式参数。progress=jsonl 从 YULONG_RUN_DIR/progress.jsonl 读取 step。segment_steps 可短于目标。相同定义幂等，变更生成新版本。

run start --experiment ID --workspace ID --request-id KEY 在已验证的远端运行。建议每次意图传唯一稳定 KEY，回执丢失复用原 KEY。run show|refresh|cancel ID、run logs ID --tail 50。日志上限 32 KiB 和 200 行，仅私下查看。执行终态以 execution_state 为准，取消映射到旧版 interrupted。unknown 观测不代表失败。未指定协议时无百分比。

checkpoint register --run ID [--manifest ABS]、checkpoint show ID、checkpoint verify ID --resource ALIAS。约定 YULONG_RUN_DIR/manifest.json，成员为同目录普通文件，封存时声明 sealed=true、schema_version=1、run_id、experiment_id、step、format、members。成员含 path、size、sha256、roles 及一个 entry=true 的加载入口。配置 checkpoint 的训练段结束时自动核验。byte_integrity 与 resume_validation 分离。

0.0.2 取代旧版续传说明。transfer resume ID [--limit-kib N] 只支持 direct 的同一 UUID、同一已归属 partial，重复完成幂等。status 输出 observed_bytes、verified_prefix_bytes、bytes_sent_this_attempt、attempt_number。TRANSFER_IDLE 或控制断开先 reconcile，前缀损坏需确认后 retry。relay 仍拒绝 resume。YULONG_CONNECT_TIMEOUT、YULONG_IDLE_TIMEOUT、YULONG_TOTAL_TIMEOUT 分别控制 SSH 连接、流等待和复制上限秒数，默认 7、120、3600。执行前检查锁、xattr、硬链接与 fsync，缺失能力请更换目标文件系统。

migration plan --experiment ID --checkpoint ID --to-workspace ID [--mode direct|relay] [--peer-config ABS] 使用目标最新快照，默认 direct，远端只读。migration show ID 查看计划。migration execute ID --approve 准备依赖，migration reconcile ID 对账，migration resume-run ID --approve 另行开始恢复。cancel ID 取消未完成计划并保留已验副本。checked 后目标变化会阻塞。YULONG_ALLOWED_RESOURCES 可将测试控制器限制到逗号分隔的资源别名。该限制不代替操作系统访问控制。

status / report --project NAME --json 是私有视图，含路径、spec 和全局资源。handoff export --project NAME [--task ID] 输出 schema_version=2，保留逻辑 ID、依赖、版本摘要、最近观测、校验、待办和阻塞。managed 证据引用使用 Run ID，通过 run show 解析。真实物理可用性需重新 verify。state-hashes-v1 是可选契约，源 result.json 必须提供 final_step、final 各角色摘要，恢复时还要提供 start_step、first_step、loaded。样例参见 examples/phase02_demo。退出 0 但状态证据不符时记录 CHECKPOINT_CONTRACT_MISMATCH。

## Phase 03

S0 决定沿用原 argparse、--state-dir 与 --json 契约。新增 workflow 管理计划与执行，controller 只推进选定执行，view 提供本地投影，gui 可选。下列命令以各里程碑实测记录为准。

0.0.3 的 init 仍返回 schema=1，database_version=3。workflow import --project NAME --spec FILE 每次建立新版本，同名归入同一工作流。workflow show WORKFLOW、validate REVISION、plan REVISION [--request-id KEY]、approve EXECUTION --digest SHA。plan 仅创建本地计划，digest 是该输出的摘要。规格为 UTF-8 JSON，最多 128 KiB、200 节点和 1000 条边。完成契约当前仅支持 manual_approval（用于 manual_gate）与 experiment_target（用于 managed_experiment），segment_target 暂缓实现。按优先级降序、再按导入顺序排序。

resource capacity ALIAS --slots 1 设置全局本地预算。手工 run add 可带 --slots N（默认 0）。在同一本地数据库内，controller.guard 对直接 `run start` 在写锁内校验 `used + 1 <= max_managed_slots`，工作流预留时按节点槽位计入，启动前复查 `used <= capacity`（同一 `request_id` 重复刷新保持幂等，不中断既有运行）；该预算仅约束本机数据库，不代表 GPU 独占或跨数据库进程隔离。workflow start EXECUTION 只激活；controller tick --execution EXECUTION [--workers 2] 推进一轮，controller run --execution EXECUTION --interval 3 持续到暂停、成功或手工退出。workflow status|queue|pause|continue|reconcile EXECUTION。reconcile 只对账，未知不会发新请求。workflow gate NODE_EXECUTION --approve --evidence REF 记录声明，node-retry 或 node-cancel NODE_EXECUTION --approve 明确重试或取消。活跃取消后要再刷新确认退出。工作流只推进所选 execution。

### Phase 03 只读视图与恢复

```sh
yulong view project --project "$PROJECT" --execution "$FLOW" --global-pool --json
yulong view activity --project "$PROJECT" --limit 50 --before 500 --json
yulong workflow handoff "$FLOW" --json
yulong workflow migrate "$ITEM" --to-workspace "$TARGET" --peer-config "$SOURCE_CONFIG" --json
yulong workflow copy "$ITEM" --migration "$MIGRATION" --digest "$PLAN_DIGEST" --approve --json
yulong workflow sync-copy "$ITEM" --migration "$MIGRATION" --digest "$PLAN_DIGEST" --json
yulong workflow resume-run "$ITEM" --migration "$MIGRATION" --digest "$PLAN_DIGEST" --approve --json
yulong controller tick --execution "$FLOW" --json
```

默认项目相关资源，首屏省略 --before，下一页传末行 seq。view 为私有。handoff 供人工复核。直传使用源端受信配置，显式 --mode relay 走本机网络。sync-copy 用于已批准的迁移对账。两次批准分别确认复制和启动，最后 tick 实际启动。

### 可选桌面

```sh
python -m pip install '.[gui]'
yulong --state-dir "$PRIVATE_STATE" gui
yulong workflow import --project "$PROJECT" --spec - --json < workflow.json
```

通过可信的本机图形会话使用。stdin 仅接收有界 JSON。未安装 GUI 返回 GUI_UNAVAILABLE。

## 0.0.4 桌面接口

`desk --json` 从标准输入读单个请求。以新建私有状态目录为例

```bash
export YULONG_STATE_DIR="$(mktemp -d)"
printf '%s\n' '{"op":"project","name":"Trial","request_id":"example-create"}' | yulong desk --json
printf '%s\n' '{"op":"view"}' | yulong desk --json
printf '%s\n' '{"op":"diagnostics"}' | yulong desk --json
```

写入使用唯一 request_id，改动现有记录带 base 修订。view、search、history、compile、preview_handoff、compare_metrics、preview_asset 和 diagnostics 是查询。选择项目时使用 project_id。查询默认 100 条，更多数据使用 limit 和 offset。外部请求中断后遇到 RECONCILE_REQUIRED 先核实是否已执行。交接预览返回 digest，提交时必须带相同的选择范围与摘要。操作名称和字段见 src/yulong/product/__init__.py、tests/integration/test_services.py。避免在交互命令历史中填写私有正文。
