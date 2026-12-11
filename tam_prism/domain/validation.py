"""Validation rules, evidence-quality score and the release gate (blueprint sections 4.6 and 8)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json

from . import calculations as calc
from . import model as mdl
from . import scenarios, segmentation
from .evidence import EVIDENCE_CLASSES, WEAK_CLASSES, evidence_quality

PASS, REVIEW, BLOCKER = "PASS", "REVIEW", "BLOCKER"


def _blocks_completion(model: dict, rec: dict) -> bool:
    """Inflation is required only to restate an older price. USD needs no exchange rate."""
    if rec["metric"] == "fx" and model["market"].get("currency", "USD") == "USD":
        return False
    if rec["metric"] != "inflation":
        return True
    year = int(model["market"]["year"])
    monetary = {t["key"] for t in calc.spec_for(model["method"])["terms"] if t.get("monetary")}
    for other in model["evidence"].values():
        if other.get("metric") in monetary and other.get("value") is not None and other.get("data_year"):
            if int(other["data_year"]) < year:
                return True
    return False


# ---------------------------------------------------------------- Market Explorer: definition quality
def definition_quality(model: dict) -> list[dict]:
    m = model["market"]
    rep = segmentation.overlap_report(model) if model["segments"] else None
    items = []
    svc = (m.get("service") or "").strip()
    items.append({"label": "Service", "value": svc if len(svc) >= 4 else "—", "ok": len(svc) >= 4})
    ind = (m.get("customer_industry") or "").strip()
    sep = bool(ind) and bool(svc) and ind.lower() != svc.lower()
    items.append({"label": "Industry", "value": ind if sep else "—", "ok": sep})
    geo = (m.get("region") or m.get("country") or "").strip()
    items.append({"label": "Geography", "value": geo or "—", "ok": bool(m.get("country")), "tone": "blue"})
    seg = (m.get("segment_label") or "").strip()
    if rep is None:
        items.append({"label": "Segment", "value": seg or "—", "ok": bool(seg)})
    else:
        items.append({"label": "Segment", "value": "Overlap" if rep["blocked"] else (seg or "Set"),
                      "ok": not rep["blocked"]})
    items.append({"label": "Boundary", "value": m.get("boundary") or "—", "ok": bool(m.get("boundary")), "tone": "blue"})
    items.append({"label": "Year", "value": f"{m.get('year')} · {m.get('currency')}" if m.get("year") else "—",
                  "ok": bool(m.get("year") and m.get("currency")), "tone": "blue"})
    return items


# ---------------------------------------------------------------- independent recomputation
def recompute_from_ledger(ledger_rows: list[dict]) -> float:
    """Independent check: re-multiply the adjusted values exported in the ledger."""
    total = 0.0
    for r in ledger_rows:
        prod = 1.0
        for v in r["adjusted"].values():
            prod *= v
        total += prod
    return total


def ledger_rows(result: dict) -> list[dict]:
    return [{"unit": r["unit"], "adjusted": {k: v["adjusted"] for k, v in r["terms"].items() if v["adjusted"] is not None},
             "result": r["result"]} for r in result["rows"] if r["result"] is not None]


# ---------------------------------------------------------------- rules
def _f(fid: str, title: str, detail: str, sev: str) -> dict:
    return {"id": fid, "title": title, "detail": detail, "severity": sev}


def run_rules(model: dict) -> list[dict]:
    year = int(model["market"]["year"])
    recs = mdl.active_records(model)
    base = calc.calculate(model, model["scenarios"]["Base"])
    spec = calc.spec_for(model["method"])
    out: list[dict] = []

    # Completeness
    dq = definition_quality(model)
    gaps = [d["label"] for d in dq if not d["ok"]]
    if gaps:
        out.append(_f("boundary", "Market boundary", "Incomplete: " + ", ".join(gaps), BLOCKER))
    if not model["segments"] and spec["aggregation"] == "segments":
        out.append(_f("segments", "Segments defined", "No customer segments have been defined.", BLOCKER))
    missing = [r for r in recs if r["value"] is None and _blocks_completion(model, r)]
    if missing:
        out.append(_f("missing", "Required inputs", "Missing: " + ", ".join(f"{r['label']} [{r['segment']}]" for r in missing[:6])
                      + (" …" if len(missing) > 6 else "") + ". Missing is never treated as zero.", BLOCKER))

    # Stale evidence after a re-scope
    stale = [r for r in recs if mdl.is_stale(model, r)]
    if stale:
        out.append(_f("stale", "Evidence freshness after re-scope",
                      f"{len(stale)} input(s) were collected for a different scope: " + ", ".join(f"{r['label']} [{r['segment']}]" for r in stale[:4])
                      + ". Re-research or confirm them in AI Research.", BLOCKER))

    # Source coverage
    unsourced = [r for r in recs if r["value"] is not None and r["evidence_class"] != "user_assumption"
                 and not r.get("illustrative") and not (r["source"]["url"] and r["source"]["publisher"])
                 and not r["source"]["publisher"].startswith("n/a")]
    if unsourced:
        out.append(_f("source", "Source coverage", f"{len(unsourced)} sourced input(s) lack a publisher or URL.", BLOCKER))
    else:
        out.append(_f("source", "Source coverage", "All key numeric inputs have a source or an accepted, labelled assumption.", PASS))

    # Year alignment
    adjusted = [r for r in recs if r["value"] is not None and r.get("data_year") and r["data_year"] < year and r["metric"] in
                {t["key"] for t in spec["terms"] if t.get("monetary")}]
    old = [r for r in recs if r["value"] is not None and r.get("data_year") and year - r["data_year"] > 2]
    future = [r for r in recs if r["value"] is not None and r.get("data_year") and r["data_year"] > year]
    if old or future:
        out.append(_f("year", "Year alignment", f"{len(old)} input(s) older than 2 years and {len(future)} newer than the base year.", REVIEW))
    else:
        n = len(adjusted)
        out.append(_f("year", "Year alignment", f"{n} monetary input(s) restated to {year}." if n else f"All inputs are within 2 years of {year}.", PASS))

    # Geographic fit
    proxies = [r for r in recs if r["value"] is not None and r.get("geo_fit", "exact") != "exact"]
    if proxies:
        out.append(_f("geo", "Geographic fit", f"{len(proxies)} input(s) use a broader or comparable geography (national proxy adjusted).", REVIEW))
    else:
        out.append(_f("geo", "Geographic fit", "All inputs match the target geography.", PASS))

    # Unit consistency
    bad_units = []
    for t in spec["terms"]:
        for r in recs:
            if r["metric"] == t["key"] and r["unit"] != t["unit"]:
                bad_units.append(f"{r['label']} [{r['segment']}]: {r['unit']} ≠ {t['unit']}")
    if bad_units:
        out.append(_f("units", "Unit consistency", "; ".join(bad_units[:3]), BLOCKER))
    else:
        units = ", ".join(sorted({t["unit"] for t in spec["terms"]}))
        out.append(_f("units", "Unit consistency", f"{units} (annual).", PASS))

    # Segment overlap
    if spec["aggregation"] == "segments" and model["segments"]:
        rep = segmentation.overlap_report(model)
        if rep["blocked"]:
            why = []
            if rep["overlaps"]:
                why.append("overlapping bands: " + "; ".join(f"{a} / {b}" for a, b in rep["overlaps"]))
            if rep["duplicates"]:
                why.append("duplicate names: " + ", ".join(rep["duplicates"]))
            if not rep["population_ok"]:
                why.append(rep["population_msg"])
            if rep["material"] and not rep["dedup_rule"]:
                why.append(f"{rep['cross_pct']}% possible cross-membership exceeds the {rep['threshold_pct']}% threshold with no deduplication rule")
            out.append(_f("overlap", "Segment overlap", "; ".join(why), BLOCKER))
        elif rep["material"]:
            out.append(_f("overlap", "Segment overlap", f"{rep['cross_pct']}% cross-membership; disclosed deduplication rule applied.", REVIEW))
        else:
            out.append(_f("overlap", "Segment overlap",
                          f"{rep['cross_pct']}% possible cross-membership; immaterial threshold {rep['threshold_pct']:g}%.", PASS))

    # Proxy approval
    need_approval = [r for r in recs if r["value"] is not None and r["evidence_class"] in WEAK_CLASSES
                     and r.get("review_status") != "approved"]
    if need_approval:
        out.append(_f("proxy", "Proxy approval", f"{len(need_approval)} proxy / assumption input(s) need reviewer sign-off.", REVIEW))
    else:
        out.append(_f("proxy", "Proxy approval", "No unapproved proxies.", PASS))

    # Benchmark fit
    bench = model.get("benchmark")
    comp, comp_msg = scenarios.comparability(bench)
    if comp == "DIRECT":
        out.append(_f("benchmark", "Benchmark fit", "Directly comparable.", PASS))
    elif comp == "UNAVAILABLE":
        out.append(_f("benchmark", "Benchmark fit", "Benchmark unavailable; acknowledge that no independent check is shown.", REVIEW))
    else:
        out.append(_f("benchmark", "Benchmark fit", comp_msg, REVIEW))

    # Formula reproducibility
    if base["total"] is None:
        out.append(_f("repro", "Formula reproducibility", "Cannot recompute: required inputs are missing.", BLOCKER))
    else:
        again = recompute_from_ledger(ledger_rows(base))
        ok = abs(again - base["total"]) <= max(1e-6, abs(base["total"]) * 1e-9)
        out.append(_f("repro", "Formula reproducibility",
                      "Recomputed total equals displayed TAM." if ok else "Recomputed total differs from displayed TAM.",
                      PASS if ok else BLOCKER))

    # Illustrative data (export carries a watermark)
    ill = [r for r in recs if r.get("illustrative")]
    if ill or model.get("illustrative"):
        out.append(_f("illustrative", "Illustrative data marked",
                      f"{len(ill)} synthetic input(s) are flagged ILLUSTRATIVE. Exports carry a watermark.", PASS))
    return out


def score_components(model: dict) -> dict:
    return evidence_quality(mdl.active_records(model), int(model["market"]["year"]))


# ---------------------------------------------------------------- release gate
def release_gate(model: dict) -> dict:
    pub = model.get("published")
    if pub and pub.get("checksum") != calc.calculate(model, model["scenarios"]["Base"])["checksum"]:
        model["published"] = None  # an edit after publication invalidates it
    findings = run_rules(model)
    blockers = [f for f in findings if f["severity"] == BLOCKER]
    reviews = [f for f in findings if f["severity"] == REVIEW]
    acked = [f for f in reviews if model["acks"].get(f["id"])]
    pending = [f for f in reviews if not model["acks"].get(f["id"])]
    if blockers:
        status = "BLOCKED"
    elif pending:
        status = "READY FOR REVIEW • NOT YET PUBLISHED"
    elif model.get("published"):
        status = f"PUBLISHED • v{model['published']['version']}"
    else:
        status = "READY TO PUBLISH"
    return {"findings": findings, "blockers": blockers, "reviews": reviews, "acked": acked, "pending": pending,
            "status": status, "can_publish": not blockers and not pending, "score": score_components(model)}


def publish(model: dict) -> dict:
    """Record a validation run with formula version + checksum. Caller must have checked can_publish."""
    gate = release_gate(model)
    if not gate["can_publish"]:
        raise ValueError("Release gate not satisfied: resolve blockers and acknowledge reviews.")
    base = calc.calculate(model, model["scenarios"]["Base"])
    prev = model.get("published") or {"version": 0}
    run = {"version": prev["version"] + 1, "published_at": dt.datetime.now().isoformat(timespec="seconds"),
           "checksum": base["checksum"], "formula_version": base["formula_version"], "total": base["total"],
           "findings": [{k: f[k] for k in ("id", "title", "severity")} for f in gate["findings"]],
           "acknowledged": [f["id"] for f in gate["acked"]],
           "inputs_hash": hashlib.sha256(json.dumps(model["evidence"], sort_keys=True, default=str).encode()).hexdigest()[:16]}
    model["published"] = run
    return run


def invalidate_publication(model: dict) -> None:
    """Any edit after publication invalidates it. Re-validate and republish."""
    model["published"] = None
