"""Phase 1 unit tests: dual airport configs, schemas, 40-scenario generator & all hard safety gates."""

from __future__ import annotations

import pathlib
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from domain.scenario_generator import (
    find_feasibility_witness,
    generate_slot_scenarios,
    generate_stand_scenarios,
    write_all_scenarios,
)
from domain.schemas import (
    CommittedSlot,
    FlightTurnaround,
    SlotAlternative,
    SlotDecision,
    SlotPlan,
    SlotRequest,
    SlotScenario,
    StandAssignment,
    StandPlan,
    StandScenario,
    load_airport_config,
)
from domain.validators import (
    validate_airport_config,
    validate_committed_slots,
    validate_slot_plan,
    validate_stand_plan,
)


class AirportConfigTest(unittest.TestCase):
    """Validate NMIA and CSMIA Airport Config Packs."""

    def test_nmia_and_csmia_configs_valid(self) -> None:
        for code in ("NMIA", "CSMIA"):
            cfg = load_airport_config(code)
            res = validate_airport_config(cfg)
            self.assertTrue(res.is_valid, f"{code} invalid: {res.violations}")
            self.assertGreaterEqual(len(cfg.stands), 20)
            self.assertGreaterEqual(cfg.widebody_capable_count, 5)

    def test_transfer_time_penalizes_remote_bus(self) -> None:
        nmia = load_airport_config("NMIA")
        same_pier = nmia.transfer_time_min("S01", "S02")
        remote_transfer = nmia.transfer_time_min("S14", "R01")
        self.assertLess(same_pier, remote_transfer)
        self.assertGreaterEqual(remote_transfer, nmia.terminal.remote_bus_transfer_penalty_min)


