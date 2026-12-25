# route1-two-stage-capacity-spacing

## Why

两阶段容量校验、端点保护区、目标椭圆横向间距与排序边界

## What Changes

- D_k 初筛后以 R_k 精确检查横向容量并记录端点保护区
- 内部层容量超限输出 HORIZONTAL_OVERFLOW 而不缩小节点或标签
- 横向坐标按目标宽度与最小/偏好/最大间距分配并保留自然留白
- 横向阶段不改拓扑层号、严格方向和层内排序
- 虚拟节点局部重排迁回排序阶段

## Impact

Supervisor · route1-implementation

仅验收分配给本子变更的范围。规格快照来自已批准的父变更，正式规格由父级统一发布。
