"""
mygrid - FastAPI backend.

Endpoints (MVP, PF + ACOPF only):

    POST /api/grids/upload    - upload a .gridcal/.veragrid file
    POST /api/grids/from_file - load a previously saved grid by filename
    GET  /api/grids/{name}    - summary of a named grid
    POST /api/simulate        - run PF or ACOPF on a grid
    DELETE /api/grids/{name}  - remove a stored grid
    GET  /api/grids           - list stored grids

Grids are kept in memory (per process) plus persisted to the `data/` folder
as .veragrid files so they survive a restart.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from lab import router as lab_router

from engine_wrapper import (
    grid_layout,
    grid_summary,
    load_grid_file,
    run_ac_opf,
    run_power_flow,
    save_grid_to_disk,
)

app = FastAPI(title="mygrid", version="0.1.0")
app.include_router(lab_router)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATA_DIR = Path(os.environ.get("MYGRID_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

VALID_EXTENSIONS = {".gridcal", ".veragrid", ".zip", ".json"}

# In-memory store: name -> MultiCircuit
GRIDS: Dict[str, object] = {}


@app.on_event("startup")
def restore_saved_grids():
    # Preserve the user's current examples as well as the prepared research grids.
    for path in sorted(DATA_DIR.glob("*.veragrid")):
        if not path.name.startswith("_upload_"):
            GRIDS[path.stem] = load_grid_file(str(path))


@app.get("/research")
def research_page():
    return FileResponse(FRONTEND_DIR / "research.html")


@app.get("/lab")
def experiment_page():
    return FileResponse(FRONTEND_DIR / "lab.html")


@app.get("/api/research/cases")
def research_cases():
    from research import datasets
    return datasets()


@app.get("/api/research/{case_id}")
def research_snapshot(case_id: str):
    from research import snapshot
    try:
        return snapshot(case_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown research case")


@app.get("/api/research/{case_id}/grid")
def research_grid_file(case_id: str):
    from research import datasets
    record = next((r for r in datasets() if r['id'] == case_id), None)
    if record is None:
        raise HTTPException(status_code=404, detail="Unknown research case")
    return FileResponse(DATA_DIR / (record['grid'] + '.veragrid'), filename=record['grid'] + '.veragrid')


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _normalize_name(raw: str) -> str:
    """Derive a safe, unique grid name from an uploaded filename."""
    base = Path(raw).stem
    base = "".join(c if c.isalnum() or c in "_-." else "_" for c in base)
    return base


def _pose_grid(name: str):
    if name not in GRIDS:
        raise HTTPException(status_code=404, detail=f"Grid '{name}' not loaded. Upload it first.")
    return GRIDS[name]


# ---------------------------------------------------------------------------
# Simulation request model
# ---------------------------------------------------------------------------


class SimulateRequest(BaseModel):
    grid: str
    simulation: str  # "power_flow" | "ac_opf"
    max_iter: Optional[int] = 20
    tolerance: Optional[float] = 1e-6


@app.get("/api/grids")
def list_grids():
    return {"grids": sorted(GRIDS.keys())}


@app.post("/api/grids/upload")
async def upload_grid(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in VALID_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported file type '{ext}'. Use .gridcal, .veragrid, .zip or .json",
        )

    # Save the raw uploaded bytes to a temp path so the engine can open it.
    from tempfile import NamedTemporaryFile
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(prefix="_upload_", suffix=ext, dir=DATA_DIR, delete=False) as fh:
        tmp_path = Path(fh.name)
        shutil.copyfileobj(file.file, fh)

    error = None
    try:
        circuit = load_grid_file(str(tmp_path))
    except Exception as exc:
        error = str(exc)
    # Release the engine parser traceback before unlinking on Windows.
    tmp_path.unlink(missing_ok=True)
    if error is not None:
        raise HTTPException(status_code=400, detail=f"Failed to open grid file: {error}")

    # Persist under a stable name and keep in memory.
    name = _normalize_name(file.filename or "grid")
    persisted = save_grid_to_disk(circuit, str(DATA_DIR), name)
    GRIDS[name] = circuit

    return {"name": name, "summary": grid_summary(circuit), "saved_path": persisted}


@app.post("/api/grids/from_file")
def load_from_file(name: str):
    """Load a previously persisted .veragrid from the data dir by name."""
    path = DATA_DIR / f"{name}.veragrid"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No stored grid named '{name}'")
    circuit = load_grid_file(str(path))
    GRIDS[name] = circuit
    return {"name": name, "summary": grid_summary(circuit)}


@app.get("/api/grids/{name}")
def get_grid_summary(name: str):
    circuit = _pose_grid(name)
    return {"name": name, "summary": grid_summary(circuit)}


@app.get("/api/grids/{name}/layout")
def get_grid_layout(name: str, layout: str = "spring"):
    """Return bus positions + topology for the SVG one-line diagram."""
    circuit = _pose_grid(name)
    return {"name": name, "layout": grid_layout(circuit, layout=layout)}


@app.delete("/api/grids/{name}")
def delete_grid(name: str):
    GRIDS.pop(name, None)
    path = DATA_DIR / f"{name}.veragrid"
    if path.exists():
        path.unlink()
    return {"deleted": name}


# ---------------------------------------------------------------------------
# Simulation endpoints
# ---------------------------------------------------------------------------


@app.post("/api/simulate")
def simulate(req: SimulateRequest):
    circuit = _pose_grid(req.grid)

    try:
        if req.simulation == "power_flow":
            results = run_power_flow(circuit, max_iter=req.max_iter, tolerance=req.tolerance)
            simulation = "power_flow"
        elif req.simulation == "ac_opf":
            results = run_ac_opf(circuit, ips_iterations=100, ips_tolerance=1e-4)
            simulation = "ac_opf"
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown simulation '{req.simulation}'. Use 'power_flow' or 'ac_opf'.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Simulation failed: {exc}")

    return {"grid": req.grid, "simulation": simulation, "results": results}


# ---------------------------------------------------------------------------
# Frontend (static)
# ---------------------------------------------------------------------------


@app.get("/")
def index():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
