from itertools import combinations, pairwise
from types import SimpleNamespace

from graph.ContourBoundaries import boundaries, ordered_pair


def test_pair_against_exhaustive_two_layer_paths():
    rows = [[0], [1, 2, 3], [4, 5, 6], [7]]
    middle = [(a, b) for a in rows[1] for b in rows[2]]
    for mask in range(1 << len(middle)):
        edges = [(a, b) for i, (a, b) in enumerate(middle) if mask & (1 << i)]
        adj = {0: rows[1], 4: [7], 5: [7], 6: [7]}
        for a, b in edges:
            adj.setdefault(a, []).append(b)
        expected = []
        for (a, b), (c, d) in combinations(edges, 2):
            if a < c and b < d:
                gaps = [a-1 + 3-c, b-4 + 6-d]
                expected.append((sum(gaps), max(gaps)))
        cost, peak, left, right = ordered_pair(rows, adj)
        assert (cost, peak) == min(expected, default=(None, None))
        for path in (left, right):
            assert all(v in adj[u] for u, v in pairwise(path))


def test_shared_path_ownership_passes_through_non_strict_parent():
    layers = [[0], [1, 2], [3, 4, 5], [6, 7, 8], [9]]
    paths = dict(a=[0, 1], b=[0, 2], c=[1, 3], d=[3, 6], e=[6, 9],
                 f=[1, 4], g=[4, 7], h=[7, 9], i=[1, 5], j=[5, 6],
                 k=[2, 5], l=[5, 8], m=[8, 9])
    groups = {name: SimpleNamespace(start=s, end=9, branches=keys)
              for name, s, keys in [("outer", 0, "abcdefghijklm"),
                                    ("middle", 1, "cdefghij"), ("inner", 1, "cdefgh")]}
    forest = dict(outer=dict(level=1, parent=None), middle=dict(level=2, parent="outer"),
                  inner=dict(level=3, parent="middle"))
    report = boundaries(groups, forest, layers, paths)
    assert report["outer"]["active"] == ["left", "right"]
    assert report["middle"]["cost"] == 1
    assert report["middle"]["active"] == []
    assert report["inner"]["cost"] == 0
    assert report["inner"]["inherited"] == dict.fromkeys("cde", "outer")
    assert report["inner"]["anchors"][1] == "outer"
    assert report["inner"]["active"] == ["right"]


def test_crossing_paths_have_no_ordered_pair():
    assert ordered_pair([[0], [1, 2], [3, 4], [5]],
                        {0: [1, 2], 1: [4], 2: [3], 3: [5], 4: [5]}) == (None, None, [], [])
