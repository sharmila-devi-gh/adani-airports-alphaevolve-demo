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


def _render_sidebar() -> None:
    st.sidebar.title("✈️ AAHL AlphaEvolve")
    st.sidebar.caption("Offline Evolutionary Discovery → Sub-Second Deterministic Execution")

    _, slot_prov = demo_service.load_active_slot_solver()
    _, stand_prov = demo_service.load_active_stand_solver()

    st.sidebar.markdown("**Exp #1 — Wave-1 Slot Optimizer**")
    st.sidebar.markdown(_provenance_pill(slot_prov), unsafe_allow_html=True)
    st.sidebar.markdown("**Exp #2 — Stand & Gate Optimizer**")
    st.sidebar.markdown(_provenance_pill(stand_prov), unsafe_allow_html=True)

    st.sidebar.divider()
    if st.sidebar.button("🔄 Reload Evolved Artifacts", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.sidebar.markdown(
        """
        **Architecture Highlights**
        - **0 runtime LLM tokens** for optimization
        - **100% hard safety verified** (`domain/validators.py`)
        - **Zero raw data egress** during AlphaEvolve discovery
        - **Multi-airport portable** (`NMIA` ↔ `CSMIA` JSON packs)
        """
    )
    st.sidebar.caption(
        "Illustrative synthetic NMIA/CSMIA replay benchmarks. Real AAHL baselines are captured in Days 1–30."
    )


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


def _render_discovery_tab() -> None:
    exp_map = {
        "Experiment #1 — Wave-1 Slot Feasibility Optimizer": "slot_optimizer",
        "Experiment #2 — Close-Behind Stand & Gate Optimizer": "stand_gate_optimizer",
    }
    choice = st.radio("Select AlphaEvolve Experiment", list(exp_map.keys()), horizontal=True)
    exp_key = exp_map[choice]
    data = demo_service.load_discovery_studio_data(exp_key)

    if not data["has_live_trace"]:
        run_cmd = (
            "python3 scripts/run_slot_evolution.py --max-programs 20 --concurrency 4"
            if exp_key == "slot_optimizer"
            else "python3 scripts/run_stand_evolution.py --max-programs 20 --concurrency 4"
        )
        st.info(
            f"No live AlphaEvolve trace saved in `artifacts/{exp_key}/` yet. "
            f"Run the command below on your authenticated Cloudtop (`sd-proj-382223`) and click **Reload Evolved Artifacts**:"
        )
        st.code(run_cmd, language="bash")
        st.markdown(
            """
            **What Happens During Live AlphaEvolve Discovery (Split Privacy Architecture):**
            1. Only the seed Python source file inside `# EVOLVE-BLOCK` + anonymous scalar scores/insights cross to Google Cloud AlphaEvolve (`sd-proj-382223`).
            2. All 14 training + 5 held-out + 1 hero operational replay scenarios remain **100% client-side** (`0` raw scenario bytes egressed).
            3. Every candidate passes our **3-Tier Isolated Evaluator**: AST anti-reward-hacking guard + determinism + `<= 500 ms` latency → 100% hard safety verification → multi-objective Pareto score.
            4. The winning deterministic Python program is saved locally under `artifacts/` for zero-token production execution.
            """
        )
        return

    meta = data["experiment"]
    lineage = data["lineage"]

    # Summary KPI cards
    c1, c2, c3, c4, c5 = st.columns(5)
    seed_tr = meta.get("seed_train_score") or 0.0
    best_tr = meta.get("best_train_score") or seed_tr
    seed_hd = meta.get("seed_heldout_score") or 0.0
    best_hd = meta.get("best_heldout_score") or seed_hd
    seed_hr = meta.get("seed_hero_score") or 0.0
    best_hr = meta.get("best_hero_score") or seed_hr

    c1.metric("Train Score (14 sc)", f"{best_tr:.2f} / 100", f"{best_tr - seed_tr:+.2f} vs Gen-0")
    c2.metric("Unseen Held-Out (5 sc)", f"{best_hd:.2f} / 100", f"{best_hd - seed_hd:+.2f} vs Gen-0")
    c3.metric("Hero Scenario", f"{best_hr:.2f} / 100", f"{best_hr - seed_hr:+.2f} vs Gen-0")
    valid_cnt = sum(1 for row in lineage[1:] if row.get("feasible"))
    tot_cnt = max(0, len(lineage) - 1)
    c4.metric("Safety-Valid Candidates", f"{valid_cnt} / {tot_cnt}", "AST + 8 Hard Gates")
    c5.metric(
        "Raw Scenario Egress",
        f"{data['total_raw_scenario_bytes_egressed']} bytes",
        "100% Split-Privacy",
    )

    # Evolution curve chart
    df_lin = pd.DataFrame(lineage)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df_lin["step"],
            y=df_lin["best_so_far"],
            mode="lines+markers",
            name="Best-So-Far Frontier",
            line=dict(color="#10b981", width=3, shape="hv"),
        )
    )
    feas_df = df_lin[df_lin["feasible"] == True]
    disq_df = df_lin[df_lin["feasible"] == False]
    fig.add_trace(
        go.Scatter(
            x=feas_df["step"],
            y=feas_df["primary_score"],
            mode="markers",
            name="Safety-Valid Candidate",
            marker=dict(color="#0ea5e9", size=9),
            text=feas_df["insight"],
        )
    )
    if not disq_df.empty:
        fig.add_trace(
            go.Scatter(
                x=disq_df["step"],
                y=[max(0.0, seed_tr * 0.5)] * len(disq_df),
                mode="markers",
                name="Disqualified (AST / Safety / Latency)",
                marker=dict(color="#ef4444", symbol="x", size=10),
                text=disq_df["insight"],
            )
        )
    fig.update_layout(
        title=f"Live AlphaEvolve Learning Curve (`{meta.get('project_id', 'sd-proj-382223')}`)",
        xaxis_title="Candidate Program Evaluation Step",
        yaxis_title="Composite Score (0–100)",
        height=360,
        margin=dict(l=20, r=20, t=45, b=30),
        legend=dict(orientation="h", y=1.08),
    )
    st.plotly_chart(fig, use_container_width=True)

    col_diff, col_priv = st.columns([1.4, 1.0])
    with col_diff:
        st.subheader("Real Python Code Diff (Gen-0 → AlphaEvolve Winner)")
        st.code(data["diff_patch"] or "# No diff lines recorded.", language="diff")

    with col_priv:
        st.subheader("Zero-Data-Egress Privacy Boundary Audit")
        if data["audit_rows"]:
            df_aud = pd.DataFrame(data["audit_rows"])[
                ["step", "code_bytes_in", "score_bytes_out", "scenarios_evaluated_locally", "raw_scenario_bytes_egressed", "primary_score"]
            ]
            st.dataframe(df_aud, use_container_width=True, hide_index=True)
        else:
            st.caption("Privacy JSONL audit logs are written locally on the runner machine (git-ignored).")


