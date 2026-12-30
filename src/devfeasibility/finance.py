"""Core time-value-of-money and loan mathematics.

All functions are pure and operate on per-period quantities.  Conversions
between annual and monthly rates are explicit:

* discount rates are *effective* annual rates, converted with
  ``(1 + r) ** (1 / 12) - 1``;
* loan interest rates are *nominal* annual rates compounded monthly, i.e. the
  monthly rate is ``r / 12`` (the usual lending convention).
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

__all__ = [
    "monthly_discount_rate",
    "annualise",
    "npv",
    "irr",
    "payment",
    "loan_from_payment",
    "amortisation_schedule",
    "smoothstep",
    "spend_curve",
]

# Rates (per period) at which the NPV function is sampled to bracket IRR roots.
_IRR_GRID: tuple[float, ...] = (
    -0.999999, -0.99, -0.95, -0.9, -0.75, -0.5, -0.3, -0.2, -0.1, -0.05,
    -0.02, -0.01, -0.005, -0.002, 0.0, 0.002, 0.005, 0.01, 0.02, 0.03, 0.05,
    0.075, 0.1, 0.15, 0.2, 0.3, 0.5, 0.75, 1.0, 2.0, 5.0, 10.0, 100.0,
    1.0e3, 1.0e6,
)


def monthly_discount_rate(annual_rate: float) -> float:
    """Convert an effective annual rate to the equivalent monthly rate."""
    if annual_rate <= -1.0:
        raise ValueError("annual_rate must be greater than -100%")
    return (1.0 + annual_rate) ** (1.0 / 12.0) - 1.0


def annualise(monthly_rate: float) -> float:
    """Convert a monthly rate to an effective annual rate."""
    return (1.0 + monthly_rate) ** 12 - 1.0


def npv(rate: float, cashflows: Sequence[float]) -> float:
    """Net present value of ``cashflows`` at a per-period ``rate``.

    ``cashflows[0]`` occurs at time 0 and is not discounted:
    ``NPV = sum(cf[t] / (1 + rate) ** t)``.
    """
    if rate <= -1.0:
        raise ValueError("rate must be greater than -100%")
    cf = np.asarray(cashflows, dtype=float)
    t = np.arange(cf.size)
    return float(np.sum(cf / (1.0 + rate) ** t))


def _signed_value(rate: float, cf: np.ndarray) -> float:
    """A function with the same sign and roots as NPV(rate), numerically safe.

    For negative rates the NPV is multiplied by ``(1 + rate) ** n`` (a positive
    number) so that no term overflows when ``1 + rate`` is close to zero.
    """
    n = cf.size - 1
    t = np.arange(cf.size)
    if rate >= 0.0:
        return float(np.sum(cf * (1.0 + rate) ** (-t)))
    return float(np.sum(cf * (1.0 + rate) ** (n - t)))


def irr(cashflows: Sequence[float], tol: float = 1e-12, max_iter: int = 200) -> float | None:
    """Internal rate of return per period, or ``None`` when it does not exist.

    The NPV function is sampled on a fixed grid of rates between -99.9999% and
    1,000,000% per period; every interval with a sign change is refined by
    bisection.  If several roots are found (non-conventional cash flows) the
    one closest to zero is returned.  ``None`` is returned when the cash flows
    never change sign or when no root is bracketed by the grid.
    """
    cf = np.asarray(cashflows, dtype=float)
    if cf.size < 2 or not np.all(np.isfinite(cf)):
        return None
    if not (np.any(cf > 0.0) and np.any(cf < 0.0)):
        return None

    values = [_signed_value(r, cf) for r in _IRR_GRID]
    roots: list[float] = []
    for i, (r_lo, f_lo) in enumerate(zip(_IRR_GRID, values)):
        if f_lo == 0.0:
            roots.append(r_lo)
            continue
        if i + 1 == len(_IRR_GRID):
            break
        r_hi, f_hi = _IRR_GRID[i + 1], values[i + 1]
        if f_hi == 0.0 or (f_lo > 0.0) == (f_hi > 0.0):
            continue
        lo, hi, flo = r_lo, r_hi, f_lo
        for _ in range(max_iter):
            mid = 0.5 * (lo + hi)
            fmid = _signed_value(mid, cf)
            if fmid == 0.0:
                lo = hi = mid
                break
            if (fmid > 0.0) == (flo > 0.0):
                lo, flo = mid, fmid
            else:
                hi = mid
            if hi - lo < tol:
                break
        roots.append(0.5 * (lo + hi))
    if not roots:
        return None
    return min(roots, key=abs)


def payment(principal: float, rate: float, n_periods: int) -> float:
    """Level payment that fully amortises ``principal`` over ``n_periods``.

    ``PMT = P * i / (1 - (1 + i) ** -n)``; for ``i == 0`` it is ``P / n``.
    """
    if n_periods <= 0:
        raise ValueError("n_periods must be positive")
    if rate < 0.0:
        raise ValueError("rate must be non-negative")
    if rate == 0.0:
        return principal / n_periods
    return principal * rate / (1.0 - (1.0 + rate) ** (-n_periods))


def loan_from_payment(pmt: float, rate: float, n_periods: int) -> float:
    """Principal that a level payment ``pmt`` can amortise (inverse of :func:`payment`)."""
    if n_periods <= 0:
        raise ValueError("n_periods must be positive")
    if rate == 0.0:
        return pmt * n_periods
    return pmt * (1.0 - (1.0 + rate) ** (-n_periods)) / rate


def amortisation_schedule(principal: float, rate: float, n_periods: int) -> np.ndarray:
    """Amortisation table with columns ``payment, interest, principal, balance``.

    Row ``k`` (0-based) describes payment ``k + 1``; ``balance`` is the balance
    after that payment.
    """
    pmt = payment(principal, rate, n_periods)
    out = np.zeros((n_periods, 4))
    balance = principal
    for k in range(n_periods):
        interest = balance * rate
        princ = pmt - interest
        balance -= princ
        out[k] = (pmt, interest, princ, balance)
    out[-1, 3] = 0.0 if abs(out[-1, 3]) < 1e-6 * max(1.0, abs(principal)) else out[-1, 3]
    return out


def smoothstep(x: float) -> float:
    """Cubic S-curve ``F(x) = 3x^2 - 2x^3`` on [0, 1] (clamped outside)."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def spend_curve(n_periods: int, kind: str = "s_curve") -> np.ndarray:
    """Share of a cost spent in each of ``n_periods`` periods (sums to 1).

    ``straight_line`` spreads the cost evenly.  ``s_curve`` uses the cubic
    cumulative curve ``F(x) = 3x^2 - 2x^3`` so that the share of period ``k``
    is ``F(k / n) - F((k - 1) / n)``: slow start, peak mid-way, slow finish.
    """
    if n_periods <= 0:
        raise ValueError("n_periods must be positive")
    if kind == "straight_line":
        return np.full(n_periods, 1.0 / n_periods)
    if kind == "s_curve":
        edges = np.array([smoothstep(k / n_periods) for k in range(n_periods + 1)])
        return np.diff(edges)
    raise ValueError(f"unknown curve {kind!r}; use 'straight_line' or 's_curve'")
