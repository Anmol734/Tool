"""One-page executive brief (PDF via ReportLab, HTML fallback). Built only from the structured payload."""
from __future__ import annotations

import html
import io

from domain import calculations as calc
from domain import model as mdl

money = calc.money
LIMITS = ["Low/Base/High are assumption sets, not statistical confidence intervals.",
          "The evidence score is an explainable triage aid, not the probability that the TAM is correct.",
          "The benchmark is an independent external check and is not the “correct” answer."]


def _sources(model: dict, n: int = 8) -> list[tuple[str, str]]:
    out = []
    for r in mdl.active_records(model):
        if r["value"] is None:
            continue
        pub = r["source"]["publisher"] or "User assumption"
        out.append((f"{r['label']} [{r['segment']}]", f"{pub}, {r.get('data_year') or 'n/a'}" + (f" — {r['source']['url']}" if r["source"]["url"] else "")))
    return out[:n]


def brief_html(model: dict, payload: dict) -> str:
    m = payload["market"]
    wm = ""
    if payload["illustrative"]:
        wm += "<div style='color:#d68e18;font-weight:700'>ILLUSTRATIVE DATA — synthetic values; not a market estimate</div>"
    if not payload.get("published"):
        wm += "<div style='color:#5b6b82;font-weight:700'>DRAFT EXPORT — calculated result, not yet published</div>"
    rows = "".join(f"<tr><td>{html.escape(c['unit'])}</td><td>{money(c['value'])}</td><td>{(c['share'] or 0):.0%}</td></tr>" for c in payload["contributions"])
    src = "".join(f"<li>{html.escape(a)}: {html.escape(b)}</li>" for a, b in _sources(model))
    dec = "".join(f"<li>{html.escape(d)}</li>" for d in payload["decisions"])
    pub = payload["published"]
    bench = money(payload["benchmark"]["value"]) if payload["benchmark"]["value"] is not None else "Unavailable"
    return f"""<!doctype html><html><head><meta charset='utf-8'><title>TAM Prism brief</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;color:#12233d;max-width:820px;margin:24px auto;font-size:13px}}
h1{{font-size:20px;margin:0}}.kpi{{display:inline-block;margin-right:28px}}.kpi b{{font-size:20px;color:#0e9a8c}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #dde3ea;padding:4px 8px;text-align:left}}
small{{color:#5b6b82}}</style></head><body>{wm}
<h1>{html.escape(payload['title'])}</h1>
<small>Base year {m['year']} • {m['currency']} • {payload['method_label']} • formula v{payload['formula_version']} • checksum {payload['checksum']}
{(' • published v%s' % pub['version']) if pub else ''}</small>
<p><span class='kpi'>Base TAM<br><b>{money(payload['base'])}</b></span><span class='kpi'>Low–High<br><b>{money(payload['low'])} – {money(payload['high'])}</b></span>
<span class='kpi'>Benchmark ({payload['benchmark']['comparability'].lower()})<br><b>{bench}</b></span>
<span class='kpi'>Evidence quality<br><b>{payload['evidence_quality']['overall']}/100</b></span></p>
<p><b>Formula:</b> {html.escape(payload['formula'])}</p>
<table><tr><th>Segment</th><th>Value</th><th>Share</th></tr>{rows}</table>
<h3>Decision summary</h3><ol>{dec}</ol><h3>Key sources</h3><ul>{src}</ul>
<h3>Limitations</h3><ul>{''.join('<li>%s</li>' % html.escape(x) for x in LIMITS)}</ul></body></html>"""


def brief_pdf(model: dict, payload: dict) -> bytes | None:
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return None
    try:
        ss = getSampleStyleSheet()
        body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=8.5, leading=11)
        small = ParagraphStyle("s", parent=body, fontSize=7.5, textColor=colors.HexColor("#5b6b82"))
        h = ParagraphStyle("h", parent=ss["Heading2"], fontSize=10, spaceBefore=6, spaceAfter=2)
        title = ParagraphStyle("t", parent=ss["Title"], fontSize=15, alignment=0, spaceAfter=2)
        m = payload["market"]
        esc = lambda s: html.escape(str(s))  # noqa: E731
        story = []
        if payload["illustrative"]:
            story.append(Paragraph("<font color='#d68e18'><b>ILLUSTRATIVE DATA: synthetic values, not a market estimate</b></font>", body))
        if not payload.get("published"):
            story.append(Paragraph("<font color='#5b6b82'><b>DRAFT EXPORT: calculated result, not yet published</b></font>", body))
        story += [Paragraph(esc(payload["title"]), title),
                  Paragraph(esc(f"Base year {m['year']} • {m['currency']} • {payload['method_label']} • formula v{payload['formula_version']} • checksum {payload['checksum']}"), small),
                  Spacer(1, 4)]
        bench = money(payload["benchmark"]["value"]) if payload["benchmark"]["value"] is not None else "Unavailable"
        kp = Table([["Base TAM", "Low – High", f"Benchmark ({payload['benchmark']['comparability'].lower()})", "Evidence quality"],
                    [money(payload["base"]), f"{money(payload['low'])} – {money(payload['high'])}", bench,
                     f"{payload['evidence_quality']['overall']} / 100"]],
                   colWidths=[40 * mm] * 4)
        kp.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, 0), 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#5b6b82")),
                                ("FONTSIZE", (0, 1), (-1, 1), 12), ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                                ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor("#0e9a8c")),
                                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dde3ea"))]))
        story += [kp, Spacer(1, 4), Paragraph(f"<b>Formula:</b> {esc(payload['formula'])}", body)]
        data = [["Segment", "Value", "Share"]] + [[c["unit"], money(c["value"]), f"{(c['share'] or 0):.0%}"]
                                                 for c in payload["contributions"]]
        t = Table(data, colWidths=[80 * mm, 40 * mm, 30 * mm])
        t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#dde3ea")),
                               ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]))
        story += [Spacer(1, 4), t, Paragraph("Decision summary", h)]
        story += [Paragraph(f"{i}. {esc(d)}", body) for i, d in enumerate(payload["decisions"], 1)]
        story.append(Paragraph("Key sources and assumptions", h))
        story += [Paragraph(f"• {esc(a)}: {esc(b)}", body) for a, b in _sources(model, 7)]
        story.append(Paragraph("Limitations", h))
        story += [Paragraph(f"• {esc(x)}", body) for x in LIMITS]
        buf = io.BytesIO()
        SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                          topMargin=12 * mm, bottomMargin=12 * mm).build(story)
        return buf.getvalue()
    except Exception:
        return None
