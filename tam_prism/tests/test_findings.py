from intelligence import findings


def test_extract_keeps_a_json_findings_list():
    raw = '{"findings":[{"metric":"penetration","segment":"SMEs","value":0.25,"quote":"Penetration was 25%."}]}'
    parsed = findings.extract(raw)
    assert parsed == {"findings": [
        {"metric": "penetration", "segment": "SMEs", "value": 0.25, "quote": "Penetration was 25%."},
    ]}


def test_extract_keeps_an_empty_findings_array():
    assert findings.extract('{"findings":[]}') == {"findings": []}
    assert findings.extract("sorry, no data") is None


def test_extract_strips_markdown_fences():
    raw = '```json\n{"findings":[{"metric":"penetration","segment":"SMEs","value":0.25,' \
          '"quote":"Penetration was 25%."}]}\n```'
    parsed = findings.extract(raw)
    assert len(parsed["findings"]) == 1
    assert parsed["findings"][0]["value"] == 0.25


def test_extract_ignores_prose_around_json():
    raw = 'Here is the research.\n{"findings":[{"metric":"annual_spend","segment":"market","value":40000,' \
          '"quote":"Average spend was $40,000 per year."}]}\nThanks.'
    parsed = findings.extract(raw)
    assert len(parsed["findings"]) == 1
    assert parsed["findings"][0]["value"] == 40000


def test_apply_rejects_a_value_missing_from_the_quote():
    from domain import model as mdl
    m = mdl.new_model()
    m["market"].update(service="IT outsourcing", customer_industry="Healthcare", country="United States",
                       region="California", segment_label="SMEs (10-249 employees)", year=2026)
    mdl.add_segment(m, "SMEs (10-249 employees)", None, None)
    mdl.ensure_slots(m)
    mid = "penetration|SMEs (10-249 employees)"
    saved, rejected = findings.apply(m, {"findings": [
        {"metric": "penetration", "segment": "SMEs (10-249 employees)", "value": 0.99,
         "quote": "Outsourcing penetration was 25% of those SMEs."},
    ]}, {mid})
    assert saved == []
    assert any("quote does not state this number" in line for line in rejected)
    assert m["evidence"][mid]["value"] is None


def test_apply_maps_a_verbose_segment_onto_the_only_slot():
    from domain import model as mdl
    m = mdl.new_model()
    m["market"].update(service="IT outsourcing", customer_industry="Healthcare", country="United States",
                       region="California", segment_label="SMEs (10-249 employees)", year=2026)
    mdl.add_segment(m, "SMEs (10-249 employees)", None, None)
    mdl.ensure_slots(m)
    mid = "eligible_customers|SMEs (10-249 employees)"
    saved, rejected = findings.apply(m, {"findings": [
        {"metric": "eligible_customers",
         "segment": "Healthcare SMEs (10-249 employees), California",
         "value": 21500,
         "quote": "Approximately 21,500 healthcare establishments in California have 10-249 employees, per Census CBP."},
    ]}, {mid})
    assert rejected == []
    assert saved == ["Customers [SMEs (10-249 employees)] from Claude"]
    assert m["evidence"][mid]["value"] == 21500
