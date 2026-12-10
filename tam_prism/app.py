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
with st.sidebar:
    st.markdown("<div class='brand'>TAM PRISM</div><div class='brand-sub'>Defensible market sizing</div>", unsafe_allow_html=True)
    for i, name in enumerate(theme.STEPS, 1):
        if st.button(name, key=f"nav_{i}", width="stretch"):
            st.session_state["step"] = i
            st.rerun()
    gate = validation.release_gate(m)
    st.markdown(
        f"<div class='health'><b>MODEL HEALTH</b><br>{len(gate['blockers'])} blocker(s) • {len(gate['pending'])} review(s) pending<br>"
        f"Evidence quality {gate['score']['overall']}/100<br>{'Illustrative demo data loaded' if m.get('illustrative') else 'User data'}</div>",
        unsafe_allow_html=True)
    with st.expander("AI settings (optional)"):
        st.caption("AI only interprets, classifies, plans and explains. All arithmetic stays in Python. "
                   "Works offline without a model.")
        installed = llm.available()
        st.session_state["use_llm"] = st.checkbox("Use local model (Ollama)", value=st.session_state["use_llm"], disabled=not installed,
                                                  help="Install Ollama and run `ollama pull llama3.2`." if not installed else None)
        if installed:
            st.session_state["llm_model"] = st.selectbox("Model", installed, index=0)
        else:
            st.caption("No local model detected. Deterministic rules are used.")

# ---------------------------------------------------------------- main panel
theme.header(step)
PANELS = {1: market_explorer, 2: research_studio, 3: segmentation, 4: calculation_studio,
          5: scenario_lab, 6: validation_ui, 7: executive_insights}
PANELS[step].render(m)
theme.nav_footer(step, m)
