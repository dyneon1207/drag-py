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

使用 `demo_layout.py` 从边列表生成 SVG。默认使用路线1的形状感知分层：

```powershell
pixi run python demo_layout.py --input data/test.txt --output shape-aware.svg
```

该命令同时生成 `shape-aware.png`。也可显式指定 PNG 路径：

```powershell
pixi run python demo_layout.py --input data/test.txt --output shape-aware.svg --png-output shape-aware.png
```

生成默认布局：

```powershell
pixi run python demo_layout.py --mode default --input data/test.txt --output default.svg
```

生成 default/shape-aware 对照指标：

```powershell
pixi run report --input data/test.txt --output layout-metrics.json
```

`SugiyamaLayout` 库入口仍默认使用 `NetworkSimpleLayering`。只有演示脚本默认启用路线1。

# python 与 c++版本代码基本对照

ljx-test
