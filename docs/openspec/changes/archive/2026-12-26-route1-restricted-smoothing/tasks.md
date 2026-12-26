# Tasks

## 1. 受限平滑核心模块

- [x] 1.1 新建 `positioning/RestrictedSmoothing.py`，实现虚拟链线性/圆弧目标复用、加权二次目标求解和逐边诊断；用 `test_route1_restricted_smoothing.py` 验证内部链与边界链目标及三类惩罚项参与求解 <!-- comet-task:a3a746cb-746b-4421-be2f-b1b2636c80a7 -->
- [x] 1.2 实现固定真实节点的层内全局投影，满足层内顺序、最小横向间距、节点/标签不穿越和画布范围；用单元测试验证真实节点不动且硬约束成立 <!-- comet-task:37ae27cc-c42d-45e1-895a-66e9deb005ef -->
- [x] 1.3 实现最多 20 轮迭代、约束不可行时整边回退并记录原因，以及按全局需求一次性计算且受 `max_width_scale` 限制的横向扩宽；用单元测试验证据此产生的状态、回退原因、迭代次数和画布信息 <!-- comet-task:1a796f78-0173-495d-a52b-2301673e0e26 -->
- [x] 1.4 在 `positioning/__init__.py` 导出平滑模块公开接口，并运行新增测试确认导入和核心行为通过 <!-- comet-task:06584fdb-42f2-4792-b62a-fcf9b483bc97 -->

## 2. 接入路线Ⅰ横向流程与配置

- [x] 2.1 在 `FastAndSimplePositioning` 增加平滑开关、`w1/w2/w3` 权重和迭代上限配置，并在现有横向优化后调用平滑阶段；用测试验证默认配置和非法配置校验 <!-- comet-task:9d618139-892b-4fca-9dad-0fc3fbda4927 -->
- [x] 2.2 在 `ShapeAwareLayeringOptions` 增加对应配置并在 `SugiyamaLayout` 传递到定位器；用现有布局测试和新增配置测试验证默认布局兼容 <!-- comet-task:3592d768-2357-4335-833f-b7dce068b785 -->
- [x] 2.3 确保平滑阶段只改变虚拟节点横坐标，保持真实节点横坐标、纵坐标、层号和层内顺序；用回归测试验证坐标、层号、顺序及严格向上关系不变 <!-- comet-task:8dfb0571-ada4-442f-83d8-b4891d6dd0a3 -->

## 3. 诊断透传与集成验证

- [x] 3.1 将 `smoothing_status`、`smoothing_iterations`、`max_curvature_before`、`max_curvature_after`、`max_target_deviation`、`smoothing_fallback_reason` 及原始/扩展后画布信息写入 `smoothing_diagnostics`、`horizontal_diagnostics` 和路线Ⅰ报告顶层；用报告字段测试验证 <!-- comet-task:a22cea43-eb60-4842-bccd-ba7fe5f820cb -->
- [x] 3.2 验证自适应扩宽不替代固定图幅原始图幅验收，并保留原始和扩展后画布、触发层及平滑诊断；用固定与自适应画布测试验证 <!-- comet-task:a6f8ab00-1644-4653-88f0-5fcef421f4dc -->
- [x] 3.3 运行 `pixi run test` 和 `pixi run compile`，确认新旧测试及语法检查全部通过 <!-- comet-task:7c585726-91e9-40c5-9217-0ec85ba63642 -->
