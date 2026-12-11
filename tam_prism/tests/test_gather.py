from domain import model as mdl
from intelligence import gather


def test_new_model_has_empty_direction():
    d = mdl.new_model()["direction"]
    assert d == {"links": "", "industries": "", "focus": "", "notes": ""}


def test_relevant_passages_keep_the_figure_and_drop_the_menu():
    text = ("Cookie settings Sign in Subscribe. " * 30
            + "California had 12,500 healthcare establishments with 10 or more employees. "
            + "The weather was mild. "
            + "Average IT outsourcing spend was $34,000 per healthcare customer each year.")
    kept = gather.relevant_passages(text, ["healthcare", "California"])
    assert "12,500 healthcare establishments" in kept
    assert "$34,000 per healthcare customer" in kept
    assert "Cookie settings" not in kept
    assert "weather was mild" not in kept
    assert "enacted in 1965" not in gather.relevant_passages(
        "Medicaid was enacted in 1965 in the United States. Hospitals in California numbered 5,534 in 2018.",
        ["United", "States", "California"])


def test_parse_links_keeps_public_http_only():
    text = "see https://example.com/a and <http://example.com/b>, ignore ftp://example.com/c and not-a-url"
    assert gather.parse_links(text) == ["https://example.com/a", "http://example.com/b"]


def test_private_links_are_not_requested():
    pages = gather.fetch_pages(["http://127.0.0.1/secret", "http://192.168.0.8/admin", "http://localhost/x"])
    assert [p["text"] for p in pages] == ["", "", ""]
    assert all(p["error"] for p in pages)


def test_gather_without_links_does_not_call_the_model():
    m = mdl.new_model()
    m["direction"]["links"] = "ask the model to guess"
    called = []
    out = gather.gather(m, "llama3.2", ask=lambda prompt: called.append(prompt))
    assert called == []
    assert out["candidates"] == []
    assert "public http" in out["error"]


def test_grounded_share_is_kept_and_normalized():
    m = mdl.demo_model()
    page = "Outsourcing penetration was 28% among small clinics in 2024, according to the association survey."
    pages = [{"url": "https://example.com/report", "text": page, "error": None}]
    raw = {"candidates": [{
        "metric": "penetration", "segment": "Small clinics", "value": 28, "data_year": 2024,
        "url": "https://example.com/report", "publisher": "Example",
        "quote": "Outsourcing penetration was 28% among small clinics",
    }]}
    kept, rejected = gather.candidates_from_response(m, pages, raw)
    assert rejected == []
    assert kept[0]["value"] == 0.28
    assert kept[0]["metric_id"] == "penetration|Small clinics"
    assert kept[0]["data_year"] == 2024


def test_hallucinated_quote_is_dropped():
    m = mdl.demo_model()
    pages = [{"url": "https://example.com/report", "text": "No spend figure is published here.", "error": None}]
    raw = {"candidates": [{
        "metric": "annual_spend", "segment": "Small clinics", "value": 34000, "data_year": 2024,
        "url": "https://example.com/report", "publisher": "Example",
        "quote": "Average annual spend was $34,000 per clinic",
    }]}
    kept, rejected = gather.candidates_from_response(m, pages, raw)
    assert kept == []
    assert any("quote is not on the page" in r for r in rejected)


def test_number_on_the_page_is_enough_when_the_quote_is_empty():
    m = mdl.demo_model()
    pages = [{"url": "https://example.com/report", "text": "Average annual spend was $34,000 per clinic.", "error": None}]
    raw = {"candidates": [{
        "metric": "annual_spend", "segment": "small clinics", "value": "34000", "data_year": None,
        "url": "https://example.com/report/", "publisher": "", "quote": "",
    }]}
    kept, rejected = gather.candidates_from_response(m, pages, raw)
    assert rejected == []
    assert kept[0]["value"] == 34000
    assert kept[0]["segment"] == "Small clinics"
    assert kept[0]["publisher"] == "example.com"


def test_failed_fetches_do_not_call_the_model():
    m = mdl.new_model()
    m["direction"]["links"] = "https://example.com/missing"
    called = []
    out = gather.gather(m, "llama3.2",
                        fetch=lambda urls: [{"url": urls[0], "text": "", "error": "HTTPError: 404"}],
                        ask=lambda prompt: called.append(prompt))
    assert called == []
    assert out["candidates"] == []
    assert "readable text" in out["error"]
