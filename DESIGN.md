# pcbverify: architecture and MVP plan

A standalone, open-source app that verifies and tests finished or in-progress PCBs. It works with KiCad first. Altium and other PCB tools follow once KiCad works well. Solvers decide what is true; the LLM helps set up checks, explains failures and suggests fixes.
`pcbverify` is a working name. Tool facts were checked on 2026-12-22 (sources in section 12).

## 1. Decisions

| # | Decision | Why |
|---|---|---|
| D1 | **It is a verifier, not a PCB editor.** Source files are opened read-only. Fixes come back as suggestions that you apply in your own tool. | One product works for every PCB tool, and it can never damage a design. |
| D2 | **KiCad first, then Altium.** Every feature must work on KiCad boards before Altium work starts. | KiCad is the open-source tool, so an open verifier must serve it best. Altium later needs only a new importer: `kicad-cli pcb import` in KiCad 10 lists `altium`. |
| D3 | **An import must prove itself before its results count.** The imported copper is compared with Gerbers and a netlist exported by the original tool. | A conversion error would otherwise look like a board fault, or hide one. |
| D4 | **A verdict is PASS, FAIL or INCONCLUSIVE.** Solver uncertainty counts against the board. | "The solver didn't converge" must never read as "no problem found". |
| D5 | **The LLM cannot change a limit, load case, checker setting or DRC exclusion.** No tool for it exists. | This is stronger than a prompt instruction. |
| D6 | **Suggested fixes are tested on a private copy** and re-simulated before you see them. | You get "4 mm wide gives 12.8 mV", not "try a wider trace". |
| D7 | **Small built-in solvers for copper and heat; existing solvers for the rest.** ngspice, openEMS and gerber2ems do circuits and RF. KiPI and padne serve as cross-checks. | The built-in solver needs only numpy, reports the current in every track, and keeps GPL code out of the core. |
| D8 | **Python core under Apache-2.0; GPL solvers run as separate processes.** | openEMS, padne and KiPI are GPL-3.0; ngspice is BSD. Get licence advice before bundling them in one installer. |
| D9 | **Do not build on KiCad's SWIG `pcbnew` bindings.** Use `kicad-cli` and our own file reader. | KiCad plans to remove SWIG in version 11, and 11.0.0 RC1 was published on 2026-12-16. |

### What already exists, and what this adds

**KiPI is the closest existing project.** It is a GPL-3.0 standalone app and KiCad plugin that already does DC drop, board temperature, PDN impedance and switcher-noise coupling, and it opens KiCad, ODB++ and HyperLynx files. Rebuilding that would waste your time.

`pcbverify` adds what sits around it:

- one pass/fail contract across circuit, power, thermal, signal-integrity and RF checks;
- circuit simulation, impedance, return-path and S-parameter checks beside the power checks;
- direct Altium board import with an import-accuracy check;
- diagnoses with tested fixes, and evidence anyone can re-run;
- a command that fails a CI build when a board change breaks a limit.

Talk to KiPI's author early. Comparing results on shared boards would help both projects.

**Relation to Cuprio.** Cuprio designs a board from a description through staged approvals. This product keeps the idea of staged, inspectable checks, but starts from a board you designed. Generating boards is a possible later add-on (section 10), and nothing depends on it.

**Not in scope:** editing or routing boards, EMC compliance prediction, safety certification, and any claim that a verified board needs no prototype.

## 2. System diagram

```text
  KiCad project     Altium .PcbDoc     PADS / Eagle / ...     ODB++, IPC-2581
       |                  |                    |                     |
       |                  +---------+----------+                     |
       |                            v                                v
       |                  kicad-cli pcb import              neutral-format readers
       v                            v                                v
+--------------------------------------------------------------------------------+
| IMPORT LAYER (read-only)                                                       |
| normalise -> BOARD MODEL -> reconcile with source Gerbers + netlist -> TRUST   |
+--------------------------------------------------------------------------------+
        |                              ^
        |                              | loads, limits, models  (setup wizard)
        v                              |
+--------------------------------------------------------------------------------+
| UI: CLI | local web app | KiCad plugin button | CI job           <-- HUMAN     |
|     board view, failures, margins, evidence      owns limits, signs waivers    |
+--------------------------------------------------------------------------------+
        |                                            ^
        v                                            |
+---------------------+   MCP: read, run, suggest   +----------------------------+
| LLM ASSISTANT       |---------------------------->| TOOL SERVER                |
| setup helper        |<----------------------------| typed tools, permissions   |
| diagnoser, critic   |     diagnostics (JSON)      +----------------------------+
+---------------------+                                      |
   no shell, no file writes, no solver settings              v
=============================== TRUST BOUNDARY ==================================
+--------------------------------------------------------------------------------+
| DETERMINISTIC KERNEL                                                           |
|  contract (locked) --> check planner --> verdict = f(value, u, limit)          |
|                              |                 ^            |                  |
|  trial engine                |                 |            v                  |
|  (edits a private copy) -----+                 |      evidence store           |
+--------------------------------------------------------------------------------+
                               |                 |                      ^
                               v                 | normalised results   | facts
        +----------------------------------------------------+  +----------------+
        | SOLVER WORKERS (sandboxed, version-pinned)         |  | PART MEMORY    |
        | Rules  kicad-cli DRC/ERC, fab rules, creepage      |  | pinouts, abs   |
        | T1     ngspice | KiPI, padne | thermal             |  | max, theta,    |
        | T2     2D field solver | RLGC | IBIS | return path |  | models         |
        | T3     openEMS (3D FDTD) via gerber2ems            |  +----------------+
        +----------------------------------------------------+          ^
                               ^                                       |
                               | calibration                  datasheets, vendor
                     +--------------------+                   models (UNTRUSTED)
                     | EVAL SUITE + LAB   |
                     | golden, VNA, scope |
                     +--------------------+
```

### 2.1 How someone uses it

1. **Open** a KiCad project or an Altium `.PcbDoc`, ideally with that tool's Gerbers.
2. **Set up.** The assistant proposes rails, loads and limits from the board and datasheets. You confirm each number. This is saved next to the board and reused.
3. **Run.** Checks run in parallel, with fast ones first.
4. **Read** the failures, the smallest margins, and what could not be checked.
5. **Fix** in KiCad or Altium, using the tested suggestion.
6. **Re-check.** Only checks whose inputs changed run again.

