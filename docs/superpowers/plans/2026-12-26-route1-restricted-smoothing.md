---
change: route1-restricted-smoothing
design-doc: docs/openspec/changes/route1-restricted-smoothing/design.md
base-ref: b91f7c4eb3bb09fcc8e8b8b655053d42c38d896b
archived-with: 2026-12-26-route1-restricted-smoothing
---

<!-- comet-task-authority: docs/openspec/changes/route1-restricted-smoothing/tasks.md -->

# 路线Ⅰ受限平滑优化模型实施计划

本计划引用已批准的 `docs/openspec/changes/route1-restricted-smoothing/design.md` 与 `docs/openspec/changes/route1-restricted-smoothing/tasks.md`，不复制任务复选框；任务正文和完成状态以 tasks.md 为准。执行方式：单会话自主实施，TDD 先失败后转绿，standard 审查覆盖风险任务与最终集成。

技术约束：平滑阶段只移动虚拟节点横坐标；真实节点横坐标、全部 y、层号、层内顺序和严格向上关系不变；固定图幅不扩宽；最多 20 轮迭代；不可行整边回退；不新增依赖；测试从仓库根目录运行 `pixi run test`。

## 1. 受限平滑核心模块

### 1.1 实现虚拟链目标与二次目标求解
<!-- comet-task-ref:a3a746cb-746b-4421-be2f-b1b2636c80a7 -->
- 范围：新增 `positioning/RestrictedSmoothing.py`，复用 `ChainTargets` 目标，构建并求解加权二次目标。
- 依赖：无。
- 约束：目标来源必须是内部线性/边界圆弧；权重非负可配置；不移动真实节点。
- 验收：`test_route1_restricted_smoothing.py` 覆盖内部链与边界链目标及三类惩罚项参与求解并通过。
- 失败处理：数值矩阵奇异时退化到仅保留目标与位移项或回退并记录原因。

### 1.2 实现固定真实节点的层内投影
<!-- comet-task-ref:37ae27cc-c42d-45e1-895a-66e9deb005ef -->
- 范围：实现层内保序、最小横向间距、画布范围投影及节点/标签穿越检查。
- 依赖：1.1。
- 约束：真实节点为固定锚点，不修改层内顺序。
- 验收：单元测试验证真实节点不动、顺序保持、最小间距成立且无穿透。

### 1.3 实现迭代上限、整边回退与全局扩宽
<!-- comet-task-ref:1a796f78-0173-495d-a52b-2301673e0e26 -->
- 范围：实现最多 20 轮迭代、整边回退原因记录、全局一次性横向扩宽和 `max_width_scale` 上限。
- 依赖：1.2。
- 约束：固定图幅不扩宽；扩宽只改变横向宽度；不可行只回退对应边。
- 验收：单元测试覆盖状态、回退原因、迭代次数、原始/扩展后画布字段及扩宽上限。

### 1.4 导出模块公开接口
<!-- comet-task-ref:06584fdb-42f2-4792-b62a-fcf9b483bc97 -->
- 范围：更新 `positioning/__init__.py` 导出平滑模块公开接口。
- 依赖：1.1-1.3。
- 约束：不破坏现有导出。
- 验收：新增测试导入通过且核心行为通过。

## 2. 接入路线Ⅰ横向流程与配置

### 2.1 接入定位器与配置
<!-- comet-task-ref:9d618139-892b-4fca-9dad-0fc3fbda4927 -->
- 范围：在 `FastAndSimplePositioning` 增加平滑开关、权重、迭代上限，在 `lexicographic_optimize` 后调用平滑阶段。
- 依赖：1.4。
- 约束：默认开启路线Ⅰ平滑；非法配置抛出明确错误；不改变关闭时的旧行为。
- 验收：测试验证默认配置、非法配置校验和调用顺序。

### 2.2 传递分层器与主布局配置
<!-- comet-task-ref:3592d768-2357-4335-833f-b7dce068b785 -->
- 范围：在 `ShapeAwareLayeringOptions` 增加对应字段并在 `SugiyamaLayout` 传给定位器。
- 依赖：2.1。
- 约束：非路线Ⅰ默认布局行为不变。
- 验收：现有布局测试与新增配置透传测试通过。

### 2.3 保持真实节点、层号和顺序不变
<!-- comet-task-ref:8dfb0571-ada4-442f-83d8-b4891d6dd0a3 -->
- 范围：验证并修正平滑阶段对真实节点、纵坐标、层号、层内顺序、严格向上关系的保持。
- 依赖：2.2。
- 约束：不得调用会移动真实节点的投影。
- 验收：回归测试比较平滑前后真实节点横坐标、全部 y、层号、顺序和边跨度均不变。

## 3. 诊断透传与集成验证

### 3.1 透传平滑诊断字段
<!-- comet-task-ref:a22cea43-eb60-4842-bccd-ba7fe5f820cb -->
- 范围：将平滑字段写入 `smoothing_diagnostics`、`horizontal_diagnostics` 和路线Ⅰ报告顶层。
- 依赖：2.3。
- 约束：字段名与 spec 完全一致。
- 验收：报告字段测试验证必需字段和非空回退原因场景。

### 3.2 验证固定与自适应画布行为
<!-- comet-task-ref:a6f8ab00-1644-4653-88f0-5fcef421f4dc -->
- 范围：验证自适应扩宽不替代固定图幅原始验收，保留原始/扩展后画布、触发层和平滑诊断。
- 依赖：3.1。
- 约束：固定图幅不得因平滑扩宽。
- 验收：固定与自适应画布测试通过。

### 3.3 运行完整测试与语法检查
<!-- comet-task-ref:7c585726-91e9-40c5-9217-0ec85ba63642 -->
- 范围：运行新增测试、全量 `pixi run test` 和 `pixi run compile`。
- 依赖：3.1-3.2。
- 约束：不得跳过失败测试或修改测试预期掩盖缺陷。
- 验收：所有测试和编译检查通过，记录实际命令输出。
