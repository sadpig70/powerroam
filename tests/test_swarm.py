"""Tests for the PowerRoam compute-chases-power dispatch engine."""

from __future__ import annotations

import unittest

from powerroam.models import Job, Node, SwarmPolicy
from powerroam.registry import has_errors
from powerroam.swarm import (
    BLOCKED,
    CONDITIONAL,
    MARGINAL,
    PORTFOLIO_BLOCKED,
    REALIZABLE,
    VIABLE,
    dispatch,
)


def policy(**overrides) -> SwarmPolicy:
    base = dict(
        min_arbitrage_margin=0.1,
        max_latency_ms=1000.0,
        allow_leo=False,
        enforce_capacity=True,
    )
    base.update(overrides)
    return SwarmPolicy(**base)


def node(
    node_id="n1",
    power_price=0.02,
    capacity_units=1000.0,
    latency_ms=30.0,
    move_cost_per_unit=0.005,
    is_leo=False,
) -> Node:
    return Node(node_id, node_id, power_price, capacity_units, latency_ms, move_cost_per_unit, is_leo)


def job(
    job_id="j1",
    compute_units=100.0,
    latency_budget_ms=500.0,
    baseline_price=0.05,
) -> Job:
    return Job(job_id, job_id, compute_units, latency_budget_ms, baseline_price)


def finding(result, job_id):
    return next(f for f in result.findings if f.job_id == job_id)


class TestDispatchSelection(unittest.TestCase):
    def test_picks_cheapest_power_net_of_move_cost(self):
        cheap = node("cheap", power_price=0.01, move_cost_per_unit=0.008)   # 0.018
        pricey = node("pricey", power_price=0.03, move_cost_per_unit=0.004)  # 0.034
        result = dispatch(policy(), [pricey, cheap], [job()])
        self.assertEqual(finding(result, "j1").assigned_node, "cheap")
        self.assertEqual(finding(result, "j1").outcome, REALIZABLE)

    def test_total_cost_formula(self):
        # 100u * (0.01 power + 0.008 move) = 1.8
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.008)], [job()])
        self.assertAlmostEqual(finding(result, "j1").total_cost, 1.8, places=6)

    def test_net_saving_and_margin(self):
        # baseline 100*0.05=5 ; cost 1.8 ; saving 3.2 ; margin 0.64
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.008)], [job()])
        f = finding(result, "j1")
        self.assertAlmostEqual(f.baseline_cost, 5.0, places=6)
        self.assertAlmostEqual(f.net_saving, 3.2, places=6)
        self.assertAlmostEqual(f.arbitrage_margin, 0.64, places=6)

    def test_tie_broken_by_node_id(self):
        a = node("bbb", power_price=0.01, move_cost_per_unit=0.0)
        b = node("aaa", power_price=0.01, move_cost_per_unit=0.0)
        result = dispatch(policy(), [a, b], [job()])
        self.assertEqual(finding(result, "j1").assigned_node, "aaa")


class TestLatencyGate(unittest.TestCase):
    def test_node_outside_budget_excluded(self):
        far = node("far", latency_ms=200.0)
        near = node("near", latency_ms=10.0, power_price=0.05)  # pricier but reachable
        result = dispatch(policy(), [far, near], [job(latency_budget_ms=100.0)])
        self.assertEqual(finding(result, "j1").assigned_node, "near")

    def test_all_outside_budget_blocked(self):
        result = dispatch(policy(), [node("far", latency_ms=300.0)], [job(latency_budget_ms=50.0)])
        f = finding(result, "j1")
        self.assertEqual(f.outcome, BLOCKED)
        self.assertIn("latency_exceeded", f.reasons)

    def test_global_max_latency_cap(self):
        # job budget allows 800 but policy cap is 100 -> node at 200 excluded
        result = dispatch(policy(max_latency_ms=100.0), [node("n", latency_ms=200.0)],
                          [job(latency_budget_ms=800.0)])
        f = finding(result, "j1")
        self.assertEqual(f.outcome, BLOCKED)
        self.assertIn("latency_exceeded", f.reasons)


class TestLeoGate(unittest.TestCase):
    def test_leo_excluded_by_default(self):
        leo = node("leo", power_price=0.001, latency_ms=50.0, is_leo=True)  # cheapest but LEO
        ground = node("ground", power_price=0.05, latency_ms=50.0)
        result = dispatch(policy(allow_leo=False), [leo, ground], [job()])
        f = finding(result, "j1")
        self.assertEqual(f.assigned_node, "ground")
        self.assertEqual(result.posture.leo_excluded_count, 1)

    def test_leo_admitted_when_allowed(self):
        leo = node("leo", power_price=0.001, latency_ms=50.0, is_leo=True)
        ground = node("ground", power_price=0.05, latency_ms=50.0)
        result = dispatch(policy(allow_leo=True), [leo, ground], [job()])
        self.assertEqual(finding(result, "j1").assigned_node, "leo")

    def test_only_leo_reachable_blocks_when_gated(self):
        leo = node("leo", latency_ms=50.0, is_leo=True)
        result = dispatch(policy(allow_leo=False), [leo], [job()])
        f = finding(result, "j1")
        self.assertEqual(f.outcome, BLOCKED)
        self.assertIn("leo_disabled", f.reasons)


