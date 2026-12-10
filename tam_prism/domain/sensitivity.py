"""One-way sensitivity (MVP). Each driver is moved across its own Low-High scenario range with all
other drivers held at Base. The tested range is stated next to every bar (blueprint 5.4)."""
from __future__ import annotations

import copy

from . import calculations as calc


def _pct(x: float) -> str:
    return f"{x:+.0%}"


def one_way(model: dict, method_id: str | None = None) -> list[dict]:
    method_id = method_id or model["method"]
    spec = calc.spec_for(method_id)
    sc = model["scenarios"]
    base_sc = sc["Base"]
    base_total = calc.calculate(model, base_sc, method_id)["total"]
    if base_total is None:
        return []
    out = []
    for t in calc.active_terms(spec, model):
        k = t["scenario_key"]
        lo_adj, hi_adj = sc["Low"]["adj"].get(k, 0.0), sc["High"]["adj"].get(k, 0.0)
        results = []
        for adj in (lo_adj, hi_adj):
            probe = copy.deepcopy(base_sc)
            probe["adj"][k] = adj
            results.append(calc.calculate(model, probe, method_id)["total"])
        out.append({"driver": t["scenario_label"], "low": results[0], "high": results[1],
                    "swing": abs(results[1] - results[0]), "range": f"{_pct(lo_adj)} to {_pct(hi_adj)}"})
    base_infl = calc.effective_inflation(model, base_sc)
    if base_infl is not None:
        rates = [max(0.0, calc.effective_inflation(model, sc[name])) for name in ("Low", "High")]
        results = []
        for rate in rates:
            probe = copy.deepcopy(base_sc)
            probe["inflation"] = rate
            results.append(calc.calculate(model, probe, method_id)["total"])
        out.append({"driver": "Inflation", "low": results[0], "high": results[1],
                    "swing": abs(results[1] - results[0]), "range": f"{rates[0]:.1%} to {rates[1]:.1%}"})
    top = max((o["swing"] for o in out), default=0) or 1.0
    for o in out:
        o["index"] = round(100 * o["swing"] / top)
        o["base"] = base_total
    return sorted(out, key=lambda o: -o["swing"])
