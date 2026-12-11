"""Research layer for market sizing.

Claude returns findings JSON for the user path; Python binds every value. The optional
scraper path still grounds figures in fetched pages. World Bank links are not market
sources. Later steps only apply the sizing formulas.
"""
from __future__ import annotations

import base64
import re
from html import unescape
from urllib.parse import parse_qs, quote, unquote, urlparse

import requests

from domain import calculations as calc
from domain import config
from domain import model as mdl
from research import evidence_registry

from . import findings, gather, llm, page_parser

MAX_URLS = 6
_PER_QUERY = 2
_WIKI_UA = "TAMPrism/1.0 (local market-sizing research) python-requests"
_BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
_SKIP_HOSTS = {
    "facebook.com", "instagram.com", "tiktok.com", "twitter.com", "x.com",
    "youtube.com", "linkedin.com", "pinterest.com", "duckduckgo.com",
    "worldbank.org", "bing.com", "microsoft.com", "google.com", "google.co.in",
    "baidu.com", "zhihu.com",
}
_STOP = {
    "that", "with", "from", "this", "have", "were", "their", "about", "annual",
    "number", "spend", "rate", "united", "states", "market", "share", "employees",
}
_FOREIGN = {
    "india", "china", "africa", "europe", "australia", "canada", "mexico",
    "brazil", "japan", "germany", "france", "russia",
}
_NO_SOURCE = ("No source page stated the inputs for this market. "
              "Unsourced numbers were not saved, and World Bank links are not used as market research.")


def search_queries(model: dict) -> list[str]:
    """Short queries aimed at different facts: the place, the buyer industry, and the service."""
    mk = model["market"]
    region = (mk.get("region") or "").strip()
    country = (mk.get("country") or "").strip()
    place = region or country
    service = mk.get("service") or "service"
    industry = mk.get("customer_industry") or "industry"
    queries = [
        f"{industry} in {place}",
        f"{industry} establishments {place}",
        service,
        f"{service} {industry}",
    ]
    if region and country and country not in place:
        queries.append(f"{industry} in {country}")
    if mk.get("boundary") == "SOM":
        queries.append(f"{service} market share {place}")
    return queries


def passage_hints(model: dict) -> list[str]:
    mk = model["market"]
    words = []
    for value in (mk.get("service"), mk.get("customer_industry"), mk.get("region"), mk.get("country"), mk.get("segment_label")):
        words.extend(re.findall(r"[A-Za-z][A-Za-z0-9&-]{3,}", value or ""))
    return words


def _skip_host(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if gather.blocked_host(host):
        return True
    return any(host == h or host.endswith("." + h) for h in _SKIP_HOSTS)


def parse_search_html(html: str) -> list[str]:
    """Result links from a DuckDuckGo HTML results page."""
    found: list[str] = []
    for href in re.findall(r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"', html or "") + \
            re.findall(r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*result__a[^"]*"', html or ""):
        href = unescape(href)
        if "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [""])[0])
        if not href.startswith("http") or _skip_host(href) or href in found:
            continue
        found.append(href)
    return found


def _tokens(text: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]{4,}", (text or "").lower()) if word not in _STOP}


def _hit_ok(query: str, blob: str) -> bool:
    """A result must share a word with the query, and must not be about a different country."""
    query_words, blob_words = _tokens(query), _tokens(blob)
    if not (query_words & blob_words):
        return False
    foreign = blob_words & _FOREIGN
    return not foreign or bool(foreign & query_words)


def wikipedia_urls(payload: dict) -> list[str]:
    """Article links from a MediaWiki search response."""
    urls = []
    for hit in (payload.get("query") or {}).get("search") or []:
        title = (hit.get("title") or "").strip().replace(" ", "_")
        if not title:
            continue
        url = "https://en.wikipedia.org/wiki/" + quote(title)
        if not _skip_host(url) and url not in urls:
            urls.append(url)
    return urls


def _decode_bing(href: str) -> str:
    href = unescape(href)
    if href.startswith("http") and "bing.com/ck" not in href:
        return href
    token = (parse_qs(urlparse(href).query).get("u") or [""])[0]
    if not token.startswith("a1"):
        return ""
    raw = token[2:]
    raw += "=" * (-len(raw) % 4)
    try:
        return base64.b64decode(raw).decode()
    except Exception:
        return ""


def parse_bing_html(html: str) -> list[dict]:
    """Organic Bing results as url/title pairs. Redirects are decoded to the real page."""
    hits = []
    parts = re.split(r'<li class="b_algo"', html or "")[1:] or [html or ""]
    for part in parts:
        match = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', part, re.S | re.I)
        if not match:
            continue
        url = _decode_bing(match.group(1))
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(match.group(2)))).strip()
        if url.startswith("http") and not _skip_host(url):
            hits.append({"url": url, "title": title})
    return hits


