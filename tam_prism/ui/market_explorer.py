"""Panel 1: Market Explorer. Define the boundary before any research or calculation."""
from __future__ import annotations

import html

import streamlit as st

from domain import config
from domain import model as mdl
from domain import validation
from intelligence import classifier, market_parser, methodology_selector, research_planner

from . import state, theme

MARKET_FIELDS = ["service", "customer_industry", "country", "region", "segment_label", "year", "currency", "boundary", "method_choice"]


def _geo_options() -> list[str]:
    out = []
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


def _load_demo() -> None:
    state.load(mdl.demo_model())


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
    seeds = {"me_brief": mk.get("brief", ""), "me_service": mk["service"] or None, "me_industry": mk["customer_industry"] or None,
             "me_geo": _geo_value(mk), "me_segment": mk["segment_label"] or None, "me_year": int(mk["year"]),
             "me_currency": mk["currency"], "me_method": mk.get("method_choice", "auto"), "me_boundary": mk.get("boundary", "TAM")}
    for key, val in seeds.items():
        st.session_state.setdefault(state.k(key), val)


def render(m: dict) -> None:
    mk = m["market"]
    cfg = config.geographies()
    ind = config.industries()
    _seed(mk)
    left, right = st.columns([1.9, 1], gap="medium")

    with left, st.container(key="card_market"):
        theme.card_title("Market definition", "Natural-language brief + structured controls")
        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
        brief = c1.text_area("Ask in plain language", key=state.k("me_brief"), height=80,
                             placeholder="e.g. Size annual outsourced IT services for healthcare SMEs in California, base year 2026.")
        c2.button("Interpret", type="primary", on_click=_interpret, key=state.k("interpret"), width="stretch")

        for amb in st.session_state.get("interp_amb", []):
            st.markdown(f"<div class='warnbox'>⚠ {html.escape(amb)}</div><div style='height:6px'></div>", unsafe_allow_html=True)

        services = [s["name"] for s in ind["services"]]
        industries = [s["name"] for s in ind["customer_industries"]]
        geos = _geo_options()
        choices = ["auto"] + list(config.methods())
        a, b = st.columns(2)
        svc = a.selectbox("Service category", _with(services, mk["service"]), accept_new_options=True,
                          key=state.k("me_service"), placeholder="e.g. IT outsourcing")
        cust = b.selectbox("Customer industry", _with(industries, mk["customer_industry"]), accept_new_options=True,
                           key=state.k("me_industry"), placeholder="e.g. Healthcare")
        a, b = st.columns(2)
        geo = a.selectbox("Geography", geos, key=state.k("me_geo"),
                          help="The system never silently substitutes national data for a state.")
        seg = b.selectbox("Customer segment", _with(ind["segment_labels"], mk["segment_label"]), accept_new_options=True,
                          key=state.k("me_segment"), placeholder="e.g. SMEs (10-249 employees)")
        a, b = st.columns(2)
        year = a.number_input("Base year", min_value=2000, max_value=2100, step=1, key=state.k("me_year"))
        cur = b.selectbox("Reporting currency", cfg["currencies"], key=state.k("me_currency"))
        a, b = st.columns(2)
        rec_method, reason = methodology_selector.recommend(svc or "")
        meth = a.selectbox("Methodology", choices, key=state.k("me_method"),
                           format_func=lambda x: f"Auto-select: {config.methods()[rec_method]['label'].lower()}" if x == "auto" else config.methods()[x]["label"],
                           help="AI recommends; the user decides.")
        bnd = b.radio("TAM / SAM / SOM boundary", cfg["boundary_types"], horizontal=True, key=state.k("me_boundary"),
                      help="TAM = full defined opportunity. SAM = servable portion. SOM = realistically obtainable portion.")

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
            st.markdown("<div class='note sm'>Candidate classification codes. Confirm before research:<br>" + "<br>".join(lines) + "</div>",
                        unsafe_allow_html=True)
        st.caption(f"Method recommendation: {reason}")

        # sync widgets -> model (re-scoping marks only the affected evidence stale)
        country, _, region = geo.partition(" > ")
        new = dict(mk, brief=brief, service=svc or "", customer_industry=cust or "", country=country, region=region,
                   segment_label=seg or "", year=int(year), currency=cur, boundary=bnd, method_choice=meth)
        if any(new.get(k) != mk.get(k) for k in MARKET_FIELDS + ["brief"]):
            _apply(m, new)
            st.rerun()

        b1, b2, _ = st.columns([1.3, 1.3, 2])
        b1.button("Load demo pack", on_click=_load_demo, key=state.k("demo"), help="Illustrative synthetic data from the blueprint mockups.")
        b2.button("Start blank market", on_click=_blank, key=state.k("blank"))

    with right:
        with st.container(key="card_defq"):
            dq = validation.definition_quality(m)
            done = sum(d["ok"] for d in dq)
            theme.card_title("Definition quality", "Live boundary checks before research")
            st.markdown(theme.pill(f"{done}/{len(dq)} COMPLETE", "green" if done == len(dq) else "amber"), unsafe_allow_html=True)
            for d in dq:
                tone = d.get("tone") if d["ok"] and d.get("tone") else ("green" if d["ok"] else "red")
                st.markdown(theme.kv(d["label"], d["value"], tone), unsafe_allow_html=True)
        with st.container(key="card_plan"):
            theme.card_title("Research plan preview", "Inputs needed for the selected method")
            for it in research_planner.preview_items(m):
                st.markdown(f"<div style='background:#F8FAFC;border:1px solid #E6ECF2;border-radius:12px;padding:9px 14px;margin-bottom:9px'>"
                            f"<div class='rowtitle'>{html.escape(it['title'])}</div><div class='sm'>{html.escape(it['hint'])}</div></div>",
                            unsafe_allow_html=True)
            route = research_planner.route_for(m["market"])
            st.caption("Source routing for " + route["label"] + ": " + ", ".join(route["preferred"][:3]))
