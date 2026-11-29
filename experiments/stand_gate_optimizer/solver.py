"""Close-Behind Unified Stand & Gate Allocation Optimizer (Gen-0 Seed Program).

Immutable helper functions outside the evolve block expose exact incremental
feasibility checks and board-linked KPI scoring. AlphaEvolve mutates ONLY the
algorithm inside the evolve block.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from domain.schemas import (
    AirportConfig,
    FlightTurnaround,
    ICAO_RANK,
    StandAssignment,
    StandPlan,
    StandScenario,
    StandSpec,
    format_hhmm,
    icao_fits,
    is_heavy,
    sector_compatible,
)

OccTuple = Tuple[int, int, str, str, str]  # (start_min, end_min, flight_id, icao_code, sector)
POLICY_KEYS: Tuple[str, str, str] = ("max_contact", "min_disruption", "weather_resilience")


def extract_stand_rules(config: AirportConfig) -> Dict[str, Any]:
    """Return exact turnaround, swing, MARS, tow, and terminal walk/bus rules."""
    r = config.turnaround_rules
    t = config.terminal
    return {
        "stand_buffer_standard_min": r.stand_buffer_standard_min,
        "stand_buffer_widebody_min": r.stand_buffer_widebody_min,
        "swing_sector_changeover_min": r.swing_sector_changeover_min,
        "mars_lock_buffer_min": r.mars_lock_buffer_min,
        "tow_duration_min": r.tow_duration_min,
        "remote_bus_transfer_penalty_min": t.remote_bus_transfer_penalty_min,
        "same_pier_walk_min": t.same_pier_walk_min,
        "adjacent_pier_walk_min": t.adjacent_pier_walk_min,
        "cross_terminal_walk_min": t.cross_terminal_walk_min,
    }


def _intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def is_leg_feasible(
    config: AirportConfig,
    scenario: StandScenario,
    stand_id: str,
    start_min: int,
    end_min: int,
    icao_code: str,
    sector: str,
    stand_occs: Dict[str, List[OccTuple]],
) -> bool:
    """Fast exact feasibility check matching hard ramp safety Gates 3, 4, 5, 6, 7."""
    stand = config.stand_map.get(stand_id)
    if stand is None:
        return False
    if not icao_fits(icao_code, stand.max_icao_code):
        return False
    if not sector_compatible(sector, stand.sector):
        return False

    # Gate 3: Blocked / AOG intervals
    for blk_s, blk_e in scenario.blocked_stands.get(stand_id, ()):
        if _intervals_overlap(start_min, end_min, blk_s, blk_e):
            return False

    rules = config.turnaround_rules
    # Gate 6: Same-stand overlap + standard/widebody/swing changeover buffers
    for o_s, o_e, _, o_icao, o_sec in stand_occs.get(stand_id, ()):
        req_buf = (
            rules.stand_buffer_widebody_min
            if (is_heavy(icao_code) or is_heavy(o_icao))
            else rules.stand_buffer_standard_min
        )
        if stand.sector == "SWING" and o_sec != sector:
            req_buf = max(req_buf, rules.swing_sector_changeover_min)
        if not (end_min + req_buf <= o_s or o_e + req_buf <= start_min):
            return False

    # Gate 7: MARS adjacency lock conflicts
    mars_buf = rules.mars_lock_buffer_min
    for conflict_id in stand.mars_conflicts_with:
        for o_s, o_e, _, _, _ in stand_occs.get(conflict_id, ()):
            if _intervals_overlap(start_min, end_min + mars_buf, o_s, o_e + mars_buf):
                return False

    return True


def compute_plan_kpis(
    config: AirportConfig,
    scenario: StandScenario,
    plan: StandPlan,
) -> Dict[str, float]:
    """Compute the 4 board-linked KPIs (0-100) and balanced quality score for a valid StandPlan."""
    stand_map = config.stand_map
    asgn_map = plan.assignment_map
    rules = config.turnaround_rules

    total_pax = 0.0
    contact_pax = 0.0
    pier_aff_pax = 0.0
    contact_flights = 0
    remote_flights = 0
    tow_count = 0

    unlocked_weight = 0.0
    swapped_weight = 0.0
    swap_count = 0
    late_swap_count = 0

    vip_total = 0
    vip_credit = 0.0

    stand_occs: Dict[str, List[OccTuple]] = defaultdict(list)
    arr_stand_by_flight: Dict[str, str] = {}
    dep_stand_by_flight: Dict[str, str] = {}

    for f in scenario.flights:
        asgn = asgn_map[f.flight_id]
        st1 = stand_map[asgn.stand_id]
        pax = float(f.pax_arr + f.pax_dep)
        total_pax += pax

        if asgn.requires_tow and asgn.tow_to_stand_id and asgn.tow_start_min is not None:
            tow_count += 1
            st2 = stand_map[asgn.tow_to_stand_id]
            arr_stand_by_flight[f.flight_id] = st1.stand_id
            dep_stand_by_flight[f.flight_id] = st2.stand_id
            c_frac = (0.5 if st1.is_contact else 0.0) + (0.5 if st2.is_contact else 0.0)
            contact_pax += pax * c_frac
            if c_frac >= 0.5:
                contact_flights += 1
            else:
                remote_flights += 1
            prefs = config.airline_pier_preferences.get(f.airline, ())
            p_match = (0.5 if st1.pier in prefs else 0.0) + (0.5 if st2.pier in prefs else 0.0)
            pier_aff_pax += pax * p_match
            t_start = int(asgn.tow_start_min)
            stand_occs[st1.stand_id].append((f.eibt_min, t_start, f.flight_id, f.icao_code, f.sector))
            stand_occs[st2.stand_id].append(
                (t_start + rules.tow_duration_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
            )
            vip_ref = st1 if st1.is_contact else st2
        else:
            arr_stand_by_flight[f.flight_id] = st1.stand_id
            dep_stand_by_flight[f.flight_id] = st1.stand_id
            if st1.is_contact:
                contact_pax += pax
                contact_flights += 1
            else:
                remote_flights += 1
            prefs = config.airline_pier_preferences.get(f.airline, ())
            if st1.pier in prefs:
                pier_aff_pax += pax
            stand_occs[st1.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
            vip_ref = st1

        # Stability / minimized late swaps (unlocked flights only)
        if not f.is_locked:
            is_late_window = f.eibt_min <= scenario.trigger_time_min + 45
            w = 2.0 if is_late_window else 1.0
            unlocked_weight += w
            if asgn.stand_id != f.baseline_stand_id or asgn.requires_tow:
                swapped_weight += w
                swap_count += 1
                if is_late_window:
                    late_swap_count += 1

        if f.is_vip:
            vip_total += 1
            if vip_ref.is_contact and vip_ref.vip_capable:
                vip_credit += 1.0
            elif vip_ref.is_contact:
                vip_credit += 0.5

    # KPI 1: Contact-Stand Share + Airline Pier Affinity
    contact_ratio = contact_pax / max(1.0, total_pax)
    pier_ratio = pier_aff_pax / max(1.0, total_pax)
    contact_stand_share_pct = 100.0 * (0.85 * contact_ratio + 0.15 * pier_ratio)

    # KPI 2: Stability (Minimized Late Gate Swaps)
    stability_score = 100.0 * (1.0 - swapped_weight / max(1.0, unlocked_weight))

    # KPI 3: Tow Efficiency (45%) + Turnaround/MARS Buffer Resilience (55%)
    n_flts = max(1.0, float(len(scenario.flights)))
    tow_eff = max(0.0, 1.0 - tow_count / max(1.0, 0.25 * n_flts))
    slack_samples: List[float] = []
    for stand_id, occs in stand_occs.items():
        stand = stand_map[stand_id]
        occs.sort(key=lambda o: (o[0], o[1], o[2]))
        for idx in range(1, len(occs)):
            p_s, p_e, _, p_icao, p_sec = occs[idx - 1]
            c_s, _, _, c_icao, c_sec = occs[idx]
            req_buf = (
                rules.stand_buffer_widebody_min
                if (is_heavy(p_icao) or is_heavy(c_icao))
                else rules.stand_buffer_standard_min
            )
            if stand.sector == "SWING" and p_sec != c_sec:
                req_buf = max(req_buf, rules.swing_sector_changeover_min)
            excess = max(0.0, float(c_s - p_e - req_buf))
            slack_samples.append(min(30.0, excess))
    # Also sample closest MARS cross-stand gaps
    mars_buf = rules.mars_lock_buffer_min
    checked_mars: set[Tuple[str, str]] = set()
    for stand_id, occs in stand_occs.items():
        for cid in stand_map[stand_id].mars_conflicts_with:
            pair = (min(stand_id, cid), max(stand_id, cid))
            if pair in checked_mars or cid not in stand_occs:
                continue
            checked_mars.add(pair)
            for a_s, a_e, _, _, _ in occs:
                for b_s, b_e, _, _, _ in stand_occs[cid]:
                    gap = (b_s - a_e - mars_buf) if b_s >= a_e else (a_s - b_e - mars_buf)
                    if 0 <= gap <= 60:
                        slack_samples.append(min(30.0, float(gap)))

    mean_slack_min = (sum(slack_samples) / len(slack_samples)) if slack_samples else 30.0
    buffer_ratio = min(1.0, mean_slack_min / 30.0)
    tow_and_buffer_score = 100.0 * (0.45 * tow_eff + 0.55 * buffer_ratio)

    # KPI 4: Short-Connect Transfer Feasibility (65%) + VIP Stand Compliance (35%)
    flight_map = scenario.flight_map
    conn_pax_total = 0.0
    conn_pax_score = 0.0
    missed_connects = 0
    for f in scenario.flights:
        for link in f.short_connects:
            tgt = flight_map.get(link.target_flight_id)
            if tgt is None:
                continue
            xfr = config.transfer_time_min(arr_stand_by_flight[f.flight_id], dep_stand_by_flight[tgt.flight_id])
            avail = tgt.eobt_min - f.eibt_min - 15  # 15m boarding cutoff
            slack = avail - xfr
            conn_pax_total += float(link.pax_count)
            if xfr <= link.min_connect_min and slack >= 10:
                qual = 1.0
            elif slack >= 0:
                over = max(0, xfr - link.min_connect_min)
                qual = max(0.25, 1.0 - over / 25.0) * min(1.0, (slack + 5.0) / 15.0)
            else:
                qual = 0.0
                missed_connects += 1
            conn_pax_score += float(link.pax_count) * qual

    conn_ratio = (conn_pax_score / conn_pax_total) if conn_pax_total > 0 else 1.0
    vip_ratio = (vip_credit / float(vip_total)) if vip_total > 0 else 1.0
    connect_and_vip_score = 100.0 * (0.65 * conn_ratio + 0.35 * vip_ratio)

    balanced_score = (
        0.30 * contact_stand_share_pct
        + 0.25 * stability_score
        + 0.25 * tow_and_buffer_score
        + 0.20 * connect_and_vip_score
    )
    return {
        "balanced_score": balanced_score,
        "contact_stand_share_pct": contact_stand_share_pct,
        "stability_score": stability_score,
        "tow_and_buffer_score": tow_and_buffer_score,
        "connect_and_vip_score": connect_and_vip_score,
        "contact_flights": float(contact_flights),
        "remote_flights": float(remote_flights),
        "swap_count": float(swap_count),
        "late_swap_count": float(late_swap_count),
        "tow_count": float(tow_count),
        "mean_slack_min": mean_slack_min,
        "missed_connects": float(missed_connects),
    }


def compute_pareto_diversity(
    plans: Dict[str, StandPlan],
    kpis_by_policy: Dict[str, Dict[str, float]],
) -> float:
    """Compute genuine non-dominated Pareto diversity score in [0.0, 100.0] across 3 policies."""
    maps = {k: plans[k].assignment_map for k in POLICY_KEYS}
    fids = list(maps[POLICY_KEYS[0]].keys())
    n = max(1, len(fids))

    pair_diffs: List[float] = []
    pairs = (
        ("max_contact", "min_disruption"),
        ("max_contact", "weather_resilience"),
        ("min_disruption", "weather_resilience"),
    )
    for k1, k2 in pairs:
        diff = sum(
            1
            for fid in fids
            if maps[k1][fid].stand_id != maps[k2][fid].stand_id
            or maps[k1][fid].requires_tow != maps[k2][fid].requires_tow
        )
        pair_diffs.append(diff / float(n))
    mean_diff_rate = sum(pair_diffs) / len(pair_diffs)
    diff_part = min(1.0, mean_diff_rate / 0.15)

    # Reward true specialization margins (each policy leading on its target axis)
    kc = kpis_by_policy["max_contact"]
    kd = kpis_by_policy["min_disruption"]
    kw = kpis_by_policy["weather_resilience"]

    c_lead = max(0.0, kc["contact_stand_share_pct"] - min(kd["contact_stand_share_pct"], kw["contact_stand_share_pct"]))
    d_lead = max(0.0, kd["stability_score"] - min(kc["stability_score"], kw["stability_score"]))
    w_lead = max(0.0, kw["tow_and_buffer_score"] - min(kc["tow_and_buffer_score"], kd["tow_and_buffer_score"]))

    spread_part = (min(1.0, c_lead / 4.0) + min(1.0, d_lead / 4.0) + min(1.0, w_lead / 4.0)) / 3.0
    return 100.0 * (0.45 * diff_part + 0.55 * spread_part)


# EVOLVE-BLOCK-START
def solve_stand_scenario(config: AirportConfig, scenario: StandScenario) -> Dict[str, StandPlan]:
    """Gen-0 Baseline: Simple greedy clearance without baseline stability, piers, connects, or Pareto diversity."""
    stand_map = config.stand_map
    unlocked = sorted(
        (f for f in scenario.flights if not f.is_locked),
        key=lambda f: (-ICAO_RANK[f.icao_code], 0 if f.sector == "INT" else 1, f.eibt_min, f.flight_id),
    )

    def _greedy_pass(remote_first: bool) -> Optional[Tuple[StandAssignment, ...]]:
        stand_occs: Dict[str, List[OccTuple]] = defaultdict(list)
        assigned: Dict[str, StandAssignment] = {}
        for f in scenario.flights:
            if f.is_locked:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=f.baseline_stand_id,
                    gate_id=f.baseline_gate_id,
                    reason="Locked on-blocks flight preserved on baseline stand.",
                )
                stand_occs[f.baseline_stand_id].append(
                    (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
                )

        for f in unlocked:
            candidates = sorted(
                config.stands,
                key=lambda s: (
                    (1 if s.is_contact else 0) if remote_first else (0 if s.is_contact else 1),
                    0 if s.sector == f.sector else 1,
                    ICAO_RANK[s.max_icao_code],
                    0 if (is_heavy(f.icao_code) and s.mars_role == "WIDEBODY") else (1 if not is_heavy(f.icao_code) and s.mars_role != "WIDEBODY" else 2),
                    len(stand_occs.get(s.stand_id, ())),
                    s.stand_id,
                ),
            )
            chosen_stand: Optional[StandSpec] = None
            for st in candidates:
                if is_leg_feasible(
                    config,
                    scenario,
                    st.stand_id,
                    f.eibt_min,
                    f.eobt_min,
                    f.icao_code,
                    f.sector,
                    stand_occs,
                ):
                    chosen_stand = st
                    break
            if chosen_stand is None:
                return None
            assigned[f.flight_id] = StandAssignment(
                flight_id=f.flight_id,
                stand_id=chosen_stand.stand_id,
                gate_id=chosen_stand.gate_id,
                reason=f"Gen-0 naive greedy placement on {chosen_stand.stand_id}.",
            )
            stand_occs[chosen_stand.stand_id].append(
                (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
            )
        return tuple(assigned[f.flight_id] for f in scenario.flights)

    ordered_assignments = _greedy_pass(remote_first=True)
    if ordered_assignments is None:
        ordered_assignments = _greedy_pass(remote_first=False)
    if ordered_assignments is None:
        ordered_assignments = tuple(
            StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id) for f in scenario.flights
        )

    return {
        "max_contact": StandPlan(
            scenario_id=scenario.scenario_id,
            policy_name="gen0_max_contact",
            assignments=ordered_assignments,
        ),
        "min_disruption": StandPlan(
            scenario_id=scenario.scenario_id,
            policy_name="gen0_min_disruption",
            assignments=ordered_assignments,
        ),
        "weather_resilience": StandPlan(
            scenario_id=scenario.scenario_id,
            policy_name="gen0_weather_resilience",
            assignments=ordered_assignments,
        ),
    }
# EVOLVE-BLOCK-END
