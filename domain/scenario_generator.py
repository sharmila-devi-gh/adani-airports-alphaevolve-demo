"""Deterministic synthetic replay suite generator for Adani Airports AlphaEvolve Demo.

Generates 40 reproducible benchmark scenarios across NMIA & CSMIA:
  - 20 Slot Feasibility scenarios (1 hero + 14 train + 5 heldout)
  - 20 Stand & Gate Allocation scenarios (1 hero + 14 train + 5 heldout)

Every generated scenario is self-verified on creation:
  - Slot scenarios start from a 100% hard-constraint-legal committed schedule.
  - Stand scenarios start from a legal `00:00` baseline plan before disruptions
    inject realistic conflicts, all `is_locked` flights remain strictly
    conflict-free and clear of `blocked_stands`, AND every scenario is provably
    feasible (verified via a deterministic feasibility witness).

Data files are written strictly client-side under `domain/scenarios/` (git-ignored)
preserving AlphaEvolve's split-architecture privacy boundary.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import random
from typing import Dict, List, Optional, Tuple

from domain.schemas import (
    ICAO_RANK,
    AirportConfig,
    CommittedSlot,
    DisruptionEvent,
    FlightTurnaround,
    ShortConnectLink,
    SlotRequest,
    SlotScenario,
    StandAssignment,
    StandPlan,
    StandScenario,
    format_hhmm,
    icao_fits,
    is_heavy,
    load_airport_config,
    sector_compatible,
)
from domain.validators import validate_committed_slots, validate_stand_plan

SCENARIOS_ROOT = pathlib.Path(__file__).resolve().parent / "scenarios"

DOM_AIRLINES = ("6E", "AI", "QP", "IX")
INT_AIRLINES = ("AI", "EK", "SQ", "LH", "BA", "6E")


# ---------------------------------------------------------------------------
# Slot Scenario Generation Helpers
# ---------------------------------------------------------------------------


def _build_legal_committed_slots(
    config: AirportConfig,
    rng: random.Random,
    window_start: int,
    window_end: int,
    target_pairs: int,
    weather_factor: float,
    heavy_ratio: float = 0.22,
    int_ratio: float = 0.35,
    peak_bias_window: Optional[Tuple[int, int]] = None,
) -> Tuple[CommittedSlot, ...]:
    """Construct a dense, 100% hard-constraint-legal committed `Score` schedule."""
    committed: List[CommittedSlot] = []
    occupied_ops: Dict[int, str] = {}

    def can_place_minute(minute: int, icao: str) -> bool:
        mod_m = minute % 1440
        for c_start, c_end in config.runway.curfew_windows_min:
            if c_start <= mod_m < c_end:
                return False
        if minute in occupied_ops:
            return False
        if (minute - 1) in occupied_ops:
            prev_icao = occupied_ops[minute - 1]
            req = (
                config.runway.min_separation_heavy_behind_min
                if (is_heavy(prev_icao) and not is_heavy(icao))
                else config.runway.min_separation_standard_min
            )
            if 1 < req:
                return False
        if (minute + 1) in occupied_ops:
            next_icao = occupied_ops[minute + 1]
            req = (
                config.runway.min_separation_heavy_behind_min
                if (is_heavy(icao) and not is_heavy(next_icao))
                else config.runway.min_separation_standard_min
            )
            if 1 < req:
                return False
        return True

    attempts = 0
    idx = 1
    while len(committed) < target_pairs and attempts < target_pairs * 40:
        attempts += 1
        is_int = rng.random() < int_ratio
        sector = "INT" if is_int else "DOM"
        if is_int and rng.random() < (heavy_ratio / max(int_ratio, 0.05)):
            icao = "F" if rng.random() < 0.25 else "E"
        elif not is_int and rng.random() < 0.08:
            icao = "E"
        else:
            icao = "C"

        airline = rng.choice(INT_AIRLINES if is_int else DOM_AIRLINES)
        min_turn = config.turnaround_rules.min_turn_by_icao_min[icao]
        turn_dur = min_turn + rng.randint(5, 25)

        if peak_bias_window and rng.random() < 0.55:
            p_start, p_end = peak_bias_window
            arr_m = rng.randint(p_start, p_end)
        else:
            arr_m = rng.randint(window_start, window_end - turn_dur - 15)
        dep_m = arr_m + turn_dur

        if not (can_place_minute(arr_m, icao) and can_place_minute(dep_m, icao)):
            continue

        if icao == "F":
            pax_a, pax_d = rng.randint(310, 390), rng.randint(310, 390)
        elif icao == "E":
            pax_a, pax_d = rng.randint(240, 305), rng.randint(240, 305)
        else:
            pax_a, pax_d = rng.randint(145, 184), rng.randint(145, 184)

        f_num = 100 + idx * 3
        cand = CommittedSlot(
            slot_id=f"CS_{idx:03d}",
            airline=airline,
            flight_no_arr=f"{airline}-{f_num}",
            flight_no_dep=f"{airline}-{f_num + 1}",
            sector=sector,
            icao_code=icao,
            pax_arr=pax_a,
            pax_dep=pax_d,
            arr_min=arr_m,
            dep_min=dep_m,
            is_historic=True,
        )

        probe = SlotScenario(
            scenario_id="PROBE",
            airport_code=config.airport_code,
            split="train",
            title="",
            description="",
            window_start_min=window_start,
            window_end_min=window_end,
            weather_capacity_factor=weather_factor,
            committed_slots=tuple(committed + [cand]),
            incoming_requests=(),
        )
        if validate_committed_slots(config, probe).is_valid:
            committed.append(cand)
            occupied_ops[arr_m] = icao
            occupied_ops[dep_m] = icao
            idx += 1

    committed.sort(key=lambda c: (c.arr_min, c.slot_id))
    return tuple(committed)


def _generate_hero_slot_scenario(config: AirportConfig) -> SlotScenario:
    """Hero Wave-1 Scenario: NMIA 06:00-09:00 Peak Morning Bank + 6 Competing Requests."""
    rng = random.Random(20260610)
    committed = _build_legal_committed_slots(
        config=config,
        rng=rng,
        window_start=330,  # 05:30
        window_end=630,  # 10:30
        target_pairs=36,
        weather_factor=1.0,
        heavy_ratio=0.22,
        int_ratio=0.38,
        peak_bias_window=(360, 420),
    )

    incoming = (
        SlotRequest(
            request_id="REQ_H01",
            airline="AI",
            flight_no_arr="AI-191",
            flight_no_dep="AI-192",
            request_type="AD_HOC",
            sector="INT",
            icao_code="E",
            pax_arr=288,
            pax_dep=292,
            requested_arr_min=385,  # 06:25
            requested_dep_min=475,  # 07:55
            min_turn_min=75,
            max_turn_min=115,
            max_acceptable_shift_min=45,
            priority_weight=1.45,
            is_vip=False,
        ),
        SlotRequest(
            request_id="REQ_H02",
            airline="EK",
            flight_no_arr="EK-508",
            flight_no_dep="EK-509",
            request_type="SEASONAL_NEW",
            sector="INT",
            icao_code="E",
            pax_arr=310,
            pax_dep=304,
            requested_arr_min=380,  # 06:20
            requested_dep_min=470,  # 07:50
            min_turn_min=75,
            max_turn_min=120,
            max_acceptable_shift_min=45,
            priority_weight=1.60,
            is_vip=False,
        ),
        SlotRequest(
            request_id="REQ_H03",
            airline="6E",
            flight_no_arr="6E-714",
            flight_no_dep="6E-715",
            request_type="AD_HOC",
            sector="DOM",
            icao_code="C",
            pax_arr=180,
            pax_dep=178,
            requested_arr_min=378,  # 06:18
            requested_dep_min=425,  # 07:05
            min_turn_min=40,
            max_turn_min=75,
            max_acceptable_shift_min=40,
            priority_weight=1.15,
            is_vip=False,
        ),
        SlotRequest(
            request_id="REQ_H04",
            airline="GA",
            flight_no_arr="VT-VIP1",
            flight_no_dep="VT-VIP1",
            request_type="GA_CHARTER",
            sector="DOM",
            icao_code="B",
            pax_arr=12,
            pax_dep=12,
            requested_arr_min=390,  # 06:30
            requested_dep_min=435,  # 07:15
            min_turn_min=30,
            max_turn_min=90,
            max_acceptable_shift_min=45,
            priority_weight=1.50,
            is_vip=True,
        ),
        SlotRequest(
            request_id="REQ_H05",
            airline="QP",
            flight_no_arr="QP-1420",
            flight_no_dep="QP-1421",
            request_type="AD_HOC",
            sector="DOM",
            icao_code="C",
            pax_arr=182,
            pax_dep=180,
            requested_arr_min=382,  # 06:22
            requested_dep_min=428,  # 07:08
            min_turn_min=40,
            max_turn_min=70,
            max_acceptable_shift_min=40,
            priority_weight=1.05,
            is_vip=False,
        ),
        SlotRequest(
            request_id="REQ_H06",
            airline="GA",
            flight_no_arr="VT-AD02",
            flight_no_dep="VT-AD02",
            request_type="GA_CHARTER",
            sector="INT",
            icao_code="C",
            pax_arr=18,
            pax_dep=18,
            requested_arr_min=395,  # 06:35
            requested_dep_min=445,  # 07:25
            min_turn_min=40,
            max_turn_min=90,
            max_acceptable_shift_min=45,
            priority_weight=0.95,
            is_vip=False,
        ),
    )

    return SlotScenario(
        scenario_id="SLOT_HERO_01",
        airport_code=config.airport_code,
        split="hero",
        title="NMIA 06:00-09:00 Peak Bank + Ad-Hoc Widebody & GA Surge",
        description=(
            "Saturated NMIA morning bank with 6 competing ad-hoc, new seasonal widebody, "
            "and VIP GA charter requests targeting 06:15-06:45 across rolling 15-min runway, "
            "Int terminal pax, and MARS widebody stand envelopes."
        ),
        window_start_min=330,
        window_end_min=630,
        weather_capacity_factor=1.0,
        committed_slots=committed,
        incoming_requests=incoming,
    )


def generate_slot_scenarios(configs: Dict[str, AirportConfig]) -> List[SlotScenario]:
    """Generate 20 deterministic Slot Feasibility scenarios (1 hero, 14 train, 5 heldout)."""
    scenarios: List[SlotScenario] = [_generate_hero_slot_scenario(configs["NMIA"])]

    specs = [
        ("SLOT_TRAIN_01", "NMIA", "train", 101, 330, 630, 34, 1.00, 10, "NMIA Morning Commuter Wave"),
        ("SLOT_TRAIN_02", "NMIA", "train", 102, 330, 630, 32, 0.85, 10, "NMIA Monsoon AAR 85% Reduction"),
        ("SLOT_TRAIN_03", "CSMIA", "train", 103, 330, 630, 38, 1.00, 12, "CSMIA High-Density Morning Bank"),
        ("SLOT_TRAIN_04", "CSMIA", "train", 104, 330, 630, 34, 0.85, 11, "CSMIA Monsoon Squall Slot Squeeze"),
        ("SLOT_TRAIN_05", "NMIA", "train", 105, 960, 1260, 35, 1.00, 12, "NMIA Evening International Peak"),
        ("SLOT_TRAIN_06", "CSMIA", "train", 106, 960, 1260, 40, 1.00, 12, "CSMIA Evening Europe/Gulf Wave"),
        ("SLOT_TRAIN_07", "NMIA", "train", 107, 45, 345, 22, 1.00, 9, "NMIA Red-Eye Curfew Edge (02:00-02:45)"),
        ("SLOT_TRAIN_08", "CSMIA", "train", 108, 30, 330, 24, 1.00, 10, "CSMIA Night Curfew Boundary (01:30-02:30)"),
        ("SLOT_TRAIN_09", "NMIA", "train", 109, 600, 900, 32, 1.00, 10, "NMIA Midday GA & Corporate Charter Surge"),
        ("SLOT_TRAIN_10", "CSMIA", "train", 110, 600, 900, 36, 1.00, 12, "CSMIA Midday Widebody Rotation Bank"),
        ("SLOT_TRAIN_11", "NMIA", "train", 111, 330, 630, 30, 0.80, 10, "NMIA Dense Winter Fog (80% AAR)"),
        ("SLOT_TRAIN_12", "CSMIA", "train", 112, 960, 1260, 35, 0.85, 11, "CSMIA Diwali Festive Charter Wave"),
        ("SLOT_TRAIN_13", "NMIA", "train", 113, 780, 1080, 34, 1.00, 11, "NMIA Afternoon Domestic Hub Turn"),
        ("SLOT_TRAIN_14", "CSMIA", "train", 114, 780, 1080, 37, 1.00, 12, "CSMIA Peak Crossing-Runway Stress"),
        ("SLOT_HELD_01", "NMIA", "heldout", 201, 330, 630, 35, 0.90, 12, "Heldout: NMIA Coastal Fog + VIP Surge"),
        ("SLOT_HELD_02", "CSMIA", "heldout", 202, 330, 630, 39, 0.90, 13, "Heldout: CSMIA Peak Bank + 4 Widebodies"),
        ("SLOT_HELD_03", "CSMIA", "heldout", 203, 960, 1260, 38, 0.85, 12, "Heldout: CSMIA Evening Squall Wave"),
        ("SLOT_HELD_04", "NMIA", "heldout", 204, 45, 345, 24, 1.00, 10, "Heldout: NMIA Curfew-Adjacent Cargo/Int"),
        ("SLOT_HELD_05", "NMIA", "heldout", 205, 960, 1260, 36, 1.00, 12, "Heldout: NMIA Festive Night Bank"),
    ]

    for sid, ap_code, split, seed, w_start, w_end, n_commit, wx_fac, n_req, title in specs:
        cfg = configs[ap_code]
        rng = random.Random(seed)
        peak_mid = (w_start + w_end) // 2 - 45
        committed = _build_legal_committed_slots(
            config=cfg,
            rng=rng,
            window_start=w_start,
            window_end=w_end,
            target_pairs=n_commit,
            weather_factor=wx_fac,
            heavy_ratio=0.26 if "Widebody" in title or "International" in title or "Europe" in title else 0.20,
            int_ratio=0.45 if "International" in title or "Europe" in title else 0.35,
            peak_bias_window=(max(w_start + 10, peak_mid - 30), min(w_end - 110, peak_mid + 35)),
        )

        reqs: List[SlotRequest] = []
        for r_idx in range(1, n_req + 1):
            r_type = rng.choices(["AD_HOC", "SEASONAL_NEW", "GA_CHARTER"], weights=[0.50, 0.25, 0.25])[0]
            is_vip = (r_type == "GA_CHARTER" and rng.random() < 0.45) or (r_idx == 1 and "VIP" in title)
            sector = "INT" if rng.random() < 0.40 else "DOM"
            if r_type == "GA_CHARTER":
                icao = "B" if rng.random() < 0.6 else "C"
                airline = "GA"
                pax_a, pax_d = rng.randint(8, 22), rng.randint(8, 22)
            else:
                icao = "E" if (sector == "INT" and rng.random() < 0.45) else "C"
                airline = rng.choice(INT_AIRLINES if sector == "INT" else DOM_AIRLINES)
                if icao == "E":
                    pax_a, pax_d = rng.randint(250, 310), rng.randint(250, 310)
                else:
                    pax_a, pax_d = rng.randint(155, 186), rng.randint(155, 186)

            min_turn = cfg.turnaround_rules.min_turn_by_icao_min[icao]
            turn_dur = min_turn + rng.randint(5, 20)
            req_arr = rng.randint(max(w_start + 15, peak_mid - 25), min(w_end - turn_dur - 15, peak_mid + 45))
            req_dep = req_arr + turn_dur

            prio = 1.55 if is_vip else (1.35 if icao == "E" else (1.20 if r_type == "SEASONAL_NEW" else 1.0))
            reqs.append(
                SlotRequest(
                    request_id=f"{sid}_R{r_idx:02d}",
                    airline=airline,
                    flight_no_arr=f"{airline}-{500 + r_idx * 2}",
                    flight_no_dep=f"{airline}-{501 + r_idx * 2}",
                    request_type=r_type,
                    sector=sector,
                    icao_code=icao,
                    pax_arr=pax_a,
                    pax_dep=pax_d,
                    requested_arr_min=req_arr,
                    requested_dep_min=req_dep,
                    min_turn_min=min_turn,
                    max_turn_min=min_turn + 55,
                    max_acceptable_shift_min=45,
                    priority_weight=round(prio, 2),
                    is_vip=is_vip,
                )
            )

        scenarios.append(
            SlotScenario(
                scenario_id=sid,
                airport_code=ap_code,
                split=split,
                title=title,
                description=f"{title} on {cfg.airport_name} ({n_commit} committed pairs, {n_req} surge requests, AAR={int(wx_fac*100)}%).",
                window_start_min=w_start,
                window_end_min=w_end,
                weather_capacity_factor=wx_fac,
                committed_slots=committed,
                incoming_requests=tuple(reqs),
            )
        )

    return scenarios


# ---------------------------------------------------------------------------
# Stand & Gate Scenario Generation Helpers
# ---------------------------------------------------------------------------


def _find_feasible_stand(
    config: AirportConfig,
    flight_sector: str,
    flight_icao: str,
    eibt: int,
    eobt: int,
    stand_occs: Dict[str, List[Tuple[int, int, str, str]]],
    prefer_contact: bool = True,
    exclude_stands: Optional[set[str]] = None,
) -> Optional[str]:
    """Find a hard-constraint-legal stand placement given existing occupancies."""
    rules = config.turnaround_rules
    mars_buf = rules.mars_lock_buffer_min
    candidates = list(config.stands)
    candidates.sort(
        key=lambda s: (
            0 if (prefer_contact and s.is_contact) else (1 if s.is_contact else 2),
            0 if s.sector == flight_sector else 1,
            ICAO_RANK[s.max_icao_code],  # Save tight Code F / E stands for widebodies!
            0 if (is_heavy(flight_icao) and s.mars_role == "WIDEBODY") else (1 if not is_heavy(flight_icao) and s.mars_role != "WIDEBODY" else 2),
            len(stand_occs.get(s.stand_id, [])),
            s.stand_id,
        )
    )
    for s in candidates:
        if exclude_stands and s.stand_id in exclude_stands:
            continue
        if not icao_fits(flight_icao, s.max_icao_code):
            continue
        if not sector_compatible(flight_sector, s.sector):
            continue

        ok = True
        for p_start, p_end, p_icao, p_sec in stand_occs.get(s.stand_id, []):
            buf = rules.stand_buffer_widebody_min if (is_heavy(p_icao) or is_heavy(flight_icao)) else rules.stand_buffer_standard_min
            if s.sector == "SWING" and p_sec != flight_sector:
                buf = max(buf, rules.swing_sector_changeover_min)
            if not (eobt + buf <= p_start or p_end + buf <= eibt):
                ok = False
                break
        if not ok:
            continue

        for c_id in s.mars_conflicts_with:
            for o_start, o_end, _, _ in stand_occs.get(c_id, []):
                if not (eobt + mars_buf <= o_start or o_end + mars_buf <= eibt):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            return s.stand_id
    return None


def find_feasibility_witness(config: AirportConfig, scenario: StandScenario) -> Optional[StandPlan]:
    """Return a valid StandPlan proving `scenario` is solvable, or None if infeasible."""
    occs: Dict[str, List[Tuple[int, int, str, str]]] = {}
    asgns: List[StandAssignment] = []
    # Most-constrained-first ordering: locked -> Code F -> Code E -> INT -> earliest EIBT
    ordered = sorted(
        scenario.flights,
        key=lambda f: (
            0 if f.is_locked else 1,
            -ICAO_RANK[f.icao_code],
            0 if f.sector == "INT" else 1,
            f.eibt_min,
            f.flight_id,
        ),
    )
    for f in ordered:
        if f.is_locked:
            sid: Optional[str] = f.baseline_stand_id
        else:
            excl = {
                bs
                for bs, wins in scenario.blocked_stands.items()
                if any(f.eibt_min < we and ws < f.eobt_min for ws, we in wins)
            }
            sid = _find_feasible_stand(
                config,
                f.sector,
                f.icao_code,
                f.eibt_min,
                f.eobt_min,
                occs,
                prefer_contact=True,
                exclude_stands=excl,
            )
        if sid is None:
            return None
        occs.setdefault(sid, []).append((f.eibt_min, f.eobt_min, f.icao_code, f.sector))
        asgns.append(StandAssignment(f.flight_id, sid, config.stand_map[sid].gate_id))

    plan = StandPlan(scenario.scenario_id, "feasibility_witness", tuple(asgns))
    if validate_stand_plan(config, scenario, plan).is_valid:
        return plan
    return None


def _generate_hero_stand_scenario(config: AirportConfig) -> StandScenario:
    """Hero Scenario: `06:10 Fog Over Mumbai — NMIA Peak Morning Bank`.

    Contains all 4 storyline disruption triggers:
      1. WeatherNext 64-member fog ETA compression shifting 9 inbound arrivals
      2. Tail swap: AI-612 swapped from Code C (A320 on S12A) -> Code E (B777)
      3. Contact Stand S14 AOG / Taxi-Return locking MARS_3 (S14, S14A, S14B) 06:10-07:40
      4. VIP charter + 38 international short-connect passengers (AI-101 -> 6E-405)
    """
    rng = random.Random(20260611)
    trigger = 370  # 06:10
    stand_map = config.stand_map
    stand_occs: Dict[str, List[Tuple[int, int, str, str]]] = {}

    aog_stands = {"S14", "S14A", "S14B"}
    blocked = {sid: ((370, 460),) for sid in sorted(aog_stands)}
    flights_raw: List[Dict[str, object]] = []

    # 5 locked early-morning flights (already parked before 06:10; clear of S14/MARS_3)
    locked_specs = [
        ("FL_L01", "6E", "6E-201", "6E-202", "DOM", "C", 174, 178, 325, 385, "S01"),
        ("FL_L02", "QP", "QP-110", "QP-111", "DOM", "C", 168, 172, 335, 392, "S02"),
        ("FL_L03", "AI", "AI-805", "AI-806", "DOM", "C", 162, 170, 325, 380, "S10A"),
        ("FL_L04", "EK", "EK-500", "EK-501", "INT", "E", 295, 288, 320, 405, "S16"),
        ("FL_L05", "IX", "IX-310", "IX-311", "DOM", "C", 170, 166, 350, 408, "S03"),
    ]
    for fid, air, farr, fdep, sec, icao, pa, pd, eibt, eobt, sid in locked_specs:
        stand_occs.setdefault(sid, []).append((eibt, eobt, icao, sec))
        flights_raw.append(
            dict(
                flight_id=fid,
                arr_flight_no=farr,
                dep_flight_no=fdep,
                airline=air,
                sector=sec,
                icao_code=icao,
                pax_arr=pa,
                pax_dep=pd,
                baseline_stand_id=sid,
                baseline_gate_id=stand_map[sid].gate_id,
                baseline_eibt_min=eibt,
                baseline_eobt_min=eobt,
                eibt_min=eibt,
                eobt_min=eobt,
                is_locked=True,
                is_vip=False,
                short_connects=(),
            )
        )

    # 6 named hero flights anchoring the storyline beats
    hero_specs = [
        # AI_612: originally Code C A320 on S12A -> swapped to Code E B777 (breaks ICAO & MARS!)
        ("AI_612", "AI", "AI-611", "AI-612", "INT", "C", "E", 278, 284, 395, 480, 405, 495, "S12A", False),
        # LH_756: Code F displaced from S14 by AOG lock [370, 460]
        ("LH_756", "LH", "LH-756", "LH-757", "INT", "F", "F", 342, 336, 385, 485, 395, 495, "S14", False),
        # AI_101: INT widebody carrying 38 short-connect passengers to 6E_405
        ("AI_101", "AI", "AI-101", "AI-102", "INT", "E", "E", 290, 282, 395, 480, 400, 485, "S10", False),
        # 6E_405: DOM departure receiving 38 short-connect pax from AI_101
        ("6E_405", "6E", "6E-404", "6E-405", "DOM", "C", "C", 176, 182, 415, 465, 420, 470, "S04", False),
        # GA_VIP: VIP charter verified by Wave-1 Slot Agent
        ("GA_VIP", "GA", "VT-VIP1", "VT-VIP1", "DOM", "B", "B", 12, 12, 390, 435, 390, 435, "R06", True),
        # AI_191: Ad-hoc widebody cleared via Wave-1 Slot Alt-1 (06:35 / 08:05)
        ("AI_191", "AI", "AI-191", "AI-192", "INT", "E", "E", 288, 292, 395, 485, 395, 485, "R04", False),
    ]
    for (
        fid,
        air,
        farr,
        fdep,
        sec,
        base_icao,
        actual_icao,
        pa,
        pd,
        b_eibt,
        b_eobt,
        eibt,
        eobt,
        sid,
        vip,
    ) in hero_specs:
        stand_occs.setdefault(sid, []).append((b_eibt, b_eobt, base_icao, sec))
        sc_links = (ShortConnectLink(target_flight_id="6E_405", pax_count=38, min_connect_min=35),) if fid == "AI_101" else ()
        flights_raw.append(
            dict(
                flight_id=fid,
                arr_flight_no=farr,
                dep_flight_no=fdep,
                airline=air,
                sector=sec,
                icao_code=actual_icao,
                pax_arr=pa,
                pax_dep=pd,
                baseline_stand_id=sid,
                baseline_gate_id=stand_map[sid].gate_id,
                baseline_eibt_min=b_eibt,
                baseline_eobt_min=b_eobt,
                eibt_min=eibt,
                eobt_min=eobt,
                is_locked=False,
                is_vip=vip,
                short_connects=sc_links,
            )
        )

    # Add 24 more morning bank flights (06:15 - 10:15), verifying solvability incrementally
    fog_shifted_count = 0
    for idx in range(1, 28):
        if len(flights_raw) >= 34:
            break
        is_int = rng.random() < 0.32
        sector = "INT" if is_int else "DOM"
        # Keep peak widebodies realistic (post-07:50 widebody wave so 06:15-07:40 stays tight but solvable!)
        b_eibt = rng.randint(375, 565)
        icao = "E" if (is_int and b_eibt >= 475 and rng.random() < 0.35) else "C"
        airline = rng.choice(INT_AIRLINES if is_int else DOM_AIRLINES)
        turn = config.turnaround_rules.min_turn_by_icao_min[icao] + rng.randint(8, 22)
        b_eobt = b_eibt + turn
        base_sid = _find_feasible_stand(config, sector, icao, b_eibt, b_eobt, stand_occs)
        if base_sid is None:
            continue

        shift = 0
        if fog_shifted_count < 9 and 375 <= b_eibt <= 460:
            shift = rng.randint(18, 35)

        pax_a = rng.randint(255, 305) if icao == "E" else rng.randint(150, 184)
        pax_d = rng.randint(255, 305) if icao == "E" else rng.randint(150, 184)
        f_num = 210 + idx * 4
        cand = dict(
            flight_id=f"FL_{idx:03d}",
            arr_flight_no=f"{airline}-{f_num}",
            dep_flight_no=f"{airline}-{f_num + 1}",
            airline=airline,
            sector=sector,
            icao_code=icao,
            pax_arr=pax_a,
            pax_dep=pax_d,
            baseline_stand_id=base_sid,
            baseline_gate_id=stand_map[base_sid].gate_id,
            baseline_eibt_min=b_eibt,
            baseline_eobt_min=b_eobt,
            eibt_min=b_eibt + shift,
            eobt_min=b_eobt + shift,
            is_locked=False,
            is_vip=False,
            short_connects=(),
        )
        probe_flights = tuple(FlightTurnaround(**f) for f in flights_raw + [cand])
        probe_sc = StandScenario("PROBE", config.airport_code, "hero", "", "", trigger, True, blocked, probe_flights, ())
        if find_feasibility_witness(config, probe_sc) is not None:
            stand_occs.setdefault(base_sid, []).append((b_eibt, b_eobt, icao, sector))
            flights_raw.append(cand)
            if shift > 0:
                fog_shifted_count += 1

    flights = tuple(FlightTurnaround(**f) for f in sorted(flights_raw, key=lambda x: (int(x["eibt_min"]), str(x["flight_id"]))))

    events = (
        DisruptionEvent(
            event_id="EVT_01",
            timestamp_min=370,
            source_agent="WeatherNext:Ensemble64 + FlightTracking:InboundEstimate",
            event_type="ETA_SHIFT",
            target_id="MORNING_BANK",
            summary=f"Coastal fog shifts {fog_shifted_count} inbound ELDT/EIBT arrivals by +18 to +35 min into 06:15-07:30 bank.",
        ),
        DisruptionEvent(
            event_id="EVT_02",
            timestamp_min=371,
            source_agent="FlightTracking:FlightLinkageFIDS",
            event_type="TAIL_SWAP",
            target_id="AI_612",
            summary="Aircraft swap on AI-612 from Code C (A320) to Code E (B777); baseline narrowbody bay S12A infeasible.",
        ),
        DisruptionEvent(
            event_id="EVT_03",
            timestamp_min=372,
            source_agent="FlightTracking:TurnaroundPushback",
            event_type="STAND_AOG",
            target_id="S14",
            summary="Taxi-return / hydraulic AOG locks Contact Stand S14 (and MARS pair S14A/S14B) from 06:10 to 07:40.",
        ),
        DisruptionEvent(
            event_id="EVT_04",
            timestamp_min=373,
            source_agent="SlotManagement:AdHocSlot",
            event_type="SPECIAL_REQUEST",
            target_id="AI_101",
            summary="38 INT->DOM short-connect passengers (AI-101 -> 6E-405) + VIP charter VT-VIP1 cleared via Wave-1 Slot Alt-1.",
        ),
    )

    return StandScenario(
        scenario_id="STAND_HERO_01",
        airport_code=config.airport_code,
        split="hero",
        title="06:10 Fog Over Mumbai — NMIA Peak Morning Bank",
        description=(
            "Hero disruption wave linking Wave-1 Slot Alt-1 with WeatherNext fog ETA compression, "
            "AI-612 Code C->E tail swap, Stand 14 MARS AOG lock (06:10-07:40), and 38 short-connect + VIP requests."
        ),
        trigger_time_min=trigger,
        weather_alert_active=True,
        blocked_stands=blocked,
        flights=flights,
        events=events,
        linked_slot_scenario_id="SLOT_HERO_01",
    )


def _generate_synthetic_stand_scenario(
    config: AirportConfig,
    scenario_id: str,
    split: str,
    seed: int,
    title: str,
    n_flights: int,
    trigger_min: int,
    weather_alert: bool,
    n_shifts: int,
    n_tail_swaps: int,
    block_mars_bay: bool,
) -> StandScenario:
    """Generate one deterministic, provably solvable Stand & Gate disruption scenario."""
    rng = random.Random(seed)
    stand_map = config.stand_map
    stand_occs: Dict[str, List[Tuple[int, int, str, str]]] = {}

    blocked: Dict[str, Tuple[Tuple[int, int], ...]] = {}
    blocked_ids: set[str] = set()
    if block_mars_bay:
        mars_wb = [s for s in config.stands if s.mars_role == "WIDEBODY"]
        if mars_wb:
            chosen_wb = rng.choice(mars_wb)
            blk_win = (trigger_min, trigger_min + rng.randint(75, 105))
            blocked_ids.add(chosen_wb.stand_id)
            blocked[chosen_wb.stand_id] = (blk_win,)
            for cid in chosen_wb.mars_conflicts_with:
                blocked_ids.add(cid)
                blocked[cid] = (blk_win,)

    flights_raw: List[Dict[str, object]] = []
    # 4 locked flights parked prior to trigger_min (guaranteed clear of blocked_ids)
    for l_idx in range(1, 5):
        sector = "INT" if l_idx == 4 else "DOM"
        icao = "E" if l_idx == 4 else "C"
        airline = rng.choice(INT_AIRLINES if sector == "INT" else DOM_AIRLINES)
        eibt = trigger_min - rng.randint(25, 55)
        eobt = trigger_min + rng.randint(15, 45)
        sid = _find_feasible_stand(config, sector, icao, eibt, eobt, stand_occs, exclude_stands=blocked_ids)
        if sid is None:
            continue
        stand_occs.setdefault(sid, []).append((eibt, eobt, icao, sector))
        flights_raw.append(
            dict(
                flight_id=f"{scenario_id}_L{l_idx:02d}",
                arr_flight_no=f"{airline}-{100 + l_idx * 2}",
                dep_flight_no=f"{airline}-{101 + l_idx * 2}",
                airline=airline,
                sector=sector,
                icao_code=icao,
                pax_arr=270 if icao == "E" else 168,
                pax_dep=265 if icao == "E" else 172,
                baseline_stand_id=sid,
                baseline_gate_id=stand_map[sid].gate_id,
                baseline_eibt_min=eibt,
                baseline_eobt_min=eobt,
                eibt_min=eibt,
                eobt_min=eobt,
                is_locked=True,
                is_vip=False,
                short_connects=(),
            )
        )

    # Add active flights incrementally, guaranteeing solvability even under blocked_stands
    f_idx = 1
    attempts = 0
    while len(flights_raw) < n_flights and attempts < n_flights * 6:
        attempts += 1
        is_int = rng.random() < 0.34
        sector = "INT" if is_int else "DOM"
        icao = "E" if (is_int and rng.random() < 0.22) else ("B" if (not is_int and rng.random() < 0.08) else "C")
        airline = "GA" if icao == "B" else rng.choice(INT_AIRLINES if is_int else DOM_AIRLINES)
        turn = config.turnaround_rules.min_turn_by_icao_min[icao] + rng.randint(5, 25)
        b_eibt = trigger_min + rng.randint(5, 215)
        b_eobt = b_eibt + turn
        sid = _find_feasible_stand(config, sector, icao, b_eibt, b_eobt, stand_occs)
        if sid is None:
            continue
        fid = f"{scenario_id}_F{f_idx:02d}"
        pax_a = 12 if icao == "B" else (rng.randint(250, 310) if icao == "E" else rng.randint(145, 185))
        pax_d = 12 if icao == "B" else (rng.randint(250, 310) if icao == "E" else rng.randint(145, 185))
        cand = dict(
            flight_id=fid,
            arr_flight_no=f"{airline}-{300 + f_idx * 2}",
            dep_flight_no=f"{airline}-{301 + f_idx * 2}",
            airline=airline,
            sector=sector,
            icao_code=icao,
            pax_arr=pax_a,
            pax_dep=pax_d,
            baseline_stand_id=sid,
            baseline_gate_id=stand_map[sid].gate_id,
            baseline_eibt_min=b_eibt,
            baseline_eobt_min=b_eobt,
            eibt_min=b_eibt,
            eobt_min=b_eobt,
            is_locked=False,
            is_vip=(icao == "B" and rng.random() < 0.5),
            short_connects=(),
        )
        probe_sc = StandScenario(
            "PROBE",
            config.airport_code,
            split,
            "",
            "",
            trigger_min,
            weather_alert,
            blocked,
            tuple(FlightTurnaround(**x) for x in flights_raw + [cand]),
            (),
        )
        if find_feasibility_witness(config, probe_sc) is not None:
            stand_occs.setdefault(sid, []).append((b_eibt, b_eobt, icao, sector))
            flights_raw.append(cand)
            f_idx += 1

    # Apply ETA shifts & tail swaps while preserving provable solvability
    events: List[DisruptionEvent] = []
    non_locked = [f for f in flights_raw if not f["is_locked"]]
    rng.shuffle(non_locked)

    shifted = 0
    for f in non_locked:
        if shifted >= n_shifts:
            break
        delta = rng.randint(15, 38)
        old_in, old_out = f["eibt_min"], f["eobt_min"]
        f["eibt_min"] = int(f["baseline_eibt_min"]) + delta
        f["eobt_min"] = int(f["baseline_eobt_min"]) + delta
        probe_sc = StandScenario(
            "PROBE",
            config.airport_code,
            split,
            "",
            "",
            trigger_min,
            weather_alert,
            blocked,
            tuple(FlightTurnaround(**x) for x in flights_raw),
            (),
        )
        if find_feasibility_witness(config, probe_sc) is not None:
            shifted += 1
        else:
            f["eibt_min"], f["eobt_min"] = old_in, old_out
    if shifted:
        events.append(
            DisruptionEvent(
                event_id=f"{scenario_id}_E1",
                timestamp_min=trigger_min,
                source_agent="WeatherNext:Ensemble64 + FlightTracking:InboundEstimate",
                event_type="ETA_SHIFT",
                target_id="BANK",
                summary=f"{shifted} inbound flights shifted by +15 to +38 min.",
            )
        )

    swapped = 0
    for f in non_locked:
        if swapped >= n_tail_swaps:
            break
        if f["icao_code"] == "C" and f["sector"] == "INT":
            old_icao, old_pa, old_pd, old_out = f["icao_code"], f["pax_arr"], f["pax_dep"], f["eobt_min"]
            f["icao_code"] = "E"
            f["pax_arr"] = 278
            f["pax_dep"] = 282
            f["eobt_min"] = int(f["eibt_min"]) + config.turnaround_rules.min_turn_by_icao_min["E"] + 5
            probe_sc = StandScenario(
                "PROBE",
                config.airport_code,
                split,
                "",
                "",
                trigger_min,
                weather_alert,
                blocked,
                tuple(FlightTurnaround(**x) for x in flights_raw),
                (),
            )
            if find_feasibility_witness(config, probe_sc) is not None:
                swapped += 1
                events.append(
                    DisruptionEvent(
                        event_id=f"{scenario_id}_E2_{swapped}",
                        timestamp_min=trigger_min + 1,
                        source_agent="FlightTracking:FlightLinkageFIDS",
                        event_type="TAIL_SWAP",
                        target_id=str(f["flight_id"]),
                        summary=f"Tail swap on {f['flight_id']} from Code C to Code E.",
                    )
                )
            else:
                f["icao_code"], f["pax_arr"], f["pax_dep"], f["eobt_min"] = old_icao, old_pa, old_pd, old_out

    if blocked:
        events.append(
            DisruptionEvent(
                event_id=f"{scenario_id}_E3",
                timestamp_min=trigger_min + 2,
                source_agent="FlightTracking:TurnaroundPushback",
                event_type="STAND_AOG",
                target_id=sorted(blocked.keys())[0],
                summary=f"AOG/maintenance locks stands {', '.join(sorted(blocked.keys()))}.",
            )
        )

    # Wire 2 realistic short-connect links between arriving and departing flights
    sorted_nl = sorted(non_locked, key=lambda x: int(x["eibt_min"]))
    sc_added = 0
    for i, f_arr in enumerate(sorted_nl):
        if sc_added >= 2:
            break
        for f_dep in sorted_nl[i + 1 :]:
            gap = int(f_dep["eobt_min"]) - int(f_arr["eibt_min"])
            if 45 <= gap <= 85:
                f_arr["short_connects"] = (
                    ShortConnectLink(
                        target_flight_id=str(f_dep["flight_id"]),
                        pax_count=rng.randint(22, 42),
                        min_connect_min=35,
                    ),
                )
                sc_added += 1
                break

    flights = tuple(FlightTurnaround(**f) for f in sorted(flights_raw, key=lambda x: (int(x["eibt_min"]), str(x["flight_id"]))))
    return StandScenario(
        scenario_id=scenario_id,
        airport_code=config.airport_code,
        split=split,
        title=title,
        description=f"{title} on {config.airport_name} ({len(flights)} flights, trigger {format_hhmm(trigger_min)}).",
        trigger_time_min=trigger_min,
        weather_alert_active=weather_alert,
        blocked_stands=blocked,
        flights=flights,
        events=tuple(events),
    )


def generate_stand_scenarios(configs: Dict[str, AirportConfig]) -> List[StandScenario]:
    """Generate 20 deterministic, provably solvable Stand & Gate scenarios."""
    scenarios: List[StandScenario] = [_generate_hero_stand_scenario(configs["NMIA"])]

    specs = [
        ("STAND_TRAIN_01", "NMIA", "train", 301, "NMIA Early Peak ETA Compression", 34, 360, True, 8, 1, False),
        ("STAND_TRAIN_02", "NMIA", "train", 302, "NMIA MARS Bay Maintenance Lock", 32, 420, False, 6, 1, True),
        ("STAND_TRAIN_03", "CSMIA", "train", 303, "CSMIA Morning T1/T2 Bank Compression", 36, 370, True, 9, 1, True),
        ("STAND_TRAIN_04", "CSMIA", "train", 304, "CSMIA Monsoon Squall + Double Swap", 34, 480, True, 10, 2, False),
        ("STAND_TRAIN_05", "NMIA", "train", 305, "NMIA Evening International Wave", 34, 960, False, 7, 1, False),
        ("STAND_TRAIN_06", "CSMIA", "train", 306, "CSMIA Evening Widebody Surge + AOG", 36, 990, True, 8, 1, True),
        ("STAND_TRAIN_07", "NMIA", "train", 307, "NMIA Midday Short-Connect Cascade", 30, 660, False, 6, 1, False),
        ("STAND_TRAIN_08", "CSMIA", "train", 308, "CSMIA Tight Remote Apron Transfer Wave", 34, 720, False, 8, 1, True),
        ("STAND_TRAIN_09", "NMIA", "train", 309, "NMIA VIP Charter + Widebody Upgrade", 32, 540, False, 5, 2, False),
        ("STAND_TRAIN_10", "CSMIA", "train", 310, "CSMIA Peak Swing-Gate Flip Pressure", 35, 840, True, 9, 1, False),
        ("STAND_TRAIN_11", "NMIA", "train", 311, "NMIA Winter Fog Recovery Bank", 34, 390, True, 10, 1, True),
        ("STAND_TRAIN_12", "CSMIA", "train", 312, "CSMIA Late-Night Europe Bank", 33, 1200, False, 7, 1, False),
        ("STAND_TRAIN_13", "NMIA", "train", 313, "NMIA Next-Day Baseline Shock Test", 32, 360, False, 4, 0, False),
        ("STAND_TRAIN_14", "CSMIA", "train", 314, "CSMIA Crossing-Runway Delay Cluster", 36, 450, True, 9, 2, True),
        ("STAND_HELD_01", "NMIA", "heldout", 401, "Heldout: NMIA Monsoon + MARS AOG", 34, 370, True, 9, 1, True),
        ("STAND_HELD_02", "CSMIA", "heldout", 402, "Heldout: CSMIA 06:10 Mumbai Fog Twin", 36, 370, True, 10, 2, True),
        ("STAND_HELD_03", "CSMIA", "heldout", 403, "Heldout: CSMIA Evening Int Bank Crunch", 36, 1020, True, 8, 1, True),
        ("STAND_HELD_04", "NMIA", "heldout", 404, "Heldout: NMIA Double Widebody Tail Swap", 34, 600, False, 7, 2, False),
        ("STAND_HELD_05", "NMIA", "heldout", 405, "Heldout: NMIA High-Volume Short-Connects", 34, 900, True, 8, 1, True),
    ]

    for sid, ap, split, seed, title, nf, trig, wx, n_sh, n_sw, blk in specs:
        scenarios.append(
            _generate_synthetic_stand_scenario(
                config=configs[ap],
                scenario_id=sid,
                split=split,
                seed=seed,
                title=title,
                n_flights=nf,
                trigger_min=trig,
                weather_alert=wx,
                n_shifts=n_sh,
                n_tail_swaps=n_sw,
                block_mars_bay=blk,
            )
        )
    return scenarios


def write_all_scenarios(output_root: pathlib.Path = SCENARIOS_ROOT) -> Dict[str, int]:
    """Generate and write all 40 deterministic scenario JSON files locally."""
    configs = {
        "NMIA": load_airport_config("NMIA"),
        "CSMIA": load_airport_config("CSMIA"),
    }

    slot_dir = output_root / "slot"
    stand_dir = output_root / "stand_gate"
    slot_dir.mkdir(parents=True, exist_ok=True)
    stand_dir.mkdir(parents=True, exist_ok=True)

    slot_scenarios = generate_slot_scenarios(configs)
    stand_scenarios = generate_stand_scenarios(configs)

    for sc in slot_scenarios:
        res = validate_committed_slots(configs[sc.airport_code], sc)
        if not res.is_valid:
            raise RuntimeError(f"Generated illegal committed slots in {sc.scenario_id}: {res.violations[:3]}")
        (slot_dir / f"{sc.scenario_id}.json").write_text(
            json.dumps(sc.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    for sc in stand_scenarios:
        witness = find_feasibility_witness(configs[sc.airport_code], sc)
        if witness is None:
            raise RuntimeError(f"Generated unsolvable stand scenario: {sc.scenario_id}")
        (stand_dir / f"{sc.scenario_id}.json").write_text(
            json.dumps(sc.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    return {"slot_scenarios": len(slot_scenarios), "stand_scenarios": len(stand_scenarios)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic Adani Airports replay scenarios.")
    parser.add_argument("--out", type=pathlib.Path, default=SCENARIOS_ROOT, help="Output directory")
    args = parser.parse_args()
    counts = write_all_scenarios(args.out)
    print(f"Generated {counts['slot_scenarios']} slot + {counts['stand_scenarios']} stand/gate scenarios in {args.out}")


if __name__ == "__main__":
    main()