class TestEconomicEnvelope(unittest.TestCase):
    def test_thin_margin_is_conditional(self):
        # baseline 100*0.019=1.9 ; cost 100*0.018=1.8 ; saving 0.1 ; margin ~0.0526 < 0.1
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.008)],
                          [job(baseline_price=0.019)])
        f = finding(result, "j1")
        self.assertEqual(f.outcome, CONDITIONAL)
        self.assertIn("margin_too_thin", f.reasons)

    def test_conditional_does_not_consume_capacity(self):
        n = node("n", power_price=0.01, move_cost_per_unit=0.008, capacity_units=100.0)
        # first job is conditional (thin), second identical job should still find capacity
        result = dispatch(policy(), [n], [job("a", baseline_price=0.019), job("b", baseline_price=0.05)])
        self.assertEqual(finding(result, "a").outcome, CONDITIONAL)
        self.assertEqual(finding(result, "b").outcome, REALIZABLE)

    def test_negative_arbitrage_is_conditional(self):
        # cost exceeds baseline -> negative saving -> margin negative < floor -> conditional
        result = dispatch(policy(), [node("n", power_price=0.1, move_cost_per_unit=0.0)],
                          [job(baseline_price=0.05)])
        f = finding(result, "j1")
        self.assertEqual(f.outcome, CONDITIONAL)
        self.assertLess(f.net_saving, 0.0)


class TestCapacity(unittest.TestCase):
    def test_capacity_decremented_in_order(self):
        n = node("n", capacity_units=150.0, power_price=0.01, move_cost_per_unit=0.0)
        # first job 100u dispatched -> 50 left ; second 100u cannot fit -> blocked no_capacity
        result = dispatch(policy(), [n], [job("a", compute_units=100.0), job("b", compute_units=100.0)])
        self.assertEqual(finding(result, "a").outcome, REALIZABLE)
        self.assertEqual(finding(result, "b").outcome, BLOCKED)
        self.assertIn("no_capacity", finding(result, "b").reasons)

    def test_capacity_not_enforced_when_disabled(self):
        n = node("n", capacity_units=0.0, power_price=0.01, move_cost_per_unit=0.0)
        result = dispatch(policy(enforce_capacity=False), [n], [job()])
        self.assertEqual(finding(result, "j1").outcome, REALIZABLE)


class TestPosture(unittest.TestCase):
    def test_viable_when_dispatched_and_saving_positive(self):
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.0)],
                          [job("a"), job("b")])
        self.assertEqual(result.posture.verdict, VIABLE)
        self.assertEqual(result.posture.dispatched_count, 2)
        self.assertGreater(result.posture.total_net_saving, 0.0)

    def test_marginal_when_only_conditional(self):
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.008)],
                          [job(baseline_price=0.019)])
        self.assertEqual(result.posture.verdict, MARGINAL)
        self.assertEqual(result.posture.dispatched_count, 0)
        self.assertEqual(result.posture.conditional_count, 1)

    def test_blocked_when_nothing_reachable(self):
        result = dispatch(policy(), [node("far", latency_ms=900.0)], [job(latency_budget_ms=10.0)])
        self.assertEqual(result.posture.verdict, PORTFOLIO_BLOCKED)
        self.assertEqual(result.posture.blocked_count, 1)

    def test_envelope_totals(self):
        # one job: baseline 5, cost 1.0 -> saving 4.0
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.0)], [job()])
        self.assertAlmostEqual(result.posture.total_baseline_cost, 5.0, places=6)
        self.assertAlmostEqual(result.posture.total_dispatched_cost, 1.0, places=6)
        self.assertAlmostEqual(result.posture.total_net_saving, 4.0, places=6)

    def test_average_margin_over_dispatched(self):
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.0)], [job()])
        self.assertAlmostEqual(result.posture.average_margin, 0.8, places=6)  # (5-1)/5


class TestBlockingInputs(unittest.TestCase):
    def test_no_nodes_blocks(self):
        result = dispatch(policy(), [], [job()])
        self.assertEqual(result.posture.verdict, PORTFOLIO_BLOCKED)
        self.assertTrue(any(i.code == "no_nodes" for i in result.issues))
        self.assertEqual(result.findings, [])

    def test_no_jobs_blocks(self):
        result = dispatch(policy(), [node()], [])
        self.assertTrue(any(i.code == "no_jobs" for i in result.issues))

    def test_duplicate_node_blocks(self):
        result = dispatch(policy(), [node("a"), node("a")], [job()])
        self.assertTrue(any(i.code == "duplicate_node" for i in result.issues))
        self.assertTrue(has_errors(result.issues))

    def test_nonpositive_compute_units_blocks(self):
        result = dispatch(policy(), [node()], [job(compute_units=0.0)])
        self.assertTrue(any(i.code == "nonpositive_compute_units" for i in result.issues))
        self.assertEqual(result.findings, [])

    def test_nonpositive_latency_budget_blocks(self):
        result = dispatch(policy(), [node()], [job(latency_budget_ms=0.0)])
        self.assertTrue(any(i.code == "nonpositive_latency_budget" for i in result.issues))

    def test_negative_power_price_blocks(self):
        result = dispatch(policy(), [node(power_price=-0.01)], [job()])
        self.assertTrue(any(i.code == "negative_power_price" for i in result.issues))

    def test_bad_policy_margin_blocks(self):
        result = dispatch(policy(min_arbitrage_margin=1.5), [node()], [job()])
        self.assertTrue(has_errors(result.issues))


class TestEvidence(unittest.TestCase):
    def test_one_finding_per_job_in_evidence(self):
        result = dispatch(policy(), [node("n", power_price=0.01, move_cost_per_unit=0.0)],
                          [job("a"), job("b")])
        self.assertEqual(len(result.findings), 2)
        self.assertEqual(sorted(e.job_id for e in result.evidence), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
