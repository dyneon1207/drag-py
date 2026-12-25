# python

pip install autopep8
pip install flake8
pip install pytest

# vscode extensions

Python
Pylance
autopep8

# 测试方法

基于 Pytest 框架进行单元测试，vscode 终端运行如下命令：

```
pytest -s
```

> pytest 会自动查找并执行 test_xxx.py 文件中的 test\_ 开头的测试函数

# SVG 演示

`main.py` 已合并原 `demo_layout.py` 的绘图功能，默认使用路线1的形状感知分层。
测试数据和输出路径在 `main.py` 顶部的「运行配置」中修改：

```python
INPUT_PATH = "测试数据/jc2.txt"   # 切换测试数据
OUTPUT_SVG = f"out/{Path(INPUT_PATH).stem}.svg"
OUTPUT_PNG = f"out/{Path(INPUT_PATH).stem}.png"
USE_SHAPE_AWARE = True           # False 则使用默认布局
```

修改配置后运行：

```powershell
pixi run run
```

生成 default/shape-aware 对照指标：

```powershell
pixi run report --input data/test.txt --output layout-metrics.json
```

`SugiyamaLayout` 库入口仍默认使用 `NetworkSimpleLayering`。只有 `main.py` 默认启用路线1。

# python 与 c++版本代码基本对照

ljx-test
