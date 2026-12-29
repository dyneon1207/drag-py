# jc3 排序冲突反馈与求解轮次日志设计

## 目标

在不放宽层序、凸性、节点圆避障和超时验收规则的前提下：

1. 让多链区间传播冲突参与排序候选评价，并在普通邻域停滞后对冲突链执行一次定向重排。
2. 记录 `joint_positions` 每轮 SCIP 求解状态、耗时、宽度、下界和新增避障约束数，并在 CLI 日志中展开。

## 已确认背景

jc3 首轮凸性 MILP 可求得最优宽度，但后续避障重解超时。延长超时、固定首轮凸向、扩大图幅和首个可行解优先均已验证不能单独解决问题。排序阶段已经计算多链 `propagation`，但只写诊断、不参与 `OrderingScore`。

## 方案选择

- 采用“完整候选评分 + 停滞后的冲突链定向重排”：改动集中在现有排序流程，保留所有候选回滚。
- 不逐候选调用完整联合 MILP：成本过高，且超出本次范围。
- 不修改求解器超时、图幅或验收状态：避免把未验证结果误判为成功。
- 求解日志采用结构化字典附加到 `joint` 报告，CLI 逐轮输出；不改变求解过程。

## 实现约定

- `PathOrdering.score()` 与 `coordinate()` 使用同一口径：传播状态为 `conflict` 时，把报告中的冲突链数量计入 `OrderingScore.infeasible`；`stable` 和 `round_limit` 不伪记为不可行。
- 普通邻域均不能改善 incumbent 时，只针对 `propagation.chains` 对应长链执行 `wide=True, endpoints=True` 的坐标重排。只有完整评分严格改善才保留，否则沿用现有 `restore()`。
- 记录排序反馈轮数、移动次数和最后目标链，纳入 `path_ordering` 报告。
- `joint_positions` 的 `rounds` 每项记录 `round`、`status`、`elapsed_ms`、`width`、`lower_bound`、`cuts_added`；模型级补充 `binary_choices` 和 `total_cuts_added`。
- `main.py --v2` 将上述求解轮次逐条打印为 `joint_round=...`。

## 验收

- 新增回归测试证明：多链冲突会提高完整评分；反馈阶段只处理冲突链；求解日志能记录至少一次新增约束及后续重解。
- 现有排序分数与最终排列保持一致，原回滚测试不回归。
- 运行相关 pytest、完整测试及 jc3 出图。jc3 若仍超时，必须如实保留冲突，不宣称本改动保证求解成功。
