# coding: utf-8

import pytest
from igraph import Graph as Digraph

from crossing import BarycentricHeuristic
from graph import Graph, GraphAttr, Subgraph
from layout import Route1Config, SugiyamaLayout
from layering import LpmLayering, ShapeAwareLayering
from positioning import (
    FastAndSimplePositioning,
    SpacingConfig,
    TargetEllipseSpacingOptimizer,
    compute_spacing_weights,
)
from crossing.VirtualNodeOrdering import reorder_virtual_nodes
from vec2 import vec2


def make_graph(edges):
    graph = Graph(Digraph(directed=True))
    for edge in edges:
        graph.add_edge(*edge)
    return graph


def test_d_k_screening_records_values_and_uses_dummy_count():
    graph = make_graph([(0, 1), (1, 2), (2, 3), (0, 3)])
    h = LpmLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    positioning = FastAndSimplePositioning(GraphAttr)
    ys = positioning.nonuniform_layer_y(h, 400, 300, 80)

    assert ys[0] == 0.0 and ys[-1] == 300.0
    screening = positioning.vertical_diagnostics["d_k_screening"]
    assert screening["n"] == [1, 1, 1, 1]
    assert screening["d"] == [0, 1, 1, 0]
    assert screening["D_k"] == pytest.approx([0.0, 15.0, 15.0, 0.0])
    assert screening["feasible"] is True
    assert positioning.vertical_diagnostics["d_k_screening_values"] == pytest.approx(
        [0.0, 15.0, 15.0, 0.0]
    )


def test_endpoint_protection_and_internal_horizontal_overflow_diagnostic():
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])
    h = ShapeAwareLayering().run(Subgraph(graph))
    positioning = FastAndSimplePositioning(GraphAttr, nodes=None, boxes=None)
    positioning.run(h, vec2())
    demands = positioning.layer_demand(h)
    widths_before = [list(d["q"]) for d in demands]
    positioning.conflicts = []
    positioning.apply_target_layer_widths(
        h, [10.0, 10.0, 10.0], 150.0
    )

    internal = [c for c in positioning.conflicts if c.get("layer") == 1]
    assert internal
    conflict = internal[0]
    assert conflict["code"] == "HORIZONTAL_OVERFLOW"
    assert conflict["diagnostic"] == "HORIZONTAL_OVERFLOW"
    assert conflict["layer_index"] == 1
    for key in (
        "overflow",
        "target_width",
        "required_width",
        "object_widths",
        "minimum_gaps",
        "layer_index",
    ):
        assert key in conflict
    assert conflict["overflow"] == pytest.approx(
        demands[1]["R"] - 10.0, abs=1e-6
    )
    assert conflict["object_widths"] == demands[1]["q"]
    assert positioning.horizontal_overflow_diagnostics
    assert positioning.horizontal_overflow_diagnostics[0]["type"] == (
        "HORIZONTAL_OVERFLOW"
    )

    diagnostics = positioning.horizontal_diagnostics
    assert diagnostics["endpoint_capacity_mode"] == "endpoint_protection"
    endpoint = diagnostics["endpoint_capacity"]
    assert len(endpoint["layers"]) == 2
    assert all(layer["protected_width"] >= layer["required_width"] for layer in endpoint["layers"])
    assert not any(layer["layer_index"] == 1 for layer in endpoint["layers"])
    assert diagnostics["horizontal_adjustment_status_code"] == "HORIZONTAL_OVERFLOW"
    waves_after = [list(d["q"]) for d in positioning.layer_demand(h)]
    assert waves_after == widths_before


def test_target_ellipse_spacing_optimizer_natural_whitespace_and_caps():
    assert TargetEllipseSpacingOptimizer.target_width_for_layer(0.0, 400, 200) == 0.0
    assert TargetEllipseSpacingOptimizer.target_width_for_layer(
        100.0, 400, 200
    ) == pytest.approx(400.0)
    assert TargetEllipseSpacingOptimizer.target_width_for_layer(
        300.0, 400, 200
    ) == 0.0

    natural = TargetEllipseSpacingOptimizer(
        SpacingConfig(min_gap=50.0)
    ).allocate_layer(
        layer_index=1,
        target_width=600.0,
        object_widths=[30.0, 30.0, 30.0],
        min_gaps=[50.0, 50.0],
        left_margin=25.0,
        right_margin=25.0,
        center_x=300.0,
    )
    assert natural["gaps"] == pytest.approx([50.0, 50.0])
    assert natural["occupied_width"] == pytest.approx(240.0)
    assert natural["overflow"] == 0.0
    assert natural["overflow_diagnostic"] is None
    left = min(x - q / 2 for x, q in zip(natural["positions"], [30, 30, 30]))
    right = max(x + q / 2 for x, q in zip(natural["positions"], [30, 30, 30]))
    assert left >= 300.0 - 600.0 / 2
    assert right <= 300.0 + 600.0 / 2

    preferred = TargetEllipseSpacingOptimizer(
        SpacingConfig(min_gap=50.0, preferred_gap=70.0)
    ).allocate_layer(
        layer_index=1,
        target_width=600.0,
        object_widths=[30.0, 30.0, 30.0],
        min_gaps=[50.0, 50.0],
        left_margin=25.0,
        right_margin=25.0,
        center_x=300.0,
    )
    assert preferred["gaps"] == pytest.approx([70.0, 70.0])
    assert preferred["occupied_width"] == pytest.approx(280.0)

    maxed = TargetEllipseSpacingOptimizer(
        SpacingConfig(min_gap=50.0, max_gap=60.0)
    ).allocate_layer(
        layer_index=1,
        target_width=600.0,
        object_widths=[30.0, 30.0, 30.0],
        min_gaps=[50.0, 50.0],
        left_margin=25.0,
        right_margin=25.0,
        center_x=300.0,
    )
    assert maxed["gaps"] == pytest.approx([60.0, 60.0])

    weighted = TargetEllipseSpacingOptimizer(
        SpacingConfig(min_gap=50.0, preferred_gap=500.0),
        weights=[1.0, 0.0],
    ).allocate_layer(
        layer_index=1,
        target_width=600.0,
        object_widths=[30.0, 30.0, 30.0],
        min_gaps=[50.0, 50.0],
        left_margin=25.0,
        right_margin=25.0,
        center_x=300.0,
    )
    assert weighted["gaps"][0] > weighted["gaps"][1]
    assert weighted["gaps"][1] == pytest.approx(50.0)


