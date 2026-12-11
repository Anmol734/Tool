"""Ollama evidence gatherer.

This step reads only the public links in the research direction. It fetches each page,
asks the local model to propose inputs, and keeps a candidate only when the quote or
the number actually appears on that page. Nothing is written into the model here.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from html import unescape
from urllib.parse import urlparse

import requests

from domain import calculations as calc
from domain import model as mdl

from . import llm

MAX_LINKS = 6
MAX_BYTES = 200_000
PAGE_CHARS = 16_000
TIMEOUT = 12
_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
_METRIC_WORDS = (
    "percent", "%", "establishment", "employee", "spend", "budget", "firm", "revenue",
    "adoption", "outsourc", "penetration", "hospital", "clinic", "per customer", "$",
)


def parse_links(text: str) -> list[str]:
    """Unique http(s) URLs, in order, capped. Non-web schemes are ignored."""
    found: list[str] = []
    for raw in re.split(r"[\s,]+", text or ""):
        raw = raw.strip().strip("<>\"'")
        if not re.match(r"https?://", raw, re.I):
            continue
        parts = urlparse(raw)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            continue
        if raw not in found:
            found.append(raw)
        if len(found) >= MAX_LINKS:
            break
    return found


def _bad_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified)


def blocked_host(host: str) -> bool:
    """Reject loopback, private, and link-local targets before any request is sent."""
    host = (host or "").strip("[]").strip(".").lower()
    if not host or host == "localhost" or host.endswith(".local") or host.endswith(".internal"):
        return True
    try:
        return _bad_ip(ipaddress.ip_address(host))
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        try:
            if _bad_ip(ipaddress.ip_address(info[4][0])):
                return True
        except ValueError:
            continue
    return False


def relevant_passages(text: str, hints: list[str] | None = None, limit: int = 2400) -> str:
    """Sentences that carry a figure and a market term. Navigation and unrelated prose are left out."""
    hint_set = {h.lower() for h in (hints or []) if len(h) >= 4}
    scored = []
    for raw in re.split(r"(?<=[.!?])\s+|\n+", text or ""):
        sentence = re.sub(r"\s+", " ", raw).strip(" =")
        if not re.search(r"\d", sentence) or not 40 <= len(sentence) <= 420:
            continue
        low = sentence.lower()
        hint_hits = sum(1 for hint in hint_set if hint in low)
        metric_hits = sum(1 for word in _METRIC_WORDS if word in low)
        if metric_hits == 0:
            continue
        scored.append((hint_hits * 2 + metric_hits, sentence))
    scored.sort(key=lambda item: -item[0])
    chosen, used, seen = [], 0, set()
    for _, sentence in scored:
        if sentence in seen:
            continue
        seen.add(sentence)
        chosen.append(sentence)
        used += len(sentence) + 1
        if used >= limit:
            break
    return " ".join(chosen)


def html_to_text(raw: str, limit: int = PAGE_CHARS) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = unescape(raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw[:limit]


def fetch_pages(urls: list[str]) -> list[dict]:
    return [_fetch_one(url) for url in urls[:MAX_LINKS]]


def _fetch_one(url: str) -> dict:
    host = urlparse(url).hostname or ""
    if blocked_host(host):
        return {"url": url, "text": "", "error": "Blocked address. Only public http(s) links are fetched."}
    try:
        response = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": _UA}, stream=True, allow_redirects=True)
        try:
            final_host = urlparse(response.url).hostname or ""
            if blocked_host(final_host):
                return {"url": url, "text": "", "error": "Redirected to a blocked address."}
            response.raise_for_status()
            ctype = (response.headers.get("content-type") or "").lower()
            if "pdf" in ctype:
                return {"url": response.url, "text": "", "error": "PDF is not read in this step."}
            if ctype and not any(kind in ctype for kind in ("html", "text", "json", "xml")):
                return {"url": response.url, "text": "", "error": f"Unsupported content type ({ctype.split(';')[0]})."}
            buf = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                if not chunk:
                    continue
                buf.extend(chunk)
                if len(buf) >= MAX_BYTES:
                    break
            text = html_to_text(bytes(buf[:MAX_BYTES]).decode(response.encoding or "utf-8", errors="replace"))
            if not text:
                return {"url": response.url, "text": "", "error": "Page returned no readable text."}
            return {"url": response.url, "text": text, "error": None}
        finally:
            response.close()
    except Exception as exc:
        return {"url": url, "text": "", "error": f"{type(exc).__name__}: {exc}"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").casefold()


def quote_in_page(quote: str, text: str) -> bool:
    q = _norm(quote)
    return len(q) >= 12 and q in _norm(text)


def _number_forms(value: float, unit: str) -> list[str]:
    forms = []
    if unit == "share":
        pct = value * 100
        forms += [f"{pct:.0f}%", f"{pct:.1f}%", f"{pct:.0f} percent", f"{value:.2f}", f"{value:.0%}"]
    elif float(value).is_integer():
        n = int(value)
        forms += [f"{n:,}", str(n)]
        for scale, word in ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")):
            if n < scale:
                continue
            scaled = n / scale
            rounded = round(scaled, 2)
            if abs(rounded * scale - n) > max(1.0, n * 1e-6):
                continue
            if abs(rounded - round(rounded)) < 1e-9:
                shown = str(int(round(rounded)))
            else:
                shown = f"{rounded:.2f}".rstrip("0").rstrip(".")
            forms.append(f"{shown} {word}")
    else:
        forms += [f"{value:.2f}", str(value)]
    return [f for f in forms if f]


def number_in_page(value: float, unit: str, text: str) -> bool:
    folded = _norm(text)
    compact = folded.replace(",", "")
    for form in _number_forms(value, unit):
        token = form.casefold()
        if token in folded or token.replace(",", "") in compact:
            return True
    return False


def _as_number(value):
    """Return ('pct'|'num', float) or None. Bools are rejected."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return ("num", float(value))
    s = str(value).strip().replace(",", "")
    if not s:
        return None
    kind = "pct" if s.endswith("%") else "num"
    try:
        return (kind, float(s.rstrip("%").strip()))
    except ValueError:
        return None


