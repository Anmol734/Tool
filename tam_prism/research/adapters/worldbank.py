"""World Bank Open Data adapter. Free, keyless, official-statistics route used for macro context
(CPI inflation and exchange rate). It does NOT supply service-spend benchmarks."""
from __future__ import annotations

import datetime as dt
import time

import requests

from .. import cache

BASE = "https://api.worldbank.org/v2/country/{iso}/indicator/{code}"
INDICATORS = {"inflation": ("FP.CPI.TOTL.ZG", "Inflation, consumer prices (annual %)"),
              "fx": ("PA.NUS.FCRF", "Official exchange rate (LCU per US$, period average)")}
PUBLISHER = "World Bank Open Data"


def fetch_latest(iso3: str, code: str, base_year: int, retries: int = 2, timeout: int = 12) -> dict:
    """Latest non-null observation on/before base_year, with bounded timeout, retries and caching."""
    key = f"wb|{iso3}|{code}|{base_year}"
    hit, age = cache.get(key)
    if hit is not None:
        return {**hit, "cache_age_s": age}
    url = BASE.format(iso=iso3, code=code)
    out = {"value": None, "year": None, "url": f"{url}?format=json", "retrieved": dt.date.today().isoformat(), "error": None}
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params={"format": "json", "per_page": 60, "date": f"{base_year - 20}:{base_year}"}, timeout=timeout)
            r.raise_for_status()
            payload = r.json()
            rows = payload[1] if len(payload) > 1 and payload[1] else []
            for row in rows:  # newest first
                if row.get("value") is not None:
                    out["value"], out["year"] = float(row["value"]), int(row["date"])
                    break
            if out["value"] is None:
                out["error"] = "No observation returned for this country and period."
            break
        except Exception as exc:  # network / parse
            out["error"] = f"{type(exc).__name__}: {exc}"
            time.sleep(0.4 * (attempt + 1))
    if out["value"] is not None:
        cache.put(key, out)
    return {**out, "cache_age_s": 0}


def fetch_metric(metric: str, iso3: str, base_year: int) -> dict:
    code, label = INDICATORS[metric]
    res = fetch_latest(iso3, code, base_year)
    res.update({"label": label, "code": code, "publisher": PUBLISHER})
    return res
