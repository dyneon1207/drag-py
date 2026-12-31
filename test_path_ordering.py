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


def test_large_component_split_keeps_depth_first_order():
    from graph.Subgraph import split_graph

    g = Graph(Digraph(n=2200, edges=[(v + (v % 2), v + 1 - (v % 2))
                                    for v in range(2199)], directed=True))
    assert list(split_graph(g)[0].get_all_nodes()) == list(range(2200))


def test_ordering_timeout_inside_sweep_keeps_verified_best(monkeypatch):
    h = hierarchy()
    ordering = PathAwareOrdering()
    clock = [0.]
    monkeypatch.setattr("crossing.path_ordering.monotonic", lambda: clock[0])
    original = ordering.barycenter

    def sweep(*args, **kwargs):
        original(*args, **kwargs)
        clock[0] = 2.

    monkeypatch.setattr(ordering, "barycenter", sweep)
    def unexpected_proposal(*args, **kwargs):
        raise AssertionError("DP started after the ordering deadline")

    monkeypatch.setattr(PathOrdering, "proposals", unexpected_proposal)
    ordering.run(h, seconds=1.)
    assert ordering.geometry["order_stop"] == "time_limit"
    assert ordering.vnd_passes == 0
    assert ordering.best_score <= ordering.initial_score
    assert ordering.best_score == PathOrdering(h).score()
    assert all(h.get_pos(u) == j for row in h.layers for j, u in enumerate(row))


def test_ordering_budget_is_validated_and_reported():
    import pytest

    for seconds in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="order_seconds"):
            Route1Config(order_seconds=seconds)
    layout = SugiyamaLayout(network(), route1_config=Route1Config(order_seconds=15))
    layout.run()
    info = layout.route1_components[0]["path_ordering"]["geometry"]
    assert info["order_seconds"] == 15
    assert info["order_stop"] == "completed"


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


def test_complete_score_counts_same_conflict_once():
    search = PathOrdering(hierarchy())
    bounds = {u: (0, 0) for u in search.rank}
    path = max(search.long, key=len)
    bounds[path[1]] = (10, 10)
    assert search._score(bounds, search.paths, 0).infeasible == 1
    assert search._complete_score(bounds, 0).infeasible == 1
    assert search.propagation["chains"] == [(path[0], path[-1])]


def test_complete_score_counts_only_proven_multichain_conflicts(monkeypatch):
    search = PathOrdering(hierarchy())
    bounds = search._bounds()
    base = search._score(bounds, search.paths, search.crossings())
    chains = [(p[0], p[-1]) for p in search.long[:2]]
    conflict = {"status": "conflict", "chains": chains, "layers": [1], "rounds": 1}

    monkeypatch.setattr("crossing.path_ordering.propagate", lambda *args: conflict)
    score = search._complete_score(bounds, search.crossings())
    assert score.infeasible == len(chains)
    assert score[1:] == base[1:]
    assert search.score() == score

    round_limit = dict(conflict, status="round_limit")
    monkeypatch.setattr("crossing.path_ordering.propagate", lambda *args: round_limit)
    score = search._complete_score(bounds, search.crossings())
    assert score == base


def test_conflict_paths_returns_only_reported_long_chains(monkeypatch):
    search = PathOrdering(hierarchy())
    expected = search.long[:2]
    chains = [(p[0], p[-1]) for p in expected]
    report = {"status": "conflict", "chains": chains, "layers": [1], "rounds": 1}
    monkeypatch.setattr("crossing.path_ordering.propagate", lambda *args: report)

    search._complete_score(search._bounds(), search.crossings())
    assert search.conflict_paths() == expected

    search.propagation = dict(report, status="round_limit")
    assert search.conflict_paths() == []


def test_ordering_feedback_targets_conflict_chains(monkeypatch):
    ordering = PathAwareOrdering()
    ordering.random_iters = 0
    ordering.trans = False
    calls = []
    h = hierarchy()
    saved = [row[:] for row in h.layers]
    chain = PathOrdering(h).long[0]
    target = (chain[0], chain[-1])

    def report(layers, paths, bounds):
        if layers != saved:
            return {"status": "stable"}
        return {"status": "conflict", "chains": [target]}

    def coordinate(self, paths, **kwargs):
        calls.append((list(paths), kwargs))
        if kwargs.get("feedback"):
            assert self.layers == saved
            return self.score(), 0
        if kwargs.get("endpoints"):
            self.layers[2].reverse()
            self.refresh()
        return self.score()._replace(infeasible=100), 0

    monkeypatch.setattr(PathOrdering, "coordinate", coordinate)
    monkeypatch.setattr("crossing.path_ordering.propagate", report)
    ordering.run(h)
    assert ordering.feedback_rounds == 1
    paths, options = calls[-1]
    assert paths == [chain]
    assert options == {"wide": True, "endpoints": True, "feedback": True}
    assert ordering.feedback_chains == [target]


