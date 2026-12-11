from domain import model as mdl
from intelligence import research_run


HTML = '''
<a class="result__a" href="https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Freport&amp;rut=1">Report</a>
<a class="result__a" href="https://twitter.com/someone">skip</a>
<a href="https://example.com/direct" class="result__a">Direct</a>
'''


def test_queries_come_from_the_market_definition():
    m = mdl.demo_model()
    queries = research_run.search_queries(m)
    assert any("Healthcare" in q and "California" in q for q in queries)
    assert any("IT outsourcing" in q for q in queries)
    m["market"]["boundary"] = "SOM"
    assert any("market share" in q for q in research_run.search_queries(m))


def test_search_html_keeps_public_result_links():
    urls = research_run.parse_search_html(HTML)
    assert urls == ["https://example.com/report", "https://example.com/direct"]


def test_research_saves_a_grounded_input_onto_the_model():
    m = mdl.demo_model()
    page = "Outsourcing penetration was 28% among small clinics in 2024."
    called = {}

    def ask(prompt):
        called["prompt"] = prompt
        return {"candidates": [{
            "metric": "penetration", "segment": "Small clinics", "value": 28, "data_year": 2024,
            "url": "https://example.com/report", "publisher": "Example",
            "quote": "Outsourcing penetration was 28% among small clinics",
        }]}

    log = research_run.run(
        m, "llama3.2",
        search=lambda query: ["https://example.com/report"],
        fetch=lambda urls: [{"url": urls[0], "text": page, "error": None}],
        ask=ask,
        official=lambda model: ["Inflation: kept."],
    )
    assert "Healthcare" in called["prompt"] and "IT outsourcing" in called["prompt"]
    assert "Do not estimate" in called["prompt"]
    assert "Inflation: kept." not in called["prompt"]
    assert log["saved"] == ["Penetration [Small clinics] from Example"]
    rec = m["evidence"]["penetration|Small clinics"]
    assert rec["value"] == 0.28
    assert rec["illustrative"] is False
    assert rec["source"]["url"] == "https://example.com/report"


def test_live_official_figures_are_not_replaced():
    m = mdl.demo_model()
    rec = m["evidence"]["penetration|Small clinics"]
    rec["value"] = 0.5
    rec["illustrative"] = False
    rec["evidence_class"] = "official_statistic"
    rec["transformations"] = []
    log = research_run.run(
        m, "llama3.2",
        search=lambda query: ["https://example.com/report"],
        fetch=lambda urls: [{"url": urls[0], "text": "Outsourcing penetration was 28% among small clinics.", "error": None}],
        ask=lambda prompt: {"candidates": [{
            "metric": "penetration", "segment": "Small clinics", "value": 0.28, "data_year": 2024,
            "url": "https://example.com/report", "publisher": "Example",
            "quote": "Outsourcing penetration was 28% among small clinics",
        }]},
        official=lambda model: [],
    )
    assert log["saved"] == []
    assert m["evidence"]["penetration|Small clinics"]["value"] == 0.5


def test_incomplete_definition_does_not_search():
    m = mdl.new_model()
    called = []
    asked = []
    log = research_run.run(m, "llama3.2", search=lambda query: called.append(query),
                           ask=lambda prompt: asked.append(prompt), official=lambda model: [])
    assert called == [] and asked == []
    assert "service" in log["error"]


def test_parser_extracts_figures_and_ignores_a_bare_year():
    from intelligence import page_parser
    pages = [{"url": "https://example.com/a", "text":
              "Outsourcing penetration was 28% among small clinics in 2024. "
              "Average annual spend was $40,000 per customer. California had 8,000 establishments."}]
    records = page_parser.parse_pages(pages)
    found = [(fig["kind"], fig["value"]) for rec in records for fig in rec["figures"]]

    def has(kind, value):
        return any(item[0] == kind and abs(item[1] - value) < 1e-6 for item in found)

    assert has("share", 0.28)
    assert has("money", 40000)
    assert has("count", 8000)
    assert all(fig["value"] != 2024 for rec in records for fig in rec["figures"])


def test_ollama_cannot_assign_a_number_the_parser_did_not_extract():
    m = mdl.demo_model()
    page = "Outsourcing penetration was 28% among small clinics in 2024."
    log = research_run.run(
        m, "llama3.2",
        search=lambda query: ["https://example.com/report"],
        fetch=lambda urls: [{"url": urls[0], "text": page, "error": None}],
        ask=lambda prompt: {"findings": [{
            "metric": "penetration", "segment": "Small clinics", "value": 0.99,
            "url": "https://example.com/report",
            "quote": "Outsourcing penetration was 28% among small clinics",
        }]},
        official=lambda model: [],
    )
    assert m["evidence"]["penetration|Small clinics"]["value"] == 0.28
    assert log["saved"] == []
    assert any("not in the parsed sentence" in line for line in log["rejected"])
    assert log["parsed"]


