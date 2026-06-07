# DESIGN — PowerRoam (ComputeFollowsPower, ground PoC)

> Source idea: `IDEA-001` — Compute Follows Power: Orbital Load-Roaming Swarm (standalone, CIX rank 1 / 8.54, pool-best surprise 9.0).
> Origin layer: `L9_Counterfactual`. Lens stack: `L1_DirectionReversal → L9_ScaleShift → L17_ConstraintSubstitute`.
> Round chain: `SDX v1.0-union -> TCX-20260606-001 -> IDX-20260607-001 -> CIX-20260607-001`.
> Built: 2026-06-07. Owner: 정욱님. Unit spec: `_workspace/SPEC-ComputeFollowsPower.md`.

## 0. The Reversal and the Feasibility-First Beachhead

ComputeFollowsPower reverses the premise that power must be built out to reach
grid-anchored compute. Instead, **mobile compute roams to wherever power is cheapest**,
and the binding constraint is swapped from *grid-lead-time* to a *communication-latency
budget* (`L17`). The full idea scales (`L9`) to a swarm of thousands of roaming nodes
including LEO units.

This is the pool's **most adventurous** idea: pool-best surprise (9.0) but
**lowest coherence (6.0)**. The SPEC is explicit (§6): this is a **research /
feasibility track**, so the MVP is *not* the full orbital swarm. It is the smallest
deterministic node that answers the one question on which everything else depends:

**On the ground, given real per-node power prices and a batch of latency-tolerant jobs,
can compute-chases-power dispatch actually beat a fixed grid-anchored site once the
movement/comms cost is paid?** — i.e. does the *economic envelope* (R4) hold?

PowerRoam is that node: a deterministic ground-PoC dispatcher + economic-envelope
appraiser. It dispatches each job to the cheapest-power node reachable inside its
latency budget, computes the power arbitrage net of movement cost, and aggregates to a
verdict on whether relocation pays.

Scope discipline (mirrors the siblings and the SPEC): PowerRoam produces a
**ground-PoC dispatch plan and economic-envelope verdict under a declared policy, not a
production scheduler, an SLA commitment, or an orbital-deployment plan**. It simulates
and flags; it does not run jobs.

## 0.1 The SPEC Risks, Forced into Code

- **R1 — LEO physical/economic feasibility.** The MVP is ground-only. Nodes carry an
  `is_leo` flag, and the policy gate `allow_leo` defaults **False**, so LEO nodes are
  excluded from dispatch until feasibility is proven. The scope discipline is in code,
  not just prose.
- **R2 — latency-budget acceptance.** The market is restricted to batch / latency-
  tolerant jobs by construction: every job carries a `latency_budget_ms`, and the
  `LatencyBudgetScheduler` admits a node only if it is reachable within that budget
  (the `L17` constraint substitution, made literal).
- **R4 — power-arbitrage margin uncertainty.** The verdict is the economic envelope:
  a reachable job whose power saving does not clear `min_arbitrage_margin` after
  movement/comms cost is `conditional` (envelope fails), never silently dispatched.
- SwarmFabric scale (thousands of nodes, R3) is deferred; node `capacity_units` is the
  light stand-in so the dispatcher already respects finite supply.

## 1. Gantree

```text
PowerRoam // compute-chases-power ground-PoC dispatch + economic-envelope CLI (in-progress) @v:0.1
    Models // typed domain objects (designing)
        Node // power node: price, capacity, latency, move cost, leo flag (designing)
        Job // batch job: compute units, latency budget, baseline price (designing)
        SwarmPolicy // margin floor + latency cap + leo gate + capacity (designing)
        JobFinding // per-job dispatch outcome + node + saving (designing)
        SwarmPosture // aggregate verdict + envelope totals (designing)
    Registry // node/job/policy spec validation (designing) @dep:Models
        # input: policy: SwarmPolicy, nodes: list[Node], jobs: list[Job]
        # process: non-negative magnitudes, positive budgets, unique ids, policy ranges
        # output: list[ValidationIssue]
    Swarm // the dispatch engine (designing) @dep:Models,Registry
        PowerPriceOracle // per-node price/availability (input layer) (designing)
        LatencyBudgetScheduler // candidate nodes within latency budget (L17 gate) (designing)
        Dispatcher // pick cheapest-power reachable node; capacity decrement (designing)
        EconomicEnvelope // arbitrage vs move cost; margin gate (R4) (designing)
        Aggregate // per-job outcomes -> swarm posture (designing)
        Evidence // per-job decision trail (designing)
    Report // markdown dispatch report (designing) @dep:Swarm
    Cli // sample / dispatch / report subcommands (designing) @dep:Swarm,Report
    Packaging // pyproject + CI + docs (designing) @dep:Cli
    Verify // tests + cross-verification (needs-verify) @dep:Cli,Packaging
```