def test_solver_rounds_are_printed_individually(capsys):
    from main import print_joint_rounds

    report = {"turn_positioning": {"joint": {"rounds": [
        {"round": 1, "status": "optimal", "cuts_added": 2}
    ]}}}
    print_joint_rounds(report)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("joint_round=")
    assert "'round': 1" in lines[0] and "'cuts_added': 2" in lines[0]
    print_joint_rounds({"turn_positioning": {}})
    assert capsys.readouterr().out == ""


def test_feedback_coordinate_scores_propagation_for_each_candidate(monkeypatch):
    from crossing.path_ordering import OrderingScore

    search = PathOrdering(hierarchy())
    path = search.long[0]
    chain = (path[0], path[-1])
    conflict = {"status": "conflict", "chains": [chain], "layers": [1], "rounds": 1}
    stable = {"status": "stable", "rounds": 1}
    search.propagation = conflict
    original = [search.pos[u] for u in path]
    first = original[:]
    first[2] = (first[2] + 1) % len(search.layers[search.rank[path[2]]])
    second = original[:]
    second[1] = (second[1] + 1) % len(search.layers[search.rank[path[1]]])
    target = second[1]

    def report(*args):
        return stable if search.pos[path[1]] == target else conflict

    monkeypatch.setattr(search, "proposals", lambda p, **kwargs: [first, second])
    monkeypatch.setattr(search, "_score", lambda *args: OrderingScore(len(args[3]), 0, 0, 0))
    monkeypatch.setattr("crossing.path_ordering.propagate", report)
    score, moves = search.coordinate([path], wide=True, endpoints=True, feedback=True)
    assert moves == 1
    assert score.infeasible == 0
    assert search.pos[path[1]] == target


def test_v2_default_uses_fixed_layers_and_reports_actual_order():
    layout = SugiyamaLayout(network(), route1_config=Route1Config())
    layout.run()
    assert isinstance(layout.crossing_module, PathAwareOrdering)
    assert not layout.positioning_module.use_nonuniform_y
    report = layout.route1_components[0]
    assert report["path_ordering"]["best"][0] == report["ordering_crossing_count"]
    assert report["turn_positioning"]["status"] == "feasible"
    assert report["turn_positioning"]["zigzags_after"] == 0
    assert report["acceptance"]["min_gap_satisfied"]
    for row in report["ordering"]:
        assert row == sorted(row, key=lambda u: layout.nodes[u].pos.x)
        assert len({layout.nodes[u].pos.y for u in row}) == 1


def test_outer_terminal_chains_follow_one_ellipse_in_both_directions():
    for reverse in (False, True):
        g = Graph(Digraph(directed=True))
        for path in [(0, 1, 2), (3, 4, 5), (1, *range(6, 22)), (4, 6)]:
            for a, b in pairwise(path):
                g.add_edge(b, a) if reverse else g.add_edge(a, b)
        layout = SugiyamaLayout(g, route1_config=Route1Config())
        layout.run()
        report = layout.route1_components[0]
        assert report["turn_positioning"]["status"] == "feasible"
        assert report["path_ordering"]["geometry"]["ellipse_contour"]
        rows = report["ordering"][::-1] if reverse else report["ordering"]
        assert set((rows[-1][0], rows[-1][-1])) == {2, 5}
        x = lambda u: layout.nodes[u].pos.x
        assert abs(x(0) - x(1)) < 1e-6 and abs(x(3) - x(4)) < 1e-6
        # On an ellipse, squared half-width is quadratic in the equally spaced layer index.
        squared = []
        for row in rows[1:]:
            left, right = x(row[0]), x(row[-1])
            assert abs(left + right - layout.width()) < 1e-6
            squared.append(((right - left) / 2) ** 2)
        second = [a - 2*b + c for a, b, c in zip(squared, squared[1:], squared[2:])]
        assert max(second) < 0 and max(second) - min(second) < 1e-5


