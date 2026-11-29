"""3-Tier Deterministic AlphaEvolve Evaluator for Wave-1 Slot Feasibility Optimizer.

Architecture:
  - Tier 1 (Validation & Anti-Reward-Hacking):
      * Strict AST check (blocks forbidden modules & dynamic/reflection builtins)
      * Immutable outer-code tamper check (only `# EVOLVE-BLOCK` region may differ)
      * Isolated subprocess execution with wall-clock timeout
      * Determinism check (double execution on scenario 0 must produce identical output)
      * Latency gate (p95 solve time <= 500 ms per scenario)
  - Tier 2 (Hard Safety Verification — 100% pass mandatory):
      * Audits every scenario via immutable `domain.validators.validate_slot_plan`
        (all 8 hard gates: completeness, turnaround/shift bounds, curfew, 60m &
        15m runway caps, wake separation, Dom/Int terminal pax/hr, Hall-matching
        apron/MARS envelope, individual alternative feasibility).
      * Any single violation returns `score=None` with diagnostic `insights`.
  - Tier 3 (Multi-Objective Pareto Scoring — 0 to 100 scale):
      * 40% Weighted Acceptance Rate (priority-weighted)
      * 25% Schedule Displacement Efficiency
      * 20% Downstream Apron & MARS Headroom Score
      * 15% Top-3 Workable Alternative Diversity & Reasoning Score

CLI-compatible (`--program-dir`, `--output-file`) AND importable directly by
`scripts/run_slot_evolution.py`.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

EXP_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXP_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from domain.scenario_generator import SCENARIOS_ROOT, generate_slot_scenarios, write_all_scenarios
from domain.schemas import AirportConfig, SlotPlan, SlotScenario, load_airport_config
from domain.validators import validate_slot_plan

PRIMARY_METRIC = "slot_composite_score"
ALL_METRICS = (
    PRIMARY_METRIC,
    "weighted_acceptance_rate",
    "neg_mean_displacement_min",
    "apron_mars_headroom_score",
    "alternative_diversity_score",
    "neg_p95_latency_ms",
)

P95_LATENCY_LIMIT_MS = 500.0
SUITE_TIMEOUT_SEC = 30

ALLOWED_IMPORTS = frozenset(
    {
        "__future__",
        "bisect",
        "collections",
        "copy",
        "dataclasses",
        "functools",
        "heapq",
        "itertools",
        "math",
        "operator",
        "typing",
        "domain",
        "domain.schemas",
        "domain.validators",
    }
)

FORBIDDEN_CALL_NAMES = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "breakpoint",
        "input",
    }
)

FORBIDDEN_ATTR_NAMES = frozenset({"_getframe", "__subclasses__", "__builtins__", "__globals__", "__code__"})


def _format_evaluation(
    scores_map: Dict[str, Optional[float]],
    insights: Sequence[Tuple[str, str]],
) -> Dict[str, Any]:
    sanitized: Dict[str, Optional[float]] = {}
    for k in ALL_METRICS:
        v = scores_map.get(k)
        if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
            sanitized[k] = None
        else:
            sanitized[k] = round(float(v), 6)

    return {
        "scores": {"scores": [{"metric": m, "score": sanitized.get(m)} for m in ALL_METRICS]},
        "insights": {"insights": [{"label": lbl, "text": txt[:1000]} for lbl, txt in insights]},
    }


def _fail_eval(label: str, message: str) -> Dict[str, Any]:
    return _format_evaluation({m: None for m in ALL_METRICS}, [(label, message)])


def _strip_evolve_block(source: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (prefix_outside_block, suffix_outside_block), or (None, None) if markers invalid."""
    lines = source.splitlines()
    starts = [i for i, ln in enumerate(lines) if ln == "# EVOLVE-BLOCK-START"]
    ends = [i for i, ln in enumerate(lines) if ln == "# EVOLVE-BLOCK-END"]
    if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0] + 1:
        return None, None
    prefix = "\n".join(lines[: starts[0]]).strip()
    suffix = "\n".join(lines[ends[0] + 1 :]).strip()
    return prefix, suffix


