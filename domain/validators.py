"""Immutable deterministic hard-safety validators shared across evaluators & MCP runtime.

Zero external dependencies. Every candidate solution produced during AlphaEvolve
evolution (Tier-2 Verification) or at live AOCC runtime (Cloud Run MCP) is audited
through these exact hard safety gates so no infeasible slot or apron plan can ever
be accepted.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Tuple

from domain.schemas import (
    ICAO_RANK,
    VALID_FLIGHT_SECTORS,
    VALID_SECTORS,
    VALID_SLOT_STATUSES,
    AirportConfig,
    SlotAlternative,
    SlotPlan,
    SlotRequest,
    SlotScenario,
    StandPlan,
    StandScenario,
    ValidationResult,
    Violation,
    format_hhmm,
    icao_fits,
    is_heavy,
    sector_compatible,
)


def _in_curfew(minute_of_day: int, curfew_windows: Tuple[Tuple[int, int], ...]) -> bool:
    mod_min = minute_of_day % 1440
    for start, end in curfew_windows:
        if start <= mod_min < end:
            return True
    return False


def _intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


# ---------------------------------------------------------------------------
# Airport Config Pack Validator
# ---------------------------------------------------------------------------


def validate_airport_config(config: AirportConfig) -> ValidationResult:
    """Verify structural integrity and MARS symmetry of an AirportConfig."""
    violations: List[Violation] = []
    seen_stands: set[str] = set()
    seen_gates: set[str] = set()
    stand_map = config.stand_map

    for stand in config.stands:
        if stand.stand_id in seen_stands:
            violations.append(Violation("unique_ids", stand.stand_id, "Duplicate stand_id"))
        seen_stands.add(stand.stand_id)

        if stand.gate_id in seen_gates:
            violations.append(Violation("unique_ids", stand.gate_id, "Duplicate gate_id"))
        seen_gates.add(stand.gate_id)

        if stand.max_icao_code not in ICAO_RANK:
            violations.append(Violation("icao_valid", stand.stand_id, f"Invalid max_icao_code: {stand.max_icao_code}"))

        if stand.sector not in VALID_SECTORS:
            violations.append(Violation("sector_valid", stand.stand_id, f"Invalid sector: {stand.sector}"))

        for conflict_id in stand.mars_conflicts_with:
            if conflict_id == stand.stand_id:
                violations.append(Violation("mars_symmetry", stand.stand_id, "Stand conflicts with itself"))
            elif conflict_id not in stand_map:
                violations.append(
                    Violation("mars_symmetry", stand.stand_id, f"Unknown MARS conflict stand '{conflict_id}'")
                )
            elif stand.stand_id not in stand_map[conflict_id].mars_conflicts_with:
                violations.append(
                    Violation(
                        "mars_symmetry",
                        stand.stand_id,
                        f"Asymmetric MARS conflict: {stand.stand_id} -> {conflict_id}",
                    )
                )

    gates = {
        "unique_ids": not any(v.gate == "unique_ids" for v in violations),
        "icao_valid": not any(v.gate == "icao_valid" for v in violations),
        "sector_valid": not any(v.gate == "sector_valid" for v in violations),
        "mars_symmetry": not any(v.gate == "mars_symmetry" for v in violations),
    }
    return ValidationResult(
        is_valid=len(violations) == 0,
        hard_violation_count=len(violations),
        violations=tuple(violations),
        gate_summary=gates,
    )


# ---------------------------------------------------------------------------
# Experiment #1: Wave-1 Slot Feasibility Hard Safety Validator
# ---------------------------------------------------------------------------


def _apron_envelope_limits(config: AirportConfig) -> Tuple[int, int, int]:
    """Return (mars_groups, dedicated_widebody_stands, dedicated_narrowbody_stands)."""
    mars_widebody = sum(1 for s in config.stands if s.mars_role == "WIDEBODY")
    dedicated_widebody = sum(1 for s in config.stands if s.mars_role == "NONE" and is_heavy(s.max_icao_code))
    dedicated_narrowbody = sum(1 for s in config.stands if s.mars_role == "NONE" and not is_heavy(s.max_icao_code))
    return mars_widebody, dedicated_widebody, dedicated_narrowbody


def _check_movement_stream(
    config: AirportConfig,
    weather_factor: float,
    flights: List[Tuple[str, str, str, int, int, int, int]],
    # tuple: (entity_id, sector, icao_code, arr_min, dep_min, pax_arr, pax_dep)
) -> List[Violation]:
    """Check runway hourly/15-min caps, wake separation, terminal pax/hr, and apron envelope."""
    violations: List[Violation] = []

    eff_hr_cap = max(1, int(config.runway.declared_atm_per_hour * weather_factor))
    eff_15_cap = max(1, int(config.runway.declared_atm_per_15min * weather_factor))
    std_sep = config.runway.min_separation_standard_min
    heavy_sep = config.runway.min_separation_heavy_behind_min

    # Build flat movement stream: (minute, icao_code, sector, pax, entity_id, op_kind)
    movements: List[Tuple[int, str, str, int, str, str]] = []
    for eid, sector, icao, arr_m, dep_m, pax_a, pax_d in flights:
        movements.append((arr_m, icao, sector, pax_a, eid, "ARR"))
        movements.append((dep_m, icao, sector, pax_d, eid, "DEP"))

    movements.sort(key=lambda x: (x[0], -ICAO_RANK[x[1]], x[4], x[5]))

    # Gate 4: Runway declared capacity (sliding 60-min & rolling 15-min windows)
    n = len(movements)
    r60 = 0
    r15 = 0
    reported_hr_windows: set[int] = set()
    reported_15_windows: set[int] = set()

    for i in range(n):
        t_start = movements[i][0]
        while r60 < n and movements[r60][0] < t_start + 60:
            r60 += 1
        if r60 - i > eff_hr_cap and t_start not in reported_hr_windows:
            reported_hr_windows.add(t_start)
            violations.append(
                Violation(
                    "runway_declared_capacity",
                    movements[r60 - 1][4],
                    f"60-min runway ATM cap exceeded at {format_hhmm(t_start)}: {r60 - i} > {eff_hr_cap}",
                )
            )

        while r15 < n and movements[r15][0] < t_start + 15:
            r15 += 1
        if r15 - i > eff_15_cap and t_start not in reported_15_windows:
            reported_15_windows.add(t_start)
            violations.append(
                Violation(
                    "runway_declared_capacity",
                    movements[r15 - 1][4],
                    f"15-min rolling ATM cap exceeded at {format_hhmm(t_start)}: {r15 - i} > {eff_15_cap}",
                )
            )

    # Gate 5: Minimum wake-turbulence runway separation (single-runway sequencing)
    if config.runway.runway_count == 1:
        for idx in range(1, n):
            prev_t, prev_icao, _, _, prev_id, _ = movements[idx - 1]
            curr_t, curr_icao, _, _, curr_id, _ = movements[idx]
            req_sep = heavy_sep if (is_heavy(prev_icao) and not is_heavy(curr_icao)) else std_sep
            if curr_t - prev_t < req_sep:
                violations.append(
                    Violation(
                        "wake_turbulence_separation",
                        curr_id,
                        (
                            f"Runway separation breach ({curr_t - prev_t}m < {req_sep}m): "
                            f"{prev_id}({prev_icao})@{format_hhmm(prev_t)} -> "
                            f"{curr_id}({curr_icao})@{format_hhmm(curr_t)}"
                        ),
                    )
                )
    else:
        # Multi-runway fallback: at most `runway_count` movements in any `std_sep` interval
        r_sep = 0
        for i in range(n):
            t_start = movements[i][0]
            while r_sep < n and movements[r_sep][0] < t_start + std_sep:
                r_sep += 1
            if r_sep - i > config.runway.runway_count:
                violations.append(
                    Violation(
                        "wake_turbulence_separation",
                        movements[r_sep - 1][4],
                        f"Multi-runway simultaneous cap exceeded at {format_hhmm(t_start)}",
                    )
                )

    # Gate 6: Terminal hourly passenger throughput (DOM & INT separately)
    for sector, cap in (("DOM", config.terminal.dom_pax_per_hour), ("INT", config.terminal.int_pax_per_hour)):
        sec_moves = [(m[0], m[3], m[4]) for m in movements if m[2] == sector]
        right = 0
        running_pax = 0
        reported_sec: set[int] = set()
        for left in range(len(sec_moves)):
            t_start = sec_moves[left][0]
            while right < len(sec_moves) and sec_moves[right][0] < t_start + 60:
                running_pax += sec_moves[right][1]
                right += 1
            if running_pax > cap and t_start not in reported_sec:
                reported_sec.add(t_start)
                violations.append(
                    Violation(
                        "terminal_pax_throughput",
                        sec_moves[right - 1][2],
                        f"{sector} terminal pax/hr cap exceeded at {format_hhmm(t_start)}: {running_pax} > {cap}",
                    )
                )
            running_pax -= sec_moves[left][1]

    # Gate 7: Apron / MARS physical stand envelope (exact Hall matching check)
    mars_w, ded_w, ded_n = _apron_envelope_limits(config)
    turn_buf = config.turnaround_rules.stand_buffer_standard_min
    apron_events: List[Tuple[int, int, str, str]] = []
    for eid, _, icao, arr_m, dep_m, _, _ in flights:
        apron_events.append((arr_m, 1, icao, eid))
        apron_events.append((dep_m + turn_buf, -1, icao, eid))
    # Process departures (-1) before arrivals (+1) at the same timestamp
    apron_events.sort(key=lambda e: (e[0], e[1]))

    active_w = 0
    active_n = 0
    reported_apron: set[int] = set()
    for t_min, delta, icao, eid in apron_events:
        if is_heavy(icao):
            active_w += delta
        else:
            active_n += delta
        if delta > 0 and t_min not in reported_apron:
            if active_w > mars_w + ded_w:
                reported_apron.add(t_min)
                violations.append(
                    Violation(
                        "apron_mars_envelope",
                        eid,
                        f"Widebody apron envelope exceeded at {format_hhmm(t_min)}: {active_w} > {mars_w + ded_w}",
                    )
                )
            else:
                w_on_mars = max(0, active_w - ded_w)
                rem_ded_w = max(0, ded_w - active_w)
                rem_mars = mars_w - w_on_mars
                max_n = ded_n + rem_ded_w + 2 * rem_mars
                if active_n > max_n:
                    reported_apron.add(t_min)
                    violations.append(
                        Violation(
                            "apron_mars_envelope",
                            eid,
                            (
                                f"Apron/MARS combined envelope exceeded at {format_hhmm(t_min)}: "
                                f"{active_w}W + {active_n}N (max {max_n}N)"
                            ),
                        )
                    )

    return violations


def validate_committed_slots(config: AirportConfig, scenario: SlotScenario) -> ValidationResult:
    """Verify a SlotScenario's baseline committed slots are 100% legal on their own."""
    violations: List[Violation] = []
    flights: List[Tuple[str, str, str, int, int, int, int]] = []
    for cs in scenario.committed_slots:
        if _in_curfew(cs.arr_min, config.runway.curfew_windows_min) or _in_curfew(
            cs.dep_min, config.runway.curfew_windows_min
        ):
            violations.append(Violation("curfew_compliance", cs.slot_id, "Committed slot overlaps curfew"))
        flights.append((cs.slot_id, cs.sector, cs.icao_code, cs.arr_min, cs.dep_min, cs.pax_arr, cs.pax_dep))

    violations.extend(_check_movement_stream(config, scenario.weather_capacity_factor, flights))
    gates = {
        "curfew_compliance": not any(v.gate == "curfew_compliance" for v in violations),
        "runway_declared_capacity": not any(v.gate == "runway_declared_capacity" for v in violations),
        "wake_turbulence_separation": not any(v.gate == "wake_turbulence_separation" for v in violations),
        "terminal_pax_throughput": not any(v.gate == "terminal_pax_throughput" for v in violations),
        "apron_mars_envelope": not any(v.gate == "apron_mars_envelope" for v in violations),
    }
    return ValidationResult(
        is_valid=len(violations) == 0,
        hard_violation_count=len(violations),
        violations=tuple(violations),
        gate_summary=gates,
    )