def filter_search_hits(query: str, hits: list[dict]) -> list[str]:
    urls = []
    for hit in hits:
        blob = f"{hit.get('title', '')} {hit.get('url', '')}"
        if _hit_ok(query, blob) and hit["url"] not in urls:
            urls.append(hit["url"])
    return urls


def _wiki_titles(query: str) -> list[str]:
    try:
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json"},
            headers={"User-Agent": _WIKI_UA},
            timeout=12,
        )
        response.raise_for_status()
        titles = []
        for hit in response.json().get("query", {}).get("search", []):
            title = hit.get("title") or ""
            folded = title.casefold()
            if any(word in folded for word in ("proposition", "election", "referendum", "album", "song", "film")):
                continue
            if title and _hit_ok(query, title):
                titles.append(title)
        return titles[:3]
    except Exception:
        return []


def _wiki_extract(title: str) -> str:
    try:
        response = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
                    "titles": title, "format": "json", "formatversion": 2},
            headers={"User-Agent": _WIKI_UA},
            timeout=20,
        )
        response.raise_for_status()
        pages = response.json().get("query", {}).get("pages") or []
        return (pages[0].get("extract") or "") if pages else ""
    except Exception:
        return ""


def _bing_hits(query: str) -> list[dict]:
    try:
        response = requests.get(
            "https://www.bing.com/search",
            params={"q": query, "count": 8, "setlang": "en", "mkt": "en-US"},
            headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en-US,en"},
            timeout=12,
        )
        response.raise_for_status()
        return parse_bing_html(response.text)
    except Exception:
        return []


def _ddg_html(query: str) -> str:
    try:
        response = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query},
            headers={"User-Agent": _BROWSER_UA},
            timeout=12,
        )
        response.raise_for_status()
        return response.text
    except Exception:
        return ""


def web_search(query: str) -> list[str]:
    """Public pages about this query. Unrelated countries and World Bank hosts are dropped."""
    found: list[str] = []

    def add(url: str) -> None:
        if url and url not in found and not _skip_host(url):
            found.append(url)

    for title in _wiki_titles(query):
        add("https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_")))
        if len(found) >= 2:
            break
    if len(found) < 4:
        for url in filter_search_hits(query, _bing_hits(query)):
            add(url)
            if len(found) >= 4:
                break
    if len(found) < 2:
        for url in parse_search_html(_ddg_html(query)):
            if _hit_ok(query, url):
                add(url)
    return found[:4]


def collect_sources(queries: list[str], search, limit: int = MAX_URLS, per_query: int = _PER_QUERY) -> list[tuple[str, str]]:
    """Take a few hits from each query so spend, adoption, and establishment pages are all represented."""
    buckets = []
    for query in queries:
        got = []
        for url in search(query) or []:
            if url not in got and not _skip_host(url):
                got.append(url)
            if len(got) >= per_query:
                break
        buckets.append((query, got))
    pairs: list[tuple[str, str]] = []
    seen = set()
    for index in range(per_query):
        for query, got in buckets:
            if index < len(got) and got[index] not in seen:
                seen.add(got[index])
                pairs.append((query, got[index]))
            if len(pairs) >= limit:
                return pairs
    return pairs


