"""Regression tests for the second positioning step."""
import json
from copy import deepcopy
from math import hypot
from time import monotonic

import pytest

from positioning import TrustRegion as tr
from positioning.ArcDiagnostics import _cover, diagnose


def example():
    x = dict(enumerate([1800., 1440., 1530., 1620., 1710., 1800.]))
    rows = [dict(objects=[i], q=[10], g_min=5, b_left=5, b_right=5) for i in x]
    paths = [(list(x), [1, 2, 3, 4])]
    gap = 4558 / 5
    sag = tr.initial_sag(list(x.values()), gap, 1, paths[0][1])
    return rows, paths, tr.Point(x, {1: sag}, 768.), gap


def test_reweight_real_count_and_regularization():
    rows, paths, point, gap = example()
    def fit(p):
        p.sag[1] = tr.initial_sag([p.x[i] for i in range(6)], gap, 1, paths[0][1])

    chosen, _, stats, report = tr._reweight(
        rows, paths, {1: 1}, [], point, lambda p: gap + 6 * (p.rho - 768) / 5,
        768., 20., [0., 0., 0.], monotonic() + 5, fit, 0,
    )
    assert report["initial"] == 1
    assert report["delta"] > 0 and report["accepted"] >= 1
    assert stats["arcs_outside_band"] == report["final"] == 0
    assert chosen is not point


def test_improved_surrogate_cannot_increase_count(monkeypatch):
    rows, paths, point, gap = example()
    other = [u + 6 for u in range(6)]
    paths.append((other, [1, 2, 3, 4]))
    point.x.update(dict.fromkeys(other, 1800.))
    point.sag[7] = 0.
    weights = []

    def fake_step(*args, **kwargs):
        weights.append(kwargs["weights"])
        trial = deepcopy(point)
        trial.sag[7] = 120.
        return trial, 0., True

    monkeypatch.setattr(tr, "_step", fake_step)
    chosen, _, _, report = tr._reweight(
        rows, paths, {1: 1, 7: 1}, [], point, lambda _: gap, 768., 20.,
        [0., 0., 0.], monotonic() + 5, lambda _: None, 0,
    )
    assert weights[0][7] == pytest.approx(1 / tr.WEIGHT_DELTA)
    assert weights[0][1] < weights[0][7]
    assert chosen is point and report["accepted"] == 0


@pytest.mark.parametrize("q", [0, -7.5, 7.5])
@pytest.mark.parametrize("sign", [1, -1])
def test_outer_cover_never_discards_known_witness(q, sign):
    n = 6
    length = hypot(q, n)
    for fraction in (0, .001, .31, .75, 1):
        s = sign * fraction * tr.arc_bound(q, n)
        ratio = 2 * abs(s) / length
        xs = [q*i/n + tr.arc_offset(q, n, s, i/n - .5)[0] for i in range(1, n)]
        cover, _ = _cover(q, n, sign, [(i, a, a) for i, a in enumerate(xs, 1)], 0.)
        assert any(a - 1e-12 <= ratio <= b + 1e-12 for a, b in cover)


def test_conflicting_layers_exclude_all_shared_sags():
    first = [(1, 0., 0.)]
    second = [(3, -1., -1.)]
    for intervals in [first, second]:
        assert _cover(0, 6, 1, intervals, .01)[0]
    assert not _cover(0, 6, 1, first + second, .01)[0]


def test_diagnostics_do_not_modify_layout_or_claim_timeout_infeasible():
    rows, paths, point, gap = example()
    original = deepcopy((rows, paths, point))
    args = rows, paths, {1: 1}, [], point, gap, 768., 20.
    safety, band = diagnose(*args, seconds=0)["thresholds"]
    assert safety["status"] == "feasible" and not safety["branches"]
    branch = band["branches"][0]
    assert branch["D1"]["status"] == branch["opposite_D1"]["status"] == "feasible"
    assert branch["D4"]["status"] == band["status"] == "unknown"
    assert not band["joint"]["D2"]["attempts"]
    band = diagnose(*args)["thresholds"][1]
    assert band["joint"]["D2"]["status"] == "feasible"
    assert band["branches"][0]["suggestion"] == "D1"
    assert (rows, paths, point) == original


def test_diagnostics_export_original_orientation(tmp_path):
    from main import write_arc_diagnostics
    from graph import Graph
    from igraph import Graph as Digraph

    graph = Graph(Digraph(n=6, edges=[(5, 0)], directed=True))
    graph.g.vs["label"] = [100 + u for u in range(6)]
    rows, paths, point, gap = example()
    result = diagnose(rows, paths, {1: 1}, [], point, gap, 768., 20., seconds=0)
    reports = [{"turn_positioning": {"trust_region": {"diagnostics": result}}}]
    write_arc_diagnostics(graph, reports, tmp_path / "test.svg")
    data = json.loads((tmp_path / "test.diagnostics.json").read_text(encoding="utf-8"))
    assert data[0]["thresholds"][1]["branches"][0]["original_labels"] == [105, 100]
