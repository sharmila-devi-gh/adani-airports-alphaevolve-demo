"""Phase 3 tests: Close-Behind Stand & Gate seed solver, 3-tier Pareto evaluator & runner."""

from __future__ import annotations

import json
import pathlib
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from domain.schemas import load_airport_config
from experiments.stand_gate_optimizer import evaluator, solver as stand_solver
import run_stand_evolution


class Phase3StandGateOptimizerTest(unittest.TestCase):
    """Verify Gen-0 Stand baseline, 3-tier safety/Pareto evaluator, AST guard, and payloads."""

    def setUp(self) -> None:
        self.seed_path = REPO_ROOT / "experiments" / "stand_gate_optimizer" / "solver.py"
        self.seed_code = self.seed_path.read_text(encoding="utf-8")

    def test_evolve_block_markers_schema_helper_and_prompt_limit(self) -> None:
        run_stand_evolution.validate_evolve_block_markers(self.seed_code, "solver.py")
        rules = stand_solver.extract_stand_rules(load_airport_config("NMIA"))
        self.assertGreater(rules["stand_buffer_standard_min"], 0)
        self.assertGreater(rules["mars_lock_buffer_min"], 0)
        prob_text = (REPO_ROOT / "experiments" / "stand_gate_optimizer" / "problem_description.md").read_text(
            encoding="utf-8"
        )
        self.assertLessEqual(len(prob_text), 4900, "problem_description.md must fit without truncation")

    def test_gen0_baseline_passes_all_splits_under_latency_budget(self) -> None:
        for split in ("train", "heldout", "hero"):
            res = evaluator.evaluate_candidate_files_isolated({"solver.py": self.seed_code}, split=split)
            score = run_stand_evolution.extract_primary_score(res)
            self.assertIsNotNone(score, f"Gen-0 failed on {split}: {res}")
            self.assertGreater(score, 25.0)
            self.assertLess(score, 65.0, "Gen-0 should leave large headroom for AlphaEvolve discovery")
            all_scores = run_stand_evolution.extract_all_scores(res)
            self.assertEqual(all_scores["pareto_diversity_score"], 0.0)
            p95_ms = -(all_scores["neg_p95_latency_ms"] or -999.0)
            self.assertLessEqual(p95_ms, evaluator.P95_LATENCY_LIMIT_MS)

    def test_ast_guard_blocks_forbidden_imports_and_builtins(self) -> None:
        for bad_snippet, expected in (
            ("import os\n", "Forbidden import"),
            ("import random\n", "Forbidden import"),
        ):
            bad_code = self.seed_code.replace("# EVOLVE-BLOCK-START\n", f"# EVOLVE-BLOCK-START\n{bad_snippet}")
            res = evaluator.evaluate_candidate_files_isolated({"solver.py": bad_code}, split="hero")
            self.assertIsNone(run_stand_evolution.extract_primary_score(res))
            self.assertIn(expected, run_stand_evolution.extract_first_insight(res))

        bad_getattr = self.seed_code.replace(
            "ordered_assignments = _greedy_pass(remote_first=True)",
            "ordered_assignments = getattr(scenario, 'flights')",
        )
        res_ga = evaluator.evaluate_candidate_files_isolated({"solver.py": bad_getattr}, split="hero")
        self.assertIsNone(run_stand_evolution.extract_primary_score(res_ga))
        self.assertIn("Forbidden builtin", run_stand_evolution.extract_first_insight(res_ga))

    def test_tamper_outside_evolve_block_rejected(self) -> None:
        tampered = "# hacked outer header\n" + self.seed_code
        res = evaluator.evaluate_candidate_files_isolated({"solver.py": tampered}, split="hero")
        self.assertIsNone(run_stand_evolution.extract_primary_score(res))
        self.assertIn("outside EVOLVE-BLOCK", run_stand_evolution.extract_first_insight(res))

    def test_tier2_rejects_infeasible_disrupted_baseline_plan(self) -> None:
        prefix = self.seed_code.split("\n# EVOLVE-BLOCK-START\n")[0]
        bad_body = (
            "\n# EVOLVE-BLOCK-START\n"
            "def solve_stand_scenario(config: AirportConfig, scenario: StandScenario) -> Dict[str, StandPlan]:\n"
            "    asgns = tuple(StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id) for f in scenario.flights)\n"
            "    return {k: StandPlan(scenario.scenario_id, k, asgns) for k in POLICY_KEYS}\n"
            "# EVOLVE-BLOCK-END\n"
        )
        res = evaluator.evaluate_candidate_files_isolated({"solver.py": prefix + bad_body}, split="hero")
        self.assertIsNone(run_stand_evolution.extract_primary_score(res))
        self.assertIn("tier2_safety_violation", run_stand_evolution.extract_first_insight(res))

    def test_pareto_specialized_candidate_beats_gen0_strongly(self) -> None:
        prefix = self.seed_code.split("\n# EVOLVE-BLOCK-START\n")[0]
        better_body = (
            "\n# EVOLVE-BLOCK-START\n"
            "def solve_stand_scenario(config: AirportConfig, scenario: StandScenario) -> Dict[str, StandPlan]:\n"
            "    unlocked = sorted(\n"
            "        (f for f in scenario.flights if not f.is_locked),\n"
            "        key=lambda f: (-ICAO_RANK[f.icao_code], 0 if f.sector == 'INT' else 1, -1 if f.is_vip else 0, f.eibt_min, f.flight_id),\n"
            "    )\n"
            "    def _min_slack(st: StandSpec, f: FlightTurnaround, occs: Dict[str, List[OccTuple]]) -> float:\n"
            "        best_gap = 60.0\n"
            "        for o_s, o_e, _, _, _ in occs.get(st.stand_id, ()):\n"
            "            gap = (f.eibt_min - o_e) if f.eibt_min >= o_e else (o_s - f.eobt_min)\n"
            "            best_gap = min(best_gap, float(gap))\n"
            "        return best_gap\n"
            "    def _build(mode: str) -> StandPlan:\n"
            "        occs: Dict[str, List[OccTuple]] = defaultdict(list)\n"
            "        asgn: Dict[str, StandAssignment] = {}\n"
            "        for f in scenario.flights:\n"
            "            if f.is_locked:\n"
            "                asgn[f.flight_id] = StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id, reason='Locked')\n"
            "                occs[f.baseline_stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))\n"
            "        for f in unlocked:\n"
            "            prefs = config.airline_pier_preferences.get(f.airline, ())\n"
            "            def _key(s: StandSpec) -> Tuple[Any, ...]:\n"
            "                if mode == 'max_contact':\n"
            "                    return (0 if s.is_contact else 1, 0 if (f.is_vip and s.vip_capable) else 1, 0 if s.pier in prefs else 1, 0 if s.sector == f.sector else 1, ICAO_RANK[s.max_icao_code], 0 if (is_heavy(f.icao_code) and s.mars_role == 'WIDEBODY') else (1 if not is_heavy(f.icao_code) and s.mars_role != 'WIDEBODY' else 2), len(occs.get(s.stand_id, ())), s.stand_id)\n"
            "                if mode == 'min_disruption':\n"
            "                    return (0 if s.stand_id == f.baseline_stand_id else 1, 0 if s.is_contact else 1, 0 if s.sector == f.sector else 1, ICAO_RANK[s.max_icao_code], len(occs.get(s.stand_id, ())), s.stand_id)\n"
            "                return (-min(35.0, _min_slack(s, f, occs)), len(occs.get(s.stand_id, ())), 0 if s.is_contact else 1, 0 if s.sector == f.sector else 1, ICAO_RANK[s.max_icao_code], s.stand_id)\n"
            "            chosen = None\n"
            "            for st in sorted(config.stands, key=_key):\n"
            "                if is_leg_feasible(config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, occs):\n"
            "                    chosen = st\n"
            "                    break\n"
            "            if chosen is None:\n"
            "                return _build_fallback(mode)\n"
            "            asgn[f.flight_id] = StandAssignment(f.flight_id, chosen.stand_id, chosen.gate_id, reason=mode)\n"
            "            occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))\n"
            "        return StandPlan(scenario.scenario_id, f'probe_{mode}', tuple(asgn[f.flight_id] for f in scenario.flights))\n"
            "    def _build_fallback(mode: str) -> StandPlan:\n"
            "        occs: Dict[str, List[OccTuple]] = defaultdict(list)\n"
            "        asgn: Dict[str, StandAssignment] = {}\n"
            "        for f in scenario.flights:\n"
            "            if f.is_locked:\n"
            "                asgn[f.flight_id] = StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id, reason='Locked')\n"
            "                occs[f.baseline_stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))\n"
            "        for f in unlocked:\n"
            "            cands = sorted(config.stands, key=lambda s: (0 if s.is_contact else 1, 0 if s.sector == f.sector else 1, ICAO_RANK[s.max_icao_code], 0 if (is_heavy(f.icao_code) and s.mars_role == 'WIDEBODY') else (1 if not is_heavy(f.icao_code) and s.mars_role != 'WIDEBODY' else 2), len(occs.get(s.stand_id, ())), s.stand_id))\n"
            "            chosen = next(st for st in cands if is_leg_feasible(config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, occs))\n"
            "            asgn[f.flight_id] = StandAssignment(f.flight_id, chosen.stand_id, chosen.gate_id, reason=mode)\n"
            "            occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))\n"
            "        return StandPlan(scenario.scenario_id, f'probe_{mode}', tuple(asgn[f.flight_id] for f in scenario.flights))\n"
            "    return {k: _build(k) for k in POLICY_KEYS}\n"
            "# EVOLVE-BLOCK-END\n"
        )
        better_code = prefix + better_body
        for sp in ("hero", "train"):
            base_res = evaluator.evaluate_candidate_files_isolated({"solver.py": self.seed_code}, split=sp)
            better_res = evaluator.evaluate_candidate_files_isolated({"solver.py": better_code}, split=sp)
            base_score = run_stand_evolution.extract_primary_score(base_res)
            better_score = run_stand_evolution.extract_primary_score(better_res)
            self.assertIsNotNone(base_score)
            self.assertIsNotNone(better_score, f"Probe candidate failed on {sp}: {better_res}")
            self.assertGreater(better_score, base_score + 15.0)
            better_all = run_stand_evolution.extract_all_scores(better_res)
            self.assertGreater(better_all["pareto_diversity_score"] or 0.0, 20.0)

    def test_experiment_payload_contains_zero_raw_scenarios(self) -> None:
        seed_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": self.seed_code}, split="hero")
        exp_cfg, init_prog = run_stand_evolution.build_experiment_payloads(
            max_programs=20, concurrency=4, model_spec=None, seed_eval=seed_eval
        )
        self.assertEqual(exp_cfg["run_settings"]["max_programs"], 21)
        payload_blob = json.dumps(init_prog) + json.dumps(exp_cfg)
        self.assertNotIn("STAND_HERO_01", payload_blob)
        self.assertNotIn("STAND_TRAIN_01", payload_blob)
        self.assertNotIn("AI_612", payload_blob)


if __name__ == "__main__":
    unittest.main()
