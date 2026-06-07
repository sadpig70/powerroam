# PowerRoam Project Report

## Summary

PowerRoam was created from one IdeaFirst idea (per `_workspace/SPEC-ComputeFollowsPower.md`):
`IDEA-001 Compute Follows Power: Orbital Load-Roaming Swarm` (standalone, CIX rank 1 /
8.54, pool-best surprise 9.0), reached via the `L1_DirectionReversal → L9_ScaleShift →
L17_ConstraintSubstitute` lens stack from the `L9_Counterfactual` insight INS-L9-004.

It is a local CLI MVP that simulates compute-chases-power dispatch on the ground. It
consumes a JSON scenario (a swarm policy, a node fleet with per-node power prices /
capacity / latency / move cost, and a batch of latency-tolerant jobs), dispatches each
job to the cheapest-power node reachable inside its latency budget, computes the power
arbitrage net of movement cost, aggregates to a verdict (`viable` / `marginal` /
`blocked`), and emits an auditor-readable Markdown dispatch + economic-envelope report.

## Why Feasibility-First (Not the Full Orbital Swarm)

IDEA-001 is the pool's most adventurous idea: pool-best surprise (9.0) but lowest
coherence (6.0). The SPEC is explicit that this is a research/feasibility track. So the
MVP is not the thousand-node LEO swarm; it is the smallest deterministic node that
answers the question everything else depends on: **on the ground, does relocating
compute to cheap power pay once movement and comms cost are paid?** That is the economic
envelope, and it is exactly what PowerRoam computes.

## The SPEC Risks, Carried by Code

- **R1 — LEO feasibility.** Ground-only by default. Nodes have an `is_leo` flag; the
  `allow_leo` policy gate defaults false, excluding LEO from dispatch until proven. The
  sample's `big-batch` job shows `+leo_excluded` — a LEO node was latency-viable but
  gated off.
- **R2 — latency-budget acceptance.** Every job carries a `latency_budget_ms`; the
  scheduler admits a node only if reachable within it (the `L17` constraint
  substitution). The market is restricted to latency-tolerant work by construction.
- **R4 — power-arbitrage margin.** The verdict is the economic envelope: a reachable job
  whose saving doesn't clear `min_arbitrage_margin` after movement cost is `conditional`
  (the sample's `thin-job`), never silently dispatched.
- **R3 — swarm-scale orchestration** is deferred; `capacity_units` is the light
  stand-in so the dispatcher already respects finite supply and decrements it in order.

## Implemented

- Python package under `src/powerroam`.
- CLI commands: `sample`, `dispatch`, `report`.
- Typed domain models (Node, Job, SwarmPolicy, JobFinding, SwarmPosture).
- Deterministic registry validator and the dispatch engine (PowerPriceOracle /
  LatencyBudgetScheduler / Dispatcher / EconomicEnvelope / Aggregate); no run-time
  `AI_` calls.
- LEO gate, latency-budget gate, capacity ledger, cheapest-power selection with a
  `node_id` tie-break, and the economic-envelope margin floor.
- Verdict logic: `viable` / `marginal` / `blocked` (nothing reachable → blocked).
- Markdown report with per-job dispatch plan, an aggregate economic-envelope total, and
  an evidence trail.
- Example scenario and report under `examples/`.
- Unit tests under `tests/` (33 tests).
- PGF artifacts under `.pgf/` (DESIGN, status, VERIFY).

## Verification

`passed` — see `.pgf/VERIFY-PowerRoam.md`.

- `python -m unittest discover -s tests -v` → 33 tests, OK
- `python -m powerroam sample --output examples/scenario_sample.json`
- `python -m powerroam dispatch --input examples/scenario_sample.json` (rc 0)
- `python -m powerroam report --input examples/scenario_sample.json --output examples/powerroam_report.md`
- blocked scenario → rc 1

Cheapest-power selection, the latency / LEO / capacity gates, the economic-envelope
margin floor, verdict aggregation, and blocking-input cases were all checked.

## GitHub Preparation

- Repository target: `https://github.com/sadpig70/powerroam`
- README top image at `assets/powerroam_infographic.svg`.
- GitHub Actions CI at `.github/workflows/ci.yml` (matrix 3.10–3.12).
- MIT `LICENSE` and aligned package metadata.

## MVP Scope Boundary

PowerRoam produces a ground-PoC dispatch plan and economic-envelope verdict under a
declared policy, not a production scheduler, an SLA commitment, or an orbital-deployment
plan. It simulates and flags; it does not run jobs.

## Next Milestone

- Derive the economic envelope as a curve (sweep move-cost / baseline-price to find
  where relocation stops paying).
- Add per-job origin and a node×origin latency matrix (today latency is node-intrinsic).
- Add a LEO feasibility module (launch / thermal / comms cost) behind `allow_leo`.
- Connect to the WasteStack ecosystem: a roaming node as a tenant of an energized site.
- Add audit export formats (CSV / signed JSON) and a scenario diff mode.
