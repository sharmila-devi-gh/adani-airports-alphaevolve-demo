"""Wave-1 Slot Feasibility & Alternative-Slot Optimizer (Gen-0 Seed Program).

Immutable helper functions outside the evolve block expose exact capacity checks
and apron/MARS headroom metrics. AlphaEvolve mutates ONLY the algorithm inside
the evolve block.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from domain.schemas import (
    AirportConfig,
    SlotAlternative,
    SlotDecision,
    SlotPlan,
    SlotRequest,
    SlotScenario,
    format_hhmm,
    is_heavy,
)
from domain.validators import _apron_envelope_limits, _check_movement_stream, _in_curfew

FlightTuple = Tuple[str, str, str, int, int, int, int]


def committed_to_tuples(scenario: SlotScenario) -> List[FlightTuple]:
    """Convert immutable committed slots to lightweight tuples for feasibility checks."""
    return [
        (cs.slot_id, cs.sector, cs.icao_code, cs.arr_min, cs.dep_min, cs.pax_arr, cs.pax_dep)
        for cs in scenario.committed_slots
    ]


def extract_capacity_limits(config: AirportConfig, scenario: SlotScenario) -> Dict[str, Any]:
    """Return exact weather-adjusted runway, terminal pax, curfew, and apron/MARS limits."""
    mars_w, ded_w, ded_n = _apron_envelope_limits(config)
    wx = scenario.weather_capacity_factor
    return {
        "atm_60": max(1, int(config.runway.declared_atm_per_hour * wx)),
        "atm_15": max(1, int(config.runway.declared_atm_per_15min * wx)),
        "sep_standard_min": config.runway.min_separation_standard_min,
        "sep_heavy_behind_min": config.runway.min_separation_heavy_behind_min,
        "curfew_windows_min": config.runway.curfew_windows_min,
        "dom_pax_per_hour": config.terminal_capacity.dom_pax_per_hour,
        "int_pax_per_hour": config.terminal_capacity.int_pax_per_hour,
        "mars_w": mars_w,
        "ded_w": ded_w,
        "ded_n": ded_n,
        "stand_buffer_min": config.turnaround_rules.stand_buffer_standard_min,
    }


def check_candidate_slot(
    config: AirportConfig,
    scenario: SlotScenario,
    active_flights: Sequence[FlightTuple],
    req: SlotRequest,
    arr_min: int,
    dep_min: int,
) -> List[str]:
    """Return list of violated gate names if placing (arr_min, dep_min) is infeasible; empty if valid."""
    turn = dep_min - arr_min
    if turn < req.min_turn_min or turn > req.max_turn_min:
        return ["turnaround_and_shift_bounds"]
    if (
        abs(arr_min - req.requested_arr_min) > req.max_acceptable_shift_min
        or abs(dep_min - req.requested_dep_min) > req.max_acceptable_shift_min
        or arr_min < 0
        or dep_min >= 1800
    ):
        return ["turnaround_and_shift_bounds"]
    if _in_curfew(arr_min, config.runway.curfew_windows_min) or _in_curfew(
        dep_min, config.runway.curfew_windows_min
    ):
        return ["curfew_compliance"]

    test_flights = list(active_flights)
    test_flights.append((req.request_id, req.sector, req.icao_code, arr_min, dep_min, req.pax_arr, req.pax_dep))
    violations = _check_movement_stream(config, scenario.weather_capacity_factor, test_flights)
    if not violations:
        return []
    return sorted({v.gate for v in violations})


def compute_peak_apron_margin(
    config: AirportConfig,
    flights: Sequence[FlightTuple],
) -> float:
    """Compute normalized peak apron/MARS headroom margin in [0.0, 1.0] across `flights`."""
    mars_w, ded_w, ded_n = _apron_envelope_limits(config)
    total_w_cap = max(1, mars_w + ded_w)
    turn_buf = config.turnaround_rules.stand_buffer_standard_min
    events: List[Tuple[int, int, str]] = []
    for _, _, icao, arr_m, dep_m, _, _ in flights:
        events.append((arr_m, 1, icao))
        events.append((dep_m + turn_buf, -1, icao))
    events.sort(key=lambda x: (x[0], x[1]))

    active_w = 0
    active_n = 0
    min_w_ratio = 1.0
    min_n_ratio = 1.0
    for _, delta, icao in events:
        if is_heavy(icao):
            active_w += delta
        else:
            active_n += delta
        if delta > 0:
            w_rem = max(0, total_w_cap - active_w)
            min_w_ratio = min(min_w_ratio, w_rem / float(total_w_cap))
            w_on_mars = max(0, active_w - ded_w)
            rem_ded_w = max(0, ded_w - active_w)
            rem_mars = max(0, mars_w - w_on_mars)
            max_n = max(1, ded_n + rem_ded_w + 2 * rem_mars)
            n_rem = max(0, max_n - active_n)
            min_n_ratio = min(min_n_ratio, n_rem / float(max_n))
    return 0.55 * min_w_ratio + 0.45 * min_n_ratio


def compute_assigned_apron_margin(
    config: AirportConfig,
    final_flights: Sequence[FlightTuple],
    assigned_flights: Sequence[FlightTuple],
) -> float:
    """Smooth remaining apron/MARS headroom in [0.0, 1.0] across newly assigned slot windows."""
    if not assigned_flights:
        return 0.0
    mars_w, ded_w, ded_n = _apron_envelope_limits(config)
    total_w_cap = max(1, mars_w + ded_w)
    turn_buf = config.turnaround_rules.stand_buffer_standard_min

    # Precompute active counts at 5-minute grid ticks spanning assigned intervals
    tick_margins: List[float] = []
    for _, _, _, a_arr, a_dep, _, _ in assigned_flights:
        end_t = a_dep + turn_buf
        flight_samples: List[float] = []
        t = a_arr
        while t <= end_t:
            w_cnt = 0
            n_cnt = 0
            for _, _, icao, f_arr, f_dep, _, _ in final_flights:
                if f_arr <= t < f_dep + turn_buf:
                    if is_heavy(icao):
                        w_cnt += 1
                    else:
                        n_cnt += 1
            w_rem = max(0, total_w_cap - w_cnt)
            w_ratio = w_rem / float(total_w_cap)
            w_on_mars = max(0, w_cnt - ded_w)
            rem_ded_w = max(0, ded_w - w_cnt)
            rem_mars = max(0, mars_w - w_on_mars)
            max_n = max(1, ded_n + rem_ded_w + 2 * rem_mars)
            n_rem = max(0, max_n - n_cnt)
            n_ratio = n_rem / float(max_n)
            flight_samples.append(0.55 * w_ratio + 0.45 * n_ratio)
            t += 5
        if flight_samples:
            tick_margins.append(sum(flight_samples) / len(flight_samples))
    if not tick_margins:
        return 0.0
    return sum(tick_margins) / len(tick_margins)


def compute_rolling_15min_load(
    flights: Sequence[FlightTuple],
    target_min: int,
) -> int:
    """Count total runway movements in [target_min - 7, target_min + 7]."""
    cnt = 0
    lo = target_min - 7
    hi = target_min + 7
    for _, _, _, arr_m, dep_m, _, _ in flights:
        if lo <= arr_m <= hi:
            cnt += 1
        if lo <= dep_m <= hi:
            cnt += 1
    return cnt


# EVOLVE-BLOCK-START
def solve_slot_scenario(config: AirportConfig, scenario: SlotScenario) -> SlotPlan:
    """Gen-0 Baseline: FIFO chronological slot check with coarse +15 min positive bumps."""
    base_flights = committed_to_tuples(scenario)
    active_flights: List[FlightTuple] = list(base_flights)
    decisions: List[SlotDecision] = []

    for req in scenario.incoming_requests:
        # 1. Try exact requested time first
        req_blocks = check_candidate_slot(
            config,
            scenario,
            active_flights,
            req,
            req.requested_arr_min,
            req.requested_dep_min,
        )
        if not req_blocks:
            active_flights.append(
                (
                    req.request_id,
                    req.sector,
                    req.icao_code,
                    req.requested_arr_min,
                    req.requested_dep_min,
                    req.pax_arr,
                    req.pax_dep,
                )
            )
            decisions.append(
                SlotDecision(
                    request_id=req.request_id,
                    status="APPROVED",
                    assigned_arr_min=req.requested_arr_min,
                    assigned_dep_min=req.requested_dep_min,
                    binding_constraints=(),
                    alternatives=(),
                    reason="Approved at requested time within declared runway, terminal, and apron limits.",
                )
            )
            continue

        # 2. Naive coarse +15 min positive bump search only (no earlier shifts, no turn stretch)
        chosen: Optional[Tuple[int, int]] = None
        alts: List[SlotAlternative] = []
        for delta in (15, 30, 45):
            if delta > req.max_acceptable_shift_min:
                break
            cand_arr = req.requested_arr_min + delta
            cand_dep = req.requested_dep_min + delta
            # Check individual feasibility vs committed baseline for alternatives
            base_err = check_candidate_slot(config, scenario, base_flights, req, cand_arr, cand_dep)
            if not base_err and len(alts) < 1:
                alts.append(
                    SlotAlternative(
                        arr_min=cand_arr,
                        dep_min=cand_dep,
                        displacement_min=delta,
                        label="Closest Time",
                        reason=(
                            f"Shifted +{delta}m to {format_hhmm(cand_arr)}/{format_hhmm(cand_dep)} "
                            f"to clear {', '.join(req_blocks)}."
                        ),
                    )
                )
            # Check joint feasibility vs active schedule
            if chosen is None:
                joint_err = check_candidate_slot(config, scenario, active_flights, req, cand_arr, cand_dep)
                if not joint_err:
                    chosen = (cand_arr, cand_dep)

        if chosen is not None:
            cand_arr, cand_dep = chosen
            shift = abs(cand_arr - req.requested_arr_min)
            active_flights.append(
                (req.request_id, req.sector, req.icao_code, cand_arr, cand_dep, req.pax_arr, req.pax_dep)
            )
            decisions.append(
                SlotDecision(
                    request_id=req.request_id,
                    status="SHIFTED",
                    assigned_arr_min=cand_arr,
                    assigned_dep_min=cand_dep,
                    binding_constraints=tuple(req_blocks),
                    alternatives=tuple(alts),
                    reason=(
                        f"Requested time blocked by {', '.join(req_blocks)}; "
                        f"re-timed +{shift}m to {format_hhmm(cand_arr)}/{format_hhmm(cand_dep)}."
                    ),
                )
            )
        else:
            decisions.append(
                SlotDecision(
                    request_id=req.request_id,
                    status="REJECTED",
                    assigned_arr_min=None,
                    assigned_dep_min=None,
                    binding_constraints=tuple(req_blocks),
                    alternatives=tuple(alts),
                    reason=f"No feasible coarse +15m slot found; blocked by {', '.join(req_blocks)}.",
                )
            )

    return SlotPlan(
        scenario_id=scenario.scenario_id,
        policy_name="gen0_fifo_coarse_bump",
        decisions=tuple(decisions),
    )
# EVOLVE-BLOCK-END