class SlotValidatorGatesTest(unittest.TestCase):
    """Positive & negative tests for every hard gate in validate_slot_plan."""

    def setUp(self) -> None:
        self.nmia = load_airport_config("NMIA")
        self.base_req = SlotRequest(
            request_id="R1",
            airline="AI",
            flight_no_arr="AI-101",
            flight_no_dep="AI-102",
            request_type="AD_HOC",
            sector="INT",
            icao_code="E",
            pax_arr=260,
            pax_dep=260,
            requested_arr_min=400,
            requested_dep_min=485,
            min_turn_min=75,
            max_turn_min=120,
            max_acceptable_shift_min=45,
        )
        self.scenario = SlotScenario(
            scenario_id="S_TEST",
            airport_code="NMIA",
            split="train",
            title="Unit test slot scenario",
            description="",
            window_start_min=360,
            window_end_min=600,
            weather_capacity_factor=1.0,
            committed_slots=(
                CommittedSlot("C1", "6E", "6E-10", "6E-11", "DOM", "C", 170, 170, 390, 440),
            ),
            incoming_requests=(self.base_req,),
        )

    def test_valid_approved_slot_passes_all_gates(self) -> None:
        plan = SlotPlan(
            scenario_id="S_TEST",
            policy_name="test",
            decisions=(
                SlotDecision(
                    request_id="R1",
                    status="APPROVED",
                    assigned_arr_min=400,
                    assigned_dep_min=485,
                    alternatives=(
                        SlotAlternative(410, 495, 10, "Closest Time", "Clears peak runway window"),
                    ),
                ),
            ),
        )
        res = validate_slot_plan(self.nmia, self.scenario, plan)
        self.assertTrue(res.is_valid, res.violations)
        self.assertTrue(all(res.gate_summary.values()))

    def test_catches_curfew_violation(self) -> None:
        # NMIA curfew is [120, 165)
        curfew_req = SlotRequest(
            request_id="R_CURF",
            airline="6E",
            flight_no_arr="6E-90",
            flight_no_dep="6E-91",
            request_type="AD_HOC",
            sector="DOM",
            icao_code="C",
            pax_arr=160,
            pax_dep=160,
            requested_arr_min=130,
            requested_dep_min=180,
            min_turn_min=40,
            max_turn_min=80,
        )
        sc = SlotScenario(
            "S_CURF", "NMIA", "train", "", "", 60, 300, 1.0, (), (curfew_req,)
        )
        plan = SlotPlan("S_CURF", "test", (SlotDecision("R_CURF", "APPROVED", 130, 180),))
        res = validate_slot_plan(self.nmia, sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["curfew_compliance"])

    def test_catches_wake_turbulence_separation_violation(self) -> None:
        # Heavy (E) at 400 followed 1 min later by Narrowbody (C) at 401 -> needs >= 2 min
        narrow_req = SlotRequest(
            request_id="R_WAKE",
            airline="6E",
            flight_no_arr="6E-22",
            flight_no_dep="6E-23",
            request_type="AD_HOC",
            sector="DOM",
            icao_code="C",
            pax_arr=160,
            pax_dep=160,
            requested_arr_min=401,
            requested_dep_min=450,
            min_turn_min=40,
            max_turn_min=80,
        )
        sc = SlotScenario(
            "S_WAKE",
            "NMIA",
            "train",
            "",
            "",
            360,
            600,
            1.0,
            (CommittedSlot("C_HEAVY", "EK", "EK-1", "EK-2", "INT", "E", 280, 280, 400, 490),),
            (narrow_req,),
        )
        plan = SlotPlan("S_WAKE", "test", (SlotDecision("R_WAKE", "APPROVED", 401, 450),))
        res = validate_slot_plan(self.nmia, sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["wake_turbulence_separation"])

    def test_catches_15min_rolling_runway_cap(self) -> None:
        # Place 12 committed arrivals in [400, 412), then try adding 13th at 413
        committed = tuple(
            CommittedSlot(f"C{i}", "6E", f"6E-{i}", f"6E-{i+50}", "DOM", "C", 150, 150, 400 + i, 520 + i)
            for i in range(12)
        )
        req = SlotRequest(
            "R_CAP", "QP", "QP-1", "QP-2", "AD_HOC", "DOM", "C", 150, 150, 413, 535, 40, 150
        )
        sc = SlotScenario("S_CAP", "NMIA", "train", "", "", 360, 600, 1.0, committed, (req,))
        plan = SlotPlan("S_CAP", "test", (SlotDecision("R_CAP", "APPROVED", 413, 535),))
        res = validate_slot_plan(self.nmia, sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["runway_declared_capacity"])

    def test_catches_turnaround_and_shift_bounds(self) -> None:
        # Turnaround too short (50 < 75) and shift too large (+60 > 45)
        plan = SlotPlan("S_TEST", "test", (SlotDecision("R1", "SHIFTED", 460, 510),))
        res = validate_slot_plan(self.nmia, self.scenario, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["turnaround_and_shift_bounds"])

    def test_catches_terminal_pax_cap(self) -> None:
        # NMIA INT cap = 2400 pax/hr; 4 committed INT flights * 600 (300+300) = 2400 -> adding 1 more breaches
        committed = tuple(
            CommittedSlot(f"CI{i}", "EK", f"EK-{i}", f"EK-{i+10}", "INT", "E", 300, 300, 400 + i * 4, 480 + i * 4)
            for i in range(4)
        )
        # 4 arrivals in [400, 412] = 1200 pax; add 4 more arrivals/deps to breach 2400 in 60-min window
        committed2 = committed + tuple(
            CommittedSlot(f"CI2{i}", "SQ", f"SQ-{i}", f"SQ-{i+10}", "INT", "E", 300, 300, 420 + i * 4, 510 + i * 4)
            for i in range(4)
        )
        req = SlotRequest("R_PAX", "LH", "LH-1", "LH-2", "AD_HOC", "INT", "E", 300, 300, 440, 530, 75, 120)
        sc = SlotScenario("S_PAX", "NMIA", "train", "", "", 360, 600, 1.0, committed2, (req,))
        plan = SlotPlan("S_PAX", "test", (SlotDecision("R_PAX", "APPROVED", 440, 530),))
        res = validate_slot_plan(self.nmia, sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["terminal_pax_throughput"])


