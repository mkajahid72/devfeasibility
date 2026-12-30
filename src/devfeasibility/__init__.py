"""devfeasibility: development pro forma and financial feasibility engine.

Typical use::

    from devfeasibility import load_project, run_proforma

    result = run_proforma(load_project("examples/industrial_park.json"))
    print(result.metrics["levered_irr"])
"""

from .finance import amortisation_schedule, irr, npv, payment, spend_curve
from .model import Project, ProjectError, load_project
from .proforma import ProFormaResult, run_proforma
from .sensitivity import breakeven_factor, compare_scenarios, evaluate, one_way, two_way

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "Project",
    "ProjectError",
    "ProFormaResult",
    "load_project",
    "run_proforma",
    "npv",
    "irr",
    "payment",
    "amortisation_schedule",
    "spend_curve",
    "evaluate",
    "one_way",
    "two_way",
    "compare_scenarios",
    "breakeven_factor",
]
