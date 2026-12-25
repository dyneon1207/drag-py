# route1-entry-guards-and-canvas

Supervisor · route1-implementation

## builder · pass

实现路线Ⅰ入口守卫（严格 DAG 拒绝含环输入、显式去环诊断模式 strict_direction_valid=false 且不改原始图）、多连通分量不可评估诊断与孤立节点单独记录、固定图幅评测与自适应扩宽记录、真实标签测量与“标签未验证”标注。
c176d58c0d54e68b388f50483520add4788bfa99
- pixi run test (child worktree) · passed · 104 passed, 2 skipped, 3 warnings；包含新增 test_route1_entry_guards.py 12 项全部通过
- pixi run compile (child worktree) · passed · python -m compileall -q . 退出码 0
- TDD RED/GREEN · passed · 新增测试先行（因缺少新导出收集失败），实现后 12 项转绿

## verifier · fail

独立验收发现 Important 问题：cycle_removed 的 _restore_original_edges 仍保留布局生成的 dummy 节点与反向 dummy 边，三环场景运行后原图多出节点 3 与边 (0,3),(3,2)，原图被改写并形成新环。其余严格拒绝、多分量、画布、标签和默认行为通过。
c176d58c0d54e68b388f50483520add4788bfa99
- git show/diff 与变更文件核对 · passed · 提交 c176d58 含 10 个文件，与基线差异一致，已阅读全部变更文件
- pixi run test · passed · 104 passed, 2 skipped, 3 warnings
- 严格模式含环拒绝 · passed · 3 环 strict 模式抛出 Route1CycleError，诊断含 is_dag=false、back_edges；运行前后图不变
- cycle_removed 恢复原图 · failed · layout/SugiyamaLayout.py:275-292 保留 dummy 边后，3 环运行后多出节点 3 与边 (0,3),(3,2)，与原图不一致
- 多连通分量与孤立节点 · passed · not_evaluable 诊断和孤立节点排除对齐均符合场景
- 固定与自适应画布 · passed · 固定模式不扩宽并记录超限；自适应模式记录原始/扩宽图幅、触发层和扩宽前超限
- 标签测量 · passed · 真实测量参与有效宽度；未测量时标注标签未验证
- 含环输入返回环诊断并拒绝严格验收 · passed
- 显式去环诊断模式标记 strict_direction_valid=false · failed
- 多连通分量在全局图幅和层坐标系处理或明确不可评估 · passed
- 固定图幅评测与自适应扩宽记录原始/扩宽图幅和触发信息 · passed
- 真实标签测量参与有效宽度并标注标签未验证 · passed

## builder · pass

修复独立验收发现的 cycle_removed 原图恢复问题：恢复时删除全部布局生成的 dummy 顶点与 dummy 边，按原始方向与属性重建原边；新增三环回归断言节点数与边列表完全恢复。
270e148ab30af967cbe8f0b4e091a2a614411cfd
- pixi run test (child worktree) · passed · 104 passed, 2 skipped, 3 warnings；新增三环 cycle_removed 恢复断言通过
- pixi run compile (child worktree) · passed · 此前 compileall 通过，本次仅小改动语法由 pytest 已验证
- 独立验收问题回归 · passed · 三环 cycle_removed 后 node_count、边集合与原始图完全一致，无残留 dummy 节点或反向边

## verifier · pass

修复已正确删除布局生成的 dummy 顶点与 dummy 边，并按原始方向、属性恢复原图；严格模式守卫、多分量标记、固定/自适应画布、标签测量及默认布局行为均保持通过。104 passed, 2 skipped。
270e148ab30af967cbe8f0b4e091a2a614411cfd
- git show 270e148 与修复点核对 · passed · _restore_original_edges 删除全部 dummy 顶点和 dummy 边，仅按原始方向与属性重建原边
- pixi run test · passed · 104 passed, 2 skipped, 3 warnings
- 三环及更长环恢复验证 · passed · 3/4/5/7 环 cycle_removed 模式运行前后节点数、边集合与边属性完全一致，无残留 dummy 节点或反向边链
- 严格模式含环拒绝 · passed · strict 模式修改图前抛出 Route1CycleError，运行前后图不变
- 多分量与孤立节点处理 · passed · not_evaluable 诊断与孤立节点单独记录均符合场景
- 固定与自适应画布记录 · passed · 固定不扩宽并记录 overflow；自适应记录 original/expanded 与触发层
- 标签测量与默认布局行为 · passed · 真实宽度进入有效宽度，未测量时标注标签未验证；route1_config=None 默认路径未破坏
- 含环输入返回环诊断并拒绝严格验收 · passed
- 显式去环诊断模式标记 strict_direction_valid=false · passed
- 多连通分量在全局图幅和层坐标系处理或明确不可评估 · passed
- 固定图幅评测与自适应扩宽记录原始/扩宽图幅和触发信息 · passed
- 真实标签测量参与有效宽度并标注标签未验证 · passed

## integrate · pass

已将 Child 1 验收通过的候选 270e148 串行合入父级集成分支 comet/route1-implementation，父级集成工作区测试通过。
ee3c848812634a22e0a968ef88680abaec43d98f
- 集成合并 · passed · Runtime 将 270e148ab30af967cbe8f0b4e091a2a614411cfd 合入 comet/route1-implementation，生成合并提交 ee3c848812634a22e0a968ef88680abaec43d98f，无冲突
- pixi run test (parent integration worktree) · passed · 104 passed, 2 skipped, 3 warnings
