from domain import model as mdl
from reporting import executive_brief, payload


def test_brief_pdf_after_tam_calculation():
    m = mdl.demo_model()
    p = payload.build(m)
    assert p["base"] is not None
    assert p["published"] is None
    pdf = executive_brief.brief_pdf(m, p)
    assert pdf is not None and pdf.startswith(b"%PDF")
    html = executive_brief.brief_html(m, p)
    assert "DRAFT EXPORT" in html
    assert "$709" in html


def test_brief_pdf_published_omits_draft_banner():
    from domain import validation

    m = mdl.demo_model()
    for f in validation.release_gate(m)["reviews"]:
        m["acks"][f["id"]] = True
    validation.publish(m)
    p = payload.build(m)
    assert p["published"]
    html = executive_brief.brief_html(m, p)
    assert "DRAFT EXPORT" not in html
    pdf = executive_brief.brief_pdf(m, p)
    assert pdf is not None and pdf.startswith(b"%PDF")
