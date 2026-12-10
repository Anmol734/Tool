"""Panel 5: Scenario & Benchmark Lab. Editable Low/Base/High, independent benchmark and sensitivity."""
from __future__ import annotations

import copy
import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from domain import calculations as calc
from domain import scenarios, sensitivity

from . import state, theme

money = calc.money
BAR_COLORS = [theme.TEAL, theme.BLUE, theme.PURPLE, theme.AMBER, "#D94B8B"]


def _ver() -> int:
    return st.session_state.get("sc_ver", 0)


def _key(name: str) -> str:
    return f"{name}_{state.epoch()}_{_ver()}"


def _set_adj(scen: str, drv: str, widget_key: str) -> None:
    m = state.model()
    m["scenarios"][scen]["adj"][drv] = st.session_state[widget_key] / 100.0
    m["published"] = None


def _set_infl(scen: str, widget_key: str) -> None:
    m = state.model()
    m["scenarios"][scen]["inflation"] = st.session_state[widget_key] / 100.0
    m["published"] = None


def _reset_infl(scen: str) -> None:
    state.model()["scenarios"][scen]["inflation"] = None
    st.session_state["sc_ver"] = _ver() + 1


def _save_baseline() -> None:
    m = state.model()
    m["baseline"] = copy.deepcopy(m["scenarios"]["Base"])


def _save_benchmark() -> None:
    ss, m = st.session_state, state.model()
    v = ss.get(state.k("bm_val"))
    if not v:
        ss["bm_msg"] = "Enter a value, or remove the benchmark to show 'unavailable'."
        return
    if not (ss.get(state.k("bm_pub")) and ss.get(state.k("bm_url"))):
        ss["bm_msg"] = "A benchmark needs a publisher and a URL. Nothing is shown without a source."
        return
    m["benchmark"] = {"value": float(v), "unit": "USD/year", "publisher": ss[state.k("bm_pub")], "url": ss[state.k("bm_url")],
                      "publication_date": ss.get(state.k("bm_date"), ""), "data_year": int(ss.get(state.k("bm_dyear"), m["market"]["year"])),
                      "scope": {k: bool(ss.get(state.k(f"bm_{k}"))) for k, _ in scenarios.BENCHMARK_FLAGS},
                      "note": ss.get(state.k("bm_note"), ""), "illustrative": False}
    ss["bm_msg"] = "Benchmark saved."
    m["published"] = None


def _remove_benchmark() -> None:
    state.model()["benchmark"] = None
    state.model()["published"] = None
    st.session_state["bm_msg"] = "Benchmark removed. The lab will show “Benchmark unavailable”."