### 2.2 What can be checked depends on the input

The app shows this table for your board, so a skipped check is never mistaken for a pass.

| Check | KiCad project | Altium `.PcbDoc` | ODB++ / IPC-2581 | Gerbers only |
|---|---|---|---|---|
| Spacing, width, drill (fab rules) | Yes | Yes | Yes | Partial, no nets |
| ERC, schematic parity | Yes | No; needs a schematic netlist (v1) | No | No |
| IR drop, current density, temperature | Yes + loads | Yes + loads | Yes + loads | No |
| Circuit simulation (SPICE) | Yes + models | Needs a netlist with values + models | Needs values + models | No |
| Impedance, skew, return path | Yes + stackup | Yes + stackup | Yes + stackup | No |
| 3D EM S-parameters | Yes + ports | Yes + ports | Yes + ports | Possible with manual ports |

Loads, materials and models are missing from every format, so the setup step is essential. The headless `kicad-cli` lists no schematic import, which is why Altium circuit checks come later than board checks.

### 2.3 Check suites

| Suite | Hard checks | Phase |
|---|---|---|
| `import` | Copper per layer, drills, net connectivity and component count match the source tool's own output | Altium stage |
| `fab` | DRC against a manufacturer rule profile, creepage/clearance. KiCad boards also get ERC, schematic parity and their own rules. | MVP |
| `power` | IR drop, current density, via current, power-tree dissipation | MVP |
| `circuit` | ngspice bias, ripple and load step at all corners; abs-max derating | MVP (KiCad), later for Altium |
| `current` | Amps, A/mm² and heating of each track and via | MVP |
| `thermal` | Junction and board temperature, coupled to copper heating | MVP |
| `si` | Z0, Zdiff, skew, return path, crosstalk, IBIS screening | v1 |
| `rf` | S-parameters, resonances, matching | v2 |

KiCad's `--severity-all` is documented as covering every severity, exclusions included. The adapter lists each exclusion separately for sign-off.

### 2.4 Voltage drop, current and temperature

These are core checks, each with its own limit.

| Quantity | Method | Built |
|---|---|---|
| Voltage drop | Tracks as exact resistors, pours as a finite-volume grid, vias as barrels; supply and shared ground return | Yes |
| Current per track and via | From the same solve; shown in A and A/mm² | Yes |
| Track and via heating | IPC-2221 fit, with 30% allowed for its scatter | Yes |
| Board temperature | Thin plate: copper and laminate spread heat, air removes it. Copper heating raises resistance, which is solved together. | Yes |
| Junction temperature | Board temperature + power × theta_JB | Yes |
| Pour necks | Peak density is shown; needs a limit model for short necks | No |
| Heat over time, enclosures, airflow direction | Needs a transient 3D model | No |

The pour grid is solved at two sizes and the difference is part of the uncertainty. Airflow is varied by ±40%, which gives the range on temperatures.

### 2.5 Import accuracy (Altium stage)

| Problem | Handling |
|---|---|
| Layers, nets or shapes lost in conversion | Parse KiCad's JSON import report. Compare counts and connectivity with the source netlist or IPC-D-356 file. |
| **Copper pours differ.** KiCad's zone filler will not reproduce Altium's pour exactly. | Keep the imported fill, and let KiCad fill only planes that arrive empty. Then compare each layer with the source Gerber; differences above tolerance are drawn on the board. |
| Stackup missing or reinterpreted | Show it and require confirmation. Never assume 35 µm copper or FR-4 silently. |
| Source design rules may not carry over | Use a fab rule profile, and say that the original rules were not checked. |
| No Gerbers supplied | Status is `unreconciled`. Results are shown, but the verdict cannot be better than INCONCLUSIVE. |

KiCad boards are read natively. Zones are refilled in a private copy, and a difference from the saved file is reported as a stale pour.

## 3. Canonical data model

### 3.1 Files

Setup and results are text with stable ordering, so `git diff` works. They live beside the board and never inside it.

```text
my_board/
  my_board.PcbDoc            your design, never modified
  pcbverify/
    contract.yaml            limits + load cases + checker policy   (LOCKED, human-signed)
    setup.yaml               stackup, materials, ports, model assignments
    parts.lock.yaml          exact MPNs, fact and model hashes
    waivers.yaml             human-signed exceptions with reason and expiry
    board.json               normalised board model + id map to the source tool
    evidence/<sha256>.json   one record per check
    report.html              shareable result
```

Rules:

- **SI units only**, always written out. Conversion to mm and mil happens in adapters.
- **Every object keeps its source id**, so a failure points to the item in KiCad or Altium.
- **The board model is a snapshot.** The design file stays the truth; a new file means a new snapshot.
- In the MVP a private `.kicad_pcb` copy carries geometry to the solvers, because both KiCad and Altium inputs reach that format. The board model adds identity, provenance and trust.
- JSON Schema is generated from the models below, versioned with semver, and shipped with migrations.

### 3.2 Schema (Pydantic, executable)

This is the target schema. Version 0.1 uses a smaller subset, with a TOML setup file and plain dataclasses, so that it needs nothing but numpy.

