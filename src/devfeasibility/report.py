"""Plain-text formatting of results for the command line."""

from __future__ import annotations

from typing import Mapping

import numpy as np

from .proforma import ProFormaResult
from .sensitivity import VARIABLES, OneWayTable, TwoWayGrid

__all__ = [
    "format_summary",
    "format_annual_table",
    "format_one_way",
    "format_two_way",
    "format_scenarios",
]


def _money(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.0f}"


def _pct(value: float | None, digits: int = 2) -> str:
    if value is None or value != value:
        return "n/a"
    return f"{value * 100:.{digits}f}%"


def _ratio(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.2f}x"


def _month(value: float | None) -> str:
    return "n/a" if value is None else f"month {int(value)}"


def format_summary(result: ProFormaResult, breakevens: Mapping[str, float | None] | None = None) -> str:
    """Summary block of headline feasibility metrics."""
    p = result.project
    m = result.metrics
    cur = f" ({p.currency})" if p.currency else ""
    lines = [
        f"Project: {p.name}",
    ]
    if p.note:
        lines.append(f"Note: {p.note}")
    lines += [
        f"Horizon: {p.exit_month} months | discount rate {_pct(p.discount_rate)}"
        + (f" | exit cap rate {_pct(p.exit_cap_rate)}" if p.exit_cap_rate is not None else ""),
        "",
        f"COSTS{cur}",
        f"  Land + hard + soft cost          {_money(m['base_cost_excl_financing']):>18}",
        f"  Construction loan interest       {_money(m['construction_interest']):>18}",
        f"  Total development cost (TDC)     {_money(m['total_development_cost']):>18}",
        "",
        f"REVENUE{cur}",
        f"  Net sales revenue                {_money(m['net_sales_revenue']):>18}",
        f"  NOI during hold                  {_money(m['noi_during_hold']):>18}",
        f"  Net exit proceeds                {_money(m['exit_proceeds_net']):>18}",
        f"  Profit (revenue - TDC)           {_money(m['profit']):>18}",
        "",
        "RETURNS",
        f"  Profit on cost                   {_pct(m['profit_on_cost']):>18}",
        f"  Unlevered IRR (annual)           {_pct(m['unlevered_irr']):>18}",
        f"  Unlevered NPV                    {_money(m['unlevered_npv']):>18}",
        f"  Levered (equity) IRR (annual)    {_pct(m['levered_irr']):>18}",
        f"  Levered NPV                      {_money(m['levered_npv']):>18}",
        f"  Equity multiple                  {_ratio(m['equity_multiple']):>18}",
        f"  Peak equity requirement          {_money(m['peak_equity']):>18}",
        f"  Payback (unlevered)              {_month(m['payback_month_unlevered']):>18}",
        f"  Payback (levered)                {_month(m['payback_month_levered']):>18}",
        "",
        "STABILISED OPERATIONS",
        f"  Stabilisation reached            {_month(m['stabilisation_month']):>18}",
        f"  Stabilised NOI (12 months)       {_money(m['stabilised_noi']):>18}",
        f"  Yield on cost                    {_pct(m['yield_on_cost']):>18}",
        f"  Yield on cost net of sales       {_pct(m['yield_on_net_cost']):>18}",
        f"  Development spread vs exit cap   {_pct(m['development_spread']):>18}",
        f"  Peak construction debt           {_money(m['peak_construction_debt']):>18}",
        f"  Permanent loan amount            {_money(m['permanent_loan_amount']):>18}",
        f"  DSCR at stabilisation            {_ratio(m['dscr_at_stabilisation']):>18}",
        f"  Debt yield at stabilisation      {_pct(m['debt_yield_at_stabilisation']):>18}",
        f"  Break-even occupancy             {_pct(m['breakeven_occupancy']):>18}",
    ]
    if breakevens:
        lines += ["", "BREAK-EVEN (unlevered NPV = 0 at the discount rate)"]
        labels = {"price_pct": "Sale price, share of base", "rent_pct": "Rent, share of base"}
        for key, value in breakevens.items():
            lines.append(f"  {labels.get(key, key):<33}{_pct(value, 1):>18}")
    for warning in result.warnings:
        lines.append(f"WARNING: {warning}")
    return "\n".join(lines)


_ANNUAL_COLUMNS = (
    ("land_cost", "Land"),
    ("hard_cost", "Hard cost"),
    ("soft_cost", "Soft cost"),
    ("sales_revenue_net", "Net sales"),
    ("noi", "NOI"),
    ("exit_proceeds_net", "Exit"),
    ("unlevered_cf", "Unlevered CF"),
    ("construction_balance", "Constr. debt"),
    ("perm_balance", "Perm. debt"),
    ("levered_cf", "Levered CF"),
)


