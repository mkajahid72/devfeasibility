# devfeasibility

Development pro forma and financial feasibility engine for real estate and
industrial park projects.

`devfeasibility` turns a JSON description of a development project (land,
phased construction costs, unit sales, leasable area, construction and
permanent debt) into a monthly cash-flow table and a set of feasibility
metrics, and then stress-tests those metrics with sensitivity tables and
scenarios. It is a small, dependency-light Python library (NumPy only) with a
command-line interface.

Author: MKA Shahinoor Rahman Jahid

## The problem it addresses

Large development projects (industrial parks, economic zones, mixed sale and
lease estates) are often committed to on the strength of a thin feasibility
study: a single static cost-and-revenue estimate with no timing, no financing
waterfall and no downside case. Weak feasibility analysis is one of the
routes to stalled investment and underutilised land: infrastructure is built,
absorption is slower or costs are higher than the one number that was
assumed, debt cannot be serviced, and later phases never start.

This tool makes the basic discipline cheap to apply:

* put **timing** on every cost and revenue (spend curves, absorption pace,
  lease-up),
* model the **financing** explicitly (equity first, construction loan capped
  at loan-to-cost, capitalised interest, refinance into an amortising loan),
* report the **standard metrics** lenders and investors ask for, and
* show how fragile they are with **one-way, two-way and scenario** analysis.

## Install

Requires Python 3.10 or newer. The only dependency is NumPy.

```bash
git clone https://github.com/mkajahid72/devfeasibility.git
cd devfeasibility
pip install -e .
```

To run the tests: `pip install -e ".[test]"` then `python -m pytest -q`.

## Quickstart

The repository ships one example, `examples/industrial_park.json`.

> **The example is synthetic.** Every figure in it is invented to demonstrate
> the tool. It does not describe any real project, site, market or
> transaction, and its results mean nothing beyond illustrating the output.

```bash
devfeasibility run examples/industrial_park.json --csv cashflows.csv
```

Output (the last line appears only with `--csv`):

```text
Project: Illustrative Industrial Park (synthetic example)
Note: SYNTHETIC, ILLUSTRATIVE DATA ONLY. Every figure in this file is invented to demonstrate the tool; it does not describe any real project, site, market or transaction.
Horizon: 72 months | discount rate 11.00% | exit cap rate 8.00%

COSTS (USD)
  Land + hard + soft cost                 101,475,000
  Construction loan interest                7,078,670
  Total development cost (TDC)            108,553,670

REVENUE (USD)
  Net sales revenue                        56,475,043
  NOI during hold                          15,566,459
  Net exit proceeds                        83,125,015
  Profit (revenue - TDC)                   46,612,847

RETURNS
  Profit on cost                               42.94%
  Unlevered IRR (annual)                       13.35%
  Unlevered NPV                             6,438,590
  Levered (equity) IRR (annual)                15.18%
  Levered NPV                               8,151,786
  Equity multiple                               2.06x
  Peak equity requirement                  40,590,000
  Payback (unlevered)                        month 72
  Payback (levered)                          month 60

STABILISED OPERATIONS
  Stabilisation reached                      month 54
  Stabilised NOI (12 months)                6,485,520
  Yield on cost                                 5.97%
  Yield on cost net of sales                   12.45%
  Development spread vs exit cap               -2.03%
  Peak construction debt                   39,746,970
  Permanent loan amount                    49,366,467
  DSCR at stabilisation                         1.36x
  Debt yield at stabilisation                  13.14%
  Break-even occupancy                         71.41%

BREAK-EVEN (unlevered NPV = 0 at the discount rate)
  Sale price, share of base                     85.1%
  Rent, share of base                           89.6%

ANNUAL CASH FLOW (USD thousands; Y0 = land acquisition, Y1 = months 1-12; debt at year end)
Year          Land    Hard cost    Soft cost    Net sales          NOI         Exit Unlevered CF Constr. debt   Perm. debt   Levered CF
---------------------------------------------------------------------------------------------------------------------------------------
Y0          18,000            0            0            0            0            0      -18,000            0            0      -18,000
Y1               0       24,889        3,500            0            0            0      -28,389        5,820            0      -22,590
Y2               0       38,267        5,114       13,807            0            0      -29,573       37,500            0            0
Y3               0       10,344        1,361       28,234         -188            0       16,341       24,341            0            0
Y4               0            0            0       14,433        2,908            0       17,342        8,253            0            0
Y5               0            0            0            0        6,264            0        6,264            0       49,366       46,862
Y6               0            0            0            0        6,582       83,125       89,707            0            0       36,676
---------------------------------------------------------------------------------------------------------------------------------------
Total       18,000       73,500        9,975       56,475       15,566       83,125       53,692                                 42,948

Monthly cash flows written to cashflows.csv
```

