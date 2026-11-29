"""3-Tier Deterministic AlphaEvolve Evaluator for Close-Behind Stand & Gate Optimizer.

Architecture:
  - Tier 1 (Validation & Anti-Reward-Hacking):
      * Strict AST check (blocks forbidden modules & dynamic/reflection builtins)
      * Immutable outer-code tamper check (only EVOLVE-BLOCK region may differ)
      * Isolated subprocess execution with wall-clock timeout
      * Return contract check: Dict[str, StandPlan] with all 3 Pareto policy keys
      * Determinism double-run check on scenario 0
      * Real-time latency gate (p95 <= 500 ms across all 3 plans combined)
  - Tier 2 (Hard Ramp Safety Verification — 100% pass mandatory on ALL 3 policies):
      * Audits every policy on every scenario via immutable `domain.validators.validate_stand_plan`
        (all 8 hard gates: completeness/gate match, locked flight freeze, blocked/AOG stands,
        ICAO wingspan fit, Dom/Int sector segregation, overlap + standard/widebody/swing buffers,
        MARS adjacency locks, split-stay tow validity).
      * Any single violation returns `score=None` with anonymized diagnostic `insights`.
  - Tier 3 (Multi-Objective Pareto Scoring — 0 to 100 scale):
      * 60% Average balanced quality across all 3 Pareto policies
      * 30% Policy specialization excellence (10% each on Max Contact, Min Disruption, Weather Resilience)
      * 10% Genuine non-dominated Pareto diversity across the 3 policies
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

from domain.scenario_generator import SCENARIOS_ROOT, write_all_scenarios
from domain.schemas import AirportConfig, StandPlan, StandScenario, load_airport_config
from domain.validators import validate_stand_plan
from experiments.stand_gate_optimizer.solver import (
    POLICY_KEYS,
    compute_pareto_diversity,
    compute_plan_kpis,
)

PRIMARY_METRIC = "stand_composite_score"
ALL_METRICS = (
    PRIMARY_METRIC,
    "max_contact_share_pct",
    "min_disruption_stability",
    "weather_resilience_score",
    "connect_and_vip_score",
    "pareto_diversity_score",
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

    cand_pre, cand_suf = _strip_evolve_block(candidate_code)
    if cand_pre is None:
        return "Missing or malformed column-0 EVOLVE-BLOCK markers."
    if reference_seed_code is not None:
        ref_pre, ref_suf = _strip_evolve_block(reference_seed_code)
        if cand_pre != ref_pre or cand_suf != ref_suf:
            return "Immutable code outside EVOLVE-BLOCK markers was modified."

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


def load_stand_scenarios(split: str = "train", scenarios_root: Optional[Path] = None) -> List[StandScenario]:
    """Load stand/gate scenarios for `train`, `heldout`, `hero`, or `all`."""
    root = scenarios_root or SCENARIOS_ROOT
    stand_dir = root / "stand_gate"
    if not stand_dir.exists() or len(list(stand_dir.glob("*.json"))) < 20:
        write_all_scenarios(root)

    loaded: List[StandScenario] = []
    for path in sorted(stand_dir.glob("*.json")):
        sc = StandScenario.from_dict(json.loads(path.read_text(encoding="utf-8")))
        if split == "all" or sc.split == split:
            loaded.append(sc)
    return loaded


def score_stand_bundle(
    config: AirportConfig,
    scenario: StandScenario,
    plans: Dict[str, StandPlan],
) -> Dict[str, float]:
    """Compute Tier-3 composite & per-axis Pareto metrics for a verified-valid 3-policy bundle."""
    kpis = {pk: compute_plan_kpis(config, scenario, plans[pk]) for pk in POLICY_KEYS}
    mean_balanced = sum(kpis[pk]["balanced_score"] for pk in POLICY_KEYS) / float(len(POLICY_KEYS))
    contact_spec = kpis["max_contact"]["contact_stand_share_pct"]
    stab_spec = kpis["min_disruption"]["stability_score"]
    weather_spec = kpis["weather_resilience"]["tow_and_buffer_score"]
    mean_conn_vip = sum(kpis[pk]["connect_and_vip_score"] for pk in POLICY_KEYS) / float(len(POLICY_KEYS))
    pareto_div = compute_pareto_diversity(plans, kpis)

    composite = (
        0.60 * mean_balanced
        + 0.10 * contact_spec
        + 0.10 * stab_spec
        + 0.10 * weather_spec
        + 0.10 * pareto_div
    )
    return {
        PRIMARY_METRIC: composite,
        "max_contact_share_pct": contact_spec,
        "min_disruption_stability": stab_spec,
        "weather_resilience_score": weather_spec,
        "connect_and_vip_score": mean_conn_vip,
        "pareto_diversity_score": pareto_div,
    }


def _validate_return_bundle(plans: Any, case_label: str) -> Optional[str]:
    if not isinstance(plans, dict):
        return f"{case_label}: expected Dict[str, StandPlan], got {type(plans).__name__}"
    missing = [k for k in POLICY_KEYS if k not in plans]
    if missing:
        return f"{case_label}: missing required Pareto policy keys {missing} (expected {list(POLICY_KEYS)})"
    for k in POLICY_KEYS:
        if not isinstance(plans[k], StandPlan):
            return f"{case_label}: plans['{k}'] must be StandPlan, got {type(plans[k]).__name__}"
    return None


def _evaluate_in_process(
    candidate_path: Path,
    split: str = "train",
    scenarios_root: Optional[Path] = None,
) -> Dict[str, Any]:
    seed_path = EXP_DIR / "solver.py"
    reference_seed = seed_path.read_text(encoding="utf-8") if seed_path.is_file() else None
    code = candidate_path.read_text(encoding="utf-8")

    # Tier 1A: AST + boundary guard
    ast_err = check_ast_and_boundary(code, reference_seed)
    if ast_err is not None:
        return _fail_eval("tier1_validation", ast_err)

    # Tier 1B: Compile & load solve_stand_scenario
    namespace: Dict[str, Any] = {}
    try:
        exec(compile(code, str(candidate_path), "exec"), namespace)
    except Exception as exc:
        return _fail_eval("tier1_validation", f"Import/exec error: {type(exc).__name__}: {exc}")

    solve_fn = namespace.get("solve_stand_scenario")
    if not callable(solve_fn):
        return _fail_eval("tier1_validation", "Missing callable `solve_stand_scenario(config, scenario)`")

    scenarios = load_stand_scenarios(split=split, scenarios_root=scenarios_root)
    if not scenarios:
        return _fail_eval("tier1_validation", f"No stand scenarios found for split '{split}'")

    configs = {"NMIA": load_airport_config("NMIA"), "CSMIA": load_airport_config("CSMIA")}

    # Tier 1C: Determinism double-run check on scenario 0
    try:
        sc0 = scenarios[0]
        p0_a = solve_fn(configs[sc0.airport_code], sc0)
        p0_b = solve_fn(configs[sc0.airport_code], sc0)
        b_err = _validate_return_bundle(p0_a, "Determinism probe") or _validate_return_bundle(p0_b, "Determinism probe")
        if b_err is not None:
            return _fail_eval("tier1_validation", b_err)
        dict_a = {k: p0_a[k].to_dict() for k in POLICY_KEYS}
        dict_b = {k: p0_b[k].to_dict() for k in POLICY_KEYS}
        if dict_a != dict_b:
            return _fail_eval("tier1_validation", "Non-deterministic solver output detected across repeated runs.")
    except Exception as exc:
        return _fail_eval("tier1_validation", f"Runtime error on determinism probe: {type(exc).__name__}: {exc}")

    # Tier 2 + Tier 3 across all scenarios in split
    per_sc_metrics: List[Dict[str, float]] = []
    latencies_ms: List[float] = []
    worst_case_idx = 0
    worst_case_wx = False
    worst_sc_score = 101.0

    for idx, sc in enumerate(scenarios, start=1):
        cfg = configs[sc.airport_code]
        t0 = time.perf_counter()
        try:
            plans = solve_fn(cfg, sc)
        except Exception as exc:
            return _fail_eval("tier1_runtime", f"Exception on case #{idx}: {type(exc).__name__}: {exc}")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        b_err = _validate_return_bundle(plans, f"Case #{idx}")
        if b_err is not None:
            return _fail_eval("tier1_validation", b_err)

        # Tier 2: Hard ramp safety audit on ALL 3 Pareto plans
        for pk in POLICY_KEYS:
            val = validate_stand_plan(cfg, sc, plans[pk])
            if not val.is_valid:
                failed_gates = [g for g, ok in val.gate_summary.items() if not ok]
                return _fail_eval(
                    "tier2_safety_violation",
                    (
                        f"Case #{idx} policy '{pk}' failed {val.hard_violation_count} hard ramp gate(s) "
                        f"on {failed_gates}."
                    ),
                )

        # Tier 3: Multi-objective Pareto bundle scoring
        m = score_stand_bundle(cfg, sc, plans)
        per_sc_metrics.append(m)
        if m[PRIMARY_METRIC] < worst_sc_score:
            worst_sc_score = m[PRIMARY_METRIC]
            worst_case_idx = idx
            worst_case_wx = sc.weather_alert_active

    latencies_ms.sort()
    p95_idx = min(len(latencies_ms) - 1, int(math.ceil(0.95 * len(latencies_ms))) - 1)
    p95_ms = latencies_ms[p95_idx]

    if p95_ms > P95_LATENCY_LIMIT_MS:
        return _fail_eval(
            "tier1_latency_budget",
            f"p95 solve latency {p95_ms:.1f}ms exceeded {P95_LATENCY_LIMIT_MS:.0f}ms hard real-time budget.",
        )

    n = float(len(per_sc_metrics))
    mean_comp = sum(x[PRIMARY_METRIC] for x in per_sc_metrics) / n
    mean_contact = sum(x["max_contact_share_pct"] for x in per_sc_metrics) / n
    mean_stab = sum(x["min_disruption_stability"] for x in per_sc_metrics) / n
    mean_wx = sum(x["weather_resilience_score"] for x in per_sc_metrics) / n
    mean_cv = sum(x["connect_and_vip_score"] for x in per_sc_metrics) / n
    mean_div = sum(x["pareto_diversity_score"] for x in per_sc_metrics) / n

    scores_map: Dict[str, Optional[float]] = {
        PRIMARY_METRIC: mean_comp,
        "max_contact_share_pct": mean_contact,
        "min_disruption_stability": mean_stab,
        "weather_resilience_score": mean_wx,
        "connect_and_vip_score": mean_cv,
        "pareto_diversity_score": mean_div,
        "neg_p95_latency_ms": -p95_ms,
    }
    insights = [
        (
            "summary",
            (
                f"PASS {len(scenarios)}/{len(scenarios)} ({split}): composite={mean_comp:.2f}/100 | "
                f"max_contact={mean_contact:.1f}% | stability={mean_stab:.1f}% | "
                f"wx_resilience={mean_wx:.1f}% | conn_vip={mean_cv:.1f}% | "
                f"pareto_div={mean_div:.1f}% | p95={p95_ms:.1f}ms"
            ),
        ),
        (
            "bottleneck",
            (
                f"Lowest-scoring case: case #{worst_case_idx} (weather_alert={worst_case_wx}, "
                f"composite={worst_sc_score:.2f}/100). Focus on baseline-preserving conflict repair for min_disruption, "
                "contact+pier+VIP+short-connect packing for max_contact, buffer-maximizing spread for weather_resilience, "
                "and fast relocate/swap local search."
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

    seed_path = EXP_DIR / "solver.py"
    ref_seed = seed_path.read_text(encoding="utf-8") if seed_path.is_file() else None
    pre_err = check_ast_and_boundary(solver_code, ref_seed)
    if pre_err is not None:
        return _fail_eval("tier1_validation", pre_err)

    with tempfile.TemporaryDirectory(prefix="ae_stand_eval_") as tmpdir:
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
    parser = argparse.ArgumentParser(description="3-tier deterministic evaluator for Stand & Gate Optimizer.")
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
