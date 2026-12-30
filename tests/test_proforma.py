"""Pro forma tests built on small projects that can be checked by hand."""

import copy
from pathlib import Path

import numpy as np
import pytest

from devfeasibility import Project, ProjectError, load_project, run_proforma
from devfeasibility.finance import payment

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "industrial_park.json"


def sales_project() -> dict:
    """Land 100, build 200 over 2 months, sell 3 units of 150 at 1 per month."""
    return {
        "name": "tiny sales",
        "land_cost": 100,
        "discount_rate": 0.0,
        "exit_month": 5,
        "phases": [
            {
                "name": "P1",
                "start_month": 1,
                "construction_months": 2,
                "hard_cost": 200,
                "spend_curve": "straight_line",
                "sales": [{"units": 3, "price_per_unit": 150, "units_per_month": 1}],
            }
        ],
    }


def lease_project() -> dict:
    """1,000 m2 at 120/m2/yr, 10% vacancy, opex 20/m2/yr, leased immediately."""
    return {
        "name": "tiny lease",
        "land_cost": 200_000,
        "discount_rate": 0.08,
        "exit_cap_rate": 0.08,
        "exit_month": 25,
        "phases": [
            {
                "name": "P1",
                "start_month": 1,
                "construction_months": 1,
                "hard_cost": 600_000,
                "spend_curve": "straight_line",
                "leases": [
                    {
                        "leasable_area": 1000,
                        "rent_per_area_year": 120,
                        "lease_up_months": 0,
                        "stabilised_vacancy": 0.10,
                        "opex_per_area_year": 20,
                    }
                ],
            }
        ],
    }


def test_all_equity_sales_project_by_hand():
    res = run_proforma(Project.from_dict(sales_project()))
    assert np.allclose(res.table["unlevered_cf"], [-100, -100, -100, 150, 150, 150])
    # with no debt the equity cash flow is the project cash flow
    assert np.allclose(res.table["levered_cf"], res.table["unlevered_cf"])
    m = res.metrics
    assert m["total_development_cost"] == pytest.approx(300)
    assert m["unlevered_npv"] == pytest.approx(150)  # discount rate is zero
    assert m["profit"] == pytest.approx(150)
    assert m["profit_on_cost"] == pytest.approx(0.5)
    assert m["equity_multiple"] == pytest.approx(1.5)
    assert m["peak_equity"] == pytest.approx(300)
    assert m["payback_month_unlevered"] == 4  # cumulative: -100 -200 -300 -150 0 150
    assert m["yield_on_cost"] is None and m["stabilised_noi"] is None
    assert res.warnings == []


def test_unsold_units_trigger_warning():
    raw = sales_project()
    raw["phases"][0]["sales"][0]["units"] = 10
    res = run_proforma(Project.from_dict(raw))
    assert any("unsold" in w for w in res.warnings)


def test_lease_project_noi_exit_value_and_yield_by_hand():
    res = run_proforma(Project.from_dict(lease_project()))
    m = res.metrics
    noi = 1000 * (120 * 0.9 - 20)  # 88,000 per year
    assert m["stabilised_noi"] == pytest.approx(noi)
    assert res.table["noi"][2] == pytest.approx(noi / 12)
    assert m["exit_value_gross"] == pytest.approx(noi / 0.08)  # 1,100,000
    assert m["total_development_cost"] == pytest.approx(800_000)
    assert m["yield_on_cost"] == pytest.approx(0.11)
    assert m["development_spread"] == pytest.approx(0.03)
    assert m["breakeven_occupancy"] == pytest.approx(20 / 120)  # opex / gross rent, no debt
    assert m["dscr_at_stabilisation"] is None
    # 24 months of income (months 2..25) plus the sale
    assert res.table["unlevered_cf"].sum() == pytest.approx(-800_000 + 24 * noi / 12 + noi / 0.08)


def test_lease_up_ramp_and_rent_growth():
    raw = lease_project()
    lease = raw["phases"][0]["leases"][0]
    lease.update({"lease_up_months": 4, "lease_up_curve": "linear", "opex_per_area_year": 0, "rent_growth": 0.12})
    res = run_proforma(Project.from_dict(raw))
    noi = res.table["noi"]
    # month 2 is the first leasing month: occupancy 0.9 * 1/4, rent grown by 1.12^(2/12)
    assert noi[2] == pytest.approx(1000 * 10 * 0.9 * 0.25 * 1.12 ** (2 / 12))
    assert noi[5] == pytest.approx(1000 * 10 * 0.9 * 1.00 * 1.12 ** (5 / 12))
    assert res.metrics["stabilisation_month"] == 5


def test_construction_loan_equity_first_and_capitalised_interest():
    raw = sales_project()
    raw["financing"] = {
        "equity_share": 0.5,
        "construction_loan": {"ltc": 0.5, "interest_rate": 0.12, "capitalise_interest": True},
    }
    res = run_proforma(Project.from_dict(raw))
    t = res.table
    # base cost 300 -> equity 150 first, then up to 150 of debt at 1% per month
    assert np.allclose(t["equity_contribution"][:2], [100, 50])
    assert np.allclose(t["construction_draw"][:2], [0, 50])
    # month 2: 1% interest on 50 is capitalised (balance 50.5), leaving 99.5 of
    # room under the 150 cap for a 100 cost -> equity covers the last 0.5
    assert t["construction_interest"][2] == pytest.approx(0.5)
    assert t["capitalised_interest"][2] == pytest.approx(0.5)
    assert t["construction_draw"][2] == pytest.approx(99.5)
    assert t["construction_balance"][2] == pytest.approx(150.0)
    assert t["levered_cf"][2] == pytest.approx(-0.5)
    # month 3: the loan is at its cap, so 1.5 interest is paid in cash from the
    # 150 sale and the remaining 148.5 repays principal
    assert t["construction_interest"][3] == pytest.approx(1.5)
    assert t["construction_repayment"][3] == pytest.approx(148.5)
    assert t["construction_balance"][-1] == pytest.approx(0.0)
    assert res.metrics["total_development_cost"] == pytest.approx(300 + t["construction_interest"].sum())


