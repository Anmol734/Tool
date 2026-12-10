"""Natural-language brief -> typed market definition + unresolved ambiguities.

Deterministic rules run first (always available). If a local LLM is enabled, it may fill fields the
rules could not resolve; its output is schema-validated against the configured vocabularies and the
user still confirms every field."""
from __future__ import annotations

import re

from domain import config

from . import classifier, llm

SEGMENT_RULES = [
    (("sme", "smb", "small and medium", "mid-size business"), "SMEs (10-249 employees)"),
    (("small business", "micro"), "Small businesses (1-9 employees)"),
    (("mid-market", "midmarket"), "Mid-market (250-999 employees)"),
    (("enterprise", "large compan"), "Large enterprises (1,000+ employees)"),
]


def parse_brief(text: str, use_llm: bool = False, model_name: str = "llama3.2") -> dict:
    t = (text or "").lower()
    geos = config.geographies()
    out: dict = {"service": "", "customer_industry": "", "country": "", "region": "", "segment_label": "",
                 "year": None, "boundary": "", "currency": ""}
    ambiguities: list[str] = []

    svc, _, _ = classifier.best_match(t, "services")
    if svc:
        out["service"] = svc["name"]
    ind, _, _ = classifier.best_match(t.split(" for ", 1)[1] if " for " in t else t, "customer_industries")
    if ind:
        out["customer_industry"] = ind["name"]

    # geography: region (state) first because it implies its country
    for cname, c in geos["countries"].items():
        for rname in c["regions"]:
            if re.search(rf"\b{re.escape(rname.lower())}\b", t):
                out["country"], out["region"] = cname, rname
                break
        if out["region"]:
            break
    if not out["country"]:
        for cname in geos["countries"]:
            if re.search(rf"\b{re.escape(cname.lower())}\b", t) or (cname == "United States" and re.search(r"\b(usa|u\.s\.|u\.s)\b", t)):
                out["country"] = cname
                break
    if out["country"]:
        out["currency"] = geos["countries"][out["country"]]["currency"]

    for keys, label in SEGMENT_RULES:
        if any(k in t for k in keys):
            out["segment_label"] = label
            break
    y = re.search(r"\b(20[0-4]\d)\b", t)
    if y:
        out["year"] = int(y.group(1))
    for b in ("SOM", "SAM", "TAM"):
        if re.search(rf"\b{b.lower()}\b", t):
            out["boundary"] = b
            break

    if use_llm:
        prompt = ("Extract a market definition from the brief. Keys: service, customer_industry, country, region, "
                  "segment_label, year (int), boundary (TAM/SAM/SOM). Use null for anything not stated. Do not guess "
                  f"numbers.\nBrief: {text}")
        data = llm.generate_json(prompt, model_name) or {}
        services = {s["name"] for s in config.industries()["services"]}
        inds = {s["name"] for s in config.industries()["customer_industries"]}
        if not out["service"] and data.get("service") in services:
            out["service"] = data["service"]
        if not out["customer_industry"] and data.get("customer_industry") in inds:
            out["customer_industry"] = data["customer_industry"]
        if not out["country"] and data.get("country") in geos["countries"]:
            out["country"] = data["country"]
            out["currency"] = geos["countries"][data["country"]]["currency"]
        if not out["segment_label"] and data.get("segment_label") in config.industries()["segment_labels"]:
            out["segment_label"] = data["segment_label"]

    if not out["service"]:
        ambiguities.append("Service category not recognised. Pick one, or add it to config/industries.json.")
    if not out["customer_industry"]:
        ambiguities.append("Customer industry not stated: service and buyer industry are separate fields.")
    if not out["country"]:
        ambiguities.append("Geography not stated. The system will not guess a country.")
    elif not out["region"]:
        ambiguities.append("Geography is national. State the region if the market is sub-national.")
    if not out["segment_label"]:
        ambiguities.append("Customer segment not stated.")
    if out["year"] is None:
        ambiguities.append("Base year not stated.")
    if not out["boundary"]:
        ambiguities.append("TAM/SAM/SOM not stated; defaulting to TAM. Confirm this.")
    return {"fields": out, "ambiguities": ambiguities}
