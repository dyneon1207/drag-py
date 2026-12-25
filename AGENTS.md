# AGENTS.md

## 工作区约定

- 用户指定的代码目录是 `drag-py/`，后续代码检索、修改和测试默认在此目录进行。
- 用户指定的文献目录是 `文献/`，文献检索默认在此目录进行。
- 不要反复询问代码位置。只有用户明确改动范围时，才切换到其他目录。

## 项目概览

这是一个 Python 有向图布局项目。代码实现 Sugiyama 风格布局流程，并输出 SVG。

主要流程如下：

1. `graph/` 提供基于 `igraph.Graph` 的图、子图、层次和属性封装。
2. `cycle/` 删除环，并记录反向边、双向边和自环。
3. `layering/` 为节点分层。`NetworkSimpleLayering` 使用 network simplex 思路，`LpmLayering` 提供最长路径分层，`ScyllaLayering` 使用线性约束最小化边跨度，`ShapeAwareLayering` 在固定方向约束下评价形状候选。
4. `crossing/` 通过重排层内节点减少交叉。
5. `positioning/` 计算节点坐标。
6. `router/` 计算边的折线路径。
7. `layout/SugiyamaLayout.py` 串联上述步骤。
8. `draw/` 把布局绘制为 SVG。`main.py` 是示例入口。

## 目录约定

- `data/` 保存示例图数据。每行通常是两个整数，表示一条有向边的起点和终点。
- `测试数据/` 保存测试用图数据。
- 根目录 `test_*.py` 保存 pytest 测试。
- 各功能目录通过 `__init__.py` 暴露类和函数。当前代码使用根目录作为导入路径，测试应从仓库根目录运行。

## 环境和依赖

项目使用 Pixi 管理 Python、Conda 和 PyPI 依赖。依赖声明在 `pixi.toml`，解析后的版本在 `pixi.lock`。

```powershell
pixi install
```

不要在项目环境中混用手动 `pip install`。不要把虚拟环境、`__pycache__/`、`.pytest_cache/` 或生成的 SVG 文件提交到仓库。

## 常用命令

在仓库根目录执行：

```powershell
pixi run test
pixi run test-verbose
pixi run compile
pixi run run
```

`main.py` 合并了示例绘图入口：运行配置集中在文件顶部常量中，默认读取 `data/test.txt` 并生成 `out/test.svg`/`out/test.png`；修改 `INPUT_PATH` 即可切换测试数据，输出文件名自动跟随输入文件名。

`ShapeAwareLayering` 不替换默认布局器。需要实验路线1时，通过 `SugiyamaLayout.reg_module(ShapeAwareLayering())` 显式注册。

## 修改指南

- 先阅读相关阶段的接口和测试，再修改算法。布局阶段依赖顺序为环处理、分层、交叉削减、定位、路由。
- 图顶点使用整数索引。新增边时，`graph.Graph.add_edge` 默认会自动创建缺失顶点。
- `Hierarchy` 中节点的 `rank` 和 `pos` 属性必须与 `layers` 保持同步。改变层顺序后调用 `update_all_nodes_pos()`。
- 跨越多个层的边会在 `Hierarchy.add_dummy_nodes()` 中拆成虚拟节点。修改该逻辑时同时检查边属性和 `LongEdge` 路径记录。
- 现有代码使用相对根目录导入，例如 `from graph import Graph`。除非整体迁移包结构，否则保持这一约定。
- 项目没有统一格式化配置。保持现有命名和类型标注风格，避免无关格式化。

## 已知限制

- `Graph.get_source/get_target` 和 `Subgraph.get_source/get_target` 只返回找到的第一个源点或汇点，代码注释也标明暂未处理多源多汇图。
- `ShapeAwareLayering` 要求传入环处理后的 DAG。含环输入应先运行 `cycle/` 阶段。