def format_annual_table(result: ProFormaResult, scale: float = 1000.0) -> str:
    """Annual roll-up of the monthly table (flows summed, debt at year end)."""
    keys = tuple(k for k, _ in _ANNUAL_COLUMNS)
    labels, data = result.annual_table(keys)
    width = 13
    header = f"{'Year':<5}" + "".join(f"{name:>{width}}" for _, name in _ANNUAL_COLUMNS)
    unit = f"{result.project.currency} " if result.project.currency else ""
    lines = [
        f"ANNUAL CASH FLOW ({unit}thousands; Y0 = land acquisition, Y1 = months 1-12; debt at year end)",
        header,
        "-" * len(header),
    ]
    for label, row in zip(labels, data):
        lines.append(f"{label:<5}" + "".join(f"{v / scale:>{width},.0f}" for v in row))
    totals = data.sum(axis=0)
    cells = []
    for (key, _), total in zip(_ANNUAL_COLUMNS, totals):
        cells.append(f"{'':>{width}}" if key.endswith("_balance") else f"{total / scale:>{width},.0f}")
    lines.append("-" * len(header))
    lines.append(f"{'Total':<5}" + "".join(cells))
    return "\n".join(lines)


def _fmt_value(variable: str, value: float) -> str:
    kind = VARIABLES[variable][0]
    if kind == "pct":
        return f"{value * 100:+.1f}%"
    if variable == "vacancy_delta":
        return f"{value * 100:+.1f}pt"
    return f"{value * 100:.2f}%"


def format_one_way(table: OneWayTable) -> str:
    """One-way sensitivity table."""
    lines = [
        f"ONE-WAY SENSITIVITY: {table.variable} ({VARIABLES[table.variable][1]})",
        f"{table.variable:>16}{table.basis + ' IRR':>16}{table.basis + ' NPV':>20}",
    ]
    for value, irr_v, npv_v in zip(table.values, table.irr, table.npv):
        lines.append(f"{_fmt_value(table.variable, value):>16}{_pct(irr_v):>16}{npv_v:>20,.0f}")
    return "\n".join(lines)


def _grid_block(title: str, grid: TwoWayGrid, cells: np.ndarray, fmt) -> list[str]:
    width = 14
    corner = f"{grid.y} \\ {grid.x}"
    lines = [title, f"{corner:<32}" + "".join(f"{_fmt_value(grid.x, v):>{width}}" for v in grid.x_values)]
    for i, yv in enumerate(grid.y_values):
        lines.append(
            f"{_fmt_value(grid.y, yv):<32}" + "".join(f"{fmt(cells[i, j]):>{width}}" for j in range(len(grid.x_values)))
        )
    return lines


def format_two_way(grid: TwoWayGrid, scale: float = 1000.0) -> str:
    """Two-way sensitivity grids for IRR and NPV."""
    lines = [
        f"TWO-WAY SENSITIVITY: x = {grid.x} ({VARIABLES[grid.x][1]})",
        f"                     y = {grid.y} ({VARIABLES[grid.y][1]})",
        "",
    ]
    lines += _grid_block(f"{grid.basis.capitalize()} IRR (annual)", grid, grid.irr, _pct)
    lines.append("")
    lines += _grid_block(
        f"{grid.basis.capitalize()} NPV (thousands)", grid, grid.npv, lambda v: f"{v / scale:,.0f}"
    )
    return "\n".join(lines)


_SCENARIO_ROWS = (
    ("total_development_cost", "Total development cost", _money),
    ("profit", "Profit", _money),
    ("profit_on_cost", "Profit on cost", _pct),
    ("unlevered_irr", "Unlevered IRR", _pct),
    ("unlevered_npv", "Unlevered NPV", _money),
    ("levered_irr", "Levered IRR", _pct),
    ("levered_npv", "Levered NPV", _money),
    ("equity_multiple", "Equity multiple", _ratio),
    ("peak_equity", "Peak equity", _money),
    ("yield_on_cost", "Yield on cost", _pct),
    ("dscr_at_stabilisation", "DSCR at stabilisation", _ratio),
)


def format_scenarios(results: Mapping[str, Mapping[str, float | None]]) -> str:
    """Side-by-side scenario comparison."""
    names = list(results)
    width = max(16, max(len(n) for n in names) + 2)
    lines = ["SCENARIO COMPARISON", f"{'':<26}" + "".join(f"{n:>{width}}" for n in names)]
    for key, label, fmt in _SCENARIO_ROWS:
        lines.append(f"{label:<26}" + "".join(f"{fmt(results[n][key]):>{width}}" for n in names))
    return "\n".join(lines)