def _validate_single_alternative(
    config: AirportConfig,
    scenario: SlotScenario,
    req: SlotRequest,
    alt: SlotAlternative,
    base_flights: List[Tuple[str, str, str, int, int, int, int]],
) -> List[Violation]:
    """Validate one ranked alternative slot individually against committed schedule & rules."""
    errs: List[Violation] = []
    if not alt.label.strip() or not alt.reason.strip():
        errs.append(Violation("alternatives_validity", req.request_id, "Alternative missing label or reason"))
    turn = alt.dep_min - alt.arr_min
    if not (req.min_turn_min <= turn <= req.max_turn_min):
        errs.append(
            Violation(
                "alternatives_validity",
                req.request_id,
                f"Alternative turnaround {turn}m outside [{req.min_turn_min}, {req.max_turn_min}]",
            )
        )
    disp = max(abs(alt.arr_min - req.requested_arr_min), abs(alt.dep_min - req.requested_dep_min))
    if disp > req.max_acceptable_shift_min:
        errs.append(
            Violation(
                "alternatives_validity",
                req.request_id,
                f"Alternative shift {disp}m exceeds max_acceptable_shift_min ({req.max_acceptable_shift_min}m)",
            )
        )
    if _in_curfew(alt.arr_min, config.runway.curfew_windows_min) or _in_curfew(
        alt.dep_min, config.runway.curfew_windows_min
    ):
        errs.append(Violation("alternatives_validity", req.request_id, "Alternative violates curfew window"))

    # Individual feasibility against committed baseline
    test_flights = base_flights + [
        (f"{req.request_id}_ALT", req.sector, req.icao_code, alt.arr_min, alt.dep_min, req.pax_arr, req.pax_dep)
    ]
    cap_errs = _check_movement_stream(config, scenario.weather_capacity_factor, test_flights)
    for err in cap_errs:
        errs.append(Violation("alternatives_validity", req.request_id, f"Infeasible alternative: {err.message}"))
    return errs


