#!/usr/bin/env python3
"""Client-Side AlphaEvolve Controller for Experiment #2: Close-Behind Stand & Gate Optimizer.

Target GCP Project : sd-proj-382223
Target Engine      : adani-airports-alphaevolve-engine (global)

Usage:
  1. Offline dry run (zero GCP calls; verifies markers, evaluator, baseline, hero diff):
       python3 scripts/run_stand_evolution.py --dry-run

  2. Live 5-program smoke test on sd-proj-382223:
       python3 scripts/run_stand_evolution.py --smoke

  3. Full Close-Behind Stand & Gate evolution run (20 programs, ~4-6 min):
       python3 scripts/run_stand_evolution.py --max-programs 20 --concurrency 4
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
EXP_DIR = REPO_ROOT / "experiments" / "stand_gate_optimizer"
ARTIFACTS_DIR = REPO_ROOT / "artifacts" / "stand_gate_optimizer"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from alphaevolve_client import AlphaEvolveAPIError, AlphaEvolveRestClient
from domain.schemas import StandAssignment, StandPlan, load_airport_config
from domain.validators import validate_stand_plan
from experiments.stand_gate_optimizer import evaluator
from experiments.stand_gate_optimizer.solver import POLICY_KEYS, compute_plan_kpis


def validate_evolve_block_markers(source_text: str, filename: str = "solver.py") -> None:
    """Verify strict column-0 AlphaEvolve EVOLVE-BLOCK marker syntax."""
    lines = source_text.splitlines()
    starts = [i for i, ln in enumerate(lines) if "EVOLVE-BLOCK-START" in ln]
    ends = [i for i, ln in enumerate(lines) if "EVOLVE-BLOCK-END" in ln]
    if len(starts) != 1 or len(ends) != 1:
        raise ValueError(f"{filename}: expected 1 EVOLVE-BLOCK pair, got {len(starts)}/{len(ends)}")
    s_idx, e_idx = starts[0], ends[0]
    if lines[s_idx] != "# EVOLVE-BLOCK-START":
        raise ValueError(f"{filename}:{s_idx + 1}: marker must be exact column-0 '# EVOLVE-BLOCK-START'")
    if lines[e_idx] != "# EVOLVE-BLOCK-END":
        raise ValueError(f"{filename}:{e_idx + 1}: marker must be exact column-0 '# EVOLVE-BLOCK-END'")
    if e_idx <= s_idx + 1:
        raise ValueError(f"{filename}:{s_idx + 1}: EVOLVE-BLOCK cannot be empty")
    if not lines[s_idx + 1].strip():
        raise ValueError(f"{filename}:{s_idx + 2}: no blank line allowed immediately after EVOLVE-BLOCK-START")


def parse_models_spec(model_spec: str) -> List[Dict[str, Any]]:
    models: List[Dict[str, Any]] = []
    for raw in model_spec.replace(",", ";").split(";"):
        item = raw.strip()
        if not item:
            continue
        if ":" in item:
            name, w = item.split(":", 1)
            models.append({"name": name.strip(), "weight": float(w.strip())})
        else:
            models.append({"name": item})
    return models


def extract_primary_score(eval_dict: Dict[str, Any], metric: str = evaluator.PRIMARY_METRIC) -> Optional[float]:
    for entry in eval_dict.get("scores", {}).get("scores", []):
        if entry.get("metric") == metric:
            val = entry.get("score")
            return float(val) if val is not None else None
    return None


def extract_all_scores(eval_dict: Dict[str, Any]) -> Dict[str, Optional[float]]:
    return {
        str(e["metric"]): (float(e["score"]) if e.get("score") is not None else None)
        for e in eval_dict.get("scores", {}).get("scores", [])
    }


def extract_first_insight(eval_dict: Dict[str, Any]) -> str:
    ins = eval_dict.get("insights", {}).get("insights", [])
    if not ins:
        return ""
    return f"[{ins[0].get('label', '')}] {ins[0].get('text', '')}"


def build_experiment_payloads(
    max_programs: int,
    concurrency: int,
    model_spec: Optional[str],
    seed_eval: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Construct AlphaEvolve ExperimentConfig + InitialProgram payloads (zero data egress)."""
    solver_code = (EXP_DIR / "solver.py").read_text(encoding="utf-8")
    validate_evolve_block_markers(solver_code, "solver.py")
    problem_desc = (EXP_DIR / "problem_description.md").read_text(encoding="utf-8").strip()
    if len(problem_desc) > 4900:
        problem_desc = problem_desc[:4900]

    gen_settings: Dict[str, Any] = {"include_full_program_in_prompt": True}
    if model_spec:
        gen_settings["models"] = parse_models_spec(model_spec)

    exp_config: Dict[str, Any] = {
        "title": "Adani Airports Close-Behind Stand & Gate Allocation Optimizer",
        "problem_description": problem_desc,
        "program_language": "python",
        "run_settings": {
            "max_programs": max_programs + 1,
            "concurrency": concurrency,
            "max_duration": "7200s",
            "idle_timeout": "3600s",
        },
        "generation_settings": gen_settings,
        "evolution_settings": {
            "parent_sampling_config": {
                "pareto_sampling_config": {
                    "pareto_sampling_probability": 0.35,
                }
            }
        },
    }

    initial_program: Dict[str, Any] = {
        "content": {"files": [{"path": "solver.py", "content": solver_code}]},
        "evaluation": seed_eval,
    }
    return exp_config, initial_program