def render(m: dict) -> None:
    results = scenarios.calculate_scenarios(m)
    base = results["Base"]["total"]
    bench = m.get("benchmark")
    bval = bench["value"] if bench and bench.get("value") is not None else None
    comp, comp_msg = scenarios.comparability(bench)
    left, right = st.columns([1.75, 1], gap="medium")

    with left, st.container(key="card_scen"):
        theme.card_title("Scenario comparison", "Low / Base / High are editable; the Industry Benchmark remains independent")
        if base is None:
            st.error("Base TAM cannot be calculated: " + "; ".join(results["Base"]["missing"][:4]) + ". Complete the inputs first.")
        tiles = st.columns(4)
        def tile(col, label, val, delta, tone):
            bg, fg = theme.TONES[tone]
            col.markdown(f"<div class='kpi' style='background:{bg}'><div class='k' style='color:{fg}'>{label}</div>"
                         f"<div class='v'>{val}</div><div class='d' style='color:{fg}'>{delta}</div></div>", unsafe_allow_html=True)
        def pct(v):
            p = scenarios.pct_vs_base(v, base)
            return "n/a" if p is None else f"{p:+.0%}"
        tile(tiles[0], "LOW", money(results["Low"]["total"]), pct(results["Low"]["total"]), "blue")
        tile(tiles[1], "BASE", money(base), "Current", "teal")
        tile(tiles[2], "HIGH", money(results["High"]["total"]), pct(results["High"]["total"]), "purple")
        tile(tiles[3], "BENCHMARK", money(bval) if bval is not None else "Unavailable",
             f"{pct(bval)} vs base" if bval is not None else "No sourced value", "amber")

        labels = ["Low", "Base", "High"] + (["Benchmark"] if bval is not None else [])
        vals = [results["Low"]["total"], base, results["High"]["total"]] + ([bval] if bval is not None else [])
        colors = [theme.BLUE, theme.TEAL, theme.PURPLE, theme.AMBER][:len(labels)]
        if any(v is not None for v in vals):
            fig = go.Figure(go.Bar(x=labels, y=[v or 0 for v in vals], marker_color=colors, width=0.42,
                                   text=[money(v, 0) if v is not None else "n/a" for v in vals], textposition="outside",
                                   hovertemplate="%{x}: %{y:$,.0f}<extra></extra>"))
            fig.update_layout(height=330, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="white", paper_bgcolor="white",
                              yaxis=dict(visible=False), xaxis=dict(showline=True, linecolor="#DDE5EC", tickfont=dict(color=theme.MUTED)),
                              showlegend=False)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        tone = {"DIRECT": theme.GREEN, "PARTIAL": theme.AMBER, "NOT COMPARABLE": theme.RED, "UNAVAILABLE": theme.MUTED}[comp]
        st.markdown(f"<div class='note'><div style='font-weight:800;color:{tone}'>Benchmark comparability: {comp}</div>"
                    f"<div class='sm' style='font-size:14px;margin-top:4px'>{html.escape(comp_msg)}</div>"
                    + (f"<div class='sm' style='margin-top:4px'>Source: {html.escape(bench['publisher'])}"
                       f"{' (ILLUSTRATIVE)' if bench.get('illustrative') else ''}"
                       + (f" • <a href='{html.escape(bench['url'])}' target='_blank'>link</a>" if bench.get("url") else "") + "</div>" if bench else "")
                    + "</div>", unsafe_allow_html=True)

        # delta explanation
        d = scenarios.delta_explanation(m)
        st.write("")
        if d["total_delta"] is None:
            st.caption("Delta explanation appears once Base is calculable and a baseline is saved.")
        elif not d["items"]:
            st.caption("Delta vs saved baseline: no assumption has changed.")
        else:
            lines = "".join(f"<li>{html.escape(_driver_name(m, i['driver']))}: {_fmt_adj(i['from'])} → {_fmt_adj(i['to'])} "
                            f"({'+' if (i['effect'] or 0) >= 0 else '−'}{money(abs(i['effect'] or 0))})</li>" for i in d["items"])
            st.markdown(f"<div class='note'><b>Delta explanation:</b> Base moved from {money(d['from'])} to {money(d['to'])} "
                        f"({'+' if d['total_delta'] >= 0 else '−'}{money(abs(d['total_delta']))}). Caused by:<ul style='margin:4px 0 0 18px'>{lines}</ul></div>",
                        unsafe_allow_html=True)
        st.button("Save current Base as baseline", on_click=_save_baseline, key=state.k("savebase"))
        with st.expander("Independent Industry Benchmark: import or edit (locked by default)"):
            _benchmark_form(m, bench)

    with right:
        with st.container(key="card_assume"):
            theme.card_title("Assumption controls", "Changes recalculate instantly and preserve provenance")
            scen = st.radio("Scenario being edited", scenarios.SCENARIO_NAMES, index=1, horizontal=True, key=state.k("sc_edit"))
            spec = calc.spec_for(m["method"])
            sc = m["scenarios"][scen]
            for t in calc.active_terms(spec, m):
                wk = _key(f"sl_{scen}_{t['scenario_key']}")
                st.slider(f"{t['scenario_label']} (change vs evidence)", -50, 100, int(round(sc["adj"].get(t["scenario_key"], 0.0) * 100)), 1,
                          format="%d%%", key=wk, on_change=_set_adj, args=(scen, t["scenario_key"], wk))
            infl = calc.effective_inflation(m, sc)
            if infl is None:
                st.warning("Inflation index is missing. Add it in AI Research; it is not assumed to be zero.")
            else:
                wk = _key(f"infl_{scen}")
                st.slider("Inflation (annual)", 0.0, 10.0, float(round(infl * 100, 2)), 0.1, format="%.1f%%", key=wk,
                          on_change=_set_infl, args=(scen, wk))
                if sc.get("inflation") is not None:
                    st.button("Use sourced inflation value", key=_key(f"rinf_{scen}"), on_click=_reset_infl, args=(scen,))
            fx = m["evidence"].get(calc.metric_id("fx", calc.MARKET_UNIT))
            st.markdown(theme.kv("FX rate date", fx["retrieved_at"] if fx and fx["value"] is not None else "missing"), unsafe_allow_html=True)
            if m["market"]["currency"] == "USD":
                st.caption("Reporting currency is USD: no FX conversion is applied.")

        with st.container(key="card_sens"):
            theme.card_title("Sensitivity", "Largest drivers of result variance")
            sens = sensitivity.one_way(m)
            if not sens:
                st.caption("Sensitivity needs a calculable Base case.")
            for i, s in enumerate(sens):
                col = BAR_COLORS[i % len(BAR_COLORS)]
                st.markdown(f"<div class='sm' style='margin-top:6px'>{html.escape(s['driver'])} <span style='float:right'>tested {html.escape(s['range'])}</span></div>"
                            f"<div style='display:flex;align-items:center;gap:8px'><div class='bar-wrap'><div class='bar' style='width:{max(s['index'], 2)}%;background:{col}'></div></div>"
                            f"<b style='width:34px;text-align:right;font-size:13px'>{s['index']}</b></div>", unsafe_allow_html=True)
            if sens:
                st.caption("Index 100 = largest swing in TAM. Each driver moves across its own Low–High range with all others at Base.")
                with st.expander("Table view of this chart"):
                    st.dataframe(pd.DataFrame([{"Driver": s["driver"], "Tested range": s["range"], "TAM at low": money(s["low"]),
                                                "TAM at high": money(s["high"]), "Swing": money(s["swing"]), "Index": s["index"]} for s in sens]),
                                 hide_index=True, width="stretch")


