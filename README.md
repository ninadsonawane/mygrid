# mygrid

mygrid runs AC power flow and AC optimal power flow with VeraGridEngine. The research explorer compares archived ACOPF solutions with frozen model predictions on the same network.

## Start on another computer

Use Git and Python 3.11. The web app runs from this repo with packages from PyPI. Node.js 20+ is optional for the camera checks.

```bash
git clone https://github.com/ninadsonawane/mygrid.git
cd mygrid
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

On Windows, use `py -3.11 -m venv .venv`, then activate with `.venv\Scripts\Activate.ps1` in PowerShell. For an existing checkout, pull with `git pull --ff-only`, then rerun the install command and restart the server.

Open [the solver sandbox](http://127.0.0.1:8000/) and upload a `.veragrid` or `.gridcal` file. For a quick power flow example, run the following from the repository root before starting the server. This builds the existing 3-bus test fixture.

```bash
python -c "import runpy; from pathlib import Path; case = runpy.run_path('tests/nptel_case.py'); out = Path('data/NPTEL_3Bus_NR.veragrid'); out.parent.mkdir(exist_ok=True); out.write_bytes(case['nptel_veragrid_bytes']())"
```

## Restore the exact case300 research data

Use the same `data/` directory for the engine grids and archived snapshots. Choose either method before starting the server:

1. **Copy your prepared data.** On the original computer, from mygrid's root, create a portable archive:

   ```bash
   tar -czf mygrid-research-data.tar.gz data/Research_case300.veragrid data/Research_case300x2.veragrid data/research/index.json data/research/case300.json data/research/case300x2.json
   ```

   Transfer the archive privately to the new computer, then extract it from the new clone's root:

   ```bash
   tar -xzf /path/to/mygrid-research-data.tar.gz
   ```

2. **Rebuild from your archived study workspace.** Use a complete local copy that contains the saved inputs and states, including generated study files. The script prints the missing paths if the archive is incomplete.

   ```bash
   python scripts/prepare_research.py --study-root /path/to/GridSFM-study
   ```

With either method, open [the research explorer](http://127.0.0.1:8000/research). Single-copy case300 includes saved ACOPF and frozen V1. Case300×2 includes saved ACOPF and frozen V1, V2 and GENCO, with both 600 MVA parallel ties. GitHub carries the application code. The archived research snapshots are distributed by private transfer and ignored by Git. `MYGRID_DATA_DIR` optionally selects a different data root for the server and preparation script.

To add a saved prediction, supply `vm` in pu, `va_deg` in degrees, `pg_mw`, and `qg_mvar` in original MATPOWER row order. Restart the server after preparation or import to reload the snapshot cache.

```bash
python scripts/prepare_research.py --prediction case300 "My model" /path/to/state.json
```

VeraGrid desktop can open either prepared `.veragrid` file. In the desktop Scripting tab, `scripts/open_research_grid.py` opens a file chooser for these files.

## Use the current explorer

Choose the network, frozen model, bus and diagram mode at the top of the explorer. Under **Bus comparison**, search by bus ID. Under **Generator capability**, search by unit ID (such as `G12`) or terminal bus ID. Each search shows up to eight matching rows with paired ACOPF and model values. An exact ID takes priority over partial matches. Choosing **Inspect bus** looks up that bus and its generators in both sections.

The diagrams share a camera. Use the wheel or +/− to zoom, drag to pan, and **Fit network** to reset. **Fullscreen** opens the comparison in browser fullscreen, with an expanded page view as a fallback. Click a bus, generator, load or branch, or focus it and press Enter or Space, to inspect the same component on both sides. **Clear selection** dismisses the details. Generator and load voltages and angles come from their connected bus. Red marks a limit violation. Amber marks P/Q imbalance. Unrated branches have no thermal loading limit.

The comparison uses saved ACOPF reference states. The sandbox runs new VeraGrid simulations. API docs are at [localhost `/docs`](http://127.0.0.1:8000/docs). See the [codebase guide](docs/CODEBASE_GUIDE.md) for the original sandbox architecture.

## Validate and continue

```bash
python -m pip install pytest httpx
python -m pytest
node --test tests/test_camera.cjs
```

The archived-data checks run when the exact datasets are restored. The sandbox API and empty-data checks run on a fresh clone.