def write_privacy_audit_row(
    audit_path: Path,
    candidate_id: str,
    step: int,
    code_bytes_in: int,
    eval_result: Dict[str, Any],
    eval_elapsed_ms: float,
    num_scenarios: int = 14,
) -> None:
    row = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "step": step,
        "candidate_id": candidate_id,
        "direction_in": "candidate_python_source_code_only",
        "code_bytes_in": code_bytes_in,
        "direction_out": "scalar_scores_and_diagnostics_only",
        "score_bytes_out": len(json.dumps(eval_result).encode("utf-8")),
        "scenarios_evaluated_locally": num_scenarios,
        "raw_scenario_bytes_egressed": 0,
        "eval_elapsed_ms": round(eval_elapsed_ms, 1),
        "primary_score": extract_primary_score(eval_result),
    }
    with audit_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def export_hero_comparison(seed_code: str, best_code: str, out_path: Path) -> None:
    """Run Disrupted Baseline, Gen-0, and Best solver on STAND_HERO_01 for Aviio Gantt UI."""
    hero_list = evaluator.load_stand_scenarios(split="hero")
    if not hero_list:
        return
    hero_sc = hero_list[0]
    cfg = load_airport_config(hero_sc.airport_code)

    disrupted_plan = StandPlan(
        scenario_id=hero_sc.scenario_id,
        policy_name="disrupted_baseline",
        assignments=tuple(
            StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id, reason="Pre-disruption baseline")
            for f in hero_sc.flights
        ),
    )
    disrupted_val = validate_stand_plan(cfg, hero_sc, disrupted_plan)

    def _run_code(code_str: str) -> Dict[str, Any]:
        ns: Dict[str, Any] = {}
        exec(compile(code_str, "stand_solver.py", "exec"), ns)
        t0 = time.perf_counter()
        plans = ns["solve_stand_scenario"](cfg, hero_sc)
        ms = (time.perf_counter() - t0) * 1000.0
        bundle_scores = evaluator.score_stand_bundle(cfg, hero_sc, plans)
        per_policy = {}
        for pk in POLICY_KEYS:
            pl = plans[pk]
            val = validate_stand_plan(cfg, hero_sc, pl)
            kpis = compute_plan_kpis(cfg, hero_sc, pl)
            per_policy[pk] = {
                "policy_name": pl.policy_name,
                "is_valid": val.is_valid,
                "hard_violation_count": val.hard_violation_count,
                "kpis": {k: round(v, 3) for k, v in kpis.items()},
                "plan": pl.to_dict(),
            }
        return {
            "latency_ms": round(ms, 2),
            "bundle_metrics": {k: round(v, 3) for k, v in bundle_scores.items()},
            "policies": per_policy,
        }

    payload = {
        "scenario_id": hero_sc.scenario_id,
        "airport_code": hero_sc.airport_code,
        "title": hero_sc.title,
        "disrupted_baseline": {
            "hard_violation_count": disrupted_val.hard_violation_count,
            "violations": [v.message for v in disrupted_val.violations],
            "gate_summary": disrupted_val.gate_summary,
            "plan": disrupted_plan.to_dict(),
        },
        "baseline_gen0": _run_code(seed_code),
        "evolved": _run_code(best_code),
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def save_artifacts(
    best_code: str,
    seed_code: str,
    lineage: List[Dict[str, Any]],
    experiment_meta: Dict[str, Any],
) -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS_DIR / "baseline_stand_solver.py").write_text(seed_code, encoding="utf-8")
    (ARTIFACTS_DIR / "evolved_stand_solver.py").write_text(best_code, encoding="utf-8")

    diff_lines = list(
        difflib.unified_diff(
            seed_code.splitlines(keepends=True),
            best_code.splitlines(keepends=True),
            fromfile="experiments/stand_gate_optimizer/solver.py (Gen-0 Baseline)",
            tofile="artifacts/stand_gate_optimizer/evolved_stand_solver.py (AlphaEvolve Winner)",
        )
    )
    (ARTIFACTS_DIR / "best_stand_diff.patch").write_text("".join(diff_lines), encoding="utf-8")
    (ARTIFACTS_DIR / "stand_evolution_trace.json").write_text(
        json.dumps({"experiment": experiment_meta, "lineage": lineage}, indent=2) + "\n",
        encoding="utf-8",
    )
    export_hero_comparison(seed_code, best_code, ARTIFACTS_DIR / "hero_stand_comparison.json")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run AlphaEvolve Experiment #2 (Close-Behind Stand & Gate Optimizer).")
    parser.add_argument("--project-id", default=os.environ.get("GCP_PROJECT_ID", "sd-proj-382223"))
    parser.add_argument("--engine-id", default=os.environ.get("AE_ENGINE_ID", "adani-airports-alphaevolve-engine"))
    parser.add_argument("--location", default=os.environ.get("AE_LOCATION", "global"))
    parser.add_argument(
        "--model",
        default="",
        help="Optional model or weighted mixture (leave empty to use AlphaEvolve GA API default)",
    )
    parser.add_argument("--max-programs", type=int, default=20, help="Candidate programs to evaluate (default: 20)")
    parser.add_argument("--concurrency", type=int, default=4, help="Parallel generation concurrency")
    parser.add_argument("--poll-interval", type=float, default=5.0, help="Seconds between acquirePrograms polls")
    parser.add_argument("--smoke", action="store_true", help="Quick 5-program live smoke test")
    parser.add_argument("--dry-run", action="store_true", help="Offline baseline & payload check (zero GCP calls)")
    args = parser.parse_args()

    if args.smoke:
        args.max_programs = 5
        args.concurrency = 2

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    seed_code = (EXP_DIR / "solver.py").read_text(encoding="utf-8")

    print("=" * 78)
    print("EXPERIMENT #2: Adani Airports Close-Behind Stand & Gate Optimizer (AlphaEvolve)")
    print("=" * 78)
    print(f"Target Project : {args.project_id}")
    print(f"Target Engine  : {args.engine_id} ({args.location})")
    print(f"Model Mixture  : {args.model or 'API default (latest GA Gemini)'}")
    print(f"Max Programs   : {args.max_programs} (concurrency={args.concurrency})")
    print()

    # 1. Baseline Gen-0 evaluation across train, heldout, and hero
    print("[1/4] Evaluating Gen-0 seed solver locally across private synthetic Stand/Gate scenarios...")
    t0 = time.perf_counter()
    seed_train_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": seed_code}, split="train")
    seed_ms = (time.perf_counter() - t0) * 1000.0
    seed_train_score = extract_primary_score(seed_train_eval)
    if seed_train_score is None:
        print("FATAL: Gen-0 seed failed train evaluation:", extract_first_insight(seed_train_eval))
        return 1

    seed_held_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": seed_code}, split="heldout")
    seed_hero_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": seed_code}, split="hero")
    seed_held_score = extract_primary_score(seed_held_eval)
    seed_hero_score = extract_primary_score(seed_hero_eval)

    print(f"  Gen-0 Train   (14 sc) : {seed_train_score:.2f}/100 ({seed_ms:.0f} ms total)")
    print(f"  Gen-0 Heldout ( 5 sc) : {seed_held_score:.2f}/100")
    print(f"  Gen-0 Hero    ( 1 sc) : {seed_hero_score:.2f}/100")
    print(f"  Train Insight         : {extract_first_insight(seed_train_eval)}")
    print(f"  Hero  Insight         : {extract_first_insight(seed_hero_eval)}")

    exp_config, initial_program = build_experiment_payloads(
        max_programs=args.max_programs,
        concurrency=args.concurrency,
        model_spec=args.model or None,
        seed_eval=seed_train_eval,
    )

    if args.dry_run:
        export_hero_comparison(seed_code, seed_code, ARTIFACTS_DIR / "hero_stand_comparison.json")
        print("\n[DRY-RUN] Verified EVOLVE-BLOCK markers, 3-tier evaluator, AST guard, and API payload schema.")
        print(f"[DRY-RUN] Seed payload size (code ONLY, 0 scenario bytes): {len(json.dumps(initial_program))} bytes")
        print(f"[DRY-RUN] Wrote baseline hero snapshot to {ARTIFACTS_DIR / 'hero_stand_comparison.json'}")
        print("[DRY-RUN] PASSED! Run with `--smoke` or `--max-programs 20` on Cloudtop to run live AlphaEvolve.")
        return 0

    # 2. Live AlphaEvolve session & experiment creation
    audit_path = ARTIFACTS_DIR / "stand_boundary_audit.jsonl"
    if audit_path.exists():
        audit_path.unlink()

    client = AlphaEvolveRestClient(
        project_id=args.project_id,
        engine_id=args.engine_id,
        location=args.location,
    )

    print("\n[2/4] Creating Discovery Engine session & AlphaEvolve experiment...")
    try:
        session_name = client.create_session()
        print(f"  Session    : {session_name}")
        exp_resp = client.create_experiment(session_name, exp_config)
        experiment_name = exp_resp["name"]
        print(f"  Experiment : {experiment_name}")
        init_resp = client.create_initial_program(experiment_name, initial_program)
        init_prog_name = init_resp.get("name", "seed-0")
        print(f"  Seed Prog  : {init_prog_name}")
        client.start_experiment(experiment_name)
        print("  State      : RUNNING")
    except AlphaEvolveAPIError as exc:
        print(f"\nERROR contacting AlphaEvolve API: {exc}")
        return 2

    lineage: List[Dict[str, Any]] = [
        {
            "step": 0,
            "program_name": init_prog_name,
            "parent_programs": [],
            "feasible": True,
            "primary_score": seed_train_score,
            "best_so_far": seed_train_score,
            "scores": extract_all_scores(seed_train_eval),
            "insight": extract_first_insight(seed_train_eval),
        }
    ]
    write_privacy_audit_row(audit_path, init_prog_name, 0, len(seed_code.encode("utf-8")), seed_train_eval, seed_ms)

    best_score = seed_train_score
    best_code = seed_code
    best_program_name = init_prog_name
    evaluated_count = 0
    empty_polls = 0
    max_empty_polls = 80

    experiment_meta: Dict[str, Any] = {
        "experiment_key": "stand_gate_optimizer",
        "project_id": args.project_id,
        "engine_id": args.engine_id,
        "location": args.location,
        "model": args.model or "api_default",
        "session_name": session_name,
        "experiment_name": experiment_name,
        "initial_program_name": init_prog_name,
        "seed_train_score": seed_train_score,
        "seed_heldout_score": seed_held_score,
        "seed_hero_score": seed_hero_score,
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    save_artifacts(best_code, seed_code, lineage, experiment_meta)

    # 3. Client-side evolutionary loop
    print(f"\n[3/4] Running client-side evolutionary loop (target: {args.max_programs} programs; Ctrl-C stops cleanly)...")
    try:
        while evaluated_count < args.max_programs:
            desired = min(args.concurrency, args.max_programs - evaluated_count)
            try:
                programs = client.acquire_programs(experiment_name, desired_programs_count=desired)
            except AlphaEvolveAPIError as exc:
                if "FAILED_PRECONDITION" in str(exc):
                    exp_state = client.get_experiment(experiment_name).get("state")
                    print(f"  Experiment state={exp_state}; attempting auto-resume...")
                    if exp_state == "PAUSED":
                        client.resume_experiment(experiment_name)
                        continue
                    if exp_state in ("COMPLETED", "FAILED"):
                        break
                raise

            if not programs:
                empty_polls += 1
                exp_obj = client.get_experiment(experiment_name)
                exp_state = exp_obj.get("state")
                print(f"  [poll {empty_polls}] Waiting for candidates (state={exp_state})...")
                if exp_state in ("COMPLETED", "FAILED") or empty_polls >= max_empty_polls:
                    break
                time.sleep(args.poll_interval)
                continue

            empty_polls = 0
            submissions: List[Dict[str, Any]] = []
            for prog in programs:
                evaluated_count += 1
                prog_name = prog["name"]
                short_id = prog_name.rsplit("/", 1)[-1]
                lock_token = prog.get("lockToken") or prog.get("lock_token") or ""
                files_list = prog.get("content", {}).get("files", [])
                files_map = {f["path"]: f["content"] for f in files_list if "path" in f and "content" in f}
                cand_code = files_map.get("solver.py", "")
                code_bytes = sum(len(v.encode("utf-8")) for v in files_map.values())

                t_eval = time.perf_counter()
                eval_res = evaluator.evaluate_candidate_files_isolated(files_map, split="train")
                eval_ms = (time.perf_counter() - t_eval) * 1000.0
                cand_score = extract_primary_score(eval_res)

                is_new_best = cand_score is not None and cand_score > best_score
                if is_new_best and cand_code:
                    best_score = cand_score
                    best_code = cand_code
                    best_program_name = prog_name

                tag = (
                    f"NEW BEST {cand_score:.2f} (+{cand_score - seed_train_score:.2f})"
                    if is_new_best
                    else (f"FEASIBLE {cand_score:.2f}" if cand_score is not None else "DISQUALIFIED (score=None)")
                )
                print(f"  [{evaluated_count:02d}/{args.max_programs}] {short_id}: {tag} [{eval_ms:.0f}ms]")
                if cand_score is None:
                    print(f"      -> Feedback: {extract_first_insight(eval_res)[:160]}")

                write_privacy_audit_row(audit_path, prog_name, evaluated_count, code_bytes, eval_res, eval_ms)
                lineage.append(
                    {
                        "step": evaluated_count,
                        "program_name": prog_name,
                        "parent_programs": prog.get("parentPrograms", prog.get("parent_programs", [])),
                        "feasible": cand_score is not None,
                        "primary_score": cand_score,
                        "best_so_far": best_score,
                        "scores": extract_all_scores(eval_res),
                        "insight": extract_first_insight(eval_res),
                    }
                )
                submissions.append({"program": prog_name, "lock_token": lock_token, "evaluation": eval_res})

            for sub in submissions:
                client.submit_program_evaluations(experiment_name, [sub])
            experiment_meta["best_program_name"] = best_program_name
            experiment_meta["best_train_score"] = best_score
            experiment_meta["evaluated_count"] = evaluated_count
            save_artifacts(best_code, seed_code, lineage, experiment_meta)
    except KeyboardInterrupt:
        print(f"\n  [INTERRUPTED] Stopping cleanly after {evaluated_count} programs; auditing best-so-far...")
        experiment_meta["stopped_early"] = True

    # 4. Final Held-out & Hero Verification
    print("\n[4/4] Auditing winning evolved Stand & Gate solver on unseen held-out & hero scenarios...")
    held_best_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": best_code}, split="heldout")
    hero_best_eval = evaluator.evaluate_candidate_files_isolated({"solver.py": best_code}, split="hero")
    held_best_score = extract_primary_score(held_best_eval)
    hero_best_score = extract_primary_score(hero_best_eval)

    experiment_meta["best_heldout_score"] = held_best_score
    experiment_meta["best_hero_score"] = hero_best_score
    experiment_meta["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    experiment_meta["train_lift_pts"] = round(best_score - seed_train_score, 2)
    if held_best_score is not None and seed_held_score is not None:
        experiment_meta["heldout_lift_pts"] = round(held_best_score - seed_held_score, 2)
    if hero_best_score is not None and seed_hero_score is not None:
        experiment_meta["hero_lift_pts"] = round(hero_best_score - seed_hero_score, 2)

    save_artifacts(best_code, seed_code, lineage, experiment_meta)
    print("\n" + "=" * 78)
    print("STAND & GATE EVOLUTION COMPLETE — SUMMARY")
    print("=" * 78)
    print(f"  Train   : Gen-0 {seed_train_score:.2f} -> AlphaEvolve {best_score:.2f} ({best_score - seed_train_score:+.2f} pts)")
    if held_best_score is not None and seed_held_score is not None:
        print(f"  Heldout : Gen-0 {seed_held_score:.2f} -> AlphaEvolve {held_best_score:.2f} ({held_best_score - seed_held_score:+.2f} pts)")
    if hero_best_score is not None and seed_hero_score is not None:
        print(f"  Hero    : Gen-0 {seed_hero_score:.2f} -> AlphaEvolve {hero_best_score:.2f} ({hero_best_score - seed_hero_score:+.2f} pts)")
    print(f"  Outputs : {ARTIFACTS_DIR}")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
