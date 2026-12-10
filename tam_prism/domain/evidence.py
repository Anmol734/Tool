"""Evidence records, classes and quality scoring (blueprint sections 2.3, 6.4 and 8.2).

A missing value stays None. It is never silently converted to zero.
"""
from __future__ import annotations

import copy
import datetime as dt

TODAY = dt.date.today().isoformat()

# Evidence hierarchy (section 2.3): rank 1 = most trusted.
EVIDENCE_CLASSES = {
    "official_statistic": {"rank": 1, "label": "Official statistics", "score": 95, "pill": "Verified", "quality": "High"},
    "association_survey": {"rank": 2, "label": "Industry associations", "score": 80, "pill": "Review", "quality": "Moderate"},
    "public_research":    {"rank": 3, "label": "Public research", "score": 65, "pill": "Review", "quality": "Moderate"},
    "adjusted_proxy":     {"rank": 4, "label": "Adjusted proxy", "score": 50, "pill": "Proxy", "quality": "Moderate"},
    "user_assumption":    {"rank": 5, "label": "User assumption", "score": 30, "pill": "Assumption", "quality": "Low"},
}
GEO_FIT = {"exact": 100, "constituent": 85, "comparable": 60, "broad": 40}
GEO_FIT_LABEL = {"exact": "Exact geography", "constituent": "Constituent region", "comparable": "Comparable geography", "broad": "Broad / national proxy"}
METHOD_FIT = {"direct": 100, "derived": 75, "weak_proxy": 50}
WEAK_CLASSES = {"adjusted_proxy", "user_assumption"}


def make_record(metric_id: str, metric: str, label: str, value, unit: str, *, segment: str = "market",
                currency: str = "USD", geography: str = "", scope: str = "", data_year: int | None = None,
                publication_date: str = "", publisher: str = "", url: str = "",
                evidence_class: str = "user_assumption", extraction_note: str = "",
                transformations: list | None = None, review_status: str = "pending",
                geo_fit: str = "exact", method_fit: str = "direct", illustrative: bool = False,
                retrieved_at: str | None = None) -> dict:
    """Minimum evidence record (blueprint 6.4 / B.2)."""
    return {
        "metric_id": metric_id, "metric": metric, "label": label, "segment": segment,
        "value": value, "unit": unit, "currency": currency, "geography": geography, "scope": scope,
        "data_year": data_year, "publication_date": publication_date,
        "retrieved_at": retrieved_at or TODAY,
        "source": {"publisher": publisher, "url": url},
        "evidence_class": evidence_class, "extraction_note": extraction_note,
        "transformations": list(transformations or []),
        "review_status": review_status, "geo_fit": geo_fit, "method_fit": method_fit,
        "illustrative": illustrative, "version": 1, "history": [],
    }


def update_record(rec: dict, **changes) -> dict:
    """Update a record while preserving the prior version (research refresh keeps history)."""
    snapshot = copy.deepcopy({k: v for k, v in rec.items() if k != "history"})
    rec["history"].append(snapshot)
    for k, v in changes.items():
        if k in ("publisher", "url"):
            rec["source"][k] = v
        else:
            rec[k] = v
    rec["version"] += 1
    return rec


def record_status(rec: dict) -> tuple[str, str]:
    """Return (pill label, quality label) for a record."""
    if rec["value"] is None:
        return "Missing", "None"
    c = EVIDENCE_CLASSES[rec["evidence_class"]]
    return c["pill"], c["quality"]


def family_status(records: list[dict]) -> tuple[str, str]:
    """Worst class in the family sets the status pill."""
    if not records or any(r["value"] is None for r in records):
        return "Missing", "None"
    worst = max(records, key=lambda r: EVIDENCE_CLASSES[r["evidence_class"]]["rank"])
    return record_status(worst)


def segment_evidence_pill(recs: list[dict]) -> str:
    """Verified / Mixed / Proxy for one segment, from how many of its inputs are weak."""
    if any(r["value"] is None for r in recs):
        return "Missing"
    weak = sum(r["evidence_class"] in WEAK_CLASSES for r in recs)
    return "Verified" if weak == 0 else ("Mixed" if weak == 1 else "Proxy")


def record_score(rec: dict, base_year: int) -> dict:
    """Four visible components of the explainable evidence-quality score (section 8.2)."""
    src = EVIDENCE_CLASSES[rec["evidence_class"]]["score"]
    geo = GEO_FIT.get(rec.get("geo_fit", "exact"), 40)
    yr = rec.get("data_year")
    rec_score = 50 if yr is None else max(30, 100 - 15 * abs(base_year - yr))
    fit = METHOD_FIT.get(rec.get("method_fit", "direct"), 50)
    return {"source_quality": src, "geographic_relevance": geo, "recency": rec_score, "method_fit": fit}


def evidence_quality(records: list[dict], base_year: int) -> dict:
    """Average component scores over all material inputs. This is NOT a statistical confidence."""
    comps = {"source_quality": [], "geographic_relevance": [], "recency": [], "method_fit": []}
    for r in records:
        if r["value"] is None:
            for k in comps:
                comps[k].append(0)
            continue
        for k, v in record_score(r, base_year).items():
            comps[k].append(v)
    avg = {k: round(sum(v) / len(v)) if v else 0 for k, v in comps.items()}
    overall = round(sum(avg.values()) / 4) if records else 0
    label = ("HIGH EVIDENCE QUALITY" if overall >= 85 else "MODERATE-HIGH EVIDENCE QUALITY" if overall >= 70
             else "MODERATE EVIDENCE QUALITY" if overall >= 50 else "LOW EVIDENCE QUALITY")
    return {"components": avg, "overall": overall, "label": label}