def test_vertical_terminal_releases_the_ellipse_boundary():
    from positioning.TurnConstrained import arrange_contour, position_chains
    from crossing.convexity import ellipse_factors
    from vec2 import vec2

    g = Graph(Digraph(directed=True))
    for path in [(0, 1, 2, 3, 4, 5, 6), (0, 7, 8, 9, 10, 11, 6), (0, 12, 13)]:
        for edge in pairwise(path):
            g.add_edge(*edge)
    layout = SugiyamaLayout(g, route1_config=Route1Config())
    layout.__init_module_before_run__()
    h = LpmLayering().run(Subgraph(g))
    longs, _ = h.add_dummy_nodes()
    layout.update_dummy_nodes()
    chain = longs[0].path
    for u in chain[:-1]:
        row = h.get_layer(u)
        row.remove(u)
        row.insert(0, u)
    h.update_all_nodes_pos()
    positioning = layout.positioning_module
    h.ellipse_contour = arrange_contour(positioning, h, [chain])
    assert h.ellipse_contour
    assert all(h.get_pos(u) == 1 for u in chain[:-1])
    dims, _ = positioning.run(h, vec2(0, 0))
    width, report = position_chains(positioning, h, longs, 0, dims.x)
    assert report["status"] == "feasible"
    assert max(abs(layout.nodes[u].pos.x - layout.nodes[13].pos.x) for u in chain) < 1e-6
    factors = ellipse_factors(h.size())
    for i, row in enumerate(positioning.layer_demand(h)[2:-1], 2):
        a, b = row["objects"][0], row["objects"][-1]
        margin = width * (1 - factors[i]) / 2
        assert abs(layout.nodes[a].pos.x - margin - row["b_left"] - row["q"][0] / 2) < 1e-6
        assert abs(width - layout.nodes[b].pos.x - margin - row["b_right"] - row["q"][-1] / 2) < 1e-6


def test_source_and_sink_vertical_chains_repair_a_shared_layer_inversion():
    from positioning.TurnConstrained import (
        _terminal_constraints, _terminal_width_check, align_terminal_order,
    )

    g = Graph(Digraph(directed=True))
    for e in [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (6, 4)]:
        g.add_edge(*e)
    h = LpmLayering().run(Subgraph(g))
    longs, _ = h.add_dummy_nodes()
    source = next(e.path for e in longs if e.path[0] == 6)
    sink = next(e.path for e in longs if e.path[-1] == 5)
    for k in range(h.size()):
        h.layers[k] = list(dict.fromkeys([source[k], k, sink[k]]))
    h.layers[2].reverse()
    h.update_all_nodes_pos()
    saved = [row[:] for row in h.layers]

    def check(limit):
        demands = [dict(objects=row, q=[2] * len(row), g_min=1, b_left=1, b_right=1)
                   for row in h.layers]
        _terminal_constraints(h, demands)
        return _terminal_width_check(demands, [1] * len(demands), limit)

    assert check(100)["status"] == "infeasible"
    h.ellipse_contour = True
    assert align_terminal_order(h)["conflict_layer"] == 3
    assert h.layers == saved
    h.ellipse_contour = False
    info = align_terminal_order(h)
    assert info["changed_layers"] == [3]
    assert info["conflicting_pairs"] == [(6, 5)]
    assert all(h.get_pos(a) < h.get_pos(b) for a, b in zip(source, sink))
    assert all(h.get_pos(u) == i for row in h.layers for i, u in enumerate(row))
    assert check(100)["status"] == "fits"
    assert check(5)["status"] == "exceeds_limit"
    assert not align_terminal_order(h)["changed_layers"]

    # A single badly ordered terminal row must not overturn the entire chain.
    h.layers[0].reverse()
    h.update_all_nodes_pos()
    assert align_terminal_order(h)["changed_layers"] == [1]
    assert all(h.get_pos(a) < h.get_pos(b) for a, b in zip(source, sink))


