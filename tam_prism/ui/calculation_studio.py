"""Panel 4: TAM Calculation Studio. Formula, line-by-line math, checks and audit trail."""
from __future__ import annotations

import html

import streamlit as st

from domain import calculations as calc
from domain import config
from domain import validation as rules
from intelligence import methodology_selector

from . import state, theme

COLOR = {"teal": "teal", "blue": "blue", "purple": "purple"}


def _select_method(method_id: str) -> None:
    m = state.model()
    m["market"]["method_choice"] = method_id
    m["method"] = method_id
    state.touch(m)
    # keep the Market Explorer dropdown in sync
    st.session_state[state.k("me_method")] = method_id


def _fmt(term: dict, v: float | None) -> str:
    if v is None:
        return "missing"
    if term["kind"] == "share":
        return f"{v:.0%}" if abs(v * 100 - round(v * 100)) < 1e-9 else f"{v:.2%}"
    if term.get("monetary"):
        return f"${v:,.0f}"
    return f"{v:,.0f}"


def _check_pill(findings: dict, fid: str, ok_label="PASS") -> tuple[str, str]:
    f = findings.get(fid)
    if f is None:
        return "N/A", "gray"
    if f["severity"] == "PASS":
        return ok_label, "green"
    if f["severity"] == "BLOCKER":
        return "BLOCKER", "red"
    return "REVIEW", "amber"


