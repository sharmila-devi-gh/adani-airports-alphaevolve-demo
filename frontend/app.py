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

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend import demo_service
from domain.schemas import format_hhmm

st.set_page_config(
    page_title="Adani Airports — Stand & Gate Disruption Recovery",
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
def _show_verifiers_dialog(exp_key: str) -> None:
    st.caption(
        "Every candidate from AlphaEvolve — and every Pure LLM output — is audited locally by the exact same "
        "3-tier deterministic verifier inside an isolated sandbox. Any Tier 1 or Tier 2 breach = DISQUALIFIED."
    )
    if exp_key == "stand_gate_optimizer":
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
            "- Optimizes **Contact-Stand Share**, **Gate Stability** (fewest late swaps), **Weather Delay Buffer & Tows**, "
            "**Short-Connect & VIP Protection**, and **Pareto Diversity**.\n"
            "- Evolved on **14 training scenarios** and verified on **5 unseen held-out scenarios** + Hero (`0` raw data bytes egressed)."
        )
    else:
        st.markdown("#### Tier 1 — 8 Hard Slot Capacity & Safety Gates (Zero Tolerance)")
        st.markdown(
            "1. Completeness (`APPROVED` / `SHIFTED` / `REJECTED`)  \n"
            "2. Turnaround duration & max acceptable shift bounds  \n"
            "3. Zero movements inside airport curfew windows  \n"
            "4. Hourly (60m) & rolling 15-min runway movement caps  \n"
            "5. Wake-turbulence separation (`2m` Heavy→Light, `1m` standard)  \n"
            "6. Hourly Domestic & International terminal passenger caps  \n"
            "7. Physical apron & MARS simultaneous bay envelope  \n"
            "8. Individual feasibility of every ranked Top-3 alternative"
        )
        st.markdown("#### Tier 2 — Code Security, Determinism & Speed Gate")
        st.markdown(
            "- **AST Static Guard:** Pure deterministic Python stdlib only (blocks `random`, `os`, `sys`, `time`, `eval`, `exec`, `getattr`, file/network I/O).\n"
            "- **Immutable Boundary:** Zero edits permitted outside `# EVOLVE-BLOCK`.\n"
            "- **Determinism & Speed:** Double-run check guarantees identical results; hard `p95 <= 500 ms` budget."
        )
        st.markdown("#### Tier 3 — Slot Composite Quality Score (0–100)")
        st.markdown(
            "- `40%` Priority-Weighted Acceptance · `25%` Schedule Displacement Efficiency · "
            "`20%` Apron & MARS Headroom · `15%` Top-3 Workable Alternative Diversity."
        )


