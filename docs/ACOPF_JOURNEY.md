# ACOPF End-to-End Journey — NPTEL 3-Bus, with Real Data

> This is a **walkthrough with actual program output** — no theory, every number
> below was printed by running the real engine on `NPTEL_3Bus_NR.veragrid`.
>
> Grid: 3 buses, 2 generators, 2 loads, 3 lines, Sbase=100 MVA, 10 kV.

---

## THE PIPELINE (5 stages)

```
 .veragrid (ZIP of JSON)      ←--- what the user uploads
      │  open_file() / parse_veragrid_data()
      ▼
 MultiCircuit (Python objects)  ←--- object graph in memory
      │  compile_numerical_circuit_at()
      ▼
 NumericalCircuit (numpy/numba arrays)
      │  run_nonlinear_opf()  [ACOPF]
      ▼
 OptimalPowerFlowResults  (get_dict() → JSON)
      │
      ▼
 Web UI tables
```

---

## STAGE 0 — The file on disk: `.veragrid` is a ZIP of JSON

Unzipping `NPTEL_3Bus_NR.veragrid` reveals a **`multiverse/` container** (this
file was saved from the VeraGrid GUI, so it also embeds saved session results):

```
multiverse/8793164e.../model_data/
├── circuit.model     # name="ACOPF&PF", Sbase=100, fBase=50.0
├── bus.model         # 3 buses
├── generator.model   # 2 generators
├── load.model        # 2 loads
├── line.model        # 3 lines
└── ... (90+ more, empty)
multiverse/8793164e.../sessions/
├── Power Flow/Optimal power flow/*.parquet   # saved PF results
└── Optimal power flow/Optimal power flow/*.parquet  # saved ACOPF results
```

**The `circuit.model`** — grid-global params:

```json
{ "name": "ACOPF&PF", "Sbase": 100, "fBase": 50.0,
  "user_name": "ninadsonawane", "idtag": "8793164e..." }
```

`Sbase = 100 MVA` is the base — every generator/load/branch quantity is in
these same units unless specified otherwise.

---

## STAGE 0.5 — The actual JSON records (this is the "data model")

### Bus (node) records — where **voltage limits & type** live

```json
{ "idtag": "b71ea3...", "name": "Bus 0", "is_slack": true,
  "Vnom": 10.0, "Vm0": 1.05, "Va0": 0.0, "Vmin": 0.9, "Vmax": 1.1 }
{ "idtag": "236287...", "name": "Bus 1", "is_slack": false,
  "Vnom": 10.0, "Vm0": 1.0,  "Vmin": 0.9, "Vmax": 1.1 }
{ "idtag": "438ac9...", "name": "Bus 2", "is_slack": false,
  "Vnom": 10.0, "Vm0": 1.0,  "Vmin": 0.9, "Vmax": 1.1 }
```

- `is_slack=True` → **Bus 0 is the reference bus** (θ = 0, absorbs mismatch).
- `Vmin/Vmax` = the **voltage security limits** the ACOPF must respect.

### Generator records — where **cost, power limits, Q limits, control mode** live

```json
{ "idtag": "571a79...", "name": "gen@Bus 1",
  "bus": "236287...",              // foreign key → Bus 1 (idtag graph link!)
  "P": 50.0, "Pmin": 0.0, "Pmax": 100.0,   // active-power limits
  "Qmin": -50.0, "Qmax": 5.0,             // reactive-power limits
  "Cost": 10.0, "Snom": 100.0, "control_mode": "Q" }

{ "idtag": "c78403...", "name": "gen@Bus 0 or Slack Generator",
  "bus": "b71ea3...",              // → Bus 0 (slack)
  "P": 0.0, "Pmin": 0.0, "Pmax": 600.0,
  "Qmin": -50.0, "Qmax": 5.0,            // ← Qmax is 5 MVAr !
  "Cost": 20.0, "Snom": 600.0, "control_mode": "V" }
```

- `Cost` ($/MWh) → the **objective function** of the ACOPF (minimize cost).
- `Pmin/Pmax`, `Qmin/Qmax` → the **constraints** the ACOPF enforces.
- `control_mode` "V" (slack, voltage-controlled) vs "Q" (gen at Bus 1).

> ⚠️ **Note this grid's Qmax=5 on both gens.** Total Q capacity = 10 MVAr, but
> the loads need 185 MVAr. With Qmax=5 on the Slack too, ACOPF is **infeasible**
> and reports `converged: false`. This is a *real* example of the limit logic.

