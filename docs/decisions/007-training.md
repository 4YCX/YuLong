# ADR 007 · CPU 训练恢复验收协议

**Context**　传输一致不证明优化器或 RNG 恢复。两端可见相同 PyTorch 版本，GPU 不同。
**Options**　以确定性标准库训练为降级，或使用已有 PyTorch CPU 算子。采用后者，不修改运行环境。
**Decision**　固定 seed=1977，单线程 float64，合成 128 条样本，batch=8，两层 MLP、Dropout、SGD momentum=0.9、StepLR。A 上独立 100 步参考。迁移组 A 跑 30 步，B 仅加载自有已验证 checkpoint，weights_only=True，恢复后第一步为 31。对模型、优化器、调度器、CPU RNG、global_step 和 data_cursor 分别按递归值与 Tensor 原始字节取摘要。
**Consequences**　预先规定同版本本次实验六组摘要、最终 loss 和学习率必须完全相等，误差阈值 0。不同环境不保证此结论。任意项目须有自己的恢复协议。
**Evidence**　P2-T13/T14 通过实测后才可宣称成功。
**Status**　S5 测试前采纳。

**实测更新**　首轮正确加载六组状态，loss 与学习率一致，最终模型和优化器的摘要不等，判失败。保持零容差，在导入 torch 前仅为示例进程设置 MKL_CBWR=COMPATIBLE、ATEN_CPU_CAPABILITY=default、ONEDNN_MAX_CPU_ISA=SSE41。两个独立会话复测全部通过。未单独归因到任一指令集或库。
