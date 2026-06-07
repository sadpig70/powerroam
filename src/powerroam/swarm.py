"""PowerRoam compute-chases-power dispatch engine.

The ground PoC of ComputeFollowsPower made literal: for each batch job, the
LatencyBudgetScheduler narrows the fleet to nodes reachable inside the job's latency
budget (the `L17` constraint substitution), the Dispatcher picks the cheapest-power
reachable node, and the EconomicEnvelope decides whether the power arbitrage beats the
movement/comms cost. The aggregate verdict answers the research-track question: on the
ground, does relocating compute to cheap power actually pay?

Everything here is exact rule logic and exact arithmetic. No value is judged at run
time, and every job is recorded in `evidence`.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import (
    EvidenceItem,
    Job,
    JobFinding,
    Node,
    SwarmPolicy,
    SwarmPosture,
    ValidationIssue,
)
from .registry import has_errors, validate

DISCLAIMER = (
    "Ground-PoC dispatch plan only. PowerRoam simulates compute-chases-power dispatch "
    "under declared per-node prices and a latency-budget policy and judges the economic "
    "envelope; it is not a production scheduler, an SLA commitment, or an "
    "orbital-deployment plan, and it does not run jobs."
)

REALIZABLE = "realizable"
CONDITIONAL = "conditional"
BLOCKED = "blocked"

VIABLE = "viable"
MARGINAL = "marginal"
PORTFOLIO_BLOCKED = "blocked"


@dataclass(frozen=True)
class SwarmResult:
    posture: SwarmPosture
    findings: list[JobFinding]
    evidence: list[EvidenceItem]
    issues: list[ValidationIssue]

    def summary_dict(self) -> dict:
        return {
            "posture": self.posture.to_dict(),
            "findings": [f.to_dict() for f in self.findings],
            "evidence": [e.to_dict() for e in self.evidence],
            "disclaimer": DISCLAIMER,
        }


def _node_total_cost(node: Node, job: Job) -> float:
    """Power cost plus movement/comms cost to run this job at this node."""
    return job.compute_units * (node.power_price + node.move_cost_per_unit)


def dispatch_job(policy: SwarmPolicy, nodes: list[Node], job: Job, remaining: dict[str, float]) -> JobFinding:
    """Assign one job to the cheapest-power node reachable within its latency budget."""
    baseline_cost = job.compute_units * job.baseline_price
    latency_cap = min(job.latency_budget_ms, policy.max_latency_ms)

    candidates: list[Node] = []
    saw_leo_blocked = False
    saw_latency_blocked = False
    saw_capacity_blocked = False
    for n in nodes:
        if n.is_leo and not policy.allow_leo:
            saw_leo_blocked = True
            continue
        if n.latency_ms > latency_cap:
            saw_latency_blocked = True
            continue
        if policy.enforce_capacity and remaining.get(n.node_id, 0.0) < job.compute_units:
            saw_capacity_blocked = True
            continue
        candidates.append(n)

    if not candidates:
        reasons: list[str] = []
        if saw_leo_blocked:
            reasons.append("leo_disabled")
        if saw_latency_blocked:
            reasons.append("latency_exceeded")
        if saw_capacity_blocked:
            reasons.append("no_capacity")
        if not reasons:
            reasons.append("no_reachable_node")
        return JobFinding(job.job_id, None, BLOCKED, 0.0, baseline_cost, 0.0, 0.0, reasons)

    # Cheapest power net of movement cost; tie-broken by node_id for determinism.
    best = min(candidates, key=lambda n: (_node_total_cost(n, job), n.node_id))
    total_cost = _node_total_cost(best, job)
    net_saving = baseline_cost - total_cost
    margin = (net_saving / baseline_cost) if baseline_cost > 0 else 0.0

    if margin < policy.min_arbitrage_margin:
        # Reachable, but the power arbitrage does not clear the movement cost (R4).
        return JobFinding(job.job_id, best.node_id, CONDITIONAL, total_cost, baseline_cost,
                          net_saving, margin, ["margin_too_thin"])

    # Dispatched: commit capacity (jobs processed in input order for determinism).
    if policy.enforce_capacity:
        remaining[best.node_id] = remaining.get(best.node_id, 0.0) - job.compute_units
    return JobFinding(job.job_id, best.node_id, REALIZABLE, total_cost, baseline_cost,
                      net_saving, margin, [])


def dispatch(policy: SwarmPolicy, nodes: list[Node], jobs: list[Job]) -> SwarmResult:
    """Dispatch the whole batch and aggregate to a swarm posture."""
    issues = validate(policy, nodes, jobs)
    if has_errors(issues):
        posture = SwarmPosture(PORTFOLIO_BLOCKED, len(jobs), 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0)
        return SwarmResult(posture, [], [], issues)

    remaining = {n.node_id: n.capacity_units for n in nodes}
    findings: list[JobFinding] = []
    evidence: list[EvidenceItem] = []
    for job in jobs:
        # Record whether a LEO node was excluded for this job (for the posture count).
        leo_seen = any(n.is_leo and not policy.allow_leo and n.latency_ms <= min(job.latency_budget_ms, policy.max_latency_ms)
                       for n in nodes)
        f = dispatch_job(policy, nodes, job, remaining)
        findings.append(f)
        node_label = f.assigned_node if f.assigned_node else "(none)"
        evidence.append(
            EvidenceItem(
                job.job_id,
                f"{job.compute_units:g}u budget {job.latency_budget_ms:g}ms baseline {job.baseline_price:g}/u "
                f"-> {f.outcome} @ {node_label}; cost {f.total_cost:.4g} vs baseline {f.baseline_cost:.4g}; "
                f"saving {f.net_saving:.4g} (margin {f.arbitrage_margin:.3g})"
                + (f" [{', '.join(f.reasons)}]" if f.reasons else "")
                + ("  +leo_excluded" if leo_seen else ""),
                "declared node fleet + job batch + policy",
            )
        )

    posture = _aggregate(policy, nodes, jobs, findings)
    return SwarmResult(posture, findings, evidence, issues)


def _aggregate(policy: SwarmPolicy, nodes: list[Node], jobs: list[Job], findings: list[JobFinding]) -> SwarmPosture:
    dispatched = [f for f in findings if f.outcome == REALIZABLE]
    conditional = [f for f in findings if f.outcome == CONDITIONAL]
    blocked = [f for f in findings if f.outcome == BLOCKED]

    # Count jobs for which a LEO node was a (latency-)viable option but excluded by the gate.
    leo_excluded = 0
    for job in jobs:
        cap = min(job.latency_budget_ms, policy.max_latency_ms)
        if any(n.is_leo and not policy.allow_leo and n.latency_ms <= cap for n in nodes):
            leo_excluded += 1

    total_baseline = sum(f.baseline_cost for f in dispatched)
    total_cost = sum(f.total_cost for f in dispatched)
    total_net_saving = sum(f.net_saving for f in dispatched)
    average_margin = (sum(f.arbitrage_margin for f in dispatched) / len(dispatched)) if dispatched else 0.0

    if dispatched and total_net_saving > 0:
        verdict = VIABLE
    elif dispatched or conditional:
        verdict = MARGINAL
    else:
        verdict = PORTFOLIO_BLOCKED

    return SwarmPosture(
        verdict=verdict,
        job_count=len(findings),
        dispatched_count=len(dispatched),
        conditional_count=len(conditional),
        blocked_count=len(blocked),
        leo_excluded_count=leo_excluded,
        total_baseline_cost=total_baseline,
        total_dispatched_cost=total_cost,
        total_net_saving=total_net_saving,
        average_margin=average_margin,
    )


def render_markdown(result: SwarmResult) -> str:
    p = result.posture
    lines: list[str] = []
    lines.append("# PowerRoam Dispatch Report")
    lines.append("")
    lines.append(f"- **Verdict: {p.verdict.upper()}**")
    lines.append(
        f"- Jobs: {p.job_count} | dispatched: {p.dispatched_count} | conditional: {p.conditional_count} | "
        f"blocked: {p.blocked_count} | leo excluded: {p.leo_excluded_count}"
    )
    lines.append(
        f"- Economic envelope (dispatched): baseline {p.total_baseline_cost:g} − cost "
        f"{p.total_dispatched_cost:g} = **net saving {p.total_net_saving:g}** "
        f"(avg margin {p.average_margin:.3g})"
    )

    if result.issues:
        lines.append("")
        lines.append("## Blocking Issues")
        lines.append("")
        for issue in result.issues:
            scope = f" ({issue.ref_id})" if issue.ref_id else ""
            lines.append(f"- **[{issue.severity}] {issue.code}**{scope} — {issue.message}")

    lines.append("")
    lines.append("## Dispatch Plan")
    lines.append("")
    if result.findings:
        lines.append("| Job | Assigned node | Outcome | Cost | Baseline | Net saving | Margin | Reasons |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for f in result.findings:
            reasons = ", ".join(f.reasons) if f.reasons else "-"
            node = f.assigned_node if f.assigned_node else "-"
            lines.append(
                f"| {f.job_id} | {node} | {f.outcome} | {f.total_cost:.4g} | {f.baseline_cost:.4g} | "
                f"{f.net_saving:.4g} | {f.arbitrage_margin:.3g} | {reasons} |"
            )
    else:
        lines.append("- No jobs dispatched.")

    lines.append("")
    lines.append("## Evidence Trail")
    lines.append("")
    for e in result.evidence:
        lines.append(f"- `{e.job_id}` — {e.detail}")

    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(f"> {DISCLAIMER}")
    lines.append("")
    return "\n".join(lines)
