"""Panel 3: Customer Segmentation. Builder, overlap monitor and contribution preview."""
from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from domain import calculations as calc
from domain import model as mdl
from domain import segmentation as seg_rules
from domain.evidence import segment_evidence_pill
from research import evidence_registry

from . import state, theme
from .research_studio import fmt_value

PALETTE = [theme.BLUE, theme.TEAL, theme.PURPLE, theme.AMBER, "#D94B8B", "#6B7A90"]
HEAD = {"eligible_customers": "Population", "addressable_volume": "Volume"}


def _add_segment() -> None:
    m = state.model()
    ss = st.session_state
    name = (ss.get(state.k("as_name")) or "").strip()
    if not name:
        ss["seg_error"] = "Enter a segment name."
        return
    if name.lower() in {s["name"].lower() for s in m["segments"]}:
        ss["seg_error"] = "A segment with this name already exists. Segments must be mutually exclusive."
        return
    pop = ss.get(state.k("as_pop"))
    spend = ss.get(state.k("as_spend"))
    pen = ss.get(state.k("as_pen"))
    lo, hi = ss.get(state.k("as_lo")), ss.get(state.k("as_hi"))
    band = (int(lo), int(hi)) if lo and hi and hi >= lo else None
    mdl.add_segment(m, name, float(pop) if pop else None, float(spend) if spend else None,
                    (float(pen) / 100.0 if pen else None), band)
    ss.pop("seg_error", None)
    for key in ("as_name", "as_pop", "as_spend", "as_pen", "as_lo", "as_hi"):
        ss[state.k(key)] = "" if key == "as_name" else 0.0 if key != "as_lo" and key != "as_hi" else 0
    state.touch(m)


def _remove(name: str) -> None:
    mdl.remove_segment(state.model(), name)
    state.touch(state.model())


def _save_overlap() -> None:
    m, ss = state.model(), st.session_state
    uni = ss.get(state.k("ov_uni")) or 0
    m["overlap"] = {"cross_membership_pct": float(ss[state.k("ov_cross")]), "threshold_pct": float(ss[state.k("ov_thr")]),
                    "dedup_rule": ss.get(state.k("ov_rule"), ""), "parent_universe": float(uni) if uni else None}
    state.touch(m)


