"""
mygrid - thin wrapper around VeraGridEngine.

This module bridges the web API to the engine. It only exposes the two
simulations mygrid needs today:

    * Power Flow (PF, Newton-Raphson)
    * AC Optimal Power Flow (ACOPF, nonlinear)

Everything else (other solvers, contingenacies, OPF time series, ...) is
intentionally omitted. Swap in more later by extending this file.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import VeraGridEngine.api as gce

# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------


def _complex_lists(obj) -> List:
    """Flatten a VeraGrid CDF (complex-valued) object into a list of complex.

    ``get_dict()`` returns complex arrays as ``{'real': [...], 'imag': [...]}``.
    Convert them back to a plain JSON-friendly representation: for complex,
    a list of real values (magnitude and angle are what the UI usually needs).
    """
    if isinstance(obj, dict) and "real" in obj and "imag" in obj:
        return obj["real"]
    return obj


def _to_plain(obj):
    """Recursively convert numpy arrays / CDF values to plain JSON types."""
    import numpy as np

    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            # CDF complex representation {'real': [...], 'imag': [...]}
            if (
                isinstance(v, dict)
                and "real" in v
                and "imag" in v
                and isinstance(v.get("real"), dict)
                and isinstance(v.get("imag"), dict)
            ):
                out[k] = [complex(a, b) for a, b in zip(v["real"], v["imag"])]
            else:
                out[k] = _to_plain(v)
        # prune empty keys
        return {k: v for k, v in out.items() if not _is_empty(v)}
    elif isinstance(obj, (list, tuple)):
        return [_to_plain(x) for x in obj]
    elif isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    elif isinstance(obj, np.bool_):
        return bool(obj)
    elif isinstance(obj, np.ndarray):
        return obj.tolist()
    else:
        return obj


def _is_empty(v) -> bool:
    return v is None or (isinstance(v, (list, dict)) and len(v) == 0)


def serialize_results(results) -> dict:
    """Turn a driver ``results`` object into a clean JSON-ready dict."""
    raw = results.get_dict()
    return _to_plain(raw)


# ---------------------------------------------------------------------------
# Grid load / save
# ---------------------------------------------------------------------------


def load_grid_file(path: str) -> gce.MultiCircuit:
    """Open a .gridcal / .veragrid file and return a MultiCircuit."""
    return gce.open_file(path)


def save_grid_to_disk(circuit, folder: str, name: str) -> str:
    """Persist a MultiCircuit to a .veragrid file under the given name."""
    from pathlib import Path

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in "_-." else "_" for c in name)
    file_path = folder / f"{safe_name}.veragrid"
    gce.FileSave(circuit, file_name=str(file_path)).save()
    return str(file_path)


# ---------------------------------------------------------------------------
# Simulations
# ---------------------------------------------------------------------------


def run_power_flow(circuit, max_iter: int = 20, tolerance: float = 1e-6) -> dict:
    """Run a Newton-Raphson Power Flow. Returns serialized results."""
    options = gce.PowerFlowOptions(
        solver_type=gce.SolverType.NR,
        max_iter=max_iter,
        tolerance=tolerance,
    )
    driver = gce.PowerFlowDriver(grid=circuit, options=options)
    driver.run()
    return serialize_results(driver.results)


def run_ac_opf(circuit, ips_iterations: int = 100, ips_tolerance: float = 1e-4) -> dict:
    """Run a Nonlinear (AC) Optimal Power Flow. Returns serialized results."""
    options = gce.OptimalPowerFlowOptions(
        solver=gce.SolverType.NONLINEAR_OPF,
        ips_iterations=ips_iterations,
        ips_tolerance=ips_tolerance,
        ips_control_q_limits=True,
    )
    driver = gce.OptimalPowerFlowDriver(grid=circuit, options=options)
    driver.run()
    return serialize_results(driver.results)


# ---------------------------------------------------------------------------
# Grid summary (metadata only, no simulation)
# ---------------------------------------------------------------------------


def grid_summary(circuit) -> dict:
    """Return basic info about an already-loaded circuit, for the UI table."""
    buses = circuit.get_buses()
    lines = circuit.get_lines()
    loads = circuit.get_loads()
    gens = circuit.get_generators()
    shunts = circuit.get_shunts()
    trans = circuit.get_transformers2w()

    return {
        "name": circuit.name,
        "Sbase_MVA": circuit.Sbase,
        "n_buses": len(buses),
        "n_lines": len(lines),
        "n_loads": len(loads),
        "n_generators": len(gens),
        "n_shunts": len(shunts),
        "n_transformers": len(trans),
        "buses": [
            {
                "name": b.name,
                "Vnom_kV": b.Vnom,
                "Vset_pu": b.Vm0 if hasattr(b, "Vm0") else None,
            }
            for b in buses
        ],
        "loads": [
            {"name": l.name, "bus": l.bus.name, "P_MW": l.P, "Q_MVAr": l.Q}
            for l in loads
        ],
        "generators": [
            {
                "name": g.name,
                "bus": g.bus.name,
                "P_MW": g.P,
                "Q_MVAr": g.Q,
                "Pmax": g.Pmax,
                "Pmin": g.Pmin,
                "Qmax": g.Qmax,
                "Qmin": g.Qmin,
                "Cost": g.Cost,
            }
            for g in gens
        ],
        "lines": [
            {
                "name": ln.name,
                "from_bus": ln.bus_from.name,
                "to_bus": ln.bus_to.name,
                "rate_MVA": ln.rate,
                "R": ln.R,
                "X": ln.X,
            }
            for ln in lines
        ],
        "shunts": [
            {
                "name": s.name,
                "bus": s.bus.name,
                "B": getattr(s, "B", None),
                "G": getattr(s, "G", None),
            }
            for s in shunts
        ],
        "transformers": [
            {
                "name": t.name,
                "from_bus": t.bus_from.name,
                "to_bus": t.bus_to.name,
                "rate_MVA": t.rate,
                "HV": getattr(t, "HV", None),
                "LV": getattr(t, "LV", None),
                "Sn": getattr(t, "Sn", None),
            }
            for t in trans
        ],
    }


# ---------------------------------------------------------------------------
# Topology + layout (for SVG one-line diagram)
# ---------------------------------------------------------------------------


def grid_layout(circuit, layout: str = "spring", scale: float = 400.0) -> dict:
    """Compute 2D positions for every bus so the frontend can draw a one-line
    diagram. Mirrors the networkx layout family the VeraGrid GUI uses.

    Returns topology plus a {bus_name: [x, y]} position map (centered on 0).
    """
    import networkx as nx

    buses = circuit.get_buses()
    bus_names = [b.name for b in buses]

    G = nx.MultiDiGraph()
    for b in buses:
        G.add_node(b.name)
    for ln in circuit.get_lines():
        G.add_edge(ln.bus_from.name, ln.bus_to.name)
        for t in circuit.get_transformers2w():
            G.add_edge(t.bus_from.name, t.bus_to.name)

    if layout == "circular":
        pos = nx.circular_layout(G)
    elif layout == "shell":
        pos = nx.shell_layout(G)
    elif layout == "kamada":
        pos = nx.kamada_kawai_layout(G)
    elif layout == "spectral":
        pos = nx.spectral_layout(G)
    elif layout == "power_system":
        # A simple spring layout scaled like the GUI's default hybrid layout
        pos = nx.spring_layout(G, weight=None, iterations=300, seed=7)
    else:
        pos = nx.spring_layout(G, seed=7)

    # scale up and center
    positions = {}
    for name in bus_names:
        x, y = pos[name]
        positions[name] = [round(float(x) * scale, 1), round(float(y) * scale, 1)]

    return {
        "bus_names": bus_names,
        "positions": positions,
        "edges": [
            {
                "from": ln.bus_from.name,
                "to": ln.bus_to.name,
                "name": ln.name,
                "rate": ln.rate,
            }
            for ln in circuit.get_lines()
        ],
        "transformers": [
            {
                "from": t.bus_from.name,
                "to": t.bus_to.name,
                "name": t.name,
                "rate": t.rate,
                "HV": getattr(t, "HV", None),
                "LV": getattr(t, "LV", None),
            }
            for t in circuit.get_transformers2w()
        ],
        "generators": [
            {
                "name": g.name,
                "bus": g.bus.name,
                "P": g.P,
                "Pmax": g.Pmax,
                "Cost": g.Cost,
            }
            for g in circuit.get_generators()
        ],
        "loads": [
            {"name": l.name, "bus": l.bus.name, "P": l.P, "Q": l.Q}
            for l in circuit.get_loads()
        ],
        "Sbase": circuit.Sbase,
    }
