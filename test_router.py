# coding: utf-8

from layering import NetworkSimpleLayering
from crossing import BarycentricHeuristic
from igraph import Graph as Digraph
from graph import Graph, GraphAttr
from cycle import DfsCycleRemoval
from test_utils import make_subgraph
from positioning import FastAndSimplePositioning
from vec2 import vec2
from router import SimpleEdgeRouter
from cycle import RevEdges


# TODO test router有待完善
def test_router():
    source = Graph(Digraph(directed=True))
    source.add_edge(0, 1).add_edge(1, 2).add_edge(2, 0).add_edge(1, 3)
    # source.add_edge(0, 1).add_edge(0, 2).add_edge(
    #     0, 3).add_edge(0, 5).add_edge(0, 4).add_edge(0, 6).add_edge(6, 7).add_edge(1, 7).add_edge(0, 7)
    # source.add_edge(0, 7).add_edge(0, 6).add_edge(0, 1).add_edge(
    #     4, 1).add_edge(2, 3).add_edge(1, 2).add_edge(5, 4).add_edge(5, 2).add_edge(3, 1).add_edge(8, 3)
    g = make_subgraph(source)
    dfsremoval = DfsCycleRemoval()
    r = dfsremoval.run(g)
    print(r)
    layering = NetworkSimpleLayering()
    h = layering.run(g)  # 输出的是 Hierarchy
    print(h)
    crossing = BarycentricHeuristic()
    crossing.run(h)
    positioning_module = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning_module.run(h, vec2())
    router_module = SimpleEdgeRouter(GraphAttr, positioning_module.nodes, [])
    router_module.run(h, RevEdges(g))