class StandValidatorGatesTest(unittest.TestCase):
    """Positive & negative tests for every hard ramp safety gate in validate_stand_plan."""

    def setUp(self) -> None:
        self.nmia = load_airport_config("NMIA")
        self.f1 = FlightTurnaround(
            "F1", "6E-1", "6E-2", "6E", "DOM", "C", 170, 170, "S01", "G01", 340, 400, 340, 400, is_locked=True
        )
        self.f2 = FlightTurnaround(
            "F2", "AI-1", "AI-2", "AI", "INT", "E", 280, 280, "S10", "G10", 390, 480, 390, 480, is_locked=False
        )
        self.f3 = FlightTurnaround(
            "F3", "QP-1", "QP-2", "QP", "DOM", "C", 175, 175, "S10A", "G10A", 410, 460, 410, 460, is_locked=False
        )
        self.sc = StandScenario(
            scenario_id="ST_TEST",
            airport_code="NMIA",
            split="train",
            title="Unit test stand scenario",
            description="",
            trigger_time_min=370,
            weather_alert_active=False,
            blocked_stands={"S14": ((370, 460),)},
            flights=(self.f1, self.f2, self.f3),
            events=(),
        )

    def test_valid_stand_plan_passes_all_gates(self) -> None:
        plan = StandPlan(
            "ST_TEST",
            "valid",
            (
                StandAssignment("F1", "S01", "G01"),
                StandAssignment("F2", "S10", "G10"),
                StandAssignment("F3", "S02", "G02"),
            ),
        )
        res = validate_stand_plan(self.nmia, self.sc, plan)
        self.assertTrue(res.is_valid, res.violations)
        self.assertTrue(all(res.gate_summary.values()))

    def test_catches_mars_adjacency_lock(self) -> None:
        # F2 on S10 (MARS widebody) + F3 on S10A (MARS narrowbody child) overlapping!
        plan = StandPlan(
            "ST_TEST",
            "mars_breach",
            (
                StandAssignment("F1", "S01", "G01"),
                StandAssignment("F2", "S10", "G10"),
                StandAssignment("F3", "S10A", "G10A"),
            ),
        )
        res = validate_stand_plan(self.nmia, self.sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["mars_adjacency_lock"])

    def test_catches_locked_flight_move_and_aog_block_and_icao_and_sector(self) -> None:
        # F1 locked moved S01->S02; F2 (INT, Code E) placed on S14 (blocked AOG); F3 (DOM) placed on S16A (INT-only)
        plan = StandPlan(
            "ST_TEST",
            "multi_breach",
            (
                StandAssignment("F1", "S02", "G02"),
                StandAssignment("F2", "S14", "G14"),
                StandAssignment("F3", "S16A", "G16A"),
            ),
        )
        res = validate_stand_plan(self.nmia, self.sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["locked_flight_freeze"])
        self.assertFalse(res.gate_summary["blocked_stand_respect"])
        self.assertFalse(res.gate_summary["sector_segregation"])

        # Also test ICAO wingspan breach (Code E on Code C stand S03)
        plan2 = StandPlan(
            "ST_TEST",
            "icao_breach",
            (
                StandAssignment("F1", "S01", "G01"),
                StandAssignment("F2", "S03", "G03"),
                StandAssignment("F3", "S02", "G02"),
            ),
        )
        res2 = validate_stand_plan(self.nmia, self.sc, plan2)
        self.assertFalse(res2.is_valid)
        self.assertFalse(res2.gate_summary["icao_wingspan_fit"])

    def test_catches_swing_sector_changeover_buffer_and_validates_tow(self) -> None:
        # S10 is SWING. F2 (INT, 390-480) followed by F3_late (DOM, 495-540 -> gap=15m < 20m widebody/swing buffer)
        f3_late = FlightTurnaround(
            "F3", "QP-1", "QP-2", "QP", "DOM", "C", 175, 175, "S02", "G02", 495, 540, 495, 540, is_locked=False
        )
        sc = StandScenario("ST_BUF", "NMIA", "train", "", "", 370, False, {}, (self.f1, self.f2, f3_late), ())
        plan = StandPlan(
            "ST_BUF",
            "buf_breach",
            (
                StandAssignment("F1", "S01", "G01"),
                StandAssignment("F2", "S10", "G10"),
                StandAssignment("F3", "S10", "G10"),
            ),
        )
        res = validate_stand_plan(self.nmia, sc, plan)
        self.assertFalse(res.is_valid)
        self.assertFalse(res.gate_summary["stand_overlap_and_buffers"])

        # Valid split-stay tow on F2 (eibt=390, eobt=480 -> tow at 420..440 to R04) frees S10 at 420 -> valid!
        tow_plan = StandPlan(
            "ST_BUF",
            "tow_ok",
            (
                StandAssignment("F1", "S01", "G01"),
                StandAssignment("F2", "S10", "G10", requires_tow=True, tow_to_stand_id="R04", tow_start_min=420),
                StandAssignment("F3", "S10", "G10"),
            ),
        )
        res_tow = validate_stand_plan(self.nmia, sc, tow_plan)
        self.assertTrue(res_tow.is_valid, res_tow.violations)


