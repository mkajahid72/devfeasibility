"""Project definition: dataclasses and validation of the JSON input."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "ProjectError",
    "SaleStream",
    "LeaseStream",
    "Phase",
    "ConstructionLoan",
    "PermanentLoan",
    "Financing",
    "Project",
    "load_project",
]

CURVES = ("straight_line", "s_curve")
LEASE_CURVES = ("linear", "s_curve")
_REQUIRED = object()


class ProjectError(ValueError):
    """Raised when a project definition is invalid."""


def _check_keys(data: Any, allowed: tuple[str, ...], ctx: str) -> None:
    if not isinstance(data, dict):
        raise ProjectError(f"{ctx}: expected a JSON object, got {type(data).__name__}")
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ProjectError(
            f"{ctx}: unknown field(s) {unknown}; allowed fields are {sorted(allowed)}"
        )


def _num(
    data: dict,
    key: str,
    ctx: str,
    *,
    default: Any = _REQUIRED,
    lo: float | None = None,
    hi: float | None = None,
    lo_open: bool = False,
    hi_open: bool = False,
    integer: bool = False,
) -> Any:
    """Read and range-check a number from ``data``."""
    if key not in data or data[key] is None:
        if default is _REQUIRED:
            raise ProjectError(f"{ctx}: missing required field '{key}'")
        return default
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProjectError(f"{ctx}: '{key}' must be a number, got {value!r}")
    if integer:
        if float(value) != int(value):
            raise ProjectError(f"{ctx}: '{key}' must be a whole number, got {value!r}")
        value = int(value)
    else:
        value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise ProjectError(f"{ctx}: '{key}' must be finite")
    if lo is not None and (value < lo or (lo_open and value == lo)):
        raise ProjectError(f"{ctx}: '{key}' must be {'>' if lo_open else '>='} {lo}, got {value}")
    if hi is not None and (value > hi or (hi_open and value == hi)):
        raise ProjectError(f"{ctx}: '{key}' must be {'<' if hi_open else '<='} {hi}, got {value}")
    return value


def _choice(data: dict, key: str, ctx: str, options: tuple[str, ...], default: str) -> str:
    value = data.get(key, default)
    if value not in options:
        raise ProjectError(f"{ctx}: '{key}' must be one of {list(options)}, got {value!r}")
    return value


def _text(data: dict, key: str, ctx: str, default: str = "") -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise ProjectError(f"{ctx}: '{key}' must be a string")
    return value


def _list(data: dict, key: str, ctx: str) -> list:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ProjectError(f"{ctx}: '{key}' must be a list")
    return value


@dataclass(frozen=True)
class SaleStream:
    """Units sold at a steady absorption pace once the phase is complete."""

    name: str
    units: float
    price_per_unit: float
    units_per_month: float
    price_escalation: float = 0.0
    sales_cost_pct: float = 0.0
    start_offset_months: int = 0

    @classmethod
    def from_dict(cls, data: Any, ctx: str) -> "SaleStream":
        _check_keys(
            data,
            ("name", "units", "price_per_unit", "units_per_month", "price_escalation",
             "sales_cost_pct", "start_offset_months"),
            ctx,
        )
        return cls(
            name=_text(data, "name", ctx, "sales"),
            units=_num(data, "units", ctx, lo=0.0, lo_open=True),
            price_per_unit=_num(data, "price_per_unit", ctx, lo=0.0),
            units_per_month=_num(data, "units_per_month", ctx, lo=0.0, lo_open=True),
            price_escalation=_num(data, "price_escalation", ctx, default=0.0, lo=-0.5, hi=1.0),
            sales_cost_pct=_num(data, "sales_cost_pct", ctx, default=0.0, lo=0.0, hi=1.0, hi_open=True),
            start_offset_months=_num(data, "start_offset_months", ctx, default=0, integer=True),
        )


@dataclass(frozen=True)
class LeaseStream:
    """Leasable area that leases up to a stabilised occupancy."""

    name: str
    leasable_area: float
    rent_per_area_year: float
    lease_up_months: int = 12
    lease_up_curve: str = "linear"
    stabilised_vacancy: float = 0.05
    opex_per_area_year: float = 0.0
    rent_growth: float = 0.0
    opex_growth: float = 0.0
    start_offset_months: int = 0

    @classmethod
    def from_dict(cls, data: Any, ctx: str) -> "LeaseStream":
        _check_keys(
            data,
            ("name", "leasable_area", "rent_per_area_year", "lease_up_months", "lease_up_curve",
             "stabilised_vacancy", "opex_per_area_year", "rent_growth", "opex_growth",
             "start_offset_months"),
            ctx,
        )
        return cls(
            name=_text(data, "name", ctx, "lease"),
            leasable_area=_num(data, "leasable_area", ctx, lo=0.0, lo_open=True),
            rent_per_area_year=_num(data, "rent_per_area_year", ctx, lo=0.0),
            lease_up_months=_num(data, "lease_up_months", ctx, default=12, lo=0, integer=True),
            lease_up_curve=_choice(data, "lease_up_curve", ctx, LEASE_CURVES, "linear"),
            stabilised_vacancy=_num(data, "stabilised_vacancy", ctx, default=0.05, lo=0.0, hi=1.0, hi_open=True),
            opex_per_area_year=_num(data, "opex_per_area_year", ctx, default=0.0, lo=0.0),
            rent_growth=_num(data, "rent_growth", ctx, default=0.0, lo=-0.5, hi=1.0),
            opex_growth=_num(data, "opex_growth", ctx, default=0.0, lo=-0.5, hi=1.0),
            start_offset_months=_num(data, "start_offset_months", ctx, default=0, lo=0, integer=True),
        )


@dataclass(frozen=True)
class Phase:
    """One construction phase with the revenue streams it delivers."""

    name: str
    start_month: int
    construction_months: int
    hard_cost: float
    soft_cost: float = 0.0
    contingency_pct: float = 0.0
    spend_curve: str = "s_curve"
    sales: tuple[SaleStream, ...] = ()
    leases: tuple[LeaseStream, ...] = ()

    @property
    def completion_month(self) -> int:
        """Last month of construction."""
        return self.start_month + self.construction_months - 1

    @classmethod
    def from_dict(cls, data: Any, ctx: str) -> "Phase":
        _check_keys(
            data,
            ("name", "start_month", "construction_months", "hard_cost", "soft_cost",
             "contingency_pct", "spend_curve", "sales", "leases"),
            ctx,
        )
        name = _text(data, "name", ctx, ctx)
        return cls(
            name=name,
            start_month=_num(data, "start_month", ctx, default=1, lo=1, integer=True),
            construction_months=_num(data, "construction_months", ctx, lo=1, integer=True),
            hard_cost=_num(data, "hard_cost", ctx, lo=0.0),
            soft_cost=_num(data, "soft_cost", ctx, default=0.0, lo=0.0),
            contingency_pct=_num(data, "contingency_pct", ctx, default=0.0, lo=0.0, hi=1.0),
            spend_curve=_choice(data, "spend_curve", ctx, CURVES, "s_curve"),
            sales=tuple(
                SaleStream.from_dict(s, f"{ctx}.sales[{i}]")
                for i, s in enumerate(_list(data, "sales", ctx))
            ),
            leases=tuple(
                LeaseStream.from_dict(s, f"{ctx}.leases[{i}]")
                for i, s in enumerate(_list(data, "leases", ctx))
            ),
        )


@dataclass(frozen=True)
class ConstructionLoan:
    """Construction facility capped at a loan-to-cost ratio."""

    ltc: float
    interest_rate: float
    capitalise_interest: bool = True

    @classmethod
    def from_dict(cls, data: Any, ctx: str) -> "ConstructionLoan":
        _check_keys(data, ("ltc", "interest_rate", "capitalise_interest"), ctx)
        cap = data.get("capitalise_interest", True)
        if not isinstance(cap, bool):
            raise ProjectError(f"{ctx}: 'capitalise_interest' must be true or false")
        return cls(
            ltc=_num(data, "ltc", ctx, lo=0.0, lo_open=True, hi=1.0),
            interest_rate=_num(data, "interest_rate", ctx, lo=0.0, hi=1.0, hi_open=True),
            capitalise_interest=cap,
        )


@dataclass(frozen=True)
class PermanentLoan:
    """Amortising take-out loan that refinances the construction loan."""

    refinance_month: int
    ltv: float
    interest_rate: float
    amortisation_years: float
    min_dscr: float | None = None

    @classmethod
    def from_dict(cls, data: Any, ctx: str) -> "PermanentLoan":
        _check_keys(
            data, ("refinance_month", "ltv", "interest_rate", "amortisation_years", "min_dscr"), ctx
        )
        return cls(
            refinance_month=_num(data, "refinance_month", ctx, lo=1, integer=True),
            ltv=_num(data, "ltv", ctx, lo=0.0, lo_open=True, hi=1.0),
            interest_rate=_num(data, "interest_rate", ctx, lo=0.0, hi=1.0, hi_open=True),
            amortisation_years=_num(data, "amortisation_years", ctx, lo=1.0, hi=60.0),
            min_dscr=_num(data, "min_dscr", ctx, default=None, lo=0.0, lo_open=True),
        )


@dataclass(frozen=True)
class Financing:
    """Capital structure.  The default is 100% equity."""

    equity_share: float = 1.0
    construction_loan: ConstructionLoan | None = None
    permanent_loan: PermanentLoan | None = None

    @classmethod
    def from_dict(cls, data: Any, ctx: str) -> "Financing":
        _check_keys(data, ("equity_share", "construction_loan", "permanent_loan"), ctx)
        cl = data.get("construction_loan")
        pl = data.get("permanent_loan")
        loan = ConstructionLoan.from_dict(cl, f"{ctx}.construction_loan") if cl is not None else None
        default_share = 1.0 - loan.ltc if loan is not None else 1.0
        return cls(
            equity_share=_num(data, "equity_share", ctx, default=default_share, lo=0.0, hi=1.0),
            construction_loan=loan,
            permanent_loan=PermanentLoan.from_dict(pl, f"{ctx}.permanent_loan") if pl is not None else None,
        )


@dataclass(frozen=True)
class Project:
    """A complete development project definition."""

    name: str
    land_cost: float
    discount_rate: float
    exit_month: int
    phases: tuple[Phase, ...]
    exit_cap_rate: float | None = None
    exit_selling_cost_pct: float = 0.0
    financing: Financing = field(default_factory=Financing)
    currency: str = ""
    note: str = ""
    scenarios: dict[str, dict[str, float]] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def has_leases(self) -> bool:
        return any(phase.leases for phase in self.phases)

    @property
    def has_sales(self) -> bool:
        return any(phase.sales for phase in self.phases)

    @classmethod
    def from_dict(cls, data: Any) -> "Project":
        """Build and validate a project from a decoded JSON object."""
        ctx = "project"
        _check_keys(
            data,
            ("name", "note", "description", "currency", "land_cost", "discount_rate",
             "exit_cap_rate", "exit_month", "exit_selling_cost_pct", "phases", "financing",
             "scenarios"),
            ctx,
        )
        phases_raw = _list(data, "phases", ctx)
        if not phases_raw:
            raise ProjectError("project: 'phases' must contain at least one phase")
        phases = tuple(Phase.from_dict(p, f"phases[{i}]") for i, p in enumerate(phases_raw))
        exit_month = _num(data, "exit_month", ctx, lo=1, hi=1200, integer=True)
        has_leases = any(p.leases for p in phases)
        exit_cap = _num(data, "exit_cap_rate", ctx, default=None, lo=0.0, lo_open=True, hi=1.0, hi_open=True)
        if has_leases and exit_cap is None:
            raise ProjectError(
                "project: 'exit_cap_rate' is required when a phase has lease streams "
                "(it values the income-producing asset at exit)"
            )
        for phase in phases:
            if phase.completion_month > exit_month:
                raise ProjectError(
                    f"phase '{phase.name}' completes in month {phase.completion_month}, after "
                    f"exit_month {exit_month}; extend exit_month or shorten the phase"
                )
            for sale in phase.sales:
                if phase.completion_month + 1 + sale.start_offset_months < 1:
                    raise ProjectError(
                        f"phase '{phase.name}', sale stream '{sale.name}': start_offset_months "
                        "puts the first sale before month 1"
                    )
        fin_raw = data.get("financing")
        financing = Financing.from_dict(fin_raw, "financing") if fin_raw is not None else Financing()
        perm = financing.permanent_loan
        if perm is not None:
            if not has_leases:
                raise ProjectError(
                    "financing.permanent_loan: requires at least one lease stream "
                    "(the loan is sized on net operating income)"
                )
            last_completion = max(p.completion_month for p in phases)
            if perm.refinance_month < last_completion:
                raise ProjectError(
                    f"financing.permanent_loan: refinance_month {perm.refinance_month} is before "
                    f"construction completes (month {last_completion})"
                )
            if perm.refinance_month >= exit_month:
                raise ProjectError(
                    f"financing.permanent_loan: refinance_month {perm.refinance_month} must be "
                    f"before exit_month {exit_month}"
                )
        scenarios = data.get("scenarios", {})
        if not isinstance(scenarios, dict) or not all(isinstance(v, dict) for v in scenarios.values()):
            raise ProjectError("project: 'scenarios' must map scenario names to override objects")
        return cls(
            name=_text(data, "name", ctx, "Unnamed project"),
            land_cost=_num(data, "land_cost", ctx, lo=0.0),
            discount_rate=_num(data, "discount_rate", ctx, lo=0.0, hi=1.0, hi_open=True),
            exit_month=exit_month,
            phases=phases,
            exit_cap_rate=exit_cap,
            exit_selling_cost_pct=_num(data, "exit_selling_cost_pct", ctx, default=0.0, lo=0.0, hi=1.0, hi_open=True),
            financing=financing,
            currency=_text(data, "currency", ctx, ""),
            note=_text(data, "note", ctx, ""),
            scenarios=copy.deepcopy(scenarios),
            raw=copy.deepcopy(data),
        )


def load_project(path: str | Path) -> Project:
    """Load and validate a project definition from a JSON file."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProjectError(f"cannot read project file '{p}': {exc.strerror or exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProjectError(f"'{p}' is not valid JSON: {exc}") from exc
    return Project.from_dict(data)
