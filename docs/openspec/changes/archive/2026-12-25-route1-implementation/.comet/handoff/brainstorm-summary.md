# Design Brainstorm Summary：route1-implementation

## 已确认（来自 Open 阶段用户批准）

- 变更拆分：Supervisor Change `route1-implementation`，4 个 Child：`route1-entry-guards-and-canvas`、`route1-two-stage-capacity-spacing`、`route1-layering-routing-analysis`、`route1-scoring-experiments`。
- 推进方式：单会话，当前会话按依赖顺序逐项推进，每次一个 Child；每个 Child 分别提交、串行合并并逐项归档，父级最后整体验收。
- 工作区：独立 worktree `E:\通风网络图\drag-py\.worktrees\route1-implementation`，分支 `comet/route1-implementation`。
- 产物语言：zh-CN。
- 需求范围：`docs/开发方案-路线1.md` 第 9/10 节全部剩余工作包；10.2 暂不实现项明确排除。
- Open 产物：proposal.md、specs/route1-strict-layout/spec.md、design.md、tasks.md、children.yaml 已通过确认。

## 候选技术方案（待本次 Design 确认）

### 架构与流水线

固定流水线：排序 → 容量筛查 → 纵向 → 目标宽度 → 精确宽度 → 横向 → 布线 → 验证 → 候选排名。入口先做 DAG 守卫；含环严格拒绝，显式去环诊断模式标 `strict_direction_valid=false`。

### 关键取舍（与 design.md D1-D8 一致）

- D2 入口守卫放在 `layout/SugiyamaLayout.py` 显式路线Ⅰ配置，不改变默认布局器；不依赖 `ShapeAwareLayering` 内部检查覆盖顶层入口。
- D3 画布配置区分固定评测 `W×H`/宽高比二分与出图自适应扩宽记录；多分量在全局层坐标系统一处理，不支持时输出不可评估诊断，不逐分量拼接。
- D4 两阶段容量：`D_k` 只做纵向初筛，`R_k` 在布线前做精确检查；端点保护区独立记录 `endpoint_capacity`；内部层超限返回 `HORIZONTAL_OVERFLOW`；失败结构化反馈候选管理器。
- D5 新增独立横向模块（建议 `positioning/TargetEllipseSpacingOptimizer.py`）承担目标椭圆间距、自然留白和诊断；不修改层号/排序/虚拟节点顺序；虚拟节点重排迁回排序阶段。
- D6 快速双层交叉计数独立模块；候选区域 `F(u) ∩ B(v)` 在展开 DAG 实现；`Route1Analysis.boundary_paths()` 扩展局部/多源多汇/超级源汇/左右标记/回退原因；定位器拆出边界弧线目标与内部线性目标接口。
- D7 候选管理器统一按布线后实际几何执行唯一 `J1..J7` 词典序，记录失败阶段、回退原因与排序布线前后目标分项；利用率仅诊断，不奖励填满。
- D8 结果对象覆盖文档第 5、8.9 节字段；`route1_experiments` I-A~I-H 固定同一图幅/字号/节点尺寸/排序器/布线器；小图 MILP/MIQP 基准明确非全局最优边界。

### 技术可行性核对

- 现有依赖含 `ortools`、`cairo`、`cairosvg`、`numpy`、`networkx`；求解与文字测量不需要新增第三方依赖。
- 现有模块已具备 `layer_capacity_model`、`vertical_y_bounds`、`min_guaranteed_gap`、`nonuniform_layer_y`、`effective_layer_width`、`_record_horizontal_diagnostics`、`boundary_paths`、`solve_fixed_layer_milp` 等基础，按 design.md 增量扩展。
- 不确定项按契约显式诊断：真实标签测量不可用时标注“标签未验证”；全局多分量暂不支持时输出不可评估诊断。

## 待确认事项

- 无新增设计决策冲突；需用户通过 Design Wait 确认本次候选方案（proposalHash 以 `comet state propose-design` 返回为准）。

## 已确认（Design 阶段）

- 用户已批准候选方案，proposalHash `a43837754c44e2831505c1e5433c9579e9fababc87ae62d1ebdf7bdf05e9c4cc`。
- 唯一 Design Doc：`docs/openspec/changes/route1-implementation/design.md`，已添加 `comet_change: route1-implementation`、`role: technical-design`、`canonical_spec: openspec` frontmatter。
