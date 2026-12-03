"""Run each method on exactly one immutable unsolved scenario."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np
from gridsfm_convert import convert, canonical_hash
from lab_case import labels
from lab_model import checkpoint
from research import evaluate


def write_matpower(case, path):
    lines = ["function mpc = scenario", "mpc.version = '2';", f"mpc.baseMVA = {case['baseMVA']};"]
    for key in ("bus", "gen", "branch", "gencost"):
        lines.append(f"mpc.{key} = [")
        lines.extend(" ".join(format(v, ".17g") for v in row) + ";" for row in case[key])
        lines.append("];")
    path.write_text("\n".join(lines) + "\n")


def solve(case, method, phase):
    with TemporaryDirectory(prefix="mygrid-") as temp:
        folder = Path(temp)
        if method == "GridSFM":
            phase("Convert unsolved case to PyG graph")
            graph = convert(case)
            input_path, output_path = folder / "input.pyg.json", folder / "output.json"
            input_path.write_text(json.dumps(graph, allow_nan=False))
            if not checkpoint().is_file():
                raise ValueError("Install the frozen checkpoint with the setup command in README.md")
            phase("Verify checkpoint and run frozen CPU inference")
            worker = Path(__file__).with_name("lab_model.py")
            proc = subprocess.run([os.environ.get("MYGRID_MODEL_PYTHON", sys.executable), str(worker),
                                   str(input_path), str(output_path)], capture_output=True, text=True, timeout=600)
            if proc.returncode:
                raise ValueError("GridSFM worker failed. " + proc.stderr.strip()[-1000:])
            result = json.loads(output_path.read_bytes())
            result.update(graph_sha256=canonical_hash(graph), graph=graph, converged=None)
            return result

        phase("Build VeraGrid circuit from scenario matrices")
        import VeraGridEngine.api as vg
        from importlib.metadata import version
        path = folder / "scenario.m"
        write_matpower(case, path)
        grid = vg.open_file(str(path))
        if [int(b.code) for b in grid.buses] != [r[0] for r in case["bus"]]:
            raise ValueError("Engine bus mapping changed")
        units = grid.get_generators()
        if len(units) != len(case["gen"]) or any(
            int(unit.bus.code) != row[0] or not math.isclose(unit.Pmax, row[8])
            for unit, row in zip(units, case["gen"])
        ):
            raise ValueError("Engine generator mapping changed")
        phase("Solve " + method)
        if method == "PF":
            # With use_stored_guess=True VeraGrid 6.4.6 also takes the fixed PV
            # magnitude from Vm0. Apply the generator control at its terminal
            # while retaining each PQ bus's initial guess and all initial angles.
            for unit in units:
                unit.bus.Vm0 = unit.Vset
            options = dict(max_iter=20, tolerance=1e-6, use_stored_guess=True,
                           control_q=False, retry_with_other_methods=False)
            driver = vg.PowerFlowDriver(grid, vg.PowerFlowOptions(solver_type=vg.SolverType.NR, **options))
        else:
            options = dict(ips_iterations=100, ips_tolerance=1e-4, ips_control_q_limits=True)
            driver = vg.OptimalPowerFlowDriver(grid, vg.OptimalPowerFlowOptions(
                solver=vg.SolverType.NONLINEAR_OPF, **options))
        driver.run()
        res = driver.results
        pg, qg = (res.gen_p, res.gen_q) if method == "PF" else (res.generator_power, res.generator_reactive_power)
        state = dict(vm=np.abs(res.voltage).tolist(), va_deg=np.angle(res.voltage, deg=True).tolist(),
                     pg_mw=np.asarray(pg).tolist(), qg_mvar=np.asarray(qg).tolist())
        result = dict(state=state, engine="VeraGridEngine " + version("VeraGridEngine"),
                      converged=bool(res.converged), options=options)
        if method == "PF":
            result["voltage_controls"] = "Generator Vset at PV/slack buses; Vm initial guess at PQ buses"
            # 6.4.6 reports scheduled Pg, including at the slack. Recover only the
            # unique balancing unit's active injection from the solved voltage.
            ref = next(i for i, b in enumerate(case["bus"]) if b[1] == 3)
            slack = [j for j,g in enumerate(case["gen"]) if g[0] == case["bus"][ref][0] and g[7]]
            if len(slack) != 1:
                raise ValueError("Expected one balancing generator")
            mismatch = evaluate(case, state, labels(case))["buses"][ref]["p_residual"]
            state["pg_mw"][slack[0]] -= mismatch
            result["slack_pg_method"] = "Single slack generator Pg recovered from the PF phasors"
        return result
