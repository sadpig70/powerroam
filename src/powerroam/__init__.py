"""PowerRoam: the ground PoC of ComputeFollowsPower (IDEA-001).

ComputeFollowsPower reverses the premise that power must be built out to reach
grid-anchored compute. Instead, mobile compute roams to wherever power is cheapest, and
the binding constraint is swapped from grid-lead-time to a communication-latency budget
(`L1_DirectionReversal → L9_ScaleShift → L17_ConstraintSubstitute`). The full idea
scales to a swarm of thousands of roaming nodes including LEO units; because it is the
pool's most adventurous idea (pool-best surprise, lowest coherence), this MVP is the
research/feasibility beachhead — a ground-only PoC.

Given per-node power prices and a batch of latency-tolerant jobs, PowerRoam
deterministically dispatches each job to the cheapest-power node reachable inside its
latency budget, computes whether the power arbitrage beats the movement/comms cost, and
aggregates to a verdict (viable / marginal / blocked) on whether relocating compute
pays — with an auditable evidence trail.

It produces a ground-PoC dispatch plan and economic-envelope verdict under a declared
policy, not a production scheduler, an SLA commitment, or an orbital-deployment plan. It
simulates and flags; it does not run jobs.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
