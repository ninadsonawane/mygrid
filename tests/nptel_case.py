"""Build the NPTEL 3-bus Newton-Raphson case with VeraGridEngine.

The published ``data/NPTEL_3Bus_NR.veragrid`` file is gitignored. These are the
device values recorded for that case: 3 buses at 10 kV, Sbase 100 MVA, two
generators, two loads, and three lines. Both generators have Qmax of 5 MVAr,
so AC OPF on this case can be infeasible. Power flow still solves.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import VeraGridEngine.api as gce
from VeraGridEngine.enumerations import GeneratorControlMode


def build_nptel_3bus() -> gce.MultiCircuit:
    grid = gce.MultiCircuit(name="NPTEL_3Bus_NR", Sbase=100, fbase=50.0)

    bus0 = gce.Bus(name="Bus 0", Vnom=10.0, is_slack=True, Vm0=1.05, vmin=0.9, vmax=1.1)
    bus1 = gce.Bus(name="Bus 1", Vnom=10.0, Vm0=1.0, vmin=0.9, vmax=1.1)
    bus2 = gce.Bus(name="Bus 2", Vnom=10.0, Vm0=1.0, vmin=0.9, vmax=1.1)
    grid.add_bus(bus0)
    grid.add_bus(bus1)
    grid.add_bus(bus2)

    grid.add_line(gce.Line(bus0, bus1, name="Line 1", r=0.02, x=0.04, b=1e-20, rate=250.0))
    grid.add_line(gce.Line(bus1, bus2, name="Line 2", r=0.00125, x=0.025, b=1e-20, rate=250.0))
    grid.add_line(gce.Line(bus2, bus0, name="Line 3", r=0.01, x=0.03, b=1e-20, rate=250.0))

    grid.add_generator(
        bus1,
        gce.Generator(
            name="gen@Bus 1",
            P=50.0,
            Pmin=0.0,
            Pmax=100.0,
            Qmin=-50.0,
            Qmax=5.0,
            Cost=10.0,
            Snom=100.0,
            control_mode=GeneratorControlMode.Q,
            vset=1.0,
        ),
    )
    grid.add_generator(
        bus0,
        gce.Generator(
            name="gen@Bus 0 or Slack Generator",
            P=0.0,
            Pmin=0.0,
            Pmax=600.0,
            Qmin=-50.0,
            Qmax=5.0,
            Cost=20.0,
            Snom=600.0,
            control_mode=GeneratorControlMode.V,
            vset=1.05,
        ),
    )
    grid.add_load(bus1, gce.Load(name="Load@Bus 1", P=305.6, Q=140.2))
    grid.add_load(bus2, gce.Load(name="Load@Bus 2", P=138.6, Q=45.2))
    return grid


def nptel_veragrid_bytes() -> bytes:
    """Serialize the case to ``.veragrid`` bytes for an upload request."""
    fd, raw_path = tempfile.mkstemp(suffix=".veragrid")
    os.close(fd)
    path = Path(raw_path)
    try:
        gce.FileSave(build_nptel_3bus(), file_name=str(path)).save()
        return path.read_bytes()
    finally:
        path.unlink(missing_ok=True)
