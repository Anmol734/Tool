"""US Census Bureau County Business Patterns (CBP) adapter: establishment counts by state, NAICS and
employee size class. Needs a FREE Census API key in the CENSUS_API_KEY environment variable
(https://api.census.gov/data/key_signup.html). Without a key it reports the gap and the user can
import the number manually. Nothing is fabricated.

NOTE: written against the documented CBP variables (ESTAB, EMPSZES, EMPSZES_LABEL, NAICS20xx).
Parsing relies on the size-class label text, not on hard-coded code numbers.
"""
from __future__ import annotations

import datetime as dt
import os
import re

import requests

PUBLISHER = "US Census Bureau, County Business Patterns"


def have_key() -> bool:
    return bool(os.environ.get("CENSUS_API_KEY"))


def _size_range(label: str):
    """'Establishments with 10 to 19 employees' -> (10, 19); '1,000 employees or more' -> (1000, None)."""
    nums = [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*", label)]
    if "fewer than" in label.lower() and nums:
        return (1, nums[0] - 1)
    if len(nums) >= 2:
        return (nums[0], nums[1])
    if len(nums) == 1 and ("more" in label.lower() or "+" in label):
        return (nums[0], None)
    return None


def fetch_establishments(state_fips: str, naics2: str, base_year: int, band: tuple[int, int]) -> dict:
    """Sum establishments in size classes fully inside [band_min, band_max]."""
    out = {"value": None, "year": None, "url": "", "retrieved": dt.date.today().isoformat(), "error": None,
           "publisher": PUBLISHER, "classes": []}
    key = os.environ.get("CENSUS_API_KEY")
    if not key:
        out["error"] = "No CENSUS_API_KEY set. Add a free key, or import the figure manually."
        return out
    last_err = None
    for year in range(base_year - 1, base_year - 5, -1):
        naics_var = "NAICS2022" if year >= 2022 else "NAICS2017"
        url = f"https://api.census.gov/data/{year}/cbp"
        params = {"get": f"ESTAB,EMPSZES_LABEL", "for": f"state:{state_fips}", naics_var: naics2, "key": key}
        try:
            r = requests.get(url, params=params, timeout=20)
            if r.status_code != 200:
                last_err = f"HTTP {r.status_code} for {year}"
                continue
            rows = r.json()
            header, data = rows[0], rows[1:]
            i_est, i_lab = header.index("ESTAB"), header.index("EMPSZES_LABEL")
            total, used = 0, []
            for d in data:
                rng = _size_range(d[i_lab])
                if rng and rng[1] is not None and band[0] <= rng[0] and rng[1] <= band[1]:
                    total += int(d[i_est])
                    used.append(d[i_lab])
            if used:
                out.update({"value": float(total), "year": year, "classes": used,
                            "url": f"{url}?get=ESTAB,EMPSZES_LABEL&for=state:{state_fips}&{naics_var}={naics2}"})
                return out
            last_err = f"No size classes inside {band[0]}-{band[1]} employees for {year}"
        except Exception as exc:
            last_err = f"{type(exc).__name__}: {exc}"
    out["error"] = last_err or "No data returned."
    return out
