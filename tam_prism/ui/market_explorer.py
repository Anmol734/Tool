"""Panel 1: Market Explorer. Define the boundary before any research or calculation."""
from __future__ import annotations

import html
import os

import streamlit as st

from domain import config
from domain import model as mdl
from domain import validation
from intelligence import classifier, market_parser, methodology_selector, research_planner

from . import state, theme

MARKET_FIELDS = ["service", "customer_industry", "country", "region", "segment_label", "year", "currency", "boundary", "method_choice"]


def _geo_options() -> list[str]:
    out = [""]
    for cname, c in config.geographies()["countries"].items():
        out.append(cname)
        out += [f"{cname} > {r}" for r in c["regions"]]
    return out


def _with(options: list[str], current: str) -> list[str]:
    return options if (not current or current in options) else [current] + options


def _geo_value(market: dict) -> str:
    return mdl.geo_label(market)


def _interpret() -> None:
    m = state.model()
    brief = st.session_state.get(state.k("me_brief"), "")
    res = market_parser.parse_brief(brief, st.session_state.get("use_llm", False), st.session_state.get("llm_model", "llama3.2"))
    f = res["fields"]
    new = dict(m["market"], brief=brief)
    for key in ("service", "customer_industry", "country", "region", "segment_label", "currency", "boundary"):
        if f.get(key):
            new[key] = f[key]
    if f.get("country") and not f.get("region"):
        new["region"] = ""
    if f.get("year"):
        new["year"] = f["year"]
    st.session_state["interp_amb"] = res["ambiguities"]
    _apply(m, new)
    # push parsed values into the bound widgets (allowed inside a callback)
    st.session_state[state.k("me_service")] = new["service"]
    st.session_state[state.k("me_industry")] = new["customer_industry"]
    st.session_state[state.k("me_geo")] = _geo_value(new)
    st.session_state[state.k("me_segment")] = new["segment_label"]
    st.session_state[state.k("me_year")] = int(new["year"])
    st.session_state[state.k("me_currency")] = new["currency"]
    st.session_state[state.k("me_boundary")] = new["boundary"]


def _blank() -> None:
    state.load(mdl.new_model())


def _apply(m: dict, new: dict) -> None:
    changed = [k for k in MARKET_FIELDS if new.get(k) != m["market"].get(k)]
    m["market"] = new
    if not changed and m["method"] == methodology_selector.resolve(new)[0]:
        return
    m["method"] = methodology_selector.resolve(new)[0]
    mdl.mark_stale(m, changed)
    state.touch(m)


def _seed(mk: dict) -> None:
    """Seed epoch-scoped widget state from the model once (avoids default-vs-session-state conflicts)."""
    countries = config.geographies()["countries"]
    if mk.get("country") and mk["country"] not in countries:
        mk["country"] = ""
        mk["region"] = ""
    geo = _geo_value(mk)
    if geo not in _geo_options():
        geo = ""
        mk["country"] = ""
        mk["region"] = ""
    seeds = {"me_brief": mk.get("brief", ""), "me_service": mk["service"] or None, "me_industry": mk["customer_industry"] or None,
             "me_geo": geo, "me_segment": mk["segment_label"] or None, "me_year": int(mk["year"]),
             "me_currency": mk["currency"], "me_method": mk.get("method_choice", "auto"), "me_boundary": mk.get("boundary", "TAM")}
    for key, val in seeds.items():
        st.session_state.setdefault(state.k(key), val)


def _begin_research() -> None:
    state.begin_research("claude")