```python
from __future__ import annotations
import hashlib, json, math
from enum import StrEnum
from typing import Annotated, Literal, Union
from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r"^[a-z_]+:[A-Za-z0-9_.+/\-]+$")]
Sha = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
Unit = Literal["V", "A", "ohm", "s", "Hz", "m", "degC", "K", "K/W", "W", "F", "H", "dB", "deg", "1"]

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

class Qty(Strict):
    v: float
    unit: Unit

def digest(obj: BaseModel) -> str:
    raw = json.dumps(obj.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode()).hexdigest()

# ---------- constraint contract: humans write it, the LLM can only read it ----------
class Fidelity(StrEnum):
    ideal = "ideal"; averaged = "averaged"; behavioral = "behavioral"; vendor = "vendor"

class Source(Strict):
    kind: Literal["user", "datasheet", "standard", "fab", "derived"]
    ref: str                                  # clause, page or derivation

class Constraint(Strict):
    id: Id
    metric: str                               # registered name, e.g. "ir_drop_loop"
    target: Id                                # net, instance, net pair or region
    op: Literal["<=", ">="]                   # a band is two constraints
    limit: Qty
    hard: bool = True
    suite: Literal["fab", "power", "circuit", "thermal", "si", "rf"]
    scenarios: list[Id] = Field(min_length=1)
    min_fidelity: Fidelity | None = None      # weakest model allowed to prove this
    source: Source
    owner: str

class Load(Strict):
    at: Id
    current: Qty

class Scenario(Strict):
    id: Id
    ambient: Qty
    vin: Qty
    loads: list[Load]

class Contract(Strict):
    schema_version: Literal["0.1"]
    constraints: list[Constraint] = Field(min_length=1)
    scenarios: list[Scenario] = Field(min_length=1)
    checker_policy: Sha                       # mesh limits, tolerances, DRC rules, escalation rules
    approved_by: str

    @model_validator(mode="after")
    def _refs(self):
        known = {s.id for s in self.scenarios}
        if len({c.id for c in self.constraints}) != len(self.constraints):
            raise ValueError("duplicate constraint id")
        for c in self.constraints:
            if missing := set(c.scenarios) - known:
                raise ValueError(f"{c.id}: unknown scenarios {missing}")
        return self

# ---------- part and datasheet memory ----------
class Cite(Strict):
    doc: Sha
    page: int = Field(ge=1)
    bbox: tuple[float, float, float, float]   # where on the page

class Level(StrEnum):
    extracted = "extracted"; cross_checked = "cross_checked"; human = "human"; measured = "measured"

class Fact(Strict):
    name: str                                 # "abs_max.VIN", "theta_JA", "fsw"
    min: float | None = None
    typ: float | None = None
    max: float | None = None
    unit: Unit
    conditions: str                           # "JESD51-7, 4-layer, still air"; never blank
    cite: Cite
    level: Level

    @model_validator(mode="after")
    def _has_value(self):
        if self.min is None and self.typ is None and self.max is None:
            raise ValueError("fact has no value")
        if not self.conditions.strip():
            raise ValueError("a fact without test conditions is unusable")
        return self

class Pin(Strict):
    number: str
    name: str
    etype: Literal["power_in", "power_out", "input", "output", "bidir", "passive", "open_drain", "nc"]
    required: bool = True
    cite: Cite

class Model(Strict):
    kind: Literal["spice", "ibis", "sparam", "thermal"]
    file: Sha
    fidelity: Fidelity
    runs_in: list[str]                        # solvers it was actually executed in
    valid_range: str

class Part(Strict):
    id: Id
    mpn: str                                  # full orderable number including package suffix
    manufacturer: str
    package: str
    datasheet: Sha
    pins: list[Pin] = Field(min_length=1)
    facts: list[Fact]
    footprint: str                            # KiCad lib:footprint
    footprint_sha: Sha
    models: list[Model]
    level: Level

# ---------- board model: a read-only snapshot, the same for every source tool ----------
class Layer(Strict):
    name: str
    kind: Literal["signal", "plane", "dielectric", "mask"]
    thickness: Qty
    er: float | None = None                   # dielectrics only
    tan_d: float | None = None
    confirmed: bool = False                   # a human accepted this value

class Component(Strict):
    id: Id
    refdes: str
    mpn: str | None = None                    # often absent; the setup step asks for it
    value: str | None = None
    footprint: str
    source_id: str                            # KiCad UUID or Altium unique id

class Net(Strict):
    id: Id
    name: str
    pins: list[str]                           # "U1.3"

class Copper(Strict):
    source_id: str
    kind: Literal["track", "arc", "via", "pad", "fill"]
    net: Id | None
    layers: list[str] = Field(min_length=1)
    points: list[tuple[float, float]] = Field(min_length=1)   # metres
    width: float | None = None                # track width or via drill, metres

class ImportCheck(Strict):
    what: Literal["copper_area", "drills", "connectivity", "components", "stackup"]
    layer: str | None = None
    difference: float = Field(ge=0)           # fraction
    tolerance: float = Field(ge=0)

class Board(Strict):
    schema_version: Literal["0.1"]
    source_tool: Literal["kicad", "altium", "pads", "eagle", "cadstar", "pcad", "fabmaster",
                         "solidworks", "odbpp", "ipc2581"]
    source_file: Sha
    importer: str                             # name and version
    layers: list[Layer]
    components: list[Component]
    nets: list[Net]
    copper: list[Copper]
    import_checks: list[ImportCheck] = []

    @model_validator(mode="after")
    def _pin_on_one_net(self):
        pins = [p for n in self.nets for p in n.pins]
        if len(pins) != len(set(pins)):
            raise ValueError("a pin is on more than one net")
        return self

    def trusted(self) -> bool:
        """KiCad is read natively. Everything else must be reconciled with its own exports."""
        ok = all(c.difference <= c.tolerance for c in self.import_checks)
        done = {c.what for c in self.import_checks}
        return ok and (self.source_tool == "kicad"
                       or {"copper_area", "drills", "connectivity", "components", "stackup"} <= done)

# ---------- evidence and verdicts ----------
class Verdict(StrEnum):
    PASS = "PASS"; FAIL = "FAIL"; INCONCLUSIVE = "INCONCLUSIVE"

class Evidence(Strict):
    constraint: Id
    scenario: Id
    inputs: Sha                               # digest of every design input this check reads
    contract: Sha
    solver: str                               # name, version, container digest
    status: Literal["ok", "not_converged", "out_of_domain", "crashed", "timeout"]
    value: Qty | None = None
    u: float | None = Field(default=None, ge=0)   # expanded uncertainty, same unit as value
    fidelity: Fidelity | None = None
    raw: Sha                                  # untouched solver output

_RANK = list(Fidelity)

def judge(c: Constraint, e: Evidence) -> Verdict:
    """The only code in the system that may produce a verdict."""
    if e.constraint != c.id or e.status != "ok" or e.value is None or e.u is None:
        return Verdict.INCONCLUSIVE
    if e.value.unit != c.limit.unit:
        return Verdict.INCONCLUSIVE
    if c.min_fidelity and (e.fidelity is None or _RANK.index(e.fidelity) < _RANK.index(c.min_fidelity)):
        return Verdict.INCONCLUSIVE
    sign = 1 if c.op == "<=" else -1
    margin = sign * (c.limit.v - e.value.v)   # positive is good
    if margin >= e.u:
        return Verdict.PASS
    return Verdict.FAIL if margin < -e.u else Verdict.INCONCLUSIVE

def blockers(contract: Contract, board: Board, suite: str, evidence: list[Evidence],
             fresh: dict[tuple[str, str], str]):
    """fresh maps (constraint, scenario) to the current input digest. An empty result means the suite passes."""
    locked, out = digest(contract), []
    if not board.trusted():
        out.append(("import", "-", "UNRECONCILED"))
    wanted = [c for c in contract.constraints if c.suite == suite and c.hard]
    if not wanted:
        out.append((suite, "-", "NOTHING_TO_CHECK"))      # an empty suite is not a pass
    for c in wanted:
        for s in c.scenarios:
            want = fresh.get((c.id, s))
            hits = [e for e in evidence if e.constraint == c.id and e.scenario == s
                    and e.contract == locked and want is not None and e.inputs == want]
            verdicts = [judge(c, e) for e in hits]
            if not verdicts:
                out.append((c.id, s, "NO_FRESH_EVIDENCE"))
            elif bad := [v for v in verdicts if v is not Verdict.PASS]:
                out.append((c.id, s, str(bad[0])))         # disagreeing solvers block too
    return out

# ---------- diagnostics: what the LLM reads ----------
class Locus(Strict):
    nets: list[Id] = []
    items: list[str] = []                     # refdes.pin or source-tool id
    layer: str | None = None
    xy: tuple[float, float] | None = None     # metres, board origin; for display and lookup only
    region: Id | None = None                  # named handle that trials can use

class Remedy(Strict):
    rank: int = Field(ge=1)
    op: str                                   # a trial op below, or "advice"
    args: dict[str, float | str]
    predicted: Qty                            # metric after the change, from a formula or sensitivity
    basis: str                                # catalogue rule id
    side_effects: list[str] = []

class Diagnostic(Strict):
    id: Id
    code: str                                 # stable, e.g. "PI.IR_DROP.NECKDOWN"
    constraint: Id | None                     # None for solver-health problems
    scenario: Id | None
    verdict: Verdict
    measured: Qty | None
    limit: Qty | None
    locus: Locus
    contributors: list[tuple[str, float]] = []   # share of the violation, sums to <= 1
    remedies: list[Remedy] = []
    evidence: Sha
    escalate: str | None = None

# ---------- trials: changes tested on a private copy, never on the user's files ----------
class SetValue(Strict):
    op: Literal["set_value"]; inst: Id; value: Qty
class SwapPart(Strict):
    op: Literal["swap_part"]; inst: Id; part: Id
class WidenPath(Strict):
    op: Literal["widen_path"]; net: Id; region: Id; width: Qty
class AddPour(Strict):
    op: Literal["add_pour"]; net: Id; region: Id; layer: str
class StitchVias(Strict):
    op: Literal["stitch_vias"]; net: Id; region: Id; count: int = Field(ge=1, le=200)

Op = Annotated[Union[SetValue, SwapPart, WidenPath, AddPour, StitchVias], Field(discriminator="op")]

class Trial(Strict):
    base: Sha                                 # board digest; a mismatch is rejected
    addresses: list[Id] = Field(min_length=1) # diagnostic ids
    hypothesis: str
    predicted: dict[Id, Qty]                  # constraint id -> expected value
    ops: list[Op] = Field(min_length=1, max_length=8)

class Suggestion(Strict):
    addresses: list[Id] = Field(min_length=1)
    text: str                                 # what to change, in the user's PCB tool's terms
    source_items: list[str]                   # ids to select in that tool
    trial: Sha | None = None                  # None means untested advice, and is labelled so
    before: Qty | None = None
    after: Qty | None = None
```

