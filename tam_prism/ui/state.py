"""Session-state helpers. The model dict is the single source of truth; widget keys carry an
'epoch' so loading/resetting a model cleanly re-initialises every bound widget."""
from __future__ import annotations

import streamlit as st

from domain import model as mdl


def init() -> None:
    if "model" not in st.session_state:
        st.session_state["model"] = mdl.demo_model()
        st.session_state["epoch"] = 0
        try:
            st.session_state["step"] = min(7, max(1, int(st.query_params.get("step", 1))))  # deep link: ?step=5
        except (TypeError, ValueError):
            st.session_state["step"] = 1
        st.session_state["use_llm"] = False
        st.session_state["llm_model"] = "llama3.2"


def model() -> dict:
    return st.session_state["model"]


def epoch() -> int:
    return st.session_state["epoch"]


def k(name: str) -> str:
    """Epoch-scoped widget key."""
    return f"{name}_{epoch()}"


def load(new_model: dict) -> None:
    st.session_state["model"] = new_model
    st.session_state["epoch"] += 1
    for key in [x for x in st.session_state if str(x).startswith(("inspect_", "interp_"))]:
        del st.session_state[key]


def touch(m: dict) -> None:
    """Any edit invalidates a previous publication and re-checks slots."""
    m["published"] = None
    mdl.ensure_slots(m)