def render(m: dict) -> None:
    mk = m["market"]
    cfg = config.geographies()
    ind = config.industries()
    locked = state.researching()
    _seed(mk)
    if locked:
        st.info("Market parameters are locked while research is running.")
    left, right = st.columns([1.9, 1], gap="medium")

    with left, st.container(key="card_market"):
        theme.card_title("Market definition")
        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
        brief = c1.text_area("Market brief", key=state.k("me_brief"), height=80, disabled=locked)
        c2.button("Interpret", type="primary", on_click=_interpret, key=state.k("interpret"), width="stretch", disabled=locked)

        for amb in st.session_state.get("interp_amb", []):
            st.markdown(f"<div class='warnbox'>⚠ {html.escape(amb)}</div><div style='height:6px'></div>", unsafe_allow_html=True)

        services = [s["name"] for s in ind["services"]]
        industries = [s["name"] for s in ind["customer_industries"]]
        geos = _geo_options()
        choices = ["auto"] + list(config.methods())
        a, b = st.columns(2)
        svc = a.selectbox("Service", _with(services, mk["service"]), accept_new_options=True,
                          key=state.k("me_service"), disabled=locked)
        cust = b.selectbox("Customer industry", _with(industries, mk["customer_industry"]), accept_new_options=True,
                           key=state.k("me_industry"), disabled=locked)
        a, b = st.columns(2)
        geo = a.selectbox("Geography", geos, key=state.k("me_geo"), disabled=locked,
                          format_func=lambda x: "—" if x == "" else x)
        seg = b.selectbox("Customer segment", _with(ind["segment_labels"], mk["segment_label"]), accept_new_options=True,
                          key=state.k("me_segment"), disabled=locked)
        a, b = st.columns(2)
        year = a.number_input("Base year", min_value=2000, max_value=2100, step=1, key=state.k("me_year"), disabled=locked)
        cur = b.selectbox("Reporting currency", cfg["currencies"], key=state.k("me_currency"), disabled=locked)
        a, b = st.columns(2)
        rec_method, _reason = methodology_selector.recommend(svc or "")
        meth = a.selectbox("Methodology", choices, key=state.k("me_method"), disabled=locked,
                           format_func=lambda x: config.methods()[rec_method]["label"] if x == "auto" else config.methods()[x]["label"])
        bnd = b.radio("Boundary", cfg["boundary_types"], horizontal=True, key=state.k("me_boundary"), disabled=locked)

        # classification (AI-assisted, candidate only)
        codes = classifier.map_industry(svc or "", cust or "")
        lines = []
        if codes["service"]:
            s = codes["service"]
            lines.append(f"<b>Service</b> → NAICS {html.escape(s['naics'])} • NACE {html.escape(s['nace'])} • ISIC {html.escape(s['isic'])} "
                         f"<span class='sm'>(confidence {codes['service_confidence']:.0%})</span>")
        if codes["industry"]:
            s = codes["industry"]
            lines.append(f"<b>Buyer industry</b> → NAICS {html.escape(s['naics'])} • NACE {html.escape(s['nace'])} • ISIC {html.escape(s['isic'])} "
                         f"<span class='sm'>(confidence {codes['industry_confidence']:.0%})</span>")
        if lines:
            st.markdown("<div class='note sm'>" + "<br>".join(lines) + "</div>", unsafe_allow_html=True)

        # sync widgets -> model (re-scoping marks only the affected evidence stale)
        country, _, region = geo.partition(" > ")
        if country and country not in cfg["countries"]:
            country, region = "", ""
        new = dict(mk, brief=brief, service=svc or "", customer_industry=cust or "", country=country, region=region,
                   segment_label=seg or "", year=int(year), currency=cur, boundary=bnd, method_choice=meth)
        if not locked and any(new.get(k) != mk.get(k) for k in MARKET_FIELDS + ["brief"]):
            _apply(m, new)
            st.rerun()

        has_key = bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
        st.button("Research", type="primary", disabled=locked or not has_key, key=state.k("research"),
                  on_click=_begin_research)
        log = m.get("research_log") or {}
        if not locked and log.get("error"):
            st.error(log["error"])
        if not has_key:
            st.caption("ANTHROPIC_API_KEY is not set.")

        st.button("Clear market", on_click=_blank, key=state.k("blank"), disabled=locked)

    with right:
        with st.container(key="card_defq"):
            dq = validation.definition_quality(m)
            done = sum(d["ok"] for d in dq)
            theme.card_title("Definition")
            st.markdown(theme.pill(f"{done}/{len(dq)} COMPLETE", "green" if done == len(dq) else "amber"), unsafe_allow_html=True)
            for d in dq:
                tone = d.get("tone") if d["ok"] and d.get("tone") else ("green" if d["ok"] else "red")
                st.markdown(theme.kv(d["label"], d["value"], tone), unsafe_allow_html=True)
        with st.container(key="card_plan"):
            theme.card_title("Inputs")
            for it in research_planner.preview_items(m):
                st.markdown(f"<div style='background:#F8FAFC;border:1px solid #E6ECF2;border-radius:12px;padding:9px 14px;margin-bottom:9px'>"
                            f"<div class='rowtitle'>{html.escape(it['title'])}</div></div>",
                            unsafe_allow_html=True)
