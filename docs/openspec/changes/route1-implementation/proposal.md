# Proposal

## Why

`docs/开发方案-路线1.md` 已统一路线Ⅰ的方向约束、容量口径、图幅模式、横向模块职责、唯一词典序目标和验收输出，但第 9、10 节列出的多数工作包仍处于部分实现或未实现状态。当前代码仍缺少严格 DAG 守卫、含环诊断模式、两阶段容量校验、端点保护区、真实标签验证、全局多分量处理、快速交叉计数、候选区域与边界通路、统一词典序评分及完整实验归档，无法按路线Ⅰ口径验收。

## What Changes

- 入口与画布基础：严格 DAG 前置校验、含环环诊断与显式去环诊断模式、全局多连通分量处理或不可评估诊断、固定图幅评测与自适应扩宽记录、真实标签测量与“标签未验证”标注。
- 容量与横向模块：`D_k` 初筛和 `R_k` 精确校验两阶段、端点保护区与 `endpoint_capacity`、新增 `TargetEllipseSpacingOptimizer`、最小/偏好/最大间距与自然留白、横向阶段不交换节点或虚拟节点、虚拟节点重排迁回排序阶段。
- 分层与布线分析：最长路径层号接入主流程、双层交叉快速计数、展开 DAG 上正反向候选区域 `F(u) ∩ B(v)`、局部与多源多汇边界通路及左右标记和回退原因、轮廓弧线目标接入定位器。
- 评分与验收：按布线后实际几何指标执行唯一七级词典序锁定与比较、候选失败阶段/回退原因记录、统一结果字段、`I-A` 至 `I-H` 实验补齐、小图统一 MILP/MIQP 基准。
- 以 Supervisor Change `route1-implementation` 统筹 4 个 Child Change：`route1-entry-guards-and-canvas`、`route1-two-stage-capacity-spacing`、`route1-layering-routing-analysis`、`route1-scoring-experiments`。各 Child 分别生成 OpenSpec 产物、实施、验证、提交并串行合并归档；父级负责整体验收和正式规格发布。
- 不在本次实现共享真实节点拆分、大图完整联合 MILP/MIQP 全局最优、默认启用鸭蛋形参数 `eta`、用利用率替代实际几何验证。

## Capabilities

### New Capabilities

- `route1-strict-layout`: 路线Ⅰ严格方向布局的输入守卫、分层与容量校验、目标图幅横向定位、排序布线分析、词典序候选评分和诊断输出契约。

### Modified Capabilities

- 无。

## Impact

- 影响模块：`layout/SugiyamaLayout.py`、`layout/Route1Validation.py`、`layering/ShapeAwareLayering.py`、`layering/Route1Analysis.py`、`positioning/FastAndSimplePositioning.py`、`crossing/`、`router/`、`route1_experiments.py` 及根目录测试。
- 影响公开行为：布局入口新增严格 DAG 与分区诊断字段；路线Ⅰ结果新增容量、端点、图幅、候选失败与目标分项字段；评测固定图幅模式与出图自适应模式分离。
- 不引入新第三方依赖，沿用 Pixi 环境与现有相对根目录导入约定。
