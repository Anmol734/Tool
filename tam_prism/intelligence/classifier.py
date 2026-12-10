"""Maps service and buyer descriptions to candidate NAICS / NACE / ISIC codes (config-driven)."""
from __future__ import annotations

from domain import config


def _score(text: str, entry: dict) -> int:
    t = text.lower()
    s = sum(2 for kw in entry["keywords"] if kw in t)
    if entry["name"].lower() in t:
        s += 3
    return s


def best_match(text: str, kind: str):
    """kind = 'services' | 'customer_industries'. Returns (entry|None, confidence, alternatives)."""
    entries = config.industries()[kind]
    scored = sorted(((_score(text, e), e) for e in entries), key=lambda x: -x[0])
    top_score, top = scored[0]
    if top_score == 0:
        return None, 0.0, []
    conf = min(0.95, 0.5 + 0.1 * top_score)
    alts = [e["name"] for s, e in scored[1:3] if s > 0]
    return top, conf, alts


def map_industry(service: str, customer_industry: str) -> dict:
    svc, c1, a1 = best_match(service, "services") if service else (None, 0, [])
    ind, c2, a2 = best_match(customer_industry, "customer_industries") if customer_industry else (None, 0, [])
    return {"service": svc, "service_confidence": c1, "service_alternatives": a1,
            "industry": ind, "industry_confidence": c2, "industry_alternatives": a2}
