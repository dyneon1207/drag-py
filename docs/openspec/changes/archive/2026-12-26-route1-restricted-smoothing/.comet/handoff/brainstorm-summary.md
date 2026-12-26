# Brainstorm 摘要（候选）

## 目标与背景

路线Ⅰ研究方案 9.7.1 要求现有横向优化后增加受限平滑阶段。现有代码已在 `FastAndSimplePositioning.apply_target_layer_widths` 中完成目标宽度分配和 `lexicographic_optimize`，并已通过 `ChainTargets.compute_chain_targets` 生成内部线性目标和边界圆弧目标；`Route1Validation` 也已统计 `dummy_chain_curvature` 和 `dummy_chain_target_deviation`。缺口是独立的虚拟节点平滑求解、固定真实节点的硬约束投影、整边回退、全局一次性横向扩宽，以及 9.7.1 要求的完整平滑诊断字段。

## 方案比较

### 方案 A：在 `FastAndSimplePositioning.py` 内直接追加平滑逻辑

- 优点：改动集中，调用点最少。
- 缺点：该文件已超过 1600 行；约束投影、回退和扩宽难以独立测试，继续堆叠会扩大维护成本。
- 结论：不选。

### 方案 B：新增独立 `positioning/RestrictedSmoothing.py`

- 优点：目标求解、层内投影、回退和诊断独立可测；主定位器只负责调用和传递配置；不新增依赖；与现有 `ChainTargets`、`HorizontalDiagnostics` 和 `Route1Validation` 结构一致。
- 缺点：需要增加模块导出和配置透传，改动文件略多。
- 结论：推荐并采用。

### 方案 C：逐边独立平滑后再逐边裁剪

- 优点：实现最直接，计算量小。
- 缺点：同一层多条虚拟节点和固定真实节点互相耦合，逐边裁剪不能保证全局顺序和最小间距，也无法处理跨边冲突。
- 结论：不选。

## 采用的候选方案

- 新增 `positioning/RestrictedSmoothing.py`，在现有 `lexicographic_optimize` 之后、`_record_horizontal_diagnostics` 之前执行。
- 复用 `compute_chain_targets` 生成的线性/圆弧目标；真实端点固定，目标在平滑期间不变。
- 每条长边以目标偏差平方、二阶差分平方、相对平滑前位移平方的加权和为目标，默认权重 `w1=w2=w3=1.0`，使用纯 Python 小规模线性求解。
- 先逐边求解，再按层做固定真实节点的保序投影，强制层内顺序、最小间距、节点/标签不穿越和画布范围；最多 20 轮迭代，不收敛或不可行时整条边回退并记录原因。
- 需要时按全局约束一次性横向扩宽，固定图幅不扩宽，自适应/宽高比模式受 `max_width_scale` 限制，并保留原始和扩展后画布记录。
- `FastAndSimplePositioning`、`ShapeAwareLayeringOptions`、`SugiyamaLayout` 增加平滑开关、权重和迭代上限配置；`Route1Validation` 透传必需诊断字段。

## 取舍与风险

- 固定真实节点可能使同层可用空间不足：投影只在可行区间调整虚拟节点，确实不可行时整边回退，不回滚其他边。
- 几何穿透检查可能触发较多回退：先做精确层内投影再复核几何，失败只影响对应边。
- 扩宽可能掩盖原始图幅冲突：固定图幅禁止扩宽；自适应扩宽保留原始与扩展后画布，验收仍基于原始图幅。
- 默认权重可能影响平滑强度：权重可配置，测试覆盖不同权重下的硬约束和回退。

## Spec Patch

无新增 Spec Patch。Open 阶段已创建并获确认的 delta spec `specs/route1-strict-layout/spec.md` 已覆盖真实节点与顺序不变、链目标与目标函数、硬约束与回退、画布扩宽与诊断字段；本轮 Design 不修改该 delta spec。
