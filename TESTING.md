# Testing

API tests live in `tests/` and talk to the FastAPI app in `backend/main.py`
through `TestClient`. They do not change application code.

## Run

From the repository root, with Python 3.11 (3.10+ works locally):

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest httpx
pytest
```

`requirements.txt` pins `VeraGridEngine==6.4.6` and `pulp>=3.3,<4`. PuLP 4
removed a symbol that 6.4.6 imports, so the upper bound is required.

## What is covered

- `GET /` returns the frontend HTML.
- Upload of a small 3-bus grid, then `GET /api/grids` and `GET /api/grids/{name}`.
- `GET /api/grids/{name}/layout` for `spring`, `power_system`, `circular`,
  `kamada`, `spectral`, and `shell`.
- `POST /api/simulate` with `power_flow` on the NPTEL 3-bus case: Newton-Raphson
  voltages stay in a sane per-unit range. The serialized power-flow payload does
  not include the solver's `converged` flag, so the test checks the slack
  setpoint, scheduled generator power, and voltage magnitudes.
- `POST /api/simulate` with `ac_opf` returns 200 and the result keys
  (`generator_power`, `voltage`, `converged`, `error`, and the related lists).
  This case is Q-limited and may be infeasible; the test does not require
  `converged: true`.
- `DELETE /api/grids/{name}` drops the in-memory grid and the file under the
  data directory.
- Bad uploads and bad simulate bodies return 4xx.

## The 3-bus case

`data/NPTEL_3Bus_NR.veragrid` is gitignored. Tests build the same published
case in `tests/nptel_case.py` with VeraGridEngine (3 buses, 2 generators,
2 loads, 3 lines, Sbase 100 MVA) and upload those bytes. Nothing from that
file is committed.

## Data directory

`backend/main.py` reads `MYGRID_DATA_DIR` once, at import. `tests/conftest.py`
points it at a temporary directory before importing the app, and each test
clears that directory and the in-memory grid store. The repo `data/` folder
is not used.

## CI

`.github/workflows/ci.yml` runs on pull requests and on pushes to `main`.
The job uses Python 3.11 on Ubuntu, installs `requirements.txt` plus `pytest`
and `httpx`, and runs `pytest`. Ruff (`ruff check .`) is a later step with
`continue-on-error`, so lint findings do not fail the workflow.
