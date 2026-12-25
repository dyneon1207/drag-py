---
archived-with: 2026-12-25-route1-spec-alignment
status: final
---
# 路线1文档口径统一 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 按 `docs/openspec/changes/route1-spec-alignment/design.md` 的 D1-D12 统一 `docs/研究方案-路线1.md` 与 `docs/开发方案-路线1.md` 的路线Ⅰ需求口径，不改实现代码。

**Architecture:** 只编辑两份 Markdown 文档：研究方案负责约束、指标和公式，开发方案负责流水线、状态和任务口径。每项任务修改对应章节后用 grep 核对唯一说法，最后执行文档差异检查和现有测试回归。

**Tech Stack:** Markdown、grep、git、pixi。

**Spec:** `docs/openspec/changes/route1-spec-alignment/design.md` 与 `docs/openspec/changes/route1-spec-alignment/tasks.md`

## Global Constraints

- 本次不修改任何 `.py` 文件、运行配置或依赖。
- 两份文档必须使用同一套口径，不得只修改一份留下冲突表述。
- 保留原文档中与本变更无关的既有注释和章节结构。
- 所有新增/修订内容使用 `zh-CN`。
- 任务ID映射以 `docs/openspec/changes/route1-spec-alignment/tasks.md` 为准，不另建 checkbox。

## Review Focus

- 同一目标优先级是否仍在多处出现旧顺序。
- 端点保护区是否被误写为“端点无限制”或“端点零宽可行”。
- 图幅自适应是否仍被描述为可以替代固定图幅验收。
- 开发状态表是否与实际代码函数存在性一致。
- 公式修正和孤立节点规则是否遗漏研究方案对应条款。

---

<!-- comet-task-authority: docs/openspec/changes/route1-spec-alignment/tasks.md -->

### Task 1: 端点保护区口径
<!-- comet-task-ref:b40e393e-3032-45ec-a3c8-ec399541342b -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.4/A.5/A.8）
- Modify: `docs/开发方案-路线1.md`（8.4）

- [ ] 修改两份文档对应章节，定义内部层椭圆约束、端点层按 `R_k` 保证空间、单独记录 `endpoint_capacity`，并删除端点零宽可忽略的表述。
- [ ] 验证：`grep -n "端点保护区\|endpoint_capacity" docs/研究方案-路线1.md docs/开发方案-路线1.md` 两份文档均有匹配。

### Task 2: 含环输入与严格方向
<!-- comet-task-ref:6547a377-3331-4a1e-8e4a-f99ad248d1b3 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.2）
- Modify: `docs/开发方案-路线1.md`（I-0、§1）

- [ ] 修改两份文档，明确 DAG 前置条件、含环输入返回诊断并拒绝严格验收、自动去环仅作为显式诊断模式。
- [ ] 验证：`grep -n "含环输入\|诊断模式" docs/研究方案-路线1.md docs/开发方案-路线1.md` 两份文档均有匹配。

### Task 3: 图幅定义与自适应宽度
<!-- comet-task-ref:4cf410fb-4862-4f31-8c83-427400aea61b -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.8）
- Modify: `docs/开发方案-路线1.md`（I-1、8.2）

- [ ] 修改两份文档，区分评测固定图幅和出图自适应宽度，列明原始图幅、扩宽后图幅、触发层、扩宽前超限字段。
- [ ] 验证：`grep -n "原始图幅\|扩宽后图幅\|触发层" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 4: 多连通分量全局口径
<!-- comet-task-ref:ca9b3a90-2674-4550-87a4-5fb298a29f53 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（§4、A.10）
- Modify: `docs/开发方案-路线1.md`（§1、8.8）

- [ ] 修改两份文档，明确全局图幅/全局层坐标处理多分量，不支持时明确报错，禁止逐分量椭圆后静默拼接。
- [ ] 验证：`grep -n "全局图幅\|禁止逐分量" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 5: 唯一目标词典序
<!-- comet-task-ref:612cc218-1001-4734-97a0-7f112bff8400 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（9.7、A.10.3）
- Modify: `docs/开发方案-路线1.md`（§4、8.7、9.7）

- [ ] 用 D5 的 7 级唯一词典序替换两份文档中的冲突顺序，并写明必须按排序和布线后的实际几何指标评分。
- [ ] 验证：`grep -n "硬约束可行性\|实际交叉\|外轮廓误差\|偏好间距\|等距偏离" docs/研究方案-路线1.md docs/开发方案-路线1.md` 顺序一致且无旧的另一套优先级。

### Task 6: 椭圆上限与自然留白
<!-- comet-task-ref:a824c42a-f860-4adb-ba5b-adab06fc6d0e -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（9.7、A.7）
- Modify: `docs/开发方案-路线1.md`（8.5、8.9）

