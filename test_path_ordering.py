from itertools import combinations_with_replacement, pairwise, product

from igraph import Graph as Digraph

from crossing import PathAwareOrdering, count_hierarchy_crossings
from crossing.path_ordering import PathOrdering, interval_conflict
from graph import Graph, Subgraph
from layering import LpmLayering
from layout import Route1Config, SugiyamaLayout


def network():
    g = Graph(Digraph(directed=True))
    for edge in [(0, 1), (1, 2), (2, 3), (3, 4), (0, 4), (0, 5), (5, 4)]:
        g.add_edge(*edge)
    return g


def hierarchy():
    h = LpmLayering().run(Subgraph(network()))
    h.add_dummy_nodes()
    h.layers[2].reverse()
    h.update_all_nodes_pos()
    return h


def test_interval_conflict_matches_discrete_one_turn_feasibility():
    def continuous(xs):
        diffs = [b - a for a, b in pairwise(xs) if a != b]
        return sum(a * b < 0 for a, b in pairwise(diffs)) <= 1

    for intervals in product(combinations_with_replacement(range(3), 2), repeat=4):
        feasible = any(
            continuous(xs) for xs in product(*(range(a, b + 1) for a, b in intervals))
        )
        assert (interval_conflict(intervals) == 0) == feasible


def test_whole_chain_dp_and_rollback(monkeypatch):
    h = hierarchy()
    search = PathOrdering(h)
    before = search.score()
    real = [[u for u in row if u not in search.dummy] for row in h.layers]
    score, moves = search.coordinate(search.long)
    assert moves > 0 and score < before
    assert score.crossings == h.count_crossings()
    assert real == [[u for u in row if u not in search.dummy] for row in h.layers]
    saved = [row[:] for row in h.layers]
    path = max(search.long, key=len)
    slots = [h.get_pos(u) for u in path]
    slots[2] = (slots[2] + 1) % len(h.get_layer(path[2]))
    monkeypatch.setattr(search, "proposals", lambda p, **kwargs: [slots])
    assert search.coordinate([path]) == (score, 0)
    assert h.layers == saved
    assert all(
        h.get_pos(u) == i == search.pos[u] for row in saved for i, u in enumerate(row)
    )


def test_equal_crossings_keep_better_order_and_fixed_ranks():
    h = hierarchy()
    ranks = {u: h.get_rank(u) for row in h.layers for u in row}
    ordering = PathAwareOrdering()
    ordering.run(h)
    assert ordering.best_score <= ordering.initial_score
    assert ordering.best_score == PathOrdering(h).score()
    assert ordering.min_cross == count_hierarchy_crossings(h) == h.count_crossings()
    assert all(
        ranks[u] == h.get_rank(u) == k and h.get_pos(u) == j
        for k, row in enumerate(h.layers)
        for j, u in enumerate(row)
    )
    saved = [row[:] for row in h.layers]
    ordering.run(h)
    assert h.layers == saved


def test_v2_default_uses_fixed_layers_and_reports_actual_order():
    layout = SugiyamaLayout(network(), route1_config=Route1Config())
    layout.run()
    assert isinstance(layout.crossing_module, PathAwareOrdering)
    assert not layout.positioning_module.use_nonuniform_y
    report = layout.route1_components[0]
    assert report["path_ordering"]["best"][0] == report["ordering_crossing_count"]


def test_greedy_improves_continuity_at_equal_crossings():
    g = network()
    for edge in [(1, 6), (6, 4), (0, 7), (7, 2)]:
        g.add_edge(*edge)
    h = LpmLayering().run(Subgraph(g))
    longs, _ = h.add_dummy_nodes()
    chains = {e.orig.u: e.path[1:-1] for e in longs}
    a, b, c = chains[0]
    d, e = chains[5]
    (f,) = chains[6]
    h.layers = [[0], [a, 1, 5, 7], [6, b, d, 2], [f, c, e, 3], [4]]
    h.update_all_nodes_pos()
    search = PathOrdering(h)
    before = search.score()
    search.greedy()
    after = search.score()
    assert before.crossings == after.crossings == h.count_crossings() == 2
    assert after < before


def test_top_k_rechecks_global_cost_even_if_first_choice_is_unchanged():
    h = hierarchy()
    h.layers = [[0], [1, 6, 5], [2, 7, 9], [3, 8, 10], [4]]
    h.update_all_nodes_pos()
    search = PathOrdering(h)
    before = search.score()
    path = (0, 6, 7, 8, 4)
    score, accepted = search.coordinate([path])
    assert accepted == 1
    assert score[:3] == before[:3] == (0, 0, 0)
    assert score[3] < before[3]
    assert [h.get_pos(u) for u in path] == [0, 2, 2, 2, 0]


def test_after_expansion_no_greedy_lexicographic_improvement_left():
    g = Graph(Digraph(directed=True))
    edges = [
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 4),
        (4, 5),
        (1, 6),
        (6, 5),
        (0, 7),
        (7, 2),
        (3, 8),
        (8, 5),
        (1, 9),
        (9, 5),
        (2, 10),
        (10, 5),
        (1, 4),
        (0, 4),
        (3, 5),
    ]
    for edge in edges:
        g.add_edge(*edge)
    h = LpmLayering().run(Subgraph(g))
    h.add_dummy_nodes()
    ordering = PathAwareOrdering()
    ordering.run(h)
    search = PathOrdering(h)
    assert ordering.best_score == search.score()
    search.greedy()
    assert search.score() >= ordering.best_score
    assert ordering.best_score.zigzags == 0
    assert ordering.min_cross == ordering.best_score.crossings <= 2


