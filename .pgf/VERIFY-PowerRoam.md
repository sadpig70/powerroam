# VERIFY — PowerRoam

> 3-perspective cross-verification of the PowerRoam MVP against `DESIGN-PowerRoam.md`.
> Verdict: **passed**. Date: 2026-06-07.

## 1. Acceptance Criteria

From the DESIGN project-level criteria:

| Criterion | Result |
|---|---|
| `sample` / `dispatch` / `report` smoke chain succeeds | pass — all three exit 0 on the sample scenario |
| `unittest discover -s tests` passes | pass — 33 tests, `OK` |
| batch with no node reachable within any latency budget → `blocked` + nonzero exit | pass — `test_blocked_when_nothing_reachable`, CLI `test_dispatch_blocked_exits_one` (rc=1) |
| dispatch beats baseline net of movement cost → `viable` | pass — `test_viable_when_dispatched_and_saving_positive`, sample renders `VIABLE` |
| reachable job below margin floor → `conditional` → `marginal` | pass — `test_thin_margin_is_conditional`, `test_marginal_when_only_conditional` |
| LEO excluded unless `allow_leo`; enabling admits them | pass — `test_leo_excluded_by_default`, `test_leo_admitted_when_allowed`, `test_only_leo_reachable_blocks_when_gated` |
| each job → cheapest-power reachable node; capacity respected and decremented in input order | pass — `test_picks_cheapest_power_net_of_move_cost`, `test_capacity_decremented_in_order` |
| report has posture + per-job node/outcome/saving/margin + envelope total + named evidence + disclaimer | pass — verified in `examples/powerroam_report.md` |
| unknown field / negative magnitude / non-positive latency budget / out-of-range threshold → blocking issue, no stack trace | pass — `negative_power_price`, `nonpositive_latency_budget`, `min_arbitrage_margin_range` return blocking, no traceback |

From the `dispatch()` PPR acceptance_criteria:

| Criterion | Result |
|---|---|
| candidate = not-gated-LEO AND latency ≤ min(budget, max_latency) AND capacity ≥ demand | pass — latency/leo/capacity gate tests |
| no candidate → blocked with leo_disabled / latency_exceeded / no_capacity / no_reachable_node | pass — `test_all_outside_budget_blocked`, `test_only_leo_reachable_blocks_when_gated`, `test_capacity_decremented_in_order` |
| choose lowest total cost = units × (power_price + move_cost), tie-broken by node_id | pass — `test_picks_cheapest_power_net_of_move_cost`, `test_tie_broken_by_node_id` |
| net_saving = baseline − cost; margin = net_saving / baseline; margin < floor → conditional (capacity not consumed) | pass — `test_net_saving_and_margin`, `test_conditional_does_not_consume_capacity` |
| verdict: any realizable + net saving > 0 → viable; else any realizable/conditional → marginal; else blocked | pass — posture tests |
| every job emits exactly one finding in evidence | pass — `test_one_finding_per_job_in_evidence` |
| unknown/negative/out-of-range input is a blocking issue, not a crash | pass |

## 2. Code Quality

- Deterministic core: no `AI_` call at run time; the latency/leo/capacity gates are exact
  rule logic, node selection is lowest-cost with a `node_id` tie-break, the envelope is
  exact arithmetic (PG rule honored). Every dispatch plan is reproducible.
- **The SPEC's feasibility discipline is carried by code, not prose**: the `allow_leo`
  gate defaults off (R1) and is visible in the sample (`big-batch` shows `+leo_excluded`);
  the latency-budget gate restricts the market to latency-tolerant jobs (R2); the
  economic-envelope margin floor turns a thin arbitrage into `conditional` (R4,
  `thin-job` in the sample).
- Conditional jobs do not consume capacity, so a non-paying relocation never starves a
  later paying one (`test_conditional_does_not_consume_capacity`).
- Jobs are processed in input order with a mutable per-node capacity ledger; selection
  ties break on `node_id` so results are stable across runs.
- Negative arbitrage (cost above baseline) is correctly `conditional`, never dispatched
  at a loss (`test_negative_arbitrage_is_conditional`).
- Frozen dataclasses, typed `from_dict`, mirrors the sibling MVP package idiom.
- The registry never raises on bad domain data; only I/O errors surface as exit 2.

## 3. Architecture

DESIGN Gantree ↔ implementation:

| DESIGN node | Implementation |
|---|---|
| Models | `models.py` (Node, Job, SwarmPolicy, JobFinding, SwarmPosture) |
| Registry | `registry.py` (validate / has_errors) |
| Swarm (PowerPriceOracle / LatencyBudgetScheduler / Dispatcher / EconomicEnvelope / Aggregate / Evidence) | `swarm.py::dispatch`, `dispatch_job`, `_aggregate` |
| Report | `swarm.py::render_markdown` |
| Cli | `cli.py` (sample/dispatch/report) |
| Packaging | `pyproject.toml`, `.github/workflows/ci.yml`, `LICENSE`, `.gitignore` |

Structure matches the design; `L1_DirectionReversal` shows up as compute moving to the
node (not power to compute), `L17_ConstraintSubstitute` as the latency-budget gate
replacing grid-lead-time, and the economic envelope is the explicit feasibility verdict.

## Verification Commands

```powershell
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m powerroam sample --output examples/scenario_sample.json
PYTHONPATH=src python -m powerroam dispatch --input examples/scenario_sample.json
PYTHONPATH=src python -m powerroam report --input examples/scenario_sample.json --output examples/powerroam_report.md
```
