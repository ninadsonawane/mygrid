# mygrid — Product & Architecture Fluency Guide


---

## 1. The mental model in one picture

```
┌──────────────────  mygrid (our product) ──────────────────┐
│                                                          │
│   Web UI (React/HTML)                                    │
│        │  HTTP / JSON                                    │
│   FastAPI backend                                        │
│        │  calls Python objects directly                  │
│   ┌──────────────────────────────────────────────────┐   │
│   │  VeraGridEngine  (the calculation brain)         │   │
│   │                                                  │   │
│   │  Grid file ──parse──▶ MultiCircuit ──compile──▶  │   │
│   │  (.gridcal)         (device graph)  NumericalCircuit│ │
│   │                                      │               │
│   │                                      ▼               │
│   │                              Driver  (PFlow / ACOPF) │
│   │                                      │               │
│   │                                      ▼               │
│   │                              Results  (JSON tables)  │
│   └──────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────┘
```

**Three ideas to internalize:**

1. **The grid file is the data contract.** Buses, lines, generators, loads,
   transformers all live in a single file. Everything downstream reads from it.
2. **The Engine has two phases: parse and compile.** First it builds a readable
   object model (`MultiCircuit`). Then it compiles that into fast numerical
   arrays (`NumericalCircuit`). Solvers run on the compiled form.
3. **A Driver is a simulation. "Driver", "simulation", "flow" = same thing.**
   Run Power Flow → `PowerFlowDriver`. Run ACOPF → `OptimalPowerFlowDriver`.

---

## 2. The data model — where everything sits

### 2.1 On disk: `.gridcal` and `.veragrid` are ZIP files of JSON

Despite the extensions, **a grid file is a compressed folder**. Unzip
`case14.gridcal` and you get:

```
case14.gridcal
├── circuit.model          # grid-level metadata: Sbase=100 MVA, fBase=50 Hz, name
├── model_data/            # one JSON file PER DEVICE TYPE
│   ├── bus.model          #   [ {bus1}, {bus2}, ... ]
│   ├── generator.model    #   [ {gen1}, {gen2}, ... ]
│   ├── load.model         #   [ {load1}, ... ]
│   ├── line.model         #   [ {line1}, ... ]
│   ├── transformer2w.model
│   ├── ... (90+ element types, most empty)
├── symbolic_data/         # internal algebra blocks (not for us)
└── diagrams/              # GUI drawing coordinates (ignorable)
```

So **yes — it's effectively JSON**, just wrapped in a zip for compactness and
to keep many files in one.

### 2.2 Every device is one JSON record, and every parameter is a field

Let's read the real fields. A **bus** record contains its type and voltage
limits:

```json
{
  "idtag": "e6602c3956844365ac09e825fbff3d64",   // unique id, the "primary key"
  "name": "1",
  "is_slack": true,          // ← bus TYPE: is this the reference/slack bus?
  "Vnom": 0.0,               // nominal kV (0 in case14 = uses base)
  "Vm0": 1.06,               // initial / setpoint voltage (pu)
  "Va0": 0.0,                // initial angle (rad)
  "Vmin": 0.94, "Vmax": 1.06 // ← hard limit: voltage must stay in here
}
```

A **generator** record carries cost, active/reactive limits, and bus link:

```json
{
  "idtag": "9c81a625f85c4708a85a6a6d62b4ba09",
  "name": "gen",
  "bus": "e6602c3956844365ac09e825fbff3d64", // ← FK to a bus via its idtag
  "P": 232.4,        // dispatched active power (MW)
  "Pmin": 0.0, "Pmax": 332.4,   // ← active power limits
  "Qmin": 0.0, "Qmax": 10.0,    // ← reactive power limits
  "Cost": 20.0,      // ← marginal generation cost (OPF objective)
  "Snom": 9999.0,    // nominal MVA
  "Vset": 1.06,      // voltage setpoint (PV bus control)
  "control_mode": ...          // e.g. "Voltage" → PV bus; "Q" → PQ
}
```

A **line** record carries impedance, susceptance, and rating:

```json
{
  "name": "1_2_1",
  "bus_from": "e6602c...", "bus_to": "4d2407...",  // FKs to buses
  "R": 0.01938, "X": 0.05917, "B": 0.0528,  // per-unit impedance
  "Length": null, "rate": 10000.0           // ← thermal limit (MVA)
}
```

### 2.3 The crucial insight: it's a graph connected by `idtag`

There is **no relational database**. The grid is a linked object graph:

