# 路线1宽度与 PNG 输出设计

日期：2026-12-24

## 目标

- 扩大 shape-aware SVG 的横向空间，降低狭长比例。
- 生成 SVG 时同步生成同名 PNG。
- 保持节点顺序、rank 约束和路由方向不变。

## 方案

路线1默认按最终 SVG 的目标宽高比自适应横向缩放，目标宽高比为 0.2（面向长图，避免狭长图强行追求横向比例），最大缩放系数为 4.0。宽度扩展同步缩放节点和已生成路径，因此节点、边和箭头使用同一套坐标。default 模式保持现有宽度。显式设置 `width_scale` 时保留人工覆盖。

PNG 使用 CairoSVG 从最终 SVG 转换。依赖写入 `pixi.toml`，不使用手动 pip 安装。PNG 输出路径由 SVG 路径替换扩展名生成，也可通过命令行显式指定。

## 接口

- `ShapeAwareLayeringOptions.width_scale: float | None = None`
- `ShapeAwareLayeringOptions.target_aspect_ratio: float = 0.2`
- `ShapeAwareLayeringOptions.max_width_scale: float = 4.0`
- `demo_layout.py --png-output <path>`
- 未指定 `--png-output` 时，自动生成与 SVG 同目录、同名的 `.png` 文件。

## 验收

- shape-aware 运行后的宽高比明显改善。
- PNG 文件存在且可被 Pillow 或 CairoSVG 验证为 PNG。
- default 模式仍只改变 PNG 输出能力，不改变布局宽度。
- 现有测试全部通过，并增加宽度缩放和 PNG 输出测试。

## 风险

CairoSVG 可能无法处理项目未来新增的 SVG 特性。当前 SVG 使用基础 polyline、circle、polygon、text，转换范围足够。