def test_terminal_slots_restore_a_vertical_column_and_rollback_on_failure(monkeypatch):
    from types import SimpleNamespace
    import positioning.TurnConstrained as tc
    from vec2 import vec2

    layers = [[0, 3], [4, 5, 6, 7, 1, 8], [2, 9]]
    graph = Subgraph(Graph(Digraph(n=10, directed=True, edges=[(0, 1), (1, 2)])))
    h = SimpleNamespace(layers=layers, graph=lambda: graph, update_all_nodes_pos=lambda: None)
    nodes = {v: SimpleNamespace(pos=vec2(0, k * 30), size=1)
             for k, row in enumerate(layers) for v in row}
    demands = [dict(objects=row[:], q=[2] * len(row), b_left=1, b_right=1, g_min=1)
               for row in layers]
    demands[0].update(centered=True, terminal_groups=[[[0, 1, 2]]])
    factors = [1, 1, 1]
    assert tc._terminal_width_check(demands, factors, 19)["status"] == "exceeds_limit"
    args = (h, nodes, demands, [[0, 1, 2]], factors, 19, None, None)
    with monkeypatch.context() as patch:
        patch.setattr(tc, "joint_positions", lambda *a: (None, None, {"status": "time_limit"}))
        info = {}
        assert tc._retry_terminal_slots(*args, info) is None
        assert info["status"] == "time_limit"
        assert layers == [d["objects"] for d in demands]
    info = {}
    _, _, x, _, _, _ = tc._retry_terminal_slots(*args, info)
    assert info["accepted"] and info["changed_layers"] == [2]
    assert layers[1] == [4, 5, 1, 6, 7, 8]
    assert max(x[i] for i in range(3)) - min(x[i] for i in range(3)) < 1e-6


def test_vertical_column_rejects_three_side_changes_but_accepts_two():
    from positioning.TurnConstrained import _vertical_conflicts

    rows = [dict(objects=r) for r in ([0, 4], [5, 1], [2, 6], [7, 3])]
    rows[0]["terminal_groups"] = [[[0, 1, 2, 3]]]
    chains = [[4, 5, 6, 7]]
    assert _vertical_conflicts(rows, chains) == [(0, 4, 7, [1, 2, 3, 4])]
    rows[3]["objects"].reverse()
    assert not _vertical_conflicts(rows, chains)


def test_chain_reinsert_crosses_an_ordinary_node_and_preserves_fixed_slots():
    import positioning.TurnConstrained as tc

    # The two interior slots are exactly x=3 and x=6. A 3,6 zigzag between
    # endpoints at x=4.5 must become either 3,3 or 6,6.
    layers = [[0], [4, 1, 5, 6], [7, 8, 2, 9], [3]]
    rows = [dict(objects=r, q=[2] * len(r), g_min=1) for r in layers]
    rank = {v: i for i, r in enumerate(layers) for v in r}
    fixed = {0: 4.5, 3: 4.5, 4: 0, 6: 9, 7: 0, 9: 9}
    args = rows, [0, 1, 2, 3], rank, fixed, dict.fromkeys(rank, 2), 9
    assert tc._chain_reinsert(*args, tc.monotonic() - 1) is None
    trial = tc._chain_reinsert(*args, tc.monotonic() + 3)
    assert trial[1]["objects"].index(1) == trial[2]["objects"].index(2)
    assert trial[0] is rows[0] and trial[3] is rows[3]
    for k in (1, 2):
        assert [v for v in trial[k]["objects"] if v != k] == [v for v in layers[k] if v != k]
    assert layers[1:3] == [[4, 1, 5, 6], [7, 8, 2, 9]]
    fixed.update({1: 3, 2: 6})
    assert tc._chain_reinsert(*args, tc.monotonic() + 3) is None


def test_slot_hull_forces_free_node_to_left_of_column():
    import positioning.TurnConstrained as tc

    # Only a convex sequence can fit. Its second coordinate cannot exceed 3.
    intervals = {0: (2, 2), 1: (1, 11), 2: (4, 4), 3: (12, 12), 5: (6, 6)}
    chains = [[0, 1, 2, 3]]
    assert not tc._slot_hulls(intervals, chains)
    assert intervals[1] == (1, 3)
    row = [4, 5, 1, 6]
    locked = [4, 5, 6]
    sizes = dict.fromkeys(row, 1)
    coords = {4: 0, 5: 6, 6: 12}
    demands = [dict(objects=row, g_min=1, terminal_groups=[[[5]]])]
    events, slots = tc._side_events(demands, [dict(objects=locked)], chains,
                                    coords, sizes, intervals)
    pos = {v: i for i, v in enumerate(row)}
    _, bounds = next(tc._side_sweep(events, range(1), pos, slots))
    assert tc._fill_terminal_gaps(row, locked, coords, sizes, 1, pos, (), bounds) == [4, 1, 5, 6]