- `bus.model` defines all buses (nodes).
- `line.model`/`transformer.model` connect two buses (`bus_from`→`bus_to`).
- `generator.model`/`load.model`/`shunt.model` attach to one bus.
- `rate` on a line = thermal capacity (the congestion constraint).
- `Pmax`/`Qmax`/`Vmin`/`Vmax`/`Cost` = the OPF constraints & objective.

**This is exactly "the params sit in data"** — every physical spec (Vnom, kV,
MVAr, MVA rating, $/MWh cost, MW limits) is a field on the matching JSON record.

### 2.4 In memory: `MultiCircuit` (the object graph)

When the engine loads a grid, it reads all these JSON records and builds live
Python objects:

```
MultiCircuit                     (Devices/multi_circuit.py)
├── buses:   [Bus, Bus, Bus]     (Bus.is_slack, .Vnom, .Vm0, .Vmin/max)
├── lines:   [Line, Line, ...]   (Line.bus_from→bus_to, .R, .X, .B, .rate)
├── transformers: [...]          (Transformer2W)
├── loads:   [Load, ...]         (Load.bus, .P, .Q)
├── generators: [Generator,...]  (Gen.bus, .P, .Pmin/max, .Qmin/max, .Cost, .Vset)
├── shunts:  [...]
└── Sbase / fBase / name ...
```

This is what our `engine_wrapper.load_grid_file()` returns via
`gce.open_file()` → it calls `parse_veragrid_data()`
(`IO/veragrid/pack_unpack.py:1722`), which constructs the `MultiCircuit`.

---

## 3. The two-step compute pipeline: parse → compile → solve

### Step A — Parse: `.gridcal` → `MultiCircuit`

```
gce.open_file("case14.gridcal")            # engine_wrapper.py
  └─ FileOpen → parse_veragrid_data()      # pack_unpack.py:1722
        └─ reads JSON dict per device type
        └─ returns MultiCircuit (object graph)
```

Devices are **`EditableDevice`** subclasses declaring their fields as
`GCProp`s — the same declarations drive editing, (de)serialization, and the
power-flow math. One definition of truth.

### Step B — Compile: `MultiCircuit` → `NumericalCircuit`

Solvers can't run on Python objects efficiently, so the engine compiles the
graph into **numba-accelerated numeric arrays**:

```
compile_numerical_circuit_at(circuit=grid, ...)   # Compilers/circuit_to_data.py
  └─ NetworkX graph → find islands (Topology/topology.py)
  └─ Per-island: buses, branches, gens, loads → flat numpy arrays
  └─ Build admittance matrix Ybus (Admittance/admittance_matrices.py)
  └─ Returns NumericalCircuit
```

`NumericalCircuit` is the "machine-readible grid" — all buses/gens/branches
as indexed arrays, ready for matrix math.

### Step C — Solve: `NumericalCircuit` → Results

The Driver wraps the numerical method. For **ACOPF** the chain is:

```
OptimalPowerFlowDriver.run()              # Simulations/OPF/opf_driver.py:300
  └─ (solver == NONLINEAR_OPF)
  └─ run_nonlinear_opf(grid, options)     # Simulations/OPF/ac_opf_worker.py:71
        └─ compile_numerical_circuit_at()  # → NumericalCircuit
        └─ split_into_islands()
        └─ build NonLinearOptimalPfProblem  # Formulations/ac_opf_problem.py
             (objective: min Σ Cost_i·P_i
              constraints: PF equations, Pmin/max, Qmin/max,
                           Vmin/max, line rate, reference angle)
        └─ Newton-Raphson interior-point solve      # NumericalMethods/
        └─ returns NonlinearOPFResults
  └─ wrap into driver.results
```

For **Power Flow** (no optimization, just physics):

```
PowerFlowDriver.run()                      # Simulations/PowerFlow/power_flow_driver.py
  └─ multi_island_pf()
        └─ compile_numerical_circuit_at()   # → NumericalCircuit
        └─ Newton-Raphson solve (V, θ)      # NumericalMethods/newton_raphson_fx.py
        └─ returns PowerFlowResults
```

### What the solvers actually do differently

| | Power Flow | ACOPF |
|---|---|---|
| Question | "Given P/Q injections, what are V & θ?" | "Cheapest dispatch that satisfies all limits?" |
| Solves | KCL/KVL equations only | Min(cost) subject to KCL/KVL + limits |
| Decision vars | V, θ | gen P, gen Q, V, θ, shadow prices |
| Enforces limits | **no** (slack absorbs everything) | **yes** (all of them) |
| Gives you | voltages, flows, losses | dispatch, LMPs, losses, convergence |

---

