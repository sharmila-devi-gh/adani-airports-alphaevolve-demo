"""Wave-1 Slot Feasibility & Alternative-Slot Optimizer (Gen-0 Seed Program).

Immutable helper functions outside the evolve block expose exact capacity checks
and apron/MARS headroom metrics. AlphaEvolve mutates ONLY the algorithm inside
the evolve block.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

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
MAX_MIN = 1860


class FastScheduleState:
    """Separable 1D per-minute state tracker for fast candidate screening and scoring."""

    def __init__(self, config: AirportConfig, weather_factor: float, initial_flights: Sequence[FlightTuple]) -> None:
        self.config = config
        self.cap_60 = int(config.runway.declared_atm_per_hour * weather_factor)
        self.cap_15 = int(config.runway.declared_atm_per_15min * weather_factor)
        self.sep_std = config.runway.min_separation_standard_min
        self.sep_hvy = config.runway.min_separation_heavy_behind_min
        self.dom_pax_cap = config.terminal.dom_pax_per_hour
        self.int_pax_cap = config.terminal.int_pax_per_hour
        self.turn_buf = config.turnaround_rules.stand_buffer_standard_min
        self.mars_w, self.ded_w, self.ded_n = _apron_envelope_limits(config)
        self.total_w_cap = self.mars_w + self.ded_w

        self.curfew = [False] * MAX_MIN
        for t in range(MAX_MIN):
            if _in_curfew(t, config.runway.curfew_windows_min):
                self.curfew[t] = True

        # Runway movement state: 0 = empty, 1 = narrowbody, 2 = heavy
        self.occ_type = [0] * MAX_MIN
        self.win15_atm = [0] * MAX_MIN  # movements in [w, w + 14]
        self.win60_atm = [0] * MAX_MIN  # movements in [w, w + 59]
        self.win60_dom = [0] * MAX_MIN  # dom pax in [w, w + 59]
        self.win60_int = [0] * MAX_MIN  # int pax in [w, w + 59]
        self.apron_w = [0] * MAX_MIN
        self.apron_n = [0] * MAX_MIN

        # Per-minute apron feasibility & margin caches for (hvy=False, hvy=True)
        self.apron_ok_w = [True] * MAX_MIN
        self.apron_ok_n = [True] * MAX_MIN
        self.margin_w = [1.0] * MAX_MIN
        self.margin_n = [1.0] * MAX_MIN

        for fl in initial_flights:
            self._add_flight_raw(fl)
        self._rebuild_apron_Range(0, MAX_MIN)

    def _add_movement(self, t: int, hvy: bool, sector: str, pax: int) -> None:
        code = 2 if hvy else 1
        if code > self.occ_type[t]:
            self.occ_type[t] = code
        lo15 = max(0, t - 14)
        for w in range(lo15, t + 1):
            self.win15_atm[w] += 1
        lo60 = max(0, t - 59)
        if sector == "DOM":
            for w in range(lo60, t + 1):
                self.win60_atm[w] += 1
                self.win60_dom[w] += pax
        else:
            for w in range(lo60, t + 1):
                self.win60_atm[w] += 1
                self.win60_int[w] += pax

    def _rebuild_apron_Range(self, start_m: int, end_m: int) -> None:
        total_w = self.total_w_cap
        total_w_f = float(max(1, total_w))
        ded_w = self.ded_w
        mars_w = self.mars_w
        ded_n = self.ded_n
        apron_w = self.apron_w
        apron_n = self.apron_n
        ok_w = self.apron_ok_w
        ok_n = self.apron_ok_n
        mw = self.margin_w
        mn = self.margin_n

        for t in range(max(0, start_m), min(MAX_MIN, end_m)):
            wc = apron_w[t]
            nc = apron_n[t]

            # Check if +1 widebody fits at minute t
            w1 = wc + 1
            if w1 > total_w:
                ok_w[t] = False
                mw[t] = 0.0
            else:
                w_on_mars1 = w1 - ded_w if w1 > ded_w else 0
                rem_ded1 = ded_w - w1 if ded_w > w1 else 0
                rem_mars1 = mars_w - w_on_mars1 if mars_w > w_on_mars1 else 0
                max_n1 = ded_n + rem_ded1 + 2 * rem_mars1
                if nc > max_n1:
                    ok_w[t] = False
                    mw[t] = 0.0
                else:
                    ok_w[t] = True
                    denom1 = max(1, max_n1)
                    mw[t] = 0.55 * ((total_w - w1) / total_w_f) + 0.45 * ((max_n1 - nc) / float(denom1))

            # Check if +1 narrowbody fits at minute t
            if wc > total_w:
                ok_n[t] = False
                mn[t] = 0.0
            else:
                n2 = nc + 1
                w_on_mars0 = wc - ded_w if wc > ded_w else 0
                rem_ded0 = ded_w - wc if ded_w > wc else 0
                rem_mars0 = mars_w - w_on_mars0 if mars_w > w_on_mars0 else 0
                max_n0 = ded_n + rem_ded0 + 2 * rem_mars0
                if n2 > max_n0:
                    ok_n[t] = False
                    mn[t] = 0.0
                else:
                    ok_n[t] = True
                    denom0 = max(1, max_n0)
                    mn[t] = 0.55 * ((total_w - wc) / total_w_f) + 0.45 * ((max_n0 - n2) / float(denom0))

    def _add_flight_raw(self, fl: FlightTuple) -> None:
        _, sector, icao, arr_m, dep_m, pax_arr, pax_dep = fl
        hvy = is_heavy(icao)
        self._add_movement(arr_m, hvy, sector, pax_arr)
        self._add_movement(dep_m, hvy, sector, pax_dep)
        end_m = min(MAX_MIN, dep_m + self.turn_buf)
        if hvy:
            for t in range(max(0, arr_m), end_m):
                self.apron_w[t] += 1
        else:
            for t in range(max(0, arr_m), end_m):
                self.apron_n[t] += 1

    def add_flight(self, fl: FlightTuple) -> None:
        self._add_flight_raw(fl)
        _, _, _, arr_m, dep_m, _, _ = fl
        self._rebuild_apron_Range(arr_m, dep_m + self.turn_buf)

    def can_place_movement(self, t: int, hvy: bool, sector: str, pax: int) -> bool:
        if t < 0 or t >= 1800 or self.curfew[t]:
            return False
        if self.occ_type[t] != 0:
            return False
        # Wake separation: Heavy(2) followed by Narrow(1) needs sep_hvy, else sep_std
        # Preceding movement at p < t
        for p in range(max(0, t - self.sep_hvy + 1), t):
            occ_p = self.occ_type[p]
            if occ_p != 0:
                req_sep = self.sep_hvy if (occ_p == 2 and not hvy) else self.sep_std
                if t - p < req_sep:
                    return False
        # Following movement at f > t
        for f in range(t + 1, min(1800, t + self.sep_hvy)):
            occ_f = self.occ_type[f]
            if occ_f != 0:
                req_sep = self.sep_hvy if (hvy and occ_f == 1) else self.sep_std
                if f - t < req_sep:
                    return False
        # 15-min & 60-min runway caps
        lo15 = max(0, t - 14)
        for w in range(lo15, t + 1):
            if self.win15_atm[w] + 1 > self.cap_15:
                return False
        lo60 = max(0, t - 59)
        if sector == "DOM":
            for w in range(lo60, t + 1):
                if self.win60_atm[w] + 1 > self.cap_60 or self.win60_dom[w] + pax > self.dom_pax_cap:
                    return False
        else:
            for w in range(lo60, t + 1):
                if self.win60_atm[w] + 1 > self.cap_60 or self.win60_int[w] + pax > self.int_pax_cap:
                    return False
        return True

    def can_place_pair(self, req: SlotRequest, arr_m: int, dep_m: int, hvy: bool) -> bool:
        # Pairwise separation between arr_m and dep_m
        if dep_m - arr_m < self.sep_std:
            return False
        # Overlapping 15-min or 60-min windows if dep_m - arr_m < 60
        if dep_m - arr_m < 15:
            for w in range(max(0, dep_m - 14), arr_m + 1):
                if self.win15_atm[w] + 2 > self.cap_15:
                    return False
        if dep_m - arr_m < 60:
            both_pax = req.pax_arr + req.pax_dep
            for w in range(max(0, dep_m - 59), arr_m + 1):
                if self.win60_atm[w] + 2 > self.cap_60:
                    return False
                if req.sector == "DOM":
                    if self.win60_dom[w] + both_pax > self.dom_pax_cap:
                        return False
                else:
                    if self.win60_int[w] + both_pax > self.int_pax_cap:
                        return False
        # Apron / MARS envelope check across [arr_m, dep_m + turn_buf)
        end_m = min(1800 + self.turn_buf, dep_m + self.turn_buf)
        dw = 1 if hvy else 0
        dn = 0 if hvy else 1
        for t in range(arr_m, end_m):
            w_cnt = self.apron_w[t] + dw
            if w_cnt > self.total_w_cap:
                return False
            n_cnt = self.apron_n[t] + dn
            w_on_mars = max(0, w_cnt - self.ded_w)
            rem_ded_w = max(0, self.ded_w - w_cnt)
            rem_mars = max(0, self.mars_w - w_on_mars)
            max_n = self.ded_n + rem_ded_w + 2 * rem_mars
            if n_cnt > max_n:
                return False
        return True

    def apron_headroom_score(self, arr_m: int, dep_m: int, hvy: bool) -> float:
        """Compute average and minimum apron margin across ticks in [arr_m, dep_m + turn_buf]."""
        end_m = min(MAX_MIN - 1, dep_m + self.turn_buf)
        m_arr = self.margin_w if hvy else self.margin_n
        sum_m = 0.0
        min_m = 1.0
        cnt = 0
        t = arr_m
        while t <= end_m:
            m = m_arr[t]
            sum_m += m
            if m < min_m:
                min_m = m
            cnt += 1
            t += 5
        avg_m = sum_m / cnt if cnt else 0.0
        return 0.72 * avg_m + 0.28 * min_m

    def rwy_load_15m(self, arr_m: int, dep_m: int) -> int:
        lo_a = max(0, arr_m - 7)
        lo_d = max(0, dep_m - 7)
        return self.win15_atm[lo_a] + self.win15_atm[lo_d]

    def can_overlap_pair(self, req: SlotRequest, arr_m: int, dep_m: int) -> bool:
        """Check only pair-interaction constraints when arr_m, dep_m, and apron are already valid."""
        diff = dep_m - arr_m
        if diff < self.sep_std:
            return False
        if diff < 15:
            win15 = self.win15_atm
            c15 = self.cap_15
            for w in range(max(0, dep_m - 14), arr_m + 1):
                if win15[w] + 2 > c15:
                    return False
        if diff < 60:
            win60 = self.win60_atm
            c60 = self.cap_60
            both_pax = req.pax_arr + req.pax_dep
            if req.sector == "DOM":
                w_pax = self.win60_dom
                p_cap = self.dom_pax_cap
            else:
                w_pax = self.win60_int
                p_cap = self.int_pax_cap
            for w in range(max(0, dep_m - 59), arr_m + 1):
                if win60[w] + 2 > c60 or w_pax[w] + both_pax > p_cap:
                    return False
        return True

    def diagnose_blocks(self, req: SlotRequest, arr_m: int, dep_m: int) -> List[str]:
        """Fast exact diagnosis of violated gate names at (arr_m, dep_m)."""
        gates = set()
        turn = dep_m - arr_m
        if (
            turn < req.min_turn_min
            or turn > req.max_turn_min
            or abs(arr_m - req.requested_arr_min) > req.max_acceptable_shift_min
            or abs(dep_m - req.requested_dep_min) > req.max_acceptable_shift_min
            or arr_m < 0
            or dep_m >= 1800
        ):
            return ["turnaround_and_shift_bounds"]
        if self.curfew[arr_m] or self.curfew[dep_m]:
            return ["curfew_compliance"]

        hvy = is_heavy(req.icao_code)
        # Wake separation check
        if dep_m - arr_m < self.sep_std:
            gates.add("wake_turbulence_separation")
        for t in (arr_m, dep_m):
            if self.occ_type[t] != 0:
                gates.add("wake_turbulence_separation")
            for p in range(max(0, t - self.sep_hvy + 1), t):
                occ_p = self.occ_type[p]
                if occ_p != 0:
                    req_sep = self.sep_hvy if (occ_p == 2 and not hvy) else self.sep_std
                    if t - p < req_sep:
                        gates.add("wake_turbulence_separation")
            for f in range(t + 1, min(1800, t + self.sep_hvy)):
                occ_f = self.occ_type[f]
                if occ_f != 0:
                    req_sep = self.sep_hvy if (hvy and occ_f == 1) else self.sep_std
                    if f - t < req_sep:
                        gates.add("wake_turbulence_separation")

        # Runway 15m and 60m caps
        rwy_viol = False
        for t in (arr_m, dep_m):
            for w in range(max(0, t - 14), t + 1):
                if self.win15_atm[w] + 1 > self.cap_15:
                    rwy_viol = True
                    break
            if not rwy_viol:
                for w in range(max(0, t - 59), t + 1):
                    if self.win60_atm[w] + 1 > self.cap_60:
                        rwy_viol = True
                        break
        if not rwy_viol and dep_m - arr_m < 15:
            for w in range(max(0, dep_m - 14), arr_m + 1):
                if self.win15_atm[w] + 2 > self.cap_15:
                    rwy_viol = True
                    break
        if not rwy_viol and dep_m - arr_m < 60:
            for w in range(max(0, dep_m - 59), arr_m + 1):
                if self.win60_atm[w] + 2 > self.cap_60:
                    rwy_viol = True
                    break
        if rwy_viol:
            gates.add("runway_declared_capacity")

        # Terminal pax cap
        pax_viol = False
        w_pax = self.win60_dom if req.sector == "DOM" else self.win60_int
        p_cap = self.dom_pax_cap if req.sector == "DOM" else self.int_pax_cap
        for t, px in ((arr_m, req.pax_arr), (dep_m, req.pax_dep)):
            for w in range(max(0, t - 59), t + 1):
                if w_pax[w] + px > p_cap:
                    pax_viol = True
                    break
        if not pax_viol and dep_m - arr_m < 60:
            both_px = req.pax_arr + req.pax_dep
            for w in range(max(0, dep_m - 59), arr_m + 1):
                if w_pax[w] + both_px > p_cap:
                    pax_viol = True
                    break
        if pax_viol:
            gates.add("terminal_pax_capacity")

        # Apron envelope
        ok_arr = self.apron_ok_w if hvy else self.apron_ok_n
        end_m = min(MAX_MIN, dep_m + self.turn_buf)
        for t in range(arr_m, end_m):
            if not ok_arr[t]:
                gates.add("apron_mars_capacity")
                break

        return sorted(gates)


def _generate_candidates_for_request(
    req: SlotRequest,
    state: FastScheduleState,
) -> List[Tuple[int, int, int, float, int]]:
    """Return feasible (arr, dep, disp, apron_score, rwy_load) candidates using fast O(1) apron bounds."""
    hvy = is_heavy(req.icao_code)
    max_shift = req.max_acceptable_shift_min
    req_arr = req.requested_arr_min
    req_dep = req.requested_dep_min
    min_turn = req.min_turn_min
    max_turn = req.max_turn_min
    turn_buf = state.turn_buf

    lo_arr = max(0, req_arr - max_shift)
    hi_arr = min(1799, req_arr + max_shift)
    lo_dep = max(0, req_dep - max_shift)
    hi_dep = min(1799, req_dep + max_shift)

    valid_arrs = [
        a for a in range(lo_arr, hi_arr + 1) if state.can_place_movement(a, hvy, req.sector, req.pax_arr)
    ]
    if not valid_arrs:
        return []
    valid_deps = [
        d for d in range(lo_dep, hi_dep + 1) if state.can_place_movement(d, hvy, req.sector, req.pax_dep)
    ]
    if not valid_deps:
        return []
    valid_deps_set = set(valid_deps)

    # Precompute next apron-invalid minute at or after t in [lo_arr, hi_dep + turn_buf]
    ok_apron = state.apron_ok_w if hvy else state.apron_ok_n
    scan_hi = min(MAX_MIN - 1, hi_dep + turn_buf)
    next_bad = [scan_hi + 1] * (scan_hi + 2)
    cur_bad = scan_hi + 1
    for t in range(scan_hi, lo_arr - 1, -1):
        if not ok_apron[t]:
            cur_bad = t
        next_bad[t] = cur_bad

    cands: List[Tuple[int, int, int, float, int]] = []
    valid_arrs.sort(key=lambda a: (abs(a - req_arr), a))

    for a in valid_arrs:
        max_end = next_bad[a]
        # Apron constraint requires dep + turn_buf <= max_end
        max_apron_dep = max_end - turn_buf
        d_lo = max(lo_dep, a + min_turn)
        d_hi = min(hi_dep, a + max_turn, max_apron_dep)
        if d_lo > d_hi:
            continue

        shift_a = abs(a - req_arr)
        for d in range(d_lo, d_hi + 1):
            if d in valid_deps_set:
                if d - a >= 60 or state.can_overlap_pair(req, a, d):
                    disp = max(shift_a, abs(d - req_dep))
                    apron_sc = state.apron_headroom_score(a, d, hvy)
                    rwy_ld = state.rwy_load_15m(a, d)
                    cands.append((a, d, disp, apron_sc, rwy_ld))
    return cands


def _build_diverse_alternatives(
    config: AirportConfig,
    scenario: SlotScenario,
    base_flights: Sequence[FlightTuple],
    base_state: FastScheduleState,
    req: SlotRequest,
    req_blocks: Sequence[str],
) -> List[SlotAlternative]:
    """Select up to 3 distinct Pareto-optimal alternatives (separated by >= 5 min) vs committed_slots."""
    cands = _generate_candidates_for_request(req, base_state)
    # Exclude exact requested slot (displacement == 0) since alternatives are for shifted/rejected requests
    cands = [c for c in cands if c[2] > 0]
    if not cands:
        return []

    block_str = ", ".join(req_blocks) if req_blocks else "peak congestion"
    alts: List[SlotAlternative] = []

    def is_far_enough(arr_m: int, dep_m: int, min_gap: int = 5, strict_both: bool = True) -> bool:
        for ex in alts:
            if strict_both:
                if abs(arr_m - ex.arr_min) < min_gap or abs(dep_m - ex.dep_min) < min_gap:
                    return False
            else:
                if abs(arr_m - ex.arr_min) < min_gap and abs(dep_m - ex.dep_min) < min_gap:
                    return False
        return True

    # Role 1: Closest Time (minimum displacement, tie-break by apron headroom)
    by_closest = sorted(cands, key=lambda x: (x[2], -x[3], x[4], x[0], x[1]))
    for a, d, disp, apron_sc, rwy_ld in by_closest:
        if not is_far_enough(a, d, 5, True):
            continue
        if not check_candidate_slot(config, scenario, base_flights, req, a, d):
            da = a - req.requested_arr_min
            dd = d - req.requested_dep_min
            alts.append(
                SlotAlternative(
                    arr_min=a,
                    dep_min=d,
                    displacement_min=disp,
                    label="Closest Time",
                    reason=(
                        f"Minimal displacement ({da:+d}m arr / {dd:+d}m dep to "
                        f"{format_hhmm(a)}/{format_hhmm(d)}) clearing {block_str}."
                    ),
                )
            )
            break

    # Role 2: Zero Apron Contention (maximum apron/MARS headroom, tie-break by low displacement)
    by_apron = sorted(cands, key=lambda x: (-round(x[3], 4), x[2], x[4], x[0], x[1]))
    for strict in (True, False):
        if len(alts) >= 2:
            break
        for a, d, disp, apron_sc, rwy_ld in by_apron:
            if not is_far_enough(a, d, 5, strict):
                continue
            if not check_candidate_slot(config, scenario, base_flights, req, a, d):
                alts.append(
                    SlotAlternative(
                        arr_min=a,
                        dep_min=d,
                        displacement_min=disp,
                        label="Zero Apron Contention",
                        reason=(
                            f"Maximizes widebody/MARS and stand buffer ({apron_sc * 100:.0f}% headroom) "
                            f"at {format_hhmm(a)}/{format_hhmm(d)} while avoiding {block_str}."
                        ),
                    )
                )
                break

    # Role 3: Peak-Smoothed (lowest 15-min rolling runway movement load, tie-break by apron headroom)
    by_smooth = sorted(cands, key=lambda x: (x[4], -round(x[3], 4), x[2], x[0], x[1]))
    for strict in (True, False):
        if len(alts) >= 3:
            break
        for a, d, disp, apron_sc, rwy_ld in by_smooth:
            if not is_far_enough(a, d, 5, strict):
                continue
            if not check_candidate_slot(config, scenario, base_flights, req, a, d):
                alts.append(
                    SlotAlternative(
                        arr_min=a,
                        dep_min=d,
                        displacement_min=disp,
                        label="Peak-Smoothed",
                        reason=(
                            f"Shifts into off-peak runway shoulder (15m rolling load={rwy_ld}) "
                            f"at {format_hhmm(a)}/{format_hhmm(d)} to de-peak {block_str}."
                        ),
                    )
                )
                break

    return alts


def solve_slot_scenario(config: AirportConfig, scenario: SlotScenario) -> SlotPlan:
    """Priority-ordered, fine-grained bidirectional slot optimizer with fast 1D array pre-screening."""
    base_flights = committed_to_tuples(scenario)
    base_state = FastScheduleState(config, scenario.weather_capacity_factor, base_flights)

    active_flights: List[FlightTuple] = list(base_flights)
    active_state = FastScheduleState(config, scenario.weather_capacity_factor, base_flights)

    # Precompute future demand pressure at requested arrival/departure minutes
    demand_pressure = [0.0] * MAX_MIN
    for req in scenario.incoming_requests:
        w = req.priority_weight * (1.25 if req.is_vip else 1.0)
        if 0 <= req.requested_arr_min < MAX_MIN:
            demand_pressure[req.requested_arr_min] += w
        if 0 <= req.requested_dep_min < MAX_MIN:
            demand_pressure[req.requested_dep_min] += w

    # Order requests by priority weight, VIP status, heavy/MARS impact, and tightness
    indexed_reqs = list(enumerate(scenario.incoming_requests))
    indexed_reqs.sort(
        key=lambda item: (
            -item[1].priority_weight,
            -int(item[1].is_vip),
            -int(is_heavy(item[1].icao_code)),
            item[1].max_acceptable_shift_min,
            item[0],
        )
    )

    decisions_by_idx: Dict[int, SlotDecision] = {}

    for orig_idx, req in indexed_reqs:
        req_arr = req.requested_arr_min
        req_dep = req.requested_dep_min
        w_req = req.priority_weight * (1.25 if req.is_vip else 1.0)
        if 0 <= req_arr < MAX_MIN:
            demand_pressure[req_arr] = max(0.0, demand_pressure[req_arr] - w_req)
        if 0 <= req_dep < MAX_MIN:
            demand_pressure[req_dep] = max(0.0, demand_pressure[req_dep] - w_req)

        req_blocks = active_state.diagnose_blocks(req, req_arr, req_dep)
        if not req_blocks:
            req_blocks = check_candidate_slot(
                config,
                scenario,
                active_flights,
                req,
                req_arr,
                req_dep,
            )
        if not req_blocks:
            fl = (
                req.request_id,
                req.sector,
                req.icao_code,
                req_arr,
                req_dep,
                req.pax_arr,
                req.pax_dep,
            )
            active_flights.append(fl)
            active_state.add_flight(fl)
            decisions_by_idx[orig_idx] = SlotDecision(
                request_id=req.request_id,
                status="APPROVED",
                assigned_arr_min=req_arr,
                assigned_dep_min=req_dep,
                binding_constraints=(),
                alternatives=(),
                reason="Approved at requested time within declared runway, terminal, and apron limits.",
            )
            continue

        # Build up to 3 diverse feasible alternatives against committed baseline
        alts = _build_diverse_alternatives(config, scenario, base_flights, base_state, req, req_blocks)

        # Find best jointly feasible shifted slot balancing displacement (25%), apron headroom (20%), and future demand
        joint_cands = _generate_candidates_for_request(req, active_state)
        joint_cands.sort(
            key=lambda x: (
                x[2] - 7.5 * x[3] + 0.12 * x[4] + 0.35 * (demand_pressure[x[0]] + demand_pressure[x[1]]),
                x[2],
                -x[3],
                x[0],
                x[1],
            )
        )

        chosen: Optional[Tuple[int, int, int, float]] = None
        for a, d, disp, apron_sc, _ in joint_cands:
            if disp == 0:
                continue
            if not check_candidate_slot(config, scenario, active_flights, req, a, d):
                chosen = (a, d, disp, apron_sc)
                break

        if chosen is not None:
            cand_arr, cand_dep, disp, apron_sc = chosen
            fl = (req.request_id, req.sector, req.icao_code, cand_arr, cand_dep, req.pax_arr, req.pax_dep)
            active_flights.append(fl)
            active_state.add_flight(fl)
            da = cand_arr - req.requested_arr_min
            dd = cand_dep - req.requested_dep_min
            decisions_by_idx[orig_idx] = SlotDecision(
                request_id=req.request_id,
                status="SHIFTED",
                assigned_arr_min=cand_arr,
                assigned_dep_min=cand_dep,
                binding_constraints=tuple(req_blocks),
                alternatives=tuple(alts),
                reason=(
                    f"Requested slot blocked by {', '.join(req_blocks)}; "
                    f"re-timed ({da:+d}m arr / {dd:+d}m dep) to {format_hhmm(cand_arr)}/{format_hhmm(cand_dep)} "
                    f"with {apron_sc * 100:.0f}% apron headroom."
                ),
            )
        else:
            decisions_by_idx[orig_idx] = SlotDecision(
                request_id=req.request_id,
                status="REJECTED",
                assigned_arr_min=None,
                assigned_dep_min=None,
                binding_constraints=tuple(req_blocks),
                alternatives=tuple(alts),
                reason=f"No jointly feasible slot within +/-{req.max_acceptable_shift_min}m; blocked by {', '.join(req_blocks)}.",
            )

    ordered_decisions = [decisions_by_idx[i] for i in range(len(scenario.incoming_requests))]
    return SlotPlan(
        scenario_id=scenario.scenario_id,
        policy_name="tensor_1d_screen_priority_pareto",
        decisions=tuple(ordered_decisions),
    )
# EVOLVE-BLOCK-END