def research_fetch(urls: list[str], hints: list[str]) -> list[dict]:
    """Wikipedia articles come from the text API. Other pages are fetched, then cut down to figure sentences."""
    pages = []
    for url in urls:
        host = (urlparse(url).hostname or "").lower()
        if "wikipedia.org" in host and "/wiki/" in url:
            title = unquote(urlparse(url).path.split("/wiki/", 1)[-1]).replace("_", " ")
            text = _wiki_extract(title)
            focused = gather.relevant_passages(text, hints)
            pages.append({"url": url, "text": focused, "error": None if focused else "Wikipedia article had no figure sentences."})
            continue
        page = gather._fetch_one(url)
        if page.get("text"):
            page["text"] = gather.relevant_passages(page["text"], hints) or page["text"][:1600]
        pages.append(page)
    return pages


def ensure_research_unit(model: dict) -> None:
    """Bottom-up and volume need one segment. Use the segment named in the definition."""
    spec = calc.spec_for(model["method"])
    if spec["aggregation"] != "segments" or model["segments"]:
        return
    name = (model["market"].get("segment_label") or "All customers").strip() or "All customers"
    mdl.add_segment(model, name, None, None, definition="Segment from the market definition.")


def align_to_definition(model: dict) -> None:
    """Drop segments collected for a different market, then make sure the current definition has slots."""
    spec = calc.spec_for(model["method"])
    if spec["aggregation"] == "segments":
        stale = [r for r in model["evidence"].values()
                 if r.get("metric") not in ("fx", "inflation") and mdl.is_stale(model, r)]
        if stale and model["segments"]:
            for name in [s["name"] for s in model["segments"]]:
                mdl.remove_segment(model, name)
            model["overlap"] = {"cross_membership_pct": 0.0, "threshold_pct": 3.0, "dedup_rule": "", "parent_universe": None}
        ensure_research_unit(model)
    mdl.ensure_slots(model)


def open_slots(model: dict) -> list[str]:
    """Formula inputs still empty, synthetic, or collected for another market. CPI and FX are not asked of the model."""
    missing = []
    for mid in mdl.required_for_model(model):
        rec = model["evidence"].get(mid)
        if rec is None:
            missing.append(mid)
            continue
        if rec.get("metric") in ("inflation", "fx"):
            continue
        if rec.get("value") is None or rec.get("illustrative") or mdl.is_stale(model, rec):
            missing.append(mid)
    return missing


def _slot_lines(model: dict, only: set[str] | None = None) -> list[str]:
    """Exact metric/segment pairs. `only` limits the list to slots that are still open."""
    spec = calc.spec_for(model["method"])
    rows = [(t["key"], unit, t.get("unit", ""))
            for unit in calc.units_for(spec, model) for t in calc.active_terms(spec, model)]
    if model["market"].get("boundary") == "SOM":
        rows.append(("obtainable_share", calc.MARKET_UNIT, "share"))
    lines = []
    for key, unit, unit_label in rows:
        if only is not None and calc.metric_id(key, unit) not in only:
            continue
        lines.append(f'metric="{key}" segment="{unit}" unit={unit_label}')
    return lines


CLAUDE_URL = findings.CLAUDE_URL