def _terms(model: dict) -> tuple[dict, set[str]]:
    spec = calc.spec_for(model["method"])
    terms = {t["key"]: t for t in calc.active_terms(spec, model)}
    if model["market"].get("boundary") == "SOM":
        terms["obtainable_share"] = {"key": "obtainable_share", "label": "Obtainable share", "unit": "share"}
    terms["inflation"] = {"key": "inflation", "label": "Inflation", "unit": "% per year"}
    terms["fx"] = {"key": "fx", "label": "Exchange rate", "unit": "local currency per USD"}
    units = set(calc.units_for(spec, model))
    units.add(calc.MARKET_UNIT)
    return terms, units


def _coerce(term: dict, parsed) -> float | None:
    kind, value = parsed
    unit = term.get("unit", "")
    if unit == "share" and (kind == "pct" or value > 1):
        value = value / 100.0
    if unit == "share" and not 0 <= value <= 1:
        return None
    if unit.startswith("%") and kind == "pct":
        pass  # 3.1% is already the stored percent
    return value


def build_prompt(model: dict, pages: list[dict]) -> str:
    market = model["market"]
    direction = model.get("direction") or mdl.new_direction()
    terms, units = _terms(model)
    metric_lines = [f"- {t['key']}: {t['label']} ({t.get('unit', '')})" for t in terms.values()]
    blocks = [f"URL: {p['url']}\nTEXT:\n{p['text']}" for p in pages if p.get("text")]
    geo = mdl.geo_label(market)
    return (
        "The market definition is the assignment. Extract inputs for that service, buyer industry, "
        "geography, segment and year only when a page states them.\n"
        "Return ONLY a JSON object of the form "
        '{"candidates": [{"metric": "", "segment": "", "value": 0, "data_year": null, '
        '"url": "", "publisher": "", "quote": ""}]}.\n'
        "Rules: use only numbers present in the pages; copy quote verbatim from that same URL; "
        "omit anything not stated; do not compute a TAM; shares are fractions between 0 and 1 "
        "(28% is 0.28); inflation, fx and obtainable_share use segment \"market\".\n"
        f"Market definition: service={market.get('service') or 'unspecified'}; "
        f"buyer industry={market.get('customer_industry') or 'unspecified'}; "
        f"customer segment={market.get('segment_label') or 'unspecified'}; "
        f"geography={geo}; base year={market.get('year')}; currency={market.get('currency', 'USD')}; "
        f"boundary={market.get('boundary', 'TAM')}.\n"
        f"Other guidance: {direction.get('notes') or 'none'}.\n"
        "Allowed metrics:\n" + "\n".join(metric_lines) + "\n"
        "Allowed segments: " + ", ".join(sorted(units)) + ".\n"
        "Pages:\n" + "\n\n".join(blocks)
    )


def _url_key(url: str) -> str:
    return (url or "").rstrip("/")


