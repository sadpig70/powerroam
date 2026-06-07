"""PowerRoam data models.

PowerRoam is the ground PoC of ComputeFollowsPower (IDEA-001): mobile compute roams to
wherever power is cheapest, and the binding constraint is swapped from grid-lead-time to
a communication-latency budget. Given per-node power prices and a batch of
latency-tolerant jobs, it dispatches each job to the cheapest-power node reachable
inside its latency budget and computes whether the power arbitrage beats the
movement/comms cost. Everything is computed deterministically so any dispatch plan is
reproducible and auditable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Node:
    """A power node where roaming compute can run (ground today; LEO gated off)."""

    node_id: str
    name: str
    power_price: float          # $ per compute-unit (energy cost at this node)
    capacity_units: float       # compute-units available
    latency_ms: float           # network latency to reach this node
    move_cost_per_unit: float   # $ per compute-unit to relocate compute/data here
    is_leo: bool                # LEO node — excluded unless policy.allow_leo (R1)
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Node":
        return cls(
            node_id=str(data["node_id"]),
            name=str(data.get("name", "")),
            power_price=float(data["power_price"]),
            capacity_units=float(data.get("capacity_units", 0.0)),
            latency_ms=float(data.get("latency_ms", 0.0)),
            move_cost_per_unit=float(data.get("move_cost_per_unit", 0.0)),
            is_leo=bool(data.get("is_leo", False)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class Job:
    """A batch / latency-tolerant compute job (the only market the PoC targets, R2)."""

    job_id: str
    name: str
    compute_units: float        # demand
    latency_budget_ms: float    # max tolerable latency (the L17 constraint)
    baseline_price: float       # $ per compute-unit at the fixed grid-anchored alternative
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Job":
        return cls(
            job_id=str(data["job_id"]),
            name=str(data.get("name", "")),
            compute_units=float(data["compute_units"]),
            latency_budget_ms=float(data.get("latency_budget_ms", 0.0)),
            baseline_price=float(data.get("baseline_price", 0.0)),
            metadata=dict(data.get("metadata", {})),
        )


@dataclass(frozen=True)
class SwarmPolicy:
    min_arbitrage_margin: float = 0.1   # net saving must be >= this fraction of baseline (R4)
    max_latency_ms: float = 1000.0      # global latency cap
    allow_leo: bool = False             # ground PoC: LEO excluded by default (R1)
    enforce_capacity: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SwarmPolicy":
        return cls(
            min_arbitrage_margin=float(data.get("min_arbitrage_margin", 0.1)),
            max_latency_ms=float(data.get("max_latency_ms", 1000.0)),
            allow_leo=bool(data.get("allow_leo", False)),
            enforce_capacity=bool(data.get("enforce_capacity", True)),
        )


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    severity: str  # "error" | "warning" | "info"
    message: str
    ref_id: str | None = None  # node_id or job_id the issue concerns

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "severity": self.severity, "message": self.message, "ref_id": self.ref_id}


@dataclass(frozen=True)
class JobFinding:
    """The dispatch outcome for one job."""

    job_id: str
    assigned_node: str | None   # cheapest reachable node (chosen even when conditional)
    outcome: str                # "realizable" | "conditional" | "blocked"
    total_cost: float           # power + move at the assigned node (0 if blocked)
    baseline_cost: float        # compute_units * baseline_price
    net_saving: float           # baseline_cost - total_cost (0 if blocked)
    arbitrage_margin: float     # net_saving / baseline_cost (0 if baseline 0 or blocked)
    reasons: list[str]

    @property
    def dispatched(self) -> bool:
        return self.outcome == "realizable"

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "assigned_node": self.assigned_node,
            "outcome": self.outcome,
            "total_cost": round(self.total_cost, 4),
            "baseline_cost": round(self.baseline_cost, 4),
            "net_saving": round(self.net_saving, 4),
            "arbitrage_margin": round(self.arbitrage_margin, 6),
            "reasons": self.reasons,
        }


@dataclass(frozen=True)
class SwarmPosture:
    verdict: str               # "viable" | "marginal" | "blocked"
    job_count: int
    dispatched_count: int
    conditional_count: int
    blocked_count: int
    leo_excluded_count: int    # jobs where a LEO node was excluded by the gate
    total_baseline_cost: float  # over dispatched jobs
    total_dispatched_cost: float
    total_net_saving: float    # the economic envelope (over dispatched jobs)
    average_margin: float      # mean arbitrage margin over dispatched jobs

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "job_count": self.job_count,
            "dispatched_count": self.dispatched_count,
            "conditional_count": self.conditional_count,
            "blocked_count": self.blocked_count,
            "leo_excluded_count": self.leo_excluded_count,
            "total_baseline_cost": round(self.total_baseline_cost, 4),
            "total_dispatched_cost": round(self.total_dispatched_cost, 4),
            "total_net_saving": round(self.total_net_saving, 4),
            "average_margin": round(self.average_margin, 6),
        }


@dataclass(frozen=True)
class EvidenceItem:
    job_id: str
    detail: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {"job_id": self.job_id, "detail": self.detail, "source": self.source}
