"""Deterministic binder for Claude research JSON.

Claude returns one findings object. Python validates every field, coerces units,
writes evidence, and later steps only run the sizing formulas. No local model
runs in this step.
"""
from __future__ import annotations

import re

from domain import calculations as calc
from domain import model as mdl
from research import evidence_registry

from . import gather, llm

CLAUDE_URL = "https://claude.local/brief"

SYSTEM_PROMPT = (
    "You research market-sizing inputs from known public industry sources "
    "(national statistics offices, trade associations, filings, regulator data, reputable surveys). "
    "Match the geography the user named. Return ONLY one JSON object. No markdown fences. "
    "No prose before or after. Fill every required metric you can with a real published figure. "
    "Do not calculate the TAM or any product of the inputs. "
    "Never invent 0 or a round placeholder. An empty findings array is a failure."
)


def extract(raw) -> dict | None:
    """Pull a findings list out of a JSON object or a text reply that contains one.

    Returns {"findings": [...]} when a findings container is present (even if empty).
    Returns None when the reply has no findings JSON at all.
    """
    if isinstance(raw, dict):
        blobs = [raw]
    else:
        text = (raw or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, count=1, flags=re.I)
            text = re.sub(r"\s*```$", "", text, count=1)
        blobs = llm.json_objects(text)
    findings = []
    saw_container = False
    for obj in blobs:
        if isinstance(obj.get("findings"), list):
            saw_container = True
            findings.extend(item for item in obj["findings"] if isinstance(item, dict))
        elif isinstance(obj.get("candidates"), list):
            saw_container = True
            findings.extend(item for item in obj["candidates"] if isinstance(item, dict))
        elif obj.get("metric"):
            findings.append(obj)
    if findings:
        return {"findings": findings}
    if saw_container:
        return {"findings": []}
    return None


def _resolve_segment(named: str, known: dict[str, str], model: dict) -> str | None:
    """Map a Claude segment label onto a slot already in the model when the match is unambiguous."""
    if named.casefold() in known:
        return known[named.casefold()]
    units = [u for u in known.values() if u != calc.MARKET_UNIT]
    if len(units) == 1:
        return units[0]
    folded = named.casefold()
    hits = [u for u in units if u.casefold() in folded or folded in u.casefold()]
    if len(hits) == 1:
        return hits[0]
    label = (model["market"].get("segment_label") or "").strip()
    if label and label.casefold() in known:
        return known[label.casefold()]
    return None


def adopt_segments(model: dict, raw) -> None:
    """Add a customer group only when the research names it. New groups start empty."""
    parsed = extract(raw)
    spec = calc.spec_for(model["method"])
    if not parsed or spec["aggregation"] != "segments":
        return
    existing = {seg["name"].casefold() for seg in model["segments"]}
    for item in parsed.get("findings") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("segment") or "").strip()
        if not name or name.casefold() in {calc.MARKET_UNIT, "all", "all customers"}:
            continue
        if name.casefold() in existing:
            continue
        mdl.add_segment(model, name, None, None, definition="Customer group stated in industry research.")
        existing.add(name.casefold())
    mdl.ensure_slots(model)


def apply(model: dict, raw, allowed: set[str]) -> tuple[list[str], list[str]]:
    """Validate Claude findings and write them into the model. Returns (saved, rejected)."""
    parsed = extract(raw)
    if not parsed:
        return [], ["Claude did not return a findings list."]
    terms, units = gather._terms(model)
    known = {u.casefold(): u for u in units}
    saved, rejected, seen = [], [], set()
    for item in parsed["findings"]:
        if not isinstance(item, dict):
            rejected.append("Skipped a finding that was not an object.")
            continue
        key = gather._metric_key(str(item.get("metric") or ""), terms)
        term = terms.get(key) if key else None
        if term is None:
            rejected.append(f"Dropped unknown metric '{item.get('metric') or 'blank'}'.")
            continue
        if key in ("inflation", "fx"):
            rejected.append(f"Dropped {term['label']}: use Refresh official series for CPI/FX.")
            continue
        named = str(item.get("segment") or calc.MARKET_UNIT).strip()
        if key == "obtainable_share":
            segment = calc.MARKET_UNIT
        else:
            segment = _resolve_segment(named, known, model)
            if segment is None:
                rejected.append(f"Dropped {term['label']}: segment '{named}' is not in this model.")
                continue
        mid = calc.metric_id(key, segment)
        if mid not in allowed or mid in seen:
            continue
        parsed_value = gather._as_number(item.get("value"))
        if parsed_value is None or parsed_value[1] != parsed_value[1]:
            rejected.append(f"Dropped {term['label']} [{segment}]: value is not a number.")
            continue
        value = gather._coerce(term, parsed_value)
        if value is None:
            rejected.append(f"Dropped {term['label']} [{segment}]: share is outside 0–100%.")
            continue
        if value == 0:
            rejected.append(f"Dropped {term['label']} [{segment}]: value was 0.")
            continue
        quote = re.sub(r"\s+", " ", str(item.get("quote") or "")).strip()
        if len(quote) < 12:
            rejected.append(f"Dropped {term['label']} [{segment}]: no source quote.")
            continue
        unit = term.get("unit", "")
        if not gather.number_in_page(value, unit, quote):
            rejected.append(f"Dropped {term['label']} [{segment}]: the quote does not state this number.")
            continue
        year = gather._parsed_year(item)
        source_name = re.sub(r"\s+", " ", str(item.get("source") or "")).strip()
        note = f"Quoted from Claude research. {quote}"[:800]
        if source_name:
            note = f"{source_name}. {note}"[:800]
        evidence_registry.import_evidence(
            model, mid, value=value, publisher="Claude", url=CLAUDE_URL,
            data_year=year, evidence_class="public_research", note=note,
            geo_fit="comparable", method_fit="derived", scope=mdl.geo_label(model["market"]),
            transformations=["claude_research"])
        seen.add(mid)
        saved.append(f"{term['label']} [{segment}] from Claude")
    return saved, rejected