def candidates_from_response(model: dict, pages: list[dict], raw: dict | None) -> tuple[list[dict], list[str]]:
    """Schema-check model output and drop anything not grounded in a fetched page."""
    terms, units = _terms(model)
    by_url = {_url_key(p["url"]): p for p in pages if p.get("text")}
    kept, rejected = [], []
    items = (raw or {}).get("candidates") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return [], ["Ollama did not return a candidate list."]
    known_units = {u.casefold(): u for u in units}
    for item in items:
        if not isinstance(item, dict):
            rejected.append("Skipped a candidate that was not an object.")
            continue
        key = str(item.get("metric") or "").strip()
        term = terms.get(key)
        if term is None:
            rejected.append(f"Dropped unknown metric '{key or 'blank'}'.")
            continue
        segment = str(item.get("segment") or calc.MARKET_UNIT).strip()
        if key in ("inflation", "fx", "obtainable_share"):
            segment = calc.MARKET_UNIT
        elif segment.casefold() in known_units:
            segment = known_units[segment.casefold()]
        else:
            rejected.append(f"Dropped {term['label']}: segment '{segment}' is not in this model.")
            continue
        parsed = _as_number(item.get("value"))
        if parsed is None or parsed[1] != parsed[1]:  # NaN
            rejected.append(f"Dropped {term['label']} [{segment}]: value is not a number.")
            continue
        value = _coerce(term, parsed)
        if value is None:
            rejected.append(f"Dropped {term['label']} [{segment}]: share is outside 0–100%.")
            continue
        url = str(item.get("url") or "").strip()
        page = by_url.get(_url_key(url))
        if page is None:
            rejected.append(f"Dropped {term['label']} [{segment}]: URL was not one of the fetched pages.")
            continue
        quote = re.sub(r"\s+", " ", str(item.get("quote") or "")).strip()
        grounded = quote_in_page(quote, page["text"]) if quote else False
        if quote and not grounded:
            rejected.append(f"Dropped {term['label']} [{segment}]: quote is not on the page.")
            continue
        if not grounded and not number_in_page(value, term.get("unit", ""), page["text"]):
            rejected.append(f"Dropped {term['label']} [{segment}]: number is not on the page.")
            continue
        year = item.get("data_year")
        try:
            year = int(year) if year not in (None, "") else None
        except (TypeError, ValueError):
            year = None
        if year is not None and not 1990 <= year <= 2100:
            year = None
        publisher = str(item.get("publisher") or "").strip() or (urlparse(page["url"]).hostname or "Web page")
        kept.append({
            "metric": key, "label": term["label"], "segment": segment, "value": value,
            "unit": term.get("unit", ""), "data_year": year, "url": page["url"],
            "publisher": publisher, "quote": quote, "basis": "page", "note": "",
            "metric_id": calc.metric_id(key, segment),
        })
    return kept, rejected


def recover_from_note(note: str, unit: str) -> float | None:
    """When the model puts 0 in value and the real figure in the note."""
    text = note or ""
    unit = unit or ""
    if unit == "share" or unit.startswith("%"):
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", text, re.I)
        if match:
            number = float(match.group(1))
            return number / 100.0 if unit == "share" else number
        match = re.search(r"(\d+(?:\.\d+)?)", text)
        if not match:
            return None
        number = float(match.group(1))
        if unit == "share":
            return number / 100.0 if number > 1 else number
        return number
    if "USD" in unit or unit.startswith("$"):
        match = re.search(r"\$\s*(\d[\d,]*(?:\.\d+)?)", text)
        if match:
            return float(match.group(1).replace(",", ""))
    for match in re.finditer(r"(\d[\d,]*(?:\.\d+)?)(\s*(?:%|percent))?", text, re.I):
        if match.group(2):
            continue
        number = float(match.group(1).replace(",", ""))
        if number > 0:
            return number
    return None


def _metric_key(raw: str, terms: dict) -> str | None:
    key = (raw or "").strip()
    if key in terms:
        return key
    folded = re.sub(r"[\s-]+", "_", key.casefold())
    if folded in terms:
        return folded
    wanted = key.casefold()
    for term in terms.values():
        names = {term["key"].casefold(), term.get("label", "").casefold(), term.get("long", "").casefold()}
        if wanted in names or folded in names:
            return term["key"]
    return None


def _finding_items(raw: dict | None):
    if not isinstance(raw, dict):
        return None
    items = raw.get("findings")
    if items is None:
        items = raw.get("candidates")
    return items if isinstance(items, list) else None


def _parsed_year(item: dict):
    year = item.get("data_year")
    try:
        year = int(year) if year not in (None, "") else None
    except (TypeError, ValueError):
        year = None
    if year is not None and not 1990 <= year <= 2100:
        year = None
    return year


