"""TAM Prism: AI-assisted, auditable market-sizing workspace.

Run from this folder:   streamlit run app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="TAM Prism", page_icon="🔷", layout="wide", initial_sidebar_state="expanded")

from domain import validation  # noqa: E402
from intelligence import llm  # noqa: E402
from ui import (calculation_studio, executive_insights, market_explorer, research_studio, scenario_lab,  # noqa: E402
                segmentation, state, theme)
from ui import validation as validation_ui  # noqa: E402

state.init()
m = state.model()
step = st.session_state["step"]
theme.css(step)

# ---------------------------------------------------------------- sidebar: guided rail + model health
locked = state.researching()
with st.sidebar:
    st.markdown("<div class='brand'>TAM PRISM</div>", unsafe_allow_html=True)
    for i, name in enumerate(theme.STEPS, 1):
        if st.button(name, key=f"nav_{i}", width="stretch", disabled=locked):
            st.session_state["step"] = i
            st.rerun()
    gate = validation.release_gate(m)
    st.markdown(
        f"<div class='health'><b>MODEL HEALTH</b><br>{len(gate['blockers'])} blocker(s) • {len(gate['pending'])} review(s) pending<br>"
        f"Evidence quality {gate['score']['overall']}/100<br>{'Researched inputs' if (m.get('research_log') or {}).get('saved') else 'No research yet'}</div>",
        unsafe_allow_html=True)
    with st.expander("Local model"):
        installed = llm.available()
        st.session_state["use_llm"] = st.checkbox("Explanations",
                                                  value=st.session_state["use_llm"], disabled=locked or not installed)
        if installed:
            st.session_state["llm_model"] = st.selectbox("Local model", installed, index=0, disabled=locked)
        else:
            st.caption("No local model detected. Explanations use the built-in text.")

# ---------------------------------------------------------------- main panel
theme.header(step)
PANELS = {1: market_explorer, 2: research_studio, 3: segmentation, 4: calculation_studio,
          5: scenario_lab, 6: validation_ui, 7: executive_insights}
PANELS[step].render(m)
theme.nav_footer(step, m, locked=locked)
if locked:
    with st.spinner("Claude is researching this market and filling every input. Parameters stay locked until it finishes."):
        from intelligence import research_run
        m["research_log"] = research_run.run_claude(m, st.session_state.get("llm_model") or "llama3.2")
    st.session_state["researching"] = False
    if (m.get("research_log") or {}).get("saved"):
        st.session_state["step"] = 2
    st.rerun()
