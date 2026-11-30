"""Adani Airports (AAHL) — AlphaEvolve Dual Airside Optimizer Console.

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
    page_title="Adani Airports — AlphaEvolve Airside Optimizer",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle executive aviation console styling
st.markdown(
    """
    <style>
      .hero-banner {
        background: linear-gradient(135deg, #0b1f3a 0%, #14365d 60%, #1c4e80 100%);
        color: #f8fafc;
        padding: 1.15rem 1.4rem;
        border-radius: 12px;
        margin-bottom: 1rem;
        border-left: 5px solid #38bdf8;
      }
      .hero-banner h2 { margin: 0 0 0.25rem 0; color: #ffffff; font-size: 1.45rem; }
      .hero-banner p { margin: 0; color: #cbd5e1; font-size: 0.92rem; }
      .pill-live {
        display: inline-block; padding: 2px 10px; border-radius: 999px;
        background: #065f46; color: #d1fae5; font-size: 0.78rem; font-weight: 600;
      }
      .pill-preview {
        display: inline-block; padding: 2px 10px; border-radius: 999px;
        background: #92400e; color: #fef3c7; font-size: 0.78rem; font-weight: 600;
      }
      .pill-safe {
        display: inline-block; padding: 3px 10px; border-radius: 999px;
        background: #14532d; color: #bbf7d0; font-size: 0.80rem; font-weight: 600;
      }
      .pill-fail {
        display: inline-block; padding: 3px 10px; border-radius: 999px;
        background: #7f1d1d; color: #fecaca; font-size: 0.80rem; font-weight: 600;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

BASE_DAY = datetime(2026, 6, 15, 0, 0)


def _min_to_dt(minute: int) -> datetime:
    return BASE_DAY + timedelta(minutes=int(minute))


def _provenance_pill(prov: Dict[str, Any]) -> str:
    if prov.get("source") == "live_alphaevolve_artifact":
        return f'<span class="pill-live">● {prov["badge"]}</span>'
    return f'<span class="pill-preview">◐ {prov["badge"]}</span>'


def _render_sidebar() -> str:
    st.sidebar.title("✈️ AAHL AlphaEvolve")
    st.sidebar.caption("Offline Evolutionary Discovery → Sub-Second Deterministic Execution")

    demo_choices = {
        "Demo 1 — Stand & Gate Allocation (Primary)": "stand_gate_optimizer",
        "Demo 2 — Slot Feasibility (Standalone)": "slot_optimizer",
    }
    selected_label = st.sidebar.radio(
        "Select Standalone Demo",
        list(demo_choices.keys()),
        index=0,
        help="Focus on one end-to-end demo at a time. Demo 1 (Stand & Gate) is the primary walkthrough.",
    )
    selected_demo = demo_choices[selected_label]

    st.sidebar.divider()
    if selected_demo == "stand_gate_optimizer":
        _, active_prov = demo_service.load_active_stand_solver()
        st.sidebar.markdown("**Active Solver — Stand & Gate**")
    else:
        _, active_prov = demo_service.load_active_slot_solver()
        st.sidebar.markdown("**Active Solver — Slot Feasibility**")
    st.sidebar.markdown(_provenance_pill(active_prov), unsafe_allow_html=True)

    st.sidebar.divider()
    if st.sidebar.button("🔄 Reload Evolved Artifacts", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.sidebar.markdown(
        """
        **Why AlphaEvolve?**
        - **0 hard safety violations** (8/8 PASS)
        - **`< 15 ms`** local execution
        - **0 runtime LLM tokens**
        - **0 raw flight data egress**
        """
    )
    st.sidebar.caption(
        "Illustrative synthetic NMIA/CSMIA replay benchmarks. Real airport baselines are captured in Days 1–30."
    )
    return selected_demo


def _render_slot_tab() -> None:
    scenarios = demo_service.list_slot_scenarios()
    sc_options = {
        f"{s.scenario_id} [{s.airport_code} · {s.split.upper()}] — {s.title}": s.scenario_id
        for s in scenarios
    }

    c_sel, c_wx = st.columns([3, 1.5])
    with c_sel:
        selected_label = st.selectbox("Select Wave-1 Slot Coordination Scenario", list(sc_options.keys()))
    selected_id = sc_options[selected_label]
    base_sc = next(s for s in scenarios if s.scenario_id == selected_id)
    with c_wx:
        wx_factor = st.slider(
            "Weather Runway Capacity Factor",
            min_value=0.75,
            max_value=1.00,
            value=float(base_sc.weather_capacity_factor),
            step=0.05,
            help="Simulates fog / monsoon runway acceptance rate (AAR) scaling in real time.",
        )

    res = demo_service.run_slot_comparison(selected_id, weather_override=wx_factor)
    g0 = res["gen0"]
    ev = res["evolved"]
    lim = res["limits"]

    st.markdown(_provenance_pill(res["provenance"]), unsafe_allow_html=True)
    st.caption(
        f"**{res['airport_name']}** | Declared Caps: `{lim['atm_60']} ATM/hr`, `{lim['atm_15']} ATM/15m`, "
        f"`{lim['dom_pax_per_hour']} Dom pax/hr`, `{lim['int_pax_per_hour']} Int pax/hr`, "
        f"Apron MARS=`{lim['mars_w']}`W + Dedicated=`{lim['ded_w']}W / {lim['ded_n']}N`"
    )

    # Top KPI delta cards
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(
        "Composite Score",
        f"{ev['metrics']['slot_composite_score']:.1f} / 100",
        f"{ev['metrics']['slot_composite_score'] - g0['metrics']['slot_composite_score']:+.1f} vs Gen-0",
    )
    k2.metric(
        "Weighted Acceptance",
        f"{ev['metrics']['weighted_acceptance_rate']:.1f}%",
        f"{ev['metrics']['weighted_acceptance_rate'] - g0['metrics']['weighted_acceptance_rate']:+.1f}% ({ev['counts']['accepted']}/{ev['counts']['total']})",
    )
    k3.metric(
        "Apron/MARS Headroom",
        f"{ev['metrics']['apron_mars_headroom_score']:.1f}%",
        f"{ev['metrics']['apron_mars_headroom_score'] - g0['metrics']['apron_mars_headroom_score']:+.1f}%",
    )
    k4.metric(
        "Top-3 Alt Diversity",
        f"{ev['metrics']['alternative_diversity_score']:.1f}%",
        f"{ev['metrics']['alternative_diversity_score'] - g0['metrics']['alternative_diversity_score']:+.1f}%",
    )
    ev_valid = ev["validation"]["is_valid"]
    k5.metric(
        "Hard Safety & Speed",
        f"{'8/8 PASS' if ev_valid else 'FAIL'} · {ev['latency_ms']:.1f} ms",
        f"Gen-0: {g0['latency_ms']:.1f} ms",
    )

    # 15-min Runway Movement Load & Apron Occupancy chart
    col_chart1, col_chart2 = st.columns(2)
    with col_chart1:
        df_t_g0 = pd.DataFrame(g0["timeline"])
        df_t_ev = pd.DataFrame(ev["timeline"])
        fig_rwy = go.Figure()
        fig_rwy.add_trace(
            go.Bar(x=df_t_g0["time_label"], y=df_t_g0["movements_15m"], name="Gen-0 FIFO", marker_color="#94a3b8")
        )
        fig_rwy.add_trace(
            go.Bar(x=df_t_ev["time_label"], y=df_t_ev["movements_15m"], name="AlphaEvolve Slot Plan", marker_color="#0ea5e9")
        )
        fig_rwy.add_trace(
            go.Scatter(
                x=df_t_ev["time_label"],
                y=df_t_ev["cap_15m"],
                name="15-Min Declared Cap",
                line=dict(color="#ef4444", width=2.5, dash="dash"),
            )
        )
        fig_rwy.update_layout(
            title="15-Minute Rolling Runway Movements vs. Declared Cap",
            barmode="group",
            height=320,
            margin=dict(l=20, r=20, t=45, b=30),
            yaxis_title="Movements / 15m",
            legend=dict(orientation="h", y=1.08),
        )
        st.plotly_chart(fig_rwy, use_container_width=True)

    with col_chart2:
        fig_apr = go.Figure()
        fig_apr.add_trace(
            go.Scatter(
                x=df_t_ev["time_label"],
                y=df_t_ev["narrowbodies_active"],
                name="Active Narrowbodies",
                stackgroup="one",
                line=dict(color="#38bdf8"),
            )
        )
        fig_apr.add_trace(
            go.Scatter(
                x=df_t_ev["time_label"],
                y=df_t_ev["widebodies_active"],
                name="Active Widebodies (E/F)",
                stackgroup="one",
                line=dict(color="#1d4ed8"),
            )
        )
        fig_apr.update_layout(
            title="Resulting Apron & MARS Concurrent Aircraft Profile",
            height=320,
            margin=dict(l=20, r=20, t=45, b=30),
            yaxis_title="Simultaneous Aircraft",
            legend=dict(orientation="h", y=1.08),
        )
        st.plotly_chart(fig_apr, use_container_width=True)

    # Decision table + Top-3 Workable Alternatives
    st.subheader("Incoming Slot Requests — Gen-0 vs. Evolved Decisions & Ranked Alternatives")
    req_map = {r["request_id"]: r for r in res["scenario"]["incoming_requests"]}
    g0_dec = {d["request_id"]: d for d in g0["plan"]["decisions"]}
    ev_dec = {d["request_id"]: d for d in ev["plan"]["decisions"]}

    rows = []
    for rid, r in req_map.items():
        d0 = g0_dec[rid]
        de = ev_dec[rid]
        req_str = f"{format_hhmm(r['requested_arr_min'])}–{format_hhmm(r['requested_dep_min'])}"
        ev_str = (
            f"{format_hhmm(de['assigned_arr_min'])}–{format_hhmm(de['assigned_dep_min'])}"
            if de["assigned_arr_min"] is not None
            else "—"
        )
        rows.append(
            {
                "Request": f"{rid} ({r['flight_no_arr']}/{r['flight_no_dep']})",
                "Type": f"{r['icao_code']} · {r['sector']} · {r['request_type']}",
                "Weight": r["priority_weight"],
                "Requested": req_str,
                "Gen-0 Status": d0["status"],
                "Evolved Status": de["status"],
                "Assigned Window": ev_str,
                "Top-3 Alts": len(de["alternatives"]),
                "Binding Constraints": ", ".join(de["binding_constraints"]) or "None",
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    with st.expander("Inspect Ranked Top-3 Workable Alternatives & Constraint Reasoning"):
        for rid, r in req_map.items():
            de = ev_dec[rid]
            st.markdown(
                f"**{rid} — {r['flight_no_arr']}/{r['flight_no_dep']} (`{r['icao_code']}` {r['sector']}, weight `{r['priority_weight']}`)** · "
                f"Status: `{de['status']}` — {de['reason']}"
            )
            if de["alternatives"]:
                alt_rows = [
                    {
                        "Trade-off Label": a["label"],
                        "Alternative Window": f"{format_hhmm(a['arr_min'])}–{format_hhmm(a['dep_min'])}",
                        "Displacement": f"{a['displacement_min']}m",
                        "Reasoning": a["reason"],
                    }
                    for a in de["alternatives"]
                ]
                st.dataframe(pd.DataFrame(alt_rows), use_container_width=True, hide_index=True)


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
        for s in sorted(
            stands,
            key=lambda s: (0 if s["is_contact"] else 1, s["pier"], s["stand_id"]),
        )
    ]
    stand_meta = {s["stand_id"]: s for s in stands}
    flights_map = {f["flight_id"]: f for f in sc["flights"]}
    tow_dur = int(cfg["turnaround_rules"]["tow_duration_min"])

    records: List[Dict[str, Any]] = []
    for a in plan_dict["assignments"]:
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
            st_info = stand_meta[sid]
            records.append(
                {
                    "Stand": f"{sid} ({'C' if st_info['is_contact'] else 'R'}·{st_info['max_icao_code']})",
                    "StandRaw": sid,
                    "Start": _min_to_dt(s_min),
                    "Finish": _min_to_dt(e_min),
                    "Flight": f"{f['arr_flight_no']} ({f['icao_code']})",
                    "Category": cat,
                    "Details": (
                        f"{f['flight_id']} · {f['arr_flight_no']}/{f['dep_flight_no']} | "
                        f"Code {f['icao_code']} {f['sector']} | {f['pax_arr']+f['pax_dep']} pax | "
                        f"Base: {f['baseline_stand_id']} → Assigned: {sid} ({leg_lbl})"
                        + (" [SWAPPED]" if changed else " [UNCHANGED]")
                    ),
                }
            )

    df = pd.DataFrame(records)
    y_labels = [
        f"{sid} ({'C' if stand_meta[sid]['is_contact'] else 'R'}·{stand_meta[sid]['max_icao_code']})"
        for sid in stand_order
    ]

    color_map = {
        "Hard Safety Conflict": "#dc2626",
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
    fig.update_yaxes(autorange="reversed", title="")
    fig.update_xaxes(tickformat="%H:%M", title="Time of Day (IST)")
    fig.update_traces(textposition="inside", insidetextanchor="middle", textfont_size=10)

    # Overlay blocked / AOG stand intervals as red shaded bands
    for b_sid, windows in sc.get("blocked_stands", {}).items():
        if b_sid in stand_meta:
            y_lbl = f"{b_sid} ({'C' if stand_meta[b_sid]['is_contact'] else 'R'}·{stand_meta[b_sid]['max_icao_code']})"
            y_idx = y_labels.index(y_lbl)
            for ws, we in windows:
                fig.add_shape(
                    type="rect",
                    x0=_min_to_dt(ws),
                    x1=_min_to_dt(we),
                    y0=y_idx - 0.45,
                    y1=y_idx + 0.45,
                    fillcolor="rgba(220, 38, 38, 0.28)",
                    line=dict(color="#dc2626", width=1.5, dash="dot"),
                    layer="below",
                )
                fig.add_annotation(
                    x=_min_to_dt((ws + we) // 2),
                    y=y_lbl,
                    text="AOG BLOCKED",
                    showarrow=False,
                    font=dict(color="#991b1b", size=9, family="monospace"),
                )

    # Trigger time vertical marker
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

    fig.update_layout(
        height=610,
        margin=dict(l=20, r=20, t=50, b=30),
        legend=dict(orientation="h", y=1.06),
    )
    return fig


def _render_stand_tab() -> None:
    if "audit_trail" not in st.session_state:
        st.session_state.audit_trail = []
    if "released_state" not in st.session_state:
        st.session_state.released_state = "L1_ADVISORY"

    scenarios = demo_service.list_stand_scenarios()
    sc_options = {
        f"{s.scenario_id} [{s.airport_code} · {s.split.upper()}] — {s.title}": s.scenario_id
        for s in scenarios
    }
    selected_label = st.selectbox("Select Stand & Gate Disruption Scenario", list(sc_options.keys()))
    selected_id = sc_options[selected_label]

    res = demo_service.run_stand_comparison(selected_id)
    sc = res["scenario"]
    disrupted = res["disrupted_baseline"]
    gen0 = res["gen0"]
    evolved = res["evolved"]

    st.markdown(_provenance_pill(res["provenance"]), unsafe_allow_html=True)

    # Upstream disruption signal strip
    if sc.get("events"):
        with st.expander(
            f"⚡ Live Disruption Triggers ({len(sc['events'])} upstream events · {disrupted['validation']['hard_violation_count']} baseline hard violations)",
            expanded=(sc["scenario_id"] == "STAND_HERO_01"),
        ):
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

    # Plan selector
    view_choices = {
        "🔴 Disrupted Baseline (Unresolved Hard Conflicts)": ("disrupted", "disrupted"),
        "⚪ Gen-0 Remote-First Baseline": ("gen0", "max_contact"),
        "🟢 Option A: Max Contact Stands (AlphaEvolve Pareto)": ("evolved", "max_contact"),
        "🔵 Option B: Min Disruption / Fewest Late Swaps (AlphaEvolve Pareto)": ("evolved", "min_disruption"),
        "🟡 Option C: Weather Buffer Resilience (AlphaEvolve Pareto)": ("evolved", "weather_resilience"),
    }
    selected_view = st.radio(
        "Compare Gantt Plan View",
        list(view_choices.keys()),
        index=2,
        horizontal=True,
    )
    source_key, policy_key = view_choices[selected_view]

    if source_key == "disrupted":
        active_obj = disrupted
        active_latency = 0.0
    elif source_key == "gen0":
        active_obj = gen0["policies"][policy_key]
        active_latency = gen0["latency_ms"]
    else:
        active_obj = evolved["policies"][policy_key]
        active_latency = evolved["latency_ms"]

    val = active_obj["validation"]
    kpis = active_obj["kpis"]
    violated_ids = {v["entity_id"] for v in val["violations"]}

    # KPI Row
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
    c6.metric("Solve Latency", f"{active_latency:.1f} ms", "0 LLM tokens")

    if not val["is_valid"]:
        st.error(
            "**Hard Ramp Safety Violations Detected:** "
            + " | ".join(v["message"] for v in val["violations"][:4])
        )

    # Interactive Gantt Chart
    fig_gantt = _build_stand_gantt(res, active_obj["plan"], f"Aviio Stand & Gate Gantt — {selected_view}", violated_ids)
    st.plotly_chart(fig_gantt, use_container_width=True)

    # Side-by-side Top-3 Pareto Trade-Off Table + Scatter
    col_tbl, col_scat = st.columns([1.4, 1.0])
    pareto_rows = []
    for label_name, obj, lat in [
        ("Gen-0 Baseline", gen0["policies"]["max_contact"], gen0["latency_ms"]),
        ("Option A: Max Contact", evolved["policies"]["max_contact"], evolved["latency_ms"]),
        ("Option B: Min Disruption", evolved["policies"]["min_disruption"], evolved["latency_ms"]),
        ("Option C: Weather Resilience", evolved["policies"]["weather_resilience"], evolved["latency_ms"]),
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
    df_pareto = pd.DataFrame(pareto_rows)

    with col_tbl:
        st.subheader("Top-3 Pareto Trade-Off Matrix (vs. Gen-0)")
        st.dataframe(df_pareto, use_container_width=True, hide_index=True)
        st.caption(
            f"Bundle Composite: Gen-0 `{gen0['bundle_scores']['stand_composite_score']:.2f}` → "
            f"Active `{evolved['bundle_scores']['stand_composite_score']:.2f}` "
            f"(Pareto Diversity: `{evolved['bundle_scores']['pareto_diversity_score']:.1f}%`)"
        )

    with col_scat:
        fig_p = px.scatter(
            df_pareto,
            x="Stability",
            y="Contact %",
            size="Buffer/Tow",
            color="Plan",
            text="Plan",
            title="Pareto Frontier: Contact Share vs. Stability",
            range_x=[0, 105],
            range_y=[0, 105],
        )
        fig_p.update_traces(textposition="top center")
        fig_p.update_layout(height=300, margin=dict(l=15, r=15, t=40, b=20), showlegend=False)
        st.plotly_chart(fig_p, use_container_width=True)

    # Executive Brief + Human-in-the-Loop L2 Release & L1 Kill-Switch
    st.divider()
    col_brief, col_ctrl = st.columns([1.8, 1.0])
    chosen_pol_for_release = policy_key if source_key == "evolved" else "max_contact"
    with col_brief:
        st.subheader("AOCC Duty Manager Executive Briefing")
        st.markdown(demo_service.build_executive_brief(res, chosen_pol_for_release))

    with col_ctrl:
        st.subheader("Human Governance Gate (L2 / L1)")
        st.caption(f"Current Operational Mode: `{st.session_state.released_state}`")
        sel_pol_obj = evolved["policies"][chosen_pol_for_release]
        can_release = sel_pol_obj["validation"]["is_valid"]
        if st.button(
            f"✅ L2 Approve & Release ({chosen_pol_for_release})",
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

    if st.session_state.audit_trail:
        st.markdown("**Immutable Session Governance Audit Trail**")
        st.dataframe(pd.DataFrame(st.session_state.audit_trail), use_container_width=True, hide_index=True)


@st.cache_data(show_spinner=False)
def _cached_pure_llm_cmp(experiment_key: str) -> Dict[str, Any]:
    return demo_service.load_pure_llm_comparison(experiment_key)


def _render_verifiers_panel(exp_key: str) -> None:
    st.markdown("### What Are the Verifiers Used? (3-Tier Deterministic Gate Funnel)")
    st.caption(
        "Every candidate program from AlphaEvolve — and every Pure LLM baseline — is audited locally by the exact same "
        "3-tier deterministic verifier inside an isolated subprocess. Any Tier 1 or Tier 2 breach returns DISQUALIFIED (`score=None`)."
    )
    t1, t2, t3 = st.columns(3)
    with t1:
        st.info(
            "**Tier 1 — Code Security, Determinism & Speed**\n"
            "- **AST Static Guard:** Pure deterministic Python stdlib only (blocks `random`, `os`, `sys`, `time`, `eval`, `exec`, `getattr`, file/network I/O).\n"
            "- **Tamper Check:** Zero edits allowed outside `# EVOLVE-BLOCK`.\n"
            "- **Determinism:** Double-run check enforces identical outputs.\n"
            "- **Speed Budget:** Hard `p95 <= 500 ms` latency limit."
        )
    with t2:
        if exp_key == "stand_gate_optimizer":
            st.warning(
                "**Tier 2 — 8 Hard Ramp Safety Gates (Zero Tolerance)**\n"
                "1. Every flight assigned to a valid stand + matching gate\n"
                "2. Locked (already parked) flights never moved\n"
                "3. Zero overlap with AOG / out-of-service stands\n"
                "4. Plane wingspan fits stand size (`ICAO B/C/E/F`)\n"
                "5. Domestic / International security segregation (`DOM`/`INT`/`SWING`)\n"
                "6. Zero overlap + `15m/20m` turnaround & `25m` SWING sweep buffers\n"
                "7. **MARS lock** respected (`10m` widebody vs. twin-narrowbody lock)\n"
                "8. Split-stay tow timing & destination validity"
            )
        else:
            st.warning(
                "**Tier 2 — 8 Hard Slot Safety Gates (Zero Tolerance)**\n"
                "1. Every incoming request answered (`APPROVED`/`SHIFTED`/`REJECTED`)\n"
                "2. Turnaround duration & max shift bounds respected\n"
                "3. Zero arrivals/departures inside airport curfew windows\n"
                "4. Hourly (60m) & rolling 15-min runway movement caps respected\n"
                "5. Wake-turbulence separation (`2m` Heavy→Light, `1m` standard)\n"
                "6. Hourly Domestic & International terminal pax caps respected\n"
                "7. Physical apron & **MARS** simultaneous bay envelope respected\n"
                "8. Every listed Top-3 alternative individually verified safe"
            )
    with t3:
        if exp_key == "stand_gate_optimizer":
            st.success(
                "**Tier 3 — Business Quality & Pareto Score (0–100)**\n"
                "Scored *only* if Tiers 1 & 2 pass 100% on all 3 policies:\n"
                "- **Contact-Stand Share:** Pax on jetbridges vs. remote buses + airline pier match\n"
                "- **Stability:** Fewest late gate swaps near trigger time\n"
                "- **Resilience:** Excess delay buffer slack (up to `30m`) + low tows\n"
                "- **Connects & VIP:** Short-connect walk feasibility + VIP gates\n"
                "- **Pareto Diversity:** 3 genuinely distinct, non-dominated plans\n"
                "- **Generalization:** Evolved on 14 train cases; audited on **5 unseen held-out** + hero"
            )
        else:
            st.success(
                "**Tier 3 — Business Quality Score (0–100)**\n"
                "Scored *only* if Tiers 1 & 2 pass 100%:\n"
                "- **40% Priority-Weighted Acceptance** (`APPROVED`/`SHIFTED`)\n"
                "- **25% Displacement Efficiency** (smallest time shift)\n"
                "- **20% Downstream Apron & MARS Headroom**\n"
                "- **15% Top-3 Workable Alternative Diversity & Reasoning**\n"
                "- **Generalization:** Evolved on 14 train cases; audited on **5 unseen held-out** + hero"
            )


def _render_pure_llm_vs_ae_tab(exp_key: str) -> None:
    demo_name = "Stand & Gate Allocation" if exp_key == "stand_gate_optimizer" else "Slot Feasibility"
    st.subheader(f"Pure LLM vs. Google Cloud AlphaEvolve — {demo_name}")

    # Explicit executive contrast banner
    col_llm, col_ae = st.columns(2)
    with col_llm:
        st.error(
            "**Pure LLM (Direct Prompting & Unguided One-Shot)**\n\n"
            "- **Hard Safety:** Pure LLM typically breaks **1–6+ hard ramp/MARS/buffer rules**.\n"
            "- **Latency:** Takes **5–25 seconds** per schedule event.\n"
            "- **Reliability:** **Non-deterministic** across runs; Mode B one-shot code without verifier feedback frequently fails safety/edge-case gates.\n"
            "- **Privacy & Cost:** Direct prompting requires **sending live flight schedules to an LLM on every event**."
        )
    with col_ae:
        st.success(
            "**Google Cloud AlphaEvolve (Verifier-Guided Evolved Python)**\n\n"
            "- **Hard Safety:** Delivers **0 hard violations (8/8 PASS)** across all 20 scenarios (14 train + 5 unseen held-out + 1 hero).\n"
            "- **Latency:** Runs locally in **`< 15 ms`** (~1,000× faster than direct LLM prompting).\n"
            "- **Reliability:** **100% deterministic**, auditable Python evolved against our 3-tier verifiers.\n"
            "- **Privacy & Cost:** **0 runtime LLM tokens** and **0 raw data egress**."
        )

    cmp_data = _cached_pure_llm_cmp(exp_key)
    st.markdown(_provenance_pill(cmp_data["provenance"]), unsafe_allow_html=True)

    # Side-by-side operational comparison matrix
    st.markdown("### Side-by-Side Operational Reality Matrix")
    st.dataframe(pd.DataFrame(cmp_data["runtime_reality_matrix"]), use_container_width=True, hide_index=True)

    # Mode B: Gen-0 vs One-Shot Pure LLM Code vs AlphaEvolve across Train / Heldout / Hero
    st.markdown("### Mode B Benchmark: Gen-0 Seed vs. Pure LLM One-Shot Code vs. AlphaEvolve")
    g0_sp = cmp_data["gen0_splits"]
    ev_sp = cmp_data["active_splits"]
    os_data = cmp_data["oneshot_llm"]

    chart_rows: List[Dict[str, Any]] = []
    for split_key, split_lbl in (("train", "Train (14 sc)"), ("heldout", "Unseen Held-Out (5 sc)"), ("hero", "Hero Scenario (1 sc)")):
        chart_rows.append({"Split": split_lbl, "Approach": "Gen-0 Baseline", "Score": g0_sp[split_key]["primary_score"]})
        if os_data is not None:
            s_info = os_data["splits"][split_key]
            chart_rows.append(
                {
                    "Split": split_lbl,
                    "Approach": f"Pure LLM One-Shot ({os_data['model']})",
                    "Score": s_info["primary_score"] if s_info["feasible"] and s_info["primary_score"] is not None else 0.0,
                }
            )
        chart_rows.append({"Split": split_lbl, "Approach": "AlphaEvolve Winner", "Score": ev_sp[split_key]["primary_score"]})

    color_map = {
        "Gen-0 Baseline": "#94a3b8",
        "AlphaEvolve Winner": "#10b981",
    }
    if os_data is not None:
        color_map[f"Pure LLM One-Shot ({os_data['model']})"] = "#f59e0b"

    fig_cmp = px.bar(
        pd.DataFrame(chart_rows),
        x="Split",
        y="Score",
        color="Approach",
        barmode="group",
        color_discrete_map=color_map,
        title="3-Tier Verifier Composite Score Across Splits (Disqualified Candidates Score 0)",
        range_y=[0, 100],
    )
    fig_cmp.update_layout(height=340, margin=dict(l=20, r=20, t=45, b=30), legend=dict(orientation="h", y=1.08))
    st.plotly_chart(fig_cmp, use_container_width=True)

    # Mode B Live Audit Details or Copy-Paste Run Command
    if os_data is None:
        short_flag = "stand" if exp_key == "stand_gate_optimizer" else "slot"
        extra_flag = " --include-direct-hero" if exp_key == "stand_gate_optimizer" else ""
        st.info(
            "No live Mode B Pure LLM baseline captured yet in `artifacts/pure_llm_baseline/`. "
            "Run this command on your Cloudtop (`sd-proj-382223`) and click **Reload Evolved Artifacts**:"
        )
        st.code(
            f"python3 scripts/run_pure_llm_baseline.py --experiment {short_flag}{extra_flag}",
            language="bash",
        )
    else:
        st.markdown(f"#### Mode B Live Verifier Audit (`{os_data['model']}`, generated in `{os_data['llm_generation_ms']:.0f} ms`, 0 retries)")
        c1, c2, c3 = st.columns(3)
        for col, sp_key, sp_lbl in ((c1, "train", "Train (14 sc)"), (c2, "heldout", "Unseen Held-Out (5 sc)"), (c3, "hero", "Hero (1 sc)")):
            s_info = os_data["splits"][sp_key]
            ae_sc = ev_sp[sp_key]["primary_score"]
            if s_info["feasible"] and s_info["primary_score"] is not None:
                col.metric(
                    f"One-Shot LLM — {sp_lbl}",
                    f"{s_info['primary_score']:.2f} / 100",
                    f"{s_info['primary_score'] - ae_sc:+.2f} vs AlphaEvolve",
                )
            else:
                col.metric(f"One-Shot LLM — {sp_lbl}", "DISQUALIFIED", "Blocked by 3-tier verifier", delta_color="inverse")
                col.caption(s_info["insight"])

        with st.expander("Inspect One-Shot Pure LLM Generated Python Code"):
            st.code(os_data.get("generated_code", ""), language="python")

    # Direct Hero Schedule Probe Audit (for Stand & Gate when run)
    direct_hero = cmp_data["direct_llm_hero"] if exp_key == "stand_gate_optimizer" else None
    if direct_hero is not None:
        val = direct_hero["validation"]
        st.markdown(f"#### Live Direct LLM-in-the-Loop Audit on `STAND_HERO_01` (`{direct_hero['model']}`)")
        d1, d2, d3, d4 = st.columns(4)
        d1.metric(
            "Hard Ramp Safety Violations",
            f"{val['hard_violation_count']} violations",
            "8/8 PASS" if val["is_valid"] else "FAILED SAFETY GATE",
            delta_color="normal" if val["is_valid"] else "inverse",
        )
        d2.metric("LLM Runtime Latency", f"{direct_hero['latency_ms']:.0f} ms", f"vs AlphaEvolve {ev_sp['hero']['p95_latency_ms']:.1f} ms")
        d3.metric("Live Schedule Egress", f"{direct_hero['raw_schedule_bytes_egressed']:,} bytes", "vs AlphaEvolve 0 bytes")
        d4.metric("Determinism", "Non-deterministic", "vs AlphaEvolve 100% deterministic")
        if val["violations"]:
            with st.expander(f"Inspect {len(val['violations'])} Hard Safety Violation(s) Caught on Direct LLM Output", expanded=True):
                st.dataframe(pd.DataFrame(val["violations"]), use_container_width=True, hide_index=True)

    st.divider()
    _render_verifiers_panel(exp_key)

    # Optional expandable proof of real evolved code diff (if live AlphaEvolve trace exists)
    studio = demo_service.load_discovery_studio_data(exp_key)
    if studio["has_live_trace"] and studio["diff_patch"]:
        with st.expander("Inspect Real AlphaEvolve Python Diff (Gen-0 → Evolved Winner) & Zero-Egress Audit"):
            st.caption(
                f"Live AlphaEvolve Run (`{studio['experiment'].get('project_id', 'sd-proj-382223')}`): "
                f"Raw scenario bytes egressed = `{studio['total_raw_scenario_bytes_egressed']}` bytes | "
                f"Candidates caught by verifier during evolution = `{cmp_data['evolution_candidates_rejected_by_verifier']}/{cmp_data['evolution_candidates_total']}`."
            )
            st.code(studio["diff_patch"], language="diff")


def main() -> None:
    selected_demo = _render_sidebar()
    if selected_demo == "stand_gate_optimizer":
        banner_title = "✈️ Adani Airports — AlphaEvolve Stand & Gate Optimizer (Demo 1)"
        banner_sub = (
            "Discovered offline via <b>Google Cloud AlphaEvolve</b> and executed online as "
            "<b>sub-second deterministic Python</b> — <b>0 hard violations (8/8 PASS)</b> in <b>&lt; 15 ms</b>, "
            "<b>0 runtime LLM tokens</b>, and <b>0 raw flight data egress</b>."
        )
        tab1_label = "1. Live Stand & Gate Optimizer (Aviio Gantt)"
    else:
        banner_title = "✈️ Adani Airports — AlphaEvolve Slot Feasibility Optimizer (Demo 2)"
        banner_sub = (
            "Standalone Wave-1 Slot Feasibility demo discovered offline via <b>Google Cloud AlphaEvolve</b> — "
            "<b>8/8 hard capacity &amp; safety gates</b> verified in milliseconds with Top-3 ranked alternatives."
        )
        tab1_label = "1. Live Slot Feasibility Workbench (Score)"

    st.markdown(
        f"""
        <div class="hero-banner">
          <h2>{banner_title}</h2>
          <p>{banner_sub}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2 = st.tabs([tab1_label, "2. Pure LLM vs. AlphaEvolve & Verifiers"])
    with tab1:
        if selected_demo == "stand_gate_optimizer":
            _render_stand_tab()
        else:
            _render_slot_tab()
    with tab2:
        _render_pure_llm_vs_ae_tab(selected_demo)


if __name__ == "__main__":
    main()
