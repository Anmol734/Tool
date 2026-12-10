"""Single structured result payload. The executive view, exports and any AI narrative are generated
ONLY from this payload, so narrative text can never change a numeric field."""
from __future__ import annotations

from domain import calculations as calc
from domain import model as mdl
from domain import scenarios, segmentation, sensitivity, validation


def market_title(model: dict) -> str:
    m = model["market"]
    region = m.get("region") or m["country"]
    seg = m.get("segment_label") or "customers"
    short = "SMEs" if "SME" in seg else seg.split(" (")[0]
    ind = m.get("customer_industry", "")
    svc = m.get("service", "")
    svc_disp = {"IT outsourcing": "Outsourced IT services"}.get(svc, svc)
    return f"Annual {m.get('boundary', 'TAM')} — {svc_disp} for {region} {ind.lower()} {short}".replace("  ", " ")


def build(model: dict) -> dict:
    results = scenarios.calculate_scenarios(model)
    base = results["Base"]
    sens = sensitivity.one_way(model)
    gate = validation.release_gate(model)
    bench = model.get("benchmark")
    comp, comp_msg = scenarios.comparability(bench)
    bval = bench["value"] if bench and bench.get("value") is not None else None
    contrib = segmentation.contributions(base)

    decisions: list[str] = []
    ranked = sorted([c for c in contrib if c["value"] is not None], key=lambda c: -c["value"])
    if ranked and base["total"]:
        top = ranked[0]
        spec = calc.spec_for(model["method"])
        first = spec["terms"][0]["key"]
        counts = {c["unit"]: (model["evidence"].get(calc.metric_id(first, c["unit"])) or {}).get("value") for c in contrib}
        known = {k: v for k, v in counts.items() if v is not None}
        tail = ""
        if len(known) > 1 and top["unit"] in known and known[top["unit"]] == min(known.values()):
            tail = " despite low customer count"
        decisions.append(f"Most value comes from {top['unit']} ({top['share']:.0%} of base){tail}.")
    if sens:
        s0 = sens[0]
        decisions.append(f"{s0['driver']} is the strongest sensitivity driver (tested {s0['range']}).")
    if bval is not None and base["total"]:
        d = bval / base["total"] - 1
        rel = f"{abs(d):.0%} {'above' if d >= 0 else 'below'} base"
        tail = {"DIRECT": "and directly comparable", "PARTIAL": "but only partially comparable"}.get(comp, "and not comparable")
        decisions.append(f"The benchmark is {rel} {tail}.")
    else:
        decisions.append("Benchmark unavailable: no independent check is shown, and none was fabricated.")
    n_prox = len([r for r in mdl.active_records(model) if r["evidence_class"] in ("adjusted_proxy", "user_assumption") and r["value"] is not None])
    unapproved = [f for f in gate["pending"] if f["id"] == "proxy"]
    decisions.append(f"{n_prox} proxy / assumption input(s) are used; reviewer approval is required before publication."
                     if unapproved else f"{n_prox} proxy / assumption input(s) are used and approved.")

    return {
        "title": market_title(model), "market": model["market"], "method": model["method"],
        "method_label": calc.spec_for(model["method"])["label"], "formula": base["formula"],
        "formula_version": base["formula_version"], "checksum": base["checksum"],
        "results": results, "base": base["total"], "low": results["Low"]["total"], "high": results["High"]["total"],
        "benchmark": {"value": bval, "comparability": comp, "message": comp_msg, "record": bench},
        "contributions": contrib, "sensitivity": sens, "gate": gate, "decisions": decisions,
        "evidence_quality": gate["score"], "illustrative": bool(model.get("illustrative")),
        "published": model.get("published"), "missing": base["missing"], "notes": base["notes"],
    }
