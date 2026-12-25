# coding: utf-8

from graph import Hierarchy


def _ordering_score(h: Hierarchy):
    g = h.graph()
    crossings = h.count_crossings()
    smoothness = 0.0
    for u in g.get_all_nodes():
        if not g.is_dummy_node(u):
            continue
        neighbours = list(g.in_neighbours(u)) + list(g.out_neighbours(u))
        if not neighbours:
            continue
        normalized_neighbours = []
        for v in neighbours:
            layer_size = max(1, len(h.get_layer(v)) - 1)
            normalized_neighbours.append(h.get_pos(v) / layer_size)
        target = sum(normalized_neighbours) / len(normalized_neighbours)
        layer_size = max(1, len(h.get_layer(u)) - 1)
        smoothness += abs(h.get_pos(u) / layer_size - target)
    return crossings, round(smoothness, 9)


def reorder_virtual_nodes(h: Hierarchy) -> bool:
    """Local dummy-node reordering that belongs to the ordering stage."""

    g = h.graph()
    if not any(g.is_dummy_node(u) for u in g.get_all_nodes()):
        return False
    best = _ordering_score(h)
    changed = False
    for _ in range(2):
        accepted = False
        for layer in h.layers:
            i = 0
            while i < len(layer) - 1:
                if not g.is_dummy_node(layer[i]) and not g.is_dummy_node(
                    layer[i + 1]
                ):
                    i += 1
                    continue
                layer[i], layer[i + 1] = layer[i + 1], layer[i]
                h.update_all_nodes_pos()
                candidate = _ordering_score(h)
                if candidate < best:
                    best = candidate
                    accepted = True
                    changed = True
                else:
                    layer[i], layer[i + 1] = layer[i + 1], layer[i]
                    h.update_all_nodes_pos()
                i += 1
        if not accepted:
            break
    return changed
