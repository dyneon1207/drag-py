# coding: utf-8

from typing import Optional, Sequence, Any, Tuple, TypeVar, Union, Generic
from io import StringIO
from graph import Graph, vertex_t, edge_t, INVALID_EDGE
from utils import find_list

"""
Subgraph of a given graph - subset of its vertices + all edges between those vertices.

Vertices which are added after the construction are called dummy vertices.
They are equal to the original vertices (there can be eges added or removed between them), but their size is always zero.
They can be used to distinguis between the vertices of the original graph and vertices which were added for "algorithmic" purpouses.
"""


class Subgraph:
    g: Graph
    m_vertices: Sequence[vertex_t]
    m_dummy_border: vertex_t

    # 用户可以自定义要传入的节点集合
    def __init__(self, g: Graph, vertices: Sequence[vertex_t] = []):
        self.g = g

        if len(vertices) != 0:
            self.m_vertices = vertices
            self.m_dummy_border = 1 + max(vertices)
        else:
            self.m_vertices = g.get_all_nodes()
            self.m_dummy_border = g.node_count()

    def get_node_attr(self, u: vertex_t, name: str):
        return self.g.get_node_attr(u, name)

    def get_edge_attr(self, e: edge_t, name: str):
        return self.g.es[e][name]

    def get_uv_edge_attr(self, u: vertex_t, v: vertex_t, name: str, directed=True):
        return self.g.get_uv_edge_attr(u, v, name, directed)

    def get_edge(self, u: vertex_t, v: vertex_t, directed=True) -> edge_t:
        e = self.g.get_eid(u, v, directed=directed, error=False)
        return e if e >= 0 else INVALID_EDGE

    def get_edge_uv_tuple(self, e: edge_t) -> Optional[Tuple[vertex_t, vertex_t]]:
        return self.g.get_edge_uv_tuple(e)

    def set_node_attr(self, u: vertex_t, name: str, value: Any):
        self.g.set_node_attr(u, name, value)

    def set_node_array_attr(self, u: vertex_t, name: str, i: int, value: Any):
        attr = self.g.get_node_attr(u, name)
        if type(attr) == list and i > -1 and i < len(attr):
            attr[i] = value
            self.g.set_node_attr(u, name, attr)

    def get_node_array_attr(self, u: vertex_t, name: str, i: int):
        attr = self.g.get_node_attr(u, name)
        if type(attr) == list and i > -1 and i < len(attr):
            return attr[i]
        return None

    def set_edge_attr(self, e: edge_t, name: str, value: Any):
        self.g.set_edge_attr(e, name, value)

    def set_uv_edge_attr(self, u: vertex_t, v: vertex_t, name: str, value: Any):
        self.g.set_uv_edge_attr(u, v, name, value)

    def set_all_nodes_attr(self, name: str, value: Any):
        self.g.set_all_nodes_attr(name, value)

    def set_all_edges_attr(self, name: str, value: Any):
        self.g.es[name] = value

    def remove_all_nodes_attr(self, name: str):
        self.g.remove_all_nodes_attr(name)

    def remove_all_edges_attr(self, name: str):
        self.g.remove_all_edges_attr(name)

    def node_count(self):
        return len(self.m_vertices)

    def edge_count(self):
        return self.g.edge_count()

    def add_edge(self, u: vertex_t, v: vertex_t):
        self.g.add_edge(u, v)

    def add_dummy_node(self) -> vertex_t:
        u = self.g.add_node()
        self.m_vertices.append(u)
        return u

    def is_dummy_node(self, u: vertex_t):
        return u >= self.m_dummy_border

    def remove_edge(self, u: vertex_t, v: vertex_t):
        self.g.remove_edge(u, v)

    def has_edge(self, u: vertex_t, v: vertex_t):
        return v in self.out_neighbours(u)

    def has_node(self, u: vertex_t):
        return self.g.has_node(u)

    def out_neighbours(self, u: vertex_t) -> Sequence[vertex_t]:
        return self.g.out_neighbours(u)

    def in_neighbours(self, u: vertex_t) -> Sequence[vertex_t]:
        return self.g.in_neighbours(u)

    def neighbours(self, u: vertex_t) -> Sequence[vertex_t]:
        nodes = self.out_neighbours(u)
        nodes.extend(self.in_neighbours(u))
        return nodes

    def out_neighbour(self, u: vertex_t, i: int) -> vertex_t:
        return self.g.out_neighbour(u, i)

    def in_neighbour(self, u: vertex_t, i: int) -> vertex_t:
        return self.g.in_neighbour(u, i)

    def out_degree(self, u: vertex_t) -> int:
        return self.g.out_degree(u)

    def in_degree(self, u: vertex_t) -> int:
        return self.in_degree(u)

    def get_all_nodes(self):
        return self.m_vertices

    def get_all_edges(self):
        return self.g.get_all_edges()

    def get_node(self, i: int):
        return self.m_vertices[i]

    def delete_nodes(self, nodes):
        self.g.delete_nodes(nodes)

    def __str__(self):
        out = StringIO()
        for u in self.g.get_all_nodes():
            out.write("%d: {" % u)
            sep = ""
            for v in self.g.out_neighbours(u):
                out.write(f"{sep}{v}")
                sep = ", "
            out.write("\n")
        return out.getvalue()


# Recursively assign u and all vertices reachable from u in the underlying undirected graph to the same component.


