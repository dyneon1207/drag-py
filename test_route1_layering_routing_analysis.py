# coding: utf-8

import pytest
from igraph import Graph as Digraph

from crossing import (
    BarycentricHeuristic,
    count_all_layer_crossings,
    count_double_layer_crossings,
    count_hierarchy_crossings,
)
from graph import Graph, GraphAttr, Hierarchy, NodeAttr, Subgraph
from layout import Route1Config, SugiyamaLayout
from layering import (
    LpmLayering,
    ShapeAwareLayering,
    backward_reachable,
    boundary_path_analysis,
    boundary_paths,
    candidate_region,
    candidate_regions,
    forward_reachable,
)
from positioning import (
    FastAndSimplePositioning,
    arc_x,
    build_chain_data,
    compute_chain_targets,
    linear_x,
)
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def exhaustive_double_layer_crossings(upper, lower, edges):
    upper_pos = {u: i for i, u in enumerate(upper)}
    lower_pos = {v: i for i, v in enumerate(lower)}
    filtered = [
        (upper_pos[u], lower_pos[v])
        for u, v in edges
        if u in upper_pos and v in lower_pos
    ]
    count = 0
    for i in range(len(filtered)):
        for j in range(i + 1, len(filtered)):
            if filtered[i][0] < filtered[j][0] and filtered[i][1] > filtered[j][1]:
                count += 1
            if filtered[j][0] < filtered[i][0] and filtered[j][1] > filtered[i][1]:
                count += 1
    return count


def test_route1_main_flow_uses_longest_path_baseline_with_endpoint_layers():
    graph = make_graph([(0, 1), (1, 2), (2, 3), (0, 4)])
    layout = SugiyamaLayout(graph, route1_config=Route1Config())
    layout.run()

    report = layout.route1_components[0]
    assignment = report["layer_assignment"]
    assert assignment == {0: 1, 1: 2, 2: 3, 3: 4, 4: 4}
    assert report["strict_direction_valid"] is True
    assert report["sources_aligned"] is True
    assert report["sinks_aligned"] is True
    assert isinstance(layout.layering_module, LpmLayering)
    assert isinstance(ShapeAwareLayering().baseline, LpmLayering)


def test_lpm_layering_fixes_source_and_sink_layers_for_unequal_paths():
    graph = make_graph([(0, 1), (1, 2), (2, 3), (0, 4)])
    h = LpmLayering().run(Subgraph(graph))

    assert h.size() == 4
    assert h.get_rank(0) == 0
    assert h.get_rank(3) == h.size() - 1
    assert h.get_rank(4) == h.size() - 1
    for u in graph.get_all_nodes():
        for v in graph.out_neighbours(u):
            assert h.get_rank(v) >= h.get_rank(u) + 1


def test_fast_double_layer_crossing_matches_exhaustive_and_ignores_shared_endpoints():
    edges = [(0, 2), (0, 3), (1, 2), (1, 3)]
    assert count_double_layer_crossings([0, 1], [2, 3], edges) == 1
    assert (
        count_double_layer_crossings([0, 1], [2, 3], edges)
        == exhaustive_double_layer_crossings([0, 1], [2, 3], edges)
    )
    assert count_double_layer_crossings([0, 1], [2, 3], [(0, 2), (0, 3)]) == 0
    assert count_double_layer_crossings([0, 1], [2, 3], [(0, 2), (1, 2)]) == 0
    assert count_double_layer_crossings([0, 1], [2, 3], []) == 0

    graph = make_graph(
        [(0, 1), (0, 2), (1, 3), (2, 3), (1, 4), (2, 4), (1, 5)]
    )
    h = ShapeAwareLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    BarycentricHeuristic().run(h)
    fast = count_hierarchy_crossings(h)
    edges_list = [
        (u, v)
        for u in h.graph().get_all_nodes()
        for v in h.graph().out_neighbours(u)
    ]
    exhaustive = count_all_layer_crossings(h.layers, edges_list)
    assert fast == exhaustive == h.count_crossings()


def test_candidate_regions_on_expanded_dag_are_stable_and_nested():
    graph = make_graph(
        [
            (0, 1),
            (0, 2),
            (1, 3),
            (1, 4),
            (3, 5),
            (4, 5),
            (2, 5),
            (0, 5),
        ]
    )
    h = LpmLayering().run(Subgraph(graph))
    h.add_dummy_nodes()

    first_forward = forward_reachable(h, 0)
    first_backward = backward_reachable(h, 5)
    region = candidate_region(h, 0, 5)
    assert region == first_forward & first_backward
    assert region == candidate_region(h, 0, 5)
    assert 0 in region and 5 in region
    assert any(h.graph().is_dummy_node(u) for u in region)

    regions = candidate_regions(h)
    outer = next(r for r in regions if r["branch"] == 0 and r["merge"] == 5)
    inner = next(r for r in regions if r["branch"] == 1 and r["merge"] == 5)
    assert set(inner["nodes"]).issubset(set(outer["nodes"]))
    assert inner["id"] in outer["contains"]
    assert outer["id"] in inner["nested_in"]
    assert outer["left_candidates"]
    assert outer["right_candidates"]
    assert candidate_regions(h) == regions


