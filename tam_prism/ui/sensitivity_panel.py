"""Shared sensitivity analysis UI: tornado chart + ranked impact table."""
from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from domain import calculations as calc
from domain import sensitivity

from . import state, theme

money = calc.money


def _pct_label(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:+.0%}"


def render(m: dict, *, key_prefix: str = "sens") -> None:
    """Render one-way sensitivity for the current Base case."""
    theme.card_title("Sensitivity analysis")
    base = calc.calculate(m, m["scenarios"]["Base"])["total"]
    if base is None:
        st.caption("Complete the Base calculation to run sensitivity.")
        return

    mode = st.radio(
        "Test range",
        ["Scenario Low–High", "Equal shock ±10%", "Equal shock ±20%"],
        horizontal=True,
        key=state.k(f"{key_prefix}_mode"),
    )
    if mode.startswith("Equal shock ±20"):
        rows = sensitivity.equal_shock(m, -0.20, 0.20)
    elif mode.startswith("Equal shock ±10"):
        rows = sensitivity.equal_shock(m, -0.10, 0.10)
    else:
        rows = sensitivity.one_way(m)

    if not rows:
        st.caption("No drivers available for this method.")
        return

    head = sensitivity.summary(rows)
    k1, k2, k3 = st.columns(3)
    k1.markdown(
        f"<div class='kpi-w'><div class='sm' style='font-weight:800'>BASE</div>"
        f"<div style='font-size:22px;font-weight:800;color:{theme.TEAL};margin-top:4px'>{money(head['base'])}</div></div>",
        unsafe_allow_html=True)
    k2.markdown(
        f"<div class='kpi-w'><div class='sm' style='font-weight:800'>STRONGEST DRIVER</div>"
        f"<div style='font-size:18px;font-weight:800;color:{theme.INK};margin-top:6px'>{html.escape(head['strongest'])}</div>"
        f"<div class='sm'>{html.escape(head['strongest_range'])}</div></div>",
        unsafe_allow_html=True)
    k3.markdown(
        f"<div class='kpi-w'><div class='sm' style='font-weight:800'>LARGEST SWING</div>"
        f"<div style='font-size:22px;font-weight:800;color:{theme.PURPLE};margin-top:4px'>{money(head['strongest_swing'])}</div></div>",
        unsafe_allow_html=True)

    st.write("")
    _tornado(rows)
    st.write("")
    table = pd.DataFrame([{
        "Driver": r["driver"],
        "Tested range": r["range"],
        "TAM at low": money(r["low"]),
        "TAM at high": money(r["high"]),
        "Δ low": money(r["delta_low"]),
        "Δ high": money(r["delta_high"]),
        "% low": _pct_label(r["pct_low"]),
        "% high": _pct_label(r["pct_high"]),
        "Swing": money(r["swing"]),
        "Index": r["index"],
    } for r in rows])
    st.dataframe(table, hide_index=True, width="stretch")
    st.caption("One-way: each driver moves across its tested range while every other driver stays at Base.")


def _tornado(rows: list[dict]) -> None:
    """Classic tornado: deviation from Base, strongest driver at the top."""
    ordered = list(reversed(rows))  # plotly draws bottom-up
    drivers = [r["driver"] for r in ordered]
    lo = [r["delta_low"] if r["delta_low"] is not None else 0.0 for r in ordered]
    hi = [r["delta_high"] if r["delta_high"] is not None else 0.0 for r in ordered]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Low vs Base", y=drivers, x=lo, orientation="h",
        marker_color=theme.BLUE, hovertemplate="%{y}: %{x:$,.0f}<extra>Low vs Base</extra>",
    ))
    fig.add_trace(go.Bar(
        name="High vs Base", y=drivers, x=hi, orientation="h",
        marker_color=theme.TEAL, hovertemplate="%{y}: %{x:$,.0f}<extra>High vs Base</extra>",
    ))
    fig.update_layout(
        barmode="relative", height=max(220, 48 * len(drivers) + 60),
        margin=dict(l=10, r=10, t=20, b=10),
        plot_bgcolor="white", paper_bgcolor="white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        xaxis=dict(title="Change in TAM vs Base", showgrid=True, gridcolor="#EEF2F6",
                   zeroline=True, zerolinecolor=theme.INK, tickfont=dict(color=theme.MUTED)),
        yaxis=dict(tickfont=dict(color=theme.INK)),
        showlegend=True,
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
