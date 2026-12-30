"""Command-line interface: ``devfeasibility run|sensitivity|scenarios``."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .model import ProjectError, load_project
from .proforma import run_proforma
from .report import (
    format_annual_table,
    format_one_way,
    format_scenarios,
    format_summary,
    format_two_way,
)
from .sensitivity import VARIABLES, breakeven_factor, compare_scenarios, one_way, two_way


def _values(text: str | None) -> list[float] | None:
    if text is None:
        return None
    try:
        return [float(part) for part in text.split(",") if part.strip()]
    except ValueError as exc:
        raise ProjectError(f"could not parse value list {text!r}: use comma-separated numbers") from exc


def build_parser() -> argparse.ArgumentParser:
    """Create the argument parser."""
    parser = argparse.ArgumentParser(
        prog="devfeasibility",
        description="Development pro forma and financial feasibility analysis for real estate "
        "and industrial park projects.",
    )
    parser.add_argument("--version", action="version", version=f"devfeasibility {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the pro forma and print feasibility metrics")
    run.add_argument("project", help="path to a project JSON file")
    run.add_argument("--csv", metavar="FILE", help="write the monthly cash-flow table to FILE")
    run.add_argument("--json", metavar="FILE", help="write the metrics to FILE as JSON")
    run.add_argument("--no-breakeven", action="store_true", help="skip the break-even price/rent search")

    variables = ", ".join(sorted(VARIABLES))
    sens = sub.add_parser(
        "sensitivity",
        help="one-way (--x) or two-way (--x and --y) sensitivity of IRR and NPV",
        epilog=f"Variables: {variables}. Variables ending in _pct are relative changes (0.1 = +10%).",
    )
    sens.add_argument("project", help="path to a project JSON file")
    sens.add_argument("--x", required=True, choices=sorted(VARIABLES), metavar="VARIABLE")
    sens.add_argument("--y", choices=sorted(VARIABLES), metavar="VARIABLE")
    sens.add_argument("--x-values", metavar="LIST", help="comma-separated values for x; write --x-values=-0.1,0,0.1 when the list starts with a minus sign")
    sens.add_argument("--y-values", metavar="LIST", help="comma-separated values for y")
    sens.add_argument("--basis", choices=("levered", "unlevered"), default="levered")

    scen = sub.add_parser("scenarios", help="compare the base case with the scenarios in the file")
    scen.add_argument("project", help="path to a project JSON file")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns a process exit code."""
    args = build_parser().parse_args(argv)
    try:
        project = load_project(args.project)
        if args.command == "run":
            result = run_proforma(project)
            breakevens: dict[str, float | None] = {}
            if not args.no_breakeven:
                if project.has_sales:
                    breakevens["price_pct"] = breakeven_factor(project.raw, "price_pct")
                if project.has_leases:
                    breakevens["rent_pct"] = breakeven_factor(project.raw, "rent_pct")
            print(format_summary(result, breakevens))
            print()
            print(format_annual_table(result))
            if args.csv:
                result.to_csv(args.csv)
                print(f"\nMonthly cash flows written to {args.csv}")
            if args.json:
                payload = dict(result.metrics)
                payload.update({f"breakeven_{k}": v for k, v in breakevens.items()})
                with open(args.json, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle, indent=2)
                print(f"Metrics written to {args.json}")
        elif args.command == "sensitivity":
            if args.y:
                grid = two_way(
                    project.raw, args.x, args.y, _values(args.x_values), _values(args.y_values), args.basis
                )
                print(f"Project: {project.name}")
                print(format_two_way(grid))
            else:
                table = one_way(project.raw, args.x, _values(args.x_values), args.basis)
                print(f"Project: {project.name}")
                print(format_one_way(table))
        elif args.command == "scenarios":
            if not project.scenarios:
                raise ProjectError("the project file has no 'scenarios' section")
            print(f"Project: {project.name}")
            print(format_scenarios(compare_scenarios(project.raw)))
    except ProjectError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
