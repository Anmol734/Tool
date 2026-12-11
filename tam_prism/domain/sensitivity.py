"""One-way sensitivity for the TAM engine.

Each driver is moved across a tested range while every other driver stays at Base.
The engine never invents a total: if Base cannot be calculated, sensitivity is empty.
"""
from __future__ import annotations

import copy

from . import calculations as calc


def _pct(x: float) -> str:
    return f"{x:+.0%}"


def _enrich(rows: list[dict], base_total: float) -> list[dict]:
    top = max((o["swing"] for o in rows), default=0) or 1.0
    for o in rows:
        o["base"] = base_total
        o["delta_low"] = None if o["low"] is None else o["low"] - base_total
        o["delta_high"] = None if o["high"] is None else o["high"] - base_total
        o["pct_low"] = None if o["low"] is None or not base_total else o["low"] / base_total - 1.0
        o["pct_high"] = None if o["high"] is None or not base_total else o["high"] / base_total - 1.0
        o["index"] = round(100 * o["swing"] / top)
    return sorted(rows, key=lambda o: -o["swing"])


def _probe(model: dict, base_sc: dict, key: str | None, adj: float | None, inflation: float | None,
           method_id: str) -> float | None:
    probe = copy.deepcopy(base_sc)
    if key is not None and adj is not None:
        probe["adj"][key] = adj
    if inflation is not None:
        probe["inflation"] = inflation
    return calc.calculate(model, probe, method_id)["total"]


def one_way(model: dict, method_id: str | None = None) -> list[dict]:
    """Vary each driver across the model's Low–High scenario adjustments (industry tornado)."""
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
        lo_adj = float(sc["Low"]["adj"].get(k, 0.0))
        hi_adj = float(sc["High"]["adj"].get(k, 0.0))
        low = _probe(model, base_sc, k, lo_adj, None, method_id)
        high = _probe(model, base_sc, k, hi_adj, None, method_id)
        if low is None or high is None:
            continue
        out.append({
            "driver": t["scenario_label"], "key": k, "kind": "driver",
            "low": low, "high": high, "swing": abs(high - low),
            "range": f"{_pct(lo_adj)} to {_pct(hi_adj)}",
            "lo_adj": lo_adj, "hi_adj": hi_adj,
        })
    base_infl = calc.effective_inflation(model, base_sc)
    if base_infl is not None:
        rates = [max(0.0, calc.effective_inflation(model, sc[name])) for name in ("Low", "High")]
        low = _probe(model, base_sc, None, None, rates[0], method_id)
        high = _probe(model, base_sc, None, None, rates[1], method_id)
        if low is not None and high is not None:
            out.append({
                "driver": "Inflation", "key": "inflation", "kind": "inflation",
                "low": low, "high": high, "swing": abs(high - low),
                "range": f"{rates[0]:.1%} to {rates[1]:.1%}",
                "lo_adj": rates[0], "hi_adj": rates[1],
            })
    return _enrich(out, base_total)


def equal_shock(model: dict, low_pct: float = -0.10, high_pct: float = 0.10,
                method_id: str | None = None) -> list[dict]:
    """Vary each formula driver by the same relative shock (default ±10%). Inflation is omitted."""
    method_id = method_id or model["method"]
    spec = calc.spec_for(method_id)
    base_sc = model["scenarios"]["Base"]
    base_total = calc.calculate(model, base_sc, method_id)["total"]
    if base_total is None:
        return []
    out = []
    for t in calc.active_terms(spec, model):
        k = t["scenario_key"]
        low = _probe(model, base_sc, k, float(low_pct), None, method_id)
        high = _probe(model, base_sc, k, float(high_pct), None, method_id)
        if low is None or high is None:
            continue
        out.append({
            "driver": t["scenario_label"], "key": k, "kind": "driver",
            "low": low, "high": high, "swing": abs(high - low),
            "range": f"{_pct(low_pct)} to {_pct(high_pct)}",
            "lo_adj": float(low_pct), "hi_adj": float(high_pct),
        })
    return _enrich(out, base_total)


def summary(rows: list[dict]) -> dict | None:
    """Headline facts for the UI and executive payload."""
    if not rows:
        return None
    top = rows[0]
    return {
        "base": top["base"],
        "strongest": top["driver"],
        "strongest_swing": top["swing"],
        "strongest_range": top["range"],
        "drivers": len(rows),
    }
