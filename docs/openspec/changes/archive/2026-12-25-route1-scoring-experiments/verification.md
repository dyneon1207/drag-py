# route1-scoring-experiments

Supervisor · route1-implementation

## builder · pass

实现唯一 J1..J7 词典序评分与候选管理器（失败阶段/回退原因/排序布线前后目标分项）、补齐结果字段契约、固定画布/字号/节点尺寸/排序器/布线器的 I-A..I-H 归档、可复现小图 MILP 基准并声明非全局最优限制。
0968eb97f6162ee9b87d8181e17092df839db67d
- pixi run test (child worktree) · passed · 125 passed, 2 skipped, 3 warnings；新增 test_route1_scoring_experiments.py 6 项全部通过
- pixi run compile (child worktree) · passed · python -m compileall -q . 退出码 0
- TDD RED/GREEN · passed · 新增测试先行（缺少新导出收集失败），实现后转绿

## verifier · pass

提交 0968eb97 完成唯一 J1..J7 词典序评分、候选失败记录、8.9 结果字段、I-A..I-H 统一配置归档与小图 MILP 基准；全量测试通过（125 passed, 2 skipped），未发现 Critical/Important 问题。
0968eb97f6162ee9b87d8181e17092df839db67d
- git show/diff 与变更文件核对 · passed · 已核对提交 0968eb97 与基线 9586d873 的完整 diff，覆盖 7 个文件
- pixi run test · passed · 125 passed, 2 skipped, 3 warnings
- J1..J7 唯一词典序与布线后几何评分 · passed · 按 J1..J7 嵌套元组顺序评分；从布线后 Route1Validation 报告提取实际几何指标并记录 before_order/after_route
- 候选失败记录与排序布线前后分项 · passed · 失败记录含 failure_stage/failure_reason/fallback_reason 与 before/after 目标分项；全失败返回 all_candidates_failed
- 结果字段覆盖开发方案第 5、8.9 节 · passed · 全部规定字段与别名均已输出
- I-A..I-H 统一配置归档 · passed · 固定 600x480 图幅/字号 24/节点尺寸 15/默认排序器与布线器归档，异常记录失败阶段与原因，支持 JSON 输出
- 小图 MILP 基准与限制声明 · passed · 固定层号 MILP 可复现，显式声明 global_optimal_claim=false 及非统一多目标全局最优限制
- 既有测试回归 · passed · 旧测试未修改且全部通过，无回归
- 唯一七级词典序按布线后实际几何指标锁定并比较候选 · passed
- 候选失败记录失败阶段、回退原因与排序布线前后目标分项 · passed
- 结果字段覆盖层号、纵坐标、目标/需求宽度、端点容量、图幅和边界信息 · passed
- I-A 至 I-H 实验在同一图幅、字号、节点尺寸、排序器和布线器下归档 · passed
- 小图统一 MILP/MIQP 基准可复现并记录未求全局最优的限制 · passed

## integrate · pass

已将 Child 4 验收通过的候选 0968eb9 串行合入父级集成分支 comet/route1-implementation，所有 Child 已集成归档，父级集成工作区测试通过。
abffaaa49327596938239a40881e85a6c8b218ed
- 集成合并 · passed · Runtime 将 0968eb97f6162ee9b87d8181e17092df839db67d 合入 comet/route1-implementation，生成合并提交 abffaaa49327596938239a40881e85a6c8b218ed，无冲突
- pixi run test (parent integration worktree) · passed · 125 passed, 2 skipped, 3 warnings