def test_slot_hulls_reject_fixed_zigzag_before_joint_solver():
    import positioning.TurnConstrained as tc
    from types import SimpleNamespace

    layers = [[0, 4], [5, 1], [2, 6], [7, 3]]
    rows = [dict(objects=r, q=[2, 2], b_left=0, b_right=0, g_min=1, anchor=True)
            for r in layers]
    graph = SimpleNamespace(in_neighbours=lambda v: [], out_neighbours=lambda v: [])
    h = SimpleNamespace(graph=lambda: graph, layers=layers)
    info = {}
    assert tc._retry_terminal_slots(h, {}, rows, [[0, 1, 2, 3]], [1] * 4,
                                    10, None, None, info) is None
    assert info["status"] == "interval_conflict"
    assert info["conflict_count"] == 1
    assert layers == [[0, 4], [5, 1], [2, 6], [7, 3]]


def test_chain_direction_is_shared_across_vertical_columns():
    from positioning.TurnConstrained import _side_sweep

    # Crossing A to the right then back left leaves no rightward crossing
    # available at B, even though B alone has only been crossed once.
    events = []
    pos = {}
    for k, (a, b, v) in enumerate([(1, 0, 2), (4, 3, 5), (7, 6, 8), (10, 9, 11)]):
        pos.update({a: 2, b: 1, v: [1.5, 3, 0, 0][k]})
        events.append([((1, 0), a, v, 0, None), ((0, 0), b, v, 0, None)])
    bounds = list(_side_sweep(events, range(4), pos))
    assert bounds[-1][1][9][0] == 1
    events[-1][-1] = ((0, 0), 9, 11, None, False)
    assert list(_side_sweep(events, range(4), pos))[-1][1] is None

    # Both columns individually permit two crossings. Together they require
    # three successive motions (right, left, right), in either sweep order.
    pos[11] = 1.5
    fixed = [[(key, b, v, None, pos[v] < pos[b]) for key, b, v, _, _ in layer]
             for layer in events]
    for order in (range(4), range(3, -1, -1)):
        assert list(_side_sweep(fixed, order, pos))[-1][1] is None


def test_terminal_slots_reserve_switches_for_fixed_end_layers():
    from types import SimpleNamespace
    import positioning.TurnConstrained as tc

    graph = SimpleNamespace(out_neighbours=lambda v: [], in_neighbours=lambda v: [])
    layers = [[0, 4], [5, 1], [8, 2, 6, 9], [7, 3]]
    rows = [dict(objects=r, q=[2] * len(r), b_left=1, b_right=1, g_min=1) for r in layers]
    rows[0]["terminal_groups"] = [[[0, 1, 2, 3]]]
    rows[1]["centered"] = True
    rows[2]["anchor"] = True
    chains = [[4, 5, 6, 7], [0, 1, 2, 3]]
    args = ([1] * 4, 40, graph, tc.monotonic() + 5, chains)
    candidate, status = tc._terminal_slots(rows, *args)
    assert status == "candidate"
    assert candidate[2]["objects"] == [8, 6, 2, 9]
    assert not tc._vertical_conflicts(candidate, chains)
    assert layers[2] == [8, 2, 6, 9]

    # Lock the third comparison too. Neither sweep can fix this order.
    rows[2] = dict(objects=[2, 6], q=[2, 2], b_left=1, b_right=1, g_min=1)
    assert tc._terminal_slots(rows, *args) == (None, "side_infeasible")
    assert rows[2]["objects"] == [2, 6]


def test_terminal_gap_dp_prefers_fewer_crossings_with_nonuniform_widths():
    from positioning.TurnConstrained import _fill_terminal_gaps

    # Putting 2 before 1 removes the crossing to the next layer.
    row = [0, 1, 2, 3]
    sizes = {0: 2, 1: 4, 2: 2, 3: 2}
    pos = {v: v for v in range(6)}
    adj = [{0: [], 1: [5], 2: [4], 3: []}]
    assert _fill_terminal_gaps(row, [0, 1, 3], {0: 0, 1: 7, 3: 14}, sizes, 1, pos, adj) == [0, 2, 1, 3]
    # The cheaper swap would exceed the switch budget.
    assert _fill_terminal_gaps(row, [0, 1, 3], {0: 0, 1: 7, 3: 14}, sizes, 1, pos, adj,
                               bounds={1: (0, 0)}) == row
    assert _fill_terminal_gaps(row, [0, 1, 3], {0: 0, 1: 6, 3: 12}, sizes, 1, pos, adj) is None


