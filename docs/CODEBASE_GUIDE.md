# MYGRID codebase guide

MYGRID is a small web app for snapshot **AC power flow** and **nonlinear AC optimal power flow**. It does not implement the numerics. A FastAPI process holds a grid in memory and asks [VeraGridEngine](https://github.com/SanPen/VeraGrid) to parse the file and run the study. A single HTML page uploads a grid, draws it, and shows the result tables.

The engine is **not in this repository**. Development uses a locally modified fork of [SanPen/VeraGrid](https://github.com/SanPen/VeraGrid). The install this repo pins, and the one CI runs, is PyPI `VeraGridEngine==6.4.6` with `pulp>=3.3,<4` on Python 3.11. See [Install and start on macOS](#install-and-start-on-macos).

This guide is the map of *this* repo: screens, every HTTP endpoint, the VeraGrid functions each call uses, and how to run it. Deeper notes on the grid file and the ACOPF math are in [ARCHITECTURE.md](ARCHITECTURE.md) and [ACOPF_JOURNEY.md](ACOPF_JOURNEY.md). Those documents describe the engine; line numbers in them refer to a VeraGrid checkout, not to files in MYGRID.

## What the app does

1. You upload a VeraGrid grid file (`.veragrid`, `.gridcal`, `.zip`, or `.json`).
2. The backend parses it into a `MultiCircuit`, keeps that object in a process-local dictionary, and writes a `.veragrid` copy under `data/`.
3. The page shows device tables (buses, generators, loads, lines, shunts, transformers) and an SVG one-line diagram.
4. You run one of two studies:
   - **Power flow** — Newton–Raphson AC power flow. It solves voltages and flows for the injections already in the file. It does not enforce generator or line limits.
   - **AC OPF** — nonlinear AC optimal power flow. It dispatches generator P and Q to minimize generation cost subject to the power-flow equations and the limits stored on the devices (Pmin/Pmax, Qmin/Qmax, voltage bounds, branch ratings).
5. Results come back as JSON. The page turns them into tables and recolors the diagram.

Nothing else VeraGrid can do (linear OPF, time series, contingencies, short circuit, state estimation) is exposed.

## Repository layout

```
mygrid/
├── backend/
│   ├── main.py              # FastAPI routes, in-memory grid store, static page
│   └── engine_wrapper.py    # the only module that imports VeraGridEngine
├── frontend/
│   ├── index.html           # the whole UI (HTML, CSS, and JS in one file)
│   └── static/              # mounted at /static; empty on purpose (see below)
├── data/                    # created at runtime; uploaded grids saved as .veragrid
│   └── (gitignored)         # data/*.veragrid, data/*.gridcal, data/_upload_*
├── docs/
│   ├── CODEBASE_GUIDE.md    # this file
│   ├── ARCHITECTURE.md      # grid file, MultiCircuit, compile, solve
│   └── ACOPF_JOURNEY.md     # one ACOPF run walked through with real numbers
├── requirements.txt
└── README.md
```

There is no database, no build step, and no sample grid committed to the repo.

## Architecture

```mermaid
flowchart TB
  subgraph browser [Browser]
    UI["frontend/index.html<br/>upload, summary, SVG diagram, result tabs"]
  end

  subgraph api [backend/main.py — FastAPI]
    Routes["/api/grids, /api/grids/upload,<br/>/api/grids/from_file,<br/>/api/grids/{name}, /api/grids/{name}/layout,<br/>DELETE /api/grids/{name}, POST /api/simulate"]
    Store["GRIDS: dict of name to MultiCircuit<br/>one process, not loaded from disk on startup"]
  end

  subgraph wrap [backend/engine_wrapper.py]
    IO["load_grid_file / save_grid_to_disk<br/>grid_summary / grid_layout"]
    Sims["run_power_flow / run_ac_opf<br/>serialize_results"]
  end

  subgraph engine [VeraGridEngine — not in this repo]
    Open["open_file → FileOpen → MultiCircuit"]
    Save["FileSave.save → .veragrid"]
    PF["PowerFlowDriver.run<br/>→ multi_island_pf"]
    OPF["OptimalPowerFlowDriver.run<br/>→ run_nonlinear_opf"]
  end

  Disk["data/{name}.veragrid"]

  UI -->|"fetch same origin"| Routes
  Routes --> Store
  Routes --> IO
  Routes --> Sims
  IO --> Open
  IO --> Save
  Sims --> PF
  Sims --> OPF
  Save --> Disk
  Open --> Disk
  Routes -->|"GET / serves index.html"| UI
```

A study request takes this path:

```mermaid
sequenceDiagram
  participant UI as index.html
  participant API as main.py
  participant W as engine_wrapper.py
  participant V as VeraGridEngine

  UI->>API: POST /api/simulate {grid, simulation}
  API->>API: GRIDS[grid]
  alt simulation is power_flow
    API->>W: run_power_flow(circuit, max_iter, tolerance)
    W->>V: PowerFlowOptions(solver_type=NR)
    W->>V: PowerFlowDriver(grid, options).run()
    V-->>W: PowerFlowResults
  else simulation is ac_opf
    API->>W: run_ac_opf(circuit)
    W->>V: OptimalPowerFlowOptions(solver=NONLINEAR_OPF)
    W->>V: OptimalPowerFlowDriver(grid, options).run()
    V-->>W: OptimalPowerFlowResults
  end
  W->>W: results.get_dict() then plain JSON
  W-->>API: results dict
  API-->>UI: {grid, simulation, results}
  UI->>UI: tables and recolored SVG
```

`backend/main.py` never imports VeraGrid. `backend/engine_wrapper.py` is the only bridge. It imports the engine as `import VeraGridEngine.api as gce`.

## Data files

### What you upload

The upload route accepts four extensions and passes the temp file to `gce.open_file`. Parsing is entirely VeraGrid’s.

| Extension | What it is |
|---|---|
| `.veragrid` | Current VeraGrid file. A zip of JSON device records (and, if it was saved from the desktop GUI, optional session results). |
| `.gridcal` | Older extension for the same zip-of-JSON container. |
| `.zip` | Same container, or a CGMES zip, if `open_file` can read it. |
| `.json` | A JSON grid `open_file` accepts (for example `.ejson` content saved with a `.json` suffix). |

`open_file` on current upstream VeraGrid also opens Matpower `.m`, PSS/E `.raw` / `.rawx`, and other formats. **This API does not.** Any other suffix is rejected with HTTP 415 before the engine is called.

Inside a `.veragrid` / `.gridcal` zip the model is one JSON file per device type (`bus.model`, `generator.model`, `load.model`, `line.model`, `transformer2w.model`, …) plus a `circuit.model` for `Sbase`, frequency, and the grid name. Devices point at each other with `idtag` strings. There is no database. [ARCHITECTURE.md](ARCHITECTURE.md) shows the records field by field.

### What the server writes

On a successful upload, `save_grid_to_disk` calls:

```text
gce.FileSave(circuit, file_name="<data>/<name>.veragrid").save()
```

The saved file is always `.veragrid`, even when the upload was `.gridcal`, `.zip`, or `.json`. `<name>` is the upload’s filename stem with every character outside `A–Z`, `a–z`, `0–9`, `_`, `-`, and `.` replaced by `_`. `IEEE 14.gridcal` is stored as `data/IEEE_14.veragrid` and registered as `IEEE_14`. Uploading the same stem again overwrites both the memory entry and the file. The name is not checked for uniqueness beyond that.

The raw upload is first copied to `data/_upload_<original filename>`, opened, then deleted. Those `_upload_*` files are gitignored.

`data/` itself is not created until the first upload (or the first save). Override the directory with the environment variable `MYGRID_DATA_DIR`. The default is `<repo>/data`, resolved from `backend/main.py`.

### What survives a restart

The memory store does **not** reload `data/` when the process starts. After a restart, `GET /api/grids` is empty until something calls `POST /api/grids/from_file?name=<stem>` or the file is uploaded again. The HTML page never calls `from_file`. “Refresh stored grids” only lists names already in memory. The `.veragrid` files are still on disk; they are just not shown until loaded.

`data/*.veragrid` and `data/*.gridcal` are listed in `.gitignore`. No sample case is shipped. Use your own file, or a VeraGrid example such as the `case14.gridcal` mentioned in the README. ACOPF only converges when the limits in the file are feasible. A tight `Qmax` or a branch `rate` of 0 produces `converged: false`, which is the solver reporting the data.

## Frontend

The UI is `frontend/index.html`. One page, no framework, no bundler. The browser loads it from `GET /` on the API server. Opening the file with `file://` will not work: every call is a same-origin `fetch` to `/api/...`.

Shared helper `api(path, opts)` does `fetch`, parses JSON, and throws `Error(data.detail)` when the status is not OK. FastAPI error bodies look like `{"detail": "…"}`.

On load the script calls `GET /api/grids`.

### Screens

The page is four stacked cards, not separate routes.

**1. Upload a grid**

- File input, accept `.gridcal,.veragrid,.zip,.json`.
- **Upload** posts the file.
- **Refresh stored grids** calls `GET /api/grids` and redraws the name chips and the grid dropdown.
- Each chip selects that grid (summary + diagram).

**2. Grid summary**

A successful upload reads `data.name` from the upload body and does not render `summary` from that body. It then calls `refreshGrids()` (`GET /api/grids`) and `selectGrid(name)`. `selectGrid` fills this card with `GET /api/grids/{name}`. Clicking a stored-grid chip takes the same `selectGrid` path. The card shows the grid name, `Sbase` in MVA, and counts, then tables:

| Table | Columns |
|---|---|
| Buses | name, Vnom (kV), voltage setpoint (pu) |
| Generators | name, bus, P, Q, Pmin, Pmax, Qmin, Qmax, Cost |
| Loads | name, bus, P (MW), Q (MVAr) |
| Lines | name, from, to, rate (MVA), R, X |
| Shunts | only if the list is non-empty: name, bus, B, G |
| Transformers | only if the list is non-empty: name, from, to, rate, HV, LV, Sn |

**3. One-line diagram**

An inline SVG, 900×500 viewBox, scaled to the card width.

- Buses are squares. With no study results they are blue. After a study, `|V|` in 0.95–1.05 pu is green and anything outside that band is red.
- Generators are green circles, loads are orange triangles, lines are blue segments, transformers are an amber X at the branch midpoint.
- Hover tooltips show model data, and after a study they also show solved P/Q, voltage, angle, and (for ACOPF) the generator bus’s shadow price.
- The **Layout** dropdown refetches positions. Choices sent to the API: `spring` (default), `power_system`, `circular`, `kamada`, `spectral`.

**4. Run a simulation**

- Dropdown of loaded grids, filled by `GET /api/grids`.
- Simulation: `power_flow` (“Power Flow (NR)”) or `ac_opf` (“AC Optimal Power Flow”).
- **Run** posts JSON. The page always sends `max_iter: 20` and `tolerance: 1e-6`. Those two fields affect power flow only; the server ignores them for ACOPF (see below).
- Result tabs, in the order they are built when the data is present:
  1. **Bus Voltage** — `|V|` (pu) and angle (degrees) from rectangular `voltage.real` / `voltage.imag`.
  2. **Branches** — name, `F`, `T`, from-end P (`Sf`), `|loading|`. `F` and `T` are **bus indices**, not bus names.
  3. **Generators** — P and Q. Power flow keys are `gen_names` / `gen_p` / `gen_q`. ACOPF keys are `generator_names` / `generator_power` / `generator_reactive_power`. The page accepts either.
  4. **Shadow Prices (LMP $/MWh)** — only when `bus_shadow_prices` is present (ACOPF).
  5. **Bus Injections** — `Sbus` real and imag as P (MW) and Q (MVAr).
  6. **OPF Status** — only when `converged` is present: converged flag, `error`, and the sum of generator P.

If none of those datasets can be built, the raw JSON is shown in a `<pre>`. A successful run also rebuilds the diagram tooltips and bus colors from the same payload.

Power-flow results have no `converged` field in the JSON (it is not one of the registered result arrays), so the OPF Status tab does not appear for power flow.

### Calls the page actually makes

| User action | Request |
|---|---|
| Page load, or Refresh | `GET /api/grids` |
| Upload | `POST /api/grids/upload` with `multipart/form-data`, field name `file`. The page keeps `data.name` and ignores `summary` on that body. |
| After a successful upload | `GET /api/grids`, then `GET /api/grids/{name}`, then `GET /api/grids/{name}/layout?layout=<choice>` |
| Click a grid chip | `GET /api/grids/{name}` then `GET /api/grids/{name}/layout?layout=<choice>` |
| Change the layout dropdown | `GET /api/grids/{name}/layout?layout=<choice>` |
| Run | `POST /api/simulate` with `Content-Type: application/json` |

`{name}` is passed through `encodeURIComponent`. The page does not call `POST /api/grids/from_file` or `DELETE /api/grids/{name}`.

## Backend

`backend/main.py` builds `FastAPI(title="mygrid", version="0.1.0")`. Run it from the `backend/` directory so `import engine_wrapper` resolves. Interactive OpenAPI is served by FastAPI at `http://127.0.0.1:8000/docs` (and `/redoc`, `/openapi.json`).

### Process model

```text
GRIDS: Dict[str, MultiCircuit] = {}
```

The dictionary lives in the Python process. One uvicorn worker is the intended setup. Extra workers would each have an empty store of their own.

`GET /` returns `frontend/index.html` via `FileResponse`. `frontend/static/` is mounted at `/static`. The HTML page does not request anything under `/static`. The directory has to exist anyway: Starlette raises at import time if the mount path is missing, and the process will not boot. The repo contains an empty `frontend/static/` for that reason.

There is no CORS middleware. The page and the API are the same origin.

### `GET /api/grids`

Lists names currently in memory. Does not scan `data/`.

Response `200`:

```json
{ "grids": ["IEEE_14", "NPTEL_3Bus_NR"] }
```

`grids` is sorted alphabetically. An empty store returns `{ "grids": [] }`.

### `POST /api/grids/upload`

`multipart/form-data` with a single file field named `file`.

Success `200`:

```json
{
  "name": "IEEE_14",
  "summary": { },
  "saved_path": "/absolute/path/to/data/IEEE_14.veragrid"
}
```

`summary` is the object documented under [Grid summary object](#grid-summary-object). `saved_path` is the absolute path `FileSave` wrote. The HTML page uses `name` from this body, then loads the summary with `GET /api/grids/{name}` rather than rendering this `summary` field.

Errors:

| Status | When | `detail` |
|---|---|---|
| 415 | Suffix not in `.gridcal`, `.veragrid`, `.zip`, `.json` | `Unsupported file type '…'` |
| 400 | `gce.open_file` raised | `Failed to open grid file: …` |

The temp file is removed on both success and parse failure.

### `POST /api/grids/from_file?name={stem}`

`name` is a **query** parameter (it is a plain function argument, not a path parameter). Loads `data/{name}.veragrid`, puts it in `GRIDS`, and returns the summary.

Success `200`:

```json
{ "name": "IEEE_14", "summary": { } }
```

Error `404` if that `.veragrid` is not on disk: `No stored grid named '…'`. A file that exists but cannot be parsed is an uncaught engine exception (HTTP 500), unlike upload, which maps parse errors to 400.

The HTML page never calls this. Use it to bring a saved file back after a restart:

```bash
curl -X POST "http://127.0.0.1:8000/api/grids/from_file?name=IEEE_14"
```

### `GET /api/grids/{name}`

Summary of a grid that is already in memory.

Success `200`: `{ "name": "<name>", "summary": { } }`.

Error `404` if the name is not in `GRIDS`: `Grid '<name>' not loaded. Upload it first.` A file sitting in `data/` is not enough.

### `GET /api/grids/{name}/layout?layout={algorithm}`

Bus coordinates and topology for the SVG. `layout` is optional and defaults to `spring`.

Implemented algorithms in `grid_layout` (NetworkX):

| `layout` | NetworkX call |
|---|---|
| `spring` (default, also any unknown value) | `spring_layout(G, seed=7)` |
| `power_system` | `spring_layout(G, weight=None, iterations=300, seed=7)` |
| `circular` | `circular_layout` |
| `shell` | `shell_layout` (accepted by the API, not offered in the dropdown) |
| `kamada` | `kamada_kawai_layout` |
| `spectral` | `spectral_layout` |

Coordinates are multiplied by 400 and rounded to one decimal, centered on the origin. The page then maps them into the SVG viewport.

Success `200`:

```json
{
  "name": "IEEE_14",
  "layout": {
    "bus_names": ["Bus 1"],
    "positions": { "Bus 1": [12.5, -40.0] },
    "edges": [
      { "from": "Bus 1", "to": "Bus 2", "name": "Line 1", "rate": 100.0 }
    ],
    "transformers": [
      { "from": "Bus 1", "to": "Bus 5", "name": "T1", "rate": 100.0, "HV": 110.0, "LV": 10.0 }
    ],
    "generators": [
      { "name": "Gen 1", "bus": "Bus 1", "P": 40.0, "Pmax": 100.0, "Cost": 20.0 }
    ],
    "loads": [
      { "name": "Load 1", "bus": "Bus 2", "P": 20.0, "Q": 5.0 }
    ],
    "Sbase": 100.0
  }
}
```

`edges` are lines only. Transformers are a separate list. The graph used to *place* buses is a `MultiDiGraph` of those devices. In the current code, transformer edges are added from inside the line loop, so each transformer edge is inserted once per line. A model that has transformers and no lines does not add transformer edges to that graph. The `transformers` array in the response is still complete, and the SVG draws from that array.

Missing grid: `404`, same message as the summary route.

### `DELETE /api/grids/{name}`

Removes the name from memory if it was present, and deletes `data/{name}.veragrid` if that file exists. Always `200`, including when both were already absent:

```json
{ "deleted": "IEEE_14" }
```

### `POST /api/simulate`

Body (`SimulateRequest`):

| Field | Type | Default | Used for |
|---|---|---|---|
| `grid` | string | required | Key in `GRIDS` |
| `simulation` | string | required | `"power_flow"` or `"ac_opf"` |
| `max_iter` | int | `20` | Power flow only (`PowerFlowOptions.max_iter`) |
| `tolerance` | float | `1e-6` | Power flow only (`PowerFlowOptions.tolerance`) |

Example:

```json
{
  "grid": "IEEE_14",
  "simulation": "ac_opf",
  "max_iter": 20,
  "tolerance": 1e-6
}
```

Success `200`:

```json
{
  "grid": "IEEE_14",
  "simulation": "ac_opf",
  "results": { }
}
```

`results` is the serialized driver result. Its shape depends on the study; see [Result JSON](#result-json).

Errors:

| Status | When |
|---|---|
| 404 | `grid` is not in memory |
| 400 | `simulation` is neither `power_flow` nor `ac_opf` |
| 422 | Body is not valid JSON or misses `grid` / `simulation` (FastAPI / Pydantic) |
| 500 | The driver raised. `detail` is `Simulation failed: …` |

ACOPF does not read `max_iter` or `tolerance`. `run_ac_opf` always uses `ips_iterations=100`, `ips_tolerance=1e-4`, and `ips_control_q_limits=True`.

### `GET /`

Returns `frontend/index.html`. Any other non-API path is not a documented route. `/static/...` serves files from `frontend/static/` if you add some later.

### Grid summary object

`grid_summary` reads the live `MultiCircuit`. It does not run a study. Counts and lists come from `get_buses`, `get_lines`, `get_loads`, `get_generators`, `get_shunts`, and `get_transformers2w`.

```json
{
  "name": "ACOPF&PF",
  "Sbase_MVA": 100.0,
  "n_buses": 1,
  "n_lines": 1,
  "n_loads": 1,
  "n_generators": 1,
  "n_shunts": 1,
  "n_transformers": 1,
  "buses": [
    { "name": "Bus 0", "Vnom_kV": 10.0, "Vset_pu": 1.05 }
  ],
  "loads": [
    { "name": "Load@Bus 1", "bus": "Bus 1", "P_MW": 305.6, "Q_MVAr": 140.2 }
  ],
  "generators": [
    {
      "name": "gen@Bus 1",
      "bus": "Bus 1",
      "P_MW": 50.0,
      "Q_MVAr": 0.0,
      "Pmax": 100.0,
      "Pmin": 0.0,
      "Qmax": 5.0,
      "Qmin": -50.0,
      "Cost": 10.0
    }
  ],
  "lines": [
    {
      "name": "Line 1",
      "from_bus": "Bus 0",
      "to_bus": "Bus 1",
      "rate_MVA": 250.0,
      "R": 0.02,
      "X": 0.04
    }
  ],
  "shunts": [
    { "name": "Shunt 1", "bus": "Bus 2", "B": 0.1, "G": 0.0 }
  ],
  "transformers": [
    {
      "name": "T1",
      "from_bus": "Bus 0",
      "to_bus": "Bus 3",
      "rate_MVA": 100.0,
      "HV": 110.0,
      "LV": 10.0,
      "Sn": 100.0
    }
  ]
}
```

Each `n_*` field is the length of the matching list (`n_shunts` is `len(shunts)`, `n_transformers` is `len(transformers)`). The object above is one device of each kind, so every count is 1. Empty device lists are still returned; the page hides the shunt and transformer tables when those lists are empty.

`Vset_pu` is `Bus.Vm0` when that attribute exists. Shunt `B` and `G`, and transformer `HV`, `LV`, and `Sn`, are read with `getattr` and are JSON `null` when the device does not have them. Power and rating numbers are the engine’s device fields (MW, MVAr, MVA, pu impedance, cost as stored on the generator).

### VeraGrid functions this app calls

Everything below is invoked from `engine_wrapper.py`. Internal engine steps are what **current upstream** VeraGrid does after that call. The local fork can differ; the MYGRID call sites do not.

#### Load and save

| MYGRID function | VeraGrid call | What it returns |
|---|---|---|
| `load_grid_file(path)` | `gce.open_file(path)` | `MultiCircuit`. Upstream `open_file` constructs `FileOpen`, calls `open()`, and returns `drv.circuit`. |
| `save_grid_to_disk(...)` | `gce.FileSave(circuit, file_name=...).save()` | Writes the `.veragrid` zip. Same class as upstream `save_file`. |

Device access for the summary and the diagram uses `MultiCircuit` methods, not a second file parse: `get_buses`, `get_lines`, `get_loads`, `get_generators`, `get_shunts`, `get_transformers2w`, plus `name` and `Sbase`.

The diagram’s coordinates are **not** the ones stored in the file’s `diagrams/` folder. `grid_layout` rebuilds them with NetworkX from the electrical graph.

#### Power flow — `simulation: "power_flow"`

`run_power_flow` does this and nothing else:

```python
options = gce.PowerFlowOptions(
    solver_type=gce.SolverType.NR,
    max_iter=max_iter,      # request max_iter, default 20
    tolerance=tolerance,    # request tolerance, default 1e-6
)
driver = gce.PowerFlowDriver(grid=circuit, options=options)
driver.run()
return serialize_results(driver.results)
```

`SolverType.NR` selects Newton–Raphson. Upstream `PowerFlowOptions` defaults are `max_iter=25` and `tolerance=1e-6`; MYGRID overrides `max_iter` to 20 unless the client sends another value. Other power-flow options (tap control, distributed slack, Q limits, …) stay at the engine defaults. The driver is constructed with no `opf_results`, so this is a plain power flow of the file’s setpoints, not a power flow seeded from an OPF.

Upstream `PowerFlowDriver.run()` (engine `EngineType.VeraGrid`, the default) calls `multi_island_pf(...)` in `VeraGridEngine/Simulations/PowerFlow/power_flow_worker.py`. That compiles the `MultiCircuit` to a `NumericalCircuit` (`compile_numerical_circuit_at` in `VeraGridEngine/Compilers/circuit_to_data.py`), splits islands, builds the admittance matrix, and runs Newton–Raphson. The object stored on the driver is a `PowerFlowResults`.

#### AC OPF — `simulation: "ac_opf"`

`run_ac_opf` does this:

```python
options = gce.OptimalPowerFlowOptions(
    solver=gce.SolverType.NONLINEAR_OPF,
    ips_iterations=100,
    ips_tolerance=1e-4,
    ips_control_q_limits=True,
)
driver = gce.OptimalPowerFlowDriver(grid=circuit, options=options)
driver.run()
return serialize_results(driver.results)
```

`NONLINEAR_OPF` is the nonlinear AC OPF, not the linear DC OPF (`LINEAR_OPF`) and not the greedy dispatch (`GREEDY_DISPATCH_OPF`). Those other solvers exist on `OptimalPowerFlowDriver` and are not selected here.

Upstream `OptimalPowerFlowDriver.run()` → `opf()` sees `SolverType.NONLINEAR_OPF` and calls `run_nonlinear_opf(grid, opf_options)` in `VeraGridEngine/Simulations/OPF/ac_opf_worker.py`. That function:

1. `compile_numerical_circuit_at(...)` → `NumericalCircuit`.
2. `split_into_islands(...)`.
3. Builds a `NonLinearOptimalPfProblem` (`VeraGridEngine/Simulations/OPF/Formulations/ac_opf_problem.py`) per island. The objective is generation cost. Constraints are the AC power-flow equations plus the device limits (P, Q, voltage, branch rating, reference angle).
4. Solves it with a Newton–Raphson interior-point method (`interior_point_solver` in `VeraGridEngine/Simulations/OPF/NumericalMethods/newton_raphson_ips_fx.py`, or the PC variant if `ips_method` says so). Iteration cap and tolerance are the values MYGRID set (`100`, `1e-4`).
5. Returns a `NonlinearOPFResults`. The driver copies that into its `OptimalPowerFlowResults`, scaling powers back to MW/MVAr with `Sbase` (`Pg * Sbase`, `Qg * Sbase`, `Sf * Sbase`, `S * Sbase`). `bus_shadow_prices` is assigned from `lam_p` **without** that `Sbase` multiplication. `converged` and `error` are copied through.

`ips_control_q_limits=True` asks the formulation to enforce generator reactive limits.

#### How results become JSON

`serialize_results` calls `results.get_dict()` and then `_to_plain`.

Upstream `ResultsTemplate.get_dict` walks the result class’s registered properties:

- Complex vectors (`CxVec`: `voltage`, `Sbus`, `Sf`, `loading` on a **power flow**) become `{ "real": [...], "imag": [...] }`.
- Real, int, and string vectors become JSON lists.
- Scalars (`converged`, `error`, `non_linear` on OPF) stay scalars.

`_to_plain` converts leftover NumPy scalars and arrays. It drops any key whose value is `null`, `[]`, or `{}`. It does **not** drop `0`, `0.0`, or `false`. One branch rewrites `{real, imag}` into a list of Python complex numbers only when `real` and `imag` are themselves dicts (an older on-disk shape). Current `get_dict()` uses lists, so the HTTP body keeps `{real, imag}`, which is what the page expects. A Python `complex` would not be JSON-serializable.

### Result JSON

Arrays that share an index are aligned: index `i` of `bus_names`, `voltage`, and `Sbus` is the same bus; index `i` of `branch_names`, `Sf`, `loading`, `F`, and `T` is the same branch.

#### Power flow (`PowerFlowResults`)

Fields the page reads:

| Key | JSON shape | Meaning |
|---|---|---|
| `bus_names` | list of strings | Bus names |
| `branch_names` | list of strings | Branch names (lines and other branches the driver included) |
| `voltage` | `{real, imag}` lists | Rectangular voltage, per unit |
| `Sbus` | `{real, imag}` lists | Net bus injection, MW and MVAr |
| `Sf` | `{real, imag}` lists | From-end branch flow, MW and MVAr |
| `St` | `{real, imag}` lists | To-end branch flow |
| `loading` | `{real, imag}` lists | Branch flow over rating. The page uses `abs(real)` and labels it pu |
| `F`, `T` | list of ints | From-bus and to-bus **indices** into `bus_names` |
| `gen_names` | list of strings | Generators (and other generation-like devices the driver included) |
| `gen_p`, `gen_q` | list of numbers | Generator P (MW) and Q (MVAr) solved by the power flow |

`get_dict` also emits every other registered `PowerFlowResults` property that is non-empty: `hvdc_names`, `vsc_names`, `batt_names`, `sh_names`, `bus_types`, `If`, `It`, `tap_module`, `tap_angle`, `Vbranch`, `losses`, HVDC and VSC flows and loadings, `battery_p`, `battery_q`, `shunt_q`, `bus_area_indices`, `area_names`, and so on. There is no top-level `converged` key. Convergence for power flow lives on `convergence_reports`, which is not part of `get_dict`.

#### AC OPF (`OptimalPowerFlowResults`)

Fields the page reads:

| Key | JSON shape | Meaning |
|---|---|---|
| `bus_names` | list of strings | Bus names |
| `branch_names` | list of strings | Branch names |
| `load_names` | list of strings | Load names |
| `generator_names` | list of strings | Generator names. Not `gen_names` |
| `voltage` | `{real, imag}` lists | Rectangular voltage, per unit |
| `Sbus` | `{real, imag}` lists | Bus injections in MW / MVAr (`S * Sbase`) |
| `Sf`, `St` | `{real, imag}` lists | Branch flows in MVA (`Sf * Sbase`, `St * Sbase`) |
| `loading` | **list of numbers**, not `{real, imag}` | Branch loading. The page treats a bare list as the real part |
| `F`, `T` | list of ints | From-bus and to-bus indices |
| `generator_power` | list of numbers | Optimal P in MW (`Pg * Sbase`) |
| `generator_reactive_power` | list of numbers | Optimal Q in MVAr (`Qg * Sbase`) |
| `load_power` | list of numbers | Load P, when the solver filled it. The diagram tooltip uses it |
| `bus_shadow_prices` | list of numbers | Nodal active-power duals (`lam_p`), one per bus. Not multiplied by `Sbase`. The page labels them LMP in $/MWh |
| `converged` | bool | Whether the interior-point solve reported a feasible optimum |
| `error` | number | Solver residual. Large, with `converged: false`, means the limits are infeasible or the solve stopped early |
| `non_linear` | bool | Set `true` by the nonlinear branch of the driver |

Other non-empty registered OPF fields are included the same way (`load_shedding`, `overloads`, `losses`, `tap_module`, `tap_angle`, `generator_shedding`, `shunt_like_reactive_power`, HVDC/VSC fields, fluid fields, …). For a pure AC network most of those arrays are empty and therefore omitted.

The two studies do not share generator key names. Clients must accept `gen_p` or `generator_power`, and `loading` as either `{real, imag}` or a list. The page already does.

## Install and start on macOS

Use **Python 3.11**. That is the interpreter CI uses (`.github/workflows/ci.yml`). The HTML page has no Node toolchain and no install of its own.

`requirements.txt` pins:

- `VeraGridEngine==6.4.6`, the last 6.4 release on PyPI. The backend calls that line’s API: `PowerFlowOptions(solver_type=SolverType.NR)` and `OptimalPowerFlowOptions(solver=SolverType.NONLINEAR_OPF, ips_*)`.
- `pulp>=3.3,<4`. VeraGridEngine 6.4.6 imports `PULP_CBC_CMD` at startup. PuLP 4 removed that name, so a PuLP 4 install cannot import this engine.

VeraGridEngine **6.8 and later** depend on PuLP >= 4, and every PuLP 4 release requires Python >= 3.12. `pip install 'VeraGridEngine>=6.8'` on 3.11 fails at dependency resolution. This repo does not use that line. Stay on 6.4.6 and PuLP 3.x with Python 3.11.

The engine import is `import VeraGridEngine.api as gce`. A checkout of the local fork can satisfy it when that fork still imports on Python 3.11 with PuLP 3.x. A 6.8-era fork needs Python 3.12 and PuLP 4, which is a different environment from the one CI installs.

### 1. Python

```bash
python3 --version
```

If that is not 3.11:

```bash
brew install python@3.11
python3.11 --version
```

A VeraGrid install compiles or unpacks NumPy, SciPy, and Numba. If pip fails while building those, install the Xcode command line tools and retry:

```bash
xcode-select --install
```

### 2. Virtualenv

From a clone of this repo:

```bash
cd /path/to/mygrid
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

### 3. Install the pinned engine

```bash
python -m pip install -r requirements.txt
```

That installs `fastapi`, `uvicorn`, `python-multipart`, `VeraGridEngine==6.4.6`, and `pulp>=3.3,<4`. `python-multipart` is required for the upload route; without it the process fails while registering `UploadFile`. NumPy, SciPy, Numba, pandas, and NetworkX come in with `VeraGridEngine`. `engine_wrapper.py` imports NumPy and NetworkX directly.

`requirements.txt` lives at the repo root.

**Local fork, 6.4-era only.** If you have the modified VeraGrid checkout this app was written against, and it still imports `PULP_CBC_CMD`, install the pin first and then replace the package with the fork:

```bash
python -m pip install -r requirements.txt
python -m pip install -e /path/to/VeraGrid/src/VeraGridEngine
python -c "import VeraGridEngine; print(VeraGridEngine.__file__)"
```

The printed path should sit inside the fork. Do not let that editable install upgrade PuLP to 4. If `pip` wants PuLP >= 4, the checkout is a 6.8-or-newer tree and needs Python 3.12, not this requirements file.

### 4. Start the API and open the page

`main.py` imports `engine_wrapper` as a top-level module, so the working directory must be `backend/`:

```bash
cd /path/to/mygrid/backend
../.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

Equivalent, with auto-reload, which is what `python main.py` runs:

```bash
cd /path/to/mygrid/backend
../.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Then open [http://127.0.0.1:8000/](http://127.0.0.1:8000/). That URL is the app. The API docs are [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

`frontend/static/` is already in the repo. If you deleted it, `mkdir -p frontend/static` from the repo root before starting uvicorn, or the import of `main` fails on the `/static` mount.

Optional: point storage somewhere else before starting uvicorn.

```bash
export MYGRID_DATA_DIR="$HOME/mygrid-data"
```

### 5. Smoke check

With the server running, in another terminal:

```bash
curl -s http://127.0.0.1:8000/api/grids
# {"grids":[]}

curl -s -F "file=@/path/to/yourcase.veragrid" http://127.0.0.1:8000/api/grids/upload

curl -s -X POST http://127.0.0.1:8000/api/simulate \
  -H 'Content-Type: application/json' \
  -d '{"grid":"yourcase","simulation":"power_flow","max_iter":20,"tolerance":1e-6}'
```

Use the `name` from the upload response as `grid`. Then try `"simulation":"ac_opf"`. In the browser: upload the same file, confirm the summary and the diagram, run both studies, and switch the result tabs.

## What is intentionally not wired

`engine_wrapper.py` only calls `open_file`, `FileSave`, `PowerFlowDriver` with `SolverType.NR`, and `OptimalPowerFlowDriver` with `SolverType.NONLINEAR_OPF`. Upstream shortcuts such as `gce.power_flow()`, `gce.nonlinear_opf()`, `gce.linear_opf()`, time-series drivers, contingency analysis, and short circuit are not used. Adding another study means a new branch in `run_*`, a new `simulation` string in `POST /api/simulate`, and a matching option in the page’s simulation dropdown.

## Related docs

| Doc | What it covers |
|---|---|
| [README.md](../README.md) | Short product description and the original developer’s venv command |
| [ARCHITECTURE.md](ARCHITECTURE.md) | `.gridcal` layout, `MultiCircuit` vs `NumericalCircuit`, PF vs ACOPF |
| [ACOPF_JOURNEY.md](ACOPF_JOURNEY.md) | One 3-bus file followed from JSON records through a converged ACOPF |
