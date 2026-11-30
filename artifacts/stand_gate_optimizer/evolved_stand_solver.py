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
    """Multi-Objective Deterministic Stand Allocator with MWIS Baseline Lattice and Pareto Diversity."""
    stand_map = config.stand_map
    rules = config.turnaround_rules
    all_stands = list(config.stands)
    unlocked_flights = [f for f in scenario.flights if not f.is_locked]
    pax_by_fid = {f.flight_id: f.pax_arr + f.pax_dep for f in scenario.flights}
    max_pax = max(pax_by_fid.values()) if pax_by_fid else 1.0
    trigger_time = scenario.trigger_time_min

    def _calc_slack_info(
        stand: StandSpec,
        f: FlightTurnaround,
        stand_occs: Dict[str, List[OccTuple]],
    ) -> Tuple[float, int]:
        """Compute minimum excess turnaround/MARS slack and count of sub-30m slack samples."""
        min_slack = 30.0
        bad_count = 0
        occs = stand_occs.get(stand.stand_id, ())
        for o_s, o_e, _, o_icao, o_sec in occs:
            if f.eibt_min >= o_e:
                req_buf = (
                    rules.stand_buffer_widebody_min
                    if (is_heavy(f.icao_code) or is_heavy(o_icao))
                    else rules.stand_buffer_standard_min
                )
                if stand.sector == "SWING" and o_sec != f.sector:
                    req_buf = max(req_buf, rules.swing_sector_changeover_min)
                excess = f.eibt_min - o_e - req_buf
                if excess < 30.0:
                    min_slack = min(min_slack, float(excess))
                    bad_count += 1
            elif o_s >= f.eobt_min:
                req_buf = (
                    rules.stand_buffer_widebody_min
                    if (is_heavy(f.icao_code) or is_heavy(o_icao))
                    else rules.stand_buffer_standard_min
                )
                if stand.sector == "SWING" and o_sec != f.sector:
                    req_buf = max(req_buf, rules.swing_sector_changeover_min)
                excess = o_s - f.eobt_min - req_buf
                if excess < 30.0:
                    min_slack = min(min_slack, float(excess))
                    bad_count += 1

        mars_buf = rules.mars_lock_buffer_min
        for cid in stand.mars_conflicts_with:
            for b_s, b_e, _, _, _ in stand_occs.get(cid, ()):
                gap = (b_s - f.eobt_min - mars_buf) if b_s >= f.eobt_min else (f.eibt_min - b_e - mars_buf)
                if 0 <= gap < 30.0:
                    min_slack = min(min_slack, float(gap))
                    bad_count += 1

        return min_slack, bad_count

    def _try_eject_and_place(
        f: FlightTurnaround,
        stand_occs: Dict[str, List[OccTuple]],
        assigned: Dict[str, StandAssignment],
        candidate_stands: Sequence[StandSpec],
    ) -> bool:
        """1-ejection chain repair: displace an unlocked flight if it can find another feasible stand."""
        for st in candidate_stands:
            if not icao_fits(f.icao_code, st.max_icao_code):
                continue
            if not sector_compatible(f.sector, st.sector):
                continue
            has_aog = any(
                _intervals_overlap(f.eibt_min, f.eobt_min, bs, be)
                for bs, be in scenario.blocked_stands.get(st.stand_id, ())
            )
            if has_aog:
                continue
            conflicts: List[str] = []
            for o_s, o_e, o_fid, o_icao, o_sec in stand_occs.get(st.stand_id, ()):
                req_buf = (
                    rules.stand_buffer_widebody_min
                    if (is_heavy(f.icao_code) or is_heavy(o_icao))
                    else rules.stand_buffer_standard_min
                )
                if st.sector == "SWING" and o_sec != f.sector:
                    req_buf = max(req_buf, rules.swing_sector_changeover_min)
                if not (f.eobt_min + req_buf <= o_s or o_e + req_buf <= f.eibt_min):
                    conflicts.append(o_fid)

            if len(conflicts) == 1:
                other_fid = conflicts[0]
                other_f = scenario.flight_map[other_fid]
                if other_f.is_locked:
                    continue
                old_occs = list(stand_occs[st.stand_id])
                stand_occs[st.stand_id] = [o for o in old_occs if o[2] != other_fid]
                if is_leg_feasible(
                    config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                ):
                    temp_f_occ = (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
                    stand_occs[st.stand_id].append(temp_f_occ)
                    alt_found = False
                    for alt_st in candidate_stands:
                        if alt_st.stand_id == st.stand_id:
                            continue
                        if is_leg_feasible(
                            config,
                            scenario,
                            alt_st.stand_id,
                            other_f.eibt_min,
                            other_f.eobt_min,
                            other_f.icao_code,
                            other_f.sector,
                            stand_occs,
                        ):
                            assigned[f.flight_id] = StandAssignment(
                                flight_id=f.flight_id,
                                stand_id=st.stand_id,
                                gate_id=st.gate_id,
                                reason="Ejection repair placement.",
                            )
                            stand_occs[alt_st.stand_id].append(
                                (other_f.eibt_min, other_f.eobt_min, other_f.flight_id, other_f.icao_code, other_f.sector)
                            )
                            assigned[other_f.flight_id] = StandAssignment(
                                flight_id=other_f.flight_id,
                                stand_id=alt_st.stand_id,
                                gate_id=alt_st.gate_id,
                                reason="Ejection repair relocation.",
                            )
                            alt_found = True
                            return True
                    if not alt_found:
                        stand_occs[st.stand_id].remove(temp_f_occ)
                stand_occs[st.stand_id] = old_occs
        return False

    def _fallback_greedy(remote_first: bool) -> Tuple[StandAssignment, ...]:
        stand_occs: Dict[str, List[OccTuple]] = defaultdict(list)
        assigned: Dict[str, StandAssignment] = {}
        for f in scenario.flights:
            if f.is_locked:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=f.baseline_stand_id,
                    gate_id=f.baseline_gate_id,
                    reason="Locked on-blocks flight preserved.",
                )
                stand_occs[f.baseline_stand_id].append(
                    (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
                )

        unlocked_sorted = sorted(
            unlocked_flights,
            key=lambda f: (-ICAO_RANK[f.icao_code], 0 if f.sector == "INT" else 1, f.eibt_min, f.flight_id),
        )
        for f in unlocked_sorted:
            candidates = sorted(
                all_stands,
                key=lambda s: (
                    (1 if s.is_contact else 0) if remote_first else (0 if s.is_contact else 1),
                    0 if s.sector == f.sector else 1,
                    ICAO_RANK[s.max_icao_code],
                    len(stand_occs.get(s.stand_id, ())),
                    s.stand_id,
                ),
            )
            chosen: Optional[StandSpec] = None
            for st in candidates:
                if is_leg_feasible(
                    config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                ):
                    chosen = st
                    break
            if chosen is None:
                for alt in all_stands:
                    if is_leg_feasible(
                        config, scenario, alt.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                    ):
                        chosen = alt
                        break
            if chosen is None:
                chosen = stand_map.get(f.baseline_stand_id) or all_stands[0]
            assigned[f.flight_id] = StandAssignment(
                flight_id=f.flight_id,
                stand_id=chosen.stand_id,
                gate_id=chosen.gate_id,
                reason="Fallback greedy placement.",
            )
            stand_occs[chosen.stand_id].append(
                (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
            )
        return tuple(assigned[f.flight_id] for f in scenario.flights)

    # -------------------------------------------------------------------------
    # Policy 1: min_disruption (Exact MWIS Baseline Conflict Lattice)
    # -------------------------------------------------------------------------
    def _build_min_disruption_plan() -> Tuple[StandAssignment, ...]:
        stand_occs: Dict[str, List[OccTuple]] = defaultdict(list)
        assigned: Dict[str, StandAssignment] = {}

        # 1. Place locked flights
        for f in scenario.flights:
            if f.is_locked:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=f.baseline_stand_id,
                    gate_id=f.baseline_gate_id,
                    reason="Locked on-blocks flight preserved.",
                )
                stand_occs[f.baseline_stand_id].append(
                    (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
                )

        # 2. Filter baseline candidates that are individually feasible
        baseline_candidates: List[FlightTurnaround] = []
        for f in unlocked_flights:
            base_id = f.baseline_stand_id
            if is_leg_feasible(
                config, scenario, base_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
            ):
                baseline_candidates.append(f)

        # 3. Construct exact mutual conflict graph among baseline candidates
        cand_map = {f.flight_id: f for f in baseline_candidates}
        fids = [f.flight_id for f in baseline_candidates]
        n_cands = len(fids)
        adj: Dict[str, set[str]] = {fid: set() for fid in fids}
        weights: Dict[str, float] = {}

        mars_buf = rules.mars_lock_buffer_min

        for f in baseline_candidates:
            w = 2.0 if f.eibt_min <= trigger_time + 45 else 1.0
            w += 1e-3 + 1e-6 * float(f.pax_arr + f.pax_dep)
            weights[f.flight_id] = w

        for i in range(n_cands):
            fid_u = fids[i]
            u = cand_map[fid_u]
            base_u = u.baseline_stand_id
            st_u = stand_map[base_u]
            for j in range(i + 1, n_cands):
                fid_v = fids[j]
                v = cand_map[fid_v]
                base_v = v.baseline_stand_id

                conflict = False
                if base_u == base_v:
                    req_buf = (
                        rules.stand_buffer_widebody_min
                        if (is_heavy(u.icao_code) or is_heavy(v.icao_code))
                        else rules.stand_buffer_standard_min
                    )
                    if st_u.sector == "SWING" and u.sector != v.sector:
                        req_buf = max(req_buf, rules.swing_sector_changeover_min)
                    if not (u.eobt_min + req_buf <= v.eibt_min or v.eobt_min + req_buf <= u.eibt_min):
                        conflict = True
                elif base_v in st_u.mars_conflicts_with:
                    if _intervals_overlap(u.eibt_min, u.eobt_min + mars_buf, v.eibt_min, v.eobt_min + mars_buf):
                        conflict = True

                if conflict:
                    adj[fid_u].add(fid_v)
                    adj[fid_v].add(fid_u)

        # 4. Decompose into connected components and solve MWIS
        visited: set[str] = set()
        kept_baseline_fids: set[str] = set()

        for fid in fids:
            if fid in visited:
                continue
            component: List[str] = []
            queue = [fid]
            visited.add(fid)
            for cur in queue:
                component.append(cur)
                for nxt in adj[cur]:
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)

            if len(component) == 1:
                kept_baseline_fids.add(component[0])
            elif len(component) <= 12:
                comp_sorted = sorted(component, key=lambda x: -weights[x])
                best_w = -1.0
                best_sub: List[str] = []

                def bnb(idx: int, cur_sub: List[str], cur_w: float, forb: set[str]) -> None:
                    nonlocal best_w, best_sub
                    ub = cur_w + sum(weights[comp_sorted[k]] for k in range(idx, len(comp_sorted)) if comp_sorted[k] not in forb)
                    if ub <= best_w:
                        return
                    if idx == len(comp_sorted):
                        if cur_w > best_w:
                            best_w = cur_w
                            best_sub = list(cur_sub)
                        return
                    node = comp_sorted[idx]
                    if node not in forb:
                        bnb(idx + 1, cur_sub + [node], cur_w + weights[node], forb | adj[node])
                    bnb(idx + 1, cur_sub, cur_w, forb)

                bnb(0, [], 0.0, set())
                kept_baseline_fids.update(best_sub)
            else:
                comp_nodes = set(component)
                while comp_nodes:
                    best_node = max(
                        comp_nodes,
                        key=lambda x: weights[x] / (1.0 + len(adj[x] & comp_nodes)),
                    )
                    kept_baseline_fids.add(best_node)
                    comp_nodes.remove(best_node)
                    comp_nodes -= adj[best_node]

        # Assign all selected optimal baseline flights
        for fid in kept_baseline_fids:
            f = cand_map[fid]
            st = stand_map[f.baseline_stand_id]
            assigned[f.flight_id] = StandAssignment(
                flight_id=f.flight_id,
                stand_id=st.stand_id,
                gate_id=st.gate_id,
                reason="Optimal baseline assignment.",
            )
            stand_occs[st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))

        # 5. Displaced flights: assign to minimize further disruption and maximize secondary KPIs
        displaced_flights = [f for f in unlocked_flights if f.flight_id not in assigned]
        displaced_sorted = sorted(
            displaced_flights,
            key=lambda f: (
                0 if f.eibt_min <= trigger_time + 45 else 1,
                0 if is_heavy(f.icao_code) else 1,
                0 if f.sector == "INT" else 1,
                -pax_by_fid[f.flight_id],
                f.eibt_min,
                f.flight_id,
            ),
        )

        for f in displaced_sorted:
            base_spec = stand_map.get(f.baseline_stand_id)
            prefs = config.airline_pier_preferences.get(f.airline, ())
            f_pax = pax_by_fid[f.flight_id]

            def _disrupt_score(st: StandSpec) -> Tuple[float, int, str]:
                s = 0.0
                if base_spec and st.pier == base_spec.pier:
                    s += 35.0
                if base_spec and st.is_contact == base_spec.is_contact:
                    s += 25.0
                if st.pier in prefs:
                    s += 20.0
                if st.is_contact:
                    s += 15.0 * (f_pax / max_pax) + 10.0
                if f.is_vip:
                    if st.is_contact and st.vip_capable:
                        s += 25.0
                    elif st.is_contact:
                        s += 12.0
                if st.sector == f.sector:
                    s += 8.0
                s -= 4.0 * (ICAO_RANK[st.max_icao_code] - ICAO_RANK[f.icao_code])
                s -= 1.5 * len(stand_occs.get(st.stand_id, ()))
                return (-s, len(stand_occs.get(st.stand_id, ())), st.stand_id)

            sorted_candidates = sorted(all_stands, key=_disrupt_score)
            chosen: Optional[StandSpec] = None
            for st in sorted_candidates:
                if is_leg_feasible(
                    config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                ):
                    chosen = st
                    break

            if chosen is not None:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=chosen.stand_id,
                    gate_id=chosen.gate_id,
                    reason=f"Repaired to {chosen.stand_id}.",
                )
                stand_occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
            else:
                _try_eject_and_place(f, stand_occs, assigned, sorted_candidates)

        # 6. Polish: check if any displaced flight can now return to baseline
        for f in displaced_flights:
            if f.flight_id not in assigned:
                continue
            cur_asgn = assigned[f.flight_id]
            if cur_asgn.stand_id == f.baseline_stand_id:
                continue
            base_id = f.baseline_stand_id
            stand_occs[cur_asgn.stand_id] = [o for o in stand_occs[cur_asgn.stand_id] if o[2] != f.flight_id]
            if is_leg_feasible(config, scenario, base_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs):
                st = stand_map[base_id]
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=st.stand_id,
                    gate_id=st.gate_id,
                    reason="Displaced flight returned to baseline stand.",
                )
                stand_occs[base_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
            else:
                stand_occs[cur_asgn.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))

        if len(assigned) < len(scenario.flights):
            return _fallback_greedy(remote_first=False)
        return tuple(assigned[f.flight_id] for f in scenario.flights)

    # -------------------------------------------------------------------------
    # Policy 2: max_contact (Contact Packing, Best-Fit Sizing, Short-Connects)
    # -------------------------------------------------------------------------
    def _build_max_contact_plan() -> Tuple[StandAssignment, ...]:
        stand_occs: Dict[str, List[OccTuple]] = defaultdict(list)
        assigned: Dict[str, StandAssignment] = {}

        # 1. Place locked flights
        for f in scenario.flights:
            if f.is_locked:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=f.baseline_stand_id,
                    gate_id=f.baseline_gate_id,
                    reason="Locked on-blocks flight preserved.",
                )
                stand_occs[f.baseline_stand_id].append(
                    (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
                )

        # 2. Sort order: Widebodies & VIP first to preserve high-capacity contact bays
        unlocked_sorted = sorted(
            unlocked_flights,
            key=lambda f: (
                0 if is_heavy(f.icao_code) else (1 if ICAO_RANK[f.icao_code] >= 4 else 2),
                0 if f.is_vip else 1,
                -pax_by_fid[f.flight_id],
                f.eibt_min,
                f.flight_id,
            ),
        )

        for f in unlocked_sorted:
            pax = float(pax_by_fid[f.flight_id])
            norm_pax = pax / max_pax
            prefs = config.airline_pier_preferences.get(f.airline, ())
            is_late = f.eibt_min <= trigger_time + 45

            def _contact_score(st: StandSpec) -> Tuple[float, int, str]:
                s = 0.0
                if st.is_contact:
                    s += 85000.0 * norm_pax + 12000.0
                    if st.pier in prefs:
                        s += 22000.0 * norm_pax + 3500.0
                else:
                    if st.pier in prefs:
                        s += 2000.0 * norm_pax

                if f.is_vip:
                    if st.is_contact and st.vip_capable:
                        s += 32000.0
                    elif st.is_contact:
                        s += 16000.0

                # Strict Best-Fit ICAO Sizing
                size_diff = ICAO_RANK[st.max_icao_code] - ICAO_RANK[f.icao_code]
                s -= 4500.0 * size_diff

                # MARS Widebody bay preservation
                if not is_heavy(f.icao_code) and st.mars_role == "WIDEBODY" and st.mars_group:
                    s -= 25000.0
                elif is_heavy(f.icao_code) and st.mars_role == "WIDEBODY":
                    s += 10000.0

                # Short-connect affinity with already placed flights
                for link in f.short_connects:
                    tgt_asgn = assigned.get(link.target_flight_id)
                    if tgt_asgn is not None:
                        tgt_f = scenario.flight_map[link.target_flight_id]
                        xfr = config.transfer_time_min(st.stand_id, tgt_asgn.stand_id)
                        avail = tgt_f.eobt_min - f.eibt_min - 15
                        slack = avail - xfr
                        if xfr <= link.min_connect_min and slack >= 10:
                            s += 5000.0 * (link.pax_count / 50.0)
                        elif slack < 0:
                            s -= 8000.0 * (link.pax_count / 50.0)

                for prev_f in scenario.flights:
                    if prev_f.flight_id in assigned:
                        for link in prev_f.short_connects:
                            if link.target_flight_id == f.flight_id:
                                prev_asgn = assigned[prev_f.flight_id]
                                xfr = config.transfer_time_min(prev_asgn.stand_id, st.stand_id)
                                avail = f.eobt_min - prev_f.eibt_min - 15
                                slack = avail - xfr
                                if xfr <= link.min_connect_min and slack >= 10:
                                    s += 5000.0 * (link.pax_count / 50.0)
                                elif slack < 0:
                                    s -= 8000.0 * (link.pax_count / 50.0)

                if st.stand_id == f.baseline_stand_id:
                    s += 1200.0 if is_late else 600.0
                if st.sector == f.sector:
                    s += 400.0

                return (-s, len(stand_occs.get(st.stand_id, ())), st.stand_id)

            sorted_candidates = sorted(all_stands, key=_contact_score)
            chosen: Optional[StandSpec] = None
            for st in sorted_candidates:
                if is_leg_feasible(
                    config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                ):
                    chosen = st
                    break

            if chosen is not None:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=chosen.stand_id,
                    gate_id=chosen.gate_id,
                    reason=f"Contact assignment on {chosen.stand_id}.",
                )
                stand_occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
            else:
                _try_eject_and_place(f, stand_occs, assigned, sorted_candidates)

        # Polish Pass 1: Relocate remote flights to contact stands
        for f in sorted(unlocked_flights, key=lambda x: -pax_by_fid[x.flight_id]):
            if f.flight_id not in assigned:
                continue
            cur_st = stand_map[assigned[f.flight_id].stand_id]
            if cur_st.is_contact:
                continue
            stand_occs[cur_st.stand_id] = [o for o in stand_occs[cur_st.stand_id] if o[2] != f.flight_id]
            contact_candidates = sorted(
                [s for s in all_stands if s.is_contact],
                key=lambda s: (ICAO_RANK[s.max_icao_code] - ICAO_RANK[f.icao_code], s.stand_id),
            )
            for st in contact_candidates:
                if is_leg_feasible(config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs):
                    assigned[f.flight_id] = StandAssignment(
                        flight_id=f.flight_id,
                        stand_id=st.stand_id,
                        gate_id=st.gate_id,
                        reason="Polished to contact stand.",
                    )
                    stand_occs[st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
                    break
            else:
                stand_occs[cur_st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))

        # Polish Pass 2: Mutual-MARS safe pairwise swap between high-pax remote and low-pax contact
        remote_flights = [f for f in unlocked_flights if f.flight_id in assigned and not stand_map[assigned[f.flight_id].stand_id].is_contact]
        remote_flights.sort(key=lambda x: -pax_by_fid[x.flight_id])
        contact_flights = [f for f in unlocked_flights if f.flight_id in assigned and stand_map[assigned[f.flight_id].stand_id].is_contact]
        contact_flights.sort(key=lambda x: pax_by_fid[x.flight_id])

        for f_rem in remote_flights:
            cur_rem_st = stand_map[assigned[f_rem.flight_id].stand_id]
            if cur_rem_st.is_contact:
                continue
            for f_con in contact_flights:
                cur_con_st = stand_map[assigned[f_con.flight_id].stand_id]
                if not cur_con_st.is_contact or pax_by_fid[f_rem.flight_id] <= pax_by_fid[f_con.flight_id] + 25:
                    continue

                stand_occs[cur_rem_st.stand_id] = [o for o in stand_occs[cur_rem_st.stand_id] if o[2] != f_rem.flight_id]
                stand_occs[cur_con_st.stand_id] = [o for o in stand_occs[cur_con_st.stand_id] if o[2] != f_con.flight_id]

                if is_leg_feasible(
                    config, scenario, cur_con_st.stand_id, f_rem.eibt_min, f_rem.eobt_min, f_rem.icao_code, f_rem.sector, stand_occs
                ):
                    temp_rem_occ = (f_rem.eibt_min, f_rem.eobt_min, f_rem.flight_id, f_rem.icao_code, f_rem.sector)
                    stand_occs[cur_con_st.stand_id].append(temp_rem_occ)
                    if is_leg_feasible(
                        config, scenario, cur_rem_st.stand_id, f_con.eibt_min, f_con.eobt_min, f_con.icao_code, f_con.sector, stand_occs
                    ):
                        stand_occs[cur_rem_st.stand_id].append((f_con.eibt_min, f_con.eobt_min, f_con.flight_id, f_con.icao_code, f_con.sector))
                        assigned[f_rem.flight_id] = StandAssignment(
                            flight_id=f_rem.flight_id,
                            stand_id=cur_con_st.stand_id,
                            gate_id=cur_con_st.gate_id,
                            reason="Contact swap upgrade.",
                        )
                        assigned[f_con.flight_id] = StandAssignment(
                            flight_id=f_con.flight_id,
                            stand_id=cur_rem_st.stand_id,
                            gate_id=cur_rem_st.gate_id,
                            reason="Contact swap downgrade.",
                        )
                        break
                    else:
                        stand_occs[cur_con_st.stand_id].remove(temp_rem_occ)
                        stand_occs[cur_rem_st.stand_id].append((f_rem.eibt_min, f_rem.eobt_min, f_rem.flight_id, f_rem.icao_code, f_rem.sector))
                        stand_occs[cur_con_st.stand_id].append((f_con.eibt_min, f_con.eobt_min, f_con.flight_id, f_con.icao_code, f_con.sector))
                else:
                    stand_occs[cur_rem_st.stand_id].append((f_rem.eibt_min, f_rem.eobt_min, f_rem.flight_id, f_rem.icao_code, f_rem.sector))
                    stand_occs[cur_con_st.stand_id].append((f_con.eibt_min, f_con.eobt_min, f_con.flight_id, f_con.icao_code, f_con.sector))

        # Polish Pass 3: VIP optimization onto vip_capable contact stands
        for f in unlocked_flights:
            if not f.is_vip or f.flight_id not in assigned:
                continue
            cur_st = stand_map[assigned[f.flight_id].stand_id]
            if cur_st.is_contact and cur_st.vip_capable:
                continue
            stand_occs[cur_st.stand_id] = [o for o in stand_occs[cur_st.stand_id] if o[2] != f.flight_id]
            for st in all_stands:
                if st.is_contact and st.vip_capable and is_leg_feasible(
                    config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                ):
                    assigned[f.flight_id] = StandAssignment(
                        flight_id=f.flight_id,
                        stand_id=st.stand_id,
                        gate_id=st.gate_id,
                        reason="VIP capable stand polish.",
                    )
                    stand_occs[st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
                    break
            else:
                stand_occs[cur_st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))

        if len(assigned) < len(scenario.flights):
            return _fallback_greedy(remote_first=False)
        return tuple(assigned[f.flight_id] for f in scenario.flights)

    # -------------------------------------------------------------------------
    # Policy 3: weather_resilience (Zero-Tight-Buffer Dispersion & Safe Baselines)
    # -------------------------------------------------------------------------
    def _build_weather_resilience_plan() -> Tuple[StandAssignment, ...]:
        stand_occs: Dict[str, List[OccTuple]] = defaultdict(list)
        assigned: Dict[str, StandAssignment] = {}

        # 1. Place locked flights
        for f in scenario.flights:
            if f.is_locked:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=f.baseline_stand_id,
                    gate_id=f.baseline_gate_id,
                    reason="Locked on-blocks flight preserved.",
                )
                stand_occs[f.baseline_stand_id].append(
                    (f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector)
                )

        unlocked_sorted = sorted(
            unlocked_flights,
            key=lambda f: (-ICAO_RANK[f.icao_code], f.eibt_min, f.flight_id),
        )

        for f in unlocked_sorted:
            prefs = config.airline_pier_preferences.get(f.airline, ())

            def _wx_score(st: StandSpec) -> Tuple[int, float, int, float, str]:
                min_slack, bad_count = _calc_slack_info(st, f, stand_occs)
                bonus = 0.0
                if bad_count == 0:
                    if st.stand_id == f.baseline_stand_id:
                        bonus += 60.0
                    if st.is_contact:
                        bonus += 30.0
                    if st.pier in prefs:
                        bonus += 15.0
                    if f.is_vip and st.is_contact:
                        bonus += 20.0
                else:
                    if st.stand_id == f.baseline_stand_id:
                        bonus += 10.0

                occ_cnt = len(stand_occs.get(st.stand_id, ()))
                return (bad_count, -min_slack, occ_cnt, -bonus, st.stand_id)

            sorted_candidates = sorted(all_stands, key=_wx_score)
            chosen: Optional[StandSpec] = None
            for st in sorted_candidates:
                if is_leg_feasible(
                    config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs
                ):
                    chosen = st
                    break

            if chosen is not None:
                assigned[f.flight_id] = StandAssignment(
                    flight_id=f.flight_id,
                    stand_id=chosen.stand_id,
                    gate_id=chosen.gate_id,
                    reason=f"Weather resilience placement on {chosen.stand_id}.",
                )
                stand_occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
            else:
                _try_eject_and_place(f, stand_occs, assigned, sorted_candidates)

        # Polish Pass 1: Relocate any flight with bad_count > 0 to a stand with bad_count == 0
        for f in unlocked_sorted:
            if f.flight_id not in assigned:
                continue
            cur_st = stand_map[assigned[f.flight_id].stand_id]
            stand_occs[cur_st.stand_id] = [o for o in stand_occs[cur_st.stand_id] if o[2] != f.flight_id]
            cur_slack, cur_bad = _calc_slack_info(cur_st, f, stand_occs)

            if cur_bad > 0:
                best_alt: Optional[StandSpec] = None
                best_alt_bad = cur_bad
                best_alt_slack = cur_slack

                for st in all_stands:
                    if st.stand_id == cur_st.stand_id:
                        continue
                    if is_leg_feasible(config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs):
                        alt_slack, alt_bad = _calc_slack_info(st, f, stand_occs)
                        if alt_bad < best_alt_bad or (alt_bad == best_alt_bad and alt_slack > best_alt_slack):
                            best_alt = st
                            best_alt_bad = alt_bad
                            best_alt_slack = alt_slack
                            if alt_bad == 0:
                                break

                if best_alt is not None:
                    assigned[f.flight_id] = StandAssignment(
                        flight_id=f.flight_id,
                        stand_id=best_alt.stand_id,
                        gate_id=best_alt.gate_id,
                        reason="Buffer polish relocation.",
                    )
                    stand_occs[best_alt.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
                    continue

            stand_occs[cur_st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))

        # Polish Pass 2: If a flight can be placed on baseline without creating any bad slack, return it
        for f in unlocked_sorted:
            if f.flight_id not in assigned:
                continue
            cur_st = stand_map[assigned[f.flight_id].stand_id]
            if cur_st.stand_id == f.baseline_stand_id:
                continue
            base_spec = stand_map.get(f.baseline_stand_id)
            if base_spec is None:
                continue
            stand_occs[cur_st.stand_id] = [o for o in stand_occs[cur_st.stand_id] if o[2] != f.flight_id]
            if is_leg_feasible(config, scenario, base_spec.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, stand_occs):
                base_slack, base_bad = _calc_slack_info(base_spec, f, stand_occs)
                if base_bad == 0:
                    assigned[f.flight_id] = StandAssignment(
                        flight_id=f.flight_id,
                        stand_id=base_spec.stand_id,
                        gate_id=base_spec.gate_id,
                        reason="Weather resilience safe baseline return.",
                    )
                    stand_occs[base_spec.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
                    continue
            stand_occs[cur_st.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))

        if len(assigned) < len(scenario.flights):
            return _fallback_greedy(remote_first=True)
        return tuple(assigned[f.flight_id] for f in scenario.flights)

    asgns_disrupt = _build_min_disruption_plan()
    asgns_contact = _build_max_contact_plan()
    asgns_weather = _build_weather_resilience_plan()

    return {
        "max_contact": StandPlan(
            scenario_id=scenario.scenario_id,
            policy_name="max_contact",
            assignments=asgns_contact,
        ),
        "min_disruption": StandPlan(
            scenario_id=scenario.scenario_id,
            policy_name="min_disruption",
            assignments=asgns_disrupt,
        ),
        "weather_resilience": StandPlan(
            scenario_id=scenario.scenario_id,
            policy_name="weather_resilience",
            assignments=asgns_weather,
        ),
    }
# EVOLVE-BLOCK-END
