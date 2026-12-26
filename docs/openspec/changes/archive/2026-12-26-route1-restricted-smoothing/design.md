---
comet_change: route1-restricted-smoothing
role: technical-design
canonical_spec: openspec
archived-with: 2026-12-26-route1-restricted-smoothing
status: final
---

# Design

## Context

路线Ⅰ现有横向流程位于 `FastAndSimplePositioning.apply_target_layer_widths`：先按目标椭圆宽度和最小间距分配每层对象坐标，再在 `optimize_horizontal` 开启时运行 `lexicographic_optimize`，随后记录 `horizontal_diagnostics`。`ChainTargets` 已能生成内部链线性目标和边界链圆弧目标；`Route1Validation` 已能从链诊断计算 `dummy_chain_curvature` 和 `dummy_chain_target_deviation`。

缺口在于横向优化后没有独立的受限平滑阶段，也没有只移动虚拟节点的投影、整边回退、全局一次性扩宽和方案 9.7.1 要求的完整字段。参见 `proposal.md` 与本次 delta spec。

## Goals / Non-Goals

**Goals:**

- 在现有横向优化结束后执行受限平滑，只改变虚拟节点横坐标。
- 复用现有链目标语义，按目标偏差平方、二阶差分平方和位移平方的加权目标求解。
- 用固定真实节点的全局投影保证层内顺序、最小间距、无穿越和画布范围。
- 支持整边回退、最多 20 轮迭代、全局一次性横向扩宽和完整平滑诊断。

**Non-Goals:**

- 不改变真实节点横坐标、任何节点纵坐标、层号和层内排序。
- 不修改布线器、排序器、七级词典序目标或其他路线。
- 不把宽度利用率作为优化目标，也不强制填满椭圆。
- 不改变固定图幅评测的验收口径。

## Decisions

### 1. 独立平滑模块与调用位置

新增 `positioning/RestrictedSmoothing.py`，提供受限平滑优化器和诊断结构，由 `FastAndSimplePositioning` 在 `lexicographic_optimize` 之后、`_record_horizontal_diagnostics` 之前调用。平滑目录独立于布局类，便于直接测试目标求解、投影和回退。

`FastAndSimplePositioning` 增加可选配置：`enable_smoothing`（默认开启）、`smoothing_w1/w2/w3`（默认均为 `1.0`）、`smoothing_max_iterations`（默认 `20`）。权重必须为非负数，迭代上限必须为正整数。`ShapeAwareLayeringOptions` 暴露同名字段，并由 `SugiyamaLayout` 传递，保持默认布局只在路线Ⅰ横向优化启用时生效。

备选方案是把平滑逻辑继续堆叠在 `FastAndSimplePositioning.py` 内。该文件已超过 1600 行，拆出模块更容易验证约束和回退，且不增加依赖。

### 2. 目标生成与二次目标求解

复用 `ChainTargets.compute_chain_targets` 作为唯一目标来源：真实端点横坐标在平滑阶段固定，因此内部链的线性目标和边界链的圆弧目标在平滑期间保持不变。每条长边的变量是该边虚拟节点横坐标序列 `x_1..x_m`，真实端点为固定边界值。

目标函数：

```text
J_e = w1 * sum_i (x_i - target_i)^2
    + w2 * sum_i (second_difference_i)^2
    + w3 * sum_i (x_i - x_old_i)^2
```

二阶差分按包含两个固定真实端点在内的链路计算。每条边的无约束最优解是小型对称半正定线性方程组，使用模块内纯 Python 线性求解，不引入新依赖。位移项相对平滑前坐标固定，防止平滑无界漂移。

### 3. 硬约束与全局投影

硬约束按词典序处理，不把穿越、顺序或间距写成软惩罚：

1. 不穿越节点或标签；
2. 保持层内顺序；
3. 相邻对象中心满足 `x_{k+1} - x_k >= (q_k + q_{k+1})/2 + d_min`；
4. 虚拟节点保持在当前有效画布和层边界内。

全局投影在每一层内进行。先把顺序和最小间距约束变换为累计偏移后的单调约束，再以真实节点为固定锚点，对每段连续虚拟节点执行带上下界的保序回归投影；真实节点坐标不参与移动。投影后复用现有几何穿透检查核对线段是否穿越真实节点或标签占用；若被投影改动导致穿透，则拒绝该边候选并记录原因。

每条边先独立求解，再执行所有层的全局投影，重复迭代直到坐标收敛或达到 20 轮上限。只有所有轮次都不能满足硬约束时，整条边才回退到平滑前坐标，其他成功边保留结果。

备选方案是只做逐边裁剪。该方案无法处理同一层多条虚拟节点和真实节点固定带来的层内耦合，因此不采用。

### 4. 画布横向扩宽

平滑阶段只在全局约束需要时扩宽横向画布。扩宽量由所有层的全局需求一次性计算，不按边逐条扩张。固定图幅模式不扩宽；自适应和宽高比模式把扩宽倍率限制在 `max_width_scale` 内，并以现有 `canvas_diagnostics.original_canvas` 为原始图幅记录原始与扩展后画布。扩宽后按相同比例更新内部层目标和有效边界，再重新执行一次全局投影。

扩宽只影响横向宽度，不改动纵坐标、层数或最小层距。验收继续保留原始图幅超限信息，不用扩宽结果替代原始图幅判定。

### 5. 诊断字段和报告透传

`FastAndSimplePositioning.smoothing_diagnostics` 保存平滑结果，`horizontal_diagnostics` 内嵌同一份摘要；`Route1Validation` 将字段透传到路线Ⅰ报告顶层。必需字段：

- `smoothing_status`：`applied`、`partial_fallback`、`fallback` 或 `skipped`；
- `smoothing_iterations`：实际迭代轮数，最大 20；
- `max_curvature_before` / `max_curvature_after`：平滑前后所有虚拟链的最大绝对二阶差分；
- `max_target_deviation`：平滑后虚拟节点相对链目标的最大绝对偏差；
- `smoothing_fallback_reason`：无回退时为 `None`，有回退时记录边和原因；
- `smoothing_original_canvas` / `smoothing_expanded_canvas`：初始和扩展后的横向画布信息。

同时保留逐边诊断，记录链端点、是否回退、迭代轮数、曲率和目标偏差，便于复算。

## Risks / Trade-offs

- [固定真实节点使同层可用空间受限] → 投影只在可行区间内调整虚拟节点；空间确实不足时整边回退并保留原布局与原因。
- [穿透检查导致较多回退] → 先做精确层内投影，再用几何检查确认；失败只影响对应边，不回滚其他边。
- [扩宽掩盖原始图幅冲突] → 固定图幅禁止扩宽；自适应扩宽同时保留原始和扩展后画布，验收仍看原始图幅。
- [权重默认值影响平滑强度] → 默认三项权重均为 `1.0` 且暴露配置；测试覆盖不同权重仍满足硬约束和回退规则。
- [迭代不收敛] → 硬性 20 轮上限和收敛阈值，达到上限仍违反约束时整边回退，不无限循环。
