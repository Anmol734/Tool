"""Visual language from the blueprint: light canvas, navy navigation, teal decision accents,
evidence-status pills and a persistent ILLUSTRATIVE PROTOTYPE label. Status never relies on colour
alone: every pill carries text (blueprint 8.4)."""
from __future__ import annotations

import html

import streamlit as st

NAVY, TEAL, BLUE, PURPLE, AMBER, GREEN, RED = "#12253F", "#0E9A8C", "#2D6BDB", "#7455D6", "#D68E18", "#2E9E5B", "#D94B4B"
INK, MUTED, LINE, CANVAS = "#12233D", "#5B6B82", "#E3E9F0", "#F4F7FA"

TONES = {  # tone -> (background, text)
    "green": ("#E1F4E8", GREEN), "amber": ("#FEF0D5", AMBER), "blue": ("#E6EEFF", BLUE),
    "purple": ("#ECE6FD", PURPLE), "red": ("#FCE4E4", RED), "teal": ("#DDF3F0", TEAL), "gray": ("#EDF1F5", MUTED),
}
PILL_TONE = {"Verified": "green", "PASS": "green", "Pass": "green", "Proxy": "amber", "Mixed": "amber", "REVIEW": "amber",
             "Review": "blue", "PARTIAL": "amber", "BLOCKER": "red", "Missing": "red", "Assumption": "red",
             "UNAVAILABLE": "gray", "High": "green", "Moderate": "amber", "Low": "red", "None": "red"}

STEPS = ["Market Explorer", "AI Research", "Segmentation", "Calculation", "Scenarios", "Validation", "Executive Insights"]
SUBTITLES = [
    "Define the market. Research fills every later step from Claude's industry research.",
    "Claude's research is parsed into the inputs. Every later step uses those values.",
    "Build mutually exclusive customer groups and expose overlap risk.",
    "Standard sizing formulas, calculated in Python from the saved inputs.",
    "Stress-test assumptions and compare them with independent market evidence.",
    "Explain evidence quality, exceptions and calculation lineage before release.",
    "Communicate the answer in 30 seconds, with drill-down for every number.",
]
TITLES = ["Market Explorer", "AI Research Studio", "Customer Segmentation", "TAM Calculation Studio",
          "Scenario & Benchmark Lab", "Validation & Audit", "Executive Insights"]


def pill(text: str, tone: str | None = None) -> str:
    tone = tone or PILL_TONE.get(text, "gray")
    bg, fg = TONES[tone]
    return f"<span class='pill' style='background:{bg};color:{fg}'>{html.escape(str(text))}</span>"