def test_centered_terminal_rows_keep_long_branches_vertical():
    g = Graph(Digraph(directed=True))
    for edge in [(0, 1), (1, 2), (2, 3), (3, 4), (5, 2), (1, 6)]:
        g.add_edge(*edge)
    layout = SugiyamaLayout(g, route1_config=Route1Config())
    layout.run()
    for left, right in [(0, 5), (4, 6)]:
        assert abs(layout.nodes[left].pos.x + layout.nodes[right].pos.x - layout.dimensions().x) < 1e-6
    terminal = [p for p in layout.paths if p.u in (0, 5) or p.v in (4, 6)]
    assert len(terminal) == 4
    assert sum(len(p.points) > 2 for p in terminal) == 2
    for path in terminal:
        for a, b in pairwise(path.points):
            assert abs(a.x - b.x) < 1e-6 and a.y > b.y


def test_two_sources_share_neighbor_symmetrically_and_sink_is_centered():
    g = Graph(Digraph(directed=True))
    for edge in [(0, 2), (1, 2), (2, 3)]:
        g.add_edge(*edge)
    layout = SugiyamaLayout(g, route1_config=Route1Config())
    layout.run()
    a, b, junction, sink = (layout.nodes[u].pos for u in range(4))
    assert abs(a.x - b.x) > 1
    assert abs(a.x + b.x - 2 * junction.x) < 1e-6
    assert abs(junction.x - sink.x) < 1e-6
    assert abs(2 * sink.x - layout.dimensions().x) < 1e-6
    assert all(len(p.points) == 2 for p in layout.paths)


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
    assert ordering.best_score.infeasible == 0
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


def test_ordinal_reversals_do_not_force_crossings_when_a_convex_chain_fits():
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
    assert (before.infeasible, before.crossings) == (0, 0)
    assert search.continuity(search.paths)[0] == 2
    assert search.zigzag_branches() == [(1, 12)]
    score, moves = search.coordinate(search.long)
    assert moves == 0
    assert score == before
    assert score.crossings == h.count_crossings()
    assert score.report()[:3] == (0, score.convex, 0)
    search.greedy()
    assert search.score() == before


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
    assert layout.route1_components[0]["turn_positioning"]["chains"] == 1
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


def test_joint_positioning_detects_infeasible_order_and_uses_extra_width():
    from positioning.TurnConstrained import has_extra_turns, solve_positions
    from vec2 import vec2

    rows = [[0, 4], [5, 1], [2, 6], [7, 3]]
    demands = [
        dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0) for row in rows
    ]
    paths = [[0, 1, 2, 3], [4, 5, 6, 7]]
    initial = {u: 5 + 20 * i for row in rows for i, u in enumerate(row)}
    # At width 30 every layer fits, but both chains are forced to turn twice.
    assert solve_positions(demands, paths, initial, 30) == (None, "infeasible")
    xs, status = solve_positions(demands, paths, initial, 50)
    assert status == "feasible"
    assert all(5 <= xs[a] <= xs[b] - 20 <= 25 for a, b in rows)
    for path in paths:
        assert not has_extra_turns([vec2(xs[u], k) for k, u in enumerate(path)])


def test_packed_inner_layers_force_a_real_endpoint_to_move():
    from positioning.TurnConstrained import solve_positions

    rows = [[0], [4, 5, 1], [2, 6, 7], [3]]
    demands = [
        dict(objects=row, q=[10] * len(row), g_min=10, b_left=0, b_right=0)
        for row in rows
    ]
    initial = {u: 5 + 20 * i for row in rows for i, u in enumerate(row)}
    initial[0] = initial[3] = 25
    xs, status = solve_positions(demands, [[0, 1, 2, 3]], initial, 50)
    assert status == "feasible"
    assert (xs[1], xs[2]) == (45, 5)
    assert xs[0] == 45 or xs[3] == 5


def test_steep_segment_clears_neighbor_circle():
    from math import hypot
    from positioning.TurnConstrained import solve_positions

    demands = [
        dict(objects=[0, 1], q=[10, 10], g_min=5, b_left=0, b_right=0),
        dict(objects=[2], q=[10], g_min=5, b_left=0, b_right=0),
    ]
    xs, status = solve_positions(
        demands, [], {0: 5, 1: 20, 2: 105}, 120, [(0, 2, 1, 1, 20, 5)]
    )
    assert status == "feasible"
    distance = (xs[1] - xs[0]) * 20 / hypot(20, xs[2] - xs[0])
    assert distance >= 5 - 1e-6


