# mygrid

mygrid is a local FastAPI app with a browser frontend. The case300×2 workbench edits grid inputs, runs VeraGridEngine 6.4.6 or frozen Microsoft GridSFM Open v1.1 on CPU, and compares any two saved runs. The original solver sandbox and archive explorer are also available.

## Run the case300×2 workbench

Install Git and 64-bit Python 3.11. Clone the workbench branch once.

```sh
git clone --branch simplify-research-explorer https://github.com/ninadsonawane/mygrid.git
cd mygrid
```

| Platform | Install once | Start any time |
| --- | --- | --- |
| macOS (Apple Silicon) | `python3.11 workbench.py setup` | `python3.11 workbench.py run` |
| Windows (x64) | `py -3.11 workbench.py setup` | `py -3.11 workbench.py run` |

Open [the workbench](http://127.0.0.1:8000/lab). Setup downloads the Python packages, pinned Microsoft inference source and 61 MB checkpoint. After setup the workflow runs locally. Use `--port 8770` after `run` to change the port. Use `test` in place of `run` to run the six real experiments in a temporary test database.

1. Choose **Open case300×2 baseline** or import your unsolved case. JSON uses the bundled MATPOWER schema and persistent equipment IDs. Numeric MATPOWER v2 `.m` files use the same 600-bus, 138-generator, 824-branch topology and original row order, including parallel circuits. Native `.veragrid` and `.gridcal` uploads are supported in the original solver sandbox. For a previously prepared research grid, choose its companion `Research_case300x2.m` here.
2. Run PF, ACOPF or GridSFM on the baseline. Search by bus, load, generator, line, transformer or tie. **Apply to draft** queues individual equipment edits. Under **Experiment changes**, select the whole network, a MATPOWER area, or a list of bus IDs. For loads choose active demand P (MW), reactive demand Q (MVAr), or both together. **All loads +10% P and Q** scales both signed quantities, preserving their ratio. Each press adds a rule. Generator and cost edits use the terminal bus. Branch edits include circuits with both ends in the selection.
   Group rules run in list order. Individual equipment values apply last. The preview shows the affected equipment count, net MW and MVAr, and searchable before/after fields. For example, set Vmin to 0.97 pu and Vmax to 1.03 pu at A:138 and A:139 by adding two bus rules. Save after reviewing both bounds.
3. Name and **Save new scenario**, then run the same methods on it. Every result references the exact input hash. A finite last iterate from a solver that did not converge remains available for inspection with its convergence status.
4. In **Saved-run explorer** choose Run A and Run B. Inspect the difference profile, linked one-line diagrams, both-end flows, searchable equipment tables, and each run’s own demand and limits. Download the case, input graph or output state from the comparison. The edit history includes parent scenarios.

In each comparison table, **Show → Minimum and maximum** finds both extremes across all matching rows. Leave search empty for the entire grid or enter a filter such as `A:`. Choose a field and Run A, Run B, the signed change B − A, or its absolute magnitude. **Lowest 8** and **Highest 8** give short ranked lists. Unrated branches are excluded when ranking by rating. Ties show their count and one representative equipment ID.

**Python experiments.** Click **Download draft as Python** to get a standalone, editable script containing the exact parent input hash, ordered rules and individual overrides. With the workbench running, `python case300x2_experiment.py` previews each experiment. Add `--save` to create child scenarios or `--save --run PF ACOPF GridSFM` to also save their results in the explorer. Each entry in `EXPERIMENTS` starts from the same parent. [The batch example](scripts/experiment.py) uses a Python loop for +5% and +10% active demand in area 1. Use `--url` and `--parent` to select a running workbench and saved grid.

### What runs and where it lives

| Component | Location and behavior |
| --- | --- |
| Input grid | `examples/case300x2.json` contains the unsolved study case. `backend/lab_case.py` validates imports and applies edits to new snapshots. |
| PF and ACOPF | `backend/lab_solve.py` builds a VeraGrid circuit from the selected matrices. Newton PF uses stored voltage guesses, scheduled generation and voltage control with Q-limit switching off. For PF the single slack Pg is recovered from the phasors. All Qg values come from the engine. Nonlinear ACOPF uses generation costs, Q limits, and normal branch rating A. |
| Inference | `backend/gridsfm_convert.py` builds the heterogeneous `.pyg.json` from unsolved inputs. Model features include demand, costs, generator schedules and voltage setpoints. Bus Vm/Va initial guesses are not GridSFM features. `backend/lab_model.py` verifies the checkpoint, runs the upstream model and maps Pg/Qg back to MW/MVAr and angles to degrees. No training or PF correction occurs. [Official model](https://huggingface.co/microsoft/GridSFM_Open/tree/1b41299b80252adf1869d5c3b479a4a402c52591) |
| Local storage | The installer caches weights under `data/models/`. SQLite stores immutable inputs, edits, raw states, settings, timings and physical checks in `data/experiments.sqlite3`. Use `MYGRID_DATA_DIR` to change the results directory, `MYGRID_CHECKPOINT` for a verified local checkpoint, or `MYGRID_MODEL_PYTHON` for a separate inference environment. Stop the server before copying the database to another machine. |
| Evaluation | `backend/research.py` recomputes nodal balance and both-end branch flows on each run’s original inputs. Full AC pass requires P/Q balance within 0.001 MW/MVAr, voltage limits within 0.0001 pu, and equipment limits within their tolerances. Of the original 824 branches, only the two ties have nonzero Rate A. Generation cost on a failed state is an arithmetic diagnostic. |

The sample uses two copies of the IEEE 300-bus test system joined at A:231 and B:231 by two 600 MVA ties on a 100 MVA system base. The original IEEE CDF data was converted by MATPOWER. The study preserves both copies’ loads and original ratings. [MATPOWER source](https://github.com/MATPOWER/matpower/blob/1a828c7af590714499284e36ee9c81273388c594/data/case300.m) · [Case construction](https://github.com/ninadsonawane/GridSFM-study/blob/main/configs/network-case300x2.json) · [University of Washington Power Systems Test Case Archive](https://labs.ece.uw.edu/pstca/)

## Start the original solver sandbox without the model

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

For an existing archive, set `MYGRID_RESEARCH_DIR` to the directory containing its `index.json`. This lets the server read a private archive alongside a separate experiment database. The optional exact-report tests expect the original report snapshots in `data/research/`. Other historical runs can have different numerical results.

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