def render(m: dict) -> None:
    spec = calc.spec_for(m["method"])
    if spec["aggregation"] != "segments":
        with st.container(key="card_noseg"):
            theme.card_title("Segmentation not used by this method",
                             f"{spec['label']} sizes the market from a single expenditure pool, so there are no customer segments to build.")
            st.info("Switch to Bottom-up or Volume-based in the Calculation step to size the market segment by segment.")
        return

    terms = calc.active_terms(spec, m)
    left, right = st.columns([1.75, 1], gap="medium")

    with left, st.container(key="card_builder"):
        theme.card_title("Segment builder", "Segment-level inputs improve accuracy and make drivers visible")
        widths = [2.4] + [1.1] * len(terms) + [1.0, 0.6]
        h = st.columns(widths)
        h[0].markdown("<span class='th'>Segment</span>", unsafe_allow_html=True)
        for i, t in enumerate(terms, 1):
            h[i].markdown(f"<span class='th'>{HEAD.get(t['key'], t['label'])}</span>", unsafe_allow_html=True)
        h[len(terms) + 1].markdown("<span class='th'>Evidence</span>", unsafe_allow_html=True)
        if not m["segments"]:
            st.markdown("<div class='note sm'>No segments yet. Add at least one mutually exclusive customer group below.</div>", unsafe_allow_html=True)
        for idx, s in enumerate(m["segments"]):
            with st.container(key=f"row_seg_{idx}"):
                c = st.columns(widths, vertical_alignment="center")
                c[0].markdown(f"<div class='rowtitle'>{html.escape(s['name'])}</div><div class='sm'>Definition: {html.escape(s.get('definition', ''))}"
                              f"{' (' + str(s['band_min']) + '–' + str(s['band_max']) + ' employees)' if s.get('band_min') is not None else ''}</div>",
                              unsafe_allow_html=True)
                recs = []
                for i, t in enumerate(terms, 1):
                    rec = m["evidence"][calc.metric_id(t["key"], s["name"])]
                    recs.append(rec)
                    c[i].markdown(f"<span style='font-size:15px'>{fmt_value(rec)}</span>", unsafe_allow_html=True)
                c[len(terms) + 1].markdown(theme.pill(segment_evidence_pill(recs)), unsafe_allow_html=True)
                c[len(terms) + 2].button("✕", key=f"rm_{idx}_{state.epoch()}", on_click=_remove, args=(s["name"],), help="Remove segment")

        with st.container(key="addseg_box"):
            st.markdown("<div style='color:#0E9A8C;font-weight:800;font-size:18px'>+ Add a customer segment</div>", unsafe_allow_html=True)
            a, b, c3, d = st.columns([1.5, 1.2, 1.3, 1.25], vertical_alignment="bottom")
            a.text_input("Segment name", key=state.k("as_name"), placeholder="Enter value")
            b.number_input(HEAD.get(terms[0]["key"], terms[0]["label"]), key=state.k("as_pop"), min_value=0.0, step=1.0, format="%.0f")
            money_term = next((t for t in terms if t.get("monetary")), terms[-1])
            c3.text_input("Spend unit", value=money_term["unit"], disabled=True, key=state.k("as_unit"))
            d.button("Add segment", type="primary", on_click=_add_segment, key=state.k("as_btn"), width="stretch")
            with st.expander("Optional drivers (leave 0 to keep them missing)"):
                a, b, c3, d = st.columns(4)
                if any(t["key"] == "penetration" for t in terms):
                    a.number_input("Penetration (%)", key=state.k("as_pen"), min_value=0.0, max_value=100.0, step=1.0)
                b.number_input(f"{money_term['label']} ({money_term['unit']})", key=state.k("as_spend"), min_value=0.0, step=100.0, format="%.0f")
                c3.number_input("Size band min (employees)", key=state.k("as_lo"), min_value=0, step=1)
                d.number_input("Size band max", key=state.k("as_hi"), min_value=0, step=1)
            if st.session_state.get("seg_error"):
                st.error(st.session_state["seg_error"])
            st.caption("Values you type here are labelled “User assumption” until you replace them with a sourced value in AI Research.")

        with st.expander("Edit segment drivers in a table (edits become labelled user overrides)"):
            _editor(m, terms)

    rep = seg_rules.overlap_report(m)
    with right:
        with st.container(key="card_overlap"):
            theme.card_title("Overlap monitor", "Aggregation is blocked when double counting is material")
            tone = {"LOW RISK": "green", "MEDIUM RISK": "amber", "HIGH RISK": "red"}[rep["risk"]]
            st.markdown(theme.pill(rep["risk"], tone), unsafe_allow_html=True)
            rows = [("Definitions exclusive", "Pass" if rep["exclusive_ok"] else "Fail", "green" if rep["exclusive_ok"] else "red"),
                    ("Population totals", "Pass" if rep["population_ok"] else "Fail", "green" if rep["population_ok"] else "red"),
                    ("Possible cross-membership", f"{rep['cross_pct']:g}%", "amber"),
                    ("Aggregation status", rep["status"], "red" if rep["blocked"] else "green")]
            st.markdown("".join(theme.kv(*r) for r in rows), unsafe_allow_html=True)
            for a, b in rep["overlaps"]:
                st.error(f"Bands overlap: {a} and {b}. A customer could be counted twice.")
            for d in rep["duplicates"]:
                st.error(f"Duplicate segment name: {d}")
            st.caption(rep["population_msg"])
            with st.expander("Overlap settings"):
                ov = m["overlap"]
                st.number_input("Possible cross-membership (%)", value=float(ov.get("cross_membership_pct", 0.0)), min_value=0.0, max_value=100.0,
                                step=0.1, key=state.k("ov_cross"), on_change=_save_overlap)
                st.number_input("Immaterial threshold (%)", value=float(ov.get("threshold_pct", 3.0)), min_value=0.0, max_value=100.0, step=0.5,
                                key=state.k("ov_thr"), on_change=_save_overlap)
                st.number_input("Parent universe (total eligible, optional)", value=float(ov.get("parent_universe") or 0), min_value=0.0, step=1.0,
                                format="%.0f", key=state.k("ov_uni"), on_change=_save_overlap, help="Segment totals are reconciled against this.")
                st.text_input("Deduplication rule (needed if cross-membership exceeds the threshold)", value=ov.get("dedup_rule", ""),
                              key=state.k("ov_rule"), on_change=_save_overlap)

        with st.container(key="card_contrib"):
            theme.card_title("Contribution preview", "Share of base TAM by segment")
            res = calc.calculate(m, m["scenarios"]["Base"])
            contrib = seg_rules.contributions(res)
            if res["total"] is None:
                st.markdown("<div class='note sm'>Complete every segment input to preview contribution. Missing values are never treated as zero.<br>"
                            + html.escape("; ".join(res["missing"][:4])) + "</div>", unsafe_allow_html=True)
            else:
                fig = go.Figure(go.Pie(labels=[c["unit"] for c in contrib], values=[c["value"] for c in contrib], hole=0.62, sort=False,
                                       marker=dict(colors=PALETTE[:len(contrib)]), textinfo="none",
                                       hovertemplate="%{label}: %{percent}<extra></extra>"))
                fig.update_layout(height=250, margin=dict(l=0, r=0, t=0, b=0), showlegend=False, paper_bgcolor="rgba(0,0,0,0)",
                                  annotations=[dict(text=f"<b>{calc.money(res['total'], 2)}</b><br><span style='font-size:12px;color:#5B6B82'>base TAM</span>",
                                                    showarrow=False, font=dict(size=22, color=theme.INK))])
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
                for col, c in zip(PALETTE, contrib):
                    st.markdown(f"<div style='display:flex;justify-content:space-between;font-size:13px;color:{theme.MUTED};padding:2px 0'>"
                                f"<span><span style='color:{col}'>●</span>&nbsp; {html.escape(c['unit'])}</span><b style='color:{theme.INK}'>{c['share']:.0%}</b></div>",
                                unsafe_allow_html=True)


def _editor(m: dict, terms: list[dict]) -> None:
    if not m["segments"]:
        st.caption("Add a segment first.")
        return
    rows = []
    for s in m["segments"]:
        row = {"Segment": s["name"]}
        for t in terms:
            v = m["evidence"][calc.metric_id(t["key"], s["name"])]["value"]
            row[t["label"]] = None if v is None else (v * 100 if t["kind"] == "share" else v)
        rows.append(row)
    df = pd.DataFrame(rows).set_index("Segment")
    cfg = {t["label"]: st.column_config.NumberColumn(t["label"] + (" (%)" if t["kind"] == "share" else f" ({t['unit']})"), min_value=0.0) for t in terms}
    edited = st.data_editor(df, column_config=cfg, key=state.k("seg_editor"), width="stretch")
    changed = False
    for name in edited.index:
        for t in terms:
            old, new = df.loc[name, t["label"]], edited.loc[name, t["label"]]
            if pd.isna(new) or (not pd.isna(old) and abs(float(old) - float(new)) < 1e-9):
                continue
            val = float(new) / 100.0 if t["kind"] == "share" else float(new)
            evidence_registry.set_value_user_override(m, calc.metric_id(t["key"], name), val)
            changed = True
    if changed:
        st.rerun()
