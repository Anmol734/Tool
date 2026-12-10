import pytest

from domain import model as mdl
from domain import scenarios, validation


def test_blockers_prevent_publish():
    m = mdl.demo_model()
    m["evidence"]["annual_spend|Large systems"]["value"] = None
    gate = validation.release_gate(m)
    assert gate["blockers"] and not gate["can_publish"]
    with pytest.raises(ValueError):
        validation.publish(m)


def test_reviews_require_acknowledgement():
    m = mdl.demo_model()
    gate = validation.release_gate(m)
    assert not gate["blockers"] and gate["pending"] and not gate["can_publish"]
    for f in gate["reviews"]:
        m["acks"][f["id"]] = True
    gate = validation.release_gate(m)
    assert gate["can_publish"]
    run = validation.publish(m)
    assert run["version"] == 1 and run["checksum"]


def test_edit_after_publish_invalidates_publication():
    m = mdl.demo_model()
    for f in validation.release_gate(m)["reviews"]:
        m["acks"][f["id"]] = True
    validation.publish(m)
    m["scenarios"]["Base"]["adj"]["spend"] = 0.2
    validation.release_gate(m)
    assert m["published"] is None


def test_benchmark_unavailable_is_review_not_fabricated():
    m = mdl.demo_model()
    m["benchmark"] = None
    comp, _ = scenarios.comparability(None)
    assert comp == "UNAVAILABLE"
    f = {x["id"]: x for x in validation.run_rules(m)}
    assert f["benchmark"]["severity"] == "REVIEW"


def test_stale_evidence_after_rescope_blocks_and_reverts():
    m = mdl.demo_model()
    m["market"]["region"] = "Texas"
    assert any(f["id"] == "stale" for f in validation.release_gate(m)["blockers"])
    m["market"]["region"] = "California"
    assert not any(f["id"] == "stale" for f in validation.release_gate(m)["blockers"])


def test_unsourced_official_value_is_blocked():
    m = mdl.demo_model()
    rec = m["evidence"]["eligible_customers|Small clinics"]
    rec["illustrative"] = False
    rec["source"] = {"publisher": "", "url": ""}
    assert any(f["id"] == "source" for f in validation.release_gate(m)["blockers"])
