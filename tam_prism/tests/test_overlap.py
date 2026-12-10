from domain import model as mdl
from domain import segmentation, validation


def test_demo_segments_are_exclusive_and_allowed():
    rep = segmentation.overlap_report(mdl.demo_model())
    assert rep["exclusive_ok"] and rep["status"] == "Allowed" and rep["risk"] == "LOW RISK"


def test_overlapping_bands_block_aggregation():
    m = mdl.demo_model()
    m["segments"][1]["band_min"] = 40  # overlaps 10-49
    rep = segmentation.overlap_report(m)
    assert rep["blocked"] and rep["overlaps"]
    f = {x["id"]: x for x in validation.run_rules(m)}
    assert f["overlap"]["severity"] == "BLOCKER"


def test_material_cross_membership_needs_dedup_rule():
    m = mdl.demo_model()
    m["overlap"]["cross_membership_pct"] = 8.0
    assert segmentation.overlap_report(m)["blocked"]
    m["overlap"]["dedup_rule"] = "Assign multi-site systems to the largest band"
    rep = segmentation.overlap_report(m)
    assert not rep["blocked"] and rep["risk"] == "MEDIUM RISK"


def test_segments_exceeding_parent_universe_blocked():
    m = mdl.demo_model()
    m["overlap"]["parent_universe"] = 1000
    assert segmentation.overlap_report(m)["blocked"]


def test_duplicate_names_blocked():
    m = mdl.demo_model()
    m["segments"].append({"name": "small clinics", "band_min": None, "band_max": None})
    assert "small clinics" in [d.lower() for d in segmentation.overlap_report(m)["duplicates"]]
