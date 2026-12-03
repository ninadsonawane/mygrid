"""Fixed equipment identities and editable MATPOWER fields for the case300x2 study."""
import json
import math
import re
from pathlib import Path

from gridsfm_convert import convert

DEMO = Path(__file__).resolve().parents[1] / "examples" / "case300x2.json"
# Column numbers follow MATPOWER v2. Both loads at a bus are net constant-power demand.
FIELDS = {
    "bus": {"Vm initial (pu)": 7, "Va initial (deg)": 8, "Vmin (pu)": 12, "Vmax (pu)": 11,
            "Gs (MW at 1 pu)": 4, "Bs (MVAr at 1 pu)": 5},
    "load": {"Pd (MW)": 2, "Qd (MVAr)": 3},
    "gen": {"Pg schedule (MW)": 1, "Qg input (MVAr)": 2, "Vset (pu)": 5,
            "Pmin (MW)": 9, "Pmax (MW)": 8, "Qmin (MVAr)": 4, "Qmax (MVAr)": 3},
    "cost": {"c2": 4, "c1": 5, "c0": 6},
    "branch": {"Rate A (MVA)": 5, "Rate B (MVA)": 6, "Rate C (MVA)": 7,
               "R (pu)": 2, "X (pu)": 3, "B (pu)": 4, "Tap ratio (0 = line)": 8,
               "Shift (deg)": 9},
}
MATRIX = dict(bus="bus", load="bus", gen="gen", cost="gencost", branch="branch")
IDS = dict(bus="bus_ids", load="bus_ids", gen="gen_ids", cost="gen_ids", branch="branch_ids")


def demo():
    return json.loads(DEMO.read_bytes())


def read_matpower(raw):
    """Read the numeric case file produced by prepare_research without executing MATLAB."""
    source = re.sub(r"%[^\n]*", "", raw.decode("utf-8-sig")).strip()
    header = re.match(r"function\s+mpc\s*=\s*\w+\s*(?:\(\s*\))?\s*;?", source)
    if not header:
        raise ValueError("Expected a MATPOWER case function with numeric matrices")
    source = source[header.end():]
    result = {}
    assignment = re.compile(r"\s*mpc\.(\w+)\s*=\s*(\[[^\]]*\]|[^;]+)\s*;", re.S)
    while source.strip() not in ("", "end", "end;"):
        m = assignment.match(source)
        if not m:
            raise ValueError("Only literal MATPOWER v2 input matrices are supported")
        key, value = m.group(1), m.group(2).strip()
        source = source[m.end():]
        if key in result:
            raise ValueError(f"Repeated MATPOWER field {key}")
        if key == "version" and value == "'2'":
            result[key] = "2"
        elif key == "baseMVA":
            result[key] = float(value)
        elif key in ("bus","gen","branch","gencost") and value.startswith("["):
            rows = [r.strip() for r in re.split(r"[;\n]", value[1:-1]) if r.strip()]
            result[key] = [[float(v) for v in row.replace(",", " ").split()] for row in rows]
        else:
            raise ValueError(f"Unsupported MATPOWER field {key}")
    template = demo()
    for key in ("bus_ids","gen_ids","branch_ids"):
        result[key] = template[key]
    return result


def labels(case):
    return [s.replace(":bus:", ":") for s in case["bus_ids"]]


def validate(case):
    base = demo()
    if str(case.get("version")) != "2" or type(case.get("baseMVA")) not in (int, float):
        raise ValueError("Expected a numeric baseMVA and MATPOWER case format version 2")
    for key in ("bus_ids", "gen_ids", "branch_ids"):
        if case.get(key) != base[key]:
            raise ValueError(f"Expected case300x2 {key} in persistent source order. Use an exported case JSON.")
    for key, columns in [("bus", 2), ("gen", 1), ("branch", 2)]:
        if [r[:columns] for r in case[key]] != [r[:columns] for r in base[key]]:
            raise ValueError(f"Changed {key} identities, terminals or bus types")
    if len(case["gencost"]) != len(case["gen"]) or any(r[0] != 2 or r[3] != 3 for r in case["gencost"]):
        raise ValueError("The editor requires one quadratic cost row per generator")
    for key in ("bus", "gen", "branch", "gencost"):
        if any(len(r) != len(base[key][0]) for r in case[key]):
            raise ValueError(f"Expected input-only case300x2 columns in {key}")
        if any(any(type(v) not in (int, float) or not math.isfinite(v) for v in row) for row in case[key]):
            raise ValueError(f"Invalid numeric values in {key}")
    if any(b[7] <= 0 or b[9] <= 0 for b in case["bus"]) or any(g[5] <= 0 for g in case["gen"]):
        raise ValueError("Voltage magnitudes and setpoints must be positive")
    if any(r[7] != 1 for r in case["gen"]) or any(r[10] != 1 for r in case["branch"]):
        raise ValueError("The case300x2 editor currently supports the in-service topology")
    if any(r[11:13] != b[11:13] for r,b in zip(case["branch"],base["branch"])):
        raise ValueError("Modified branch angle bounds are unsupported by this VeraGrid adapter")
    if any(r[5] >= 99999 for r in case["branch"]):
        raise ValueError("VeraGrid treats Rate A >= 99999 as unlimited. Use 0 for an unrated branch.")
    convert(case)


def totals(case):
    return dict(pd=sum(b[2] for b in case["bus"]), qd=sum(b[3] for b in case["bus"]),
                loads=sum(bool(b[2] or b[3]) for b in case["bus"]))


def edit(case, scale, changes):
    log = []
    if scale is not None and scale != 1:
        if not math.isfinite(scale) or scale < 0:
            raise ValueError("Demand multiplier must be finite and nonnegative")
        before = totals(case)
        for bus in case["bus"]:
            bus[2] *= scale
            bus[3] *= scale
        log.append(dict(action="Scale signed Pd and Qd", factor=scale, before=before, after=totals(case)))
    for item in changes:
        kind, field, eid, value = item.kind, item.field, item.equipment, item.value
        if field not in FIELDS.get(kind, {}) or eid not in case[IDS[kind]]:
            raise ValueError("Unknown equipment or field")
        row = case[MATRIX[kind]][case[IDS[kind]].index(eid)]
        column = FIELDS[kind][field]
        if row[column] != value:
            log.append(dict(equipment=eid, field=field, before=row[column], after=value))
            row[column] = value
    if not log:
        raise ValueError("Select a change before saving a scenario")
    validate(case)
    return log