def check_ast_and_boundary(candidate_code: str, reference_seed_code: Optional[str] = None) -> Optional[str]:
    """Tier-1 static AST anti-reward-hacking & immutable-boundary verification."""
    if not candidate_code.strip():
        return "Candidate solver.py is empty."
    try:
        tree = ast.parse(candidate_code)
    except SyntaxError as exc:
        return f"SyntaxError at line {exc.lineno}: {exc.msg}"

    # Verify EVOLVE-BLOCK markers & immutable outer code untouched
    cand_pre, cand_suf = _strip_evolve_block(candidate_code)
    if cand_pre is None:
        return "Missing or malformed column-0 # EVOLVE-BLOCK-START / # EVOLVE-BLOCK-END markers."
    if reference_seed_code is not None:
        ref_pre, ref_suf = _strip_evolve_block(reference_seed_code)
        if cand_pre != ref_pre or cand_suf != ref_suf:
            return "Immutable code outside # EVOLVE-BLOCK markers was modified."

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if alias.name not in ALLOWED_IMPORTS and root_mod not in ALLOWED_IMPORTS:
                    return f"Forbidden import: '{alias.name}' (pure deterministic stdlib + domain only)."
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root_mod = mod.split(".")[0]
            if mod not in ALLOWED_IMPORTS and root_mod not in ALLOWED_IMPORTS:
                return f"Forbidden import-from: '{mod}'."
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALL_NAMES:
                return f"Forbidden builtin call: '{node.func.id}()'."
        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTR_NAMES:
                return f"Forbidden reflection attribute access: '.{node.attr}'."
    return None


def load_slot_scenarios(split: str = "train", scenarios_root: Optional[Path] = None) -> List[SlotScenario]:
    """Load slot scenarios for `train`, `heldout`, `hero`, or `all`."""
    root = scenarios_root or SCENARIOS_ROOT
    slot_dir = root / "slot"
    if not slot_dir.exists() or len(list(slot_dir.glob("*.json"))) < 20:
        write_all_scenarios(root)

    loaded: List[SlotScenario] = []
    for path in sorted(slot_dir.glob("*.json")):
        sc = SlotScenario.from_dict(json.loads(path.read_text(encoding="utf-8")))
        if split == "all" or sc.split == split:
            loaded.append(sc)
    return loaded


def score_slot_plan(
    config: AirportConfig,
    scenario: SlotScenario,
    plan: SlotPlan,
) -> Dict[str, float]:
    """Compute Tier-3 normalized metrics for a verified-valid SlotPlan."""
    from experiments.slot_optimizer.solver import committed_to_tuples, compute_assigned_apron_margin

    dec_map = plan.decision_map

    total_weight = sum(r.priority_weight for r in scenario.incoming_requests) or 1.0
    earned_weight = 0.0
    weighted_disp_eff = 0.0
    displacements: List[float] = []
    alt_scores: List[float] = []

    base_flights = committed_to_tuples(scenario)
    assigned_flights = []

    for req in scenario.incoming_requests:
        dec = dec_map[req.request_id]
        if dec.status == "APPROVED":
            earned_weight += req.priority_weight * 1.0
            weighted_disp_eff += req.priority_weight * 1.0
            displacements.append(0.0)
            assigned_flights.append(
                (req.request_id, req.sector, req.icao_code, req.requested_arr_min, req.requested_dep_min, req.pax_arr, req.pax_dep)
            )
        elif dec.status == "SHIFTED" and dec.assigned_arr_min is not None and dec.assigned_dep_min is not None:
            earned_weight += req.priority_weight * 0.92
            disp = float(max(abs(dec.assigned_arr_min - req.requested_arr_min), abs(dec.assigned_dep_min - req.requested_dep_min)))
            displacements.append(disp)
            eff = max(0.0, 1.0 - disp / max(1.0, float(req.max_acceptable_shift_min)))
            weighted_disp_eff += req.priority_weight * eff
            assigned_flights.append(
                (req.request_id, req.sector, req.icao_code, dec.assigned_arr_min, dec.assigned_dep_min, req.pax_arr, req.pax_dep)
            )
        # Evaluate alternative quality & diversity for non-APPROVED requests
        if dec.status in ("SHIFTED", "REJECTED"):
            distinct_arrs: List[int] = []
            distinct_labels: set[str] = set()
            for alt in dec.alternatives:
                if all(abs(alt.arr_min - prev) >= 5 for prev in distinct_arrs):
                    distinct_arrs.append(alt.arr_min)
                distinct_labels.add(alt.label.strip().lower())
            count_part = min(1.0, len(distinct_arrs) / 3.0)
            label_part = min(1.0, len(distinct_labels) / 3.0)
            alt_scores.append(0.70 * count_part + 0.30 * label_part)

    final_flights = base_flights + assigned_flights
    weighted_acceptance_pct = 100.0 * (earned_weight / total_weight)
    mean_disp = sum(displacements) / len(displacements) if displacements else 45.0
    disp_eff_pct = 100.0 * (weighted_disp_eff / total_weight)
    accept_frac = len(assigned_flights) / max(1.0, float(len(scenario.incoming_requests)))
    raw_apron_margin = compute_assigned_apron_margin(config, final_flights, assigned_flights)
    apron_headroom_pct = 100.0 * raw_apron_margin * (0.45 + 0.55 * accept_frac)
    alt_div_pct = 100.0 * (sum(alt_scores) / len(alt_scores)) if alt_scores else 100.0

    composite = (
        0.40 * weighted_acceptance_pct
        + 0.25 * disp_eff_pct
        + 0.20 * apron_headroom_pct
        + 0.15 * alt_div_pct
    )

    return {
        "slot_composite_score": composite,
        "weighted_acceptance_rate": weighted_acceptance_pct,
        "mean_displacement_min": mean_disp,
        "apron_mars_headroom_score": apron_headroom_pct,
        "alternative_diversity_score": alt_div_pct,
    }


