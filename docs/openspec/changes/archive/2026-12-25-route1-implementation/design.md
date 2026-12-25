---
comet_change: route1-implementation
role: technical-design
canonical_spec: openspec
archived-with: 2026-12-25-route1-implementation
status: final
---

# Design

## Context

见 `proposal.md` 的 Why 与 `specs/route1-strict-layout/spec.md`。当前代码已有 `ShapeAwareLayering` 的 DAG/最长路径/层号界辅助逻辑、`Route1Analysis.boundary_paths()` 与 `solve_fixed_layer_milp()`、`FastAndSimplePositioning.lexicographic_optimize()`、`Route1Validation`、`route1_experiments`，但入口守卫、两阶段容量、真实标签、全局多分量、快速交叉计数、候选区域与统一评分分散且未串成严格路线Ⅰ流水线。本次采用 Supervisor Change 拆分，降低单次变更风险并保留独立验收点。

## Goals / Non-Goals

**Goals:**

- 把路线Ⅰ严格流水线串成可复现、可诊断的端到端路径：排序 → 容量筛查 → 纵向 → 目标宽度 → 精确宽度 → 横向 → 布线 → 验证 → 词典序排名。
- 明确每个 Stage 的输入输出与失败反馈边界，使横向模块、排序阶段、候选管理器职责不交叉。
- 让结果字段与实验归档可直接支撑文档第 5、6、7、8、10 节验收。

**Non-Goals:**

- 不实现共享真实节点拆分；大图不直接求统一 MILP/MIQP 全局最优；鸭蛋形 `eta` 不默认启用；不以利用率替代实际几何验证。
- 父级不重复定义 Child Change 的详细实施任务；Child 在各自 OpenSpec 产物中细化自己的设计与任务。

## Decisions

### D1. Supervisor 拆分与依赖顺序

拆为 4 个 Child Change：

1. `route1-entry-guards-and-canvas`：入口守卫、全局多分量、画布/扩宽记录、真实标签测量与未验证标注。
2. `route1-two-stage-capacity-spacing`：两阶段容量、端点保护区、横向目标椭圆间距模块、间距上限与虚拟节点重排迁回。依赖 Child 1。
3. `route1-layering-routing-analysis`：最长路径接入、快速交叉计数、候选区域、边界通路、轮廓目标。
4. `route1-scoring-experiments`：统一词典序评分、候选回退、结果字段、I-A~I-H 实验、小图 MILP/MIQP 基准。依赖 1、2、3。

父级在集成 worktree 统筹；每个 Child 分别提交、串行合并并逐项归档，父级最后做整体验收。选择该拆分因为入口/画布、容量/横向、图分析、评分/实验四块可独立验证，且依赖关系清晰。替代方案（单 change）会让任务清单和 diff 过大，独立验收与回退困难。

### D2. 入口守卫与诊断模式

在 `layout/SugiyamaLayout.py` 提供显式路线Ⅰ运行模式/配置，而不是改变默认布局器。入口先验证 DAG 并收集环诊断；含环时严格路线Ⅰ返回诊断并拒绝验收。显式去环诊断模式保留 `strict_direction_valid=false` 标记和去环信息，不修改原始边方向。基线直接注入最长路径层号与 `h_min=D+1`，源点/汇点固定端点层，孤立节点单独记录。

替代方案：继续依赖 `ShapeAwareLayering` 内部 DAG 检查。问题在于顶层演示入口和 `process_subgraph` 仍可能对环图走默认流程，无法保证严格验收拒绝语义。

### D3. 图幅配置与全局多分量

新增画布配置值对象区分：

- 固定评测模式：显式 `W×H`，或固定宽高比 + 二分搜索 `H`；
- 出图自适应模式：记录 `original_canvas`、`expanded_canvas`、`width_expansion_trigger_layer`、`pre_expansion_overflow`。

多连通分量统一在全局 `Hierarchy`/全局层坐标系内处理；若某阶段实现暂不支持，返回明确不可评估诊断，不逐分量拟合后拼接。横向容量与轮廓计算只使用全局图幅。

### D4. 两阶段容量与流水线边界

流水线固定为：`ordering → D_k 初筛 → 纵向求解 → 目标宽度 A_k → 精确需求宽度 R_k → 横向坐标 → 布线 → 几何验证 → 候选排名`。

`D_k` 只做纵向初筛，`R_k` 用真实对象宽度加标签和边预留做精确检查，且必须在实际布线前运行。端点层使用端点保护区口径并单独记录 `endpoint_capacity`；内部层精确检查失败返回 `HORIZONTAL_OVERFLOW`。`R_k` 失败、横向失败或布线失败都作为结构化候选失败反馈给候选管理器，由后者尝试其他排序、纵坐标或合法层号。

