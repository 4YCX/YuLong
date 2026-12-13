# YuLong Phase 02 Development Report

2026-12-13 · **S5 核心实机通过，S6 部分阻塞**。第二阶段尚未全项验收。真实 A→B 训练接续、64 MiB 续传、故障对账和清理已有证据。之后两个原 SSH 端口均返回 Connection refused，无法使用冷安装 wheel 在同一对机器复跑。没有启动、释放或销毁实例。

## 1. 本次完成的功能、实际版本与基线 commit

0.0.2 延续 main 与 0.0.1 的所有手工命令。基线为 `8a18300ee4cf1f51f4272bcde89c050797391f0d`，初始工作树干净、与远端一致。Python 3.12.3，SQLite 3.45.1，Git 2.43.0，OpenSSH 9.6p1，pytest 8.3.4，ruff 0.9.10。控制器运行时仅依赖标准库。已实现 M11–M19，P2-T20 有实机补测缺口。

| 里程碑 | 对应提交 | 本机套件 | 主要证据 |
| --- | --- | --- | --- |
| S0 | 2ee29cf | 29 / 5.65 s | 基线、公开仓库、旧结构和迁移设计 |
| S1 | 5dc17b8 | 31 / 10.45 s | WAL 备份、回滚、双机绑定 |
| S2 | 4ba8ce2 | 34 / 19.32 s | 并发运行与启动确认丢失 |
| S3 | fdc7795 | 37 / 19.48 s | 集合封存与偏移续传 |
| S4 | fe5de9a | 40 / 39.31 s | 迁移中断对账 |
| S5 | 7f82b1f | 45 / 22.35 s | PyTorch CPU 恢复与交接 |
| S6 | 使用 S5 的已提交代码 | 45 / 49.81 s，wheel 45 / 51.37 s | 冷安装、真实状态重读和补充单机验证 |

实机证据来自相应开发阶段的工作树。归档提交可能还包含之后整理的测试脚本与文档。冷安装测试固定提交见第 12 节。各时间是单次墙钟观测，不能用来推算性能趋势。

## 2. 实际工程模块、数据模型与 schema 迁移

服务分工见[架构](../../docs/ARCHITECTURE.md)与[模型](../../docs/DATA_MODEL.md)。SQLite 在 BEGIN IMMEDIATE 内检查 user_version，独立连接完成含 WAL 的私有备份并验证。保留旧表、主键和外键，增量添加 binding、environment、snapshot、experiment、dependency、checkpoint、member、migration、stage，扩展 run 和 transfer。原 Run 默认为 manual。DDL 注错后仍为 v1，重开可升级，重复 init 幂等，FK 无异常。旧程序拒绝新版。回退时将备份复制到另一个空状态目录再用旧程序检查，见 [ADR 003](../../docs/decisions/003-continuity.md)。

## 3. 关键设计决策和与规格的差异

- 旧 CLI 的 schema=1 表示原输出契约，新增 database_version=2 表示实际版本。
- 工作区通过显式根目录和可访问的 Git 工作树恢复。示例在两端独立部署同一批准源码，未自动上传私有工作树。当前 checkout 使用目标机上已有且经批准的仓库和新目录。
- 保留 direct 与显式 relay。仅 direct 支持续传。计划 ready 代表依赖就绪，启动恢复需要另行审批。状态可能随时间失效，启动前重新验证。
- 示例使用 CPU、float64 和六角色合同。框架恢复由显式契约提供。未安装全局依赖，未使用 GPU 训练。设计、取舍和证据见 [ADR 004–007](../../docs/decisions/)。

## 4. 代码、环境、实验及 checkpoint 的关联方式

同一 Project 可有多个 binding。快照记录干净 Git 提交、配置内容哈希、解释器、系统、架构与指定包版本。A/B 的样例提交和配置完全相同。缺包、不可访问来源、目标版本变化和覆盖均在隔离测试中被拒绝。