def test_infeasible_fixed_canvas_preserves_routes_and_reports_failure():
    from positioning import CanvasConfig

    config = Route1Config(canvas=CanvasConfig.fixed(60, 440))
    layout = SugiyamaLayout(network(), route1_config=config)
    layout.run()
    report = layout.route1_components[0]
    assert report["turn_positioning"]["status"] == "infeasible"
    assert not report["accepted"]
    assert not report["width_expansion_applied"]
    assert any(c["type"] == "turn_positioning" for c in layout.conflicts)
    assert len(layout.edges()) == 7


def test_signed_curvature_distinguishes_a_circle_from_an_s_bend():
    from positioning.TurnConstrained import polyline_quality
    from vec2 import vec2

    circle = [vec2(-4, -3), vec2(0, -5), vec2(3, -4), vec2(5, 0)]
    s_bend = [vec2(0, 0), vec2(1, 1), vec2(1, 2), vec2(2, 3)]
    assert polyline_quality([circle])["curvature_variation"] < 1e-12
    assert polyline_quality([circle[:3], circle[1:]])["curvature_variation"] == 0
    quality = polyline_quality([s_bend])
    assert quality["curvature_variation"] > 0
    assert quality["max_turn_deg"] == 45
    assert quality["over_45_deg"] == 0
    assert polyline_quality([s_bend[::-1]]) == quality


def test_smoothing_improves_routed_turns_and_curvature_within_fixed_canvas():
    from positioning import CanvasConfig
    from positioning.TurnConstrained import polyline_quality

    config = Route1Config(canvas=CanvasConfig.fixed(400, 440))
    layout = SugiyamaLayout(network(), route1_config=config)
    layout.run()
    report = layout.route1_components[0]
    turns = report["turn_positioning"]
    assert turns["smoothing"] == "applied"
    before, after = turns["before_smoothing"], turns["after_routing"]
    assert after == polyline_quality(p.points for p in layout.edges())
    assert after["max_turn_deg"] < before["max_turn_deg"]
    assert after["curvature_variation"] < before["curvature_variation"]
    assert turns["zigzags_after"] == 0
    assert report["accepted"]
    assert layout.width() == 400


def test_soft_angle_target_keeps_forced_corner_feasible():
    from positioning.TurnConstrained import solve_positions

    rows = [[0, 3], [4, 1], [2, 5]]
    demands = [
        dict(objects=row, q=[10, 10], g_min=10, b_left=0, b_right=0) for row in rows
    ]
    xs = {u: 5 + 20 * i for row in rows for i, u in enumerate(row)}
    assert solve_positions(demands, [[0, 1, 2]], xs, 30, smooth_step=20) == (xs, "feasible")


def test_smoothing_timeout_keeps_verified_single_turn_layout(monkeypatch):
    from positioning import TurnConstrained
    from pytest import approx

    solve = TurnConstrained.solve_positions

    def timeout(*args, **kwargs):
        if kwargs.get("smooth_step"):
            return None, "time_limit"
        return solve(*args, **kwargs)

    monkeypatch.setattr(TurnConstrained, "solve_positions", timeout)
    layout = SugiyamaLayout(network(), route1_config=Route1Config())
    layout.run()
    turns = layout.route1_components[0]["turn_positioning"]
    assert turns["smoothing"] == "time_limit"
    assert turns["status"] == "feasible"
    assert turns["zigzags_after"] == 0
    assert turns["after_routing"] == approx(turns["before_smoothing"])


def test_order_only_draws_dummy_slots_before_positioning_and_routing(tmp_path, monkeypatch):
    import xml.etree.ElementTree as ET
    from draw.svg_draw import draw_ordering
    from positioning import FastAndSimplePositioning
    from router import SimpleEdgeRouter

    def forbidden(*args, **kwargs):
        raise AssertionError("order-only drawing must stop after ordering")

    monkeypatch.setattr(FastAndSimplePositioning, "run", forbidden)
    monkeypatch.setattr(SimpleEdgeRouter, "run", forbidden)
    g = network()
    edges = g.g.get_edgelist()
    layout = SugiyamaLayout(g, route1_config=Route1Config())
    path = tmp_path / "ordered.svg"
    draw_ordering(layout, str(path))
    svg = ET.parse(path)
    lines = svg.findall(".//{*}polyline")
    assert len(lines) == len(edges)
    assert len(svg.findall(".//{*}circle[@r='23']")) == 6
    dots = svg.findall(".//{*}circle[@r='4']")
    assert len(dots) == 5
    assert sorted((p.get("cx"), p.get("cy")) for p in dots) == sorted(
        tuple(point.split(",")) for line in lines for point in line.get("points").split()[1:-1]
    )
    assert g.g.get_edgelist() == edges and g.node_count() == 6
    assert not layout.edges()


