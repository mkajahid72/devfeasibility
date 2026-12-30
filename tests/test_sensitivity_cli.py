"""Sensitivity, scenario, break-even and command-line tests."""

import json
from pathlib import Path

import numpy as np
import pytest

from devfeasibility import ProjectError, breakeven_factor, compare_scenarios, evaluate, one_way, two_way
from devfeasibility.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "industrial_park.json"


@pytest.fixture(scope="module")
def raw() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def test_example_is_labelled_synthetic(raw):
    assert "SYNTHETIC" in raw["note"].upper()


def test_one_way_is_monotone_and_contains_base(raw):
    table = one_way(raw, "hard_cost_pct", [-0.1, 0.0, 0.1, 0.2])
    assert all(a > b for a, b in zip(table.irr, table.irr[1:]))
    assert all(a > b for a, b in zip(table.npv, table.npv[1:]))
    base = evaluate(raw).metrics
    assert table.irr[1] == pytest.approx(base["levered_irr"])
    assert table.npv[1] == pytest.approx(base["levered_npv"])


def test_two_way_grid_shape_and_direction(raw):
    grid = two_way(raw, "hard_cost_pct", "exit_cap_rate", [0.0, 0.1], [0.07, 0.08, 0.09], basis="unlevered")
    assert grid.irr.shape == (3, 2) and grid.npv.shape == (3, 2)
    base = evaluate(raw).metrics
    assert grid.irr[1, 0] == pytest.approx(base["unlevered_irr"])
    assert np.all(np.diff(grid.npv, axis=0) < 0)  # higher exit cap -> lower value
    assert np.all(np.diff(grid.npv, axis=1) < 0)  # higher cost -> lower value
    with pytest.raises(ProjectError):
        two_way(raw, "price_pct", "price_pct")


def test_unknown_variable_is_rejected(raw):
    with pytest.raises(ProjectError, match="unknown sensitivity variable"):
        one_way(raw, "weather_pct")


def test_scenarios_rank_as_expected(raw):
    res = compare_scenarios(raw)
    assert set(res) == {"base", "downside", "upside"}
    assert res["downside"]["levered_irr"] < res["base"]["levered_irr"] < res["upside"]["levered_irr"]
    assert res["downside"]["unlevered_npv"] < res["base"]["unlevered_npv"] < res["upside"]["unlevered_npv"]


def test_breakeven_price_zeroes_the_npv(raw):
    factor = breakeven_factor(raw, "price_pct")
    assert 0 < factor < 1  # the base case has positive NPV, so there is headroom
    at_breakeven = evaluate(raw, {"price_pct": factor - 1.0}).metrics["unlevered_npv"]
    assert abs(at_breakeven) < 1e-4 * evaluate(raw).metrics["total_development_cost"]


def test_cli_run_writes_csv_and_json(tmp_path, capsys):
    csv_path, json_path = tmp_path / "cf.csv", tmp_path / "m.json"
    code = main(["run", str(EXAMPLE), "--csv", str(csv_path), "--json", str(json_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Total development cost" in out and "Levered (equity) IRR" in out
    assert "SYNTHETIC" in out
    assert csv_path.exists()
    metrics = json.loads(json_path.read_text(encoding="utf-8"))
    assert metrics["levered_irr"] == pytest.approx(evaluate(json.loads(EXAMPLE.read_text()))
                                                    .metrics["levered_irr"])


def test_cli_sensitivity_and_scenarios(capsys):
    assert main(["sensitivity", str(EXAMPLE), "--x", "hard_cost_pct", "--y", "exit_cap_rate"]) == 0
    assert "TWO-WAY SENSITIVITY" in capsys.readouterr().out
    assert main(["sensitivity", str(EXAMPLE), "--x", "rent_pct", "--x-values=-0.1,0,0.1"]) == 0
    assert "ONE-WAY SENSITIVITY" in capsys.readouterr().out
    assert main(["scenarios", str(EXAMPLE)]) == 0
    assert "downside" in capsys.readouterr().out


def test_cli_reports_bad_input(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"name": "x", "land_cost": 1}', encoding="utf-8")
    assert main(["run", str(bad)]) == 2
    assert "error:" in capsys.readouterr().err
    assert main(["run", str(tmp_path / "missing.json")]) == 2
