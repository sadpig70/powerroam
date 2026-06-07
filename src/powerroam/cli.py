"""PowerRoam command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .models import Job, Node, SwarmPolicy
from .swarm import PORTFOLIO_BLOCKED, dispatch, render_markdown


def load_scenario(path: Path) -> tuple[SwarmPolicy, list[Node], list[Job]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return (
        SwarmPolicy.from_dict(data.get("policy", {})),
        [Node.from_dict(n) for n in data.get("nodes", [])],
        [Job.from_dict(j) for j in data.get("jobs", [])],
    )


def sample_scenario() -> dict:
    return {
        "policy": {
            "min_arbitrage_margin": 0.1,
            "max_latency_ms": 1000.0,
            "allow_leo": False,
            "enforce_capacity": True,
        },
        "nodes": [
            {"node_id": "hydro-north", "name": "Hydro surplus (north)", "power_price": 0.02,
             "capacity_units": 1000.0, "latency_ms": 30.0, "move_cost_per_unit": 0.005, "is_leo": False},
            {"node_id": "solar-desert", "name": "Curtailed solar (desert)", "power_price": 0.01,
             "capacity_units": 800.0, "latency_ms": 120.0, "move_cost_per_unit": 0.008, "is_leo": False},
            {"node_id": "wind-coast", "name": "Coastal wind (low latency)", "power_price": 0.03,
             "capacity_units": 500.0, "latency_ms": 15.0, "move_cost_per_unit": 0.004, "is_leo": False},
            {"node_id": "leo-alpha", "name": "LEO node alpha (gated off)", "power_price": 0.005,
             "capacity_units": 2000.0, "latency_ms": 600.0, "move_cost_per_unit": 0.02, "is_leo": True},
        ],
        "jobs": [
            {"job_id": "train-batch", "name": "Overnight training batch", "compute_units": 200.0,
             "latency_budget_ms": 500.0, "baseline_price": 0.05},
            {"job_id": "render-job", "name": "Frame render", "compute_units": 150.0,
             "latency_budget_ms": 100.0, "baseline_price": 0.05},
            {"job_id": "lowlat-infer", "name": "Latency-tight inference", "compute_units": 100.0,
             "latency_budget_ms": 20.0, "baseline_price": 0.05},
            {"job_id": "big-batch", "name": "Large latency-tolerant batch", "compute_units": 500.0,
             "latency_budget_ms": 800.0, "baseline_price": 0.05},
            {"job_id": "thin-job", "name": "Cheap-baseline job (thin arbitrage)", "compute_units": 100.0,
             "latency_budget_ms": 500.0, "baseline_price": 0.019},
        ],
        "metadata": {"schema_version": "powerroam.scenario.v0.1"},
    }


def cmd_sample(args: argparse.Namespace) -> int:
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sample_scenario(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}")
    return 0


def cmd_dispatch(args: argparse.Namespace) -> int:
    policy, nodes, jobs = load_scenario(Path(args.input))
    result = dispatch(policy, nodes, jobs)
    print(json.dumps(result.summary_dict(), ensure_ascii=False, indent=2))
    return 1 if result.posture.verdict == PORTFOLIO_BLOCKED else 0


def cmd_report(args: argparse.Namespace) -> int:
    policy, nodes, jobs = load_scenario(Path(args.input))
    result = dispatch(policy, nodes, jobs)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render_markdown(result), encoding="utf-8")
    print(f"wrote {output}")
    return 1 if result.posture.verdict == PORTFOLIO_BLOCKED else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="powerroam")
    sub = parser.add_subparsers(dest="command", required=True)

    sample = sub.add_parser("sample", help="write a sample node fleet + job batch + policy JSON")
    sample.add_argument("--output", required=True)
    sample.set_defaults(func=cmd_sample)

    d = sub.add_parser("dispatch", help="dispatch the job batch and print posture + per-job plan (JSON)")
    d.add_argument("--input", required=True)
    d.set_defaults(func=cmd_dispatch)

    report = sub.add_parser("report", help="write a markdown dispatch + economic-envelope report")
    report.add_argument("--input", required=True)
    report.add_argument("--output", required=True)
    report.set_defaults(func=cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # noqa: BLE001 - concise CLI failure.
        print(f"powerroam error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
