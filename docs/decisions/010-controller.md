# ADR 010 · 派发和容量

**Context** 控制器、GUI 或 CLI 可同时操作同一私有库。断开回执不证明训练未运行。
**Options** 基于超时的新请求会重复启动。独立守护进程增加安装和权限成本。
**Decision** 明确激活后每轮按 execution 使用 Linux flock，持久记录 owner、generation 与最近 tick。锁随进程释放。事务内按全局资源和工作流并发上限写 attempt、request_id 与 reservation。同一实验同时只保留一个调度 attempt。每 worker 独立短连接。远端操作在事务外。先按原键查 Run，已写 Run 只重观测，未知保持槽位。无 Run 时依赖先提交 Run 再 SSH 的不变量，仅原 intent 可继续。确认终态或确认派发前被拒绝才释放。人工门控独立留证。
**Consequences** 现有 CLI 直接 managed 使用计数纳入容量，对已保留槽位冲突拒绝。未经过调度器的 CLI 进程之间仍可自行并发，外部程序只计声明值。预算不代表 GPU 独占。未知状态可能需人工核实。
**Evidence** 本机双项目竞态、强制中断、重复 claim 与受管取消通过。双机丢回执重查、禁访保留、pause、continue、取消、真实退出 19 后重试共 6 Run，14,859 ms，目录已清理。
**Status** S2 采纳。
