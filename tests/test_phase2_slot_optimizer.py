"""Phase 2 tests: Wave-1 Slot Feasibility seed solver, 3-tier evaluator, AST guard & runner."""

from __future__ import annotations

import json
import pathlib
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from experiments.slot_optimizer import evaluator
import run_slot_evolution


class Phase2SlotOptimizerTest(unittest.TestCase):
    """Verify Gen-0 baseline, 3-tier anti-reward-hacking evaluator, and AlphaEvolve payloads."""

    def setUp(self) -> None:
        self.seed_path = REPO_ROOT / "experiments" / "slot_optimizer" / "solver.py"
        self.seed_code = self.seed_path.read_text(encoding="utf-8")

    def test_evolve_block_markers_strict_column_zero(self) -> None:
        run_slot_evolution.validate_evolve_block_markers(self.seed_code, "solver.py")
        from domain.schemas import load_airport_config
        from experiments.slot_optimizer import solver as slot_solver

        hero = evaluator.load_slot_scenarios(split="hero")[0]
        lim = slot_solver.extract_capacity_limits(load_airport_config(hero.airport_code), hero)
        self.assertGreater(lim["dom_pax_per_hour"], 0)
        self.assertGreater(lim["atm_60"], 0)

    def test_gen0_baseline_passes_all_splits_under_latency_budget(self) -> None:
        scores_by_split = {}
        for split in ("train", "heldout", "hero"):
            res = evaluator.evaluate_candidate_files_isolated({"solver.py": self.seed_code}, split=split)
            score = run_slot_evolution.extract_primary_score(res)
            self.assertIsNotNone(score, f"Gen-0 failed on {split}: {res}")
            self.assertGreaterEqual(score, 0.0)
            self.assertLess(score, 60.0, "Gen-0 should leave large headroom for AlphaEvolve discovery")
            all_scores = run_slot_evolution.extract_all_scores(res)
            p95_ms = -(all_scores["neg_p95_latency_ms"] or -999.0)
            self.assertLessEqual(p95_ms, evaluator.P95_LATENCY_LIMIT_MS)
            scores_by_split[split] = score
        # Train baseline should accept a non-trivial subset while leaving huge room to evolve
        self.assertGreater(scores_by_split["train"], 10.0)

    def test_ast_guard_blocks_forbidden_imports_and_builtins(self) -> None:
        bad_import = self.seed_code.replace(
            "# EVOLVE-BLOCK-START\n",
            "# EVOLVE-BLOCK-START\nimport os\n",
        )
        res = evaluator.evaluate_candidate_files_isolated({"solver.py": bad_import}, split="hero")
        self.assertIsNone(run_slot_evolution.extract_primary_score(res))
        self.assertIn("Forbidden import", run_slot_evolution.extract_first_insight(res))

        bad_random = self.seed_code.replace(
            "# EVOLVE-BLOCK-START\n",
            "# EVOLVE-BLOCK-START\nimport random\n",
        )
        res_rnd = evaluator.evaluate_candidate_files_isolated({"solver.py": bad_random}, split="hero")
        self.assertIsNone(run_slot_evolution.extract_primary_score(res_rnd))

        bad_eval = self.seed_code.replace(
            "decisions: List[SlotDecision] = []",
            "decisions: List[SlotDecision] = eval('[]')",
        )
        res_ev = evaluator.evaluate_candidate_files_isolated({"solver.py": bad_eval}, split="hero")
        self.assertIsNone(run_slot_evolution.extract_primary_score(res_ev))
        self.assertIn("Forbidden builtin", run_slot_evolution.extract_first_insight(res_ev))

    def test_tamper_outside_evolve_block_rejected(self) -> None:
        tampered = "# hacked outer header\n" + self.seed_code
        res = evaluator.evaluate_candidate_files_isolated({"solver.py": tampered}, split="hero")
        self.assertIsNone(run_slot_evolution.extract_primary_score(res))
        self.assertIn("outside # EVOLVE-BLOCK", run_slot_evolution.extract_first_insight(res))

    def test_tier2_rejects_infeasible_approve_all_candidate(self) -> None:
        prefix = self.seed_code.split("\n# EVOLVE-BLOCK-START\n")[0]
        naive_bad = prefix + (
            "\n# EVOLVE-BLOCK-START\n"
            "def solve_slot_scenario(config: AirportConfig, scenario: SlotScenario) -> SlotPlan:\n"
            "    decs = tuple(\n"
            "        SlotDecision(r.request_id, 'APPROVED', r.requested_arr_min, r.requested_dep_min)\n"
            "        for r in scenario.incoming_requests\n"
            "    )\n"
            "    return SlotPlan(scenario.scenario_id, 'bad_approve_all', decs)\n"
            "# EVOLVE-BLOCK-END\n"
        )
        res = evaluator.evaluate_candidate_files_isolated({"solver.py": naive_bad}, split="hero")
        self.assertIsNone(run_slot_evolution.extract_primary_score(res))
        self.assertIn("tier2_safety_violation", run_slot_evolution.extract_first_insight(res))

    def test_improved_bidirectional_candidate_beats_gen0(self) -> None:
        # Verify monotonic gradient: finer bidirectional search + 3 distinct alternatives beats Gen-0!
        prefix = self.seed_code.split("\n# EVOLVE-BLOCK-START\n")[0]
        better_body = (
            "\n# EVOLVE-BLOCK-START\n"
            "def solve_slot_scenario(config: AirportConfig, scenario: SlotScenario) -> SlotPlan:\n"
            "    base_flights = committed_to_tuples(scenario)\n"
            "    active_flights: List[FlightTuple] = list(base_flights)\n"
            "    dec_by_id: Dict[str, SlotDecision] = {}\n"
            "    ordered = sorted(\n"
            "        scenario.incoming_requests,\n"
            "        key=lambda r: (-r.priority_weight, -1 if is_heavy(r.icao_code) else 0, r.requested_arr_min),\n"
            "    )\n"
            "    for req in ordered:\n"
            "        req_blocks = check_candidate_slot(config, scenario, active_flights, req, req.requested_arr_min, req.requested_dep_min)\n"
            "        if not req_blocks:\n"
            "            active_flights.append((req.request_id, req.sector, req.icao_code, req.requested_arr_min, req.requested_dep_min, req.pax_arr, req.pax_dep))\n"
            "            dec_by_id[req.request_id] = SlotDecision(req.request_id, 'APPROVED', req.requested_arr_min, req.requested_dep_min, (), (), 'Approved at requested time.')\n"
            "            continue\n"
            "        chosen: Optional[Tuple[int, int]] = None\n"
            "        alts: List[SlotAlternative] = []\n"
            "        labels = ('Closest Time', 'Zero Apron Contention', 'Peak-Smoothed')\n"
            "        deltas = []\n"
            "        for step in range(2, req.max_acceptable_shift_min + 1, 2):\n"
            "            deltas.append(step)\n"
            "            deltas.append(-step)\n"
            "        for delta in deltas:\n"
            "            ca = req.requested_arr_min + delta\n"
            "            cd = req.requested_dep_min + delta\n"
            "            if chosen is None and not check_candidate_slot(config, scenario, active_flights, req, ca, cd):\n"
            "                chosen = (ca, cd)\n"
            "            if len(alts) < 3 and all(abs(ca - a.arr_min) >= 6 for a in alts):\n"
            "                if not check_candidate_slot(config, scenario, base_flights, req, ca, cd):\n"
            "                    alts.append(SlotAlternative(ca, cd, abs(delta), labels[len(alts)], f'Shifted {delta:+d}m to clear {req_blocks[0]}'))\n"
            "            if chosen is not None and len(alts) >= 3:\n"
            "                break\n"
            "        if chosen is not None:\n"
            "            ca, cd = chosen\n"
            "            active_flights.append((req.request_id, req.sector, req.icao_code, ca, cd, req.pax_arr, req.pax_dep))\n"
            "            dec_by_id[req.request_id] = SlotDecision(req.request_id, 'SHIFTED', ca, cd, tuple(req_blocks), tuple(alts), 'Re-timed cleanly.')\n"
            "        else:\n"
            "            dec_by_id[req.request_id] = SlotDecision(req.request_id, 'REJECTED', None, None, tuple(req_blocks), tuple(alts), 'Rejected.')\n"
            "    return SlotPlan(scenario.scenario_id, 'probe_better', tuple(dec_by_id[r.request_id] for r in scenario.incoming_requests))\n"
            "# EVOLVE-BLOCK-END\n"
        )
        better_code = prefix + better_body
        base_res = evaluator.evaluate_candidate_files_isolated({"solver.py": self.seed_code}, split="hero")
        better_res = evaluator.evaluate_candidate_files_isolated({"solver.py": better_code}, split="hero")
        base_score = run_slot_evolution.extract_primary_score(base_res)
        better_score = run_slot_evolution.extract_primary_score(better_res)
        self.assertIsNotNone(base_score)
        self.assertIsNotNone(better_score)
        self.assertGreater(better_score, base_score + 5.0)

    def test_experiment_payload_contains_zero_raw_scenarios(self) -> None:
        seed_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": self.seed_code}, split="hero")
        exp_cfg, init_prog = run_slot_evolution.build_experiment_payloads(
            max_programs=10, concurrency=2, model_spec=None, seed_eval=seed_eval
        )
        self.assertEqual(exp_cfg["run_settings"]["max_programs"], 11)
        prob_text = (REPO_ROOT / "experiments" / "slot_optimizer" / "problem_description.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(prob_text), 4900, "problem_description.md must fit without truncation")
        payload_blob = json.dumps(init_prog)
        self.assertNotIn("SLOT_HERO_01", payload_blob)
        self.assertNotIn("SLOT_TRAIN_01", payload_blob)


if __name__ == "__main__":
    unittest.main()