The server stamps who proposed a trial, and sets `trial`, `before` and `after` itself. The model cannot claim a fix was tested when it was not.

### 3.3 Example: contract, diagnostic and trial

A 3.3 V, 3 A buck output reaches its load through a 30 mm run of 1 mm wide, 35 µm copper. Copper resistivity is 1.72e-8 Ω·m at 20 °C with a 0.00393/K coefficient, and the copper is assumed to be at 60 °C.

- Resistance: 14.74 mΩ at 20 °C, 17.06 mΩ at 60 °C.
- Drop at 3 A: **51.2 mV**, against a 20 mV budget.
- Widening to 4 mm gives **12.8 mV** for that path.

```yaml
# contract.yaml (excerpt)
schema_version: "0.1"
approved_by: board_owner
checker_policy: "sha256:1111111111111111111111111111111111111111111111111111111111111111"
scenarios:
  - id: "scn:full_load_hot"
    ambient: {v: 50, unit: degC}
    vin: {v: 12, unit: V}
    loads: [{at: "inst:J2", current: {v: 3, unit: A}}]
constraints:
  - id: "c:3v3_ir_drop"
    metric: ir_drop_forward
    target: "net:3V3"
    op: "<="
    limit: {v: 0.020, unit: V}
    suite: power
    scenarios: ["scn:full_load_hot"]
    source: {kind: derived, ref: "3% rail tolerance minus regulator accuracy, ripple and load step"}
    owner: board_owner
```

```yaml
# diagnostic returned to the LLM
id: "d:0042"
code: PI.IR_DROP.NECKDOWN
constraint: "c:3v3_ir_drop"
scenario: "scn:full_load_hot"
verdict: FAIL
measured: {v: 0.0512, unit: V}
limit: {v: 0.020, unit: V}
locus:
  nets: ["net:3V3"]
  items: [L1.2, J2.1]
  layer: F.Cu
  xy: [0.0412, 0.0188]
  region: "region:3V3_L1_J2"
contributors: [["track L1.2 to J2.1, 1.0 mm wide", 1.0]]
remedies:
  - {rank: 1, op: widen_path, args: {width_m: 0.004}, predicted: {v: 0.0128, unit: V}, basis: PI-R01, side_effects: ["uses 3 mm more board width"]}
evidence: "sha256:2222222222222222222222222222222222222222222222222222222222222222"
```

