"""The model object (plain dict, JSON-serialisable) plus the demo pack and definition-quality checks."""
from __future__ import annotations

import copy
import datetime as dt

from . import calculations as calc
from . import config, scenarios
from .evidence import make_record

DEMO_BRIEF = "Size annual outsourced IT services for healthcare SMEs in California, base year 2026."


def new_market(**kw) -> dict:
    m = {"brief": "", "service": "", "customer_industry": "", "country": "", "region": "",
         "segment_label": "", "year": dt.date.today().year, "currency": "USD", "boundary": "TAM", "method_choice": "auto"}
    m.update(kw)
    return m


def new_direction() -> dict:
    """Optional steering for Ollama. Empty means 'no extra direction', not 'invent the inputs'."""
    return {"links": "", "industries": "", "focus": "", "notes": ""}


def new_model() -> dict:
    model = {
        "market": new_market(), "method": "bottom_up", "apply_penetration": True,
        "segments": [], "overlap": {"cross_membership_pct": 0.0, "threshold_pct": 3.0, "dedup_rule": "", "parent_universe": None},
        "evidence": {}, "scenarios": scenarios.default_scenarios(), "baseline": None, "benchmark": None,
        "acks": {}, "published": None, "illustrative": False, "classification": {}, "log": [],
        "direction": new_direction(),
    }
    ensure_slots(model)
    model["baseline"] = copy.deepcopy(model["scenarios"]["Base"])
    return model


def region_fit(model: dict) -> str:
    return "exact" if model["market"].get("region") else "exact"


def geo_label(market: dict) -> str:
    return f"{market['country']} > {market['region']}" if market.get("region") else market["country"]


def ensure_slots(model: dict) -> None:
    """Create an explicit MISSING record for every input the selected method needs (missing is not zero)."""
    spec = calc.spec_for(model["method"])
    geo = geo_label(model["market"])
    for unit in calc.units_for(spec, model):
        for t in calc.active_terms(spec, model):
            mid = calc.metric_id(t["key"], unit)
            if mid not in model["evidence"]:
                model["evidence"][mid] = make_record(
                    mid, t["key"], t["label"], None, t["unit"], segment=unit, geography=geo,
                    currency=model["market"]["currency"] if t.get("monetary") else "", data_year=None)
    mid = calc.metric_id("inflation", calc.MARKET_UNIT)
    if mid not in model["evidence"]:
        model["evidence"][mid] = make_record(mid, "inflation", "Inflation index", None, "% per year",
                                             geography=model["market"]["country"], currency="")
    mid = calc.metric_id("fx", calc.MARKET_UNIT)
    cur = model["market"]["currency"]
    if mid in model["evidence"] and model["evidence"][mid].get("fx_for") != cur:
        del model["evidence"][mid]  # an FX rate is only valid for the currency it was collected for
    if mid not in model["evidence"]:
        usd = cur == "USD"
        rec = make_record(
            mid, "fx", "Exchange rate", 1.0 if usd else None, "local currency per USD", currency="",
            geography="n/a", evidence_class="official_statistic", data_year=model["market"]["year"] if usd else None,
            publisher="n/a: reporting currency is USD" if usd else "", extraction_note="No conversion needed." if usd else "",
            review_status="approved" if usd else "pending")
        rec["fx_for"] = cur
        model["evidence"][mid] = rec
    if model["market"].get("boundary") == "SOM":
        mid = calc.metric_id("obtainable_share", calc.MARKET_UNIT)
        if mid not in model["evidence"]:
            model["evidence"][mid] = make_record(
                mid, "obtainable_share", "Obtainable share", None, "share",
                geography=geo, currency="",
                extraction_note="Share of the sized market this offer can capture. Required only for SOM.")


def scope_sig(market: dict, metric: str) -> str:
    """The scope a value was collected for. Re-scoping makes only values with a different signature stale."""
    if metric == "fx":
        return ""
    if metric == "inflation":
        return market["country"]
    return f"{market.get('service', '')}|{market.get('customer_industry', '')}|{market.get('segment_label', '')}|{geo_label(market)}"


def stamp(model: dict, rec: dict) -> dict:
    rec["scope_sig"] = scope_sig(model["market"], rec["metric"])
    return rec


def is_stale(model: dict, rec: dict) -> bool:
    return rec["value"] is not None and bool(rec.get("scope_sig")) and rec["scope_sig"] != scope_sig(model["market"], rec["metric"])


def mark_stale(model: dict, changed: list[str]) -> list[str]:
    """Dependency map (blueprint 4.1): a re-scope invalidates only the evidence it affects."""
    if "currency" in changed:
        model["evidence"].pop(calc.metric_id("fx", calc.MARKET_UNIT), None)
    return [mid for mid, r in model["evidence"].items() if is_stale(model, r)]


def required_for_model(model: dict) -> list[str]:
    spec = calc.spec_for(model["method"])
    ids = [calc.metric_id(t["key"], u) for u in calc.units_for(spec, model) for t in calc.active_terms(spec, model)]
    if model["market"].get("boundary") == "SOM":
        ids.append(calc.metric_id("obtainable_share", calc.MARKET_UNIT))
    return ids + [calc.metric_id("inflation", calc.MARKET_UNIT), calc.metric_id("fx", calc.MARKET_UNIT)]


def active_records(model: dict) -> list[dict]:
    return [model["evidence"][i] for i in required_for_model(model) if i in model["evidence"]]