def research_prompt(model: dict, pages: list[dict], official: list[str] | None = None, only: set[str] | None = None,
                    source: str = "scraper") -> str:
    """Hand Ollama the parser's sentences. Semantic analysis only; the number must already be parsed."""
    del official  # World Bank and other macro series are not market-research context
    market = model["market"]
    spec = calc.spec_for(model["method"])
    records = page_parser.parse_pages(pages)
    parsed = "\n".join(
        f"{rec['id']} url={rec['url']} figures="
        + ", ".join(f"{fig['kind']} {fig['value']}" for fig in rec["figures"])
        + f"\n{rec['sentence']}"
        for rec in records
    )
    slots = "\n".join(f"- {line}" for line in _slot_lines(model, only))
    origin = ("Claude wrote this brief. The parser extracted every figure below. "
              if source == "claude" else
              "The scraper has already run. The parser extracted every figure below. ")
    return (
        "You are the research layer for a market-sizing model. Do not compute the TAM.\n"
        f"Python calculates the result with this formula, and later steps use only that result: {calc.formula_text(spec, model)}.\n"
        f"{origin}"
        "Do semantic analysis only: decide which parsed sentence fills which required input.\n"
        "Return one JSON object with a findings array. Each item has metric, segment, value, url, and quote.\n"
        "Copy metric and segment exactly from the required list. basis is \"page\". "
        "value must be one of the figures on that sentence. quote must be copied from that sentence. "
        "If no parsed sentence states the input, omit it. Do not estimate. Do not use 0.\n"
        "Do not use World Bank, CPI, or exchange-rate pages. They are not sources for customers, spend, or penetration.\n"
        "Penetration and other shares are fractions between 0 and 1. Customer counts are integers. Spend is dollars per customer per year.\n"
        f"Market definition: service={market.get('service')}; buyer industry={market.get('customer_industry')}; "
        f"segment={market.get('segment_label') or 'unspecified'}; geography={mdl.geo_label(market)}; "
        f"base year={market.get('year')}; currency={market.get('currency', 'USD')}; "
        f"boundary={market.get('boundary', 'TAM')}.\n"
        f"Required findings:\n{slots}\n"
        f"Parsed sentences:\n{parsed}"
    )


def parse_research_reply(raw) -> dict | None:
    """Accept one findings object, or the series of objects a small model actually emits."""
    if isinstance(raw, dict):
        blobs = [raw]
    else:
        blobs = llm.json_objects(raw or "")
    findings = []
    for obj in blobs:
        if isinstance(obj.get("findings"), list):
            findings.extend(obj["findings"])
        elif isinstance(obj.get("candidates"), list):
            findings.extend(obj["candidates"])
        elif obj.get("metric"):
            findings.append(obj)
    return {"findings": findings} if findings else None


def _can_replace(model: dict, rec: dict) -> bool:
    if rec.get("value") is None or rec.get("illustrative") or mdl.is_stale(model, rec):
        return True
    tags = rec.get("transformations") or []
    return "ollama_extract" in tags or "ollama_research" in tags or "claude_research" in tags


def save_candidates(model: dict, candidates: list[dict], model_name: str = "Ollama") -> list[str]:
    """Write the research layer's findings. One value per input. Page citations win over estimates."""
    saved, seen = [], set()
    for cand in candidates:
        mid = cand["metric_id"]
        if mid in seen or mid not in model["evidence"] or not _can_replace(model, model["evidence"][mid]):
            continue
        seen.add(mid)
        if cand.get("basis") == "page":
            evidence_registry.import_evidence(
                model, mid, value=cand["value"], publisher=cand["publisher"], url=cand["url"],
                data_year=cand.get("data_year"), evidence_class="public_research",
                note=((("Quoted from the Claude brief. " if cand.get("publisher") == "Claude"
                        else "Quoted from a fetched page. ") + (cand.get("quote") or ""))[:800]),
                geo_fit="comparable", method_fit="derived", scope=mdl.geo_label(model["market"]),
                transformations=["ollama_extract"])
            saved.append(f"{cand['label']} [{cand['segment']}] from {cand['publisher']}")
        else:
            evidence_registry.import_evidence(
                model, mid, value=cand["value"], publisher=f"Ollama ({model_name})", url="",
                data_year=cand.get("data_year") or model["market"].get("year"),
                evidence_class="user_assumption",
                note=("Model research estimate. " + (cand.get("note") or ""))[:800],
                geo_fit="comparable", method_fit="derived", scope=mdl.geo_label(model["market"]),
                transformations=["ollama_research"])
            saved.append(f"{cand['label']} [{cand['segment']}] model estimate")
    return saved


