# coding: utf-8

from typing import Iterable, Sequence


def _stable_counting_sort(items, key_fn, max_key: int):
    buckets = [[] for _ in range(max_key + 1)]
    for item in items:
        buckets[key_fn(item)].append(item)
    return [item for bucket in buckets for item in bucket]


def _merge_count(values):
    if len(values) <= 1:
        return list(values), 0
    mid = len(values) // 2
    left, left_count = _merge_count(values[:mid])
    right, right_count = _merge_count(values[mid:])
    merged = []
    i = j = 0
    count = left_count + right_count
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
            count += len(left) - i
    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged, count


def count_double_layer_crossings(
    upper_order: Sequence,
    lower_order: Sequence,
    edges: Iterable,
) -> int:
    """Count crossings between two adjacent layers in O(E log E)."""

    if not upper_order or not lower_order:
        return 0
    upper_pos = {node: index for index, node in enumerate(upper_order)}
    lower_pos = {node: index for index, node in enumerate(lower_order)}
    positioned = []
    for u, v in edges:
        if u in upper_pos and v in lower_pos:
            positioned.append((upper_pos[u], lower_pos[v]))
    if len(positioned) <= 1:
        return 0
    by_target = _stable_counting_sort(
        positioned, lambda item: item[1], len(lower_order) - 1
    )
    ordered = _stable_counting_sort(
        by_target, lambda item: item[0], len(upper_order) - 1
    )
    targets = [item[1] for item in ordered]
    _, inversions = _merge_count(targets)
    return inversions


def count_all_layer_crossings(layers: Sequence[Sequence], edges: Iterable) -> int:
    edge_list = list(edges)
    total = 0
    for layer_index in range(1, len(layers)):
        total += count_double_layer_crossings(
            layers[layer_index - 1], layers[layer_index], edge_list
        )
    return total


def count_hierarchy_crossings(h) -> int:
    g = h.graph()
    edges = [
        (u, v)
        for u in g.get_all_nodes()
        for v in g.out_neighbours(u)
    ]
    return count_all_layer_crossings(h.layers, edges)


__all__ = [
    "count_double_layer_crossings",
    "count_all_layer_crossings",
    "count_hierarchy_crossings",
]