## 2. PPR — Core Logic

```python
Outcome = Literal["realizable", "conditional", "blocked"]
Verdict = Literal["viable", "marginal", "blocked"]

@dataclass(frozen=True)
class Node:
    node_id: str
    name: str
    power_price: float          # $ per compute-unit (energy cost at this node)
    capacity_units: float       # compute-units available
    latency_ms: float           # network latency to reach this node
    move_cost_per_unit: float   # $ per compute-unit to relocate compute/data here
    is_leo: bool                # LEO node — excluded unless policy.allow_leo (R1)

@dataclass(frozen=True)
class Job:
    job_id: str
    name: str
    compute_units: float        # demand
    latency_budget_ms: float    # max tolerable latency (the L17 constraint)
    baseline_price: float       # $ per compute-unit at the fixed grid-anchored alternative

@dataclass(frozen=True)
class SwarmPolicy:
    min_arbitrage_margin: float = 0.1   # net saving must be >= this fraction of baseline to dispatch (R4)
    max_latency_ms: float = 1000.0      # global latency cap
    allow_leo: bool = False             # ground PoC: LEO excluded by default (R1)
    enforce_capacity: bool = True

def dispatch(policy: SwarmPolicy, nodes: list[Node], jobs: list[Job]) -> SwarmResult:
    """Dispatch each job to the cheapest-power reachable node. Deterministic; no AI_ call."""
    # acceptance_criteria:
    #   per job, candidate nodes = nodes where:
    #     - not (is_leo and not allow_leo)                        (R1 leo gate)
    #     - latency_ms <= min(latency_budget_ms, max_latency_ms)  (R2 / L17 gate)
    #     - capacity_units >= compute_units (if enforce_capacity)
    #   if no candidate -> 'blocked' (reasons: leo_disabled / latency_exceeded / no_capacity / no_reachable_node)
    #   else choose candidate with lowest total cost = compute_units * (power_price + move_cost_per_unit),
    #        tie-broken by node_id for determinism
    #     baseline_cost = compute_units * baseline_price
    #     net_saving    = baseline_cost - total_cost
    #     margin        = net_saving / baseline_cost (0 if baseline_cost == 0)
    #     if margin < min_arbitrage_margin -> 'conditional' (margin_too_thin), capacity NOT consumed
    #     else -> 'realizable', dispatched, capacity consumed (jobs processed in input order)
    #   posture verdict:
    #     - any realizable AND total_net_saving > 0   -> 'viable'   (envelope holds)
    #     - else any realizable or conditional         -> 'marginal' (reachable but envelope fails)
    #     - else                                       -> 'blocked' (exit 1)
    #   - every job emits exactly one finding in evidence
    #   - unknown/negative/out-of-range input is a blocking issue, not a crash
```

Determinism rule (PG): the latency/leo/capacity gates are exact rule logic, node
selection is lowest-cost with an id tie-break, and the envelope is exact arithmetic —
**real code, never `AI_`**. Every dispatch plan is reproducible and auditable.

## 3. CLI Surface (mirrors the sibling MVPs)

```text
powerroam sample   --output <json>               # write a sample node fleet + job batch + policy
powerroam dispatch --input <json>                # dispatch jobs, print posture + per-job plan (JSON); exit 1 if blocked
powerroam report   --input <json> --output <md>  # write markdown dispatch + envelope report
```

## 4. Acceptance Criteria (project level)

- `python -m powerroam sample|dispatch|report` smoke chain succeeds.
- `python -m unittest discover -s tests` passes on 3.10–3.12.
- A batch with no node reachable within any latency budget yields verdict `blocked` and a nonzero exit.
- A batch where dispatch beats the baseline net of movement cost yields verdict `viable`.
- A reachable job whose arbitrage is below the margin floor is `conditional` (envelope fails) → `marginal`.
- LEO nodes are excluded unless `allow_leo` is set; enabling it admits them (gate proven by tests).
- Each job is dispatched to the cheapest-power reachable node; capacity is respected and decremented in input order.
- Report contains: posture + verdict, per-job assigned node / outcome / power saving / margin,
  an aggregate economic-envelope total, and a named evidence trail with an explicit
  "ground-PoC dispatch plan, not a production scheduler / SLA / orbital plan" disclaimer.
- Unknown field / negative magnitude / non-positive latency budget / out-of-range threshold is a blocking issue, never a stack trace.
