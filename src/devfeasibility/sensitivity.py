"""Sensitivity tables, scenario comparison and break-even analysis.

Every analysis works the same way: a set of *overrides* (variable name ->
value) is applied to a copy of the raw project definition, the pro forma is
re-run, and the metrics are collected.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .model import Project, ProjectError
from .proforma import ProFormaResult, run_proforma

__all__ = [
    "VARIABLES",
    "apply_overrides",
    "evaluate",
    "default_values",
    "OneWayTable",
    "TwoWayGrid",
    "one_way",
    "two_way",
    "compare_scenarios",
    "breakeven_factor",
]


def _scale_phase(field: str) -> Callable[[dict, float], None]:
    def apply(raw: dict, value: float) -> None:
        for phase in raw["phases"]:
            if field in phase:
                phase[field] = phase[field] * (1.0 + value)

    return apply


def _scale_stream(kind: str, field: str) -> Callable[[dict, float], None]:
    def apply(raw: dict, value: float) -> None:
        for phase in raw["phases"]:
            for stream in phase.get(kind, []):
                if field in stream:
                    stream[field] = stream[field] * (1.0 + value)

    return apply


def _cost_pct(raw: dict, value: float) -> None:
    _scale_phase("hard_cost")(raw, value)
    _scale_phase("soft_cost")(raw, value)


def _land_pct(raw: dict, value: float) -> None:
    raw["land_cost"] = raw["land_cost"] * (1.0 + value)


def _set_top(field: str) -> Callable[[dict, float], None]:
    def apply(raw: dict, value: float) -> None:
        raw[field] = value

    return apply


def _interest_rate(raw: dict, value: float) -> None:
    loan = (raw.get("financing") or {}).get("construction_loan")
    if loan is None:
        raise ProjectError("variable 'interest_rate' needs financing.construction_loan in the project")
    loan["interest_rate"] = value


def _vacancy_delta(raw: dict, value: float) -> None:
    for phase in raw["phases"]:
        for lease in phase.get("leases", []):
            lease["stabilised_vacancy"] = lease.get("stabilised_vacancy", 0.05) + value


#: Supported override variables: name -> (kind, description, apply function).
#: ``kind`` is ``"pct"`` for relative changes (0.10 = +10%) and ``"abs"`` for
#: absolute values or absolute shifts.
VARIABLES: dict[str, tuple[str, str, Callable[[dict, float], None]]] = {
    "hard_cost_pct": ("pct", "relative change in hard cost of every phase", _scale_phase("hard_cost")),
    "soft_cost_pct": ("pct", "relative change in soft cost of every phase", _scale_phase("soft_cost")),
    "cost_pct": ("pct", "relative change in hard and soft cost of every phase", _cost_pct),
    "land_cost_pct": ("pct", "relative change in land cost", _land_pct),
    "price_pct": ("pct", "relative change in every unit sale price", _scale_stream("sales", "price_per_unit")),
    "absorption_pct": ("pct", "relative change in every sales pace (units per month)", _scale_stream("sales", "units_per_month")),
    "rent_pct": ("pct", "relative change in every rent", _scale_stream("leases", "rent_per_area_year")),
    "opex_pct": ("pct", "relative change in every operating cost", _scale_stream("leases", "opex_per_area_year")),
    "vacancy_delta": ("abs", "absolute shift in stabilised vacancy (0.05 = +5 points)", _vacancy_delta),
    "exit_cap_rate": ("abs", "exit capitalisation rate (absolute value)", _set_top("exit_cap_rate")),
    "discount_rate": ("abs", "annual discount rate (absolute value)", _set_top("discount_rate")),
    "interest_rate": ("abs", "construction loan interest rate (absolute value)", _interest_rate),
}

_PCT_STEPS = (-0.10, -0.05, 0.0, 0.05, 0.10)
_COST_STEPS = (-0.05, 0.0, 0.05, 0.10, 0.20)
_RATE_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)


def apply_overrides(raw: Mapping[str, Any], overrides: Mapping[str, float]) -> dict[str, Any]:
    """Return a deep copy of ``raw`` with ``overrides`` applied."""
    out = copy.deepcopy(dict(raw))
    for name, value in overrides.items():
        if name not in VARIABLES:
            raise ProjectError(
                f"unknown sensitivity variable '{name}'; choose from {sorted(VARIABLES)}"
            )
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProjectError(f"override '{name}' must be a number, got {value!r}")
        VARIABLES[name][2](out, float(value))
    return out


def evaluate(raw: Mapping[str, Any], overrides: Mapping[str, float] | None = None) -> ProFormaResult:
    """Run the pro forma for ``raw`` with optional ``overrides``."""
    return run_proforma(Project.from_dict(apply_overrides(raw, overrides or {})))


def default_values(raw: Mapping[str, Any], variable: str) -> list[float]:
    """Sensible default test values for ``variable`` centred on the base case."""
    if variable not in VARIABLES:
        raise ProjectError(f"unknown sensitivity variable '{variable}'; choose from {sorted(VARIABLES)}")
    kind = VARIABLES[variable][0]
    if kind == "pct":
        steps = _COST_STEPS if "cost" in variable else _PCT_STEPS
        return list(steps)
    if variable == "vacancy_delta":
        return [0.0, 0.025, 0.05, 0.10]
    if variable == "interest_rate":
        base = ((raw.get("financing") or {}).get("construction_loan") or {}).get("interest_rate")
    else:
        base = raw.get(variable)
    if base is None:
        raise ProjectError(f"variable '{variable}' has no base value in this project")
    return [round(base + step, 6) for step in _RATE_STEPS if base + step > 0]


def _basis_keys(basis: str) -> tuple[str, str]:
    if basis not in ("levered", "unlevered"):
        raise ProjectError("basis must be 'levered' or 'unlevered'")
    return f"{basis}_irr", f"{basis}_npv"


@dataclass
class OneWayTable:
    """IRR and NPV for a range of values of one variable."""

    variable: str
    values: list[float]
    irr: list[float | None]
    npv: list[float]
    basis: str


@dataclass
class TwoWayGrid:
    """IRR and NPV grids; ``irr[i, j]`` is for ``y_values[i]`` and ``x_values[j]``."""

    x: str
    y: str
    x_values: list[float]
    y_values: list[float]
    irr: np.ndarray
    npv: np.ndarray
    basis: str


def one_way(
    raw: Mapping[str, Any], variable: str, values: Sequence[float] | None = None, basis: str = "levered"
) -> OneWayTable:
    """One-way sensitivity of IRR and NPV to ``variable``."""
    irr_key, npv_key = _basis_keys(basis)
    vals = list(values) if values is not None else default_values(raw, variable)
    irrs: list[float | None] = []
    npvs: list[float] = []
    for v in vals:
        metrics = evaluate(raw, {variable: v}).metrics
        irrs.append(metrics[irr_key])
        npvs.append(float(metrics[npv_key]))  # type: ignore[arg-type]
    return OneWayTable(variable, vals, irrs, npvs, basis)


def two_way(
    raw: Mapping[str, Any],
    x: str,
    y: str,
    x_values: Sequence[float] | None = None,
    y_values: Sequence[float] | None = None,
    basis: str = "levered",
) -> TwoWayGrid:
    """Two-way sensitivity grid of IRR and NPV to variables ``x`` and ``y``."""
    if x == y:
        raise ProjectError("the x and y variables must be different")
    irr_key, npv_key = _basis_keys(basis)
    xs = list(x_values) if x_values is not None else default_values(raw, x)
    ys = list(y_values) if y_values is not None else default_values(raw, y)
    irr_grid = np.full((len(ys), len(xs)), np.nan)
    npv_grid = np.zeros((len(ys), len(xs)))
    for i, yv in enumerate(ys):
        for j, xv in enumerate(xs):
            metrics = evaluate(raw, {x: xv, y: yv}).metrics
            if metrics[irr_key] is not None:
                irr_grid[i, j] = metrics[irr_key]
            npv_grid[i, j] = metrics[npv_key]
    return TwoWayGrid(x, y, xs, ys, irr_grid, npv_grid, basis)


def compare_scenarios(
    raw: Mapping[str, Any], scenarios: Mapping[str, Mapping[str, float]] | None = None
) -> dict[str, dict[str, float | None]]:
    """Metrics for the base case and each named scenario.

    ``scenarios`` maps a name to an override object; by default the
    ``"scenarios"`` section of the project file is used.
    """
    scen = scenarios if scenarios is not None else raw.get("scenarios", {})
    out: dict[str, dict[str, float | None]] = {"base": evaluate(raw).metrics}
    for name, overrides in scen.items():
        if name == "base":
            raise ProjectError("'base' is reserved for the unmodified project; rename the scenario")
        out[name] = evaluate(raw, overrides).metrics
    return out


def breakeven_factor(
    raw: Mapping[str, Any], variable: str = "price_pct", metric: str = "unlevered_npv", tol: float = 1e-6
) -> float | None:
    """Multiple of base prices (or rents) at which ``metric`` is zero.

    ``variable`` is ``"price_pct"`` (unit sale prices) or ``"rent_pct"``.  A
    result of 0.85 means prices can fall 15% before the NPV at the project
    discount rate turns negative.  Returns ``None`` when no factor between 0
    and 5 achieves break-even.
    """
    if variable not in ("price_pct", "rent_pct"):
        raise ProjectError("breakeven variable must be 'price_pct' or 'rent_pct'")

    def value(factor: float) -> float:
        return float(evaluate(raw, {variable: factor - 1.0}).metrics[metric])  # type: ignore[arg-type]

    lo, hi = 0.0, 5.0
    f_lo, f_hi = value(lo), value(hi)
    if f_lo >= 0.0:
        return 0.0
    if f_hi < 0.0:
        return None
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if value(mid) >= 0.0:
            hi = mid
        else:
            lo = mid
        if hi - lo < tol:
            break
    return 0.5 * (lo + hi)
