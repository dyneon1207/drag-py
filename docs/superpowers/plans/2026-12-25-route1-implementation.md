---
change: route1-implementation
design-doc: docs/openspec/changes/route1-implementation/design.md
base-ref: 80f1935852d071718caee816e78348d6aabc23df
archived-with: 2026-12-25-route1-implementation
---

<!-- comet-task-authority: docs/openspec/changes/route1-implementation/tasks.md -->

# 路线Ⅰ开发方案实现计划（Supervisor: route1-implementation）

本计划引用已批准的 `docs/openspec/changes/route1-implementation/design.md` 与 `docs/openspec/changes/route1-implementation/tasks.md`，不复制任务复选框；任务正文和完成状态以 tasks.md 为准。执行方式：单会话按依赖顺序推进，每个 Child 完成后先提交、独立复核，再合入父级集成分支；父级最后整体验收和归档。每个 Child 在自己的 worktree 中实施，不改父级状态、tasks、审批或其他 Child。

技术约束（适用于全部任务）：严格路线Ⅰ不允许同层/向下分支；不修改原始边方向；层号与纵坐标分离；横向阶段不改层号、排序、虚拟节点顺序；容量超限返回 `HORIZONTAL_OVERFLOW` 而不缩小节点/标签；不实现开发方案 10.2 暂不实现项；沿用 Pixi 环境，不新增依赖；测试从仓库根目录运行 `pixi run test`。

## 1. Supervisor 准备与子变更派发

### 1.1 核对父级产物与 children.yaml
<!-- comet-task-ref:029102ed-0073-4df3-bfbd-f241cf648af2 -->
- 范围：核对 proposal、specs、design 与 `children.yaml` 的 4 个 Child 名称、范围、依赖、covers 和父级验收分工；检查子变更名不与父级、已有 change 或 archive 冲突。
- 依赖：Open、Design 已批准。
- 约束：不手工创建 Child Change，不改写已批准范围。
- 验收：`comet classic openspec -- list --json` 列出父级；`children.yaml` 可解析且与 proposal/tasks 一致，不一致立即停止并报告。

### 1.2 准备 4 个 Child Change
<!-- comet-task-ref:e02101aa-af83-4387-8c64-aabd2fa20d1e -->
- 范围：执行 `comet state supervisor route1-implementation prepare --json`，确认每个 Child 的 OpenSpec 目录、`relativePath`、提案/设计/任务/规格快照和工作区信息；按单会话方式依次处理就绪 Child。
- 依赖：1.1 通过。
- 约束：名称冲突时保留既有目录，不覆盖、不接管；runtime 报告路径异常或状态缺失时停止核对。
- 验收：4 个 Child 的 OpenSpec 目录和状态文件均存在；`comet state next route1-implementation --json` 返回可领取的准备好 Action。

## 2. Child 1：route1-entry-guards-and-canvas

### 2.1 完成 Child 1 实现、验证与合并
<!-- comet-task-ref:4c55e07f-5690-41ea-9c35-6572904fc4ae -->
- 范围：Child 内完成 Open/Design/Build/Verify，实现严格 DAG 校验与含环诊断、显式去环诊断模式 `strict_direction_valid=false`、全局多连通分量处理或明确不可评估诊断、固定图幅评测与自适应扩宽记录、真实标签测量与“标签未验证”标注。
- 依赖：1.2；无其他 Child 前置。
- 约束：不修改原始边方向；多分量不得逐分量拟合后拼接；未测量标签不得用节点宽度预留冒充通过；不新增依赖。
- 验收：Child 测试与 `pixi run test` 通过；覆盖环拒绝、去环诊断标记、多分量可评估/不可评估、原始与扩宽图幅记录、标签未验证标注；提交候选后经集成合入父级分支且集成检查通过。
- 失败处理与回退：若标签字体测量在当前环境不可用，保留测量接口并输出“标签未验证”诊断；若全局多分量实现受阻，输出明确不可评估诊断并记录限制，不静默改回逐分量流程。严重阻塞时保留已交付部分并报告未完成范围。

### 2.2 独立复核 Child 1
<!-- comet-task-ref:f8840d6b-521a-4a08-ad5c-98e122270516 -->
- 范围：独立只读核对 Child 1 的候选提交、测试证据与父级 spec 的入口守卫和画布标签场景。
- 依赖：2.1 完成并已集成。
- 约束：复核覆盖全部 `covers`；发现问题返回原 Child 返修，不直接修改 Child 代码。
- 验收：记录 verdict、逐项 acceptance 结果、检查项和实际 `candidateCommit`/`integrationCommit`；无未解决 Critical/Important。

