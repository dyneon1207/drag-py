# Tasks

## 1. Supervisor 准备与子变更派发

- [x] 1.1 核对父级 proposal、specs、design 与 `children.yaml` 的 4 个 Child 范围、依赖和验收分工一致；验证 `comet classic openspec -- list --json` 能列出父级且 `children.yaml` 可解析 <!-- comet-task:029102ed-0073-4df3-bfbd-f241cf648af2 -->
- [x] 1.2 按批准计划由 Runtime prepare 创建 4 个 Child Change：`route1-entry-guards-and-canvas`、`route1-two-stage-capacity-spacing`、`route1-layering-routing-analysis`、`route1-scoring-experiments`；验证各 Child 的 OpenSpec 目录与状态文件存在 <!-- comet-task:e02101aa-af83-4387-8c64-aabd2fa20d1e -->

## 2. Child 1：`route1-entry-guards-and-canvas`

- [x] 2.1 完成 `route1-entry-guards-and-canvas` 的 Open、Design、Build、Verify 并合入父级集成分支；验证其测试覆盖含环拒绝与显式去环诊断、全局多分量处理或不可评估诊断、固定图幅与自适应扩宽记录、真实标签测量与“标签未验证”标注且全部通过 <!-- comet-task:4c55e07f-5690-41ea-9c35-6572904fc4ae -->
- [x] 2.2 独立复核该 Child 交付与父级 spec 的入口守卫和画布标签场景一致，记录验收证据和合并提交 <!-- comet-task:f8840d6b-521a-4a08-ad5c-98e122270516 -->

## 3. Child 2：`route1-two-stage-capacity-spacing`

- [x] 3.1 完成 `route1-two-stage-capacity-spacing` 的 Open、Design、Build、Verify 并合入父级集成分支；验证其测试覆盖 `D_k` 初筛与 `R_k` 精确校验两阶段、端点保护区与 `endpoint_capacity`、`HORIZONTAL_OVERFLOW`、目标椭圆横向间距与自然留白、横向阶段不改层号和排序、虚拟节点重排迁回排序且全部通过 <!-- comet-task:c26932e3-a2c1-4705-bca2-e1bd5eeaaf42 -->
- [x] 3.2 独立复核该 Child 交付与父级 spec 的容量和横向模块场景一致，记录验收证据和合并提交 <!-- comet-task:cb06075e-cec3-42b4-be65-d71a11effcd9 -->

## 4. Child 3：`route1-layering-routing-analysis`

- [x] 4.1 完成 `route1-layering-routing-analysis` 的 Open、Design、Build、Verify 并合入父级集成分支；验证其测试覆盖最长路径层号接入、双层交叉快速计数与穷举一致且不误计同源同目标边、正反向候选区域稳定、边界通路内部节点不重合及回退原因、边界链轮廓目标不拖动真实节点且全部通过 <!-- comet-task:f3f58ee7-1ff6-492e-a8c6-91f045ac434f -->
- [x] 4.2 独立复核该 Child 交付与父级 spec 的分层排序和布线分析场景一致，记录验收证据和合并提交 <!-- comet-task:4df86e03-cbac-4f2c-a664-4ba43bb1407f -->

## 5. Child 4：`route1-scoring-experiments`

- [x] 5.1 完成 `route1-scoring-experiments` 的 Open、Design、Build、Verify 并合入父级集成分支；验证其测试覆盖唯一七级词典序按布线后实际几何指标锁定与比较、候选失败阶段/回退原因/目标分项、全部结果字段、`I-A` 至 `I-H` 实验对齐与小图 MILP/MIQP 基准边界声明且全部通过 <!-- comet-task:5eaca868-de68-4743-a048-78cd51a2bc0b -->
- [x] 5.2 独立复核该 Child 交付与父级 spec 的评分、结果字段和实验场景一致，记录验收证据和合并提交 <!-- comet-task:20c21c1b-9fd1-4d6f-84df-6a8742513e7d -->

## 6. 父级整体集成验收

- [x] 6.1 在父级集成工作区运行 `pixi run test` 与路线Ⅰ验收用例（四节点角联网络、两条并联通路、七层网络、非等距层距算例），验证全部通过且无严格方向违规 <!-- comet-task:f84e9c97-f0bf-44a9-b4f6-f4617c82d846 -->
- [x] 6.2 运行 `I-A` 至 `I-H` 固定图幅实验归档与小图 MILP/MIQP 基准，验证同一图幅、字号、节点尺寸、排序器和布线器对比，且原始图幅与扩宽记录、端点容量模式、失败阶段/回退原因和排序布线前后目标分项齐全 <!-- comet-task:f12a057d-b6a6-448c-b312-ba85a9d55cc7 -->
- [x] 6.3 对照父级 spec 核对每个场景均有 Child 实现和测试证据，确认开发方案 10.2 暂不实现项未被误纳入，并更新 `docs/开发方案-路线1.md` 状态表与实际实现一致 <!-- comet-task:06739ed0-1bf8-427f-a2da-0b07dc0576e6 -->
- [x] 6.4 完成父级独立最终验收和回归复核，确认无未解决 Critical/Important 问题并记录整体验收结论 <!-- comet-task:1d4a95ea-8b91-43f4-825f-da447b99a272 -->

## Workflow follow-up

- 父级 Open 批准后按批准计划创建并推进 4 个 Child；每个 Child 分别提交、串行合并并逐项归档。
- 全部 Child 归档且父级集成验收通过后，归档 Supervisor Change 并发布正式规格。
