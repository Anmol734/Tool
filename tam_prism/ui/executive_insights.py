"""Panel 7: Executive Insights. The 30-second answer, with drill-down for every number."""
from __future__ import annotations

import html

import streamlit as st

from domain import calculations as calc
from domain import validation as rules
from intelligence import llm
from reporting import executive_brief, export_ledger, payload

from . import state, theme
from .segmentation import PALETTE

money = calc.money


def _publish() -> None:
    from research import evidence_registry
    m = state.model()
    try:
        rules.publish(m)
        evidence_registry.save_published(m)
    except ValueError as exc:
        st.session_state["publish_msg"] = str(exc)


def _goto_validation() -> None:
    st.session_state["step"] = 6


def narrative(p: dict, use_llm: bool, model_name: str) -> tuple[str, str]:
    """Written ONLY from the structured payload, so it cannot change a number."""
    facts = (f"{p['title']}. Base {money(p['base'])}, range {money(p['low'])} to {money(p['high'])}. "
             f"Method: {p['method_label']}. Evidence quality {p['evidence_quality']['overall']}/100. "
             + " ".join(p["decisions"]))
    if use_llm:
        out = llm.generate("Write a 4-sentence executive summary for a decision-maker. Use ONLY the facts below, add no new "
                           "numbers or sources, and state the main caveat.\n" + facts, model_name)
        if out:
            return out, f"AI-drafted by local model '{model_name}' from the structured payload."
    return facts, "Deterministic summary (no local model in use)."


def render(m: dict) -> None:
    p = payload.build(m)
    gate = p["gate"]
    with st.container(key="card_exec"):
        st.markdown(f"<div class='card-title'>{html.escape(p['title'])}</div>"
                    f"<div class='card-sub'>Base year {m['market']['year']} • {m['market']['currency']} • {p['method_label']}"
                    f"{' • ILLUSTRATIVE DATA' if p['illustrative'] else ''}</div>", unsafe_allow_html=True)
        if p["base"] is None:
            st.error("No headline yet: " + "; ".join(p["missing"][:4]) + ". Complete the inputs in earlier steps. Missing is never treated as zero.")
        k = st.columns(4)
        bench = p["benchmark"]
        cards = [("BASE TAM", money(p["base"]), theme.TEAL, ""),
                 ("LOW–HIGH", f"{money(p['low'])}–{money(p['high'])}", theme.PURPLE, ""),
                 ("INDUSTRY BENCHMARK", money(bench["value"]) if bench["value"] is not None else "Unavailable", theme.AMBER,
                  bench["comparability"].title() if bench["value"] is not None else "no sourced value"),
                 ("EVIDENCE QUALITY", f"{p['evidence_quality']['overall']} / 100", theme.GREEN, "")]
        for col, (label, val, color, sub) in zip(k, cards):
            col.markdown(f"<div class='kpi-w'><div class='sm' style='font-weight:800;letter-spacing:.5px'>{label}</div>"
                         f"<div style='font-size:26px;font-weight:800;color:{color};margin-top:6px'>{val}</div>"
                         f"<div class='sm'>{sub or '&nbsp;'}</div></div>", unsafe_allow_html=True)
        st.write("")
        a, b = st.columns([1, 1.15], gap="medium")
        with a, st.container(key="card_comp"):
            theme.card_title("Market composition")
            top = max([c["value"] or 0 for c in p["contributions"]] + [1])
            for col, c in zip(PALETTE, p["contributions"]):
                w = 0 if c["value"] is None else max(2, int(100 * c["value"] / (top / 0.92)))
                st.markdown(f"<div class='sm' style='margin-top:12px'>{html.escape(c['unit'])}</div><div style='display:flex;align-items:center;gap:8px'>"
                            f"<div class='bar-wrap'><div class='bar' style='width:{w}%;background:{col}'></div></div>"
                            f"<b style='min-width:70px;font-size:13px'>{money(c['value'])}</b></div>", unsafe_allow_html=True)
            with st.expander("Table view"):
                st.dataframe([{"Segment": c["unit"], "Value": money(c["value"]), "Share": f"{c['share']:.0%}" if c["share"] is not None else "n/a"}
                              for c in p["contributions"]], hide_index=True, width="stretch")
        with b, st.container(key="card_dec"):
            theme.card_title("Decision summary")
            for i, d in enumerate(p["decisions"], 1):
                st.markdown(f"<div class='dec'><span class='num'>{i}</span><span>{html.escape(d)}</span></div>", unsafe_allow_html=True)
        st.write("")

        # release gate: exports only after the gate is satisfied and the version is published
        if not m.get("published"):
            if gate["blockers"]:
                st.error("Export is locked: " + "; ".join(f["title"] for f in gate["blockers"]) + ". Resolve these in Validation.")
                st.button("Open Validation", on_click=_goto_validation, key=state.k("ex_goval"))
            elif gate["pending"]:
                st.warning(f"Export is locked: {len(gate['pending'])} review(s) need acknowledgement in Validation.")
                st.button("Open Validation", on_click=_goto_validation, key=state.k("ex_goval2"))
            else:
                st.info("All checks passed. Publish this version to unlock the exports.")
                st.button("Publish this version", type="primary", on_click=_publish, key=state.k("ex_pub"))
        else:
            pub = m["published"]
            st.success(f"Published v{pub['version']} • checksum {pub['checksum']} • {pub['published_at']}")

        locked = not m.get("published")
        c1, c2, c3, c4 = st.columns([1.2, 1.4, 1.2, 2.2], vertical_alignment="center")
        pdf = executive_brief.brief_pdf(m, p) if not locked else None
        with c1, st.container(key="exp_primary"):
            if pdf:
                st.download_button("Export one-page brief", pdf, "tam_prism_brief.pdf", "application/pdf", disabled=locked, key=state.k("dl_pdf"))
            else:
                st.download_button("Export one-page brief", executive_brief.brief_html(m, p) if not locked else "", "tam_prism_brief.html",
                                   "text/html", disabled=locked, key=state.k("dl_html"))
        with c2, st.container(key="exp_csv"):
            st.download_button("Download calculation CSV", export_ledger.to_csv_bytes(export_ledger.ledger_df(m), p["illustrative"]) if not locked else "",
                               "tam_prism_calculation_ledger.csv", "text/csv", disabled=locked, key=state.k("dl_csv"))
        with c3, st.container(key="exp_reg"):
            st.download_button("Open source register", export_ledger.to_csv_bytes(export_ledger.source_register_df(m), p["illustrative"]) if not locked else "",
                               "tam_prism_source_register.csv", "text/csv", disabled=locked, key=state.k("dl_reg"))
        c4.markdown("<div class='good'><b style='color:#2E9E5B'>Key promise</b><br>Every KPI links back to inputs, formula and source.</div>",
                    unsafe_allow_html=True)

    with st.expander("Drill down: source register (every input, its source and its label)"):
        st.dataframe(export_ledger.source_register_df(m)[["label", "segment", "value", "unit", "data_year", "publisher", "url", "evidence_class",
                                                          "geo_fit", "review_status", "illustrative"]], hide_index=True, width="stretch")
    with st.expander("Draft executive narrative (optional AI, generated only from the structured result)"):
        if st.button("Draft narrative", key=state.k("narr")):
            text, how = narrative(p, st.session_state.get("use_llm", False), st.session_state.get("llm_model", "llama3.2"))
            st.write(text)
            st.caption(how)
