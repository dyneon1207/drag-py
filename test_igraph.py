# coding: utf-8

from igraph import Graph as Digraph


def add_attribs_to_graph(dg):
    dg.vs["id"] = 0
    dg.vs["rank"] = 0
    dg.vs["order"] = 0
    dg.vs["mark"] = False
    dg.vs["priority"] = 0
    # dg.vs['orig_in'] = []  # Sequence[edge_t]
    # dg.vs['orig_out'] = []  # Sequence[edge_t]
    # dg.vs['tree_in'] = []  # Sequence[edge_t]
    # dg.vs['tree_out'] = []  # Sequence[edge_t]
    # dg.vs['flat_in'] = []  # Sequence[edge_t]
    # dg.vs['flat_out'] = []  # Sequence[edge_t]
    # dg.vs['other'] = []  # Sequence[edge_t]
    dg.vs["low"] = 0
    dg.vs["lim"] = 0
    dg.vs["par"] = None  # edge_t
    dg.vs["node_type"] = ""
    dg.vs["onstack"] = False
    dg.vs["mval"] = 0.0
    # dg.vs['coord'] = pointf()

    dg.es["id"] = 0
    dg.es["cutvalue"] = 0
    dg.es["tree_index"] = 0
    dg.es["minlen"] = 0
    dg.es["weight"] = 0
    dg.es["count"] = 0
    dg.es["xpenalty"] = 0
    dg.es["to_virt"] = None  # edge_t
    dg.es["to_orig"] = None  # edge_t
    dg.es["edge_type"] = ""


def build_graph():
    dg = Digraph(directed=True)

    dg.add_vertices(7)
    dg.add_edges([(0, 1), (1, 2), (0, 2), (2, 4), (1, 3), (5, 6)])
    # print([v.index for v in dg.vs])
    # print([e.index for e in dg.es])

    # dg.delete_edges(0)
    # print([v.index for v in dg.vs])
    # print([e.index for e in dg.es])
    add_attribs_to_graph(dg)

    for v in dg.vs:
        v["id"] = v.index + 1
    for e in dg.es:
        e["id"] = e.index + 1

    return dg


def test_igraph():
    dg = build_graph()
    print("节点:", [v["id"] for v in dg.vs])
    print(
        "分支:",
        [
            "e%d=(%d->%d)" % (e["id"], dg.vs[e.source]["id"], dg.vs[e.target]["id"])
            for e in dg.es
        ],
    )
    dg.vs["id"] = -1
    print(
        "分支:",
        [
            "e%d=(%d->%d)" % (e["id"], dg.vs[e.source]["id"], dg.vs[e.target]["id"])
            for e in dg.es
        ],
    )
    # print(dg)
    # v = dg.add_vertex()
    # print(v, v.index)
    # print(dg.es[1].tuple)
    # subgraphs = dg.decompose(minelements=2)
    subgraphs = dg.connected_components("weak")
    for g in subgraphs:
        print(g)
        # print([v['id'] for v in g.vs], [e['id'] for e in g.es])