def test_v2_widescreen_canvas_and_export(tmp_path, monkeypatch):
    import struct
    import xml.etree.ElementTree as ET
    from main import main, widescreen_canvas

    for count, demand in [(31, 100), (78, 100), (5, 6000)]:
        canvas = widescreen_canvas([{"R": demand}] * count, 15)
        assert (canvas.width + 20) * 6 == (canvas.height + 50) * 5
        assert canvas.height >= 70 * (count - 1)
        assert canvas.width >= demand
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("1 2\n2 3\n1 3\n")
    for diagnostic in (False, True):
        main("a.txt", order_only=diagnostic)
        stem = "a-v2-order" if diagnostic else "a-v2"
        path = tmp_path / "out" / stem
        svg = ET.parse(path.with_suffix(".svg")).getroot()
        w, h = map(float, svg.attrib["viewBox"].split()[2:])
        assert abs(w * 6 - h * 5) < 1e-6
        assert struct.unpack(">II", path.with_suffix(".png").read_bytes()[16:24]) == (3840, 4608)


def test_junction_contour_stops_before_single_terminal_in_both_directions():
    from main import widescreen_canvas

    for reverse in (False, True):
        g = Graph(Digraph(directed=True))
        for path in [(0, 1, 2, 3, 4, 5, 6), (7, 8, 9, 10, 11, 5)]:
            for a, b in pairwise(path):
                g.add_edge(b, a) if reverse else g.add_edge(a, b)
        layout = SugiyamaLayout(g, route1_config=Route1Config(canvas_for_layers=widescreen_canvas))
        layout.run()
        report = layout.route1_components[0]
        assert report["path_ordering"]["geometry"]["ellipse_contour"]
        assert report["turn_positioning"]["status"] == "feasible"
        rows = report["ordering"][::-1] if reverse else report["ordering"]
        assert rows[-2:] == [[5], [6]]
        mid = layout.width() / 2
        x = [node.pos.x for node in layout.nodes]
        assert abs(x[5]-mid) < 1e-6 and abs(x[6]-mid) < 1e-6
        assert abs(x[0]-x[1]) < 1e-6 and abs(x[7]-x[8]) < 1e-6
        for k,row in enumerate(rows[1:-2], 1):
            assert abs(x[row[0]] + x[row[-1]] - 2*mid) < 1e-6
            assert abs((mid-x[row[0]])**2/(k*(5-k)) - (mid-x[rows[1][0]])**2/4) < 1e-5


def test_v2_presmoothing_has_its_own_time_budget(monkeypatch):
    from main import widescreen_canvas
    from positioning import TurnConstrained

    deadlines = []
    original = TurnConstrained._refine

    def capture(args, nodes, result, report, deadline):
        deadlines.append(deadline - TurnConstrained.monotonic())
        return original(args, nodes, result, report, deadline)

    monkeypatch.setattr(TurnConstrained, "_refine", capture)
    config = Route1Config(canvas_for_layers=widescreen_canvas, widescreen_margin=10)
    layout = SugiyamaLayout(network(), route1_config=config)
    layout.run()
    assert 39 <= deadlines[0] <= 40


def test_widescreen_contour_preserves_junction_and_vertical_terminals():
    from main import widescreen_canvas
    from positioning.CircularContour import arc_x

    g = Graph(Digraph(directed=True))
    for path in [(0, 1, 2, 3, 4, 5, 6), (7, 8, 9, 10, 11, 5)]:
        for a, b in pairwise(path):
            g.add_edge(a, b)
    config = Route1Config(canvas_for_layers=widescreen_canvas, widescreen_margin=10)
    layout = SugiyamaLayout(g, route1_config=config)
    layout.run()
    report = layout.route1_components[0]
    arc = report["turn_positioning"]["circular_contour"]
    assert arc and (arc["first_layer"], arc["last_layer"]) == (2, 6)
    x = [node.pos.x for node in layout.nodes]
    assert abs(x[0]-x[1]) < 1e-6 and abs(x[5]-x[6]) < 1e-6
    for i, row in enumerate(report["ordering"][1:-1]):
        half = arc_x(*arc["endpoints"], i*arc["span"]/6, 1, arc["height"])
        assert abs(x[row[-1]]-x[row[0]]-2*half) < 1e-6