def test_collect_sources_mixes_each_query():
    def search(query):
        return [f"https://example.com/{query}/a", f"https://example.com/{query}/b", f"https://example.com/{query}/c"]

    pairs = research_run.collect_sources(["establishments", "spend"], search, limit=4, per_query=2)
    assert [url.rsplit("/", 1)[-1] for _, url in pairs] == ["a", "a", "b", "b"]
    assert [query for query, _ in pairs] == ["establishments", "spend", "establishments", "spend"]


def test_bing_keeps_a_matching_page_and_drops_another_country():
    import base64
    good = "https://www.census.gov/california-health-establishments"
    other = "https://en.wikipedia.org/wiki/Healthcare_in_India"
    def link(url, title):
        token = "a1" + base64.b64encode(url.encode()).decode()
        return f'<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?u={token}&ntb=1">{title}</a></h2></li>'
    html = link(good, "California health care establishments") + link(other, "Healthcare in India")
    hits = research_run.parse_bing_html(html)
    assert research_run.filter_search_hits("healthcare establishments California", hits) == [good]


def test_search_drops_worldbank_and_keeps_wikipedia_titles():
    html = HTML + '<a class="result__a" href="https://api.worldbank.org/v2/country/USA/indicator/FP.CPI.TOTL.ZG">WB</a>'
    urls = research_run.parse_search_html(html)
    assert "https://api.worldbank.org/v2/country/USA/indicator/FP.CPI.TOTL.ZG" not in urls
    assert research_run.wikipedia_urls({"query": {"search": [{"title": "Healthcare in California"}]}}) == [
        "https://en.wikipedia.org/wiki/Healthcare_in_California"]


def test_zero_value_recovers_only_when_the_page_states_it():
    m = mdl.demo_model()
    page = "Outsourcing penetration was 33% among small clinics. Average annual spend is $50,000."
    reply = {"findings": [
        {"metric": "penetration", "segment": "Small clinics", "value": 0, "basis": "estimate",
         "url": "https://example.com/report", "quote": "Outsourcing penetration was 33% among small clinics",
         "note": "Outsourcing penetration was 33% among small clinics"},
        {"metric": "annual_spend", "segment": "Small clinics", "value": 0, "basis": "estimate",
         "url": "https://example.com/report", "quote": "Average annual spend is $50,000",
         "note": "Average annual spend is $50,000"},
        {"metric": "eligible_customers", "segment": "Small clinics", "value": 0, "basis": "estimate",
         "quote": "Assuming 10% of clinics are buyers", "note": "Assuming 10% of clinics"},
    ]}
    log = research_run.run(
        m, "llama3.2", search=lambda query: ["https://example.com/report"],
        fetch=lambda urls: [{"url": urls[0], "text": page, "error": None}],
        ask=lambda prompt: reply, official=lambda model: [])
    assert m["evidence"]["penetration|Small clinics"]["value"] == 0.33
    assert m["evidence"]["annual_spend|Small clinics"]["value"] == 50000
    assert m["evidence"]["eligible_customers|Small clinics"]["value"] is None
    assert any("from Example" in line or "example.com" in line for line in log["saved"])


def test_label_on_a_page_saves_a_count():
    m = mdl.new_model()
    m["market"].update(service="IT outsourcing", customer_industry="Healthcare", country="United States",
                       region="California", segment_label="SMEs (10-249 employees)", year=2026)
    page = "About 12,500 establishments in California. About 12,500 dollars per customer per year is typical. One in five buy, a 20% penetration."
    reply = {"findings": [
        {"metric": "Spend", "segment": "SMEs", "value": 12500, "basis": "estimate", "url": "https://example.com/ca",
         "quote": "About 12,500 dollars per customer per year is typical."},
        {"metric": "Customers", "segment": "clinics", "value": 12500, "basis": "estimate", "url": "https://example.com/ca",
         "quote": "About 12,500 establishments in California."},
        {"metric": "penetration", "segment": "SMEs (10-249 employees)", "value": 0.2, "url": "https://example.com/ca",
         "quote": "One in five buy, a 20% penetration."},
        {"metric": "inflation", "segment": "market", "value": 3.1, "url": "https://api.worldbank.org/v2/country/USA/indicator/FP.CPI.TOTL.ZG",
         "quote": "Recent CPI was 3.1 percent."},
    ]}
    log = research_run.run(
        m, "llama3.2", search=lambda query: ["https://example.com/ca"],
        fetch=lambda urls: [{"url": urls[0], "text": page, "error": None}],
        ask=lambda prompt: reply, official=lambda model: (_ for _ in ()).throw(AssertionError("no world bank")))
    assert m["evidence"]["annual_spend|SMEs (10-249 employees)"]["value"] == 12500
    assert m["evidence"]["eligible_customers|SMEs (10-249 employees)"]["value"] == 12500
    assert m["evidence"]["penetration|SMEs (10-249 employees)"]["value"] == 0.2
    assert log["error"] is None
    assert log["total"] == 12500 * 0.2 * 12500
    assert any("World Bank" in line for line in log["rejected"])