Task 下按 spec 摘要去重并版本化 Experiment。参考组与迁移组使用不同任务。迁移组两个 Run 保持 Project、Task、Experiment 不变，通过 resumed_from_run_id 串联。manifest 绑定源 Run、实验、格式、步数、唯一入口、相对成员、角色、长度和摘要。成员沿用 Artifact，位置独立。实机修改成员后触发 SOURCE_CHANGED，测试也拒绝缺少优化器、重复成员和路径逃逸。

## 5. Managed Run、故障恢复及并行任务证据

A 提交启动意图，故意在远端接收启动后丢弃回执。事件为 pending → unknown（SSH_TIMEOUT）→ observed/running。复用原请求键对账，仅有一个 A Run。双机同期观测到 running，A 已第 2 步，B 尚无进度值。发起 CLI 退出后重新查询，两个独立日志和终态均为第 8 步、exit 0。另有本机进程退出 19、受限取消、缺证明和错误优化器摘要的负例。

实机在 move 已完成而 stage 尚未记账时以 73 退出控制器。新进程先 reconcile、再批准剩余步骤，仅一条 Transfer。撤销互访，限制控制器只访问 B 后，样例从第 1 步接到第 2 步。隔离负例在复制前移除唯一可用来源，计划记录 INPUT_UNAVAILABLE，执行返回 MIGRATION_BLOCKED。

## 6. 断点续传实测 · offset、发送字节、耗时、校验、本地占用

独立随机文件共 67,108,864 B。受控关闭源流，第一轮 1,355 ms。确认未发布、无活动写锁、临时长度 16,777,216 B。翻转首字节后返回 RESUME_PREFIX_MISMATCH。恢复测试字节并重新对账，双方验证前缀，接收方持锁再查。原 Transfer 第 2 次实际发送 **50,331,648 B**，耗时 **3,325 ms**。比从头传少发送 16,777,216 B，不含 SSH 协议开销。完成后重复 resume 幂等。

两端独立 sha256sum 与登记摘要均为 `e79ab93d9c1f05a394004f384bbbea6bbcfc5f79a5b3e6bb1f010ef0e299ddf0`。直传数据不经过控制器。项目、私有状态和归档复查未见完整测试实体。此轮未单独记录本地峰值或清理前的空间增量，不能推算精确峰值。

## 7. 跨服务器恢复 · step、优化器等状态、参考对照与误差

两端均使用 PyTorch 2.5.1+cu124 的 CPU 路径。单线程、seed 1977、128 条合成样本、batch 8、两层 MLP、Dropout、SGD momentum 0.9、StepLR。独立参考组跑满 100 个 optimizer steps。预设相等阈值为 0。

第一次正确加载了六组状态，最终 loss 和学习率相同，但模型与优化器摘要不同，**该轮失败**。为示例进程固定 CPU 计算路径，保持数据、步数、容差不变，随后两次不同 UUID 的实机复测均通过。未定位到唯一的底层算子，见 [ADR 007](../../docs/decisions/007-training.md)。

最后一轮 A 在 30 保存，直传 9,596 B，耗时 1,028 ms。撤销临时互访后，测试控制器显式访问 A 返回 RESOURCE_DENIED，B 独立复验目标副本并恢复。未实际关停 A。B 从 30 加载，第一次更新为 31，最终 100。模型、优化器、调度器、CPU RNG、global_step、数据游标在加载时与源片段六项相同，最终与连续对照六项相同。

| 指标 | 连续 100 步 | A 30 + B 70 | 差异 |
| --- | --- | --- | --- |
| 最后一步 loss | 0.24377945471631238 | 0.24377945471631238 | 0 |
| 学习率 | 0.0027249052503906246 | 0.0027249052503906246 | 0 |
| 模型摘要前 12 位 | deff16bb97d5 | deff16bb97d5 | 完整 SHA-256 一致 |
| 优化器摘要前 12 位 | 0443d6ecfdfa | 0443d6ecfdfa | 完整 SHA-256 一致 |