## 4. Exposing it as an API (what we built)

This is the single piece we own — everything above is reused VeraGridEngine.

```
POST /api/grids/upload        # receive .gridcal, parse into MultiCircuit, keep in memory
POST /api/simulate            # body: {"grid","simulation","max_iter","tolerance"}
  ├─ simulation == "power_flow" → run_power_flow()   → PF results dict
  └─ simulation == "ac_opf"    → run_ac_opf()        → ACOPF results dict
GET  /api/grids/{name}        # summary (buses/loads/gens/lines)
```

Our thin wrapper (`engine_wrapper.py`) serializes `driver.results.get_dict()`
(pandas/numpy) into plain JSON the browser can render.

**Result schemas in one glance:**

| Result field | PF | ACOPF | Meaning |
|---|---|---|---|
| `voltage` | `{real,imag}` | `{real,imag}` | bus V magnitude & angle |
| `loading` | `{real,imag}` | plain list | branch × rating |
| `Sf` / `Sbus` | dict | dict | branch/bus power flows |
| `gen_p` | list | — | generator active power (PF) |
| `generator_power` | — | list | generator active power (OPF) |
| `bus_shadow_prices` | — | list | **LMPs / congestion prices** |
| `converged` | — | bool | did ACOPF find a feasible optimum? |
| `error` | — | float | solver residual |

> Note: PF and ACOPF return **different key names** for generator power
> (`gen_p` vs `generator_power`) and `loading` differs in shape — the frontend
> must handle both. We already do.

---

## 5. The ACOPF end-to-end journey (with code + locations)

```
STEP 1  Upload grid file
        POST /api/grids/upload                  backend/main.py
        └─ load_grid_file()                     backend/engine_wrapper.py
              └─ gce.open_file("case14.gridcal")
                    └─ parse_veragrid_data()    Engine/IO/veragrid/pack_unpack.py:1722
                          └─ MultiCircuit (bus/load/gen/line object graph)
        store in GRIDS["case14"]

STEP 2  Run simulation
        POST /api/simulate  {"simulation":"ac_opf"}
              └─ run_ac_opf()                   backend/engine_wrapper.py
                    └─ OptimalPowerFlowOptions(solver=NONLINEAR_OPF,
                                               ips_tolerance=1e-4,
                                               ips_control_q_limits=True)
              └─ OptimalPowerFlowDriver.run()   Engine/.../OPF/opf_driver.py:300
                    └─ run_nonlinear_opf()      Engine/.../OPF/ac_opf_worker.py:71
                          └─ compile_numerical_circuit_at()   Engine/Compilers/circuit_to_data.py
                                └─ NumericalCircuit
                          └─ NonLinearOptimalPfProblem        Engine/.../OPF/Formulations/ac_opf_problem.py
                          └─ Newton-Raphson (interior-point)  Engine/.../OPF/NumericalMethods/
                          └─ NonlinearOPFResults
                    └─ results.get_dict()       Engine/.../OPF/opf_results.py
              └─ serialize to JSON

STEP 3  Render
        frontend/index.html  → tables: voltage, branches, gens, LMPs, OPF status
```

**What comes out** (case14):
- `generator_power = [194.3, 36.7, 28.7, 0.0, 8.5]` → cheapest dispatch
- `voltage` → all buses in 0.99–1.06 pu (within Vmin/Vmax limits)
- `bus_shadow_prices` → LMPs (some equal to marginal gen cost $20 when
  unconstrained; higher when a line is binding)
- `converged: True`, `error: ~1e-8` → feasible optimum found

---

## 6. Vocabulary for talking to utilities & professors

| Term | What it means | Where it shows up |
|---|---|---|
| **Base (Sbase)** | Power scaling factor; case14 uses 100 MVA | `circuit.model` |
| **pu (per-unit)** | voltages normalized to 1.0; Vmin/Vmax around 1.0 | bus records |
| **Slack / reference bus** | sets V & θ reference; absorbs mismatch | `bus.is_slack` |
| **PV / PQ bus** | gen voltage-controlled / load bus | `gen.control_mode`, bus type |
| **Pmax / Qmax** | generator active/reactive capability | `generator.model` |
| **rate (MVA)** | line thermal limit → congestion when binding | `line.model` |
| **Cost ($/MWh)** | marginal cost → OPF merit-order objective | `generator.model` |
| **LMP / shadow price** | marginal price of power at a bus; rises where the grid is constrained | ACOPF `bus_shadow_prices` |
| **Loading %** | branch flow / rate × 100; >100% = overload | PF/OPF `loading` |

---