## 3. Child 2：route1-two-stage-capacity-spacing

### 3.1 完成 Child 2 实现、验证与合并
<!-- comet-task-ref:c26932e3-a2c1-4705-bca2-e1bd5eeaaf42 -->
- 范围：实现两阶段容量流程（`D_k` 初筛 → `R_k` 布线前精确校验）、端点保护区与 `endpoint_capacity`、内部层 `HORIZONTAL_OVERFLOW`、独立目标椭圆横向间距模块（有效宽度、权重函数、最小/偏好/最大间距、自然留白、单对象居中）、横向阶段不改层号/排序、虚拟节点重排迁回排序阶段。
- 依赖：Child 1 集成并归档（2.1/2.2 完成）。
- 约束：`A_k` 仅作上限不作填充目标；不得缩小节点/标签/最小可读间距；横向阶段不交换节点或虚拟节点；失败反馈候选管理器而非自行改层号；不改变原始边方向。
- 验收：Child 测试与 `pixi run test` 通过；覆盖标准椭圆宽度与浮点边界、eta 关闭一致、单节点居中、中心递推、间距/边界约束、端点保护区、超限诊断、真实/未验证标签宽度、横向不改层号和顺序、`preferred_gap` 自然留白及固定图幅/自适应模式记录；集成检查通过。
- 失败处理与回退：若横向容量失败，返回结构化 `HORIZONTAL_OVERFLOW` 或候选失败原因，由候选管理器回退排序/纵坐标/合法层号；若横向优化仍失败，记录失败阶段并反馈，不自动放松最小间距或缩小对象。

### 3.2 独立复核 Child 2
<!-- comet-task-ref:cb06075e-cec3-42b4-be65-d71a11effcd9 -->
- 范围：独立核对 Child 2 的候选提交与父级 spec 的容量、端点保护区和横向间距场景。
- 依赖：3.1 完成并已集成。
- 约束：覆盖全部 `covers` 和固定图幅验收判定；不通过时返回原 Child。
- 验收：记录 verdict、acceptance、检查项和候选/集成提交；无未解决 Critical/Important。

## 4. Child 3：route1-layering-routing-analysis

### 4.1 完成 Child 3 实现、验证与合并
<!-- comet-task-ref:f3f58ee7-1ff6-492e-a8c6-91f045ac434f -->
- 范围：将最长路径层号接入主流程作为严格基线；新增双层交叉快速计数模块与穷举一致性；在长边展开 DAG 上实现 `F(u) ∩ B(v)` 候选区域；扩展边界通路支持局部/多源多汇/超级源汇/左右标记/无候选软惩罚与 `boundary_fallback_reason`；定位器拆分边界弧线目标与内部线性目标接口并保持真实节点锚点。
- 依赖：1.2 后即可开始；与 Child 2 无强依赖，但单会话按任务顺序合入父级分支。
- 约束：不把同源/同目标并列边误计交叉；候选区域在展开 DAG 上计算；两条边界通路内部节点不重合；定位器不拖动真实节点；虚拟节点重排归排序阶段。
- 验收：Child 测试与 `pixi run test` 通过；覆盖快速计数与穷举一致、同源/同目标不误计、候选区域稳定、边界通路内部节点不重合与回退原因、边界链不拖动真实节点、主流程先最长路径后候选搜索；集成检查通过。
- 失败处理与回退：若无候选通路，应用连续性软惩罚并记录 `boundary_fallback_reason`；若多源多汇区域暂无解，记录原因并保留可验证的单区域路径，不伪造通路或静默跳过诊断。

### 4.2 独立复核 Child 3
<!-- comet-task-ref:4df86e03-cbac-4f2c-a664-4ba43bb1407f -->
- 范围：独立核对 Child 3 候选提交与父级 spec 的分层、排序、布线分析场景。
- 依赖：4.1 完成并已集成。
- 约束：覆盖全部 `covers`；发现问题返回原 Child。
- 验收：记录 verdict、acceptance、检查项和候选/集成提交；无未解决 Critical/Important。

## 5. Child 4：route1-scoring-experiments