def _driver_name(m: dict, key: str) -> str:
    if key == "inflation":
        return "Inflation"
    for t in calc.spec_for(m["method"])["terms"]:
        if t["scenario_key"] == key:
            return t["scenario_label"]
    return key


def _fmt_adj(v) -> str:
    return "sourced" if v is None else (f"{v:+.0%}" if abs(v) < 1 else f"{v:.1%}")


def _benchmark_form(m: dict, bench: dict | None) -> None:
    ss = st.session_state
    a, b = st.columns(2)
    a.number_input("Benchmark value (USD per year)", min_value=0.0, step=1_000_000.0, format="%.0f", key=state.k("bm_val"),
                   value=float(bench["value"]) if bench and bench.get("value") else 0.0)
    b.number_input("Data year", min_value=1990, max_value=2100, step=1, key=state.k("bm_dyear"),
                   value=int((bench or {}).get("data_year") or m["market"]["year"]))
    a, b = st.columns(2)
    a.text_input("Publisher", key=state.k("bm_pub"), value=(bench or {}).get("publisher", ""))
    b.text_input("Source URL", key=state.k("bm_url"), value=(bench or {}).get("url", ""))
    st.text_input("Publication date (YYYY-MM-DD)", key=state.k("bm_date"), value=(bench or {}).get("publication_date", ""))
    st.caption("Comparability: tick every dimension where the benchmark matches your market definition.")
    cols = st.columns(2)
    for i, (k, label) in enumerate(scenarios.BENCHMARK_FLAGS):
        cols[i % 2].checkbox(label, key=state.k(f"bm_{k}"), value=bool((bench or {}).get("scope", {}).get(k, False)))
    st.text_input("Note", key=state.k("bm_note"), value=(bench or {}).get("note", ""))
    c1, c2 = st.columns(2)
    c1.button("Save benchmark", type="primary", on_click=_save_benchmark, key=state.k("bm_save"))
    c2.button("Remove benchmark", on_click=_remove_benchmark, key=state.k("bm_rm"))
    if ss.get("bm_msg"):
        st.caption(ss["bm_msg"])
    st.caption("The benchmark never uses the Low/Base/High assumptions. If no credible source exists, leave it unavailable.")
