"""PowerRoam node/job registry validation.

The registry vets the node fleet, the job batch, and the swarm policy before the
dispatcher runs. Validation is deterministic and never raises on bad domain data — it
returns a list of severity-coded issues so the CLI can exit cleanly with evidence
rather than a stack trace.
"""

from __future__ import annotations

from .models import Job, Node, SwarmPolicy, ValidationIssue


def validate(policy: SwarmPolicy, nodes: list[Node], jobs: list[Job]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    # Policy thresholds must be sane magnitudes.
    if policy.max_latency_ms < 0:
        issues.append(ValidationIssue("max_latency_ms_negative", "error",
                                      f"max_latency_ms {policy.max_latency_ms} must be >= 0", None))
    if policy.min_arbitrage_margin > 1.0:
        issues.append(ValidationIssue("min_arbitrage_margin_range", "error",
                                      f"min_arbitrage_margin {policy.min_arbitrage_margin} must be <= 1.0", None))

    if not nodes:
        issues.append(ValidationIssue("no_nodes", "error", "no nodes provided", None))
    if not jobs:
        issues.append(ValidationIssue("no_jobs", "error", "no jobs provided", None))

    seen_nodes: set[str] = set()
    for n in nodes:
        if n.node_id in seen_nodes:
            issues.append(ValidationIssue("duplicate_node", "error", f"duplicate node_id '{n.node_id}'", n.node_id))
        seen_nodes.add(n.node_id)
        if n.power_price < 0:
            issues.append(ValidationIssue("negative_power_price", "error", f"power_price {n.power_price} must be >= 0", n.node_id))
        if n.capacity_units < 0:
            issues.append(ValidationIssue("negative_capacity", "error", f"capacity_units {n.capacity_units} must be >= 0", n.node_id))
        if n.latency_ms < 0:
            issues.append(ValidationIssue("negative_latency", "error", f"latency_ms {n.latency_ms} must be >= 0", n.node_id))
        if n.move_cost_per_unit < 0:
            issues.append(ValidationIssue("negative_move_cost", "error", f"move_cost_per_unit {n.move_cost_per_unit} must be >= 0", n.node_id))

    seen_jobs: set[str] = set()
    for j in jobs:
        if j.job_id in seen_jobs:
            issues.append(ValidationIssue("duplicate_job", "error", f"duplicate job_id '{j.job_id}'", j.job_id))
        seen_jobs.add(j.job_id)
        if j.compute_units <= 0:
            issues.append(ValidationIssue("nonpositive_compute_units", "error", f"compute_units {j.compute_units} must be > 0", j.job_id))
        if j.latency_budget_ms <= 0:
            issues.append(ValidationIssue("nonpositive_latency_budget", "error", f"latency_budget_ms {j.latency_budget_ms} must be > 0", j.job_id))
        if j.baseline_price < 0:
            issues.append(ValidationIssue("negative_baseline_price", "error", f"baseline_price {j.baseline_price} must be >= 0", j.job_id))

    return issues


def has_errors(issues: list[ValidationIssue]) -> bool:
    return any(issue.severity == "error" for issue in issues)