def render(m: dict) -> None:
    spec = calc.spec_for(m["method"])
    res = calc.calculate(m, m["scenarios"]["Base"])
    findings = {f["id"]: f for f in rules.run_rules(m)}
    left, right = st.columns([1.55, 1], gap="medium")

    with left, st.container(key="card_calc"):
        theme.card_title("Method & calculation", "Every line can be recalculated outside the AI response")
        st.markdown(theme.pill(f"{spec['label'].upper()} • SELECTED", COLOR[spec["color"]]), unsafe_allow_html=True)
        st.markdown(f"<div style='font-size:25px;font-weight:800;margin:18px 0 14px 0'>{html.escape(res['formula'])}</div>", unsafe_allow_html=True)

        if any(t.get("optional") for t in spec["terms"]):
            st.checkbox("Market is limited to adopters (apply penetration)", value=m.get("apply_penetration", True),
                        key=state.k("apply_pen"), on_change=_toggle_pen,
                        help=spec["warning"])
            if not m.get("apply_penetration", True):
                st.caption("Penetration is excluded: the boundary is all eligible customers, not only current adopters.")
        terms = [t for t in spec["terms"] if t["key"] in res["terms"]]
        agg_seg = spec["aggregation"] == "segments"
        widths = [2.0] + [1.3] * len(terms) + [1.4]
        h = st.columns(widths)
        h[0].markdown(f"<span class='th'>{'Segment' if agg_seg else 'Market'}</span>", unsafe_allow_html=True)
        for i, t in enumerate(terms, 1):
            h[i].markdown(f"<span class='th'>{'× ' if i > 1 else ''}{t['label']}</span>", unsafe_allow_html=True)
        h[-1].markdown("<span class='th'>= TAM</span>", unsafe_allow_html=True)
        for idx, r in enumerate(res["rows"]):
            with st.container(key=f"row_calc_{idx}"):
                c = st.columns(widths, vertical_alignment="center")
                c[0].markdown(f"<b>{html.escape(r['unit'].title() if r['unit'] == 'market' else r['unit'])}</b>", unsafe_allow_html=True)
                for i, t in enumerate(terms, 1):
                    c[i].markdown(f"<span style='font-size:14.5px'>{_fmt(t, r['terms'][t['key']]['adjusted'])}</span>", unsafe_allow_html=True)
                c[-1].markdown(f"<b>{calc.money(r['result']) if r['result'] is not None else 'n/a'}</b>", unsafe_allow_html=True)
        st.markdown("<hr style='border:none;border-top:1px solid #E3E9F0;margin:6px 0 10px 0'>", unsafe_allow_html=True)
        a, b = st.columns([2, 1])
        a.markdown(f"<div style='font-size:16px;font-weight:800;color:{theme.MUTED};padding-top:6px'>Calculated base {m['market'].get('boundary', 'TAM')}</div>",
                   unsafe_allow_html=True)
        b.markdown(f"<div style='font-size:30px;font-weight:800;color:{theme.TEAL};text-align:right'>{calc.money(res['total'])}</div>", unsafe_allow_html=True)
        if res["missing"]:
            st.error("Cannot total: missing inputs → " + "; ".join(res["missing"][:5]) + ". Missing values are never treated as zero. Add them in AI Research or Segmentation.")

        st.markdown("<div class='note'><div style='font-weight:800;margin-bottom:4px'>Calculation audit trail</div>"
                    f"<div class='sm' style='font-size:14px'>{' • '.join(html.escape(n) for n in res['notes'])}</div>"
                    f"<div class='sm' style='margin-top:6px'>Formula v{res['formula_version']} • checksum {res['checksum']}</div></div>", unsafe_allow_html=True)
        with st.expander("Reproduce one line of the math"):
            done = [r for r in res["rows"] if r["result"] is not None]
            if done:
                names = [r["unit"] for r in done]
                pick = st.selectbox("Line", names, key=state.k("repro_pick"))
                r = done[names.index(pick)]
                expr = " × ".join(_fmt(t, r["terms"][t["key"]]["adjusted"]) for t in terms)
                raw = " × ".join(f"{r['terms'][t['key']]['raw']:,.6g}" for t in terms)
                st.code(f"{expr}\n= {r['result']:,.2f}", language="text")
                st.caption(f"Raw evidence values: {raw}. Scenario factors and restatements are applied as shown in the audit trail.")
            else:
                st.caption("No complete line to reproduce yet.")

    with right:
        with st.container(key="card_msel"):
            theme.card_title("Method selector", "AI recommends; the user decides")
            rec_id, why = methodology_selector.recommend(m["market"].get("service", ""))
            for mid, ms in config.methods().items():
                st.button(f"{ms['label']}  ·  {ms['short']}", key=f"msel_{mid}", on_click=_select_method, args=(mid,),
                          type="primary" if mid == m["method"] else "secondary", width="stretch")
            st.caption(f"Recommended for this service: {config.methods()[rec_id]['label']}. {why}")
            st.caption(f"Best fit: {spec['best_fit']}. ⚠ {spec['warning']}")
        with st.container(key="card_checks"):
            theme.card_title("Calculation checks", "Block silent unit, year and boundary errors")
            missing_block = "missing" in findings or "segments" in findings
            rows = [("Formula inputs present", ("BLOCKER", "red") if missing_block else ("PASS", "green")),
                    ("Units compatible", _check_pill(findings, "units")),
                    ("Data years aligned", _check_pill(findings, "year")),
                    ("Geography consistent", _check_pill(findings, "geo")),
                    ("Segment overlap", _check_pill(findings, "overlap")),
                    ("Proxy approval", _check_pill(findings, "proxy")),
                    ("Benchmark definition", ("PARTIAL", "amber") if findings["benchmark"]["severity"] == "REVIEW" and "Differs" in findings["benchmark"]["detail"]
                     else ("UNAVAILABLE", "gray") if "unavailable" in findings["benchmark"]["detail"] else _check_pill(findings, "benchmark"))]
            for label, (txt, tone) in rows:
                st.markdown(f"<div class='kv' style='align-items:center'><span>{label}</span>{theme.pill(txt, tone)}</div>", unsafe_allow_html=True)


def _toggle_pen() -> None:
    m = state.model()
    m["apply_penetration"] = bool(st.session_state[state.k("apply_pen")])
    state.touch(m)