### Load records — where **demand P & Q** live

```json
{ "idtag": "463f79...", "name": "Load@Bus 1", "bus": "236287...",
  "P": 305.6, "Q": 140.2, "Cost": 1200.0 }
{ "idtag": "9f27c2...", "name": "Load@Bus 2", "bus": "438ac9...",
  "P": 138.6, "Q": 45.2, "Cost": 1200.0 }
```

Total demand = (305.6+138.6)=**444.2 MW**, (140.2+45.2)=**185.4 MVAr**.

### Line (branch) records — where **impedance & thermal rating** live

```json
{ "idtag": "c95fc2...", "name": "Line 1", "bus_from": "b71ea3...", "bus_to": "236287...",
  "R": 0.02, "X": 0.04, "B": 1e-20, "rate": 250.0 }
{ "name": "Line 2", "bus_from": "236287...", "bus_to": "438ac9...",
  "R": 0.00125, "X": 0.025, "rate": 250.0 }
{ "name": "Line 3", "bus_from": "438ac9...", "bus_to": "b71ea3...",
  "R": 0.01, "X": 0.03, "rate": 250.0 }
```

- `R`/`X`/`B` = per-unit resistance/reactance/susceptance.
- `rate = 250 MVA` = **thermal (congestion) limit** — ACOPF will not let flow
  exceed this.

### The takeaway

> **The .veragrid file IS the data contract.** Buses = nodes; lines =
> edges; gens/loads = injections. Every limit, cost, and spec is a JSON field.
> There is **no database** — it's a graph linked by `idtag` foreign keys.

---

## STAGE 1 — In memory: `MultiCircuit` (object graph)

Loaded via `gce.open_file(path)` which calls `parse_veragrid_data()`
(`Engine/IO/veragrid/pack_unpack.py:1722`).

```
MultiCircuit                    (Devices/multi_circuit.py)
  name = 'ACOPF&PF', Sbase=100
  buses:  [Bus0(slack,Vm0=1.05,Vmin=0.9,Vmax=1.1),
           Bus1(Vm0=1.0), Bus2(Vm0=1.0)]
  generators: [gen@Bus1(P=50,Pmax=100,Cost=10,Qmax=5),
               Slack(P=0,Pmax=600,Cost=20,Qmax=5)]
  loads:  [Load@Bus1(P=305.6,Q=140.2), Load@Bus2(P=138.6,Q=45.2)]
  lines:  [Line1:Bus0->Bus1(R=0.02,X=0.04,rate=250), ...]
```

Each device is an **`EditableDevice`** — a Python object whose fields are
declared as `GCProp`s (single source of truth for editing + serialize + math).

---

## STAGE 2 — Compile: `MultiCircuit` → `NumericalCircuit`

Called by the ACOPF worker: `compile_numerical_circuit_at(circuit=g)`
(`Engine/Compilers/circuit_to_data.py`).

`NumericalCircuit` is **flat, indexed numpy arrays** — the "machine-readable
grid" ready for matrix solvers. Real output for this grid:

```
nbus=3  nbr=3  ngen=2  nload=2  nshunt=0  Sbase=100

bus_data:
  names        = ['Bus 0' 'Bus 1' 'Bus 2']
  bus_types    = [3 1 1]        # 3=slack, 1=PQ
  Vnom         = [10. 10. 10.]
  Vmin/Vmax    = [0.9 0.9 0.9] / [1.1 1.1 1.1]
  is_p_controlled = [False True True]
  is_vm_controlled= [True False False]   # only slack holds V

generator_data:
  names    = ['gen@Bus 1' 'gen@Bus 0 or Slack Generator']
  bus_idx  = [1 0]              # which bus each gen sits on
  p        = [50.   0.]
  pmin     = [0.  0.]  pmax   = [100. 600.]
  qmin     = [-50. -50.]  qmax = [5. 5.]
  control_mode_int = [0 1]      # 0=Q ctrl, 1=V ctrl (slack)

load_data:
  names    = ['Load@Bus 1' 'Load@Bus 2']
  bus_idx  = [1 2]
  S        = [305.6+140.2j, 138.6+45.2j]   # complex power P+jQ

active_branch_data:
  tap_module = [1. 1. 1.]   tap_angle = [0. 0. 0.]
```