替代方案：把容量检查放在布线后或允许横向模块调整层号。这样会混淆职责且无法在布线前发现部分容量冲突，因此不采用。

### D5. 目标椭圆横向间距模块

新增独立模块（建议 `positioning/TargetEllipseSpacingOptimizer.py`），输入 `LayerAssignment`、`VerticalCoordinates`、`LayerOrdering`、`NodeGeometry`、`LabelGeometry`、`DummyPositions`、`CanvasConfig`、`SpacingConfig`，输出横向坐标、目标/需求/占用宽度、利用率、间距、超限和诊断。

- 有效宽度 `q = max(node_width, label_width, arrow_reserve_width)`；
- 目标宽度仅指内部层标准椭圆 `A_k`，端点层为 `R_k`；
- 权重函数独立实现，默认均匀分配；
- 每个对象间距先取 `min_gap`，超过 `preferred_gap`/`max_gap` 后保留自然留白，允许整层平移居中；
- 横向模块不交换节点或虚拟节点；需要虚拟节点重排时回排序阶段。

替代方案：继续扩展 `FastAndSimplePositioning` 内部逻辑。拆分模块更便于单测、诊断输出和约束固定，也避免定位器继续承担排序职责。

### D6. 分析算法接口

- 快速双层交叉计数新增独立模块：按源/目标顺序基数排序边，目标端点序列用归并排序或树状数组统计逆序对，处理同源、同目标、虚拟节点并列；与穷举计数对齐测试。
- 正反向候选区域在长边展开后的 DAG 上实现 `F(u) ∩ B(v)`，记录嵌套区域与左右候选。
- 边界通路扩展 `Route1Analysis.boundary_paths()`：支持局部区域、多源多汇超级源/超级汇、左右标记、无候选软惩罚和 `boundary_fallback_reason`；保留原有单源汇接口。
- 定位器拆出边界弧线目标与内部线性目标接口；真实节点保持锚点，虚拟节点接受目标偏差与平滑惩罚；虚拟节点相邻交换迁回排序阶段。

### D7. 统一词典序评分与候选管理器

候选管理器以当前研究方案 9.7 / 开发方案第 4 节的唯一七级 `J1..J7` 在排序、定位、布线后按实际几何指标评分，前一级锁定后比较下一级。候选记录 `failure_stage`、`failure_reason`、`fallback_reason`、`boundary_fallback_reason`、`objective_submetrics_before_order`、`objective_submetrics_after_route`。层宽近似只用于筛选，不参与最终排名；利用率只记录诊断，不奖励填满椭圆。

替代方案：保留现有局部评分函数拼接。现有函数未区分排序前/布线后且缺少统一锁定规则，无法保证文档要求的唯一词典序。

### D8. 结果契约与实验框架

统一结果对象覆盖文档第 5、8.9 节全部字段，并保留 `endpoint_capacity_mode`、原始/扩宽图幅记录、层目标/需求/占用宽度和候选失败信息。`route1_experiments.py` 的 `experiment_a` 至 `experiment_h` 统一使用同一固定图幅、字号、节点尺寸、排序器与布线器，输出可序列化归档；不可行结果也保存失败阶段和原因。小图 MILP/MIQP 基准复用现有求解依赖，只在小图上运行并声明非全局最优边界。

## Risks / Trade-offs

- [四个 Child 跨模块修改可能产生接口不一致] → 在父级设计固定结果字段与流水线阶段名，Child 按依赖串行合并，父级集成验收运行全量测试与固定图幅实验。
- [全局多分量与真实标签可能受现有绘制/字体环境限制] → 不支持时输出明确“不可评估”或“标签未验证”诊断，不用局部拟合或节点宽度冒充成功。
- [严格的词典序评分会增加运行时间] → 仅在小图候选和实验做完整评分；大图沿用候选数量配置化和分层筛选，记录排序和布线后分项。
- [小图 MILP/MIQP 基准可能被误读为全局最优] → 结果与文档明确写入仅小图基准且不表述为统一模型全局最优解。
- [实验输出可能污染仓库] → 归档数据放在约定的输出目录/产物中，测试只断言结构和关键指标，不提交临时生成物。

## Migration Plan

本次为新 capability 与现有模块增量改造，无数据迁移。实现按 Child 1 →（Child 3 可并行）→ Child 2 → Child 4 串行合并；每个 Child 通过自身验证和独立审查后合入父级集成分支，全部完成后父级执行整体验收、`pixi run test` 和实验回归。若某 Child 阻塞，保留其余已合并成果并记录未完成范围，不跳过父级验收。