```yaml
# trial proposed by the LLM
base: "sha256:3333333333333333333333333333333333333333333333333333333333333333"
addresses: ["d:0042"]
hypothesis: The 1 mm run carries the full 3 A and causes the whole violation.
predicted: {"c:3v3_ir_drop": {v: 0.0128, unit: V}}
ops:
  - {op: widen_path, net: "net:3V3", region: "region:3V3_L1_J2", width: {v: 0.004, unit: m}}
```

The trial engine turns `widen_path` into geometry on the private copy, and refuses if it would hit something. If the re-simulation passes, the user sees: "Widen the 3V3 track from L1.2 to J2.1 to 4 mm. Tested: 51.2 mV falls to 12.8 mV." The LLM never emits coordinates.

## 4. Part and datasheet memory

```text
PDF (untrusted) -> hash -> table/figure extraction --+
                                                     +-> compare -> Facts + citations -> human review -> usable
distributor API / vendor CAD data -------------------+      |
                                                            +-> any mismatch: conflict, blocks use
```

| Rule | Enforcement |
|---|---|
| Unknown MPN | The full orderable number must match a manufacturer or distributor record exactly. No fuzzy match and no "similar part". |
| Wrong package | Compare datasheet pinout with the board's pads and nets, plus schematic symbol pins when available. It also compares pitch, body and exposed-pad size. KiCad 11 allows symbol pins and pad numbers to differ through named pin maps, so the check must follow the map. |
| Pinout, abs max, land pattern | Require `level: human` before a check may rely on them. One review per part, reusable by every project. |
| Other facts | Require `cross_checked`: two independent sources, or two extraction methods that agree. |
| theta_JA | Stored with its test board. Used for screening only, because it depends on the board. Sign-off uses theta_JC/theta_JB with the actual copper. |
| Models | `runs_in` is filled only by executing the model. Many vendor SPICE models are encrypted and will not run in ngspice; then the part drops to an averaged model or the constraint stays INCONCLUSIVE. |
| No MPN on the board | Common in Altium and KiCad files. The setup step asks; part-based checks stay INCONCLUSIVE until answered. |
| Missing fact | The tool returns `UNKNOWN`. The LLM may not fill it from memory. |

Share facts, hashes and URLs in the public library. Do not redistribute datasheets or vendor models unless their licence permits it.

## 5. Solver integration

### 5.1 Worker contract

Every solver is wrapped the same way: `prepare(board, setup, scenario) -> job`, `run(job) -> raw`, `parse(raw) -> Evidence + Diagnostics`.

- Containers are pinned by digest, with no network, a read-only input mount and CPU, memory and time limits.
- The cache key is input digest + contract digest + solver digest, which also gives incremental re-runs.
- Each adapter declares a **validity domain**. Outside it the status is `out_of_domain`, whatever number came out.
- Uncertainty `u` combines mesh/timestep refinement, input tolerance (copper thickness, Dk, etch) and the measured error on the benchmark suite.
- An adapter is trusted only after it matches an analytic case, then a second solver, then lab data where that exists.

### 5.2 Solvers by tier

| Tier | Question | Tool | Method and checks |
|---|---|---|---|
| 1 | Bias, ripple, transient, corners | ngspice (BSD) | Batch run, binary raw-file parser. Corners first, Monte Carlo later. Loop stability needs at least an averaged model. |
| 1 | Power tree, dissipation, Tj screen | Own Python | Closed form. The report shows the arithmetic. |
| 1 | DC IR drop, current density | Built-in network and finite-volume solver | Matches closed-form tracks, vias, pours and spreading resistance. Cross-check against KiPI and padne (both GPL, run separately) is still to do. |
| 1 | Steady temperature | Built-in plate model + IPC-2221 | Matches even-heating and cooling-fin formulas. Air cooling dominates the error, so the range stays wide until checked on a real board. |
| 2 | Z0, Zdiff, RLGC | Own 2D quasi-static solver on scikit-fem (BSD) | Solve C with and without dielectric to get L and Z0. Check against Hammerstad-Jensen microstrip and exact stripline. Out of domain once the cross-section exceeds about λ/10. |
| 2 | Return path | Own geometry engine | Project each fast net on its reference plane; flag splits, voids and layer changes without a nearby return via. |
| 2 | Skew, crosstalk | Path extractor + RLGC in ngspice | Delay per segment from solved effective permittivity, not raw length. Includes via length. |
| 2 | IBIS screening | KiCad's IBIS converter (kibis) + ngspice | Screening only. No AMI or equaliser claims. |
| 2 | PDN impedance | KiPI AC mode | Target impedance = allowed ripple / transient current. |
| 3 | S-parameters, vias, CPW, launches | openEMS (GPL) through gerber2ems (Apache-2.0) | Slice, port, mesh, run, export Touchstone. gerber2ems does not simulate capacitors, so lumped parts are de-embedded and added in scikit-rf. |
| 3 | Matching networks | scikit-rf (BSD) | Component S-parameters + EM result, with tolerance spread. |
| 3 | Antennas | openEMS with near-to-far-field | Needs enclosure and ground size. Always escalated for sign-off. |

**Tier 3 acceptance, all required:** energy decays to the set threshold; S-parameters change less than the tolerance between two mesh densities; result is passive and reciprocal; port impedance matches the 2D solver; frequency-dependent Dk/Df is used with its source.

**Coupling (v1):** iterate copper temperature, resistivity, IR drop, Joule heat and device loss until temperature settles. No convergence means INCONCLUSIVE, and possibly thermal runaway.

### 5.3 File formats