def test_spacing_weights_are_independent_function_and_validated():
    center = compute_spacing_weights(4)
    assert sum(center) == pytest.approx(1.0)
    assert len(center) == 4
    custom = compute_spacing_weights(2, [1.0, 3.0])
    assert custom == pytest.approx([0.25, 0.75])
    with pytest.raises(ValueError):
        compute_spacing_weights(2, [1.0])
    with pytest.raises(ValueError):
        compute_spacing_weights(2, [-1.0, 1.0])


def test_single_object_and_endpoint_protection_in_optimizer():
    single = TargetEllipseSpacingOptimizer(
        SpacingConfig(min_gap=50.0)
    ).allocate_layer(
        layer_index=1,
        target_width=400.0,
        object_widths=[40.0],
        min_gaps=[],
        left_margin=20.0,
        right_margin=20.0,
        center_x=200.0,
    )
    assert single["positions"] == pytest.approx([200.0])
    assert single["gaps"] == []
    assert single["overflow"] == 0.0

    endpoint = TargetEllipseSpacingOptimizer(
        SpacingConfig(min_gap=50.0)
    ).allocate_layer(
        layer_index=0,
        target_width=10.0,
        object_widths=[30.0, 30.0],
        min_gaps=[50.0],
        left_margin=25.0,
        right_margin=25.0,
        center_x=200.0,
        is_endpoint=True,
    )
    assert endpoint["overflow"] == 0.0
    assert endpoint["overflow_diagnostic"] is None
    assert endpoint["effective_target_width"] >= endpoint["required_width"]
    assert endpoint["endpoint_capacity"]["mode"] == "endpoint_protection"
    assert endpoint["endpoint_capacity"]["protected_width"] >= (
        25.0 + 25.0 + 60.0 + 50.0
    )


def test_horizontal_stage_preserves_layers_ranks_and_dummy_order():
    graph = make_graph(
        [(i, i + 1) for i in range(8)] + [(0, 8)]
    )
    h = ShapeAwareLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    BarycentricHeuristic().run(h)
    layers_before = [list(layer) for layer in h.layers]
    ranks_before = {u: h.get_rank(u) for u in h.graph().get_all_nodes()}
    positioning = FastAndSimplePositioning(
        GraphAttr, target_aspect_ratio=1.5, max_width_scale=3.0
    )
    dims, _ = positioning.run(h, vec2())
    positioning.apply_target_layer_widths(
        h, positioning.target_widths, dims.x / 2
    )

    assert [list(layer) for layer in h.layers] == layers_before
    assert {u: h.get_rank(u) for u in h.graph().get_all_nodes()} == ranks_before
    for layer, before in zip(h.layers, layers_before):
        assert layer == before
    for u in h.graph().get_all_nodes():
        for v in h.graph().out_neighbours(u):
            assert h.get_rank(v) >= h.get_rank(u) + 1


def test_ordering_stage_has_virtual_node_reorder_helper():
    graph = make_graph(
        [(0, 1), (1, 2), (2, 3), (3, 4), (0, 4), (0, 5), (5, 4)]
    )
    h = ShapeAwareLayering().run(Subgraph(graph))
    h.add_dummy_nodes()
    # Dummy nodes are allowed to be swapped by ordering stage helper.
    changed = reorder_virtual_nodes(h)
    assert changed is True
    layers = [list(layer) for layer in h.layers]
    for layer in layers:
        real_order = [
            u for u in layer if not h.graph().is_dummy_node(u)
        ]
        assert real_order == sorted(real_order, key=lambda u: h.get_pos(u))
    for u in h.graph().get_all_nodes():
        for v in h.graph().out_neighbours(u):
            assert h.get_rank(v) >= h.get_rank(u) + 1


def test_route1_report_exposes_d_k_and_endpoint_capacity_fields():
    graph = make_graph([(0, 1), (0, 2), (1, 3), (2, 3)])
    layout = SugiyamaLayout(
        graph, route1_config=Route1Config()
    )
    layout.reg_module(ShapeAwareLayering())
    layout.run()

    report = layout.route1_components[0]
    assert "d_k_screening_values" in report
    assert len(report["d_k_screening_values"]) == report["layer_count"]
    assert report["endpoint_capacity_mode"] == "endpoint_protection"
    assert report["endpoint_capacity"]["mode"] == "endpoint_protection"