def _parsed(raw):
    return parse_research_reply(raw) if isinstance(raw, str) else raw


def _clear_unsourced(model: dict) -> list[str]:
    """Drop invented estimates and World Bank links. CPI belongs on Refresh research, not in this run."""
    cleared = []
    for rec in model["evidence"].values():
        if rec.get("metric") == "fx" and model["market"].get("currency", "USD") == "USD":
            continue
        url = ((rec.get("source") or {}).get("url") or "").lower()
        tags = rec.get("transformations") or []
        guessed = "ollama_research" in tags
        worldbank = "worldbank.org" in url
        if not guessed and not worldbank:
            continue
        if rec.get("value") is None and not worldbank:
            continue
        cleared.append("World Bank link removed" if worldbank else f"Unsourced guess removed: {rec['label']} [{rec['segment']}]")
        rec["value"] = None
        rec["illustrative"] = False
        rec["source"] = {"publisher": "", "url": ""}
        rec["transformations"] = [t for t in tags if t != "ollama_research"]
        rec["evidence_class"] = "user_assumption"
    return cleared


def _page_for(url: str, quote: str, pages: list[dict]) -> dict | None:
    wanted = gather._url_key(url)
    for page in pages:
        if page.get("text") and gather._url_key(page.get("url") or "") == wanted:
            return page
    for page in pages:
        if page.get("text") and quote and gather.quote_in_page(quote, page["text"]):
            return page
    return None


def _cite(cand: dict, pages: list[dict]) -> str | None:
    """Keep a finding only when its quote and number are on a non-World-Bank page."""
    host = (urlparse(cand.get("url") or "").hostname or "").removeprefix("www.").lower()
    if "worldbank.org" in host:
        return f"Dropped {cand['label']} [{cand['segment']}]: World Bank is not a source for this market."
    quote = (cand.get("quote") or "").strip()
    if len(quote) < 12:
        return f"Dropped {cand['label']} [{cand['segment']}]: no source quote."
    page = _page_for(cand.get("url") or "", quote, pages)
    if page is None or not gather.quote_in_page(quote, page["text"]):
        return f"Dropped {cand['label']} [{cand['segment']}]: quote is not on a fetched page."
    if not gather.number_in_page(cand["value"], cand.get("unit") or "", quote):
        return f"Dropped {cand['label']} [{cand['segment']}]: the quote does not state this number."
    cand["basis"] = "page"
    cand["url"] = page["url"]
    cand["quote"] = quote
    if host == "claude.local":
        cand["publisher"] = "Claude"
    elif cand.get("publisher") in (None, "", "Ollama"):
        cand["publisher"] = urlparse(page["url"]).hostname or "Web page"
    return None


def _ingest(model: dict, raw, pages: list[dict], model_name: str, allowed: set[str],
            records: list[dict]) -> tuple[list[str], list[str]]:
    parsed = _parsed(raw)
    if not parsed:
        return [], ["Ollama did not return a research result."]
    kept, rejected = gather.classify_response(model, pages, parsed)
    sourced = []
    for cand in kept:
        host = (urlparse(cand.get("url") or "").hostname or "").removeprefix("www.").lower()
        if "worldbank.org" in host:
            rejected.append(f"Dropped {cand['label']} [{cand['segment']}]: World Bank is not a source for this market.")
            continue
        if cand["metric_id"] not in allowed:
            continue
        reason = page_parser.bind_finding(cand, records) or _cite(cand, pages)
        if reason:
            rejected.append(reason)
        else:
            sourced.append(cand)
    return save_candidates(model, sourced, model_name), rejected