class ScenarioGeneratorTest(unittest.TestCase):
    """Verify deterministic generation, splits, legality, and hero scenario fidelity."""

    def test_generates_40_deterministic_scenarios(self) -> None:
        configs = {"NMIA": load_airport_config("NMIA"), "CSMIA": load_airport_config("CSMIA")}
        slot_a = generate_slot_scenarios(configs)
        slot_b = generate_slot_scenarios(configs)
        stand_a = generate_stand_scenarios(configs)
        stand_b = generate_stand_scenarios(configs)

        self.assertEqual(len(slot_a), 20)
        self.assertEqual(len(stand_a), 20)
        self.assertEqual([s.to_dict() for s in slot_a], [s.to_dict() for s in slot_b])
        self.assertEqual([s.to_dict() for s in stand_a], [s.to_dict() for s in stand_b])

        # Verify split distribution (1 hero + 14 train + 5 heldout each)
        for suite in (slot_a, stand_a):
            splits = [s.split for s in suite]
            self.assertEqual(splits.count("hero"), 1)
            self.assertEqual(splits.count("train"), 14)
            self.assertEqual(splits.count("heldout"), 5)
            airports = {s.airport_code for s in suite}
            self.assertEqual(airports, {"NMIA", "CSMIA"})

        # Verify every SlotScenario committed baseline is 100% legal
        for sc in slot_a:
            res = validate_committed_slots(configs[sc.airport_code], sc)
            self.assertTrue(res.is_valid, f"{sc.scenario_id} committed slots invalid: {res.violations}")

        # Verify every StandScenario (20/20) is provably solvable under all 8 hard safety gates
        for sc in stand_a:
            witness = find_feasibility_witness(configs[sc.airport_code], sc)
            self.assertIsNotNone(witness, f"{sc.scenario_id} is not provably feasible")

        # Verify Hero Stand scenario has real conflicts in unmodified 00:00 baseline
        hero_stand = stand_a[0]
        self.assertEqual(hero_stand.scenario_id, "STAND_HERO_01")
        self.assertEqual(hero_stand.linked_slot_scenario_id, "SLOT_HERO_01")
        self.assertIn("S14", hero_stand.blocked_stands)
        unmodified_plan = StandPlan(
            scenario_id=hero_stand.scenario_id,
            policy_name="unmodified_00_00",
            assignments=tuple(
                StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id) for f in hero_stand.flights
            ),
        )
        hero_res = validate_stand_plan(configs["NMIA"], hero_stand, unmodified_plan)
        self.assertFalse(hero_res.is_valid, "Hero 06:10 baseline must exhibit disruptions needing healing")
        self.assertGreaterEqual(hero_res.hard_violation_count, 4)

    def test_write_all_scenarios_to_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp)
            counts = write_all_scenarios(out)
            self.assertEqual(counts, {"slot_scenarios": 20, "stand_scenarios": 20})
            self.assertEqual(len(list((out / "slot").glob("*.json"))), 20)
            self.assertEqual(len(list((out / "stand_gate").glob("*.json"))), 20)


if __name__ == "__main__":
    unittest.main()