def add_segment(model: dict, name: str, population: float | None, spend: float | None,
                penetration: float | None = None, band: tuple | None = None, definition: str = "") -> None:
    geo = geo_label(model["market"])
    model["segments"].append({"name": name, "definition": definition or "Distinct size band; one customer assigned once",
                              "band_min": band[0] if band else None, "band_max": band[1] if band else None})
    spec = calc.spec_for(model["method"])
    vals = {"eligible_customers": population, "addressable_volume": population, "penetration": penetration,
            "annual_spend": spend, "revenue_per_unit": spend}
    for t in calc.active_terms(spec, model):
        mid = calc.metric_id(t["key"], name)
        v = vals.get(t["key"])
        cls = "user_assumption"
        model["evidence"][mid] = stamp(model, make_record(
            mid, t["key"], t["label"], v, t["unit"], segment=name, geography=geo,
            currency=model["market"]["currency"] if t.get("monetary") else "",
            data_year=model["market"]["year"] if v is not None else None, evidence_class=cls,
            extraction_note="User-entered value. Replace with a sourced value in AI Research." if v is not None else ""))


def remove_segment(model: dict, name: str) -> None:
    model["segments"] = [s for s in model["segments"] if s["name"] != name]
    for k in [k for k in model["evidence"] if k.endswith(f"|{name}")]:
        del model["evidence"][k]


# ---------------------------------------------------------------- demo pack (ILLUSTRATIVE, mirrors blueprint mockup)
def demo_model() -> dict:
    """Synthetic numbers copied from the blueprint mockups. Flagged illustrative everywhere they appear."""
    model = new_model()
    model["market"] = new_market(
        brief=DEMO_BRIEF, service="IT outsourcing", customer_industry="Healthcare", country="United States",
        region="California", segment_label="SMEs (10-249 employees)", year=2026, currency="USD", boundary="TAM",
        method_choice="auto")
    model["method"] = "bottom_up"
    model["illustrative"] = True
    model["segments"] = []
    model["evidence"] = {}
    geo = geo_label(model["market"])
    pub = "Illustrative demo value (synthetic)"
    rows = [
        # name, band, customers, pen, spend, (class customers, pen, spend), geo_fit pen
        ("Small clinics", (10, 49), 18400, 0.28, 34000, ("official_statistic", "association_survey", "association_survey")),
        ("Mid-size providers", (50, 99), 4650, 0.41, 112000, ("official_statistic", "adjusted_proxy", "association_survey")),
        ("Large systems", (100, 249), 620, 0.76, 680000, ("official_statistic", "adjusted_proxy", "adjusted_proxy")),
    ]
    for name, band, cust, pen, spend, (c1, c2, c3) in rows:
        model["segments"].append({"name": name, "definition": "Distinct size band; one customer assigned once",
                                  "band_min": band[0], "band_max": band[1]})
        for key, label, val, unit, cls, cur in (
                ("eligible_customers", "Customers", cust, "establishments", c1, ""),
                ("penetration", "Penetration", pen, "share", c2, ""),
                ("annual_spend", "Spend", spend, "USD/customer/year", c3, "USD")):
            mid = calc.metric_id(key, name)
            weak = cls == "adjusted_proxy"
            model["evidence"][mid] = stamp(model, make_record(
                mid, key, label, val, unit, segment=name, currency=cur, geography=geo,
                scope=f"Healthcare, {band[0]}-{band[1]} employees", data_year=2026 if key == "annual_spend" else 2025,
                publication_date="", publisher=pub, url="", evidence_class=cls,
                extraction_note="Synthetic value from the blueprint mockup. Replace with a verified source.",
                transformations=["survey × SME mix factor", "national → state adjustment"] if weak else ["industry_filter", "size_band_filter"],
                review_status="pending" if weak else "approved",
                geo_fit="broad" if weak else ("constituent" if cls == "association_survey" else "exact"),
                method_fit="derived" if weak else "direct", illustrative=True))
    mid = calc.metric_id("inflation", calc.MARKET_UNIT)
    model["evidence"][mid] = stamp(model, make_record(
        mid, "inflation", "Inflation index", 3.1, "% per year", geography="United States", currency="", data_year=2025,
        publisher=pub, evidence_class="official_statistic", extraction_note="Placeholder. Click Refresh research to pull the live World Bank CPI series.",
        illustrative=True, review_status="approved", method_fit="direct"))
    mid = calc.metric_id("fx", calc.MARKET_UNIT)
    model["evidence"][mid] = make_record(
        mid, "fx", "Exchange rate", 1.0, "local currency per USD", geography="n/a", currency="", data_year=2026,
        publisher="n/a: reporting currency is USD", evidence_class="official_statistic",
        extraction_note="No conversion needed.", review_status="approved")
    model["evidence"][mid]["fx_for"] = "USD"
    model["overlap"] = {"cross_membership_pct": 2.1, "threshold_pct": 3.0, "dedup_rule": "", "parent_universe": 23670}
    model["benchmark"] = {
        "value": 754e6, "unit": "USD/year", "publisher": "Illustrative demo benchmark (synthetic)", "url": "",
        "publication_date": "", "data_year": 2026, "scope": {"service": True, "geography": True, "segment": False,
                                                              "year": True, "revenue_definition": True},
        "note": "Same service and geography; broader customer size bands.", "illustrative": True}
    model["scenarios"] = scenarios.default_scenarios()
    model["baseline"] = copy.deepcopy(model["scenarios"]["Base"])
    model["classification"] = {}
    return model