@st.cache_data(show_spinner=False)
def _cached_cross_airport() -> Dict[str, Any]:
    return demo_service.run_cross_airport_benchmark()


def _render_portability_tab() -> None:
    st.subheader("Multi-Airport Config-Pack Portability: NMIA ↔ CSMIA (Zero Code Changes)")
    st.caption(
        "The exact same evolved Slot & Stand algorithms execute across both Navi Mumbai (Greenfield) and "
        "Mumbai CSMIA (Brownfield T1/T2) purely by swapping declarative JSON airport config packs."
    )

    bench = _cached_cross_airport()
    nmia = bench["airports"]["NMIA"]
    csmia = bench["airports"]["CSMIA"]

    col_a, col_b = st.columns(2)
    for col, code, d in ((col_a, "NMIA", nmia), (col_b, "CSMIA", csmia)):
        with col:
            st.markdown(f"### {code} — {d['airport_name']}")
            st.caption(d["role"])
            m1, m2, m3 = st.columns(3)
            m1.metric("Stands (C / R)", f"{d['stand_count']} ({d['contact_stands']}C / {d['remote_stands']}R)", f"{d['mars_groups']} MARS groups")
            m2.metric(
                "Exp #1 Slot Score",
                f"{d['slot_evolved_mean']:.1f} / 100",
                f"{d['slot_evolved_mean'] - d['slot_gen0_mean']:+.1f} vs Gen-0 ({d['slot_valid_pct']:.0f}% valid)",
            )
            m3.metric(
                "Exp #2 Stand Score",
                f"{d['stand_evolved_mean']:.1f} / 100",
                f"{d['stand_evolved_mean'] - d['stand_gen0_mean']:+.1f} vs Gen-0 ({d['stand_valid_pct']:.0f}% valid)",
            )

    chart_df = pd.DataFrame(
        [
            {"Airport": "NMIA", "Experiment": "Exp #1: Slot", "Solver": "Gen-0 Baseline", "Score": nmia["slot_gen0_mean"]},
            {"Airport": "NMIA", "Experiment": "Exp #1: Slot", "Solver": "Active Evolved", "Score": nmia["slot_evolved_mean"]},
            {"Airport": "CSMIA", "Experiment": "Exp #1: Slot", "Solver": "Gen-0 Baseline", "Score": csmia["slot_gen0_mean"]},
            {"Airport": "CSMIA", "Experiment": "Exp #1: Slot", "Solver": "Active Evolved", "Score": csmia["slot_evolved_mean"]},
            {"Airport": "NMIA", "Experiment": "Exp #2: Stand/Gate", "Solver": "Gen-0 Baseline", "Score": nmia["stand_gen0_mean"]},
            {"Airport": "NMIA", "Experiment": "Exp #2: Stand/Gate", "Solver": "Active Evolved", "Score": nmia["stand_evolved_mean"]},
            {"Airport": "CSMIA", "Experiment": "Exp #2: Stand/Gate", "Solver": "Gen-0 Baseline", "Score": csmia["stand_gen0_mean"]},
            {"Airport": "CSMIA", "Experiment": "Exp #2: Stand/Gate", "Solver": "Active Evolved", "Score": csmia["stand_evolved_mean"]},
        ]
    )
    fig_port = px.bar(
        chart_df,
        x="Airport",
        y="Score",
        color="Solver",
        barmode="group",
        facet_col="Experiment",
        color_discrete_map={"Gen-0 Baseline": "#94a3b8", "Active Evolved": "#0ea5e9"},
        title="Zero-Code-Change Generalization Across 40 Synthetic Scenarios (NMIA & CSMIA)",
        range_y=[0, 100],
    )
    fig_port.update_layout(height=360, margin=dict(l=20, r=20, t=55, b=30))
    st.plotly_chart(fig_port, use_container_width=True)

    st.subheader("Pragmatic 90-Day Joint Pilot Roadmap (AAHL)")
    roadmap_df = pd.DataFrame(
        [
            {
                "Phase": "Days 1–30 (Shadow Replay & Baseline)",
                "Scope": "Ingest 30 days of historical Score slots & Aviio stand logs for NMIA/CSMIA inside AAHL VPC; capture true baseline KPIs & run offline AlphaEvolve discovery.",
                "Governance": "L0/L1 Offline Shadow Only (0 live flight impact)",
            },
            {
                "Phase": "Days 31–60 (L1 Advisory Side-by-Side)",
                "Scope": "Deploy evolved deterministic Python solvers as sub-second Cloud Run services behind Aviio; display Top-3 Pareto re-plans & ranked slot alternatives beside human coordinators.",
                "Governance": "L1 Advisory + 100% 8-Gate Safety Verifier",
            },
            {
                "Phase": "Days 61–90 (L2 Human-Approved Release & Scale)",
                "Scope": "Enable 1-click L2 Duty Manager release with instant L1 kill-switch; replicate via declarative JSON config packs across remaining AAHL airports.",
                "Governance": "L2 Human Sign-Off + Immutable Audit Trail",
            },
        ]
    )
    st.dataframe(roadmap_df, use_container_width=True, hide_index=True)