[JSON](phase02.json) 中 real_training 保存完整的合成状态摘要。迁移组交接经多个新进程分别解引用，含两条运行和两个已核验位置，排除参考组。私有项目视图合计三条成功记录。清理后冷安装 CLI 重读时两个位置均 missing，集合 unavailable，历史 resume_validation 仍为 verified。

## 8. 全部测试矩阵

**18 PASS，0 FAIL，1 BLOCKED，1 NOT_RUN**。计数采用每项最终状态。首次失败及后续修正见第 7 节。[完整矩阵](phase02.json) 逐项记录对应提交、环境、前置、步骤、预期、实际、耗时口径、证据和清理。相同实验时段不能累加。

| ID | 范围 | 判定 | 依据 |
| --- | --- | --- | --- |
| P2-T01 | 基线 | PASS | 29 项原用例保留，最终两套各 45 项 |
| P2-T02 | DB | PASS | WAL、回滚、备份、关系与重复升级 |
| P2-T03 | 工作区 | PASS | 双机绑定和持久化 |
| P2-T04 | 代码 | PASS | 双机相同版本，隔离拒绝覆盖和漂移 |
| P2-T05 | 环境 | PASS | 指定解释器及缺包负例 |
| P2-T06 | 真实运行 | PASS | 进度、日志与退出证据 |
| P2-T07 | 启动幂等 | PASS | 丢失回执后原键对账 |
| P2-T08 | 运行断连 | PASS | 退出控制器后重观测 |
| P2-T09 | 集合 | PASS | 实机变更拒绝及契约负例 |
| P2-T10 | 续传 | PASS | 实机只补传 48 MiB |
| P2-T11 | 故障 | PASS | 实机坏前缀，隔离验证锁、冲突、空间及能力 |
| P2-T12 | 计划 | PASS | 中断后同一个 Transfer |
| P2-T13 | 迁移 | PASS | 禁止访问 A 后 B 复验 |
| P2-T14 | 真实训练 | PASS | 两轮精确一致 |
| P2-T15 | 无副本 | PASS | 隔离模拟准确阻塞 |
| P2-T16 | 并行 | PASS | 双机同期运行、独立结束 |
| P2-T17 | 进程交接 | PASS | 新 CLI 解引用及冷安装读回 |
| P2-T18 | 第二 Agent | NOT_RUN | 可选，未授权独立接力 |
| P2-T19 | 轻量与安全 | PASS | 受限扫描与撤销证据 |
| P2-T20 | wheel 复跑 | BLOCKED | 本机通过，原双机端口拒绝连接 |

Phase 01 的 T01–T16 历史矩阵见 [phase01.json](phase01.json)。按测试名称逐项比较 JUnit，原 29 项均在最终两轮通过。旧 T01–04 在本机复查安装、身份、幂等与持久化。T05–09 覆盖实机 A/B、A→B 拓扑、登记、直传与本地占用。T10–14 复核偏移续传、冲突、离线模拟、并行与崩溃。T15–16 复核安全与新进程交接。旧版反向互访与实机 relay 沿用历史记录，本次 relay 只在本机回归。详细映射在 phase01_regression。

## 9. 干净环境复现步骤、CLI 用例与部署前置条件

Linux，Python 3.11+，OpenSSH，Git。构建环境已装 pyproject.toml 指定的 setuptools、wheel 和支持 --python 的 pip。状态目录使用 0700。执行 [README](../../README.md) 的开发安装与测试后，在根目录执行以下命令。

```bash
umask 077
D=$(mktemp -d)
python -m pip wheel . --no-deps --no-build-isolation -w "$D/dist"
python -m venv --without-pip "$D/cold"
python -m pip --python "$D/cold/bin/python" install --no-index --no-deps "$D"/dist/*.whl
export PATH="$D/cold/bin:$PATH" YULONG_STATE_DIR="$D/state"
unset PYTHONPATH
yulong init --json
yulong doctor --json
python tests/e2e/local_cpu.py --python "$TORCH_PYTHON" --evidence "$D/local"
```