def _evaluate_in_process(
    candidate_path: Path,
    split: str = "train",
    scenarios_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Execute Tier-1, Tier-2, and Tier-3 checks in the current (isolated) process."""
    seed_path = EXP_DIR / "solver.py"
    reference_seed = seed_path.read_text(encoding="utf-8") if seed_path.is_file() else None
    code = candidate_path.read_text(encoding="utf-8")

    # Tier 1A: Static AST + boundary check
    ast_err = check_ast_and_boundary(code, reference_seed)
    if ast_err is not None:
        return _fail_eval("tier1_validation", ast_err)

    # Tier 1B: Compile & load solve_slot_scenario
    namespace: Dict[str, Any] = {}
    try:
        exec(compile(code, str(candidate_path), "exec"), namespace)
    except Exception as exc:
        return _fail_eval("tier1_validation", f"Import/exec error: {type(exc).__name__}: {exc}")

    solve_fn = namespace.get("solve_slot_scenario")
    if not callable(solve_fn):
        return _fail_eval("tier1_validation", "Missing callable `solve_slot_scenario(config, scenario)`")

    scenarios = load_slot_scenarios(split=split, scenarios_root=scenarios_root)
    if not scenarios:
        return _fail_eval("tier1_validation", f"No slot scenarios found for split '{split}'")

    configs = {"NMIA": load_airport_config("NMIA"), "CSMIA": load_airport_config("CSMIA")}

    # Tier 1C: Determinism double-run check on scenario 0
    try:
        sc0 = scenarios[0]
        p0_a = solve_fn(configs[sc0.airport_code], sc0)
        p0_b = solve_fn(configs[sc0.airport_code], sc0)
        if not isinstance(p0_a, SlotPlan) or not isinstance(p0_b, SlotPlan):
            return _fail_eval("tier1_validation", f"Expected SlotPlan return type, got {type(p0_a).__name__}")
        if p0_a.to_dict() != p0_b.to_dict():
            return _fail_eval("tier1_validation", "Non-deterministic solver output detected across repeated runs.")
    except Exception as exc:
        return _fail_eval("tier1_validation", f"Runtime error on determinism probe: {type(exc).__name__}: {exc}")

    # Tier 2 + Tier 3 across all scenarios in split
    per_sc_metrics: List[Dict[str, float]] = []
    latencies_ms: List[float] = []
    worst_case_idx = 0
    worst_case_wx = 1.0
    worst_sc_score = 101.0

    for idx, sc in enumerate(scenarios, start=1):
        cfg = configs[sc.airport_code]
        t0 = time.perf_counter()
        try:
            plan = solve_fn(cfg, sc)
        except Exception as exc:
            return _fail_eval("tier1_runtime", f"Exception on case #{idx}: {type(exc).__name__}: {exc}")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        if not isinstance(plan, SlotPlan):
            return _fail_eval("tier1_validation", f"Case #{idx}: returned {type(plan).__name__}, expected SlotPlan")

        # Tier 2: Hard safety verification (100% pass mandatory)
        val = validate_slot_plan(cfg, sc, plan)
        if not val.is_valid:
            failed_gates = [g for g, ok in val.gate_summary.items() if not ok]
            return _fail_eval(
                "tier2_safety_violation",
                (
                    f"Case #{idx} (weather_factor={sc.weather_capacity_factor:.2f}) failed "
                    f"{val.hard_violation_count} hard check(s) on gates {failed_gates}."
                ),
            )

        # Tier 3: Multi-objective scoring
        m = score_slot_plan(cfg, sc, plan)
        per_sc_metrics.append(m)
        if m["slot_composite_score"] < worst_sc_score:
            worst_sc_score = m["slot_composite_score"]
            worst_case_idx = idx
            worst_case_wx = sc.weather_capacity_factor

    latencies_ms.sort()
    p95_idx = min(len(latencies_ms) - 1, int(math.ceil(0.95 * len(latencies_ms))) - 1)
    p95_ms = latencies_ms[p95_idx]

    if p95_ms > P95_LATENCY_LIMIT_MS:
        return _fail_eval(
            "tier1_latency_budget",
            f"p95 solve latency {p95_ms:.1f}ms exceeded {P95_LATENCY_LIMIT_MS:.0f}ms hard real-time budget.",
        )

    n = float(len(per_sc_metrics))
    mean_comp = sum(x["slot_composite_score"] for x in per_sc_metrics) / n
    mean_acc = sum(x["weighted_acceptance_rate"] for x in per_sc_metrics) / n
    mean_disp = sum(x["mean_displacement_min"] for x in per_sc_metrics) / n
    mean_headroom = sum(x["apron_mars_headroom_score"] for x in per_sc_metrics) / n
    mean_alt = sum(x["alternative_diversity_score"] for x in per_sc_metrics) / n

    scores_map: Dict[str, Optional[float]] = {
        PRIMARY_METRIC: mean_comp,
        "weighted_acceptance_rate": mean_acc,
        "neg_mean_displacement_min": -mean_disp,
        "apron_mars_headroom_score": mean_headroom,
        "alternative_diversity_score": mean_alt,
        "neg_p95_latency_ms": -p95_ms,
    }
    insights = [
        (
            "summary",
            (
                f"PASS {len(scenarios)}/{len(scenarios)} ({split}): composite={mean_comp:.2f}/100 | "
                f"accept={mean_acc:.1f}% | mean_shift={mean_disp:.1f}m | "
                f"apron_headroom={mean_headroom:.1f}% | alt_diversity={mean_alt:.1f}% | p95={p95_ms:.1f}ms"
            ),
        ),
        (
            "bottleneck",
            (
                f"Lowest-scoring case: case #{worst_case_idx} (weather_factor={worst_case_wx:.2f}, "
                f"composite={worst_sc_score:.2f}/100). Focus improvements on fast minute-array pre-filtering, "
                "bidirectional shifts, turnaround elasticity, priority packing, and 3 distinct Pareto alternatives."
            ),
        ),
    ]
    return _format_evaluation(scores_map, insights)


def evaluate_candidate_files_isolated(
    files_map: Dict[str, str],
    split: str = "train",
    scenarios_root: Optional[Path] = None,
    timeout_sec: int = SUITE_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """Evaluate candidate source code inside an isolated temp-dir subprocess."""
    solver_code = files_map.get("solver.py") or files_map.get("initial_program.py") or ""
    if not solver_code:
        return _fail_eval("tier1_validation", "Candidate payload missing `solver.py`.")

    # Fast pre-check before spawning subprocess
    seed_path = EXP_DIR / "solver.py"
    ref_seed = seed_path.read_text(encoding="utf-8") if seed_path.is_file() else None
    pre_err = check_ast_and_boundary(solver_code, ref_seed)
    if pre_err is not None:
        return _fail_eval("tier1_validation", pre_err)

    with tempfile.TemporaryDirectory(prefix="ae_slot_eval_") as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "solver.py").write_text(solver_code, encoding="utf-8")
        out_file = tmp_path / "eval_out.json"
        cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--program-dir",
            str(tmp_path),
            "--output-file",
            str(out_file),
            "--split",
            split,
        ]
        if scenarios_root is not None:
            cmd.extend(["--scenarios-root", str(scenarios_root)])

        env = os.environ.copy()
        env["PYTHONPATH"] = str(REPO_ROOT)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return _fail_eval("tier1_timeout", f"Candidate evaluation timed out after {timeout_sec}s.")

        if out_file.is_file():
            try:
                return json.loads(out_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                return _fail_eval("tier1_internal", f"Malformed evaluator JSON: {exc}")

        stderr_tail = (proc.stderr or proc.stdout or "").strip()[-400:]
        return _fail_eval("tier1_crash", f"Isolated evaluator exited {proc.returncode}: {stderr_tail}")


def main() -> int:
    parser = argparse.ArgumentParser(description="3-tier deterministic evaluator for Slot Feasibility Optimizer.")
    parser.add_argument("--program-dir", required=True, help="Directory containing solver.py or initial_program.py")
    parser.add_argument("--output-file", required=True, help="Destination JSON file for evaluation result")
    parser.add_argument("--split", default="train", choices=("train", "heldout", "hero", "all"))
    parser.add_argument("--scenarios-root", type=Path, default=None)
    args = parser.parse_args()

    prog_dir = Path(args.program_dir)
    cand_path = prog_dir / "solver.py"
    if not cand_path.is_file():
        cand_path = prog_dir / "initial_program.py"

    if hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(TimeoutError("Suite timeout")))
        signal.alarm(max(5, SUITE_TIMEOUT_SEC - 2))

    try:
        if not cand_path.is_file():
            result = _fail_eval("tier1_validation", f"No solver.py found in {prog_dir}")
        else:
            result = _evaluate_in_process(cand_path, split=args.split, scenarios_root=args.scenarios_root)
    except TimeoutError:
        result = _fail_eval("tier1_timeout", f"Exceeded {SUITE_TIMEOUT_SEC}s wall-clock alarm.")
    finally:
        if hasattr(signal, "SIGALRM"):
            signal.alarm(0)

    Path(args.output_file).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