- [ ] 修改两份文档，明确 `A_k` 为上限、不强制填满、利用率仅诊断、达到 `preferred_gap`/`max_gap` 后保留自然留白，并删除填满优先的表述。
- [ ] 验证：`grep -n "不强制填满\|自然留白" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 7: 横向阶段不改变层内排序
<!-- comet-task-ref:6933537b-481c-4835-825f-652a51e87da5 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（9.7）
- Modify: `docs/开发方案-路线1.md`（8.1、8.7）

- [ ] 修改横向模块职责，明确横向阶段不得交换节点或虚拟节点，虚拟节点重排归排序阶段。
- [ ] 验证：`grep -n "横向.*不得.*层内排序\|虚拟节点重排" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 8: 固定最小层数与最长路径基线
<!-- comet-task-ref:4296355a-651f-4187-87dc-80fe0a5d7405 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.3）
- Modify: `docs/开发方案-路线1.md`（§2、I-3）

- [ ] 修改两份文档，明确默认基线固定 `h=h_min=D+1` 且从最长路径层号出发，层数增加仅为独立实验变量。
- [ ] 验证：`grep -n "h_min\|最长路径层号\|独立实验" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 9: 两阶段容量与精确宽度流程
<!-- comet-task-ref:2e3f186b-96c6-417c-8b6f-972a278e86fa -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（9.3、A.8）
- Modify: `docs/开发方案-路线1.md`（I-2、8.8）

- [ ] 修改两份文档，明确 `D_k` 用于纵坐标初筛、`R_k` 用于精确横向校验，并重排 8.8 流水线为排序→容量筛查→纵向→目标宽度→精确宽度→横向→布线→验证。
- [ ] 验证：`grep -n "D_k.*初筛\|R_k.*精确\|排序→容量筛查" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 10: 多源多汇边界通路
<!-- comet-task-ref:b0bfabfd-7f8d-478d-bb78-c1df6b45a191 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.10、A.10.3）
- Modify: `docs/开发方案-路线1.md`（9.3）

- [ ] 补充超级源汇或局部区域 `F(u)∩B(v)` 定义、无候选时连续性软惩罚及原因记录字段。
- [ ] 验证：`grep -n "超级源\|F(u).*B(v)\|无候选" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 11: 标签硬验收条件
<!-- comet-task-ref:3586b090-e203-4417-8188-7bd61b54ef32 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（9.3）
- Modify: `docs/开发方案-路线1.md`（8.2、8.10）

- [ ] 明确对象宽度来自真实标签测量；未实现时验收必须标注“标签未验证”，不得用节点宽度预留冒充通过。
- [ ] 验证：`grep -n "标签未验证\|真实标签测量" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 12: 公式与孤立节点边界
<!-- comet-task-ref:b7bdad46-7869-4a24-9bad-b2a059b736a6 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.5、A.10、A.2）

- [ ] 修正 `D_k` 的 `max(0,n_k-1)` 项，A.10 层差公式改为端点一致性校验，并补充孤立节点不参与进风/回风同线对齐。
- [ ] 验证：`grep -n "max(0,n_k-1)\|孤立节点" docs/研究方案-路线1.md` 有匹配。

### Task 13: 重写开发状态表
<!-- comet-task-ref:6c1ce2a4-db35-4e3f-aa1f-7e046f3e9da6 -->

**Files:**
- Modify: `docs/开发方案-路线1.md`（§10）

- [ ] 按 `layering/Route1Analysis.py`、`positioning/FastAndSimplePositioning.py`、`route1_experiments.py`、`layout/Route1Validation.py` 实际函数逐项重写状态表，补充新增差距。
- [ ] 验证：人工对照四个文件的函数清单与表中状态一致，无“已有脚本仍标未完成”的过期项。

### Task 14: 验收输出字段
<!-- comet-task-ref:d6514ab1-86e6-43d4-bb7b-859a1bf3f980 -->

**Files:**
- Modify: `docs/研究方案-路线1.md`（A.14）
- Modify: `docs/开发方案-路线1.md`（§7、8.10）

- [ ] 补充原始图幅与扩宽记录、端点容量模式、失败阶段/回退原因、候选排序前后目标分项验收要求。
- [ ] 验证：`grep -n "原始图幅与扩宽记录\|端点容量模式\|失败阶段/回退原因\|目标分项" docs/研究方案-路线1.md docs/开发方案-路线1.md` 均有匹配。

### Task 15: 文档交叉核对
<!-- comet-task-ref:2a256462-f939-4ac3-8ca8-479f9d0778c3 -->

**Files:**
- Verify: `docs/研究方案-路线1.md`
- Verify: `docs/开发方案-路线1.md`

- [ ] 对端点、环、图幅、多分量、目标顺序、排序职责、最小层数、边界通路、标签、公式逐项 grep 并确认每项只有一个口径，记录结果。
- [ ] 验证：核对命令输出并确认无重复冲突表述。

### Task 16: 最终集成检查
<!-- comet-task-ref:ae0fdc95-ecec-46f9-bbdf-a60ede552775 -->

**Files:**
- Verify: 全仓库文档差异

- [ ] 运行 `git diff --check` 与 `pixi run test`，确认仅文档变更且测试不回归。
- [ ] 验证：两条命令退出码均为 0。