def classify_response(model: dict, pages: list[dict], raw: dict | None) -> tuple[list[dict], list[str]]:
    """Turn a model research reply into page citations and model estimates.

    A number copied from a fetched page stays a citation. Anything else with a
    valid metric and value is a model estimate. Unknown metrics are dropped.
    """
    items = _finding_items(raw)
    if items is None:
        return [], ["Ollama did not return a findings list."]
    terms, units = _terms(model)
    known_units = {u.casefold(): u for u in units}
    by_url = {_url_key(p["url"]): p for p in pages if p.get("text")}
    kept, rejected = [], []
    for item in items:
        if not isinstance(item, dict):
            rejected.append("Skipped a finding that was not an object.")
            continue
        key = _metric_key(str(item.get("metric") or ""), terms)
        term = terms.get(key) if key else None
        if term is None:
            rejected.append(f"Dropped unknown metric '{item.get('metric') or 'blank'}'.")
            continue
        named = str(item.get("segment") or calc.MARKET_UNIT).strip()
        if key in ("inflation", "fx", "obtainable_share"):
            targets = [calc.MARKET_UNIT]
        elif named.casefold() in known_units:
            targets = [known_units[named.casefold()]]
        else:
            units = [u for u in calc.units_for(calc.spec_for(model["method"]), model) if u != calc.MARKET_UNIT]
            if len(units) == 1:
                targets = units
            elif units and term.get("kind") != "count":
                targets = units
            else:
                rejected.append(f"Dropped {term['label']}: segment '{named}' is not in this model.")
                continue
        parsed = _as_number(item.get("value"))
        if parsed is None or parsed[1] != parsed[1]:
            rejected.append(f"Dropped {term['label']} [{named}]: value is not a number.")
            continue
        value = _coerce(term, parsed)
        if value is None:
            rejected.append(f"Dropped {term['label']} [{named}]: share is outside 0–100%.")
            continue
        note_preview = re.sub(r"\s+", " ", str(item.get("note") or "")).strip()
        if value == 0:
            recovered = recover_from_note(note_preview, term.get("unit", ""))
            if recovered is None:
                rejected.append(f"Dropped {term['label']} [{named}]: value was 0.")
                continue
            value = recovered
        year = _parsed_year(item)
        note = re.sub(r"\s+", " ", str(item.get("note") or "")).strip()
        quote = re.sub(r"\s+", " ", str(item.get("quote") or "")).strip()
        url = str(item.get("url") or "").strip()
        page = by_url.get(_url_key(url))
        basis = str(item.get("basis") or "").strip().lower()
        grounded = bool(page) and ((quote_in_page(quote, page["text"]) if quote else False)
                                   or number_in_page(value, term.get("unit", ""), page["text"]))
        wants_page = basis == "page" or (basis != "estimate" and (url or quote))
        for segment in targets:
            base = {"metric": key, "label": term["label"], "segment": segment, "value": value,
                    "unit": term.get("unit", ""), "data_year": year, "metric_id": calc.metric_id(key, segment)}
            if wants_page and grounded and not (quote and not quote_in_page(quote, page["text"])):
                kept.append({**base, "basis": "page", "url": page["url"], "quote": quote, "note": note,
                             "publisher": str(item.get("publisher") or "").strip() or (urlparse(page["url"]).hostname or "Web page")})
            else:
                extra = note
                if wants_page and url and not grounded:
                    extra = (note + " " if note else "") + "The cited page did not contain this figure, so it is stored as a model estimate."
                kept.append({**base, "basis": "estimate", "url": url, "quote": quote, "publisher": "Ollama",
                             "note": extra or "Model research estimate for this market definition."})
    kept.sort(key=lambda c: c["basis"] != "page")
    return kept, rejected


def gather(model: dict, model_name: str, *, fetch=None, ask=None) -> dict:
    """Fetch the directed links and ask Ollama for grounded candidates.

    `fetch` and `ask` are injection points for tests. `ask` receives the prompt and
    returns a dict or None.
    """
    fetch = fetch or fetch_pages
    ask = ask or (lambda prompt: llm.generate_json(prompt, model_name))
    empty = {"candidates": [], "rejected": [], "pages": [], "error": None}
    links = parse_links((model.get("direction") or {}).get("links", ""))
    if not links:
        empty["error"] = ("Add at least one public http(s) link. This step only reads links you supply; "
                          "it does not browse the web or invent numbers.")
        return empty
    pages = fetch(links)
    public = [{"url": p["url"], "error": p.get("error"), "chars": len(p.get("text") or "")} for p in pages]
    readable = [p for p in pages if p.get("text")]
    if not readable:
        reasons = [f"{p['url']}: {p['error']}" for p in pages if p.get("error")]
        empty["pages"] = public
        empty["error"] = "None of the links returned readable text. " + " ".join(reasons)
        return empty
    raw = ask(build_prompt(model, readable))
    if not raw:
        empty["pages"] = public
        empty["error"] = f"Ollama ({model_name}) did not return a result. Check that it is running and the model is pulled."
        return empty
    kept, rejected = candidates_from_response(model, readable, raw)
    return {"candidates": kept, "rejected": rejected, "pages": public, "error": None}
