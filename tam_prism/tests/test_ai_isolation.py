from domain import calculations as calc
from domain import model as mdl
from intelligence import market_parser


def test_parser_rules_work_without_any_llm():
    r = market_parser.parse_brief("Size annual outsourced IT services for healthcare SMEs in Maharashtra, India, base year 2026.")
    f = r["fields"]
    assert f["service"] == "IT outsourcing" and f["customer_industry"] == "Healthcare"
    assert f["country"] == "India" and f["region"] == "Maharashtra" and f["year"] == 2026
    assert f["segment_label"].startswith("SMEs")


def test_parser_flags_ambiguity_instead_of_guessing():
    r = market_parser.parse_brief("market size please")
    assert r["ambiguities"] and not r["fields"]["country"]


def test_calculation_runs_with_ai_unavailable():
    m = mdl.demo_model()
    assert calc.calculate(m, m["scenarios"]["Base"])["total"] == 709_112_000.0