Two-way sensitivity of the equity IRR and NPV to a hard-cost overrun and the
exit cap rate:

```bash
devfeasibility sensitivity examples/industrial_park.json --x hard_cost_pct --y exit_cap_rate
```

```text
Project: Illustrative Industrial Park (synthetic example)
TWO-WAY SENSITIVITY: x = hard_cost_pct (relative change in hard cost of every phase)
                     y = exit_cap_rate (exit capitalisation rate (absolute value))

Levered IRR (annual)
exit_cap_rate \ hard_cost_pct            -5.0%         +0.0%         +5.0%        +10.0%        +20.0%
7.00%                                   19.63%        18.06%        16.52%        14.99%        12.00%
7.50%                                   18.18%        16.58%        15.00%        13.44%        10.36%
8.00%                                   16.81%        15.18%        13.57%        11.97%         8.83%
8.50%                                   15.54%        13.88%        12.24%        10.61%         7.40%
9.00%                                   14.36%        12.67%        11.00%         9.34%         6.06%

Levered NPV (thousands)
exit_cap_rate \ hard_cost_pct            -5.0%         +0.0%         +5.0%        +10.0%        +20.0%
7.00%                                   17,704        14,585        11,467         8,348         2,111
7.50%                                   14,288        11,169         8,051         4,932        -1,305
8.00%                                   11,271         8,152         5,033         1,915        -4,322
8.50%                                    8,608         5,489         2,371          -747        -6,984
9.00%                                    6,242         3,123             5        -3,114        -9,351
```

Scenario comparison (the `scenarios` section of the input file):

```bash
devfeasibility scenarios examples/industrial_park.json
```

```text
Project: Illustrative Industrial Park (synthetic example)
SCENARIO COMPARISON
                                      base        downside          upside
Total development cost         108,553,670     122,351,136     104,233,156
Profit                          46,612,847      10,230,157      64,976,227
Profit on cost                      42.94%           8.36%          62.34%
Unlevered IRR                       13.35%           5.38%          17.35%
Unlevered NPV                    6,438,590     -15,960,586      17,313,209
Levered IRR                         15.18%           2.96%          20.10%
Levered NPV                      8,151,786     -13,833,820      18,882,646
Equity multiple                      2.06x           1.16x           2.53x
Peak equity                     40,590,000      44,118,000      39,708,000
Yield on cost                        5.97%           4.82%           6.58%
DSCR at stabilisation                1.36x           1.53x           1.27x
```

Other options:

```bash
# one-way table with explicit values (use "=" when the list starts with a minus sign)
devfeasibility sensitivity examples/industrial_park.json --x price_pct --x-values=-0.2,-0.1,0,0.1
# unlevered instead of equity returns
devfeasibility sensitivity examples/industrial_park.json --x rent_pct --basis unlevered
# metrics as JSON
devfeasibility run examples/industrial_park.json --json metrics.json
```

### Python API

```python
from devfeasibility import load_project, run_proforma, two_way

project = load_project("examples/industrial_park.json")
result = run_proforma(project)
print(result.metrics["levered_irr"], result.metrics["unlevered_npv"])
print(result.table["unlevered_cf"])          # NumPy array, months 0..exit_month

grid = two_way(project.raw, "hard_cost_pct", "exit_cap_rate")
print(grid.irr)                              # rows = y values, columns = x values
```

## Methods

**Timeline.** Month 0 is the land acquisition date. Construction, sales and
leasing occur in months 1 to `exit_month` (= *T*). Any income-producing
asset is sold at the end of month *T*.

**Construction cost.** A phase with cost *C* built over *n* months starting
in month *s* spends *C · w<sub>k</sub>* in its *k*-th month, where

* straight line: *w<sub>k</sub> = 1 / n*
* S-curve: *w<sub>k</sub> = F(k/n) − F((k−1)/n)* with *F(x) = 3x² − 2x³*

Hard and soft costs are multiplied by `1 + contingency_pct`.

**Unit sales.** Sales start the month after the phase completes (plus
`start_offset_months`). Each month `min(units_per_month, units remaining)`
units are sold at

    price(t) = price_per_unit × (1 + price_escalation)^(t / 12)

and revenue is net of `sales_cost_pct`. Units still unsold at month *T* earn
nothing and trigger a warning.