def test_levered_cash_equals_unlevered_less_interest():
    res = run_proforma(load_project(EXAMPLE))
    t = res.table
    perm_interest = t["perm_debt_service"].sum() + t["perm_payoff"].sum() - t["perm_proceeds"].sum()
    total_interest = t["construction_interest"].sum() + perm_interest
    assert t["levered_cf"].sum() == pytest.approx(t["unlevered_cf"].sum() - total_interest, rel=1e-9)
    # all debt is repaid by exit and the construction loan never exceeds its LTC cap
    assert t["construction_balance"][-1] == 0 and t["perm_balance"][-1] == 0
    cap = 0.6 * res.metrics["base_cost_excl_financing"]
    assert t["construction_balance"].max() <= cap + 1e-6
    # draws plus capitalised interest equal repayments
    assert (t["construction_draw"].sum() + t["capitalised_interest"].sum()) == pytest.approx(
        t["construction_repayment"].sum()
    )
    assert res.metrics["peak_equity"] >= 0.4 * res.metrics["base_cost_excl_financing"] - 1e-6


def test_permanent_loan_sizing_payment_and_dscr():
    raw = lease_project()
    raw["exit_month"] = 37
    raw["financing"] = {
        "equity_share": 1.0,
        "permanent_loan": {"refinance_month": 13, "ltv": 0.5, "interest_rate": 0.06, "amortisation_years": 10},
    }
    res = run_proforma(Project.from_dict(raw))
    noi = 88_000.0
    loan = 0.5 * noi / 0.08  # 550,000
    pmt = payment(loan, 0.06 / 12, 120)
    m, t = res.metrics, res.table
    assert m["permanent_loan_amount"] == pytest.approx(loan)
    assert t["perm_proceeds"][13] == pytest.approx(loan)
    assert t["perm_debt_service"][14] == pytest.approx(pmt)
    assert t["perm_balance"][14] == pytest.approx(loan - (pmt - loan * 0.005))
    assert m["dscr_at_stabilisation"] == pytest.approx(noi / (12 * pmt))
    assert m["debt_yield_at_stabilisation"] == pytest.approx(noi / loan)
    assert m["breakeven_occupancy"] == pytest.approx((20_000 + 12 * pmt) / 120_000)
    # leverage at 6% on an 11% yield must raise the equity IRR
    assert m["levered_irr"] > m["unlevered_irr"]


def test_min_dscr_caps_the_permanent_loan():
    raw = lease_project()
    raw["exit_month"] = 37
    raw["financing"] = {
        "permanent_loan": {
            "refinance_month": 13, "ltv": 0.9, "interest_rate": 0.09, "amortisation_years": 10, "min_dscr": 1.5,
        }
    }
    m = run_proforma(Project.from_dict(raw)).metrics
    assert m["permanent_loan_amount"] < 0.9 * 88_000 / 0.08
    assert m["dscr_at_stabilisation"] == pytest.approx(1.5)


def test_cost_overrun_reduces_returns():
    base = load_project(EXAMPLE)
    raw = copy.deepcopy(base.raw)
    for phase in raw["phases"]:
        phase["hard_cost"] *= 1.2
    worse = run_proforma(Project.from_dict(raw)).metrics
    good = run_proforma(base).metrics
    assert worse["levered_irr"] < good["levered_irr"]
    assert worse["unlevered_npv"] < good["unlevered_npv"]
    assert worse["peak_equity"] > good["peak_equity"]


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda r: r.update(land_cost=-1), "land_cost"),
        (lambda r: r.update(exit_month=1), "after exit_month"),
        (lambda r: r.update(typo_field=1), "unknown field"),
        (lambda r: r.update(phases=[]), "at least one phase"),
        (lambda r: r["phases"][0].update(spend_curve="bell"), "spend_curve"),
        (lambda r: r["phases"][0].update(hard_cost="lots"), "must be a number"),
        (lambda r: r.pop("discount_rate"), "missing required field 'discount_rate'"),
        (lambda r: r["phases"][0].update(leases=[{"leasable_area": 10, "rent_per_area_year": 5}]), "exit_cap_rate"),
    ],
)
def test_validation_errors_are_helpful(mutate, message):
    raw = sales_project()
    mutate(raw)
    with pytest.raises(ProjectError, match=message):
        Project.from_dict(raw)


def test_csv_and_annual_table(tmp_path):
    res = run_proforma(load_project(EXAMPLE))
    out = tmp_path / "cf.csv"
    res.to_csv(out)
    rows = out.read_text(encoding="utf-8").strip().splitlines()
    assert len(rows) == 1 + 73  # header + months 0..72
    assert rows[0].startswith("month,land_cost,hard_cost")
    labels, annual = res.annual_table(("unlevered_cf", "construction_balance"))
    assert labels == ["Y0", "Y1", "Y2", "Y3", "Y4", "Y5", "Y6"]
    assert annual[:, 0].sum() == pytest.approx(res.table["unlevered_cf"].sum())
    assert annual[2, 1] == pytest.approx(res.table["construction_balance"][24])
