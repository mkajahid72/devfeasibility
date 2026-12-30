"""Monthly development pro forma: cash flows, financing waterfall and metrics.

Timeline convention: month 0 is the land acquisition date; construction,
sales and leasing happen in months 1 .. ``exit_month``; the income-producing
asset (if any) is sold at the end of ``exit_month``.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .finance import (
    annualise,
    irr,
    loan_from_payment,
    monthly_discount_rate,
    npv,
    payment,
    smoothstep,
    spend_curve,
)
from .model import LeaseStream, Project

__all__ = ["ProFormaResult", "run_proforma", "TABLE_COLUMNS"]

TABLE_COLUMNS: tuple[str, ...] = (
    "land_cost",
    "hard_cost",
    "soft_cost",
    "sales_revenue_net",
    "noi",
    "exit_proceeds_net",
    "unlevered_cf",
    "construction_draw",
    "construction_interest",
    "capitalised_interest",
    "construction_repayment",
    "construction_balance",
    "perm_proceeds",
    "perm_debt_service",
    "perm_payoff",
    "perm_balance",
    "equity_contribution",
    "equity_distribution",
    "levered_cf",
)


@dataclass
class ProFormaResult:
    """Output of :func:`run_proforma`.

    ``table`` maps each name in :data:`TABLE_COLUMNS` to an array indexed by
    month (0 .. ``exit_month``).  ``metrics`` holds the summary measures;
    a value of ``None`` means "not defined for this project".
    """

    project: Project
    months: np.ndarray
    table: dict[str, np.ndarray]
    metrics: dict[str, float | None]
    warnings: list[str] = field(default_factory=list)

    def to_csv(self, path: str | Path) -> None:
        """Write the monthly cash-flow table to ``path`` as CSV."""
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(("month",) + TABLE_COLUMNS)
            for i, month in enumerate(self.months):
                writer.writerow([int(month)] + [f"{self.table[c][i]:.2f}" for c in TABLE_COLUMNS])

    def annual_table(self, columns: tuple[str, ...] | None = None) -> tuple[list[str], np.ndarray]:
        """Aggregate flows by year.  Year 0 is month 0; year 1 is months 1-12, etc.

        Balance columns are reported at year end rather than summed.
        """
        cols = columns or TABLE_COLUMNS
        years = np.where(self.months == 0, 0, (self.months - 1) // 12 + 1)
        n_years = int(years.max()) + 1
        out = np.zeros((n_years, len(cols)))
        for j, col in enumerate(cols):
            for y in range(n_years):
                mask = years == y
                values = self.table[col][mask]
                out[y, j] = values[-1] if col.endswith("_balance") else values.sum()
        return [f"Y{y}" for y in range(n_years)], out


def _lease_arrays(lease: LeaseStream, first_month: int, n: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Potential gross income, effective rent and operating cost per month."""
    pgi = np.zeros(n)
    rent = np.zeros(n)
    opex = np.zeros(n)
    for t in range(first_month, n):
        k = t - first_month + 1
        if lease.lease_up_months == 0:
            ramp = 1.0
        else:
            x = min(k / lease.lease_up_months, 1.0)
            ramp = x if lease.lease_up_curve == "linear" else smoothstep(x)
        occupancy = (1.0 - lease.stabilised_vacancy) * ramp
        rent_t = lease.rent_per_area_year / 12.0 * (1.0 + lease.rent_growth) ** (t / 12.0)
        opex_t = lease.opex_per_area_year / 12.0 * (1.0 + lease.opex_growth) ** (t / 12.0)
        pgi[t] = lease.leasable_area * rent_t
        rent[t] = pgi[t] * occupancy
        opex[t] = lease.leasable_area * opex_t
    return pgi, rent, opex


def _payback_month(cashflows: np.ndarray) -> int | None:
    """First month in which the cumulative cash flow returns to >= 0."""
    cum = np.cumsum(cashflows)
    tol = 1e-9 * max(1.0, float(np.max(np.abs(cashflows))))
    seen_negative = False
    for t, value in enumerate(cum):
        if value < -tol:
            seen_negative = True
        elif seen_negative:
            return t
    return None


