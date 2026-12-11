from domain import calculations as calc
from domain import model as mdl
from domain import sensitivity


def test_one_way_ranks_by_swing_and_exposes_deltas():
    m = mdl.demo_model()
    rows = sensitivity.one_way(m)
    assert rows
    assert rows[0]["index"] == 100
    assert all(rows[i]["swing"] >= rows[i + 1]["swing"] for i in range(len(rows) - 1))
    base = calc.calculate(m, m["scenarios"]["Base"])["total"]
    top = rows[0]
    assert top["base"] == base
    assert abs(top["delta_low"] - (top["low"] - base)) < 1e-6
    assert abs(top["delta_high"] - (top["high"] - base)) < 1e-6
    assert top["pct_low"] == top["low"] / base - 1.0


def test_equal_shock_moves_one_driver_at_a_time():
    m = mdl.demo_model()
    base = calc.calculate(m, m["scenarios"]["Base"])["total"]
    rows = sensitivity.equal_shock(m, -0.10, 0.10)
    by_name = {r["driver"]: r for r in rows}
    assert "Penetration" in by_name
    pen = by_name["Penetration"]
    assert abs(pen["high"] / base - 1.10) < 1e-9
    assert abs(pen["low"] / base - 0.90) < 1e-9
    assert pen["range"] == "-10% to +10%"


def test_sensitivity_empty_when_base_cannot_calculate():
    m = mdl.new_model()
    m["market"].update(service="X", customer_industry="Y", country="India")
    m["method"] = "bottom_up"
    mdl.add_segment(m, "SMEs", None, None)
    mdl.ensure_slots(m)
    assert sensitivity.one_way(m) == []
    assert sensitivity.equal_shock(m) == []
    assert sensitivity.summary([]) is None


def test_summary_names_the_strongest_driver():
    m = mdl.demo_model()
    rows = sensitivity.one_way(m)
    head = sensitivity.summary(rows)
    assert head["strongest"] == rows[0]["driver"]
    assert head["strongest_swing"] == rows[0]["swing"]