@st.cache_data(show_spinner=False)
def _cached_pure_llm_cmp(experiment_key: str) -> Dict[str, Any]:
    return demo_service.load_pure_llm_comparison(experiment_key)


def _render_pure_llm_vs_ae_tab() -> None:
    st.subheader("Pure LLM vs. Google Cloud AlphaEvolve (Mode B One-Shot Code & Runtime Reality)")

    # Explicit executive contrast banner requested for leadership walkthroughs
    col_llm, col_ae = st.columns(2)
    with col_llm:
        st.error(
            "**Pure LLM (Direct Schedule Prompting & Unguided One-Shot)**\n\n"
            "- **Hard Safety:** Pure LLM typically breaks **1–6+ hard ramp/MARS/buffer rules** on multi-constraint disruptions.\n"
            "- **Latency:** Takes **5–25 seconds** per schedule prompt.\n"
            "- **Reliability:** **Non-deterministic** across repeated runs; one-shot code without a verifier loop frequently fails AST/schema/edge-case gates.\n"
            "- **Privacy & Cost:** Direct prompting requires **sending live flight schedules to an LLM on every event** with recurring per-call token cost."
        )
    with col_ae:
        st.success(
            "**Google Cloud AlphaEvolve (Verifier-Guided Evolved Python)**\n\n"
            "- **Hard Safety:** Delivers **0 hard violations (8/8 PASS)** audited across all 20 scenarios (14 train + 5 unseen held-out + 1 hero).\n"
            "- **Latency:** Executes locally in **`< 15 ms`** (~1,000× faster than direct LLM prompting).\n"
            "- **Reliability:** **100% bit-for-bit deterministic**, diff-auditable Python discovered via iterative 3-tier verifier feedback.\n"
            "- **Privacy & Cost:** **0 runtime LLM tokens** and **0 raw operational data egress**."
        )

    exp_map = {
        "Experiment #2 — Close-Behind Stand & Gate Optimizer": "stand_gate_optimizer",
        "Experiment #1 — Wave-1 Slot Feasibility Optimizer": "slot_optimizer",
    }
    choice = st.radio("Select Benchmark Experiment (Mode B Comparison)", list(exp_map.keys()), horizontal=True)
    exp_key = exp_map[choice]
    cmp_data = _cached_pure_llm_cmp(exp_key)

    st.markdown(_provenance_pill(cmp_data["provenance"]), unsafe_allow_html=True)

    # Runtime & Architecture Reality Matrix
    st.markdown("### Side-by-Side Operational Comparison")
    st.dataframe(pd.DataFrame(cmp_data["runtime_reality_matrix"]), use_container_width=True, hide_index=True)

    # Mode B: Gen-0 vs One-Shot Pure LLM Code vs AlphaEvolve across Train / Heldout / Hero
    st.markdown("### Mode B Benchmark: Gen-0 Seed vs. One-Shot Pure LLM Code vs. AlphaEvolve")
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
    fig_cmp.update_layout(height=360, margin=dict(l=20, r=20, t=45, b=30), legend=dict(orientation="h", y=1.08))
    st.plotly_chart(fig_cmp, use_container_width=True)

    # Mode B Live Audit Details or Copy-Paste Run Command
    if os_data is None:
        st.info(
            "No live Mode B One-Shot Pure LLM artifact captured yet in `artifacts/pure_llm_baseline/`. "
            "Run this single command on your authenticated Cloudtop (`sd-proj-382223`) and click **Reload Evolved Artifacts**:"
        )
        st.code(
            "python3 scripts/run_pure_llm_baseline.py --experiment both --include-direct-hero",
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

    # Direct Hero Schedule Probe Audit (Mode A live evidence when present)
    direct_hero = cmp_data["direct_llm_hero"]
    if direct_hero is not None:
        val = direct_hero["validation"]
        st.markdown(
            f"#### Live Direct LLM-in-the-Loop Audit on `STAND_HERO_01` (`{direct_hero['model']}`)"
        )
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

    # Live Verifier Catch Proof from AlphaEvolve Lineage (when available)
    if cmp_data["evolution_candidates_total"] > 0:
        st.caption(
            f"Live AlphaEvolve Verifier Telemetry: Out of `{cmp_data['evolution_candidates_total']}` candidate mutations "
            f"evaluated locally, `{cmp_data['evolution_candidates_rejected_by_verifier']}` violated Tier-1/Tier-2 AST, "
            "latency, or hard operational gates and were automatically caught & fed back to guide evolution — "
            "demonstrating why a single unguided LLM shot is insufficient for safety-critical airport operations."
        )


def main() -> None:
    _render_sidebar()
    st.markdown(
        """
        <div class="hero-banner">
          <h2>✈️ Adani Airports (AAHL) — AlphaEvolve Dual Airside Optimizer</h2>
          <p>
            Two coupled evolutionary optimizers discovered offline via <b>Google Cloud AlphaEvolve</b> and executed online as
            <b>sub-second, 100% hard-safety-verified deterministic Python</b> — zero runtime LLM tokens, zero raw data egress.
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "1. Wave-1 Slot Feasibility (Score)",
            "2. Stand & Gate Gantt Console (Aviio)",
            "3. Pure LLM vs. AlphaEvolve",
            "4. AlphaEvolve Discovery Studio",
            "5. NMIA ↔ CSMIA Portability & 90-Day Plan",
        ]
    )
    with tab1:
        _render_slot_tab()
    with tab2:
        _render_stand_tab()
    with tab3:
        _render_pure_llm_vs_ae_tab()
    with tab4:
        _render_discovery_tab()
    with tab5:
        _render_portability_tab()


if __name__ == "__main__":
    main()