def validate_slot_plan(
    config: AirportConfig,
    scenario: SlotScenario,
    plan: SlotPlan,
) -> ValidationResult:
    """Audit a candidate SlotPlan against all 8 immutable hard safety gates."""
    violations: List[Violation] = []
    req_map = {r.request_id: r for r in scenario.incoming_requests}
    seen_ids: set[str] = set()

    # Gate 1: Completeness & decision structure
    for dec in plan.decisions:
        if dec.request_id not in req_map:
            violations.append(Violation("completeness", dec.request_id, "Unknown request_id in SlotPlan"))
            continue
        if dec.request_id in seen_ids:
            violations.append(Violation("completeness", dec.request_id, "Duplicate decision for request_id"))
            continue
        seen_ids.add(dec.request_id)

        if dec.status not in VALID_SLOT_STATUSES:
            violations.append(Violation("completeness", dec.request_id, f"Invalid status '{dec.status}'"))
            continue

        req = req_map[dec.request_id]
        if dec.status == "APPROVED":
            if dec.assigned_arr_min != req.requested_arr_min or dec.assigned_dep_min != req.requested_dep_min:
                violations.append(
                    Violation(
                        "completeness",
                        dec.request_id,
                        "APPROVED status requires exact requested arrival and departure times",
                    )
                )
        elif dec.status == "SHIFTED":
            if dec.assigned_arr_min is None or dec.assigned_dep_min is None:
                violations.append(
                    Violation("completeness", dec.request_id, "SHIFTED status requires assigned_arr_min and dep_min")
                )
            elif dec.assigned_arr_min == req.requested_arr_min and dec.assigned_dep_min == req.requested_dep_min:
                violations.append(
                    Violation("completeness", dec.request_id, "SHIFTED status must differ from requested times")
                )
        elif dec.status == "REJECTED":
            if dec.assigned_arr_min is not None or dec.assigned_dep_min is not None:
                violations.append(
                    Violation("completeness", dec.request_id, "REJECTED status must have None assigned times")
                )

    for req_id in req_map:
        if req_id not in seen_ids:
            violations.append(Violation("completeness", req_id, "Missing decision for incoming SlotRequest"))

    # Committed flights list
    base_flights: List[Tuple[str, str, str, int, int, int, int]] = [
        (cs.slot_id, cs.sector, cs.icao_code, cs.arr_min, cs.dep_min, cs.pax_arr, cs.pax_dep)
        for cs in scenario.committed_slots
    ]
    all_flights = list(base_flights)

    # Gates 2, 3, 8 on each decision
    for dec in plan.decisions:
        req = req_map.get(dec.request_id)
        if req is None:
            continue

        if dec.status in ("APPROVED", "SHIFTED") and dec.assigned_arr_min is not None and dec.assigned_dep_min is not None:
            arr_m = int(dec.assigned_arr_min)
            dep_m = int(dec.assigned_dep_min)
            turn = dep_m - arr_m
            if not (req.min_turn_min <= turn <= req.max_turn_min):
                violations.append(
                    Violation(
                        "turnaround_and_shift_bounds",
                        dec.request_id,
                        f"Turnaround {turn}m outside [{req.min_turn_min}, {req.max_turn_min}]",
                    )
                )
            shift = max(abs(arr_m - req.requested_arr_min), abs(dep_m - req.requested_dep_min))
            if shift > req.max_acceptable_shift_min:
                violations.append(
                    Violation(
                        "turnaround_and_shift_bounds",
                        dec.request_id,
                        f"Slot shift {shift}m exceeds max_acceptable_shift_min ({req.max_acceptable_shift_min}m)",
                    )
                )
            if arr_m < 0 or dep_m >= 1800:
                violations.append(
                    Violation("turnaround_and_shift_bounds", dec.request_id, "Assigned time outside [0, 1800) horizon")
                )
            if _in_curfew(arr_m, config.runway.curfew_windows_min) or _in_curfew(
                dep_m, config.runway.curfew_windows_min
            ):
                violations.append(
                    Violation(
                        "curfew_compliance",
                        dec.request_id,
                        f"Assigned slot {format_hhmm(arr_m)}/{format_hhmm(dep_m)} overlaps curfew window",
                    )
                )
            all_flights.append((req.request_id, req.sector, req.icao_code, arr_m, dep_m, req.pax_arr, req.pax_dep))

        for alt in dec.alternatives:
            violations.extend(_validate_single_alternative(config, scenario, req, alt, base_flights))

    # Gates 4, 5, 6, 7 across full movement stream
    violations.extend(_check_movement_stream(config, scenario.weather_capacity_factor, all_flights))

    gate_names = (
        "completeness",
        "turnaround_and_shift_bounds",
        "curfew_compliance",
        "runway_declared_capacity",
        "wake_turbulence_separation",
        "terminal_pax_throughput",
        "apron_mars_envelope",
        "alternatives_validity",
    )
    gate_summary = {g: not any(v.gate == g for v in violations) for g in gate_names}
    return ValidationResult(
        is_valid=len(violations) == 0,
        hard_violation_count=len(violations),
        violations=tuple(violations),
        gate_summary=gate_summary,
    )