**Leasing.** Leasing starts the month after the phase completes (plus
`start_offset_months`). In the *k*-th leasing month, with lease-up period *L*:

    occupancy(k) = (1 − stabilised_vacancy) × G(min(k / L, 1))     G(x) = x (linear) or 3x² − 2x³ (s_curve)
    rent(t)      = rent_per_area_year / 12 × (1 + rent_growth)^(t / 12)
    opex(t)      = opex_per_area_year / 12 × (1 + opex_growth)^(t / 12)
    NOI(t)       = leasable_area × (occupancy × rent(t) − opex(t))

Operating cost is charged on the whole area from the first leasing month,
whether let or not. Growth is measured from month 0, so prices, rents and
operating costs in the file are month-0 values.

**Exit value.** `exit value = (NOI of months T+1 … T+12) / exit_cap_rate`,
less `exit_selling_cost_pct`.

**Unlevered cash flow.** `sales + NOI − land − hard − soft (+ net exit proceeds in month T)`.

**Financing waterfall** (each month):

1. Construction-loan interest accrues at `interest_rate / 12` on the opening
   balance. If `capitalise_interest` is true it is added to the balance as
   far as the cap allows; otherwise (and for any excess) it is paid in cash.
2. A cash shortfall is funded by equity until equity has contributed
   `equity_share × (land + hard + soft)`, then by loan draws until the
   balance reaches `ltc × (land + hard + soft)`, then by equity again. Only
   project costs can be drawn; cash interest is always paid by equity.
3. A cash surplus repays the construction loan first; the rest is distributed
   to equity.
4. In `refinance_month` a permanent loan of
   `ltv × (NOI of the next 12 months) / exit_cap_rate` is drawn, reduced if
   necessary so that `NOI / annual debt service ≥ min_dscr`. It repays the
   construction loan; any surplus goes to equity and any shortfall is paid by
   equity. It then amortises with the level monthly payment
   `PMT = P · i / (1 − (1 + i)^−n)`, `i = interest_rate / 12`,
   `n = 12 × amortisation_years`.
5. All remaining debt is repaid from the exit proceeds in month *T*.

The levered cash flow is equity distributions minus equity contributions.

**Metrics.**

| Metric | Definition |
| --- | --- |
| Total development cost (TDC) | land + hard + soft + all construction-loan interest |
| NPV | `Σ CF_t / (1 + r_m)^t`, with `r_m = (1 + discount_rate)^(1/12) − 1` |
| IRR | monthly rate *m* solving `Σ CF_t / (1 + m)^t = 0`, reported as `(1 + m)^12 − 1` |
| Equity multiple | total equity distributions / total equity contributions |
| Profit | net sales + NOI during hold + net exit proceeds − TDC |
| Profit on cost | profit / TDC |
| Yield on cost | stabilised NOI / TDC |
| Yield on cost net of sales | stabilised NOI / (TDC − net sales revenue); reported only when the project also sells units |
| Development spread | yield on cost − exit cap rate |
| Peak equity | largest cumulative net equity outstanding |
| DSCR at stabilisation | stabilised NOI / annual debt service (permanent loan payment × 12; interest only if just a construction loan is outstanding) |
| Debt yield | stabilised NOI / loan amount |
| Break-even occupancy | (stabilised operating cost + annual debt service) / potential gross income |
| Payback | first month in which the cumulative cash flow returns to zero or above |
| Break-even price / rent | multiple of base sale prices (or rents) at which the unlevered NPV is zero, found by bisection |

"Stabilised NOI" is the NOI of the 12 months starting in the month in which
every lease stream has finished leasing up.

**IRR root finder.** The NPV function is evaluated on a fixed grid of
monthly rates from −99.9999% to 1,000,000%; every interval where its sign
changes is refined by bisection. If the cash flows never change sign, or no
root is bracketed, the IRR is reported as `n/a` (`None`). When
non-conventional cash flows have several roots, the one closest to zero is
returned. For negative rates the function is rescaled by `(1 + m)^T` so that
long monthly series do not overflow.

**Sensitivity and scenarios.** Each case applies overrides to a copy of the
input, re-runs the whole pro forma (including the financing) and collects
the metrics. Variables:

| Variable | Meaning |
| --- | --- |
| `hard_cost_pct`, `soft_cost_pct`, `cost_pct`, `land_cost_pct` | relative change in cost (0.10 = +10%) |
| `price_pct`, `rent_pct`, `opex_pct` | relative change in sale prices, rents, operating costs |
| `absorption_pct` | relative change in sales pace |
| `vacancy_delta` | absolute shift in stabilised vacancy (0.05 = +5 points) |
| `exit_cap_rate`, `discount_rate`, `interest_rate` | absolute value of the rate (`interest_rate` is the construction loan rate) |

## Input schema

All rates are decimals per year (0.08 = 8%). Money is in any single
currency. Fields marked * are required.

**Top level**

