# coding: utf-8

# 导入所需的模块和类
from layering import NetworkSimpleLayering
from crossing import BarycentricHeuristic

from igraph import Graph as Digraph
from graph import Graph
from cycle import DfsCycleRemoval
from test_utils import make_subgraph

# 编写测试用例


# def c():
#     source = Graph(Digraph(directed=True))
#     source.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(
#         1, 6).add_edge(1, 3).add_edge(6, 4).add_edge(6, 3).add_edge(5, 4)
#     g = make_subgraph(source)

#     layering = NetworkSimpleLayering()
#     h = layering.run(g)
#     print(h)


# c()
# def a():

#     source = Graph(Digraph(directed=True))
#     source.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(
#         1, 6).add_edge(1, 3).add_edge(6, 4).add_edge(6, 3).add_edge(5, 4)
#     g = make_subgraph(source)

#     layering = NetworkSimpleLayering()
#     h = layering.run(g)  # 输出的是 Hierarchy
#     crossing = BarycentricHeuristic()
#     # print(crossing)
#     c = BarycentricHeuristic.run(crossing)
#     # print(c)


# a()
def check_cross():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 7).add_edge(0, 6).add_edge(0, 1).add_edge(4, 1).add_edge(
        1, 2
    ).add_edge(3, 1).add_edge(5, 4).add_edge(5, 2).add_edge(3, 2).add_edge(8, 3)
    # source.add_edge(0, 7).add_edge(0, 6).add_edge(0, 1).add_edge(
    #     4, 1).add_edge(2, 3).add_edge(1, 2).add_edge(5, 4).add_edge(5, 2).add_edge(3, 1).add_edge(8, 3)

    # source.add_edge(0, 7).add_edge(0, 6).add_edge(0, 1).add_edge(
    #     4, 1).add_edge(1, 2).add_edge(3, 1).add_edge(5, 4).add_edge(5, 2).add_edge(3, 2).add_edge(8, 3)
    # source.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(
    #     1, 6).add_edge(1, 3).add_edge(6, 4).add_edge(6, 3).add_edge(5, 4)
    g = make_subgraph(source)
    dfsremoval = DfsCycleRemoval()
    r = dfsremoval.run(g)
    print(r)
    layering = NetworkSimpleLayering()
    h = layering.run(g)  # 输出的是 Hierarchy
    print(h)
    crossing = BarycentricHeuristic()
    c = crossing.run(h)
    return c


d = check_cross()


# def check_cross():
#     source = Graph(Digraph(directed=True))
#     # source.add_edge(0, 7).add_edge(0, 6).add_edge(0, 1).add_edge(
#     #     4, 1).add_edge(1, 2).add_edge(3, 1).add_edge(5, 4).add_edge(5, 2).add_edge(2, 3).add_edge(8, 3)
#     source.add_edge(0, 1).add_edge(0, 3).add_edge(0, 4).add_edge(
#         0, 6).add_edge(2, 0).add_edge(2, 6).add_edge(6, 4).add_edge(1, 7).add_edge(1, 5).add_edge(7, 5).add_edge(3, 5).add_edge(5, 4)

#     # source.add_edge(0, 7).add_edge(0, 6).add_edge(0, 1).add_edge(
#     #     4, 1).add_edge(1, 2).add_edge(3, 1).add_edge(5, 4).add_edge(5, 2).add_edge(3, 2).add_edge(8, 3)
#     # source.add_edge(0, 1).add_edge(0, 2).add_edge(0, 6).add_edge(
#     #     1, 6).add_edge(1, 3).add_edge(6, 4).add_edge(6, 3).add_edge(5, 4)
#     g = make_subgraph(source)
#     dfsremoval = DfsCycleRemoval(g)
#     r = dfsremoval.run(g)
#     print(r)
#     layering = NetworkSimpleLayering()
#     h = layering.run(g)  # 输出的是 Hierarchy
#     print(h)
#     crossing = BarycentricHeuristic()
#     c = crossing.run(h)
#     return c


# d = check_cross()
# print(d)
