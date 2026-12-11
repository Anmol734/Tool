"""Parser between the scraper and Ollama.

The scraper supplies page text. This module turns that text into sentences and the
figures those sentences actually state. Ollama may only choose which parsed sentence
fills which formula input. It cannot introduce a number the parser did not extract.
"""
from __future__ import annotations

import re

KIND_FOR_METRIC = {
    "eligible_customers": "count",
    "addressable_volume": "count",
    "penetration": "share",
    "category_share": "share",
    "geography_share": "share",
    "obtainable_share": "share",
    "annual_spend": "money",
    "revenue_per_unit": "money",
    "relevant_expenditure": "money",
}


def _scale(number: float, word: str | None) -> float:
    word = (word or "").lower()
    if word.startswith("billion"):
        return number * 1_000_000_000
    if word.startswith("million"):
        return number * 1_000_000
    if word.startswith("thousand"):
        return number * 1_000
    return number


def _occupied(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(not (end <= left or start >= right) for left, right in spans)


def extract_figures(sentence: str) -> list[dict]:
    """Money, shares, and counts stated in one sentence. A bare year is not a count."""
    spans: list[tuple[int, int]] = []
    figures: list[dict] = []

    def add(kind: str, value: float, span: tuple[int, int]) -> None:
        if _occupied(span, spans):
            return
        spans.append(span)
        figures.append({"kind": kind, "value": float(value)})

    for match in re.finditer(r"\$\s*(\d[\d,]*(?:\.\d+)?)(?:\s*(billion|million|thousand))?", sentence, re.I):
        add("money", _scale(float(match.group(1).replace(",", "")), match.group(2)), match.span())
    for match in re.finditer(r"(\d[\d,]*(?:\.\d+)?)(?:\s*(billion|million|thousand))?\s+dollars", sentence, re.I):
        add("money", _scale(float(match.group(1).replace(",", "")), match.group(2)), match.span())
    for match in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", sentence, re.I):
        add("share", float(match.group(1)) / 100.0, match.span())
    for match in re.finditer(r"\b(?:USD|US\$)\s*(\d[\d,]*(?:\.\d+)?)", sentence, re.I):
        add("money", float(match.group(1).replace(",", "")), match.span())
    for match in re.finditer(r"\b(\d[\d,]*(?:\.\d+)?)\s*(billion|million|thousand)\b", sentence, re.I):
        add("count", _scale(float(match.group(1).replace(",", "")), match.group(2)), match.span())
    for match in re.finditer(r"\b(\d{1,3}(?:,\d{3})+|\d+)\b", sentence):
        token = match.group(1)
        if "." in token:
            continue
        number = int(token.replace(",", ""))
        if "," not in token and len(token) == 4 and 1900 <= number <= 2100:
            continue
        add("count", number, match.span())
    return figures


def sentences(text: str) -> list[str]:
    out = []
    for raw in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        sentence = re.sub(r"\s+", " ", raw).strip()
        if len(sentence) >= 12:
            out.append(sentence)
    return out


def parse_pages(pages: list[dict]) -> list[dict]:
    """One record per scraped sentence that states at least one figure."""
    records = []
    seen = set()
    for page in pages or []:
        url = page.get("url") or ""
        for sentence in sentences(page.get("text") or ""):
            if sentence.lstrip().startswith("{") or '"metric"' in sentence or '"findings"' in sentence:
                continue
            figures = extract_figures(sentence)
            key = (url, sentence)
            if not figures or key in seen:
                continue
            seen.add(key)
            records.append({
                "id": f"R{len(records) + 1}",
                "url": url,
                "query": page.get("query") or "",
                "sentence": sentence,
                "figures": figures,
            })
    return records


def _same_figure(value: float, figure: dict) -> bool:
    parsed = float(figure["value"])
    if figure["kind"] == "share" and value > 1:
        value = value / 100.0
    return abs(value - parsed) < 1e-6 or (figure["kind"] != "share" and abs(value - parsed) < 0.01)


def _record_for(text: str, records: list[dict]) -> dict | None:
    text = (text or "").strip()
    if len(text) < 12:
        return None
    for record in records:
        if text in record["sentence"] or record["sentence"] in text:
            return record
    return None


def _match_in(record: dict, cand: dict) -> dict | None:
    kind = KIND_FOR_METRIC.get(cand.get("metric") or "", "count")
    pool = [figure for figure in record["figures"] if figure["kind"] == kind]
    value = cand.get("value")
    if value not in (None, 0) and pool:
        found = next((figure for figure in pool if _same_figure(float(value), figure)), None)
        if found is not None:
            return found
    if value in (None, 0) and len(pool) == 1:
        return pool[0]
    return None


def _record_with_value(cand: dict, records: list[dict]) -> dict | None:
    hits = [record for record in records if _match_in(record, cand)]
    if len(hits) == 1:
        return hits[0]
    quote = (cand.get("quote") or "").casefold()
    best, score = None, 0
    for record in hits:
        overlap = sum(1 for word in quote.split() if len(word) > 3 and word in record["sentence"].casefold())
        if overlap > score:
            best, score = record, overlap
    return best


def bind_finding(cand: dict, records: list[dict]) -> str | None:
    """Keep a model assignment only when its number is one the parser extracted."""
    label = f"{cand.get('label') or cand.get('metric')} [{cand.get('segment')}]"
    record = _record_for(cand.get("quote") or "", records) or _record_for(cand.get("note") or "", records)
    match = _match_in(record, cand) if record is not None else None
    if match is None:
        other = _record_with_value(cand, records)
        if other is not None:
            record = other
            match = _match_in(record, cand)
    if record is None:
        return f"Dropped {label}: the quote is not a sentence the parser extracted."
    if match is None:
        return f"Dropped {label}: that number is not in the parsed sentence."
    cand["value"] = match["value"]
    cand["url"] = record["url"]
    quote = (cand.get("quote") or "").strip()
    if quote not in record["sentence"]:
        cand["quote"] = record["sentence"]
    cand["basis"] = "page"
    return None