def run_proforma(project: Project) -> ProFormaResult:
    """Build the monthly pro forma and compute all feasibility metrics."""
    T = project.exit_month
    warnings: list[str] = []

    # --- stabilisation month (all lease streams fully leased up) -------------
    stab_month: int | None = None
    for phase in project.phases:
        for lease in phase.leases:
            first = phase.completion_month + 1 + lease.start_offset_months
            done = first + max(lease.lease_up_months, 1) - 1
            stab_month = done if stab_month is None else max(stab_month, done)

    n = max(T, stab_month or 0) + 13  # arrays run 12 months past the last date needed
    land = np.zeros(n)
    hard = np.zeros(n)
    soft = np.zeros(n)
    sales = np.zeros(n)
    pgi = np.zeros(n)
    rent = np.zeros(n)
    opex = np.zeros(n)
    land[0] = project.land_cost

    for phase in project.phases:
        weights = spend_curve(phase.construction_months, phase.spend_curve)
        idx = slice(phase.start_month, phase.start_month + phase.construction_months)
        scale = 1.0 + phase.contingency_pct
        hard[idx] += phase.hard_cost * scale * weights
        soft[idx] += phase.soft_cost * scale * weights
        for sale in phase.sales:
            first = phase.completion_month + 1 + sale.start_offset_months
            remaining = sale.units
            t = first
            while remaining > 1e-12 and t < n:
                sold = min(sale.units_per_month, remaining)
                if t <= T:
                    price = sale.price_per_unit * (1.0 + sale.price_escalation) ** (t / 12.0)
                    sales[t] += sold * price * (1.0 - sale.sales_cost_pct)
                    remaining -= sold
                else:
                    break
                t += 1
            if remaining > 1e-9:
                warnings.append(
                    f"sale stream '{sale.name}' ({phase.name}): {remaining:,.1f} of "
                    f"{sale.units:,.1f} units are unsold at exit month {T} and carry no value"
                )
        for lease in phase.leases:
            first = phase.completion_month + 1 + lease.start_offset_months
            p, r, o = _lease_arrays(lease, first, n)
            pgi += p
            rent += r
            opex += o

    noi = rent - opex
    if stab_month is not None and stab_month > T:
        warnings.append(
            f"lease-up completes in month {stab_month}, after exit month {T}; "
            "stabilised metrics use the projected post-exit income"
        )

    # --- exit valuation ------------------------------------------------------
    exit_gross = 0.0
    if project.has_leases:
        assert project.exit_cap_rate is not None
        forward_noi = float(noi[T + 1 : T + 13].sum())
        if forward_noi < 0.0:
            warnings.append("forward NOI at exit is negative; exit value set to zero")
        exit_gross = max(forward_noi, 0.0) / project.exit_cap_rate
    exit_net = exit_gross * (1.0 - project.exit_selling_cost_pct)

    m = T + 1
    months = np.arange(m)
    exit_arr = np.zeros(m)
    exit_arr[T] = exit_net
    unlev = sales[:m] + noi[:m] - land[:m] - hard[:m] - soft[:m] + exit_arr

    # --- financing waterfall -------------------------------------------------
    fin = project.financing
    cl = fin.construction_loan
    perm = fin.permanent_loan
    base_cost = float(land[:m].sum() + hard[:m].sum() + soft[:m].sum())
    equity_commit = fin.equity_share * base_cost
    loan_cap = cl.ltc * base_cost if cl is not None else 0.0
    rc = cl.interest_rate / 12.0 if cl is not None else 0.0
    rp = perm.interest_rate / 12.0 if perm is not None else 0.0
    n_amort = int(round(perm.amortisation_years * 12)) if perm is not None else 0
    refi = perm.refinance_month if perm is not None else None

    col = {name: np.zeros(m) for name in TABLE_COLUMNS}
    col["land_cost"] = land[:m].copy()
    col["hard_cost"] = hard[:m].copy()
    col["soft_cost"] = soft[:m].copy()
    col["sales_revenue_net"] = sales[:m].copy()
    col["noi"] = noi[:m].copy()
    col["exit_proceeds_net"] = exit_arr
    col["unlevered_cf"] = unlev

    bal = 0.0  # construction loan balance
    pbal = 0.0  # permanent loan balance
    pmt = 0.0
    perm_amount = 0.0
    equity_in = 0.0
    eps = 1e-9

    for t in range(m):
        cf = float(unlev[t])
        contrib = dist = 0.0
        cash_interest = 0.0

        if bal > eps and cl is not None:
            interest = bal * rc
            col["construction_interest"][t] = interest
            if cl.capitalise_interest:
                capitalised = min(interest, max(loan_cap - bal, 0.0))
                bal += capitalised
                col["capitalised_interest"][t] = capitalised
                cash_interest = interest - capitalised
            else:
                cash_interest = interest

        debt_service = 0.0
        if perm is not None and refi is not None and t > refi and pbal > eps:
            p_interest = pbal * rp
            principal = min(max(pmt - p_interest, 0.0), pbal)
            debt_service = p_interest + principal
            pbal -= principal
            col["perm_debt_service"][t] = debt_service

        available = cf - cash_interest - debt_service
        if available >= 0.0:
            repay = min(available, bal)
            bal -= repay
            col["construction_repayment"][t] += repay
            dist += available - repay
        else:
            need = -available
            from_equity = min(need, max(equity_commit - equity_in, 0.0))
            rest = need - from_equity
            draw = 0.0
            if cl is not None and (refi is None or t <= refi):
                eligible = max(-cf, 0.0)  # only project costs can be drawn
                draw = min(rest, max(loan_cap - bal, 0.0), eligible)
            bal += draw
            col["construction_draw"][t] = draw
            contrib += from_equity + (rest - draw)

        if perm is not None and t == refi:
            forward = float(noi[t + 1 : t + 13].sum())
            assert project.exit_cap_rate is not None
            perm_amount = perm.ltv * max(forward, 0.0) / project.exit_cap_rate
            if perm.min_dscr is not None:
                max_pmt = max(forward, 0.0) / 12.0 / perm.min_dscr
                perm_amount = min(perm_amount, loan_from_payment(max_pmt, rp, n_amort))
            pmt = payment(perm_amount, rp, n_amort) if perm_amount > 0.0 else 0.0
            pbal = perm_amount
            col["perm_proceeds"][t] = perm_amount
            col["construction_repayment"][t] += bal
            net = perm_amount - bal
            bal = 0.0
            if net >= 0.0:
                dist += net
            else:
                contrib += -net

        if t == T:
            if bal > eps:
                col["construction_repayment"][t] += bal
                contrib += bal
                bal = 0.0
            if pbal > eps:
                col["perm_payoff"][t] = pbal
                contrib += pbal
                pbal = 0.0

        net_equity = dist - contrib
        col["equity_contribution"][t] = max(-net_equity, 0.0)
        col["equity_distribution"][t] = max(net_equity, 0.0)
        col["levered_cf"][t] = net_equity
        col["construction_balance"][t] = bal
        col["perm_balance"][t] = pbal
        equity_in += max(-net_equity, 0.0)

    lev = col["levered_cf"]

    # --- metrics -------------------------------------------------------------
    r_m = monthly_discount_rate(project.discount_rate)
    construction_interest = float(col["construction_interest"].sum())
    tdc = base_cost + construction_interest
    net_revenue = float(sales[:m].sum() + noi[:m].sum() + exit_net)
    profit = net_revenue - tdc

    def _annual_irr(flows: np.ndarray) -> float | None:
        monthly = irr(flows)
        return None if monthly is None else annualise(monthly)

    total_contrib = float(col["equity_contribution"].sum())
    total_dist = float(col["equity_distribution"].sum())
    cum_lev = np.cumsum(lev)

    stab_noi = stab_pgi = stab_opex = None
    if stab_month is not None:
        window = slice(stab_month, stab_month + 12)
        stab_noi = float(noi[window].sum())
        stab_pgi = float(pgi[window].sum())
        stab_opex = float(opex[window].sum())

    # debt outstanding and annual debt service at stabilisation
    stab_debt: float | None = None
    stab_service: float | None = None
    if stab_noi is not None:
        if perm is not None and perm_amount > 0.0:
            stab_debt = perm_amount
            stab_service = 12.0 * pmt
        elif cl is not None and stab_month is not None and stab_month <= T:
            balance = float(col["construction_balance"][stab_month])
            if balance > eps:
                stab_debt = balance
                stab_service = balance * cl.interest_rate

    metrics: dict[str, float | None] = {
        "base_cost_excl_financing": base_cost,
        "construction_interest": construction_interest,
        "total_development_cost": tdc,
        "net_sales_revenue": float(sales[:m].sum()),
        "noi_during_hold": float(noi[:m].sum()),
        "exit_value_gross": exit_gross,
        "exit_proceeds_net": exit_net,
        "profit": profit,
        "profit_on_cost": profit / tdc if tdc > 0 else None,
        "unlevered_npv": npv(r_m, unlev),
        "unlevered_irr": _annual_irr(unlev),
        "levered_npv": npv(r_m, lev),
        "levered_irr": _annual_irr(lev),
        "equity_invested": total_contrib,
        "equity_distributed": total_dist,
        "equity_multiple": total_dist / total_contrib if total_contrib > 0 else None,
        "peak_equity": float(max(-cum_lev.min(), 0.0)),
        "peak_construction_debt": float(col["construction_balance"].max()),
        "permanent_loan_amount": perm_amount if perm is not None else None,
        "stabilisation_month": float(stab_month) if stab_month is not None else None,
        "stabilised_noi": stab_noi,
        "yield_on_cost": stab_noi / tdc if stab_noi is not None and tdc > 0 else None,
        "yield_on_net_cost": None,
        "development_spread": None,
        "dscr_at_stabilisation": None,
        "debt_yield_at_stabilisation": None,
        "breakeven_occupancy": None,
        "payback_month_unlevered": _payback_month(unlev),
        "payback_month_levered": _payback_month(lev),
    }
    if metrics["yield_on_cost"] is not None and project.exit_cap_rate is not None:
        metrics["development_spread"] = metrics["yield_on_cost"] - project.exit_cap_rate
    net_cost = tdc - float(sales[:m].sum())
    if stab_noi is not None and project.has_sales and net_cost > 0.0:
        metrics["yield_on_net_cost"] = stab_noi / net_cost
    if stab_noi is not None and stab_debt is not None and stab_service is not None:
        metrics["debt_yield_at_stabilisation"] = stab_noi / stab_debt
        if stab_service > 0.0:
            metrics["dscr_at_stabilisation"] = stab_noi / stab_service
    if stab_pgi is not None and stab_pgi > 0.0 and stab_opex is not None:
        metrics["breakeven_occupancy"] = (stab_opex + (stab_service or 0.0)) / stab_pgi

    return ProFormaResult(project=project, months=months, table=col, metrics=metrics, warnings=warnings)
