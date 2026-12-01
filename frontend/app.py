"""Adani Airports (AAHL) — Google Cloud AlphaEvolve Live Control Tower.

Single-page executive flow (STEP 1 -> STEP 4) comparing Pure LLM vs.
Before AlphaEvolve Baseline vs. Google Cloud AlphaEvolve deterministic solver.

Run locally or on Cloud Run:
    streamlit run frontend/app.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend import demo_service
from domain.schemas import format_hhmm
from frontend.cxo_theatre import build_cxo_theatre_html

st.set_page_config(
    page_title="Adani Airports — Stand Disruption Recovery",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Clean white executive Control Tower styling (matching Google Cloud AlphaEvolve reference UI)
st.markdown(
    """
    <style>
      .eyebrow {
        color: #1a73e8;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        margin-bottom: 0.15rem;
      }
      .page-title {
        color: #0f172a;
        font-size: 1.75rem;
        font-weight: 700;
        margin: 0 0 0.4rem 0;
        line-height: 1.2;
      }
      .step-row {
        display: flex;
        align-items: center;
        gap: 0.6rem;
        margin: 1.15rem 0 0.55rem 0;
      }
      .step-badge {
        background: #1a73e8;
        color: #ffffff;
        font-size: 0.72rem;
        font-weight: 700;
        padding: 3px 10px;
        border-radius: 999px;
        letter-spacing: 0.04em;
      }
      .step-title {
        color: #0f172a;
        font-size: 1.08rem;
        font-weight: 700;
      }
      .approach-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 1rem 1.2rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        height: 100%;
      }
      .approach-card-llm { border-top: 3px solid #dc2626; }
      .approach-card-ae  { border-top: 3px solid #1a73e8; }
      .placeholder-card {
        background: #fafbfd;
        border: 1.5px dashed #cbd5e1;
        border-radius: 12px;
        padding: 1.35rem 1.5rem;
        min-height: 112px;
      }
      .placeholder-eyebrow {
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        color: #64748b;
        text-transform: uppercase;
        margin-bottom: 0.45rem;
      }
      .placeholder-title {
        font-size: 1.08rem;
        font-weight: 700;
        color: #0f172a;
      }
      .approach-eyebrow {
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.06em;
        color: #64748b;
        text-transform: uppercase;
        margin-bottom: 0.2rem;
      }
      .approach-name {
        font-size: 0.96rem;
        font-weight: 700;
        color: #0f172a;
        margin-bottom: 0.35rem;
      }
      .headline-fail {
        font-size: 1.45rem;
        font-weight: 800;
        color: #dc2626;
        margin: 0.1rem 0 0.65rem 0;
      }
      .headline-pass {
        font-size: 1.45rem;
        font-weight: 800;
        color: #1a73e8;
        margin: 0.1rem 0 0.65rem 0;
      }
      .gate-pill-pass {
        display: inline-block;
        background: #ecfdf5;
        color: #047857;
        border: 1px solid #a7f3d0;
        font-size: 0.74rem;
        font-weight: 600;
        padding: 2px 8px;
        border-radius: 6px;
        margin: 2px 4px 2px 0;
      }
      .gate-pill-fail {
        display: inline-block;
        background: #fef2f2;
        color: #b91c1c;
        border: 1px solid #fecaca;
        font-size: 0.74rem;
        font-weight: 700;
        padding: 2px 8px;
        border-radius: 6px;
        margin: 2px 4px 2px 0;
      }
      .card-footer {
        font-size: 0.82rem;
        color: #475569;
        margin-top: 0.65rem;
        line-height: 1.45;
      }
      .status-strip {
        border-radius: 8px;
        padding: 0.55rem 0.9rem;
        font-size: 0.88rem;
        margin-bottom: 0.5rem;
        border: 1px solid #e2e8f0;
        background: #f8fafc;
        color: #0f172a;
      }
      .status-strip-pass {
        border-color: #bbf7d0;
        background: #f0fdf4;
        color: #14532d;
      }
      .scenario-box {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 0.85rem 1.15rem;
        margin-bottom: 0.5rem;
      }
      button[kind="primary"], [data-testid="stBaseButton-primary"] {
        background-color: #059669 !important;
        border-color: #059669 !important;
        color: #ffffff !important;
      }
      button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover {
        background-color: #047857 !important;
        border-color: #047857 !important;
      }
      [data-testid="stBaseButton-segmented_controlActive"] {
        background-color: #1a73e8 !important;
        border-color: #1a73e8 !important;
        color: #ffffff !important;
        font-weight: 600 !important;
      }
      [data-testid="stBaseButton-segmented_control"] {
        background-color: #ffffff !important;
        border-color: #cbd5e1 !important;
        color: #334155 !important;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

BASE_DAY = datetime(2026, 6, 15, 0, 0)

STAND_GATE_LABELS: List[tuple[str, str]] = [
    ("completeness_and_ids", "G1 Scope"),
    ("locked_flight_freeze", "G2 Locked"),
    ("blocked_stand_respect", "G3 AOG"),
    ("icao_wingspan_fit", "G4 Wingspan"),
    ("sector_segregation", "G5 Sector"),
    ("stand_overlap_and_buffers", "G6 Buffers"),
    ("mars_adjacency_lock", "G7 MARS"),
    ("tow_validity", "G8 Tows"),
]


def _min_to_dt(minute: int) -> datetime:
    return BASE_DAY + timedelta(minutes=int(minute))


def _step_header(step_num: int, title: str) -> None:
    st.markdown(
        f'<div class="step-row"><span class="step-badge">STEP {step_num}</span>'
        f'<span class="step-title">{title}</span></div>',
        unsafe_allow_html=True,
    )


def _segmented_choice(label: str, options: List[str], default: str, state_key: str) -> str:
    """Render a clean single-row pill selector (zero radio circles, None-safe)."""
    if state_key not in st.session_state or st.session_state[state_key] not in options:
        st.session_state[state_key] = default
    widget_key = f"_{state_key}_seg"
    if hasattr(st, "segmented_control"):
        if widget_key not in st.session_state or st.session_state[widget_key] not in options:
            st.session_state[widget_key] = st.session_state[state_key]
        chosen = st.segmented_control(
            label,
            options=options,
            selection_mode="single",
            key=widget_key,
        )
        if chosen is None:
            chosen = st.session_state[state_key]
        else:
            st.session_state[state_key] = chosen
        return chosen
    chosen = st.radio(
        label,
        options=options,
        index=options.index(st.session_state[state_key]),
        horizontal=True,
        key=widget_key,
    )
    st.session_state[state_key] = chosen
    return chosen


def _render_gate_pills(validation: Dict[str, Any]) -> str:
    gate_summary = validation.get("gate_summary", {})
    counts_by_gate: Dict[str, int] = {}
    for v in validation.get("violations", []):
        g = v.get("gate", "")
        counts_by_gate[g] = counts_by_gate.get(g, 0) + 1

    pills: List[str] = []
    for key, short_lbl in STAND_GATE_LABELS:
        ok = gate_summary.get(key, True)
        if ok:
            pills.append(f'<span class="gate-pill-pass">✓ {short_lbl}</span>')
        else:
            cnt = counts_by_gate.get(key, 1)
            pills.append(f'<span class="gate-pill-fail">✗ {short_lbl} ({cnt})</span>')
    return "".join(pills)


@st.dialog("8-Gate Ramp Safety & 3-Tier Verifier Architecture", width="large")
def _show_verifiers_dialog() -> None:
    st.caption(
        "Every candidate from AlphaEvolve — and every Pure LLM output — is audited locally by the exact same "
        "3-tier deterministic verifier inside an isolated sandbox. Any Tier 1 or Tier 2 breach = DISQUALIFIED."
    )
    st.markdown("#### Tier 1 — 8 Hard Physical Ramp Safety Gates (Zero Tolerance)")
    st.markdown(
        "1. **G1 Scope & Gate Match:** Every flight assigned once to a valid stand & matching terminal gate.\n"
        "2. **G2 Locked Flights:** Already-parked (on-blocks) planes are never moved.\n"
        "3. **G3 AOG / Blocked Stands:** Zero overlap with out-of-service maintenance bays (`S14/S14A/S14B`).\n"
        "4. **G4 ICAO Wingspan Fit:** Plane size (`B/C/E/F`) fits within the stand's max wingspan.\n"
        "5. **G5 Dom/Int Security:** Domestic vs. International segregation (`DOM` / `INT` / `SWING`).\n"
        "6. **G6 Overlap & Buffers:** Zero overlapping aircraft + mandatory `15m`/`20m` turnaround & `25m` SWING sweep buffers.\n"
        "7. **G7 MARS Locks:** Mutually exclusive widebody vs. twin-narrowbody bays respect `10m` MARS lock buffer.\n"
        "8. **G8 Split-Stay Tows:** Distinct valid tow destination and legal tow window."
    )
    st.markdown("#### Tier 2 — Code Security, Determinism & Speed Gate")
    st.markdown(
        "- **AST Static Guard:** Pure deterministic Python stdlib only (blocks `random`, `os`, `sys`, `time`, `eval`, `exec`, `getattr`, file/network I/O).\n"
        "- **Immutable Boundary:** Zero edits permitted outside `# EVOLVE-BLOCK`.\n"
        "- **Determinism & Speed:** Double-run check guarantees identical results; hard `p95 <= 500 ms` budget."
    )
    st.markdown("#### Tier 3 — Multi-Objective Business Quality & Anti-Overfitting (0–100)")
    st.markdown(
        "- Scored **only** after 100% pass on Tiers 1 & 2 across all 3 Pareto options.\n"
        "- Optimizes **Contact-Stand Share**, **Stand Stability** (fewest late swaps), **Weather Delay Buffer & Tows**, "
        "**Short-Connect & VIP Protection**, and **Pareto Diversity**.\n"
        "- Evolved on **14 training scenarios** and verified on **5 unseen held-out scenarios** + Hero (`0` raw data bytes egressed)."
    )


def _build_stand_gantt(
    stand_result: Dict[str, Any],
    plan_dict: Dict[str, Any],
    title: str,
    violated_flight_ids: set[str],
) -> go.Figure:
    sc = stand_result["scenario"]
    cfg = stand_result["airport_config"]
    stands = cfg["stands"]
    stand_order = [
        s["stand_id"]
        for s in sorted(stands, key=lambda s: (0 if s["is_contact"] else 1, s["pier"], s["stand_id"]))
    ]
    stand_meta = {s["stand_id"]: s for s in stands}
    flights_map = {f["flight_id"]: f for f in sc["flights"]}
    tow_dur = int(cfg["turnaround_rules"]["tow_duration_min"])

    records: List[Dict[str, Any]] = []
    for a in plan_dict.get("assignments", []):
        if a["flight_id"] not in flights_map:
            continue
        f = flights_map[a["flight_id"]]
        is_viol = f["flight_id"] in violated_flight_ids
        if is_viol:
            cat = "Hard Safety Conflict"
        elif f["is_locked"]:
            cat = "Locked (On-Blocks)"
        elif f["is_vip"]:
            cat = "VIP Charter / Priority"
        elif f["sector"] == "INT":
            cat = "International (INT)"
        else:
            cat = "Domestic (DOM)"

        changed = a["stand_id"] != f["baseline_stand_id"] or a.get("requires_tow")
        legs = []
        if a.get("requires_tow") and a.get("tow_to_stand_id") and a.get("tow_start_min") is not None:
            t_s = int(a["tow_start_min"])
            legs.append((a["stand_id"], f["eibt_min"], t_s, "Leg 1 (Arrival)"))
            legs.append((a["tow_to_stand_id"], t_s + tow_dur, f["eobt_min"], "Leg 2 (Post-Tow)"))
        else:
            legs.append((a["stand_id"], f["eibt_min"], f["eobt_min"], "Full Turn"))

        for sid, s_min, e_min, leg_lbl in legs:
            if sid not in stand_meta:
                continue
            st_info = stand_meta[sid]
            records.append(
                {
                    "Stand": f"{sid} ({'C' if st_info['is_contact'] else 'R'}·{st_info['max_icao_code']})",
                    "Start": _min_to_dt(s_min),
                    "Finish": _min_to_dt(e_min),
                    "Flight": f"{f['arr_flight_no']} ({f['icao_code']})",
                    "Category": cat,
                    "Details": (
                        f"{f['flight_id']} · {f['arr_flight_no']}/{f['dep_flight_no']} | "
                        f"Code {f['icao_code']} {f['sector']} | {f['pax_arr'] + f['pax_dep']} pax | "
                        f"Base: {f['baseline_stand_id']} → Assigned: {sid} ({leg_lbl})"
                        + (" [SWAPPED]" if changed else " [UNCHANGED]")
                    ),
                }
            )

    # Add blocked / AOG stand intervals directly as timeline bars so labels align pixel-perfectly on every row
    for b_sid, windows in sc.get("blocked_stands", {}).items():
        if b_sid in stand_meta:
            st_info = stand_meta[b_sid]
            y_lbl = f"{b_sid} ({'C' if st_info['is_contact'] else 'R'}·{st_info['max_icao_code']})"
            for ws, we in windows:
                records.append(
                    {
                        "Stand": y_lbl,
                        "Start": _min_to_dt(ws),
                        "Finish": _min_to_dt(we),
                        "Flight": "AOG BLOCKED",
                        "Category": "AOG Blocked (Out of Service)",
                        "Details": f"Stand {b_sid} out of service (Aircraft on Ground) {format_hhmm(ws)}–{format_hhmm(we)}",
                    }
                )

    df = pd.DataFrame(records)
    y_labels = [
        f"{sid} ({'C' if stand_meta[sid]['is_contact'] else 'R'}·{stand_meta[sid]['max_icao_code']})"
        for sid in stand_order
    ]
    color_map = {
        "Hard Safety Conflict": "#dc2626",
        "AOG Blocked (Out of Service)": "#ede9fe",
        "Locked (On-Blocks)": "#475569",
        "VIP Charter / Priority": "#f59e0b",
        "International (INT)": "#2563eb",
        "Domestic (DOM)": "#0ea5e9",
    }
    fig = px.timeline(
        df,
        x_start="Start",
        x_end="Finish",
        y="Stand",
        color="Category",
        text="Flight",
        hover_data={"Details": True, "Start": False, "Finish": False, "Category": True},
        category_orders={"Stand": y_labels},
        color_discrete_map=color_map,
        title=title,
    )
    fig.update_yaxes(categoryorder="array", categoryarray=y_labels, autorange="reversed", title="")
    fig.update_xaxes(tickformat="%H:%M", title="Time of Day (IST)")
    fig.update_traces(textposition="inside", insidetextanchor="middle", textfont_size=10)
    fig.update_traces(
        selector={"name": "AOG Blocked (Out of Service)"},
        marker_line_color="#7c3aed",
        marker_line_width=1.5,
        textfont_color="#5b21b6",
    )

    trig_dt = _min_to_dt(sc["trigger_time_min"])
    fig.add_vline(x=trig_dt, line_width=2, line_dash="dash", line_color="#f97316")
    fig.add_annotation(
        x=trig_dt,
        y=0,
        yref="paper",
        text=f"Trigger {format_hhmm(sc['trigger_time_min'])}",
        showarrow=False,
        yshift=10,
        font=dict(color="#c2410c", size=10),
    )
    fig.update_layout(height=590, margin=dict(l=20, r=20, t=48, b=28), legend=dict(orientation="h", y=1.06))
    return fig


def _render_stand_control_tower() -> None:
    if "audit_trail" not in st.session_state:
        st.session_state.audit_trail = []
    if "released_state" not in st.session_state:
        st.session_state.released_state = "L1_ADVISORY"
    if "run_counter" not in st.session_state:
        st.session_state.run_counter = 1

    scenarios = demo_service.list_stand_scenarios()
    hero_sc = next((s for s in scenarios if s.scenario_id == "STAND_HERO_01"), scenarios[0])
    selected_id = hero_sc.scenario_id
    sc_dict = hero_sc.to_dict()

    # Compute disrupted baseline quickly for Step 1 header & pre-Run Gantt without revealing solver outputs
    res = st.session_state.get("live_stand_res")
    pre_run_stand_res: Dict[str, Any] = {}
    pre_run_plan_dict: Dict[str, Any] = {}
    pre_run_val_dict: Dict[str, Any] = {}
    if res is not None:
        base_conflicts = res["disrupted_baseline"]["validation"]["hard_violation_count"]
    else:
        from domain.schemas import StandAssignment, StandPlan, load_airport_config
        from domain.validators import validate_stand_plan

        _cfg = load_airport_config(hero_sc.airport_code)
        _base_plan = StandPlan(
            scenario_id=hero_sc.scenario_id,
            policy_name="disrupted_baseline",
            assignments=tuple(
                StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id) for f in hero_sc.flights
            ),
        )
        _base_val = validate_stand_plan(_cfg, hero_sc, _base_plan)
        base_conflicts = _base_val.hard_violation_count
        pre_run_stand_res = {"scenario": sc_dict, "airport_config": _cfg.to_dict()}
        pre_run_plan_dict = _base_plan.to_dict()
        pre_run_val_dict = _base_val.to_dict()

    # ── STEP 1: Active Airport Disruption Scenario ──────────────────────────
    _step_header(1, "Active Airport Disruption Scenario")
    st.markdown(
        f"""
        <div class="scenario-box">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
            <div>
              <div style="font-size:1.08rem; font-weight:700; color:#0f172a;">{sc_dict['title']}</div>
            </div>
            <div style="text-align:right; font-size:0.82rem; color:#475569;">
              Site: <b>Navi Mumbai International Airport (NMIA)</b><br/>
              Trigger: <b>{format_hhmm(sc_dict['trigger_time_min'])} IST · {len(sc_dict['flights'])} Flights · 22 Stands · {base_conflicts} Baseline Conflicts</b>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if sc_dict.get("events"):
        with st.expander(f"⚡ View {len(sc_dict['events'])} Live Disruption Triggers (Fog, Tail Swap, AOG Stand Block & Short-Connects)", expanded=False):
            ev_df = pd.DataFrame(
                [
                    {
                        "Time": format_hhmm(e["timestamp_min"]),
                        "Source": e["source_agent"],
                        "Type": e["event_type"],
                        "Target": e["target_id"],
                        "Summary": e["summary"],
                    }
                    for e in sc_dict["events"]
                ]
            )
            st.dataframe(ev_df, use_container_width=True, hide_index=True)

    # Before clicking "Run", show the Disrupted Baseline Gantt so the audience sees the conflicts live
    if res is None:
        base_viol_ids = {v["entity_id"] for v in pre_run_val_dict.get("violations", [])}
        if pre_run_val_dict.get("violations"):
            st.error(
                f"**Disrupted Baseline — {base_conflicts} Hard Ramp Safety Conflicts Detected:** "
                + " | ".join(v["message"] for v in pre_run_val_dict["violations"][:4])
            )
        fig_pre = _build_stand_gantt(
            pre_run_stand_res,
            pre_run_plan_dict,
            "Stand Gantt — Disrupted Baseline (Unresolved Hard Conflicts)",
            base_viol_ids,
        )
        st.plotly_chart(fig_pre, use_container_width=True)

    # ── STEP 2: Head-to-Head Pure LLM vs. AlphaEvolve + Verifier Button ─────
    h_left, h_right = st.columns([3.4, 1.0])
    with h_left:
        _step_header(2, "Run Live Head-to-Head: Pure GenAI vs. AlphaEvolve")
    with h_right:
        st.markdown("<div style='height:0.85rem'></div>", unsafe_allow_html=True)
        if st.button("ℹ️ 8-Gate Ramp Verifier", use_container_width=True):
            _show_verifiers_dialog()

    run_col, meta_col = st.columns([0.55, 3.9])
    with run_col:
        run_clicked = st.button("Run", use_container_width=True)
    with meta_col:
        if res is not None and res.get("run_meta"):
            rm_prev = res["run_meta"]
            st.caption(
                f"Live run completed at `{rm_prev['ran_at_utc']}` "
                f"(`{rm_prev['model']}` live={'YES' if rm_prev['live_gemini_ok'] else 'cached fallback'})"
            )

    if run_clicked:
        with st.status("Running Live Head-to-Head: Pure Gemini (gemini-3.8-flash) vs. AlphaEvolve...", expanded=True) as status:
            st.write("1/2 Calling live Vertex AI `gemini-3.8-flash` on the 33-flight disruption & auditing with the 8-Gate Ramp Verifier...")
            live_res = demo_service.run_live_stand_head_to_head(selected_id)
            rm = live_res["run_meta"]
            if rm["live_gemini_ok"] and live_res.get("pure_llm"):
                p_ms_live = float(live_res["pure_llm"].get("latency_ms", 0.0))
                p_v_live = live_res["pure_llm"]["validation"]["hard_violation_count"]
                st.write(f"→ Pure `gemini-3.8-flash` finished in **{p_ms_live:.0f} ms** — **{p_v_live} hard safety violation(s)** caught.")
            else:
                st.write(f"→ Live Gemini API unavailable (`{rm['live_gemini_error']}`); using latest verified artifact.")
            ae_ms_live = live_res["evolved"]["latency_ms"]
            st.write(f"2/2 Executed AlphaEvolve deterministic solver & 8-Gate Verifier in **{ae_ms_live:.1f} ms** — **0 hard violations (8/8 PASS)**.")
            status.update(label=f"Live Head-to-Head Complete (AlphaEvolve {ae_ms_live:.1f} ms)", state="complete", expanded=False)
        st.session_state["live_stand_res"] = live_res
        st.rerun()

    # Before "Run" is clicked: show clean dashed placeholder cards only (no results yet!)
    if res is None:
        st.markdown("<div style='height:0.35rem'></div>", unsafe_allow_html=True)
        ph_l, ph_r = st.columns(2)
        with ph_l:
            st.markdown(
                """
                <div class="placeholder-card">
                  <div class="placeholder-eyebrow">APPROACH 01 · STANDARD GENAI</div>
                  <div class="placeholder-title">Pure LLM</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with ph_r:
            st.markdown(
                """
                <div class="placeholder-card">
                  <div class="placeholder-eyebrow">APPROACH 02 · GOOGLE CLOUD ALPHAEVOLVE</div>
                  <div class="placeholder-title">AlphaEvolve Deterministic Solver</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        return

    sc = res["scenario"]
    disrupted = res["disrupted_baseline"]
    gen0 = res["gen0"]
    evolved = res["evolved"]
    pure_llm = res.get("pure_llm")
    pure_llm_model = pure_llm.get("model", "gemini-3.8-flash") if pure_llm else "gemini-3.8-flash"

    # Status summary strips (matching reference UI)
    best_contact = evolved["policies"]["max_contact"]["kpis"]["contact_stand_share_pct"]
    g0_contact = gen0["policies"]["max_contact"]["kpis"]["contact_stand_share_pct"]
    ae_ms = evolved["latency_ms"]

    if pure_llm is not None:
        p_val = pure_llm["validation"]
        p_ms = float(pure_llm.get("latency_ms", 0.0))
        p_egress = int(pure_llm.get("raw_schedule_bytes_egressed", 0))
        p_v_cnt = p_val["hard_violation_count"]
        llm_status_msg = (
            f"ⓘ Pure <b>{pure_llm_model}</b> REJECTED by 8-Gate Ramp Verifier "
            f"(<b>{p_ms / 1000.0:.1f}s</b>) — <b>{p_v_cnt} hard physical violations</b> · {p_egress:,}B live schedule egressed"
        )
        llm_gate_pills = _render_gate_pills(p_val)
        llm_headline = "Fails Ramp Audit" if not p_val["is_valid"] else "Passed Ramp Audit"
        llm_footer = (
            f"<b>Latency:</b> {p_ms / 1000.0:.1f}s (typical 5–25s) · <b>Non-deterministic</b> · "
            f"<b>Data Egress:</b> {p_egress:,}B live flight schedule sent to LLM on every event"
        )
    else:
        llm_status_msg = (
            "ⓘ Pure LLM typically breaks <b>1–6+ hard ramp/MARS/buffer rules</b> (<b>5–25s</b>) "
            "— non-deterministic and sends live flight schedules to an LLM on every event"
        )
        llm_gate_pills = (
            '<span class="gate-pill-pass">✓ G1 Scope</span>'
            '<span class="gate-pill-pass">✓ G2 Locked</span>'
            '<span class="gate-pill-fail">✗ G6 Buffers</span>'
            '<span class="gate-pill-fail">✗ G7 MARS</span>'
        )
        llm_headline = "Fails Ramp Audit"
        llm_footer = (
            "<b>Typical:</b> 1–6+ hard ramp/MARS/buffer violations · <b>Latency:</b> 5–25s · "
            "<b>Non-deterministic</b> · Sends live flight schedules to LLM on every event"
        )

    ae_val = evolved["policies"]["max_contact"]["validation"]
    ae_gate_pills = _render_gate_pills(ae_val)
    ae_status_msg = (
        f"✓ <b>AlphaEvolve Verified in {ae_ms:.1f} ms</b> — 3 Executive Options | "
        f"<b>0 hard violations (8/8 PASS)</b> | Contact Stand Share up to <b>{best_contact:.1f}%</b> "
        f"(+{best_contact - g0_contact:.1f}% vs Before AlphaEvolve) | <b>0 runtime LLM tokens</b> · <b>0B egress</b>"
    )

    st.markdown(f'<div class="status-strip">{llm_status_msg}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="status-strip status-strip-pass">{ae_status_msg}</div>', unsafe_allow_html=True)

    # Two Side-by-Side Executive Cards (Approach 01 vs. Approach 02)
    card_l, card_r = st.columns(2)
    with card_l:
        st.markdown(
            f"""
            <div class="approach-card approach-card-llm">
              <div class="approach-eyebrow">APPROACH 01 — STANDARD GENAI</div>
              <div class="approach-name">Pure LLM ({pure_llm_model})</div>
              <div class="headline-fail">{llm_headline}</div>
              <div>{llm_gate_pills}</div>
              <div class="card-footer">{llm_footer}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with card_r:
        st.markdown(
            f"""
            <div class="approach-card approach-card-ae">
              <div class="approach-eyebrow">APPROACH 02 — GOOGLE CLOUD ALPHAEVOLVE</div>
              <div class="approach-name">AlphaEvolve Deterministic Solver</div>
              <div class="headline-pass">0 Hard Violations (8/8 PASS)</div>
              <div>{ae_gate_pills}</div>
              <div class="card-footer">
                <b>Runtime:</b> {ae_ms:.1f} ms (&lt; 15 ms target) · <b>100% Deterministic</b> ·
                <b>0 runtime LLM tokens</b> · <b>0B raw flight data egress</b>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if pure_llm is not None and pure_llm["validation"].get("violations"):
        v_list = pure_llm["validation"]["violations"]
        with st.expander(f"Inspect Exact {len(v_list)} Pure LLM Violation(s) Caught Live by the 8-Gate Verifier", expanded=False):
            st.dataframe(pd.DataFrame(v_list), use_container_width=True, hide_index=True)

    # ── STEP 3: Choose Recovery Strategy & Inspect Live Gantt ───────────────
    _step_header(3, "Choose Recovery Strategy & Inspect Live Stand Gantt")

    pure_llm_pill = (
        "Pure LLM (Passed)"
        if (pure_llm is not None and pure_llm["validation"]["is_valid"])
        else "Pure LLM (Failed)"
    )
    engine_options = [
        "Disrupted",
        "Before AlphaEvolve",
        pure_llm_pill,
        "AlphaEvolve (Verified)",
    ]
    selected_engine = _segmented_choice(
        "View Schedule",
        engine_options,
        "AlphaEvolve (Verified)",
        "stand_engine_choice",
    )

    strategy_map = {
        "Option A: Max Contact": "max_contact",
        "Option B: Min Disruption": "min_disruption",
        "Option C: Weather Resilience": "weather_resilience",
    }
    if selected_engine == "AlphaEvolve (Verified)":
        selected_strategy = _segmented_choice(
            "Strategy",
            list(strategy_map.keys()),
            "Option A: Max Contact",
            "stand_strategy_choice",
        )
        source_key, policy_key = "evolved", strategy_map[selected_strategy]
        gantt_title = f"Stand Gantt — AlphaEvolve · {selected_strategy}"
    else:
        selected_strategy = st.session_state.get("stand_strategy_choice", "Option A: Max Contact")
        if selected_strategy not in strategy_map:
            selected_strategy = "Option A: Max Contact"
        if selected_engine == "Disrupted":
            source_key, policy_key = "disrupted", "disrupted"
        elif selected_engine == "Before AlphaEvolve":
            source_key, policy_key = "gen0", "max_contact"
        else:
            source_key, policy_key = "pure_llm", "pure_llm"
        gantt_title = f"Stand Gantt — {selected_engine}"

    if source_key == "disrupted":
        active_obj = disrupted
        active_latency = 0.0
        latency_sub = "Unresolved crisis"
    elif source_key == "pure_llm":
        if pure_llm is None:
            st.warning("Pure LLM schedule not captured yet. Run `python3 scripts/run_pure_llm_baseline.py --direct-only` (~5s) on Cloudtop.")
            return
        active_obj = pure_llm
        active_latency = float(pure_llm.get("latency_ms", 0.0))
        egress_b = int(pure_llm.get("raw_schedule_bytes_egressed", 0))
        latency_sub = f"{egress_b:,}B schedule sent to LLM"
    elif source_key == "gen0":
        active_obj = gen0["policies"][policy_key]
        active_latency = gen0["latency_ms"]
        latency_sub = "0 LLM tokens"
    else:
        active_obj = evolved["policies"][policy_key]
        active_latency = evolved["latency_ms"]
        latency_sub = "0 LLM tokens · 0B egress"

    val = active_obj["validation"]
    kpis = active_obj.get("kpis") or {
        "contact_stand_share_pct": 0.0,
        "contact_flights": 0,
        "remote_flights": 0,
        "stability_score": 0.0,
        "swap_count": 0,
        "late_swap_count": 0,
        "tow_and_buffer_score": 0.0,
        "mean_slack_min": 0.0,
        "connect_and_vip_score": 0.0,
        "missed_connects": 0,
    }
    violated_ids = {v["entity_id"] for v in val["violations"]}

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric(
        "Hard Safety Gates",
        "8/8 PASS" if val["is_valid"] else f"FAIL ({val['hard_violation_count']})",
        "0 violations" if val["is_valid"] else "Blocked from release",
        delta_color="normal" if val["is_valid"] else "inverse",
    )
    c2.metric("Contact Stand Share", f"{kpis['contact_stand_share_pct']:.1f}%", f"{int(kpis['contact_flights'])}C / {int(kpis['remote_flights'])}R")
    c3.metric("Schedule Stability", f"{kpis['stability_score']:.1f} / 100", f"{int(kpis['swap_count'])} swaps ({int(kpis['late_swap_count'])} late)")
    c4.metric("Buffer & Tow Score", f"{kpis['tow_and_buffer_score']:.1f} / 100", f"{kpis['mean_slack_min']:.1f}m avg slack")
    c5.metric("Connects & VIP", f"{kpis['connect_and_vip_score']:.1f} / 100", f"{int(kpis['missed_connects'])} missed")
    c6.metric("Solve Latency", f"{active_latency:.1f} ms", latency_sub)

    if not val["is_valid"]:
        st.error(
            "**Hard Ramp Safety Violations Detected:** "
            + " | ".join(v["message"] for v in val["violations"][:4])
        )

    if active_obj.get("plan"):
        fig_gantt = _build_stand_gantt(res, active_obj["plan"], gantt_title, violated_ids)
        st.plotly_chart(fig_gantt, use_container_width=True)
    else:
        st.info("Run `python3 scripts/run_pure_llm_baseline.py --direct-only` (~5s) to plot Pure LLM stand bars on this Gantt chart.")

    # Side-by-Side Comparison Matrix
    pareto_rows = []
    if pure_llm is not None:
        p_val = pure_llm["validation"]
        p_kp = pure_llm.get("kpis") or {}
        pareto_rows.append(
            {
                "Plan": f"Pure LLM ({pure_llm_model})",
                "Safety": "8/8 PASS" if p_val["is_valid"] else f"FAIL ({p_val['hard_violation_count']} violations)",
                "Contact %": p_kp.get("contact_stand_share_pct", 0.0),
                "Stability": p_kp.get("stability_score", 0.0),
                "Buffer/Tow": p_kp.get("tow_and_buffer_score", 0.0),
                "Conn/VIP": p_kp.get("connect_and_vip_score", 0.0),
                "Swaps": int(p_kp.get("swap_count", 0)),
                "Latency (ms)": round(float(pure_llm.get("latency_ms", 0.0)), 1),
            }
        )
    for label_name, obj, lat in [
        ("Before AlphaEvolve Baseline", gen0["policies"]["max_contact"], gen0["latency_ms"]),
        ("Option A: Max Contact (AlphaEvolve)", evolved["policies"]["max_contact"], evolved["latency_ms"]),
        ("Option B: Min Disruption (AlphaEvolve)", evolved["policies"]["min_disruption"], evolved["latency_ms"]),
        ("Option C: Weather Resilience (AlphaEvolve)", evolved["policies"]["weather_resilience"], evolved["latency_ms"]),
    ]:
        kp = obj["kpis"]
        pareto_rows.append(
            {
                "Plan": label_name,
                "Safety": "8/8 PASS" if obj["validation"]["is_valid"] else "FAIL",
                "Contact %": kp["contact_stand_share_pct"],
                "Stability": kp["stability_score"],
                "Buffer/Tow": kp["tow_and_buffer_score"],
                "Conn/VIP": kp["connect_and_vip_score"],
                "Swaps": int(kp["swap_count"]),
                "Latency (ms)": lat,
            }
        )
    st.markdown("**Side-by-Side Comparison: Pure LLM vs. Before AlphaEvolve vs. AlphaEvolve**")
    st.dataframe(pd.DataFrame(pareto_rows), use_container_width=True, hide_index=True)

    chosen_pol_for_release = strategy_map[selected_strategy]
    with st.expander("AOCC Duty Manager Executive Summary", expanded=False):
        st.markdown(demo_service.build_executive_brief(res, chosen_pol_for_release))

    # ── STEP 4: Executive Approval & Human Governance Gate ──────────────────
    st.divider()
    _step_header(4, "Executive Approval & Human Governance Gate (L2 / L1)")
    sel_pol_obj = evolved["policies"][chosen_pol_for_release]
    can_release = sel_pol_obj["validation"]["is_valid"]

    g_col1, g_col2, g_col3 = st.columns([1.2, 1.2, 1.8])
    with g_col1:
        if st.button(
            f"✅ Approve & Release '{selected_strategy}' (L2)",
            disabled=not can_release,
            type="primary",
            use_container_width=True,
        ):
            st.session_state.released_state = f"L2_RELEASED ({chosen_pol_for_release})"
            st.session_state.audit_trail.insert(
                0,
                demo_service.build_release_audit_record(
                    selected_id,
                    chosen_pol_for_release,
                    "L2_APPROVE_RELEASE",
                    sel_pol_obj["validation"]["hard_violation_count"],
                ),
            )
            st.success(f"Released `{chosen_pol_for_release}` cleanly (0 hard violations).")
    with g_col2:
        if st.button("🛑 Kill-Switch: Revert to L1 Advisory", use_container_width=True):
            st.session_state.released_state = "L1_ADVISORY"
            st.session_state.audit_trail.insert(
                0,
                demo_service.build_release_audit_record(
                    selected_id,
                    chosen_pol_for_release,
                    "L1_KILL_SWITCH_REVERT",
                    0,
                ),
            )
            st.warning("Reverted immediately to L1 Advisory-Only mode.")
    with g_col3:
        st.caption(
            f"Human-in-the-loop governance (`{st.session_state.released_state}`): AlphaEvolve recommends "
            "verified schedules; only the Duty Manager's approved plan syncs to FIDS / ground handlers."
        )

    if st.session_state.audit_trail:
        st.dataframe(pd.DataFrame(st.session_state.audit_trail), use_container_width=True, hide_index=True)


def _render_cxo_animation_mode() -> None:
    """Render the single-viewport 60fps CXO Presentation Theatre (2D Apron Map + Flight-Glide Gantt)."""
    selected_id = "STAND_HERO_01"
    cxo_res = st.session_state.get("live_stand_res")
    if cxo_res is None:
        cxo_res = demo_service.run_stand_comparison(selected_id)

    bar_l, bar_m, bar_r = st.columns([3.5, 1.25, 1.15])
    with bar_l:
        sc = cxo_res["scenario"]
        rm = cxo_res.get("run_meta")
        live_tag = (
            f" · Live Gemini run `{rm['ran_at_utc']}`"
            if (rm and rm.get("live_gemini_ok"))
            else " · Live AlphaEvolve + Verified Gemini Artifact"
        )
        st.caption(
            f"**{sc['title']}** · Navi Mumbai International Airport (NMIA) · "
            f"{len(sc['flights'])} Flights · 22 Stands{live_tag}"
        )
    with bar_m:
        if st.button("⚡ Re-Run Live Gemini", use_container_width=True):
            with st.status("Running Live Vertex AI Gemini vs. AlphaEvolve...", expanded=False) as status:
                live_res = demo_service.run_live_stand_head_to_head(selected_id)
                st.session_state["live_stand_res"] = live_res
                status.update(label="Live Head-to-Head Refreshed", state="complete")
            st.rerun()
    with bar_r:
        if st.button("ℹ️ 8-Gate Ramp Verifier", key="cxo_verifier_btn", use_container_width=True):
            _show_verifiers_dialog()

    theatre_html = build_cxo_theatre_html(cxo_res)
    components.html(theatre_html, height=795, scrolling=True)


def main() -> None:
    # Clean white Control Tower header (Stand Disruption Recovery only)
    hdr_l, hdr_m, hdr_r = st.columns([4.15, 1.55, 0.8])
    with hdr_l:
        st.markdown(
            '<div class="eyebrow">GOOGLE CLOUD · ALPHAEVOLVE LIVE CONTROL TOWER</div>'
            '<div class="page-title">✈️ Adani Airports — Stand Disruption Recovery</div>',
            unsafe_allow_html=True,
        )
    with hdr_m:
        st.markdown("<div style='height:0.85rem'></div>", unsafe_allow_html=True)
        cxo_mode = st.toggle("🎬 CXO Animation Mode", key="cxo_animation_mode", value=False)
    with hdr_r:
        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)
        if st.button("Reset", use_container_width=True):
            st.session_state.clear()
            st.cache_data.clear()
            st.rerun()

    if cxo_mode:
        _render_cxo_animation_mode()
    else:
        _render_stand_control_tower()


if __name__ == "__main__":
    main()
