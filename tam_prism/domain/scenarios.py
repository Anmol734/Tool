"""Low / Base / High scenarios, delta explanation and the independent Industry Benchmark.

Low/Base/High are assumption sets - not statistical confidence intervals. Scenario parameters live at
driver level (blueprint 5.3). The benchmark never uses these assumptions.
"""
from __future__ import annotations

import copy

from . import calculations as calc
from . import config

DEFAULT_ADJ = {  # relative change applied to each driver, per scenario
    "Low":  {"customers": -0.05, "penetration": -0.20, "spend": -0.12, "expenditure": -0.10,
             "category_share": -0.15, "geography_share": -0.10, "volume": -0.10, "rev_unit": -0.10},
    "Base": {},
    "High": {"customers": 0.08, "penetration": 0.20, "spend": 0.20, "expenditure": 0.10,
             "category_share": 0.15, "geography_share": 0.10, "volume": 0.10, "rev_unit": 0.10},
}
SCENARIO_NAMES = ["Low", "Base", "High"]


def default_scenarios() -> dict:
    return {
        "Low": {"adj": dict(DEFAULT_ADJ["Low"]), "inflation": None, "inflation_delta": -0.01},
        "Base": {"adj": {}, "inflation": None, "inflation_delta": 0.0},
        "High": {"adj": dict(DEFAULT_ADJ["High"]), "inflation": None, "inflation_delta": 0.01},
    }


def calculate_scenarios(model: dict, method_id: str | None = None) -> dict:
    return {name: calc.calculate(model, model["scenarios"][name], method_id) for name in SCENARIO_NAMES}


def pct_vs_base(value: float | None, base: float | None) -> float | None:
    if value is None or not base:
        return None
    return value / base - 1.0


# ---------------------------------------------------------------- benchmark
BENCHMARK_FLAGS = [("service", "Same service definition"), ("geography", "Same geography"),
                   ("segment", "Same customer segment / size bands"), ("year", "Same base year"),
                   ("revenue_definition", "Same revenue definition")]


def comparability(benchmark: dict | None) -> tuple[str, str]:
    """Direct / Partial / Not comparable, from five scope checks (section 4.5)."""
    if not benchmark or benchmark.get("value") is None:
        return "UNAVAILABLE", "Benchmark unavailable. No credible, directly sourced value was provided, so none is shown."
    flags = benchmark.get("scope", {})
    ok = sum(bool(flags.get(k)) for k, _ in BENCHMARK_FLAGS)
    gaps = [lbl.replace("Same ", "").lower() for k, lbl in BENCHMARK_FLAGS if not flags.get(k)]
    if ok == 5:
        return "DIRECT", "Same service, geography, segment, year and revenue definition."
    if ok >= 3:
        return "PARTIAL", "Differs in: " + ", ".join(gaps) + ". Keep as an external check, not the “correct” answer."
    return "NOT COMPARABLE", "Differs in: " + ", ".join(gaps) + ". Do not use for reconciliation."


# ---------------------------------------------------------------- delta explanation
def delta_explanation(model: dict, method_id: str | None = None) -> dict:
    """Which assumptions moved the Base result away from the saved baseline."""
    base_now = calc.calculate(model, model["scenarios"]["Base"], method_id)["total"]
    baseline = model.get("baseline")
    if baseline is None or base_now is None:
        return {"total_delta": None, "items": []}
    base_then = calc.calculate(model, baseline, method_id)["total"]
    if base_then is None:
        return {"total_delta": None, "items": []}
    items = []
    now = model["scenarios"]["Base"]
    keys = set(now["adj"]) | set(baseline["adj"])
    for k in sorted(keys):
        if abs(now["adj"].get(k, 0.0) - baseline["adj"].get(k, 0.0)) < 1e-12:
            continue
        probe = copy.deepcopy(baseline)
        probe["adj"][k] = now["adj"].get(k, 0.0)
        eff = calc.calculate(model, probe, method_id)["total"]
        items.append({"driver": k, "from": baseline["adj"].get(k, 0.0), "to": now["adj"].get(k, 0.0),
                      "effect": (eff - base_then) if eff is not None else None})
    if now.get("inflation") != baseline.get("inflation"):
        probe = copy.deepcopy(baseline)
        probe["inflation"] = now.get("inflation")
        eff = calc.calculate(model, probe, method_id)["total"]
        items.append({"driver": "inflation", "from": baseline.get("inflation"), "to": now.get("inflation"),
                      "effect": (eff - base_then) if eff is not None else None})
    return {"total_delta": base_now - base_then, "from": base_then, "to": base_now, "items": items}
