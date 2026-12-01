"""End-to-end tests for lean backend demo_service and Streamlit frontend syntax."""

from __future__ import annotations

import ast
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend import demo_service
from experiments.stand_gate_optimizer.solver import POLICY_KEYS


class DemoAppAndServiceTest(unittest.TestCase):
    """Verify lean Option A demo service, cross-airport safety, and Streamlit UI syntax."""

    def test_frontend_app_parses_cleanly(self) -> None:
        app_path = REPO_ROOT / "frontend" / "app.py"
        self.assertTrue(app_path.is_file())
        src = app_path.read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn_names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        for expected in (
            "main",
            "_render_stand_control_tower",
            "_render_cxo_animation_mode",
            "_show_verifiers_dialog",
        ):
            self.assertIn(expected, fn_names)
        # Two-tab Stand Disruption Recovery UI (Live Control Tower + CXO Animated Story), no Wave-1 / Demo 1 / code diff
        self.assertIn("st.tabs", src)
        self.assertNotIn("Demo 1", src)
        self.assertNotIn("diff_patch", src)
        self.assertNotIn("Wave-1", src)
        self.assertNotIn("_render_slot_control_tower", src)

    def test_slot_comparison_hero_and_weather_override(self) -> None:
        res = demo_service.run_slot_comparison("SLOT_HERO_01")
        self.assertTrue(res["gen0"]["validation"]["is_valid"])
        self.assertTrue(res["evolved"]["validation"]["is_valid"])
        self.assertGreater(
            res["evolved"]["metrics"]["slot_composite_score"],
            res["gen0"]["metrics"]["slot_composite_score"] + 15.0,
        )
        self.assertGreater(len(res["evolved"]["timeline"]), 5)

        # Weather capacity factor override works deterministically
        res_fog = demo_service.run_slot_comparison("SLOT_HERO_01", weather_override=0.80)
        self.assertTrue(res_fog["evolved"]["validation"]["is_valid"])
        self.assertLess(res_fog["limits"]["atm_60"], res["limits"]["atm_60"])

    def test_stand_comparison_hero_and_executive_brief_and_audit(self) -> None:
        res = demo_service.run_stand_comparison("STAND_HERO_01")
        self.assertFalse(res["disrupted_baseline"]["validation"]["is_valid"])
        self.assertGreaterEqual(res["disrupted_baseline"]["validation"]["hard_violation_count"], 4)

        for pk in POLICY_KEYS:
            self.assertTrue(res["gen0"]["policies"][pk]["validation"]["is_valid"])
            self.assertTrue(res["evolved"]["policies"][pk]["validation"]["is_valid"])

        self.assertGreater(
            res["evolved"]["bundle_scores"]["stand_composite_score"],
            res["gen0"]["bundle_scores"]["stand_composite_score"] + 10.0,
        )
        self.assertGreater(res["evolved"]["bundle_scores"]["pareto_diversity_score"], 20.0)

        brief = demo_service.build_executive_brief(res, "max_contact")
        self.assertIn("8/8 hard ICAO/MARS/AOG/swing safety gates PASSED", brief)
        self.assertIn("0 LLM runtime tokens", brief)

        rec = demo_service.build_release_audit_record("STAND_HERO_01", "max_contact", "L2_APPROVE_RELEASE", 0)
        self.assertEqual(rec["status"], "RELEASED_TO_FIDS_GHA")
        self.assertEqual(rec["hard_safety_violations"], 0)

    def test_cross_airport_benchmark_100pct_safe_on_nmia_and_csmia(self) -> None:
        bench = demo_service.run_cross_airport_benchmark()
        for code in ("NMIA", "CSMIA"):
            d = bench["airports"][code]
            self.assertEqual(d["slot_valid_pct"], 100.0)
            self.assertEqual(d["stand_valid_pct"], 100.0)
            self.assertGreater(d["slot_evolved_mean"], d["slot_gen0_mean"] + 10.0)
            self.assertGreater(d["stand_evolved_mean"], d["stand_gen0_mean"] + 15.0)

    def test_discovery_studio_loader_reads_live_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            art_root = pathlib.Path(tmp)
            slot_art = art_root / "slot_optimizer"
            slot_art.mkdir(parents=True)
            (slot_art / "slot_evolution_trace.json").write_text(
                json.dumps(
                    {
                        "experiment": {"seed_train_score": 15.96, "best_train_score": 38.31},
                        "lineage": [
                            {"step": 0, "feasible": True, "primary_score": 15.96, "best_so_far": 15.96, "insight": "seed"},
                            {"step": 1, "feasible": True, "primary_score": 38.31, "best_so_far": 38.31, "insight": "best"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (slot_art / "best_slot_diff.patch").write_text("--- a\n+++ b\n+improved\n", encoding="utf-8")
            (slot_art / "slot_boundary_audit.jsonl").write_text(
                json.dumps({"step": 1, "code_bytes_in": 12000, "score_bytes_out": 400, "scenarios_evaluated_locally": 14, "raw_scenario_bytes_egressed": 0, "primary_score": 38.31})
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.object(demo_service, "ARTIFACTS_ROOT", art_root):
                studio = demo_service.load_discovery_studio_data("slot_optimizer")
                self.assertTrue(studio["has_live_trace"])
                self.assertEqual(len(studio["lineage"]), 2)
                self.assertEqual(studio["total_raw_scenario_bytes_egressed"], 0)
                self.assertIn("+improved", studio["diff_patch"])

    def test_pure_llm_baseline_helpers_and_comparison_loader(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        import run_pure_llm_baseline as pllm

        # Prompt builders & code extraction work cleanly offline
        prompt_slot, seed_slot = pllm.build_oneshot_code_prompt("slot_optimizer")
        self.assertIn("Wave-1 Slot Feasibility", prompt_slot)
        extracted = pllm.extract_python_block("Here is code:\n```python\ndef solve_slot_scenario(config, scenario):\n    return None\n```\n")
        spliced = pllm.splice_into_evolve_block(seed_slot, extracted)
        self.assertIn("# EVOLVE-BLOCK-START\ndef solve_slot_scenario", spliced)
        self.assertTrue(spliced.rstrip().endswith("# EVOLVE-BLOCK-END"))

        # Dry-run checks pass cleanly with gemini-3.8-flash on global
        dry_stand = pllm.run_oneshot_code_experiment("stand_gate_optimizer", "sd-proj-382223", "global", "gemini-3.8-flash", dry_run=True)
        self.assertGreater(dry_stand["gen0_train_score"], 25.0)
        dry_direct = pllm.run_direct_hero_schedule_probe("sd-proj-382223", "global", "gemini-3.8-flash", dry_run=True)
        self.assertGreater(dry_direct["prompt_bytes_egressed_if_live"], 2000)

        # Comparison loader returns reality matrix + reads saved live Pure LLM artifacts
        with tempfile.TemporaryDirectory() as tmp:
            art_root = pathlib.Path(tmp)
            p_dir = art_root / "pure_llm_baseline"
            p_dir.mkdir(parents=True)
            (p_dir / "stand_oneshot_result.json").write_text(
                json.dumps(
                    {
                        "model": "gemini-2.5-flash",
                        "llm_generation_ms": 6200.0,
                        "splits": {
                            "train": {"feasible": False, "primary_score": None, "insight": "[tier2_safety_violation] MARS lock breach"},
                            "heldout": {"feasible": False, "primary_score": None, "insight": "[tier2_safety_violation] AOG overlap"},
                            "hero": {"feasible": True, "primary_score": 52.1, "insight": "PASS"},
                        },
                        "generated_code": "def solve_stand_scenario(config, scenario): ...",
                    }
                ),
                encoding="utf-8",
            )
            (p_dir / "stand_direct_llm_hero.json").write_text(
                json.dumps(
                    {
                        "model": "gemini-2.5-flash",
                        "latency_ms": 11400.0,
                        "raw_schedule_bytes_egressed": 9850,
                        "validation": {"is_valid": False, "hard_violation_count": 4, "violations": [{"gate": "mars_adjacency_lock", "entity_id": "FL_01", "message": "MARS breach"}]},
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.object(demo_service, "ARTIFACTS_ROOT", art_root):
                cmp_res = demo_service.load_pure_llm_comparison("stand_gate_optimizer")
                self.assertEqual(len(cmp_res["runtime_reality_matrix"]), 5)
                self.assertIn("4 hard violation(s) measured", cmp_res["runtime_reality_matrix"][0]["Pure LLM (Direct Schedule Prompting)"])
                self.assertIn("DISQUALIFIED on train, heldout", cmp_res["runtime_reality_matrix"][0]["Pure LLM Mode B (One-Shot Code)"])
                self.assertEqual(cmp_res["active_splits"]["hero"]["valid_count"], 1)


if __name__ == "__main__":
    unittest.main()
