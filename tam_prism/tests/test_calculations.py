import copy

from domain import calculations as calc
from domain import model as mdl
from domain import scenarios, sensitivity, validation


def demo():
    return mdl.demo_model()


def test_bottom_up_matches_hand_calculation():
    m = demo()
    r = calc.calculate(m, m["scenarios"]["Base"])
    expected = 18400 * 0.28 * 34000 + 4650 * 0.41 * 112000 + 620 * 0.76 * 680000
    assert abs(r["total"] - expected) < 1e-6
    assert calc.money(r["total"]) == "$709.1M"


def test_formula_text_is_generated_from_spec():
    m = demo()
    assert calc.formula_text(calc.spec_for("bottom_up"), m) == "TAM = Σ (eligible customers × penetration × annual spend)"
    m["apply_penetration"] = False
    assert "penetration" not in calc.formula_text(calc.spec_for("bottom_up"), m)


def test_missing_input_is_never_zero():
    m = demo()
    m["evidence"]["annual_spend|Small clinics"]["value"] = None
    r = calc.calculate(m, m["scenarios"]["Base"])
    assert r["total"] is None
    assert any("Spend" in x for x in r["missing"])


def test_scenarios_are_ordered_and_checksum_changes():
    m = demo()
    res = scenarios.calculate_scenarios(m)
    assert res["Low"]["total"] < res["Base"]["total"] < res["High"]["total"]
    assert res["Low"]["checksum"] != res["Base"]["checksum"]


def test_changing_two_drivers_updates_total_and_sensitivity():
    m = demo()
    before = calc.calculate(m, m["scenarios"]["Base"])["total"]
    m["scenarios"]["Base"]["adj"]["penetration"] = 0.10
    m["scenarios"]["Base"]["adj"]["spend"] = 0.05
    after = calc.calculate(m, m["scenarios"]["Base"])["total"]
    assert abs(after / before - 1.10 * 1.05) < 1e-9
    assert sensitivity.one_way(m)[0]["index"] == 100


def test_penetration_capped_at_100_percent():
    m = demo()
    sc = copy.deepcopy(m["scenarios"]["Base"])
    sc["adj"]["penetration"] = 5.0
    r = calc.calculate(m, sc)
    assert all(row["terms"]["penetration"]["adjusted"] <= 1.0 for row in r["rows"])


def test_old_monetary_inputs_are_inflated_and_audited():
    m = demo()
    for rec in m["evidence"].values():
        if rec["metric"] == "annual_spend":
            rec["data_year"] = 2025
    base = calc.calculate(m, m["scenarios"]["Base"])
    assert abs(base["total"] / 709_112_000 - 1.031) < 1e-9 or base["total"] > 709_112_000
    assert any("restated" in n for n in base["notes"])


def test_independent_recomputation_matches():
    m = demo()
    r = calc.calculate(m, m["scenarios"]["Base"])
    assert abs(validation.recompute_from_ledger(validation.ledger_rows(r)) - r["total"]) < 1e-6


def test_som_multiplies_by_saved_obtainable_share():
    m = demo()
    core = calc.calculate(m, m["scenarios"]["Base"])["total"]
    m["market"]["boundary"] = "SOM"
    mdl.ensure_slots(m)
    assert calc.calculate(m, m["scenarios"]["Base"])["total"] is None
    m["evidence"]["obtainable_share|market"]["value"] = 0.10
    r = calc.calculate(m, m["scenarios"]["Base"])
    assert abs(r["total"] - core * 0.10) < 1e-6
    assert r["formula"].startswith("SOM =") and "obtainable share" in r["formula"]
    assert abs(validation.recompute_from_ledger(validation.ledger_rows(r)) - r["total"]) < 1e-6


def test_top_down_and_volume_methods_run():
    m = mdl.new_model()
    m["market"].update(service="X", customer_industry="Y", segment_label="Z")
    m["method"] = "top_down"
    mdl.ensure_slots(m)
    assert calc.calculate(m, m["scenarios"]["Base"], "top_down")["total"] is None  # missing is not zero
    for k, v in (("relevant_expenditure|market", 1e9), ("category_share|market", 0.1), ("geography_share|market", 0.2)):
        m["evidence"][k]["value"], m["evidence"][k]["data_year"] = v, m["market"]["year"]
    assert abs(calc.calculate(m, m["scenarios"]["Base"], "top_down")["total"] - 2e7) < 1e-3