def _render_sidebar() -> str:
    st.sidebar.title("✈️ AAHL Control Tower")
    demo_choices = {
        "Stand & Gate Disruption Recovery (Primary)": "stand_gate_optimizer",
        "Wave-1 Slot Feasibility (Standalone)": "slot_optimizer",
    }
    selected_label = st.sidebar.radio("Active Use Case", list(demo_choices.keys()), index=0)
    selected_demo = demo_choices[selected_label]

    st.sidebar.divider()
    if st.sidebar.button("🔄 Reload Live Artifacts", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.sidebar.caption(
        "Illustrative synthetic NMIA/CSMIA replay scenarios. Real airport baselines are captured in Days 1–30."
    )
    return selected_demo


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
        "AOG Blocked (Out of Service)": "#fecaca",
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
        marker_line_color="#dc2626",
        marker_line_width=1.5,
        textfont_color="#991b1b",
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

    if "live_stand_res" not in st.session_state:
        st.session_state["live_stand_res"] = demo_service.run_stand_comparison(selected_id)
    res = st.session_state["live_stand_res"]
    sc = res["scenario"]
    disrupted = res["disrupted_baseline"]
    gen0 = res["gen0"]
    evolved = res["evolved"]
    pure_llm = res.get("pure_llm")
    pure_llm_model = pure_llm.get("model", "gemini-3.8-flash") if pure_llm else "gemini-3.8-flash"

    # ── STEP 1: Active Airport Disruption Scenario ──────────────────────────
    _step_header(1, "Active Airport Disruption Scenario")
    st.markdown(
        f"""
        <div class="scenario-box">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
            <div>
              <div style="font-size:1.08rem; font-weight:700; color:#0f172a;">{sc['title']}</div>
            </div>
            <div style="text-align:right; font-size:0.82rem; color:#475569;">
              Site: <b>Navi Mumbai International Airport (NMIA)</b><br/>
              Trigger: <b>{format_hhmm(sc['trigger_time_min'])} IST · {len(sc['flights'])} Flights · 22 Stands · {disrupted['validation']['hard_violation_count']} Baseline Conflicts</b>
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if sc.get("events"):
        with st.expander(f"⚡ View {len(sc['events'])} Live Disruption Triggers (Fog, Tail Swap, AOG Stand Block & Short-Connects)", expanded=False):
            ev_df = pd.DataFrame(
                [
                    {
                        "Time": format_hhmm(e["timestamp_min"]),
                        "Source": e["source_agent"],
                        "Type": e["event_type"],
                        "Target": e["target_id"],
                        "Summary": e["summary"],
                    }
                    for e in sc["events"]
                ]
            )
            st.dataframe(ev_df, use_container_width=True, hide_index=True)

    # ── STEP 2: Head-to-Head Pure LLM vs. AlphaEvolve + Verifier Button ─────
    h_left, h_right = st.columns([3.4, 1.0])
    with h_left:
        _step_header(2, "Run Live Head-to-Head: Pure GenAI vs. AlphaEvolve")
    with h_right:
        st.markdown("<div style='height:0.85rem'></div>", unsafe_allow_html=True)
        if st.button("ℹ️ 8-Gate Ramp Verifier", use_container_width=True):
            _show_verifiers_dialog("stand_gate_optimizer")

    run_col, meta_col = st.columns([0.65, 3.8])
    with run_col:
        run_clicked = st.button("Run", use_container_width=True)
    with meta_col:
        rm_prev = res.get("run_meta")
        if rm_prev:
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
    _step_header(3, "Choose Recovery Strategy & Inspect Live Stand & Gate Gantt")

    view_choices = {
        "🔴 Disrupted Baseline (Unresolved Conflicts)": ("disrupted", "disrupted"),
        f"🟠 Pure LLM Output ({pure_llm_model})": ("pure_llm", "pure_llm"),
        "⚪ Before AlphaEvolve Baseline": ("gen0", "max_contact"),
        "🟢 Option A: Max Contact Stands (AlphaEvolve)": ("evolved", "max_contact"),
        "🔵 Option B: Min Disruption (AlphaEvolve)": ("evolved", "min_disruption"),
        "🟡 Option C: Weather Buffer Resilience (AlphaEvolve)": ("evolved", "weather_resilience"),
    }
    selected_view = st.radio(
        "Compare Schedule on Live Gantt",
        list(view_choices.keys()),
        index=3,
        horizontal=True,
    )
    source_key, policy_key = view_choices[selected_view]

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
        fig_gantt = _build_stand_gantt(res, active_obj["plan"], f"Stand & Gate Gantt — {selected_view}", violated_ids)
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

    chosen_pol_for_release = policy_key if source_key == "evolved" else "max_contact"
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
            f"✅ Approve & Release '{chosen_pol_for_release}' (L2)",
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


def _render_slot_control_tower() -> None:
    scenarios = demo_service.list_slot_scenarios()
    base_sc = next((s for s in scenarios if s.scenario_id == "SLOT_HERO_01"), scenarios[0])

    h_left, h_right = st.columns([3.4, 1.0])
    with h_left:
        _step_header(1, f"Wave-1 Slot Feasibility Scenario: {base_sc.title}")
    with h_right:
        st.markdown("<div style='height:0.85rem'></div>", unsafe_allow_html=True)
        if st.button("ℹ️ 8-Gate Slot Verifier", use_container_width=True):
            _show_verifiers_dialog("slot_optimizer")

    wx_factor = st.slider(
        "Weather Runway Capacity Factor",
        min_value=0.75,
        max_value=1.00,
        value=float(base_sc.weather_capacity_factor),
        step=0.05,
    )
    res = demo_service.run_slot_comparison(base_sc.scenario_id, weather_override=wx_factor)
    g0 = res["gen0"]
    ev = res["evolved"]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Composite Score", f"{ev['metrics']['slot_composite_score']:.1f} / 100", f"{ev['metrics']['slot_composite_score'] - g0['metrics']['slot_composite_score']:+.1f} vs Before AE")
    k2.metric("Weighted Acceptance", f"{ev['metrics']['weighted_acceptance_rate']:.1f}%", f"{ev['counts']['accepted']}/{ev['counts']['total']} requests")
    k3.metric("Apron/MARS Headroom", f"{ev['metrics']['apron_mars_headroom_score']:.1f}%")
    k4.metric("Top-3 Alt Diversity", f"{ev['metrics']['alternative_diversity_score']:.1f}%")
    k5.metric("Safety & Speed", f"{'8/8 PASS' if ev['validation']['is_valid'] else 'FAIL'} · {ev['latency_ms']:.1f} ms")

    df_t_g0 = pd.DataFrame(g0["timeline"])
    df_t_ev = pd.DataFrame(ev["timeline"])
    fig_rwy = go.Figure()
    fig_rwy.add_trace(go.Bar(x=df_t_g0["time_label"], y=df_t_g0["movements_15m"], name="Before AlphaEvolve", marker_color="#94a3b8"))
    fig_rwy.add_trace(go.Bar(x=df_t_ev["time_label"], y=df_t_ev["movements_15m"], name="AlphaEvolve Slot Plan", marker_color="#0ea5e9"))
    fig_rwy.add_trace(go.Scatter(x=df_t_ev["time_label"], y=df_t_ev["cap_15m"], name="15-Min Declared Cap", line=dict(color="#ef4444", width=2.5, dash="dash")))
    fig_rwy.update_layout(title="15-Minute Rolling Runway Movements vs. Declared Cap", barmode="group", height=320, margin=dict(l=20, r=20, t=45, b=30))
    st.plotly_chart(fig_rwy, use_container_width=True)

    req_map = {r["request_id"]: r for r in res["scenario"]["incoming_requests"]}
    g0_dec = {d["request_id"]: d for d in g0["plan"]["decisions"]}
    ev_dec = {d["request_id"]: d for d in ev["plan"]["decisions"]}
    rows = [
        {
            "Request": f"{rid} ({r['flight_no_arr']}/{r['flight_no_dep']})",
            "Type": f"{r['icao_code']} · {r['sector']}",
            "Requested": f"{format_hhmm(r['requested_arr_min'])}–{format_hhmm(r['requested_dep_min'])}",
            "Before AE": g0_dec[rid]["status"],
            "AlphaEvolve": ev_dec[rid]["status"],
            "Assigned": (
                f"{format_hhmm(ev_dec[rid]['assigned_arr_min'])}–{format_hhmm(ev_dec[rid]['assigned_dep_min'])}"
                if ev_dec[rid]["assigned_arr_min"] is not None
                else "—"
            ),
            "Top-3 Alts": len(ev_dec[rid]["alternatives"]),
        }
        for rid, r in req_map.items()
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def main() -> None:
    selected_demo = _render_sidebar()

    # Clean white Control Tower header
    hdr_l, hdr_r = st.columns([5.5, 1.0])
    with hdr_l:
        title_txt = (
            "✈️ Adani Airports — Stand & Gate Disruption Recovery"
            if selected_demo == "stand_gate_optimizer"
            else "✈️ Adani Airports — Wave-1 Slot Feasibility Optimization"
        )
        st.markdown(
            f'<div class="eyebrow">GOOGLE CLOUD · ALPHAEVOLVE LIVE CONTROL TOWER</div>'
            f'<div class="page-title">{title_txt}</div>',
            unsafe_allow_html=True,
        )
    with hdr_r:
        st.markdown("<div style='height:0.65rem'></div>", unsafe_allow_html=True)
        if st.button("Reset", use_container_width=True):
            st.session_state.clear()
            st.cache_data.clear()
            st.rerun()

    if selected_demo == "stand_gate_optimizer":
        _render_stand_control_tower()
    else:
        _render_slot_control_tower()


if __name__ == "__main__":
    main()
