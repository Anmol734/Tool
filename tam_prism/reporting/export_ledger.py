"""Calculation ledger and source register exports (CSV)."""
from __future__ import annotations

import io

import pandas as pd

from domain import calculations as calc
from domain import model as mdl
from domain import scenarios

EVIDENCE_COLUMNS = ["metric_id", "label", "segment", "value", "unit", "currency", "geography", "scope", "data_year",
                    "publication_date", "retrieved_at", "publisher", "url", "evidence_class", "geo_fit", "method_fit",
                    "extraction_note", "transformations", "review_status", "version", "illustrative"]


def ledger_df(model: dict) -> pd.DataFrame:
    """One row per scenario × unit with raw and adjusted values so the TAM can be recomputed independently."""
    rows = []
    for scen, res in scenarios.calculate_scenarios(model).items():
        for r in res["rows"]:
            row = {"scenario": scen, "unit": r["unit"]}
            for k, v in r["terms"].items():
                row[f"{k}_raw"] = v["raw"]
                row[f"{k}_adjusted"] = v["adjusted"]
            row.update({"result": r["result"], "formula": res["formula"], "formula_version": res["formula_version"],
                        "checksum": res["checksum"], "scenario_total": res["total"]})
            rows.append(row)
    return pd.DataFrame(rows)


def source_register_df(model: dict) -> pd.DataFrame:
    recs = []
    for r in mdl.active_records(model):
        d = dict(r)
        d["publisher"], d["url"] = r["source"]["publisher"], r["source"]["url"]
        d["transformations"] = "; ".join(r["transformations"])
        recs.append({c: d.get(c) for c in EVIDENCE_COLUMNS})
    return pd.DataFrame(recs, columns=EVIDENCE_COLUMNS)


def to_csv_bytes(df: pd.DataFrame, illustrative: bool = False) -> bytes:
    buf = io.StringIO()
    if illustrative:
        buf.write("# ILLUSTRATIVE DATA: synthetic values, not a market estimate\n")
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8")