def _retire_unusable(model: dict) -> list[str]:
    """Demo numbers and values from another market are not inputs to this estimate."""
    usd = model["market"].get("currency", "USD") == "USD"
    retired = []
    for mid in mdl.required_for_model(model):
        rec = model["evidence"].get(mid)
        if not rec:
            continue
        if rec.get("metric") == "fx" and usd and rec.get("value") is not None:
            continue
        if rec.get("illustrative") or mdl.is_stale(model, rec):
            retired.append(f"{rec['label']} [{rec['segment']}]")
            rec["value"] = None
            rec["illustrative"] = False
    return retired


def _adopt_research_segments(model: dict, raw) -> None:
    """Add a customer group only when the research names it. New groups start empty, not with a placeholder."""
    parsed = _parsed(raw)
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


def _drop_empty_segments(model: dict) -> list[str]:
    """Remove groups that still have no researched figure so an empty placeholder cannot block the total."""
    spec = calc.spec_for(model["method"])
    if spec["aggregation"] != "segments":
        return []
    filled, empty = [], []
    for seg in list(model["segments"]):
        name = seg["name"]
        has_value = any(
            (model["evidence"].get(calc.metric_id(term["key"], name)) or {}).get("value") is not None
            for term in calc.active_terms(spec, model))
        (filled if has_value else empty).append(name)
    if not filled:
        return []
    for name in empty:
        mdl.remove_segment(model, name)
    return empty


def _publish_estimate(model: dict, log: dict) -> dict:
    """Share one sourced result with every later step. Demo leftovers are not mixed into a partial research run."""
    if log.get("saved"):
        retired = _retire_unusable(model)
        if retired:
            log["rejected"] = list(log.get("rejected") or []) + [
                "Demo values not used: " + ", ".join(retired[:6])]
        dropped = _drop_empty_segments(model)
        if dropped:
            log["rejected"] = list(log.get("rejected") or []) + [
                "Empty segment removed: " + ", ".join(dropped)]
        if model.get("benchmark") and model["benchmark"].get("illustrative"):
            model["benchmark"] = None
        if not any((model["evidence"].get(i) or {}).get("illustrative") for i in mdl.required_for_model(model)):
            model["illustrative"] = False
    res = calc.calculate(model, model["scenarios"]["Base"])
    log["total"] = res["total"]
    log["missing"] = res["missing"]
    boundary = model["market"].get("boundary", "TAM")
    if not log.get("saved"):
        if log.get("error"):
            pass
        elif log.get("pipeline") == "claude":
            reasons = [line for line in (log.get("rejected") or []) if str(line).startswith("Dropped")]
            detail = reasons[0] if reasons else "No finding matched a required input."
            log["error"] = "Claude's research was not saved. " + detail
        else:
            log["error"] = _NO_SOURCE
    elif res["total"] is None and not log.get("error"):
        need = "; ".join(res["missing"][:6]) or "required inputs"
        log["error"] = f"The {boundary} is not calculated yet. No source stated: {need}."
    return log


def run(model: dict, model_name: str, *, search=None, fetch=None, ask=None, official=None) -> dict:
    """Read public pages and save only figures those pages state. World Bank is not consulted."""
    del official
    search = search or web_search
    hints = passage_hints(model)
    fetch = fetch or (lambda urls: research_fetch(urls, hints))
    ask = ask or (lambda prompt: parse_research_reply(llm.generate(
        prompt + "\nReturn ONLY JSON, no prose.", model_name, num_predict=1800, format_json=True)))
    mk = model["market"]
    log = {"saved": [], "rejected": [], "official": [], "queries": [], "error": None, "total": None, "missing": []}
    if not (mk.get("service") and mk.get("customer_industry") and mk.get("country")):
        log["error"] = "Set the service, customer industry, and country before research."
        return log
    align_to_definition(model)
    log["rejected"] = _clear_unsourced(model)
    queries = search_queries(model)
    log["queries"] = queries
    pairs = collect_sources(queries, search)
    urls = [url for _, url in pairs]
    pages = fetch(urls) if urls else []
    for page, (query, _url) in zip(pages, pairs):
        page["query"] = query
    readable = [p for p in pages if p.get("text")]
    records = page_parser.parse_pages(readable)
    log["scraped"] = [{"url": page.get("url") or "", "query": page.get("query") or ""} for page in pages]
    log["parsed"] = [{"id": rec["id"], "url": rec["url"], "sentence": rec["sentence"][:240], "figures": rec["figures"]}
                     for rec in records[:12]]
    if urls and not readable:
        log["rejected"] = list(log["rejected"]) + [p.get("error") or p["url"] for p in pages]
    gaps = open_slots(model)
    if readable and gaps and not records:
        log["error"] = "The scraper returned pages, but the parser found no figures to give Ollama."
    elif readable and gaps and records:
        raw = ask(research_prompt(model, readable, only=set(gaps)))
        if not _parsed(raw):
            log["error"] = f"Ollama ({model_name}) did not return a research result."
        else:
            saved, rejected = _ingest(model, raw, readable, model_name, set(gaps), records)
            log["saved"] = saved
            log["rejected"] = list(log["rejected"]) + rejected
    return _publish_estimate(model, log)


