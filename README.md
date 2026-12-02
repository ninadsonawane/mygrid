# mygrid

A minimal web app for **AC Power Flow (ACPF)** and **AC Optimal Power Flow (ACOPF)**, built on top of the [VeraGridEngine](https://github.com/SanPen/VeraGrid) so we don't have to reimplement any power-system numerics.

Live MVP target for Seiole Labs — web UI that uploads a grid, runs a chosen simulation, and shows the results as tables.

## Tech stack

```
┌────────────────────────────────────────────┐
│ frontend/  (vanilla HTML/JS, no build step)│
└────────────────────────────────────────────┘
                │  fetch /api/*
┌────────────────────────────────────────────┐
│ backend/main.py  (FastAPI + uvicorn)       │
│   endpoints: upload, list, summarize,      │
│   simulate (PF / ACOPF)                    │
└────────────────────────────────────────────┘
                │
┌────────────────────────────────────────────┐
│ backend/engine_wrapper.py                 │
│   → VeraGridEngine (reused as-is)         │
│     open_file / PowerFlowDriver /         │
│     OptimalPowerFlowDriver                │
└────────────────────────────────────────────┘
```

- **Computation:** `VeraGridEngine` (numba/sci-py) — reused unchanged.
- **API:** FastAPI (Pydantic request models, JSON responses).
- **Storage:** grids kept in memory + persisted to `data/` as `.veragrid` files (no DB for the MVP).
- **Frontend:** single `index.html` with vanilla JS. No React/build step.

## What it does (MVP scope)

Only two simulations are exposed, exactly as required:

| Endpoint | Simulation |
|----------|-----------|
| `POST /api/simulate` `{"simulation":"power_flow"}` | Newton-Raphson Power Flow (ACPF) |
| `POST /api/simulate` `{"simulation":"ac_opf"}` | Nonlinear AC Optimal Power Flow (ACOPF) |

Everything else in VeraGridEngine (contingencies, OPF time series, short-circuit, state estimation, ...) is intentionally not wired up yet.

## Project layout

```
mygrid/
├── backend/
│   ├── main.py            # FastAPI app + routes
│   └── engine_wrapper.py  # thin bridge to VeraGridEngine
├── frontend/
│   └── index.html         # single-page UI (served at /)
├── data/                  # uploaded/persisted .veragrid / .gridcal files
└── README.md
```

## Setup & run

Portable macOS steps are in [docs/CODEBASE_GUIDE.md](docs/CODEBASE_GUIDE.md). `requirements.txt` pins `VeraGridEngine==6.4.6` and `pulp>=3.3,<4` for Python 3.11. VeraGridEngine 6.8+ needs Python 3.12 because it depends on PuLP 4.

The app reuses `VeraGridEngine`, which is already installed in the `myveragrid` venv. FastAPI/uvicorn were added to that same venv.

```bash
# from this project root
cd /Users/ninadsonawane/localdev/mygrid/backend

# start the server (uses the myveragrid venv which has VeraGridEngine + FastAPI)
/Users/ninadsonawane/localdev/myveragrid/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

Then open http://127.0.0.1:8000/ — upload a `.veragrid`/`.gridcal` file, pick a simulation, and view the tables.

## API reference

```
GET    /api/grids                       list loaded grid names
POST   /api/grids/upload                multipart upload of .gridcal/.veragrid/.zip/.json
GET    /api/grids/{name}                summary (buses, loads, gens, lines)
GET    /api/grids/{name}/layout         bus positions + topology for SVG diagram
DELETE /api/grids/{name}                remove a loaded grid
POST   /api/simulate                    run a simulation
```

`GET /api/grids/{name}/layout?layout=spring` returns bus `{x,y}` positions
(networkx layout, same family as the VeraGrid desktop GUI), edges, generators
and loads — the frontend draws an interactive **SVG one-line diagram**. Layout
options: `spring`, `power_system`, `circular`, `kamada`, `spectral`. After a
simulation, bus nodes are colored by voltage (green = in 0.95–1.05 pu, red =
out of range).


`POST /api/simulate` body:

```json
{
  "grid": "NPTEL_3Bus_NR",
  "simulation": "ac_opf",        // "power_flow" | "ac_opf"
  "max_iter": 20,
  "tolerance": 1e-6
}
```

Interactive docs at `http://127.0.0.1:8000/docs`.

## Notes

- **ACOPF convergence depends on the grid.** If the uploaded grid has infeasible limits (e.g. generator Qmax too tight, branch rate = 0), ACOPF reports `converged: false`. That's correct behavior — it reflects the data, not the app. Try `case14.gridcal` if you want a reliably-converging ACOPF.
- ACOPF results key for the frontend: `generator_power`, `generator_reactive_power`, `generator_names`, `bus_shadow_prices`.
- PF results key: `voltage`, `Sbus`, `Sf`, `St`, `loading`, `gen_p`, `gen_q`, plus `gen_names`/`branch_names`/`bus_names`.