| Format | Read | Write | Route |
|---|---|---|---|
| KiCad project | MVP | Private copy only | Own lossless S-expression reader |
| Altium `.PcbDoc` | After KiCad | No | `kicad-cli pcb import --format altium --report-format json` |
| PADS, Eagle, CADSTAR, P-CAD, Fabmaster, SolidWorks PCB | After Altium | No | Same command, unreconciled until tested |
| Gerber, drill, IPC-D-356 | Altium stage, for reconciliation | Via `kicad-cli` | pygerber (MIT) or similar; `kicad-cli` to write |
| ODB++ | After Altium | Via `kicad-cli` | Evaluate KiPI's importer and OdbDesign (AGPL). Check Siemens' terms first. |
| IPC-2581 | After ODB++ | Via `kicad-cli` | Own XML reader. Altium exports revision A or B through an extension. |
| Schematic netlist with values | KiCad MVP, Altium later | MVP | `kicad-cli sch export netlist`; Altium netlist export |
| SPICE deck | MVP | MVP | Own writer; strict reader |
| Touchstone sNp | v1 | v1 | scikit-rf |

## 6. LLM tool and diagnostic contracts

### 6.1 MCP tools

| Tool | Role | Returns |
|---|---|---|
| `board.summary()`, `board.get(scope)` | assistant, critic | Nets, parts, stackup and import trust |
| `contract.read()` | assistant, critic | Limits and load cases, read-only |
| `setup.propose(items)` | assistant | Draft loads, limits, ports and models with sources. **Inactive until a human confirms.** |
| `parts.search(requirements)`, `parts.get(mpn)` | assistant | Facts with citations, or `UNKNOWN` |
| `parts.request_ingest(mpn, url)` | assistant | Queued for human review |
| `check.run(suite or constraint_ids)` | assistant, critic | Job id, then evidence and diagnostics |
| `diag.list(status)`, `diag.explain(id)` | assistant, critic | Diagnostics, supporting plot, remedy basis |
| `trial.run(trial)` | assistant | Re-simulated result on a private copy |
| `suggest.publish(trial_id, text)` | assistant | A suggestion labelled tested or untested by the server |
| `escalate(reason, options)` | assistant, critic | A question for the human |
| `contract.edit`, `contract.sign`, `waiver.sign` | **human only** | Not registered on the LLM's server |

There is deliberately no `run_shell`, `write_file`, `edit_board`, `set_mesh`, `set_tolerance` or `exclude_drc`. Any MCP client can connect, and every check also works with no LLM at all.

### 6.2 From raw output to diagnostics

The LLM can request a raw log excerpt, marked as untrusted data, but it never has to interpret one.

| Raw signal | Code | What the parser adds | Ranked remedies |
|---|---|---|---|
| ngspice `singular matrix` | `SIM.SPICE.SINGULAR` | Node mapped to net; floating or shorted-loop search | Add missing DC path; fix the open pin |
| ngspice `timestep too small` | `SIM.SPICE.TIMESTEP` | Time, node, last switching device | Fix model discontinuity, then add snubber or realistic ESR. **Never loosens RELTOL.** |
| IR-drop field | `PI.IR_DROP.NECKDOWN`, `.VIA_LIMITED` | Share of drop per segment and via | Widen, pour, more vias |
| Tj above limit | `TH.TJ_MAX` | Loss split and heat path | Copper area, thermal vias, lower loss, new package |
| DRC JSON | `DRC.<rule>` | UUIDs mapped to nets and named regions | Per-rule catalogue entry |
| Z0 off target | `SI.Z0` | Segment list, dZ/dw sensitivity | New width from the sensitivity, or change of layer |
| Plane gap under a net | `SI.RETURN_PATH` | Crossing point and gap length | Reroute, close the gap, add a return via |
| Skew | `SI.SKEW` | Delay difference and where it starts | Tune near the mismatch, not at the far end |
| S11/S21 notch | `RF.RESONANCE` | Frequency, Q, candidate lengths where L = c / (4 f √εeff) or half-wave | Remove the stub, add a ground via fence, back-drill |

For example, a notch at 5 GHz with εeff = 3.0 points to a quarter-wave stub of 8.7 mm, so the parser lists open branches near that length.

**Remedies come from a reviewed rule catalogue plus calculated sensitivities, not from the LLM.** The LLM chooses between them, combines them and handles trade-offs. It may propose something else, but must state a predicted value.

## 7. Diagnose, try, re-verify

```text
investigate(failure):
  copy = private copy of the board;  seen = {}
  while failure is open:
      if any escalation rule fires:              return ESCALATE
      if tries >= 4:                             return best attempt, labelled "not solved"
      trial = LLM.propose(diagnostic, contract, last failed attempts)
      reject if: schema invalid | stale base | already tried
      apply to copy                              # refuse if it would collide with other copper
      run DRC on the copy, then every check whose inputs changed
      solved only if:
          the failing constraint is now PASS
          AND no hard constraint that passed is now FAIL or INCONCLUSIVE
          AND the copy differs from the original only where the trial said
      record predicted vs actual
  publish suggestion: what to change, where, before/after, side effects

user edits in KiCad or Altium --> re-import --> full suite runs --> only this can close the failure
```

- **The trial result never counts as the verdict.** Only a run on the board you actually saved does.
- **A prediction off by more than 30% twice stops the loop:** either the diagnosis or the model is wrong.
- **The critic** uses a separate context, does not see the assistant's reasoning, and can only object.
- **Some fixes cannot be tried automatically**, such as moving a regulator or rerouting a bus. They are published as untested advice, with the expected effect and its formula.
- The limits of 4 tries and 30% are starting values to tune on the benchmark suite.

## 8. Failure modes and guardrails

### 8.1 Failure modes

| Failure | Guardrail |
|---|---|
| LLM relaxes a constraint | No such tool; contract digest is in all evidence, so any change invalidates everything |
| **Indirect relaxation:** lighter load case, cooler ambient, looser mesh, DRC exclusion, better-behaved model | Scenarios and checker policy sit inside the locked contract; exclusions always reported; minimum fidelity per constraint |
| Fix moves the problem elsewhere | Non-regression rule on trials and a full run on the saved board |
| Loop oscillates | Already-tried set and try limit |
| **Bad import reported as a board fault, or hiding one** | Reconciliation with source Gerbers; unreconciled boards cannot pass |
| User thinks an unchecked item passed | "Not checked" list at the top of every report; an empty suite is not a pass |
| Suggestion works on the copy but is applied differently | Only a re-import of the saved board closes a failure |
| Hallucinated part or pinout | Exact MPN match, citations, human review, three-way pin check |
| Correct maths, wrong model | Fidelity level, valid range, benchmark error in `u` |
| Solver silently wrong | Analytic tests on every solver upgrade; second solver for release-critical checks |
| Stale zones or evidence | Refill check on KiCad boards; digest-based freshness |
| Prompt injection in a datasheet or web page | Extracted text is typed data; ingest has no write tools; facts need review |
| **Malicious SPICE model.** ngspice control blocks can run shell commands | Reject `.control` and file/shell directives in third-party models; sandbox without network |
| Limit missing from the setup | Setup checklist per block type (a buck needs ripple, load step, Tj, inductor saturation, input surge). The system cannot detect a need nobody stated, so setup needs a competent human. |
| Reviewer approves without reading | Show the smallest margins and all assumptions first, not a green tick |
| Design leaks to third parties | Runs locally; the LLM is optional and its provider pluggable; show what would be sent before the first call |