def gather_prompt(model: dict) -> str:
    """Ask Claude for one JSON object that fills every formula input. It does not calculate the TAM."""
    market = model["market"]
    spec = calc.spec_for(model["method"])
    slots = "\n".join(f"- {line}" for line in _slot_lines(model))
    wanted = []
    for term in calc.active_terms(spec, model):
        hint = term.get("source_hint") or "a sourced industry figure"
        wanted.append(f"- {term['key']}: {term.get('long') or term['label']} ({term.get('unit')}). Look for: {hint}.")
    if market.get("boundary") == "SOM":
        wanted.append('- obtainable_share: share of the sized market this offer can win. segment="market".')
    return (
        "Do industry research for this market. Fill every formula input with a published figure.\n"
        f"Python calculates the result with this formula: {calc.formula_text(spec, model)}.\n"
        "Use known public sources for this geography: national statistics offices, trade associations, filings, "
        "regulator series, and reputable industry surveys. Put the publisher in source and in the quote. "
        "Prefer the stated geography; if only a national figure exists, use it and say national in the quote. "
        "Do not invent a local split. Do not leave findings empty when public data exists.\n"
        f"Market: service={market.get('service')}; buyer industry={market.get('customer_industry')}; "
        f"segment={market.get('segment_label') or 'unspecified'}; geography={mdl.geo_label(market)}; "
        f"base year={market.get('year')}; currency={market.get('currency', 'USD')}; "
        f"boundary={market.get('boundary', 'TAM')}.\n"
        "Figures to find (every one):\n" + "\n".join(wanted) + "\n"
        "Slots already in the model. Copy segment names EXACTLY from this list:\n"
        f"{slots}\n"
        f"Prefer data_year={market.get('year')} for money already stated in {market.get('currency', 'USD')} "
        f"of that year. Do not invent inflation.\n"
        "If this segment splits into mutually exclusive customer groups with different counts or spend, "
        "report every group under its own short name, and give every required input for every group.\n"
        "Return ONLY this JSON object (no prose):\n"
        '{"findings":[{"metric":"<key>","segment":"<customer group or market>","value":<number>,'
        '"quote":"<one sentence that states the number and names the source>",'
        '"source":"<publisher or report name>","data_year":<year or null>}]}\n'
        "Rules for value: shares as 0.25 or 25; counts as integers (1200000 not a string); "
        "money as dollars per customer per year. The quote must contain the same number "
        "(write 1.2 million or 1,200,000 for large counts). "
        "Do not compute the TAM. Do not wrap the JSON in markdown.\n"
    )


