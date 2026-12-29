# jc3 排序冲突反馈与求解轮次日志 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让多链传播冲突参与排序并触发定向重排，同时让联合定位每轮求解过程可诊断。

**Architecture:** 在现有 `PathOrdering` 完整候选评分中合并多链冲突计数，普通邻域停滞后仅对冲突链做定向坐标重排，失败仍走原回滚。`joint_positions` 只增加结构化求解记录，不改变模型和验收状态。

**Tech Stack:** Python 3.12、OR-Tools SCIP/GLOP、pytest、Pixi。

**Spec:** `docs/superpowers/specs/2026-12-29-jc3-ordering-feedback-solver-logging-design.md`

## Global Constraints

- 不放宽层序、凸性、节点圆避障、图幅或超时验收规则。
- `stable` 与 `round_limit` 不得记为已证明不可行。
- 保持 `OrderingScore` 字段和 `report()` 四元组格式不变。
- 保持现有 `PathOrdering.coordinate(paths, *, wide=False, endpoints=False)` 签名不变。
- 保持 `joint_positions(demands, chains, factors, minimum, limit, obstacles, deadline)` 签名不变。

## Review Focus

- 多链冲突必须同时影响 `score()` 与 `coordinate()`，避免最终分数和保存排列不一致。
- 定向重排只能处理 `propagation.chains` 对应长链，且失败必须恢复 incumbent。
- `round_limit` 只是预算耗尽，不得增加 `infeasible`。
- 求解失败或截止前没有解时，日志数值字段使用 `None`，不得读取无效 incumbent。
- CLI 对没有 `rounds` 的旧报告保持兼容。

---

### Task 1: 多链冲突进入完整评分

**Files:**
- Modify: `crossing/path_ordering.py`
- Test: `test_path_ordering.py`

**Interfaces:**
- Produces: `PathOrdering._complete_score(bounds, cross)`，返回带多链冲突计数的 `OrderingScore`；`PathOrdering.conflict_paths()` 返回当前传播报告对应的长链列表。

- [ ] 写测试：monkeypatch `propagate` 返回两条冲突链，断言完整评分比原评分增加两个 `infeasible`，`round_limit` 不增加。
- [ ] 运行新增测试并确认因当前评分忽略传播而失败。
- [ ] 实现 `_complete_score` 和 `conflict_paths`，让 `score()` 与 `coordinate()` 统一调用完整评分。
- [ ] 运行新增测试及 `test_equal_crossings_keep_better_order_and_fixed_ranks`，确认通过。

### Task 2: 冲突链定向重排与诊断

**Files:**
- Modify: `crossing/path_ordering.py`
- Modify: `layout/SugiyamaLayout.py`
- Test: `test_path_ordering.py`

**Interfaces:**
- Consumes: Task 1 的 `conflict_paths()` 和完整评分。
- Produces: `PathAwareOrdering.feedback_rounds`、`feedback_moves`、`feedback_chains`，并合并进 `path_ordering` 报告。

- [ ] 写测试：普通邻域均不改善且传播报告含冲突时，断言最后一次 `coordinate` 只收到冲突链，使用 `wide=True, endpoints=True`，反馈轮数为 1。
- [ ] 运行测试并确认因反馈路径不存在而失败。
- [ ] 在 VND 普通邻域之后、最终 `restore()` 之前插入一次冲突链重排；仅严格改善时沿用现有 incumbent 更新，否则回滚。
- [ ] 将反馈计数和目标链加入排序报告，运行排序相关测试。

### Task 3: SCIP 求解轮次日志与 CLI 展开

**Files:**
- Modify: `positioning/TurnConstrained.py`
- Modify: `main.py`
- Test: `test_convexity.py`

**Interfaces:**
- Produces: `joint_positions` 返回的 `info["rounds"]`，每项包含 `round/status/elapsed_ms/width/lower_bound/cuts_added`；`info["binary_choices"]`、`info["total_cuts_added"]`。

- [ ] 写测试：monkeypatch 避障函数首轮增加一条约束、次轮不再增加，断言日志有两轮、首轮 `cuts_added == 1`、总新增约束为 1。
- [ ] 运行测试并确认因缺少 `rounds` 而失败。
- [ ] 在每次 `Solve()` 后记录状态、累计耗时、有效 incumbent 数值和 `NumConstraints()` 差值；所有返回路径保留已有轮次。
- [ ] 在 V2 CLI 中逐条打印 `joint_round=<dict>`，使用 `.get("rounds", [])` 兼容旧报告。
- [ ] 运行 `test_convexity.py` 与相关定位测试。

### Task 4: 全量验证与 jc3 实跑

**Files:**
- Modify: `docs/开发方案-路线1.md`（仅补充实现口径和实际验证结果）

- [ ] 运行 `pixi run test`，预期全部通过。
- [ ] 运行 `pixi run compile`，预期通过。
- [ ] 使用 `--v2 测试数据/jc3.txt --cycle-removed` 出图，检查 `feedback_*` 和逐轮 `joint_round` 日志。
- [ ] 若 jc3 仍超时，保留 `conflicts=1` 并记录日志揭示的停滞轮次，不修改状态伪装通过。
