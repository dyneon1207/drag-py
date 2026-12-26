# Verification Report: route1-restricted-smoothing

## Summary

| Dimension | Status |
|---|---|
| Completeness | 10/10 tasks completed；实现方案 9.7.1 受限平滑阶段、硬约束投影、迭代上限、整边回退、横向扩宽与诊断字段均已实现 |
| Correctness | `pixi run test` 138 passed, 2 skipped；`pixi run compile` 通过；新增测试覆盖目标求解、固定真实节点、层内顺序、最小间距、回退、扩宽上限、报告字段与后置缩放重平滑 |
| Coherence | 与 `docs/openspec/changes/route1-restricted-smoothing/design.md` 及 `specs/route1-strict-layout/spec.md` 一致；独立审查未发现未解决 Critical/Important 问题 |

## Evidence

- 工作区：`E:\通风网络图\drag-py\.worktrees\route1-restricted-smoothing`，分支 `comet/route1-restricted-smoothing`，基线 `b91f7c4eb3bb09fcc8e8b8b655053d42c38d896b`。
- 新增 `positioning/RestrictedSmoothing.py`：实现内部线性/边界圆弧目标复用、加权二次目标求解、固定真实节点的层内保序投影、硬约束、20 轮投影预算、按层受影响边回退、全局一次性横向扩宽与逐边诊断。
- `FastAndSimplePositioning`、`ShapeAwareLayeringOptions`、`SugiyamaLayout` 接入平滑配置与后置横向缩放重平滑；平滑只修改虚拟节点横坐标并同步路径虚拟点。
- `Route1Validation` 与布局报告透传 `smoothing_status`、`smoothing_iterations`、`max_curvature_before`、`max_curvature_after`、`max_target_deviation`、`smoothing_fallback_reason`、原始/扩展后画布信息和平滑诊断。
- 独立审查共 4 轮：修复 3 个 Critical（有效层宽、逐层回退/预算、原始图幅诊断不被扩宽覆盖）和 3 个 Critical（`cycle_removed` 恢复顺序、反向路径匹配、组件报告同步）；最终复审 `0 Critical / 0 Important`。
- 新增测试 `test_route1_restricted_smoothing.py` 9 项全部通过；既有 `test_dummy_chain_arc_smoothness` 在后置缩放重平滑后通过。

## Issues by Priority

### CRITICAL

- 无。

### WARNING

- 无。

### SUGGESTION

- 后续可在真实样本上比较平滑前后的曲率、目标偏差和交叉变化，为方案 9.7.1 权重默认值补充调参记录。

## Accepted Deviations

- 默认平滑权重为 `w1=w2=w3=1.0`，最大迭代 20；均通过配置暴露，未增加额外自动调参。
- 固定图幅模式不扩宽；自适应模式扩宽受 `max_width_scale` 限制并保留原始/扩展后画布记录。
- 空间充足时目标椭圆宽度作为空间上限而非填充目标，不强制填满椭圆。

## Final Assessment

Ready for Verify guard and Archive. No Critical or Important issues remain.

## Check Results

<!-- comet-check-results -->

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| pixi run compile (route1-restricted-smoothing worktree) | passed | python -m compileall -q .; exit 0 |
| pixi run python -m pytest test_route1_restricted_smoothing.py -q | passed | 9 passed, 3 warnings |
| pixi run test (route1-restricted-smoothing worktree) | passed | 138 passed, 2 skipped, 3 warnings |
| 独立最终集成审查 | passed | 4 轮独立审查后 0 Critical / 0 Important；修复项已复验，测试通过 |

<!-- /comet-check-results -->