TORCH_PYTHON 为已有可信 CPU 环境的解释器绝对路径。本次 wheel SHA-256 为 `f3c0cf50aa206239c267e49c12c82cb9490297d1cdb8b5420768ae4300c41cbd`。空环境验证包路径、版本、init 与 doctor。测试工具由开发环境提供，显式指定 wheel 安装路径且 CLI 使用冷环境。单机双目录在 PyTorch 2.15.0+cpu 上真实训练 27,372 ms，与该版本自身对照一致。传输端点经模拟，临时合成 checkpoint 在本机生成后移除，不能用该项证明实机免落盘或跨版本相等。

双机需独立确认主机指纹、实例、受信别名和授权，确保 Python、PyTorch 及文件系统能力兼容。按[实机示例](../../examples/phase02_demo/README.md)运行，再查 [CLI](../../docs/CLI_REFERENCE.md)。P2-T20 的双机部分保持 BLOCKED，认证前拒绝不表明密码错误。

## 10. 权限、临时授权、远端目录清理及公开仓库脱敏核查

本阶段沿用已批准的本机认证和独立 SSH 信任文件。没有使用本机 sudo。受限互访使用强制命令、15 分钟有效期、目标白名单，遇已有授权文件拒绝覆盖。7 轮实机记录含 14 个目录清理后的不存在回执，5 次临时授权均有撤销记录。两条测试控制连接已关闭，未修改全局服务。原端口拒绝后未能进行新一轮在线巡检，清理结论依据各轮结束时的回执。

实机私有状态目录 0700，DB 0600，完整性和 FK 检查均正常。末次实机对项目、状态和专用临时目录扫描 2,550 个文件，核查同名及同长度文件摘要。另核查 Git 所有引用、索引、wheel 内文件和源码归档，未发现已知端点、设备身份、密钥头、常见令牌或完整测试载荷。扫描未覆盖整机所有目录，无法证明任何时刻都没有临时缓存。仓库当前为 public，Phase 01 私有描述仅反映首次同步时状态。第二阶段未推送。

## 11. 产品价值对照、限制、未完成事项与剩余风险

末次实机设置 1,938 ms，参考组 3,009 ms，片段与登记 4,001 ms，迁移 3,959 ms，独立恢复 4,320 ms，交接检查 369 ms，清理 699 ms。总计 18,295 ms，排除首次登录等待。脚本发起 35 次 CLI 调用，含轮询与有意拒绝的 A 探测。场景启动后无需人工介入。逻辑数据库由 237,568 增至 270,336 B，增加 32,768 B。清理前本地证据目录增加 1,655,323 B，包含 WAL、私有 CLI 日志与状态，不代表长期常驻体积。

人工 Git + SSH 对照 **NOT_RUN**。辅助脚本已准备，原端点不可用时没有开展该轮，不能给出人工耗时、遗漏或加速比例。工作区只比较声明的依赖；异构 GPU、任意框架自动恢复和广泛文件系统兼容性未验证。relay 不支持偏移续传。可信同 UID 与训练代码是必要前提。独立 Agent 接力未测。

## 12. 下一阶段建议、Agent Handoff、最终 Git commit

已测试代码提交为 `7f82b1f318cb1160afdca2fccf5686c27d257545`。S6 仅追加文档与脱敏证据，提交号用 `git log -1 --format=%H --grep='^S6: '` 解析，交付时另存私有 delivery.json。避免将报告提交误作已测试代码。

下一位 Agent 先读[机器交接](phase02-handoff.json)、[开发状态](../../docs/DEVELOPMENT_STATE.md)和[验证协议](../../docs/TEST_PROTOCOL.md)。优先恢复原实例可信连通性，使用现有 wheel 重跑 P2-T20，记录新会话、版本与清理结果。再做同规模 Git + SSH 对照。未来如获授权，仅共享最小 handoff 验证独立接力。没有实际实例和已验证副本时，保留阻塞结论。