def css(active_step: int) -> None:
    active = f".st-key-nav_{active_step} button{{background:{TEAL} !important;color:#fff !important;font-weight:700 !important;}}" \
             f".st-key-nav_{active_step} button p::before{{background:#0A7E73 !important;color:#fff !important;}}"
    nav_badges = "".join(
        f".st-key-nav_{i} button p::before{{content:'{i}';}}" for i in range(1, 8))
    st.markdown(f"""<style>
html, body, [class*="stApp"] {{ font-family: 'Segoe UI', 'Inter', system-ui, sans-serif; color:{INK}; }}
.stApp {{ background:{CANVAS}; }}
#MainMenu, footer, [data-testid="stDecoration"], [data-testid="stToolbarActions"],
[data-testid="stAppDeployButton"], [data-testid="stMainMenu"], [data-testid="stExpandSidebarButton"],
[data-testid="stSidebarCollapseButton"] {{ visibility:hidden; }}
header[data-testid="stHeader"] {{ background:transparent; height:2.2rem; }}
.block-container {{ padding-top:1.2rem; max-width:1480px; }}

/* ---------- sidebar stays on screen. Collapse used to translate the rail off-canvas,
   and the control that brings it back was hidden with the toolbar. ---------- */
section[data-testid="stSidebar"] {{ background:{NAVY}; min-width:262px !important; max-width:262px !important;
  width:262px !important; transform:none !important; visibility:visible !important; }}
section[data-testid="stSidebar"] > div {{ padding-top:0.6rem; }}
section[data-testid="stSidebar"] * {{ color:#C9D4E5; }}
.brand {{ font-size:27px; font-weight:800; color:#fff !important; letter-spacing:.5px; margin:6px 0 0 6px; }}
.brand-sub {{ font-size:12.5px; color:#98A9C3 !important; margin:0 0 22px 6px; }}
[class*="st-key-nav_"] button {{ width:100%; justify-content:flex-start; text-align:left; background:transparent; border:none;
  border-radius:12px; padding:10px 12px; min-height:52px; color:#C9D4E5; font-size:15.5px; }}
[class*="st-key-nav_"] button:hover {{ background:#1B3556; color:#fff; }}
[class*="st-key-nav_"] button {{ justify-content:flex-start !important; }}
[class*="st-key-nav_"] button > div, [class*="st-key-nav_"] button [data-testid="stMarkdownContainer"] {{ width:100%; justify-content:flex-start; text-align:left; }}
[class*="st-key-nav_"] button p {{ display:flex; align-items:center; justify-content:flex-start; margin:0; font-size:15.5px; text-align:left; }}
[class*="st-key-nav_"] button p::before {{ display:inline-flex; align-items:center; justify-content:center; width:28px; height:28px;
  border-radius:9px; background:#1E3A5F; color:#DCE6F5; font-size:13px; font-weight:700; margin-right:13px; flex:none; }}
{nav_badges}
{active}
.health {{ background:#1B3556; border-radius:12px; padding:10px 12px; margin-top:18px; font-size:12.5px; line-height:1.55; }}
.health b {{ color:#fff; }}

/* ---------- page header ---------- */
.page-title {{ font-size:34px; font-weight:800; color:{INK}; margin:0; line-height:1.15; }}
.page-sub {{ color:{MUTED}; font-size:15px; margin-top:2px; }}
.proto {{ float:right; background:#FEEFD1; color:{AMBER}; font-weight:800; font-size:12.5px; letter-spacing:.5px;
  padding:9px 18px; border-radius:999px; margin-top:6px; }}
.hr {{ border:none; border-top:2px solid #E1E8EF; margin:10px 0 18px 0; }}

/* ---------- cards ---------- */
[class*="st-key-card_"] {{ background:#fff; border:1px solid {LINE}; border-radius:20px; padding:20px 22px 18px 22px; }}
[class*="st-key-card_"] [class*="st-key-card_"] {{ background:#fff; }}
[class*="st-key-row_"] {{ background:#FAFBFD; border:1px solid #E6ECF2; border-radius:14px; padding:10px 14px; margin-bottom:8px; }}
.card-title {{ font-size:23px; font-weight:800; color:{INK}; margin:0 0 14px 0; }}
.card-sub {{ font-size:13.5px; color:{MUTED}; margin:2px 0 12px 0; }}
.pill {{ display:inline-block; padding:5px 13px; border-radius:999px; font-size:12px; font-weight:800; letter-spacing:.3px; white-space:nowrap; }}
.kv {{ display:flex; justify-content:space-between; align-items:baseline; gap:12px; padding:9px 0; font-size:14px; color:{MUTED}; }}
.kv b {{ font-weight:800; text-align:right; max-width:62%; }}
.sm {{ font-size:12.5px; color:{MUTED}; }}
.rowtitle {{ font-weight:800; font-size:15.5px; color:{INK}; }}
.th {{ font-size:12.5px; font-weight:800; color:{MUTED}; }}
.kpi {{ border-radius:16px; padding:14px 18px; }}
.kpi .k {{ font-size:11.5px; font-weight:800; letter-spacing:.6px; }}
.kpi .v {{ font-size:27px; font-weight:800; color:{INK}; margin-top:4px; }}
.kpi .d {{ font-size:12.5px; font-weight:600; }}
.kpi-w {{ background:#fff; border:1px solid {LINE}; border-radius:16px; padding:14px 18px; }}
.ladder {{ border-radius:10px; padding:9px 14px; margin-bottom:9px; font-weight:800; font-size:14px; }}
.bar-wrap {{ background:#DDE5EC; border-radius:6px; height:20px; width:100%; }}
.bar {{ height:20px; border-radius:6px; }}
.note {{ border:1px solid {LINE}; background:#F8FAFC; border-radius:14px; padding:14px 16px; }}
.good {{ border:1px solid {GREEN}; background:#E3F4E9; border-radius:12px; padding:12px 16px; }}
.warnbox {{ border:1px solid #F2D9A6; background:#FFF8E8; border-radius:12px; padding:10px 14px; font-size:13.5px; }}
.num {{ display:inline-flex; width:28px; height:28px; align-items:center; justify-content:center; background:#DDF3F0; color:{TEAL};
  border-radius:8px; font-weight:800; margin-right:12px; flex:none; }}
.dec {{ display:flex; align-items:flex-start; margin:0 0 16px 0; font-size:14.5px; color:{MUTED}; }}
.tick {{ display:inline-flex; width:22px; height:22px; border:1.5px solid {GREEN}; background:#E3F4E9; color:{GREEN}; border-radius:6px;
  align-items:center; justify-content:center; font-weight:800; font-size:13px; margin-right:12px; flex:none; }}
.tick.no {{ border-color:{RED}; background:#FCE4E4; color:{RED}; }}

/* ---------- inputs ---------- */
[data-testid="stWidgetLabel"] p {{ font-weight:800; font-size:13px; color:{MUTED}; }}
div[data-baseweb="select"] > div, div[data-baseweb="input"] > div, div[data-baseweb="base-input"], textarea {{
  border-radius:11px !important; background:#fff !important; border-color:#DDE5EC !important; }}
button[kind="primary"] {{ background:{TEAL}; border:none; border-radius:999px; font-weight:800; padding:.45rem 1.4rem; }}
button[kind="primary"]:hover {{ background:#0B8377; }}
button[kind="secondary"] {{ border-radius:999px; font-weight:700; border-color:#D6DFE8; }}
.stDownloadButton button {{ border-radius:999px; font-weight:800; }}
[class*="st-key-addseg"] {{ background:#DEF3F0; border:1px solid #BCE5DF; border-radius:16px; padding:14px 18px; }}
.st-key-exp_primary button {{ background:{TEAL} !important; color:#fff !important; border:none !important; }}
.st-key-exp_csv button {{ background:#E6EEFF !important; color:{BLUE} !important; border:none !important; }}
.st-key-exp_reg button {{ background:#ECE6FD !important; color:{PURPLE} !important; border:none !important; }}
[class*="st-key-exp_"] button:disabled {{ opacity:.5; cursor:not-allowed; }}
button[kind="primary"]:disabled {{ background:#B7DCD7 !important; color:#fff !important; }}
[class*="st-key-row_"] button {{ padding:.2rem .6rem; min-width:0; white-space:nowrap; }}
[class*="st-key-msel_"] button {{ width:100%; justify-content:flex-start; border-radius:12px; padding:14px 16px; text-align:left; font-weight:800; background:#fff; }}
.st-key-msel_bottom_up button {{ border:1.5px solid {TEAL}; color:{TEAL}; }}
.st-key-msel_top_down button {{ border:1.5px solid {BLUE}; color:{BLUE}; }}
.st-key-msel_volume button {{ border:1.5px solid {PURPLE}; color:{PURPLE}; }}
.st-key-msel_bottom_up button[kind="primary"] {{ background:#DDF3F0; color:{TEAL}; }}
.st-key-msel_top_down button[kind="primary"] {{ background:#E6EEFF; color:{BLUE}; }}
.st-key-msel_volume button[kind="primary"] {{ background:#ECE6FD; color:{PURPLE}; }}
</style>""", unsafe_allow_html=True)