def run_claude(model: dict, model_name: str, *, api_key: str | None = None, remote_model: str | None = None,
               gather=None) -> dict:
    """Claude returns findings JSON. Python binds every value and calculates the TAM."""
    import os

    from . import claude

    del model_name  # local models are not used on this path
    if api_key is None:
        claude.load_local_env()
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not remote_model:
        remote_model = os.environ.get("ANTHROPIC_MODEL") or claude.DEFAULT_MODEL
    remote = remote_model.strip() or claude.DEFAULT_MODEL
    mk = model["market"]
    log = {"saved": [], "rejected": [], "official": [], "queries": [], "error": None, "total": None,
           "missing": [], "pipeline": "claude", "gathered": ""}
    if not (mk.get("service") and mk.get("customer_industry") and mk.get("country")):
        log["error"] = "Set the service, customer industry, and country before research."
        return log
    align_to_definition(model)
    log["rejected"] = _clear_unsourced(model)
    prompt = gather_prompt(model)
    if gather is None:
        text, err = claude.complete(prompt, api_key, remote)
    else:
        text, err = gather(prompt), None
    if err or not (text or "").strip():
        log["error"] = err or "Claude returned no findings."
        return _publish_estimate(model, log)
    reply = text.strip()
    log["queries"] = [f"claude:{remote}"]
    log["scraped"] = [{"url": CLAUDE_URL, "query": f"claude:{remote}"}]
    log["gathered"] = reply[:1200]
    parsed = findings.extract(reply)
    log["parsed"] = [{"metric": item.get("metric"), "segment": item.get("segment"), "value": item.get("value")}
                     for item in (parsed or {}).get("findings") or [] if isinstance(item, dict)][:12]
    if parsed is None:
        log["error"] = "Claude did not return findings JSON."
        return _publish_estimate(model, log)
    if not parsed["findings"]:
        log["error"] = "Claude returned no usable findings for this market."
        return _publish_estimate(model, log)
    findings.adopt_segments(model, parsed)
    gaps = set(open_slots(model))
    if gaps:
        saved, rejected = findings.apply(model, parsed, gaps)
        log["saved"] = saved
        log["rejected"] = list(log["rejected"]) + rejected
    if log["saved"]:
        log["official"] = _ensure_macro_series(model)
    return _publish_estimate(model, log)


def _ensure_macro_series(model: dict) -> list[str]:
    """Pull CPI (and FX when needed) so older researched money can restate to the base year."""
    from research.adapters import worldbank

    changes = []
    market = model["market"]
    geos = config.geographies()["countries"].get(market["country"], {})
    iso3 = geos.get("iso3")
    if not iso3:
        return changes
    year = int(market["year"])
    need = calc.calculate(model, model["scenarios"]["Base"])["missing"]
    if any("Inflation" in line for line in need):
        res = worldbank.fetch_metric("inflation", iso3, year)
        mid = calc.metric_id("inflation", calc.MARKET_UNIT)
        if res["value"] is not None:
            evidence_registry.import_evidence(
                model, mid, value=round(res["value"], 3), publisher=worldbank.PUBLISHER, url=res["url"],
                data_year=res["year"], evidence_class="official_statistic",
                note=f"{res['label']} ({res['code']}); retrieved {res['retrieved']}.",
                geo_fit="exact", method_fit="direct", scope=market["country"])
            changes.append(f"Inflation: {res['value']:.2f}% ({res['year']}), World Bank.")
        else:
            changes.append(f"Inflation: unavailable ({res['error']}).")
    if market.get("currency") != "USD" and any("FX" in line or "fx" in line.lower() for line in need):
        res = worldbank.fetch_metric("fx", iso3, year)
        mid = calc.metric_id("fx", calc.MARKET_UNIT)
        if res["value"] is not None:
            evidence_registry.import_evidence(
                model, mid, value=round(res["value"], 4), publisher=worldbank.PUBLISHER, url=res["url"],
                data_year=res["year"], evidence_class="official_statistic",
                note=f"{res['label']}; period average for {res['year']}.", scope="Exchange rate")
            model["evidence"][mid]["fx_for"] = market["currency"]
            changes.append(f"FX: {res['value']:.4f} {market['currency']}/USD ({res['year']}), World Bank.")
    return changes