def test_market_wide_rate_fills_every_segment():
    m = mdl.demo_model()
    page = "Market-wide outsourcing penetration was 40% of healthcare SMEs."
    reply = {"findings": [
        {"metric": "penetration", "segment": "SMEs", "value": 0.4, "url": "https://example.com/report",
         "quote": "Market-wide outsourcing penetration was 40% of healthcare SMEs."},
        {"metric": "eligible_customers", "segment": "SMEs", "value": 9000, "basis": "estimate", "note": "All SMEs."},
    ]}
    research_run.run(
        m, "llama3.2", search=lambda query: ["https://example.com/report"],
        fetch=lambda urls: [{"url": urls[0], "text": page, "error": None}],
        ask=lambda prompt: reply, official=lambda model: [])
    for name in ("Small clinics", "Mid-size providers", "Large systems"):
        assert m["evidence"][f"penetration|{name}"]["value"] == 0.4
        assert m["evidence"][f"eligible_customers|{name}"]["value"] != 9000


def test_no_page_does_not_invent_inputs():
    m = mdl.demo_model()
    m["evidence"]["penetration|Small clinics"]["value"] = 0.99
    m["evidence"]["penetration|Small clinics"]["illustrative"] = False
    m["evidence"]["penetration|Small clinics"]["transformations"] = ["ollama_research"]
    m["evidence"]["inflation|market"]["source"]["url"] = "https://api.worldbank.org/v2/country/USA/indicator/FP.CPI.TOTL.ZG?format=json"
    m["evidence"]["inflation|market"]["illustrative"] = False

    def official(model):
        raise AssertionError("World Bank refresh must not run")

    log = research_run.run(
        m, "llama3.2",
        search=lambda query: [],
        fetch=lambda urls: (_ for _ in ()).throw(AssertionError("fetch should not run")),
        ask=lambda prompt: (_ for _ in ()).throw(AssertionError("model should not invent")),
        official=official,
    )
    assert log["saved"] == []
    assert "World Bank" in log["error"]
    assert m["evidence"]["penetration|Small clinics"]["value"] is None
    assert m["evidence"]["inflation|market"]["value"] is None
    assert m["evidence"]["inflation|market"]["source"]["url"] == ""


def test_page_figures_fill_the_formula_after_a_rescope():
    from domain import calculations as calc
    m = mdl.demo_model()
    m["market"]["customer_industry"] = "Restaurants"
    page = ("California restaurants had 8,000 SME establishments. "
            "Outsourcing penetration was 25% of those restaurants. "
            "Average annual spend was $40,000 per customer.")

    def ask(prompt):
        assert "Small clinics" not in prompt
        assert "SMEs (10-249 employees)" in prompt
        assert "worldbank.org" not in prompt.lower()
        return {"findings": [
            {"metric": "eligible_customers", "segment": "SMEs (10-249 employees)", "value": 8000,
             "url": "https://example.com/report", "quote": "California restaurants had 8,000 SME establishments"},
            {"metric": "penetration", "segment": "SMEs (10-249 employees)", "value": 0.25,
             "url": "https://example.com/report", "quote": "Outsourcing penetration was 25% of those restaurants"},
            {"metric": "annual_spend", "segment": "SMEs (10-249 employees)", "value": 40000,
             "url": "https://example.com/report", "quote": "Average annual spend was $40,000 per customer"},
        ]}

    log = research_run.run(
        m, "llama3.2", search=lambda query: ["https://example.com/report"],
        fetch=lambda urls: [{"url": urls[0], "text": page, "error": None}], ask=ask,
        official=lambda model: (_ for _ in ()).throw(AssertionError("no world bank")))
    assert [s["name"] for s in m["segments"]] == ["SMEs (10-249 employees)"]
    assert log["error"] is None
    assert log["total"] == 8000 * 0.25 * 40000
    assert calc.calculate(m, m["scenarios"]["Base"])["total"] == log["total"]
    assert m["illustrative"] is False
    assert m["benchmark"] is None