def header(step: int) -> None:
    st.markdown(f"""<div class='page-title'>{TITLES[step - 1]}</div><hr class='hr'>""",
                unsafe_allow_html=True)


def card_title(title: str, sub: str | None = None) -> None:
    st.markdown(f"<div class='card-title'>{html.escape(title)}</div>" + (f"<div class='card-sub'>{html.escape(sub)}</div>" if sub else ""),
                unsafe_allow_html=True)


def kv(label: str, value: str, tone: str | None = None) -> str:
    color = {"green": GREEN, "blue": BLUE, "amber": AMBER, "red": RED, None: INK}[tone]
    return f"<div class='kv'><span>{html.escape(label)}</span><b style='color:{color}'>{html.escape(str(value))}</b></div>"


def nav_footer(step: int, model: dict, locked: bool = False) -> None:
    """Back / Next buttons keep the guided journey explicit."""
    st.write("")
    c1, c2, c3 = st.columns([1, 3, 2])
    if step > 1 and c1.button("← Back", key=f"back_{step}", disabled=locked):
        go(step - 1)
    if step < 7 and c3.button(f"Next: {STEPS[step]} →", key=f"next_{step}", type="primary", disabled=locked):
        go(step + 1)


def go(step: int) -> None:
    st.session_state["step"] = step
    st.rerun()
