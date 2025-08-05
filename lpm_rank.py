# coding: utf-8

import math
from graph import Hierarchy, Subgraph
from graph.Graph import INVALID_VERTEX
from lpm import Lpm, OutNeighboursIterator


def rank(g: Subgraph):
    lpm = Lpm(g)

    h = Hierarchy(g, -1)

    # 首先对整个图进行搜索，确定节点的层次
    lpm.global_seach_longest_path()

    for u in g.get_all_nodes():
        h.set_rank(u, lpm.global_layer[u])

    min: int = math.inf
    max: int = -1 * math.inf
    for u in g.get_all_nodes():
        if h.get_rank(u) > max:
            max = h.get_rank(u)
        if h.get_rank(u) < min:
            min = h.get_rank(u)

    h.layers = [[] for _ in range(max - min + 1)]

    for u in g.get_all_nodes():
        h.layers[h.get_rank(u)].append(u)
        h.set_pos(u, len(h.layers[h.get_rank(u)]) - 1)

    # 为添加辅助节点和辅助分支做一些变量的创建和初始化工作
    # TODO: 无需添加虚拟节点，无需构造out_dg

    source = g.get_source()
    target = g.get_target()

    # 进风数组和回风数组
    sources = []
    targets = []

    sources.append(source)
    targets.append(target)

    v = INVALID_VERTEX
    w = INVALID_VERTEX

    flag = False

    while len(sources) > 0 and len(targets) > 0:
        while len(sources) > 0:
            v = sources[0]
            while len(targets) > 0:
                w = targets[0]
                path = lpm.search_longest_path(v, w, OutNeighboursIterator(g))
                if len(path) > 0:
                    lpm.printPath(path)
                    lpm.color_longest_path(path)
                    lpm.printEdgeDrawed()
                    lpm.analyse_longest_path(path, sources, targets)
                    lpm.printSourcesAndTargets(sources, targets)
                    flag = True
                    break
                if flag:
                    break
    return h