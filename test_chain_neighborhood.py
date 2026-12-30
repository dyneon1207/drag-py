"""Local coordination must preserve the frozen layout and global acceptance criteria."""
from copy import deepcopy
from time import monotonic

import pytest

from positioning import ChainNeighborhood as local
from positioning.TrustRegion import Point, initial_sag


def scenario():
    x = dict(enumerate([1800., 1440., 1530., 1620., 1710., 1800.]))
    rows = [dict(objects=[i], q=[10], g_min=5, b_left=5, b_right=5) for i in x]
    paths = [(list(x), [1, 2, 3, 4])]
    d = 4558 / 5
    sag = initial_sag(list(x.values()), d, 1, paths[0][1])
    point = Point(x, {1: sag}, 768.)
    return rows, paths, {1: 1}, [], point, lambda p: d + 6*(p.rho-768.)/5, 768., 20., [0.]*3


def test_neighbors_and_shared_endpoints_open_entire_chains():
    paths = [([0, 1, 2, 3], [1, 2]), ([4, 5, 6, 7], [1, 2]),
             ([3, 8, 9, 10], [1, 2]), ([11, 12, 13, 14], [1, 2])]
    rows = [dict(objects=r) for r in ([0, 4, 11], [1, 5, 12], [2, 6, 13],
                                     [3, 7, 14], [8], [9], [10])]
    first, second, third = local.neighborhoods(rows, paths, paths[0][0])
    assert first == {1, 2}
    assert second == {1, 2, 5, 6}
    assert third == set(range(10))


def test_real_local_step_fixes_endpoints_and_unrelated_nodes():
    args = scenario()
    rows, _, _, _, point = args[:5]
    for i, row in enumerate(rows):
        row["objects"].append(6+i)
        row["q"].append(10)
        point.x[6+i] = 2100.
    before = deepcopy(point)
    result, _, stats, report = local.coordinate(*args, monotonic()+5)
    assert report["gains"] == [1, 0, 0, 0]
    assert report["initial_count"] == 1 and stats["arcs_outside_band"] == 0
    assert report["reason"] == "zero"
    assert result.rho == point.rho
    assert point == before
    assert all(result.x[u] == point.x[u] for u in [0, *range(5, 12)])


def test_no_gain_restores_input_and_reaches_global_scope(monkeypatch):
    args = scenario()
    before = deepcopy(args[4])
    modes = []

    def unchanged(*call, **kwargs):
        modes.append(kwargs["fixed_scale"])
        return deepcopy(call[4]), 0., True

    monkeypatch.setattr(local, "_step", unchanged)
    result, _, _, report = local.coordinate(*args, monotonic()+5)
    assert result is args[4] and result == before
    assert not report["accepted"]
    assert modes[0] and not modes[-1]
    assert report["attempts"][-1] == 3


def test_expired_deadline_never_starts_an_lp(monkeypatch):
    args = scenario()
    monkeypatch.setattr(local, "_step", lambda *a, **k: pytest.fail("late LP"))
    result, _, _, report = local.coordinate(*args, monotonic()-1)
    assert result is args[4]
    assert report["reason"] == "timeout" and not sum(report["attempts"])


@pytest.mark.parametrize("field", ["outside_safety", "arcs_outside_band", "sharp", 2, 3, 4, 5])
def test_local_gain_cannot_hide_whole_graph_regression(field):
    base = [0., 0., 1., 1., 1., 1.]
    trial = [0., 0., .8, .8, .8, .8]
    stats = dict(sharp=0, outside_safety=1, arcs_outside_band=2)
    metrics = stats.copy()
    assert local._improves(trial, metrics, base, stats, base[:3])
    if isinstance(field, str):
        metrics[field] += 1
    else:
        trial[field] += 1
    assert not local._improves(trial, metrics, base, stats, base[:3])



def test_candidate_completed_after_deadline_is_discarded(monkeypatch):
    args = scenario()
    now = [0.]

    def late_step(*call, **kwargs):
        now[0] = 2.
        return Point(dict.fromkeys(call[4].x, 1800.), {}, 768.), 0., False

    monkeypatch.setattr(local, "monotonic", lambda: now[0])
    monkeypatch.setattr(local, "_step", late_step)
    chosen, _, stats, report = local.coordinate(*args, 1.)
    assert chosen is args[4] and stats["arcs_outside_band"] == 1
    assert report["reason"] == "timeout"
    assert sum(report["attempts"]) == 1


def test_real_competing_chain_is_frozen_in_first_neighborhood(monkeypatch):
    rows, paths, signs, obstacles, point, spacing, rho0, border, locks = scenario()
    paths.append(([6, 7, 8, 9, 10, 11], [1, 2, 3, 4]))
    signs[7] = 1
    point.sag[7] = 0.
    for i, row in enumerate(rows):
        row["objects"].append(6+i)
        row["q"].append(10)
        point.x[6+i] = 1815.
    scopes = []

    def observe(*call, **kwargs):
        scopes.append((kwargs["frozen"], [p[1] for p, _ in call[1]]))
        return None

    monkeypatch.setattr(local, "_step", observe)
    local.coordinate(rows, paths, signs, obstacles, point, spacing, rho0, border,
                     locks, monotonic()+5)
    assert scopes[0] == ({0, 5, 6, 7, 8, 9, 10, 11}, [1])
    assert scopes[1] == ({0, 5, 6, 11}, [1, 7])
    assert scopes[2] == (set(), [1, 7])