| Field | Meaning |
| --- | --- |
| `name`, `note`, `description`, `currency` | free text |
| `land_cost` * | paid in month 0 |
| `discount_rate` * | effective annual discount rate for NPV |
| `exit_month` * | month *T* in which the analysis ends and leased assets are sold |
| `exit_cap_rate` | required if any phase has leases |
| `exit_selling_cost_pct` | share of exit value lost to selling costs (default 0) |
| `phases` * | list of phases (at least one) |
| `financing` | capital structure; omit for 100% equity |
| `scenarios` | `{name: {variable: value, ...}}` for `devfeasibility scenarios` |

**Phase**

| Field | Meaning |
| --- | --- |
| `name` | label |
| `start_month` | first construction month (default 1) |
| `construction_months` * | duration |
| `hard_cost` *, `soft_cost` | totals for the phase |
| `contingency_pct` | added to hard and soft cost (default 0) |
| `spend_curve` | `"s_curve"` (default) or `"straight_line"` |
| `sales`, `leases` | lists of revenue streams delivered by the phase |

**Sale stream:** `name`, `units` *, `price_per_unit` *, `units_per_month` *,
`price_escalation` (0), `sales_cost_pct` (0), `start_offset_months` (0;
negative values model pre-sales).

**Lease stream:** `name`, `leasable_area` *, `rent_per_area_year` *,
`lease_up_months` (12), `lease_up_curve` (`"linear"` or `"s_curve"`),
`stabilised_vacancy` (0.05), `opex_per_area_year` (0), `rent_growth` (0),
`opex_growth` (0), `start_offset_months` (0).

**Financing**

| Field | Meaning |
| --- | --- |
| `equity_share` | share of land + hard + soft cost that equity funds first (default `1 − ltc`, or 1 with no loan) |
| `construction_loan.ltc` * | maximum loan balance as a share of land + hard + soft cost |
| `construction_loan.interest_rate` * | nominal annual rate, charged monthly |
| `construction_loan.capitalise_interest` | add interest to the balance (default true) |
| `permanent_loan.refinance_month` * | must be on or after the last construction month and before `exit_month` |
| `permanent_loan.ltv` * | loan as a share of value (forward NOI / exit cap rate) |
| `permanent_loan.interest_rate` *, `permanent_loan.amortisation_years` * | loan terms |
| `permanent_loan.min_dscr` | optional debt-service-coverage constraint on loan size |

Unknown fields, missing required fields and out-of-range values are rejected
with a message that names the field.

## Limitations and assumptions

* **Not financial advice.** This is an analytical tool. Its output depends
  entirely on the inputs and on the simplifications below, and it is no
  substitute for professional valuation, legal, tax or lending advice.
* **Simplified tax treatment.** All figures are pre-tax. There is no income
  tax, VAT/sales tax, depreciation, tax incentive or holiday, duty or
  transfer tax in the model.
* **Deterministic.** Sensitivity tables and scenarios vary inputs one or two
  at a time; there is no probabilistic (Monte Carlo) analysis and no
  correlation between drivers.
* **Aggregate leasing.** Leasing is modelled as an occupancy curve on a block
  of area, not lease by lease: no rent-free periods, tenant incentives,
  lease expiries, rollover or credit loss beyond the vacancy allowance.
* **Simple debt.** One construction facility and one permanent loan; no
  fees, commitment charges, interest-rate hedging, mezzanine debt, preferred
  equity or promote/waterfall between partners. Surplus cash always sweeps
  to the construction loan before equity is paid.
* **Yield on cost for mixed projects.** Total cost includes the cost of
  units that are sold, so the plain yield on cost (and the development
  spread based on it) understates the return on the retained asset when a
  project both sells and leases. The "net of sales" yield is a rough
  correction, not an allocation of cost.
* **Exit.** A single exit date and a direct-capitalisation value; unsold
  units and land carry no residual value at exit.
* **Nominal monthly model.** Inflation is whatever the escalation and growth
  inputs imply; there is no separate real/nominal treatment and no
  multi-currency support.
* **IRR.** With cash flows that change sign more than once the IRR may not
  be unique; see the root-finder note above.
* The example data are synthetic and illustrative only.

## Repository layout

```text
src/devfeasibility/   finance.py (NPV, IRR, loans, curves), model.py (input validation),
                      proforma.py (cash flows, financing, metrics), sensitivity.py,
                      report.py (text output), cli.py
tests/                pytest suite with hand-computed reference cases
examples/             industrial_park.json (synthetic)
```

## Citation

See `CITATION.cff`.

## Licence

MIT. Copyright (c) 2026 MKA Shahinoor Rahman Jahid. See `LICENSE`.
