"""Checks of the financial mathematics against hand-computable results."""

import math

import numpy as np
import pytest

from devfeasibility.finance import (
    amortisation_schedule,
    annualise,
    irr,
    loan_from_payment,
    monthly_discount_rate,
    npv,
    payment,
    spend_curve,
)


def test_npv_by_hand():
    # -100 + 60/1.1 + 60/1.21 = 4.132231...
    assert npv(0.10, [-100, 60, 60]) == pytest.approx(-100 + 60 / 1.1 + 60 / 1.21)
    assert npv(0.10, [-100, 60, 60]) == pytest.approx(4.1322314, abs=1e-6)
    assert npv(0.0, [-100, 60, 60]) == pytest.approx(20.0)


def test_irr_textbook_cases():
    assert irr([-100, 110]) == pytest.approx(0.10, abs=1e-9)
    assert irr([-100, 0, 121]) == pytest.approx(0.10, abs=1e-9)
    # -1000 followed by 3 x 500: the annuity factor must equal 2 -> 23.3752%
    r = irr([-1000, 500, 500, 500])
    assert r == pytest.approx(0.2337519, abs=1e-6)
    assert npv(r, [-1000, 500, 500, 500]) == pytest.approx(0.0, abs=1e-6)


def test_irr_negative_return_and_total_loss():
    r = irr([-100, 50, 40])
    assert r is not None and r < 0
    assert npv(r, [-100, 50, 40]) == pytest.approx(0.0, abs=1e-7)
    # lose half the money in one period -> -50%
    assert irr([-100, 50]) == pytest.approx(-0.5, abs=1e-9)


def test_irr_without_sign_change_is_none():
    assert irr([-100, -10, -5]) is None
    assert irr([100, 10, 5]) is None
    assert irr([0, 0, 0]) is None
    assert irr([-100]) is None


def test_irr_long_monthly_series_is_stable():
    flows = [-1000.0] + [10.0] * 599 + [1010.0]  # 1% per month bond over 600 months
    assert irr(flows) == pytest.approx(0.01, abs=1e-9)


def test_irr_multiple_roots_returns_root_nearest_zero():
    # NPV = -100 + 230/(1+r) - 132/(1+r)^2 has roots at 10% and 20%
    assert irr([-100, 230, -132]) == pytest.approx(0.10, abs=1e-8)


def test_payment_formula():
    # 100,000 at 6% nominal over 30 years: the classic 599.55 per month
    assert payment(100_000, 0.06 / 12, 360) == pytest.approx(599.55, abs=0.005)
    i, n, p = 0.07 / 12, 240, 250_000.0
    assert payment(p, i, n) == pytest.approx(p * i / (1 - (1 + i) ** -n))
    assert payment(1200, 0.0, 12) == pytest.approx(100.0)
    assert loan_from_payment(payment(p, i, n), i, n) == pytest.approx(p)


def test_amortisation_schedule_repays_exactly():
    sched = amortisation_schedule(100_000, 0.06 / 12, 360)
    assert sched.shape == (360, 4)
    assert sched[0, 1] == pytest.approx(500.0)  # first month's interest
    assert sched[0, 2] == pytest.approx(599.5505 - 500.0, abs=1e-3)
    assert sched[:, 2].sum() == pytest.approx(100_000)
    assert sched[-1, 3] == pytest.approx(0.0, abs=1e-6)
    assert np.all(np.diff(sched[:, 3]) < 0)  # balance always falls


def test_spend_curves():
    flat = spend_curve(4, "straight_line")
    assert np.allclose(flat, 0.25)
    s = spend_curve(4, "s_curve")
    # F(x) = 3x^2 - 2x^3 at x = 0.25, 0.5, 0.75, 1 -> 0.15625, 0.5, 0.84375, 1
    assert np.allclose(s, [0.15625, 0.34375, 0.34375, 0.15625])
    for n in (1, 7, 18, 36):
        w = spend_curve(n, "s_curve")
        assert w.sum() == pytest.approx(1.0)
        assert np.allclose(w, w[::-1])  # symmetric
        assert np.all(w > 0)
    with pytest.raises(ValueError):
        spend_curve(6, "front_loaded")


def test_rate_conversions_round_trip():
    m = monthly_discount_rate(0.12)
    assert m == pytest.approx(1.12 ** (1 / 12) - 1)
    assert annualise(m) == pytest.approx(0.12)
    assert math.isclose(annualise(0.01), 1.01**12 - 1)