### 5.1 完成 Child 4 实现、验证与合并
<!-- comet-task-ref:5eaca868-de68-4743-a048-78cd51a2bc0b -->
- 范围：按布线后实际几何实现唯一七级 `J1..J7` 词典序评分与锁定比较；候选管理器记录失败阶段、失败原因、回退原因、边界回退原因及排序/布线前后目标分项；补齐结果字段；统一 `route1_experiments` I-A~I-H 固定图幅/字号/节点尺寸/排序器/布线器归档；实现小图 MILP/MIQP 基准及非全局最优声明。
- 依赖：Child 1、2、3 全部集成并归档。
- 约束：不得用层宽近似或排序前评分替代实际几何；利用率仅诊断；未配置 `preferred_gap/max_gap` 时不以填满 `A_k` 为目标；验收在原始图幅判定；结果字段符合开发方案第 5、8.9 节；不表述为统一模型全局最优。
- 验收：Child 测试与 `pixi run test` 通过；覆盖 J1-J7 锁定比较、失败候选诊断与目标分项、全部结果字段、I-A~I-H 对比归档、小图基准可复现与限制声明；集成检查通过。
- 失败处理与回退：横向/几何失败返回候选管理器尝试备用排序、边界通路或合法层号；实验失败也保存失败阶段和原因；若小图 MILP/MIQP 超时或不可用，记录 not-run 原因并用现有局部模型结果对照，不伪造通过。

### 5.2 独立复核 Child 4
<!-- comet-task-ref:20c21c1b-9fd1-4d6f-84df-6a8742513e7d -->
- 范围：独立核对 Child 4 候选提交与父级 spec 的评分、结果字段和实验场景。
- 依赖：5.1 完成并已集成。
- 约束：覆盖全部 `covers`；发现问题返回原 Child。
- 验收：记录 verdict、acceptance、检查项和候选/集成提交；无未解决 Critical/Important。

## 6. 父级整体集成验收

### 6.1 全量测试与路线Ⅰ验收用例
<!-- comet-task-ref:f84e9c97-f0bf-44a9-b4f6-f4617c82d846 -->
- 范围：在父级集成工作区运行 `pixi run test` 和路线Ⅰ验收用例：四节点角联网络、两条并联通路、七层网络、非等距层距算例。
- 依赖：Child 1-4 全部集成归档。
- 约束：验收在原始固定图幅下判定；不允许严格方向违规；失败回到对应 Child 返修。
- 验收：全部测试通过，报告记录命令、结果与覆盖用例。

### 6.2 实验归档与小图基准验证
<!-- comet-task-ref:f12a057d-b6a6-448c-b312-ba85a9d55cc7 -->
- 范围：运行 I-A 至 I-H 固定图幅实验与小图 MILP/MIQP 基准，核对同一图幅/字号/节点尺寸/排序器/布线器、原始图幅与扩宽记录、端点容量模式、失败阶段/回退原因和排序布线前后目标分项。
- 依赖：6.1 通过。
- 约束：不提交临时生成物；不可行输入必须有诊断；小图基准明确非全局最优边界。
- 验收：实验输出可复现并包含全部关键字段；对比条件一致，异常项已记录。

### 6.3 规格场景核对与文档状态对齐
<!-- comet-task-ref:06739ed0-1bf8-427f-a2da-0b07dc0576e6 -->
- 范围：逐条对照 `specs/route1-strict-layout/spec.md` 的全部场景确认测试/实现证据；核对开发方案 10.2 暂不实现项未被误纳入；更新 `docs/开发方案-路线1.md` 状态表与实现一致。
- 依赖：6.1、6.2 完成。
- 约束：文档修改不改变已批准需求范围；无法证明的场景必须补证据或记录缺口。
- 验收：每个需求场景有对应证据或明确缺口；状态表反映真实实现状态。

### 6.4 父级独立最终验收与整体交付
<!-- comet-task-ref:1d4a95ea-8b91-43f4-825f-da447b99a272 -->
- 范围：完成父级独立最终验收和回归复核，核对父子归档、集成提交和父级 diff。
- 依赖：6.1-6.3 完成。
- 约束：独立验收由未参与实现的会话/角色按父级 `sessionRequirements` 执行；Critical/Important 必须解决。
- 验收：记录整体验收结论、检查项、candidateCommit、各 Child 与 covers 的 acceptance；无未解决 Critical/Important；父级可进入 Verify/Archive。
