"""Evidence registry: applies fetched / imported values to the model with full lineage, and persists
published versions to SQLite (blueprint 7.3 storage)."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

from domain import calculations as calc
from domain import config
from domain import model as mdl
from domain.evidence import update_record

from .adapters import census, worldbank

DB_PATH = config.DATA_DIR / "app.db"


# ---------------------------------------------------------------- manual import (works with no AI / connector)
def import_evidence(model: dict, metric_id: str, *, value, publisher: str, url: str, data_year: int | None,
                    publication_date: str = "", evidence_class: str = "official_statistic", note: str = "",
                    geo_fit: str = "exact", method_fit: str = "direct", scope: str = "",
                    transformations: list | None = None) -> dict:
    rec = model["evidence"][metric_id]
    update_record(rec, value=value, publisher=publisher, url=url, data_year=data_year,
                  publication_date=publication_date, evidence_class=evidence_class, extraction_note=note,
                  geo_fit=geo_fit, method_fit=method_fit, scope=scope or rec.get("scope", ""),
                  transformations=list(transformations or []), illustrative=False,
                  review_status="approved" if evidence_class in ("official_statistic", "association_survey") else "pending",
                  retrieved_at=dt.date.today().isoformat())
    mdl.stamp(model, rec)
    model["published"] = None
    return rec


def set_value_user_override(model: dict, metric_id: str, value) -> None:
    """A direct edit in a table turns the input into a labelled user assumption (traceable)."""
    rec = model["evidence"][metric_id]
    if rec["value"] == value:
        return
    update_record(rec, value=value, evidence_class="user_assumption", review_status="pending", illustrative=False,
                  extraction_note=f"User override of previous value ({rec['value']}).",
                  transformations=rec["transformations"] + ["user_override"],
                  data_year=rec.get("data_year") or model["market"]["year"],
                  retrieved_at=dt.date.today().isoformat())
    mdl.stamp(model, rec)
    model["published"] = None


# ---------------------------------------------------------------- refresh from connectors
def refresh_research(model: dict) -> list[str]:
    """Update connected sources, preserve prior versions, and report what changed."""
    changes: list[str] = []
    market = model["market"]
    geos = config.geographies()["countries"].get(market["country"], {})
    iso3 = geos.get("iso3")
    year = int(market["year"])

    if iso3:
        res = worldbank.fetch_metric("inflation", iso3, year)
        mid = calc.metric_id("inflation", calc.MARKET_UNIT)
        if res["value"] is not None:
            old = model["evidence"][mid]["value"]
            import_evidence(model, mid, value=round(res["value"], 3), publisher=worldbank.PUBLISHER, url=res["url"],
                            data_year=res["year"], evidence_class="official_statistic",
                            note=f"{res['label']} ({res['code']}); retrieved {res['retrieved']}.",
                            geo_fit="exact", method_fit="direct", scope=market["country"])
            changes.append(f"Inflation: {old if old is not None else 'missing'} → {res['value']:.2f}% ({res['year']}), World Bank.")
        else:
            changes.append(f"Inflation: unavailable ({res['error']}). Previous value kept.")

        if market["currency"] != "USD":
            res = worldbank.fetch_metric("fx", iso3, year)
            mid = calc.metric_id("fx", calc.MARKET_UNIT)
            if res["value"] is not None:
                import_evidence(model, mid, value=round(res["value"], 4), publisher=worldbank.PUBLISHER, url=res["url"],
                                data_year=res["year"], evidence_class="official_statistic",
                                note=f"{res['label']}; period average for {res['year']}.", scope="Exchange rate")
                model["evidence"][mid]["fx_for"] = market["currency"]
                changes.append(f"FX: {res['value']:.4f} {market['currency']}/USD ({res['year']}), World Bank.")
            else:
                changes.append(f"FX: unavailable ({res['error']}).")

    # Census establishment counts: US + a state + a size-banded segment + key present
    if geos.get("route") == "us" and market.get("region") and model["method"] == "bottom_up":
        fips = geos["regions"].get(market["region"])
        ind = next((i for i in config.industries()["customer_industries"] if i["name"] == market["customer_industry"]), None)
        naics2 = ind["naics"].split()[0] if ind else None
        if not census.have_key():
            changes.append("Census CBP: no CENSUS_API_KEY set. Establishment counts were not refreshed (import manually or add a free key).")
        elif fips and naics2 and naics2.isdigit():
            for s in model["segments"]:
                if s.get("band_min") is None or s.get("band_max") is None:
                    continue
                res = census.fetch_establishments(fips, naics2, year, (s["band_min"], s["band_max"]))
                mid = calc.metric_id("eligible_customers", s["name"])
                if res["value"] is not None and mid in model["evidence"]:
                    import_evidence(model, mid, value=res["value"], publisher=census.PUBLISHER, url=res["url"], data_year=res["year"],
                                    note="Establishments in size classes: " + "; ".join(res["classes"]),
                                    scope=f"NAICS {naics2}, {s['band_min']}-{s['band_max']} employees, {market['region']}",
                                    transformations=["industry_filter", "size_band_filter"])
                    changes.append(f"Eligible customers [{s['name']}]: {res['value']:,.0f} ({res['year']}), Census CBP.")
                else:
                    changes.append(f"Eligible customers [{s['name']}]: {res['error']}")
    if not changes:
        changes.append("No connected source applies to this market. Use manual import.")
    model["log"].append({"at": dt.datetime.now().isoformat(timespec="seconds"), "changes": changes})
    mdl.ensure_slots(model)
    return changes


# ---------------------------------------------------------------- SQLite persistence of published versions
def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS calculation_run (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, version INTEGER, checksum TEXT,
        formula_version TEXT, total REAL, market_json TEXT, evidence_json TEXT, validation_json TEXT)""")
    return con


def save_published(model: dict) -> None:
    pub = model["published"]
    with _conn() as con:
        con.execute("INSERT INTO calculation_run (created_at, version, checksum, formula_version, total, market_json, evidence_json, validation_json) VALUES (?,?,?,?,?,?,?,?)",
                    (pub["published_at"], pub["version"], pub["checksum"], pub["formula_version"], pub["total"],
                     json.dumps(model["market"]), json.dumps(model["evidence"], default=str), json.dumps(pub["findings"])))


def list_runs(limit: int = 10) -> list[tuple]:
    try:
        with _conn() as con:
            return con.execute("SELECT version, created_at, checksum, total FROM calculation_run ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    except sqlite3.Error:
        return []