def test_boundary_paths_support_multi_source_sink_region_marks_and_fallback():
    multi = make_graph([(0, 2), (2, 5), (1, 3), (3, 6)])
    analysis = boundary_path_analysis(Subgraph(multi))
    assert len(analysis["paths"]) == 2
    assert set(analysis["paths"][0][1:-1]).isdisjoint(
        set(analysis["paths"][1][1:-1])
    )
    assert len(boundary_paths(Subgraph(multi))) == 2
    assert {entry["direction"] for entry in analysis["candidates"]} == {
        "left",
        "right",
    }

    local_graph = make_graph(
        [(0, 2), (2, 5), (1, 3), (3, 6), (10, 11), (11, 12)]
    )
    local = boundary_path_analysis(
        Subgraph(local_graph), region={0, 1, 2, 3, 5, 6}
    )
    assert local["region"] == [0, 1, 2, 3, 5, 6]
    assert all(
        set(path).issubset({0, 1, 2, 3, 5, 6}) for path in local["paths"]
    )

    ordered = boundary_path_analysis(
        Subgraph(multi),
        ordering={0: 0.0, 1: 1.0, 2: 0.0, 3: 1.0, 5: 0.0, 6: 1.0},
    )
    assert ordered["left_path"][0] == 0
    assert ordered["right_path"][0] == 1

    chain = make_graph([(0, 1), (1, 2)])
    fallback = boundary_path_analysis(Subgraph(chain))
    assert fallback["paths"] is None
    assert fallback["boundary_fallback_reason"]
    assert fallback["soft_penalty"] > 0


def test_chain_targets_separate_boundary_arc_and_internal_linear_without_moving_real_nodes():
    graph = make_graph([(0, 3), (0, 1), (1, 2), (2, 3)])
    h = LpmLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    nodes = {}
    for u in h.graph().get_all_nodes():
        node = NodeAttr()
        node.u = u
        node.size = 15.0 if not h.graph().is_dummy_node(u) else 0.0
        rank = h.get_rank(u)
        node.pos = vec2(100.0 + u * 40.0, 300.0 - rank * 80.0)
        nodes[u] = node

    boundary = boundary_path_analysis(h.graph())
    chain_data = build_chain_data(h)
    boundary_info = compute_chain_targets(
        h, nodes, center=150.0, chain_data=chain_data, boundary_analysis=boundary
    )
    assert boundary_info["boundary_chain_count"] >= 1
    assert boundary_info["targets"]
    for dummy, target_x in boundary_info["targets"].items():
        assert h.graph().is_dummy_node(dummy)
    for real in [0, 1, 2, 3]:
        assert real not in boundary_info["targets"]
    boundary_chains = [
        chain
        for chain in boundary_info["chains"]
        if chain["kind"] == "boundary_arc"
    ]
    assert boundary_chains
    for chain in boundary_chains:
        for dummy, target_x in chain["targets"].items():
            linear = linear_x(chain["start_x"], chain["end_x"], chain["t_values"][dummy])
            assert target_x != pytest.approx(linear)

    internal_info = compute_chain_targets(
        h, nodes, center=150.0, chain_data=chain_data, boundary_analysis=None
    )
    assert internal_info["boundary_chain_count"] == 0
    assert all(
        chain["kind"] == "internal_linear" for chain in internal_info["chains"]
    )
    for chain in internal_info["chains"]:
        for dummy, target_x in chain["targets"].items():
            t = chain["t_values"][dummy]
            assert target_x == pytest.approx(
                linear_x(chain["start_x"], chain["end_x"], t)
            )
            assert target_x == pytest.approx(
                arc_x(chain["start_x"], chain["end_x"], t, 0.0)
            )


def test_route1_report_exposes_boundary_fallback_and_fast_crossing():
    graph = make_graph([(0, 1), (1, 2), (2, 3), (0, 3), (0, 4), (4, 3)])
    layout = SugiyamaLayout(graph, route1_config=Route1Config())
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    report = layout.route1_components[0]
    assert "boundary_fallback_reason" in report
    assert "boundary_candidates" in report
    assert report["ordering_crossing_count"] >= 0
