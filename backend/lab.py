"""Local, versioned case300x2 experiments. SQLite transactions publish complete runs atomically."""
from contextlib import closing, contextmanager
from copy import deepcopy
from functools import lru_cache
import json
import os
from pathlib import Path
from pprint import pformat
import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from gridsfm_convert import canonical_hash, convert
from lab_case import FIELDS, demo, differences, edit, labels, read_matpower, totals, validate
from lab_solve import solve
from research import evaluate

router = APIRouter(prefix="/api/lab")
SCENARIO_COLS = "id,name,parent,digest,created,history,demand"
RUN_COLS = "r.id,r.scenario,r.method,r.created,r.status,r.details,s.name,s.digest"


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


@contextmanager
def db():
    folder = Path(os.environ.get("MYGRID_DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "experiments.sqlite3", timeout=30)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS scenarios (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, parent INTEGER REFERENCES scenarios(id),
          digest TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
          history TEXT NOT NULL, demand TEXT NOT NULL, grid TEXT NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS base_digest ON scenarios(digest) WHERE parent IS NULL;
        CREATE TABLE IF NOT EXISTS runs (
          id INTEGER PRIMARY KEY, scenario INTEGER NOT NULL REFERENCES scenarios(id),
          method TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, status TEXT NOT NULL,
          details TEXT NOT NULL, state TEXT);
        CREATE TABLE IF NOT EXISTS run_graphs (
          run INTEGER PRIMARY KEY REFERENCES runs(id), graph TEXT NOT NULL);
        """)
        with con:
            yield con


def scenario_info(row):
    v = dict(row)
    v["history"] = json.loads(v["history"])
    v["demand"] = json.loads(v["demand"])
    return v


def get_case(sid):
    with db() as con:
        row = con.execute("SELECT grid FROM scenarios WHERE id=?", (sid,)).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown scenario")
    return json.loads(row["grid"])


def save_case(case, name, parent=None, history=None):
    digest = canonical_hash(case)
    with db() as con:
        con.execute("INSERT OR IGNORE INTO scenarios(name,parent,digest,history,demand,grid) VALUES(?,?,?,?,?,?)",
                    (name, parent, digest, encode(history or []), encode(totals(case)), encode(case)))
        if parent is None:
            row = con.execute(f"SELECT {SCENARIO_COLS} FROM scenarios WHERE digest=? AND parent IS NULL", (digest,)).fetchone()
        else:
            row = con.execute(f"SELECT {SCENARIO_COLS} FROM scenarios WHERE id=last_insert_rowid()").fetchone()
        return scenario_info(row)


@router.get("/scenarios")
def scenarios():
    with db() as con:
        return [scenario_info(row) for row in con.execute(f"SELECT {SCENARIO_COLS} FROM scenarios ORDER BY id")]


@router.post("/demo")
def add_demo():
    return save_case(demo(), "case300×2 baseline")


@router.post("/import")
def import_case(file: UploadFile = File(...)):
    raw = file.file.read(4_000_001)
    if len(raw) > 4_000_000:
        raise HTTPException(413, "Maximum case size is 4 MB")
    try:
        case = read_matpower(raw) if Path(file.filename or "").suffix.lower() == ".m" else json.loads(raw)
        if not isinstance(case, dict) or set(case) - set(demo()):
            raise ValueError("Choose an unsolved case300x2 MATPOWER JSON or a numeric .m file in study order")
        validate(case)
        return save_case(case, Path(file.filename or "Imported grid").stem[:100])
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise HTTPException(422, str(exc)) from exc


class Change(BaseModel):
    kind: str
    equipment: str
    field: str
    value: float = Field(allow_inf_nan=False)


class GroupEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["bus", "gen", "load", "branch", "cost"]
    field: str
    operation: Literal["set", "percent"]
    value: float = Field(allow_inf_nan=False)
    area: int | None = None
    buses: list[str] | None = Field(default=None, min_length=1, max_length=600)


class EditPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    load_factor: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    changes: list[Change] = Field(default_factory=list, max_length=3000)
    rules: list[GroupEdit] = Field(default_factory=list, max_length=100)


class Revision(EditPlan):
    name: str = Field(min_length=1, max_length=100)


def apply_plan(case, req):
    before = deepcopy(case)
    history = edit(case, req.load_factor, req.changes, req.rules)
    delta = differences(before, case)
    if not delta:
        raise ValueError("This draft leaves every field at its saved value")
    return history, delta


@router.post("/scenarios/{sid}/preview")
def preview_revision(sid: int, req: EditPlan):
    case = get_case(sid)
    try:
        history, delta = apply_plan(case, req)
        return dict(history=history, changes=delta, demand=totals(case))
    except (KeyError, ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/scenarios/{sid}/edit")
def save_revision(sid: int, req: Revision):
    case = get_case(sid)
    try:
        history, _ = apply_plan(case, req)
        return save_case(case, req.name.strip() or "Edited grid", sid, history)
    except (KeyError, ValueError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/scenarios/{sid}/script", response_class=PlainTextResponse)
def experiment_script(sid: int, req: Revision, request: Request):
    case = get_case(sid)
    plan = req.model_dump(exclude_none=True)
    template = (Path(__file__).resolve().parents[1] / "scripts" / "experiment.py").read_text(encoding="utf-8")
    start, tail = template.split("# BEGIN experiment settings\n", 1)
    _, end = tail.split("# END experiment settings", 1)
    port = request.url.port or 80
    settings = f'SERVER = "http://127.0.0.1:{port}"\nPARENT = {sid}\nINPUT_SHA256 = {canonical_hash(case)!r}\n'
    return start + settings + "EXPERIMENTS = " + pformat([plan], sort_dicts=False) + "\n" + end


@router.get("/fields")
def fields():
    return FIELDS


@router.get("/scenarios/{sid}/input")
def input_case(sid: int):
    return get_case(sid)


@router.get("/scenarios/{sid}/graph")
def input_graph(sid: int):
    return convert(get_case(sid))


def run_info(row):
    result = dict(row)
    result["details"] = json.loads(result["details"])
    return result


@router.get("/runs")
def runs():
    with db() as con:
        return [run_info(row) for row in con.execute(
            f"SELECT {RUN_COLS} FROM runs r JOIN scenarios s ON s.id=r.scenario ORDER BY r.id DESC")]


@router.post("/scenarios/{sid}/run/{method}")
def run(sid: int, method: Literal["PF", "ACOPF", "GridSFM"]):
    case = get_case(sid)
    start = time.perf_counter()
    trace = []
    graph = None
    with db() as con:
        rid = con.execute("INSERT INTO runs(scenario,method,status,details) VALUES(?,?,'running','{}')",
                          (sid, method)).lastrowid

    def phase(name):
        trace.append(dict(stage=name, elapsed_s=round(time.perf_counter()-start, 3)))
        with db() as con:
            con.execute("UPDATE runs SET details=? WHERE id=?", (encode(dict(trace=trace)), rid))

    try:
        result = solve(case, method, phase)
        state = result.pop("state")
        graph = result.pop("graph", None)
        phase("Check original AC equations and equipment limits")
        stats = evaluate(case, state, labels(case))["stats"]
        stats["generation_cost"] = sum(
            (r[4]*p + r[5])*p + r[6] for r,p in zip(case["gencost"], state["pg_mw"]))
        result.update(stats=stats, trace=trace, seconds=time.perf_counter()-start, input_sha256=canonical_hash(case))
        details, raw_state, status = encode(result), encode(state), "saved"
    except Exception as exc:
        details = encode(dict(error=str(exc), trace=trace, seconds=time.perf_counter()-start))
        raw_state, status = None, "failed"
    with db() as con:
        con.execute("UPDATE runs SET status=?,details=?,state=? WHERE id=?", (status, details, raw_state, rid))
        if status == "saved" and graph is not None:
            con.execute("INSERT INTO run_graphs VALUES(?,?)", (rid, encode(graph)))
    return run_record(rid)


@router.get("/runs/{rid}")
def run_record(rid: int):
    with db() as con:
        row = con.execute(f"SELECT {RUN_COLS},r.state FROM runs r JOIN scenarios s ON s.id=r.scenario WHERE r.id=?",
                          (rid,)).fetchone()
    if row is None:
        raise HTTPException(404, "Unknown run")
    result = run_info(row)
    result["state"] = json.loads(row["state"]) if row["state"] else None
    return result


@router.get("/runs/{rid}/graph")
def run_graph(rid: int):
    with db() as con:
        row = con.execute("SELECT graph FROM run_graphs WHERE run=?", (rid,)).fetchone()
    if row:
        return json.loads(row["graph"])
    # Earlier runs recorded the graph hash. Serve a reconstruction only after verification.
    r = run_record(rid)
    if r["status"] == "saved" and r["method"] == "GridSFM":
        graph = convert(get_case(r["scenario"]))
        if canonical_hash(graph) == r["details"].get("graph_sha256"):
            return graph
    raise HTTPException(404, "No verified model input graph for this run")


@lru_cache(maxsize=1)
def layout():
    import networkx as nx
    case = demo()
    indexes = {b[0]: i for i,b in enumerate(case["bus"])}
    graph = nx.Graph()
    graph.add_nodes_from(range(len(indexes)))
    graph.add_edges_from((indexes[r[0]], indexes[r[1]]) for r in case["branch"])
    pos = nx.spring_layout(graph, seed=7, iterations=80)
    return [pos[i].tolist() for i in range(len(indexes))]


@router.get("/compare")
def compare(left: int, right: int):
    if left == right:
        raise HTTPException(422, "Choose two different saved runs")
    models, records = {}, []
    for rid in (left, right):
        r = run_record(rid)
        if r["status"] != "saved":
            raise HTTPException(422, f"Run {rid} has no comparable state")
        case = get_case(r["scenario"])
        evaluated = evaluate(case, r.pop("state"), labels(case))
        for row, eid in zip(evaluated["branches"], case["branch_ids"]):
            row["equipment"] = eid
        for row, eid in zip(evaluated["generators"], case["gen_ids"]):
            row["equipment"] = eid
        key = f"#{rid} {r['method']} · {r['name']}"
        models[key] = evaluated
        records.append(r)
    return dict(models=models, runs=records, positions=layout(), hotspots=[])