# ---------------------------------------------------------------------------
# Experiment #2: Close-Behind Stand & Gate Allocation Hard Safety Validator
# ---------------------------------------------------------------------------


def validate_stand_plan(
    config: AirportConfig,
    scenario: StandScenario,
    plan: StandPlan,
) -> ValidationResult:
    """Audit a candidate StandPlan against all 8 immutable hard ramp safety gates."""
    violations: List[Violation] = []
    stand_map = config.stand_map
    flight_map = scenario.flight_map
    seen_flights: set[str] = set()

    # Occupancy records per stand: (start_min, end_min, flight_id, icao_code, sector)
    stand_occupancies: Dict[str, List[Tuple[int, int, str, str, str]]] = defaultdict(list)

    # Gate 1: Completeness & valid IDs
    for asgn in plan.assignments:
        if asgn.flight_id not in flight_map:
            violations.append(Violation("completeness_and_ids", asgn.flight_id, "Unknown flight_id in StandPlan"))
            continue
        if asgn.flight_id in seen_flights:
            violations.append(Violation("completeness_and_ids", asgn.flight_id, "Duplicate flight_id assignment"))
            continue
        seen_flights.add(asgn.flight_id)

        flight = flight_map[asgn.flight_id]
        if flight.sector not in VALID_FLIGHT_SECTORS:
            violations.append(Violation("sector_segregation", flight.flight_id, f"Invalid flight sector {flight.sector}"))

        stand = stand_map.get(asgn.stand_id)
        if stand is None:
            violations.append(Violation("completeness_and_ids", flight.flight_id, f"Unknown stand_id '{asgn.stand_id}'"))
            continue

        if asgn.gate_id != stand.gate_id:
            violations.append(
                Violation(
                    "completeness_and_ids",
                    flight.flight_id,
                    f"Gate mismatch: stand {stand.stand_id} maps to {stand.gate_id}, got {asgn.gate_id}",
                )
            )

        # Gate 2: Locked flight freeze (already parked / on-blocks before trigger time)
        if flight.is_locked:
            if asgn.stand_id != flight.baseline_stand_id or asgn.requires_tow:
                violations.append(
                    Violation(
                        "locked_flight_freeze",
                        flight.flight_id,
                        f"Locked flight moved from {flight.baseline_stand_id} to {asgn.stand_id}",
                    )
                )

        # Gate 4: ICAO aircraft wingspan compatibility
        if not icao_fits(flight.icao_code, stand.max_icao_code):
            violations.append(
                Violation(
                    "icao_wingspan_fit",
                    flight.flight_id,
                    f"Aircraft Code {flight.icao_code} exceeds stand {stand.stand_id} max Code {stand.max_icao_code}",
                )
            )

        # Gate 5: Domestic / International sector segregation
        if not sector_compatible(flight.sector, stand.sector):
            violations.append(
                Violation(
                    "sector_segregation",
                    flight.flight_id,
                    f"{flight.sector} flight assigned to {stand.sector}-only stand {stand.stand_id}",
                )
            )

        # Build occupancy legs (1 leg normally, 2 legs if split-stay tow)
        legs: List[Tuple[str, int, int]] = []
        if asgn.requires_tow:
            tow_dur = config.turnaround_rules.tow_duration_min
            if not asgn.tow_to_stand_id or asgn.tow_to_stand_id not in stand_map:
                violations.append(
                    Violation("tow_validity", flight.flight_id, f"Invalid tow_to_stand_id '{asgn.tow_to_stand_id}'")
                )
            elif asgn.tow_to_stand_id == asgn.stand_id:
                violations.append(
                    Violation("tow_validity", flight.flight_id, "Tow destination must differ from initial stand")
                )
            elif asgn.tow_start_min is None:
                violations.append(Violation("tow_validity", flight.flight_id, "requires_tow=True requires tow_start_min"))
            else:
                t_start = int(asgn.tow_start_min)
                t_end = t_start + tow_dur
                if t_start < flight.eibt_min + 25 or t_end > flight.eobt_min - 15:
                    violations.append(
                        Violation(
                            "tow_validity",
                            flight.flight_id,
                            (
                                f"Invalid tow window [{format_hhmm(t_start)}, {format_hhmm(t_end)}] "
                                f"inside turn [{format_hhmm(flight.eibt_min)}, {format_hhmm(flight.eobt_min)}]"
                            ),
                        )
                    )
                else:
                    tow_stand = stand_map[asgn.tow_to_stand_id]
                    if not icao_fits(flight.icao_code, tow_stand.max_icao_code):
                        violations.append(
                            Violation(
                                "icao_wingspan_fit",
                                flight.flight_id,
                                f"Aircraft Code {flight.icao_code} exceeds tow stand {tow_stand.stand_id} max Code {tow_stand.max_icao_code}",
                            )
                        )
                    if not sector_compatible(flight.sector, tow_stand.sector):
                        violations.append(
                            Violation(
                                "sector_segregation",
                                flight.flight_id,
                                f"{flight.sector} flight towed to {tow_stand.sector}-only stand {tow_stand.stand_id}",
                            )
                        )
                    legs.append((asgn.stand_id, flight.eibt_min, t_start))
                    legs.append((asgn.tow_to_stand_id, t_end, flight.eobt_min))
        else:
            legs.append((asgn.stand_id, flight.eibt_min, flight.eobt_min))

        # Gate 3: Blocked / AOG stand intervals
        for leg_stand, leg_start, leg_end in legs:
            for blk_start, blk_end in scenario.blocked_stands.get(leg_stand, ()):
                if _intervals_overlap(leg_start, leg_end, blk_start, blk_end):
                    violations.append(
                        Violation(
                            "blocked_stand_respect",
                            flight.flight_id,
                            (
                                f"Flight [{format_hhmm(leg_start)}-{format_hhmm(leg_end)}] overlaps "
                                f"blocked stand {leg_stand} [{format_hhmm(blk_start)}-{format_hhmm(blk_end)}]"
                            ),
                        )
                    )
            stand_occupancies[leg_stand].append((leg_start, leg_end, flight.flight_id, flight.icao_code, flight.sector))

    for fid in flight_map:
        if fid not in seen_flights:
            violations.append(Violation("completeness_and_ids", fid, "Missing stand assignment for flight"))

    # Gate 6: Zero overlapping occupancy + turnaround & swing changeover buffers
    rules = config.turnaround_rules
    for stand_id, occs in stand_occupancies.items():
        stand = stand_map[stand_id]
        occs.sort(key=lambda o: (o[0], o[1], o[2]))
        for idx in range(1, len(occs)):
            p_start, p_end, p_fid, p_icao, p_sec = occs[idx - 1]
            c_start, c_end, c_fid, c_icao, c_sec = occs[idx]
            req_buf = rules.stand_buffer_widebody_min if (is_heavy(p_icao) or is_heavy(c_icao)) else rules.stand_buffer_standard_min
            if stand.sector == "SWING" and p_sec != c_sec:
                req_buf = max(req_buf, rules.swing_sector_changeover_min)
            if c_start < p_end + req_buf:
                violations.append(
                    Violation(
                        "stand_overlap_and_buffers",
                        c_fid,
                        (
                            f"Stand {stand_id} conflict/buffer breach ({c_start - p_end}m < {req_buf}m): "
                            f"{p_fid}[{format_hhmm(p_start)}-{format_hhmm(p_end)}] vs "
                            f"{c_fid}[{format_hhmm(c_start)}-{format_hhmm(c_end)}]"
                        ),
                    )
                )

    # Gate 7: MARS (Multi-Aircraft Ramp System) adjacency locks
    mars_buf = rules.mars_lock_buffer_min
    checked_pairs: set[Tuple[str, str]] = set()
    for stand_id, occs in stand_occupancies.items():
        stand = stand_map[stand_id]
        for conflict_id in stand.mars_conflicts_with:
            pair = (min(stand_id, conflict_id), max(stand_id, conflict_id))
            if pair in checked_pairs or conflict_id not in stand_occupancies:
                continue
            checked_pairs.add(pair)
            other_occs = stand_occupancies[conflict_id]
            for a_start, a_end, a_fid, _, _ in occs:
                for b_start, b_end, b_fid, _, _ in other_occs:
                    if _intervals_overlap(a_start, a_end + mars_buf, b_start, b_end + mars_buf):
                        violations.append(
                            Violation(
                                "mars_adjacency_lock",
                                b_fid,
                                (
                                    f"MARS lock breach between {stand_id} ({a_fid} "
                                    f"{format_hhmm(a_start)}-{format_hhmm(a_end)}) and {conflict_id} "
                                    f"({b_fid} {format_hhmm(b_start)}-{format_hhmm(b_end)})"
                                ),
                            )
                        )

    gate_names = (
        "completeness_and_ids",
        "locked_flight_freeze",
        "blocked_stand_respect",
        "icao_wingspan_fit",
        "sector_segregation",
        "stand_overlap_and_buffers",
        "mars_adjacency_lock",
        "tow_validity",
    )
    gate_summary = {g: not any(v.gate == g for v in violations) for g in gate_names}
    return ValidationResult(
        is_valid=len(violations) == 0,
        hard_violation_count=len(violations),
        violations=tuple(violations),
        gate_summary=gate_summary,
    )