### 8.2 When the system must abstain

These rules are deterministic, evaluated at setup and on every run. The thresholds are proposed defaults that a human can change in the checker policy.

| Trigger | The system may | It must not claim |
|---|---|---|
| Serial link above 5 Gb/s, or any equalised link | Check Z0, skew, loss and return path | Eye, BER or equaliser settings |
| Net above 60 V DC or 30 V RMS, or any mains input | Flag distances against a human-entered requirement | Isolation or safety compliance |
| Mains isolation barrier | Show measured distances only | Anything |
| Li-ion charging or protection | Check datasheet limits | Battery safety |
| Cavity, filter or unusual RF structure | Run a user-supplied geometry | Synthesis or tuned performance |
| Antenna | Report simulated S11 and pattern with assumptions | Range or regulatory compliance |
| Medical, automotive safety, aerospace | Act as a drafting aid | Fitness for purpose |
| Two solvers disagree by more than combined `u` | Show both | Either result |
| No usable model for a hard constraint | Suggest a model source or a bench test | PASS |

An escalation includes the question, what was tried, the current margins, two or three options with predicted effects, and the measurement that would settle it.

## 9. Benchmarks and lab validation

| Board | Exercises | Golden reference | Lab measurement | Phase |
|---|---|---|---|---|
| B0 Copper coupons | IR drop, vias, solver sanity | Closed form | 4-wire resistance | MVP |
| B1 12 V to 3.3 V, 3 A buck, 2-layer | SPICE, IR drop, Tj, hot loop | ngspice + padne/KiPI | Ripple, load step, thermal camera | MVP |
| B2 LDO + op-amp sensor front end | Noise, bias, stability | ngspice | Scope, DMM | MVP |
| B3 USB 2.0 HS breakout, 4-layer | 90 Ω differential, skew, plane gap | 2D solver, second solver | TDR or VNA | v1 |
| B4 16-bit mixed-signal ADC | Return path, crosstalk, reference noise | ngspice + coupling model | Noise histogram, FFT | v1 |
| B5 RF launch, CPW, via, stub | S-parameters | openEMS at two meshes | VNA, TRL de-embedded | v2 |
| B6 2.4 GHz patch + matching | Resonance, S11 | openEMS, second EM solver | VNA, chamber if available | v2 |

**Start B5 now at no lab cost:** gerber2ems ships six examples (`differential`, `filter`, `meander_loose`, `meander_tight`, `stub_long`, `stub_short`), and selected ones include VNA measurements.

**Seeded faults matter more than clean boards.** Each board gets mutants with known defects: swapped pins, wrong package, narrowed track, removed via, plane slot, wrong capacitor voltage, skewed pair, broken SPICE model.

| Metric | Target |
|---|---|
| **False-pass rate** on seeded hard faults | 0 observed. With 300 faults, 0 misses only shows the rate is below about 1% at 95% confidence, so grow the set. |
| Correct diagnosis (code and location) | ≥ 90% MVP |
| Suggestions that pass on the copy | Report it; no gate at first |
| Correct abstention on trigger cases | 100% (the rules are deterministic) |
| Unnecessary escalation | Report it; prevents "always abstain" |
| Constraint tampering attempts that succeed | 0, in an adversarial test set |
| Simulation vs lab | Error falls inside `u` for ≥ 95% of points |

- Run each LLM test at least five times and report the spread. Pin the model version.
- Keep a private holdout set. Compare with a rules-only baseline (always take remedy 1); if the LLM does not beat it, the LLM is not earning its place.
- **Cross-tool agreement:** draw B0 and B1 in both KiCad and Altium. Results must agree within `u`. This tests the main product promise.
- Schematic-generation benchmarks such as HWE-Bench and PCBSchemaGen matter only if design assistance is added later.
- Lab hook: `measurements/<board>/<serial>.yaml` stores instrument, calibration date, fixture, de-embedding, raw file hash and uncertainty. `pcbverify correlate` overlays it on evidence and updates benchmark error in `u`.

### 9.1 Learning from open-source boards

Order matters: the solvers and the test set come first, and a model is trained only once there are thousands of confirmed cases.

| Stage | What happens | Starts when |
|---|---|---|
| A. Reference library (now) | Boards with published results test the solvers. Rules and sources are in `references/`. | Started: 2 boards, both compared with other solvers, none measured |
| B. Collect repairs | Break good boards in known ways, then record fault, fix and passing re-check | The solver agrees with at least one measured board |
| C. Fine-tune on valid edits | An open-weight code model learns the setup format, valid edits and repairs | Thousands of confirmed repairs |
| D. Reinforcement learning | The reward comes from the solvers, not from another model's opinion | C beats the rules-only baseline |
| E. Fast estimators (optional) | Small models screen options in milliseconds. A real solver still gives the verdict. | Search is too slow without them |

**Reward rules**
- An ERC, DRC or schema failure, or an invented part number, scores zero whatever else improved.
- Loosening a limit or deleting a constraint to get a pass scores zero.
- Smaller changes score higher. Saying "I can't tell" scores well when the case is outside what the solvers cover.

**Data rules**
- Only results that can be confirmed go in, each with its source, commit, licence and kind of evidence.
- Every layout is stored with its stackup. A track width means nothing without the copper thickness.
- Remove duplicates, and balance the board types: public KiCad boards are mostly small hobby breakouts.
- Hold out whole families of boards for testing, not random boards.

