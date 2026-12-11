"""Deterministic TAM engine. No AI is involved anywhere in this module.

The formula shown in the UI is generated from the same method spec that this module executes
(blueprint 4.4: one versioned specification, not one formula for display and another for code).
"""
from __future__ import annotations

import hashlib
import json

from . import config

MARKET_UNIT = "market"


def spec_for(method_id: str) -> dict:
    return config.methods()[method_id]


def active_terms(spec: dict, model: dict) -> list[dict]:
    """Terms actually executed. Optional penetration is dropped when the boundary is not adopter-limited."""
    out = []
    for t in spec["terms"]:
        if t.get("optional") and not model.get("apply_penetration", True):
            continue
        out.append(t)
    return out


def units_for(spec: dict, model: dict) -> list[str]:
    return [s["name"] for s in model["segments"]] if spec["aggregation"] == "segments" else [MARKET_UNIT]


def metric_id(term_key: str, unit: str) -> str:
    return f"{term_key}|{unit}"


def formula_text(spec: dict, model: dict) -> str:
    """Generated from the spec - the single source of truth for the formula."""
    terms = " × ".join(t["long"] for t in active_terms(spec, model))
    boundary = model["market"].get("boundary", "TAM")
    base = f"Σ ({terms})" if spec["aggregation"] == "segments" else terms
    if boundary == "SOM":
        return f"SOM = ({base}) × obtainable share"
    return f"{boundary} = {base}"


def effective_inflation(model: dict, scenario: dict) -> float | None:
    """Annual inflation used to restate older monetary inputs to the base year."""
    if scenario.get("inflation") is not None:
        return float(scenario["inflation"])
    rec = model["evidence"].get(metric_id("inflation", MARKET_UNIT))
    if rec is None or rec["value"] is None:
        return None
    return float(rec["value"]) / 100.0 + float(scenario.get("inflation_delta", 0.0))


def fx_rate(model: dict) -> float | None:
    """Local currency units per USD. 1.0 when the reporting currency is USD."""
    if model["market"].get("currency", "USD") == "USD":
        return 1.0
    rec = model["evidence"].get(metric_id("fx", MARKET_UNIT))
    if rec is None or rec["value"] is None or rec.get("fx_for") != model["market"]["currency"]:
        return None  # a rate collected for another currency is never reused
    return float(rec["value"])


def calculate(model: dict, scenario: dict, method_id: str | None = None) -> dict:
    """Run one method under one scenario.

    Returns line items, total (None if any required input is missing), audit notes and a checksum.
    A missing input leaves the affected line result as None. It never becomes zero.
    """
    method_id = method_id or model["method"]
    spec = spec_for(method_id)
    terms = active_terms(spec, model)
    year = int(model["market"]["year"])
    boundary = model["market"].get("boundary", "TAM")
    infl = effective_inflation(model, scenario)
    fx = fx_rate(model)
    adj = scenario.get("adj", {})
    share_rec = model["evidence"].get(metric_id("obtainable_share", MARKET_UNIT)) if boundary == "SOM" else None
    share = None if share_rec is None or share_rec.get("value") is None else min(1.0, max(0.0, float(share_rec["value"])))
    rows, missing, inflated, fx_used = [], [], 0, False

    for unit in units_for(spec, model):
        vals, res, row_missing = {}, 1.0, []
        for t in terms:
            rec = model["evidence"].get(metric_id(t["key"], unit))
            if rec is None or rec["value"] is None:
                row_missing.append(f"{t['label']} [{unit}]")
                vals[t["key"]] = {"raw": None, "adjusted": None, "factor": None}
                continue
            raw = float(rec["value"])
            factor = 1.0 + float(adj.get(t["scenario_key"], 0.0))
            adjusted = raw * factor
            if t.get("monetary"):
                if rec.get("currency", "USD") == "USD" and model["market"].get("currency", "USD") != "USD":
                    if fx is None:
                        row_missing.append(f"Exchange rate (USD → {model['market']['currency']})")
                        vals[t["key"]] = {"raw": raw, "adjusted": None, "factor": factor}
                        continue
                    adjusted *= fx
                    fx_used = True
                gap = year - int(rec.get("data_year") or year)
                if gap > 0 and infl is not None:
                    adjusted *= (1.0 + infl) ** gap
                    inflated += 1
                elif gap > 0 and infl is None:
                    row_missing.append(f"Inflation index (needed to restate {rec['data_year']} to {year})")
            if t.get("cap") is not None:
                adjusted = min(adjusted, float(t["cap"]))
            vals[t["key"]] = {"raw": raw, "adjusted": adjusted, "factor": factor}
            res *= adjusted
        if boundary == "SOM" and not row_missing:
            if share is None:
                row_missing.append("Obtainable share [market]")
            else:
                vals["obtainable_share"] = {"raw": share, "adjusted": share, "factor": 1.0}
                res *= share
        if row_missing:
            missing.extend(row_missing)
            rows.append({"unit": unit, "terms": vals, "result": None})
        else:
            rows.append({"unit": unit, "terms": vals, "result": res})

    total = None if missing or any(r["result"] is None for r in rows) else sum(r["result"] for r in rows)
    notes = []
    if spec.get("standard"):
        notes.append(spec["standard"])
    notes += ["Original units preserved", "Annualization explicit: every input is per year"]
    if boundary == "SOM" and share is not None:
        notes.append(f"SOM = sized market × obtainable share ({share:.0%}). The share is a saved input.")
    if inflated:
        notes.append(f"{inflated} monetary input(s) restated to {year} at {infl:.1%} inflation")
    if fx_used:
        notes.append(f"USD inputs converted at {fx:,.4f} {model['market']['currency']}/USD")
    if not model.get("apply_penetration", True) and spec["aggregation"] == "segments" \
            and any(t.get("optional") for t in spec["terms"]):
        notes.append("Penetration not applied: boundary is all eligible customers")
    if model["market"].get("boundary", "TAM") == "TAM":
        notes.append("No market-share (SOM) assumption included")
    notes.append("Rounding only in display")

    payload = {"method": method_id, "formula_version": spec["formula_version"],
               "rows": [{"unit": r["unit"], "v": {k: v["adjusted"] for k, v in r["terms"].items()}} for r in rows],
               "total": total}
    checksum = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return {"method": method_id, "formula": formula_text(spec, model), "formula_version": spec["formula_version"],
            "terms": [t["key"] for t in terms], "rows": rows, "total": total,
            "missing": sorted(set(missing)), "notes": notes, "checksum": checksum, "inflation": infl}


def money(x: float | None, digits: int = 1) -> str:
    """Display formatting only. Calculation precision is untouched."""
    if x is None:
        return "n/a"
    a = abs(x)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= div:
            v = x / div
            return f"${v:,.{digits if suf != 'B' else 2}f}{suf}"
    return f"${x:,.0f}"
