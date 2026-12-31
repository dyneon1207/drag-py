from itertools import combinations
from pathlib import Path

import pytest

from contour_regions import read_case
from graph.ContourRegions import Branch, find_regions, region_hierarchy


def test_dominators_match_disjoint_path_enumeration():
    # All 1,024 simple DAGs compatible with this five-vertex ordering.
    ranks = {i: i for i in range(5)}
    pairs = list(combinations(ranks, 2))
    for mask in range(1 << len(pairs)):
        edges = [Branch(str(i), a, b) for i, (a, b) in enumerate(pairs) if mask & (1 << i)]
        paths = {u: [(u,)] for u in ranks}
        expected = set()
        for u in ranks:
            for edge in edges:
                if edge.source == u:
                    paths[edge.target].extend(p + (edge.target,) for p in paths[u])
            for a, b in combinations(paths[u], 2):
                if a[0] == b[0] and u - a[0] >= 2 and not set(a[1:-1]).intersection(b[1:-1]):
                    expected.add((a[0], u))
        assert {(r.start, r.end) for r in find_regions(ranks, edges)} == expected


def test_parallel_branches_count_separately_but_single_long_chain_does_not():
    ranks = {1: 0, 2: 3}
    edges = [Branch("a", 1, 2), Branch("b", 1, 2)]
    assert not list(find_regions(ranks, edges[:1]))
    region, = find_regions(ranks, edges)
    assert region.interior == () and region.branches == ("a", "b")
    assert not list(find_regions({1: 0, 2: 1}, edges))


def test_jc2_reversal_and_unlimited_external_edges():
    source = Path("测试数据/jc2.txt")
    with pytest.raises(ValueError):
        read_case(source)
    ranks, edges = read_case(source, True)
    assert len({e.key for e in edges}) == len(edges) == 144
    assert sum(ranks[e.source] > ranks[e.target] for e in edges) == 5
    regions = {(r.start, r.end): r for r in find_regions(ranks, edges)}
    region = regions[268, 511]
    assert region.span == 11 and region.interior == (22, 81)
    assert set(region.external) == {"e383", "e433", "e436", "e439", "e451"}
    assert Branch("e383", 47, 22) in edges
    assert not regions[266, 264].external
    h = region_hierarchy(regions.values())
    assert set(h["268-511"]["parents"]) == {"268-521", "44-511"}
    assert sum(len(d["parents"]) > 1 for d in h.values()) == 170


def test_jc3_nested_regions_and_raw_edge_identity():
    ranks, edges = read_case(Path("测试数据/jc3.txt"))
    assert len(edges) == 496
    assert len({(e.source, e.target) for e in edges}) == 484
    regions = {(r.start, r.end): r for r in find_regions(ranks, edges)}
    parent = regions[283, 500]
    child = regions[290, 300]
    assert not child.external and child.span == 7 and len(child.interior) == 10
    assert set(child.branches) < set(parent.branches)
    assert set(regions[283, 288].branches) < set(parent.branches)
    h = region_hierarchy(regions.values())
    assert set(h["283-500"]["children"]) == {"290-300", "283-288"}
    assert h["290-300"]["parents"] == ["283-500"]
    assert sum(len(d["parents"]) > 1 for d in h.values()) == 887
    sets = {f"{r.start}-{r.end}": set(r.branches) for r in regions.values()}
    ancestors = {}
    for key, row in h.items():
        parents = row["parents"]
        assert all(key in h[p]["children"] for p in parents)
        ancestors[key] = set(parents).union(*(ancestors[p] for p in parents))
        assert ancestors[key] == {p for p in sets if sets[key] < sets[p]}
        assert all(ancestors[p].isdisjoint(parents) for p in parents)
        assert row["level"] == 1 + max((h[p]["level"] for p in parents), default=0)


def test_forest_optimizes_all_spans_before_coverage_and_contacts():
    from graph.ContourRegions import Region, select_forest

    def region(u, h, interior, size, external=()):
        return Region(u, u+1, h, interior, tuple(f"{u}-{i}" for i in range(size)),
                      (), (), external)

    # The larger branch count blocks a third compatible region of smaller span.
    a = region(1, 8, (90, 91), 10)
    b = region(3, 8, (90,), 4)
    c = region(5, 5, (91,), 3)
    assert set(select_forest([a, b, c], [])) == {"3-4", "5-6"}
    assert set(select_forest([a, b], [])) == {"1-2"}
    assert set(select_forest([a, region(3, 7, (90,), 30), c], [])) == {"1-2"}
    edges = [Branch("x", 90, 99), Branch("y", 3, 99), Branch("z", 3, 98)]
    a = region(1, 8, (90,), 4, ("x",))
    b = region(3, 8, (90,), 4, ("y", "z"))
    assert set(select_forest([a, b], edges)) == {"3-4"}
    assert set(select_forest([b, region(5, 8, (90,), 4)], edges)) == {"5-6"}
    with pytest.raises(TimeoutError):
        select_forest([a], edges, seconds=0)


@pytest.mark.parametrize("case,total,roots,depth,coverage", [
    ("jc2", 23, 4, 10, 87), ("jc3", 79, 12, 23, 383),
])
def test_selected_forest(case, total, roots, depth, coverage):
    from graph.ContourRegions import select_forest
    ranks, edges = read_case(Path(f"测试数据/{case}.txt"), case == "jc2")
    regions = list(find_regions(ranks, edges))
    group = {f"{r.start}-{r.end}": r for r in regions}
    forest = select_forest(regions, edges)
    assert forest == select_forest(reversed(regions), edges)
    outer = [group[k] for k, row in forest.items() if row["parent"] is None]
    assert len(outer) == roots and len(forest) == total
    assert len(set().union(*(r.branches for r in outer))) == coverage
    assert max(row["level"] for row in forest.values()) == depth
    for k, row in forest.items():
        parent = row["parent"]
        if parent is not None:
            assert k in forest[parent]["children"]
            assert set(group[k].branches) < set(group[parent].branches)
            assert row["level"] == forest[parent]["level"] + 1
        assert row["inner"] + row["side"] == len(group[k].external)
    for a, b in combinations(forest, 2):
        if forest[a]["level"] == forest[b]["level"]:
            x, y = group[a], group[b]
            assert set(x.branches).isdisjoint(y.branches)
            assert set(x.interior).isdisjoint((*y.interior, y.start, y.end))
            assert set(y.interior).isdisjoint((x.start, x.end))
    if case == "jc3":
        assert set(forest["283-500"]["children"]) == {"290-300", "283-288"}