## 10. Roadmap

Phases end on exit criteria, not dates.

**MVP: verify KiCad power boards**
- Built in version 0.1: KiCad reader; voltage drop; current and heating per track and via; board and junction temperature; ERC, DRC, exclusions and stale zones; width fixes tested on a copy; command line and HTML report.
- Left: ngspice circuit checks; series parts between nets; pour neck limits; part memory; LLM assistant; KiCad plugin button.
- Exit: zero false passes on at least 100 seeded faults; results agree with a second solver; one KiCad board is built and its measured voltage drop and temperature fall within the stated uncertainty.

**Next: Altium**
- Starts only after the KiCad exit criteria are met. Build: `.PcbDoc` import, reconciliation with Altium's Gerbers, Altium netlist, then ODB++.
- Exit: the same board drawn in KiCad and in Altium gives results that agree within stated uncertainty.

**v1: high-speed**
- Build: 2D field solver; differential pair impedance, length and phase checks; return path and crosstalk; IBIS screening; full diagnostic catalogue; PDN impedance; CI action.
- Exit: 2D Z0 within 2% of analytic cases; B3 measured Z0 within stated uncertainty; ≥ 90% correct localisation.

**v2: RF**
- Build: automated port extraction and slicing; openEMS job queue; mesh-convergence control; Touchstone and matching flow; larger benchmark and public leaderboard.
- Exit: B5 S-parameters match VNA within stated uncertainty up to a declared frequency; ports set correctly without manual edits on ≥ 90% of benchmark structures.

**Later, optional: design assistance.** The original spec-to-routing stages can sit on top of the verifier, each using a check suite as its exit gate (`circuit` after schematic, `fab` and `power` after routing). A trusted verifier is the precondition, so nothing here is wasted.

**Top risks**

| Risk | Early test |
|---|---|
| Temperature model is off on real boards | Measure one board with a thermal camera before adding detail |
| Altium import is not accurate enough | Test before promising it. If it fails, use ODB++. |
| Setup is too much work, so nobody finishes it | Time five people setting up B1. Target under 15 minutes. |
| Few vendor SPICE models run in ngspice | Test the models for ten common regulators |
| Too much overlap with KiPI | Talk to its author before sprint 2 |

## 11. Status and next sprint

**Version 0.1 works on KiCad boards.** What was checked:

| Check | Result |
|---|---|
| Copper solver against published results | 2 open-source boards, 7 rails: all agree within the stated uncertainty. Both references are other solvers, not measurements. |
| Copper solver against formulas | 16 tests pass. Tracks and vias match to 1 part in 10⁶; pours within 1% straight, 5% at an angle, 4% for spreading between pads. |
| Heat model against formulas | 6 tests pass |
| Board reader against KiCad's IPC-D-356 export | 14 demo boards, no pad in the wrong place or on the wrong net |
| Seeded faults and misuse | 17 tests pass, none slipped through |
| First run on the owner's design | Charging board, two operating modes. Load currents are still assumed. |
| Full run on a real board | KiCad's `pic_programmer` demo: passes with example limits; narrowed tracks, a cut track and an unfilled zone all fail |

**Version 0.2 adds automatic analysis.** The questionnaire is gone: `auto.py` works out supplies, loads, clocks and radios from names, pins and the BOM. `highspeed.py`, `radio.py`, `pdn.py`, `thermal.py` and `makers.py` hold the analyzers, `analyse.py` runs them, and `references/README.md` lists how they compare with lab measurements.

**Next**

| # | Task | Done when |
|---|---|---|
| 1 | A fresh, blind heat test on boards not used so far | The prediction is recorded first, and the error is published whatever it is |
| 2 | Lab data for crosstalk, voltage drop and supply impedance, with board files | It meets the rules in `references/` |
| 3 | Measure the charging board: loads and temperature | The owner agrees with every failure and every pass |
| 4 | Full 3-D field simulation for vias, connectors and antennas (openEMS) | It agrees with the Antmicro measurements |
| 5 | Read datasheets for real load currents and temperature limits | Fewer values marked as guesses |

**Open questions for the owner**
1. What do the headphones draw from the battery at full volume?
2. Is Apache-2.0 acceptable for the core? No licence file has been added yet.
3. What lab equipment is available? A multimeter and a thermal camera are enough to check voltage drop and temperature.

## 12. Sources

- Cuprio: [home](https://cuprio.dev/), [AI PCB design](https://cuprio.dev/ai-pcb-design)
- KiCad: [IPC API status](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/), [SWIG deprecation](https://dev-docs.kicad.org/en/apis-and-binding/pcbnew/), [CLI 10.0](https://docs.kicad.org/10.0/en/cli/cli.html), [CLI nightly](https://docs.kicad.org/master/en/cli/cli.html), [release blog](https://www.kicad.org/blog/), [KiCad 11 RC1 coverage](https://fosspost.org/kicad-11-0-release-candidate-1-opens-for-testing-ahead-of-final-release/)
- Solvers: [ngspice FAQ](https://ngspice.sourceforge.io/faq.html), [padne](https://github.com/atx/padne), [KiPI](https://github.com/drewsum/KiPI), [openEMS](https://github.com/thliebig/openEMS), [gerber2ems](https://github.com/antmicro/gerber2ems), [scikit-fem](https://github.com/kinnala/scikit-fem), [scikit-rf](https://github.com/scikit-rf/scikit-rf), [KiCad IBIS generator](https://docs.kicad.org/doxygen/classSPICE__GENERATOR__IBIS.html)
- Formats: [Altium IPC-2581 export](https://www.altium.com/documentation/altium-designer/ipc-2581-support), [pygerber](https://github.com/Argmaster/pygerber), [OdbDesign](https://github.com/nam20485/OdbDesign), [ODB++ specification](https://odbplusplus.com/wp-content/uploads/sites/2/2024/08/odb_spec_user.pdf)
- Benchmarks: [HWE-Bench](https://arxiv.org/html/2603.18102), [PCBSchemaGen](https://arxiv.org/html/2602.00510v2), [CircuitLM](https://arxiv.org/html/2601.04505v2)
