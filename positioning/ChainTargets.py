# coding: utf-8


def linear_x(u_x: float, v_x: float, t: float) -> float:
    return (1.0 - t) * u_x + t * v_x


def arc_x(u_x: float, v_x: float, t: float, bulge: float) -> float:
    mid = (u_x + v_x) / 2.0
    control = mid + bulge
    return (
        (1.0 - t) ** 2 * u_x
        + 2.0 * t * (1.0 - t) * control
        + t**2 * v_x
    )


def build_chain_data(h):
    """Extract long-edge chains with virtual nodes, segments and interpolation parameters."""

    g = h.graph()
    real_by_layer = [
        [u for u in layer if not g.is_dummy_node(u)] for layer in h.layers
    ]
    chains = []
    for u in g.get_all_nodes():
        if g.is_dummy_node(u):
            continue
        for v in g.out_neighbours(u):
            chain = [u]
            current = u
            nxt = v
            while g.is_dummy_node(nxt):
                chain.append(nxt)
                current = nxt
                outs = list(g.out_neighbours(current))
                if not outs:
                    break
                nxt = outs[0]
            if not g.is_dummy_node(nxt):
                chain.append(nxt)
            if len(chain) <= 2:
                continue
            start, end = chain[0], chain[-1]
            span = h.get_rank(end) - h.get_rank(start)
            if span <= 0:
                continue
            segments = []
            for i in range(len(chain) - 1):
                lo_rank = min(h.get_rank(chain[i]), h.get_rank(chain[i + 1]))
                hi_rank = max(h.get_rank(chain[i]), h.get_rank(chain[i + 1]))
                centers = [
                    real
                    for rk in range(lo_rank, hi_rank + 1)
                    for real in real_by_layer[rk]
                    if real not in (start, end)
                ]
                segments.append(
                    {
                        "a": chain[i],
                        "b": chain[i + 1],
                        "centers": centers,
                    }
                )
            t_values = {
                dummy: (h.get_rank(dummy) - h.get_rank(start)) / span
                for dummy in chain[1:-1]
            }
            chains.append(
                {
                    "chain": chain,
                    "start": start,
                    "end": end,
                    "span": span,
                    "segments": segments,
                    "t_values": t_values,
                }
            )
    return chains


def compute_chain_targets(
    h,
    nodes,
    center: float,
    chain_data=None,
    boundary_analysis=None,
    bulge_factor: float = 0.15,
) -> dict:
    """Assign arc targets to boundary chains and linear targets to internal chains."""

    if chain_data is None:
        chain_data = build_chain_data(h)
    g = h.graph()
    boundary_dummies = set()
    if boundary_analysis:
        for path in boundary_analysis.get("paths") or []:
            boundary_dummies.update(
                u for u in path if g.is_dummy_node(u)
            )
    targets = {}
    chain_infos = []
    for data in chain_data:
        chain = data["chain"]
        start, end = chain[0], chain[-1]
        dummies = chain[1:-1]
        start_x = nodes[start].pos.x
        end_x = nodes[end].pos.x
        is_boundary = bool(dummies) and all(
            dummy in boundary_dummies for dummy in dummies
        )
        info = {
            "chain": list(chain),
            "start_x": start_x,
            "end_x": end_x,
            "t_values": dict(data["t_values"]),
        }
        if is_boundary:
            outward = 1.0 if (start_x + end_x) / 2.0 >= center else -1.0
            bulge = outward * bulge_factor * abs(end_x - start_x)
            info.update({"kind": "boundary_arc", "bulge": bulge})
            chain_targets = {
                dummy: arc_x(start_x, end_x, data["t_values"][dummy], bulge)
                for dummy in dummies
            }
        else:
            info.update({"kind": "internal_linear", "bulge": 0.0})
            chain_targets = {
                dummy: linear_x(start_x, end_x, data["t_values"][dummy])
                for dummy in dummies
            }
        info["targets"] = chain_targets
        targets.update(chain_targets)
        chain_infos.append(info)
    return {
        "targets": targets,
        "chains": chain_infos,
        "boundary_chain_count": sum(
            1 for info in chain_infos if info["kind"] == "boundary_arc"
        ),
        "internal_chain_count": sum(
            1 for info in chain_infos if info["kind"] == "internal_linear"
        ),
    }


__all__ = [
    "arc_x",
    "build_chain_data",
    "compute_chain_targets",
    "linear_x",
]