def test_claude_json_is_bound_by_python_and_calculated():
    import json
    from domain import calculations as calc
    m = mdl.demo_model()
    m["market"]["customer_industry"] = "Restaurants"

    def gather(prompt):
        assert "Restaurants" in prompt
        assert "Return ONLY this JSON object" in prompt
        assert "Do not compute the TAM" in prompt
        assert "sk-" not in prompt
        return json.dumps({"findings": [
            {"metric": "eligible_customers", "segment": "SMEs (10-249 employees)", "value": 8000,
             "quote": "California restaurants had 8,000 SME establishments (Census).",
             "source": "US Census", "data_year": 2024},
            {"metric": "penetration", "segment": "SMEs (10-249 employees)", "value": 99,
             "quote": "Outsourcing penetration was 25% of those restaurants."},
            {"metric": "penetration", "segment": "SMEs (10-249 employees)", "value": 0.25,
             "quote": "Outsourcing penetration was 25% of those restaurants."},
            {"metric": "annual_spend", "segment": "SMEs (10-249 employees)", "value": 40000,
             "quote": "Average annual spend was $40,000 per customer."},
        ]})

    log = research_run.run_claude(m, "llama3.2", api_key="sk-ant-should-not-be-stored", gather=gather)
    assert log["pipeline"] == "claude"
    assert log["error"] is None
    assert log["total"] == 8000 * 0.25 * 40000
    assert calc.calculate(m, m["scenarios"]["Base"])["total"] == log["total"]
    spend = m["evidence"]["annual_spend|SMEs (10-249 employees)"]
    assert spend["source"]["publisher"] == "Claude"
    assert "claude_research" in spend["transformations"]
    assert "sk-ant-should-not-be-stored" not in str(log)
    assert any("quote does not state this number" in line for line in log["rejected"])


def test_claude_saves_a_scaled_industry_count():
    m = mdl.new_model()
    m["market"].update(service="IT outsourcing", customer_industry="Healthcare", country="United States",
                       region="California", segment_label="SMEs (10-249 employees)", year=2026)
    brief = (
        '{"findings":['
        '{"metric":"eligible_customers","segment":"SMEs (10-249 employees)","value":1200000,'
        '"quote":"California had 1.2 million healthcare SME establishments in 2023, according to the US Census Bureau.",'
        '"source":"US Census Bureau","data_year":2023},'
        '{"metric":"penetration","segment":"SMEs (10-249 employees)","value":0.22,'
        '"quote":"Outsourcing penetration was 22% of those SMEs in a 2024 MGMA survey.","data_year":2024},'
        '{"metric":"annual_spend","segment":"SMEs (10-249 employees)","value":36500,'
        '"quote":"Average annual IT spend was $36,500 per establishment."}'
        ']}'
    )
    log = research_run.run_claude(m, "llama3.2", api_key="sk-ant-test", gather=lambda prompt: brief)
    assert "World Bank" not in (log["error"] or "")
    assert log["error"] is None
    assert m["evidence"]["eligible_customers|SMEs (10-249 employees)"]["value"] == 1_200_000
    assert log["total"] == 1_200_000 * 0.22 * 36500


def test_claude_research_replaces_placeholder_segments():
    m = mdl.demo_model()
    brief = (
        '{"findings":['
        '{"metric":"eligible_customers","segment":"SMEs (10-249 employees)","value":8000,'
        '"quote":"California had 8,000 healthcare SME establishments in 2024"},'
        '{"metric":"penetration","segment":"SMEs (10-249 employees)","value":0.25,'
        '"quote":"Outsourcing penetration was 25% of those SMEs"},'
        '{"metric":"annual_spend","segment":"SMEs (10-249 employees)","value":40000,'
        '"quote":"Average annual spend was $40,000 per healthcare SME customer"}'
        ']}'
    )
    log = research_run.run_claude(m, "llama3.2", api_key="sk-ant-test", gather=lambda prompt: brief)
    assert log["error"] is None
    assert log["total"] == 8000 * 0.25 * 40000
    assert [s["name"] for s in m["segments"]] == ["SMEs (10-249 employees)"]
    assert m["illustrative"] is False
    assert m["benchmark"] is None
    assert all(not rec.get("illustrative") for rec in m["evidence"].values() if rec.get("value") is not None)


def test_claude_pipeline_refuses_a_blank_key_without_calling_the_local_model():
    m = mdl.demo_model()
    log = research_run.run_claude(m, "llama3.2", api_key="  ")
    assert log["saved"] == []
    assert "ANTHROPIC_API_KEY" in log["error"]