def test_endpoint_candidates_include_all_incident_crossings():
    g = Graph(Digraph(directed=True))
    for edge in [
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 4),
        (4, 5),
        (0, 6),
        (6, 7),
        (7, 8),
        (8, 9),
        (9, 5),
        (1, 4),
        (1, 7),
        (3, 9),
        (2, 8),
        (6, 9),
    ]:
        g.add_edge(*edge)
    h = LpmLayering().run(Subgraph(g))
    edges, _ = h.add_dummy_nodes()
    paths = {e.orig.u: tuple(e.path) for e in edges}
    a, b = paths[1][1:-1]
    c, d = paths[6][1:-1]
    h.layers = [[0], [6, 1], [7, c, a, 2], [d, b, 3, 8], [9, 4], [5]]
    h.update_all_nodes_pos()
    search = PathOrdering(h)
    path = paths[6]
    saved = [row[:] for row in h.layers]
    candidates = search.proposals(path, wide=True, endpoints=True)
    assert len(candidates) == 4
    assert any(slots[0] != 0 or slots[-1] != 0 for slots in candidates)
    costs = {}
    for slots in product(range(2), range(4), range(4), range(2)):
        for u, slot in zip(path, slots):
            k = h.get_rank(u)
            row = saved[k][:]
            row.remove(u)
            row.insert(slot, u)
            h.layers[k][:] = row
        h.update_all_nodes_pos()
        costs[slots] = h.count_crossings()
    for row, original in zip(h.layers, saved):
        row[:] = original
    h.update_all_nodes_pos()
    assert all(costs[slots] == min(costs.values()) for slots in candidates)
    result, moves = search.coordinate([path], wide=True, endpoints=True)
    assert moves == 1
    assert result.crossings == min(costs.values()) == h.count_crossings()
    assert result == PathOrdering(h).score()


def test_expanded_neighborhood_can_reach_an_omitted_slot():
    g = Graph(Digraph(directed=True))
    for j in range(1, 10):
        g.add_edge(0, j)
        g.add_edge(j, 10)
    g.add_edge(0, 10)
    h = LpmLayering().run(Subgraph(g))
    edges, _ = h.add_dummy_nodes()
    h.update_all_nodes_pos()
    path = tuple(edges[0].path)
    search = PathOrdering(h)
    assert 2 not in search._slots(path, 1)
    assert list(search._slots(path, 1, wide=True)) == list(range(10))
    assert list(search._slots(path, 0, wide=True)) == [0]


def test_zero_extra_turns_take_priority_over_zero_crossings():
    g = Graph(Digraph(directed=True))
    for edge in [
        (0, 3),
        (3, 6),
        (6, 8),
        (8, 11),
        (1, 12),
        (2, 4),
        (2, 5),
        (4, 7),
        (5, 7),
        (7, 9),
        (7, 10),
        (9, 13),
        (10, 13),
    ]:
        g.add_edge(*edge)
    h = LpmLayering().run(Subgraph(g))
    edges, _ = h.add_dummy_nodes()
    a, b, c = edges[0].path[1:-1]
    h.layers = [[0, 1, 2], [3, a, 4, 5], [6, b, 7], [8, c, 9, 10], [11, 12, 13]]
    h.update_all_nodes_pos()
    search = PathOrdering(h)
    before = search.score()
    assert (before.zigzags, before.crossings) == (2, 0)
    assert search.zigzag_branches() == [(1, 12)]
    score, moves = search.coordinate(search.long)
    assert moves == 1
    assert (score.zigzags, score.crossings) == (0, 2)
    assert not search.zigzag_branches()
    assert score < before
    assert score.crossings == h.count_crossings()
    assert score.report()[:3] == (2, score.interval, 0)
    search.greedy()
    assert search.score().zigzags == 0


def test_feedback_chain_is_not_a_forward_zigzag_but_still_counts_crossings():
    h = hierarchy()
    order = PathOrdering(h)
    path = max(order.long, key=len)
    for v, slot in zip(path[1:-1], [0, 2, 0]):
        row = h.get_layer(v)
        row.remove(v)
        row.insert(slot, v)
    h.update_all_nodes_pos()
    order.refresh()
    assert order.continuity([path])[0] == 2
    h.reversed_branches = {(path[0], path[-1])}
    diagnostic = PathOrdering(h)
    assert diagnostic.continuity([path])[0] == 0
    assert (path[0], path[-1]) not in diagnostic.zigzag_branches()
    assert diagnostic.crossings() == order.crossings() == h.count_crossings() > 0


def test_cycle_removed_preserves_feedback_identity_through_dummy_insertion():
    g = Graph(Digraph(directed=True))
    for edge in [(0, 1), (1, 2), (2, 3), (3, 4), (4, 1), (4, 5)]:
        g.add_edge(*edge)
    layout = SugiyamaLayout(g, route1_config=Route1Config(mode="cycle_removed"))
    layout.run()
    report = layout.route1_components[0]["path_ordering"]
    assert report["reversed_branches"] == [(4, 1)]
    assert (1, 4) not in report["zigzag_branches"]
    assert any(
        (edge.u, edge.v) == (4, 1) and len(edge.points) >= 4 for edge in layout.edges()
    )


def test_visible_zigzags_ignore_vertical_runs_and_arrow_direction():
    from main import has_extra_turns
    from vec2 import vec2

    for xs, expected in [
        ([0, 0, 0, 1], False),
        ([0, 3, 3, 3, 2], False),
        ([0, 3, 3, 2, 2, 4], True),
        ([0, 3, 3 - 1e-10, 4], False),
    ]:
        points = [vec2(x, y) for y, x in enumerate(xs)]
        assert has_extra_turns(points) is expected
        assert has_extra_turns(points[::-1]) is expected