Key transformations from Stage 1 → 2:
- Object attributes → **numpy arrays indexed by bus/device order**.
- `MultiCircuit.bus.bus_type` → integer code in `bus_types`.
- Complex numbers → `numpy complex128` (e.g. load `S = 305.6+140.2j`).
- The compiler also builds the **admittance matrix Ybus** and finds islands
  (`split_into_islands()`).

**This is where numba comes in.** The arrays are numba `@njit(cache=True)`
compatible so the Newton-Raphson / interior-point solve runs compiled, not in
pure Python.

---

## STAGE 3 — ACOPF Driver: from call to results

```
OptimalPowerFlowDriver(grid=g, options=NONLINEAR_OPF)
  .run()                                        opf_driver.py:300
   └─ run_nonlinear_opf(grid, options)          ac_opf_worker.py:71
        ├─ compile_numerical_circuit_at()  → NumericalCircuit
        ├─ split_into_islands()
        └─ NonLinearOptimalPfProblem            Formulations/ac_opf_problem.py
             objective : min Σ Cost_i · P_i
             constraints: power-flow eqs, Pmin/max, Qmin/max,
                          Vmin/max, line rate, θ_ref
           solve → Newton-Raphson interior-point  NumericalMethods/
           → NonlinearOPFResults
```

### Real ACOPF results (with Slack Qmax set to 300 so it converges)

**Optimal generator dispatch (the whole point of OPF):**

```
              P (MW)    Q (MVAr)
gen@Bus 1     100.0      5.0        ← cheaper (Cost=10), hits Pmax=100
Slack Gen     354.35   205.6        ← expensive (Cost=20), makes up the rest
```

Interpretation: **merit order** — the cheap generator (Cost=10) dispatches to
its Pmax (100 MW); the expensive slack covers the remaining demand (~354 MW).

**Bus voltages (all within Vmin/Vmax 0.9–1.1 pu):**

```
Bus 0:  |V|=1.1000 pu, θ=0°        (slack, fixed)
Bus 1:  |V|=1.0364 pu, θ=-2.69°
Bus 2:  |V|=1.0515 pu, θ=-2.22°
```

**Shadow prices / LMPs — the marginal cost of power at each bus:**

```
bus_shadow_prices = [0.20, 0.21, 0.21]
```

All ≈ equal → **no congestion** (no line is binding). If a line hit its rate,
the affected bus LMP would spike far above the others.

**Convergence:**

```
converged: True     error: 1.38e-07
```

`error` = solver residual; it's the number the interior-point method drives to
~0. When the grid is infeasible (e.g. Slack Qmax=5), `converged` flips to
`False` and `error` stays large — that's how you *detect* a bad grid.

---

## STAGE 4 — Results → JSON → Web UI

`driver.results.get_dict()` produces a dict of lists (numpy/parquet-backed),
which our `engine_wrapper` serializes to JSON. Key fields:

| Field | Value here | Meaning |
|---|---|---|
| `generator_power` | `[100.0, 354.35]` | optimal MW dispatch |
| `generator_reactive_power` | `[5.0, 205.6]` | optimal MVAr dispatch |
| `voltage` | `{real:[1.10,1.036,1.051], imag:[...]}` | bus V phasors |
| `bus_shadow_prices` | `[0.20,0.21,0.21]` | LMPs |
| `loading` | plain list | branch flow ÷ rate |
| `converged` | `true` | feasibility |
| `error` | `1.38e-07` | solver residual |

> ⚠️ ACOPF results use keys `generator_power`/`generator_names`/`bus_shadow_prices`
> and `loading` as a **list**; PowerFlow results use `gen_p`/`gen_names` and
> `loading` as `{real,imag}`. The UI must handle both (our frontend does).

---

## Summary: the 5 transformations

| Stage | Data form | Key code |
|---|---|---|
| 0 | ZIP of JSON `.model` files | on disk |
| 0.5 | JSON records (bus/gen/load/line) | `parse_veragrid_data` |
| 1 | `MultiCircuit` object graph | `open_file` → `pack_unpack.py:1722` |
| 2 | `NumericalCircuit` numpy arrays | `compile_numerical_circuit_at` |
| 3 | `OptimalPowerFlowResults` | `ac_opf_worker.py:71` |
| 4 | JSON → web tables | `results.get_dict()` |

**Every limit and cost that matters** (Pmax, Qmax, Vmin/Vmax, line rate,
gen Cost) starts in the JSON, becomes object attributes, becomes numpy arrays,
and ends up as the constraints of the ACOPF optimization — which returns the
optimal dispatch + voltages + LMPs you see in the UI.
