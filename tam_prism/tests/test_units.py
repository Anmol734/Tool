from domain import model as mdl
from domain import validation


def test_unit_mismatch_is_a_blocker():
    m = mdl.demo_model()
    m["evidence"]["annual_spend|Small clinics"]["unit"] = "USD/customer/month"
    f = {x["id"]: x for x in validation.run_rules(m)}
    assert f["units"]["severity"] == "BLOCKER"


def test_correct_units_pass():
    f = {x["id"]: x for x in validation.run_rules(mdl.demo_model())}
    assert f["units"]["severity"] == "PASS"


def test_fx_conversion_applied_for_non_usd_reporting():
    from domain import calculations as calc
    m = mdl.demo_model()
    m["market"]["currency"] = "INR"
    mdl.ensure_slots(m)
    assert calc.calculate(m, m["scenarios"]["Base"])["total"] is None  # FX missing, not assumed 1.0
    m["evidence"]["fx|market"].update(value=80.0, data_year=2026)
    r = calc.calculate(m, m["scenarios"]["Base"])
    assert abs(r["total"] - 709_112_000 * 80) < 1