def split_component(g: Graph, component: Sequence[vertex_t], u: vertex_t):
    g.set_node_attr(u, "done", True)
    component.append(u)
    for v in g.out_neighbours(u):
        if not g.get_node_attr(v, "done"):
            split_component(g, component, v)

    for v in g.in_neighbours(u):
        if not g.get_node_attr(v, "done"):
            split_component(g, component, v)


# Split the given graph into connected components represented by subgrapgs.
def split_graph(g: Graph) -> Sequence[Subgraph]:
    components: Sequence[Sequence[vertex_t]] = []
    g.set_all_nodes_attr("done", False)

    for u in g.get_all_nodes():
        if not g.get_node_attr(u, "done"):
            components.append([])
            split_component(g, components[-1], u)

    subgraphs: Sequence[Subgraph] = []
    for component in components:
        subgraphs.append(Subgraph(g, component))
    return subgraphs


# 可以是任意类型


T = TypeVar("T")


class vertex_map(Generic[T]):
    g: Union[Graph, Subgraph]
    name: str
    val: T = None

    def __init__(self, g: Union[Graph, Subgraph], name: str, val: T = None) -> None:
        self.g = g
        self.name = name

        if val is not None:
            self.g.set_all_nodes_attr(name, val)
            # for u in self.g.get_all_nodes():
            #     print(name, u, self.g.get_node_attr(u, name),
            #           id(self.g.get_node_attr(u, name)))
            # print('-----\n')
            self.val = val

    # TODO print 为什么能输出，就是因为有这个 __str__ 魔法函数

    def __str__(self) -> str:
        out = StringIO()
        out.write(f"name: {self.name} ")
        for u in self.g.get_all_nodes():
            out.write(f"{u}: {self.at(u)}, ")
        out.write("\n")
        return out.getvalue()

    def at(self, u: vertex_t):
        return self.g.get_node_attr(u, self.name)

    def set(self, u: vertex_t, val: T):
        self.g.set_node_attr(u, self.name, val)

    def __getitem__(self, u: vertex_t):
        return self.at(u)

    def __setitem__(self, u: vertex_t, val: T):
        self.set(u, val)

    # def add_vertex(self, u: vertex_t):
    # # u = self.g.add_node()
    # # if self.g.is_dummy_no
    # self.set(u, self.val)

    def contains(self, u: vertex_t):
        return self.g.has_node(u)

    def clear(self):
        self.g.remove_all_nodes_attr(self.name)

    def update(self, val: T = None):  # 新增节点属性是none 的话再给它加属性
        self.g.set_node_array_attr(self.name, val, update_node=True)
        for u in self.g.get_all_nodes():
            if self.at(u) is None:
                self.set(u, val)

    # TODO  新增的

    def size(self) -> int:
        return len(self.g.get_all_nodes())

    # def delete_nodes(self, nodes):
    #     return self.g.delete_nodes(nodes)


class edge_map(Generic[T]):
    g: Union[Graph, Subgraph]
    name: str
    val: T = None

    def __init__(self, g: Union[Graph, Subgraph], name: str, val: T = None) -> None:
        self.g = g
        self.name = name

        if val is not None:
            self.g.set_all_edges_attr(name, val)
            # for u in self.g.get_all_nodes():
            #     print(name, u, self.g.get_node_attr(u, name),
            #           id(self.g.get_node_attr(u, name)))
            # print('-----\n')
            self.val = val

    # TODO print 为什么能输出，就是因为有这个 __str__ 魔法函数

    # def __str__(self) -> str:
    #     out = StringIO()
    #     out.write(f"name: {self.name} ")
    #     for u in self.g.get_all_nodes():
    #         out.write(f"{u}: {self.at(u)}, ")
    #     out.write("\n")
    #     return out.getvalue()

    def at(self, e: edge_t):
        return self.g.get_edge_attr(e, self.name)

    def set(self, e: edge_t, val: T):
        self.g.set_edge_attr(e, self.name, val)

    def __getitem__(self, e: edge_t):
        return self.at(e)

    def __setitem__(self, e: edge_t, val: T):
        self.set(e, val)

    def contains(self, e: edge_t):
        return self.g.get_edge_uv_tuple(e) is not None

    def clear(self):
        self.g.remove_all_edges_attr(self.name)

    def update(self, val: T = None):  # 新增节点属性是none 的话再给它加属性
        self.g.set_all_edges_attr(self.name, val, update_mode=True)

    def size(self) -> int:
        return len(self.g.get_all_edges())

    # def delete_nodes(self, nodes):
    #     return self.g.delete_nodes(nodes)


class edge_set:
    data: vertex_map[Sequence[vertex_t]]
    # data: vertex_map[Sequence[vertex_t]]

    def __init__(self, g: Union[Graph, Subgraph], name: str, val: T = None):

        self.data = vertex_map(g, name, val)

    def __str__(self) -> str:
        return str(self.data)

    def contains(self, u: vertex_t, v: vertex_t):
        return self.data.contains(u) and v in self.data[u]

    def insert(self, u: vertex_t, v: vertex_t):
        # self.data.add_vertex(u)
        # print(u, self.data[u], v, id(self.data[u]))
        self.data[u].append(v)

    def remove(self, u: vertex_t, v: vertex_t):
        if not self.data.contains(u):
            return False
        it = find_list(self.data[u], v)
        if it == -1:
            return False
        del self.data[u][it]
        return True
