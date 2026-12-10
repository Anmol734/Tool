"""Segment rules: mutual exclusivity, overlap monitor, population reconciliation, contribution."""
from __future__ import annotations

from . import calculations as calc


def band_overlaps(segments: list[dict]) -> list[tuple[str, str]]:
    """Pairs of segments whose size bands overlap (inclusive bounds)."""
    out = []
    banded = [s for s in segments if s.get("band_min") is not None and s.get("band_max") is not None]
    for i, a in enumerate(banded):
        for b in banded[i + 1:]:
            if a["band_min"] <= b["band_max"] and b["band_min"] <= a["band_max"]:
                out.append((a["name"], b["name"]))
    return out


def duplicate_names(segments: list[dict]) -> list[str]:
    seen, dup = set(), []
    for s in segments:
        n = s["name"].strip().lower()
        if n in seen:
            dup.append(s["name"])
        seen.add(n)
    return dup


def overlap_report(model: dict) -> dict:
    """Overlap monitor (section 4.3). Material overlap blocks aggregation unless a dedup rule is disclosed."""
    segs = model["segments"]
    ov = model.get("overlap", {})
    cross = float(ov.get("cross_membership_pct", 0.0))
    thr = float(ov.get("threshold_pct", 3.0))
    dedup = (ov.get("dedup_rule") or "").strip()
    overlaps, dups = band_overlaps(segs), duplicate_names(segs)
    exclusive_ok = not overlaps and not dups

    universe = ov.get("parent_universe")
    pop_ok, pop_msg = True, "No parent universe supplied. Reconciliation not run."
    if universe:
        total = sum(_customers(model, s["name"]) or 0 for s in segs)
        if total > universe * 1.0001:
            pop_ok, pop_msg = False, f"Segment total {total:,.0f} exceeds parent universe {universe:,.0f}."
        else:
            pop_msg = f"Segment total {total:,.0f} ≤ parent universe {universe:,.0f}."

    material = cross > thr
    if not exclusive_ok or not pop_ok:
        status, risk = "Blocked", "HIGH RISK"
    elif material and not dedup:
        status, risk = "Blocked", "HIGH RISK"
    elif material:
        status, risk = "Allowed with deduplication rule", "MEDIUM RISK"
    else:
        status, risk = "Allowed", "LOW RISK"
    return {"exclusive_ok": exclusive_ok, "overlaps": overlaps, "duplicates": dups, "population_ok": pop_ok,
            "population_msg": pop_msg, "cross_pct": cross, "threshold_pct": thr, "material": material,
            "dedup_rule": dedup, "status": status, "risk": risk, "blocked": status == "Blocked"}


def _customers(model: dict, seg_name: str):
    rec = model["evidence"].get(calc.metric_id("eligible_customers", seg_name)) \
        or model["evidence"].get(calc.metric_id("addressable_volume", seg_name))
    return None if rec is None else rec["value"]


def contributions(result: dict) -> list[dict]:
    total = result["total"]
    out = []
    for r in result["rows"]:
        share = None if (total in (None, 0) or r["result"] is None) else r["result"] / total
        out.append({"unit": r["unit"], "value": r["result"], "share": share})
    return out
