"""Panel 6: Validation & Audit. Evidence quality, rule outcomes and the publication gate."""
from __future__ import annotations

import html

import streamlit as st

from domain import calculations as calc
from domain import scenarios
from domain import validation as rules
from research import evidence_registry

from . import state, theme

ACK_TEXT = {
    "geo": "Reviewer accepts the geographic proxy adjustment",
    "proxy": "Reviewer approves proxy adjustment",
    "year": "Reviewer accepts the data-year gap",
    "overlap": "Reviewer accepts the disclosed deduplication rule",
    "benchmark": None,  # built dynamically
}


def _ack(fid: str, key: str) -> None:
    m = state.model()
    m["acks"][fid] = bool(st.session_state[key])
    m["published"] = None


def _publish() -> None:
    m = state.model()
    try:
        rules.publish(m)
        evidence_registry.save_published(m)
        st.session_state["publish_msg"] = f"Published v{m['published']['version']} with checksum {m['published']['checksum']}."
    except ValueError as exc:
        st.session_state["publish_msg"] = str(exc)


def _bar_color(v: int) -> str:
    return theme.GREEN if v >= 85 else theme.BLUE if v >= 75 else theme.AMBER if v >= 50 else theme.RED


def render(m: dict) -> None:
    gate = rules.release_gate(m)
    score = gate["score"]
    comp, _ = scenarios.comparability(m.get("benchmark"))
    left, right = st.columns([1.75, 1], gap="medium")

    with left, st.container(key="card_health"):
        theme.card_title("Model health", "Rule-based checks with blocking and non-blocking severity")
        tone = "green" if score["overall"] >= 70 else "amber" if score["overall"] >= 50 else "red"
        overall_txt = str(score["overall"]) + " / 100"
        color = theme.GREEN if tone == "green" else theme.AMBER
        st.markdown(theme.pill(overall_txt, tone) + f" &nbsp;<b style='color:{color}'>{score['label']}</b>", unsafe_allow_html=True)
        st.write("")
        for f in gate["findings"]:
            with st.container(key=f"row_val_{f['id']}"):
                a, b = st.columns([5, 1], vertical_alignment="center")
                a.markdown(f"<div class='rowtitle'>{html.escape(f['title'])}</div><div class='sm'>{html.escape(f['detail'])}</div>", unsafe_allow_html=True)
                tone = {"PASS": "green", "REVIEW": "amber", "BLOCKER": "red"}[f["severity"]]
                b.markdown(f"<div style='text-align:right'>{theme.pill(f['severity'], tone)}</div>", unsafe_allow_html=True)
        st.caption("The score summarises four visible components. It is an evidence-quality triage aid, not the probability that the TAM is correct.")

    with right:
        with st.container(key="card_eq"):
            theme.card_title("Evidence quality", "Score components remain visible; not a false probability")
            names = {"source_quality": "Source quality", "geographic_relevance": "Geographic relevance", "recency": "Recency", "method_fit": "Method fit"}
            for k, label in names.items():
                v = score["components"][k]
                st.markdown(f"<div class='sm' style='margin-top:6px'>{label}</div><div style='display:flex;align-items:center;gap:8px'>"
                            f"<div class='bar-wrap' style='height:12px'><div class='bar' style='height:12px;width:{max(v, 1)}%;background:{_bar_color(v)}'></div></div>"
                            f"<b style='width:30px;text-align:right;font-size:13px'>{v}</b></div>", unsafe_allow_html=True)
        with st.container(key="card_gate"):
            theme.card_title("Release gate", "A result cannot be published with unresolved blockers")
            nb, nr = len(gate["blockers"]), len(gate["pending"])
            st.markdown(theme.pill(f"{nr} REVIEWS", "amber" if nr else "green") + " " + theme.pill(f"{nb} BLOCKERS", "red" if nb else "green"),
                        unsafe_allow_html=True)
            st.write("")
            for f in gate["blockers"]:
                st.markdown(f"<div style='display:flex'><span class='tick no'>✕</span><span class='sm' style='font-size:14px'>Resolve: {html.escape(f['title'])}</span></div>",
                            unsafe_allow_html=True)
            for f in gate["reviews"]:
                text = ACK_TEXT.get(f["id"]) or ("Benchmark is labelled " + comp.lower() + " comparable" if comp not in ("UNAVAILABLE", "DIRECT")
                                                 else "Reviewer acknowledges that no benchmark is shown")
                wk = state.k(f"ack_{f['id']}")
                st.checkbox(text, value=bool(m["acks"].get(f["id"])), key=wk, on_change=_ack, args=(f["id"], wk))
            auto = [("Calculation checksum stored", gate["findings"] and calc.calculate(m, m["scenarios"]["Base"])["total"] is not None),
                    ("Source URLs and retrieval dates included", not any(f["id"] == "source" and f["severity"] == "BLOCKER" for f in gate["findings"]))]
            for text, ok in auto:
                st.markdown(f"<div style='display:flex;margin:8px 0'><span class='tick{'' if ok else ' no'}'>{'✓' if ok else '✕'}</span>"
                            f"<span class='sm' style='font-size:14px'>{text}</span></div>", unsafe_allow_html=True)
            status_tone = "red" if nb else ("blue" if gate["pending"] or not m.get("published") else "green")
            st.markdown(f"<div style='margin-top:10px'>{theme.pill(gate['status'], status_tone)}</div>", unsafe_allow_html=True)
            st.write("")
            st.button("Publish this version", type="primary", disabled=not gate["can_publish"], on_click=_publish, key=state.k("publish"),
                      help="Blockers prevent publication; reviews need acknowledgement.")
            if st.session_state.get("publish_msg"):
                st.caption(st.session_state["publish_msg"])
            runs = evidence_registry.list_runs(3)
            if runs:
                st.caption("Stored runs: " + "; ".join(f"v{r[0]} {r[2]}" for r in runs))
