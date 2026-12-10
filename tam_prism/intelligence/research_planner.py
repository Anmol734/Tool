"""Turns the selected method into a research task queue (not a generic checklist) and routes each
metric to preferred source families by geography (blueprint 6.1)."""
from __future__ import annotations

from domain import calculations as calc
from domain import config
from domain import model as mdl
from domain.evidence import EVIDENCE_CLASSES, family_status


def route_for(market: dict) -> dict:
    c = config.geographies()["countries"].get(market["country"], {})
    return config.source_routes().get(c.get("route", "global"), config.source_routes()["global"])


def preview_items(model: dict) -> list[dict]:
    """Panel 1: 'Research plan preview' - inputs needed for the selected method."""
    spec = calc.spec_for(model["method"])
    route = route_for(model["market"])
    ind = model["market"].get("customer_industry") or "target"
    seg = "SMEs" if "SME" in (model["market"].get("segment_label") or "") else "customers"
    items = []
    for t in calc.active_terms(spec, model):
        title = t["family"]
        if t["key"] == "eligible_customers":
            title = f"Eligible {ind.lower()} {seg}"
        hint = t["source_hint"]
        if t["key"] == "eligible_customers" and route["label"] == "United States":
            hint = "Government business counts (Census CBP)"
        items.append({"title": title, "hint": hint})
    items.append({"title": "FX & inflation", "hint": "Official dated series"})
    return items


def build_plan(model: dict) -> list[dict]:
    """Panel 2: research queue, one task per input family."""
    spec = calc.spec_for(model["method"])
    route = route_for(model["market"])
    units = calc.units_for(spec, model)
    tasks = []
    for t in calc.active_terms(spec, model):
        recs = [model["evidence"][calc.metric_id(t["key"], u)] for u in units if calc.metric_id(t["key"], u) in model["evidence"]]
        best = t["source_hint"]
        if t["key"] == "eligible_customers" and route["label"] == "United States":
            best = "US Census CBP"
        tasks.append({"id": t["key"], "title": t["family"], "best_source": best, "records": recs})
    infl = [model["evidence"][calc.metric_id("inflation", calc.MARKET_UNIT)]]
    fx = [model["evidence"][calc.metric_id("fx", calc.MARKET_UNIT)]]
    tasks.append({"id": "inflation", "title": "Inflation index", "best_source": "Official CPI series", "records": infl})
    tasks.append({"id": "fx", "title": "Exchange rate", "best_source": "Central bank / IMF", "records": fx})
    for tk in tasks:
        tk["status"], tk["quality"] = family_status(tk["records"])
    return tasks


def ladder() -> list[tuple[str, str]]:
    return [(c["label"], k) for k, c in sorted(EVIDENCE_CLASSES.items(), key=lambda kv: kv[1]["rank"])]
