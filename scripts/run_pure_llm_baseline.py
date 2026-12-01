#!/usr/bin/env python3
"""Pure LLM Baseline Runner (Mode B: One-Shot Code + Optional Direct Schedule Hero Probe).

Runs real Gemini calls on Vertex AI (`sd-proj-382223`) using zero external Python dependencies
(stdlib urllib + gcloud ADC token) and evaluates every output through the EXACT SAME 3-tier
isolated verifiers & 8-gate safety validators used by AlphaEvolve.

Usage:
  1. Offline dry-run (verifies prompt payloads & evaluator integration; zero GCP calls):
       python3 scripts/run_pure_llm_baseline.py --dry-run

  2. Live Mode B benchmark (one-shot LLM code for Slot + Stand) + Direct LLM Hero Schedule audit:
       python3 scripts/run_pure_llm_baseline.py --experiment both --include-direct-hero

  3. Optional stronger model override:
       python3 scripts/run_pure_llm_baseline.py --experiment both --include-direct-hero --model gemini-2.5-pro
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = REPO_ROOT / "artifacts" / "pure_llm_baseline"

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from alphaevolve_client import build_ssl_context, get_gcp_access_token
from domain.schemas import StandAssignment, StandPlan, load_airport_config
from domain.validators import validate_stand_plan
from experiments.slot_optimizer import evaluator as slot_eval
from experiments.stand_gate_optimizer import evaluator as stand_eval
from experiments.stand_gate_optimizer.solver import compute_plan_kpis


def _get_vertex_access_token() -> str:
    """Acquire OAuth2 bearer token from env/gcloud ADC, falling back to Cloud Run/GCE metadata."""
    try:
        return get_gcp_access_token()
    except Exception:
        meta_req = urllib.request.Request(
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
            headers={"Metadata-Flavor": "Google"},
        )
        with urllib.request.urlopen(meta_req, timeout=5) as resp:
            return str(json.loads(resp.read().decode("utf-8"))["access_token"])


def call_vertex_gemini(
    project_id: str,
    location: str,
    model: str,
    prompt: str,
    temperature: float = 0.2,
    response_mime_type: Optional[str] = None,
    timeout_sec: int = 120,
) -> Tuple[str, float, Dict[str, Any]]:
    """Invoke Vertex AI Gemini `:generateContent` over REST using ADC credentials."""
    token = _get_vertex_access_token()
    if location == "global":
        host = "https://aiplatform.googleapis.com"
    else:
        host = f"https://{location}-aiplatform.googleapis.com"
    url = (
        f"{host}/v1/projects/{project_id}/locations/{location}"
        f"/publishers/google/models/{model}:generateContent"
    )
    gen_cfg: Dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": 32768,
    }
    if model.startswith("gemini-3"):
        gen_cfg["thinkingConfig"] = {"thinkingLevel": "LOW"}
    if response_mime_type:
        gen_cfg["responseMimeType"] = response_mime_type

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    req = urllib.request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=utf-8",
            "X-Goog-User-Project": project_id,
        },
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec, context=build_ssl_context()) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        raise RuntimeError(f"Vertex Gemini HTTP {exc.code} on {url}: {err_body}") from exc
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    data = json.loads(raw)
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Vertex Gemini returned no candidates: {raw[:400]}")
    parts = candidates[0].get("content", {}).get("parts", [])
    text_parts = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and "text" in p and not p.get("thought")]
    if not text_parts:
        text_parts = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and "text" in p]
    text = "".join(text_parts).strip()
    usage = data.get("usageMetadata", {})
    return text, elapsed_ms, usage


def extract_python_block(llm_text: str) -> str:
    """Extract Python source code from fenced markdown or raw output."""
    fenced = re.findall(r"```(?:python|py)?\s*\n(.*?)```", llm_text, flags=re.DOTALL)
    if fenced:
        # Pick longest code block (most likely the solver implementation)
        return max(fenced, key=len).strip()
    return llm_text.strip()


def splice_into_evolve_block(seed_code: str, generated_code: str) -> str:
    """Place one-shot LLM output cleanly inside the seed's EVOLVE-BLOCK region."""
    # If model returned a complete file with EVOLVE-BLOCK markers, extract its inner body
    if "# EVOLVE-BLOCK-START" in generated_code and "# EVOLVE-BLOCK-END" in generated_code:
        inner = generated_code.split("# EVOLVE-BLOCK-START", 1)[1].split("# EVOLVE-BLOCK-END", 1)[0].strip("\n")
    else:
        inner = generated_code.strip("\n")

    prefix = seed_code.split("\n# EVOLVE-BLOCK-START\n", 1)[0]
    return f"{prefix}\n# EVOLVE-BLOCK-START\n{inner}\n# EVOLVE-BLOCK-END\n"


def build_oneshot_code_prompt(experiment_key: str) -> Tuple[str, str]:
    """Return `(prompt, seed_code)` matching the exact specification AlphaEvolve receives."""
    exp_dir = REPO_ROOT / "experiments" / experiment_key
    problem_desc = (exp_dir / "problem_description.md").read_text(encoding="utf-8").strip()
    seed_code = (exp_dir / "solver.py").read_text(encoding="utf-8")

    prompt = (
        "You are writing a single-shot optimized Python solver for an airport airside optimization problem.\n"
        "You will NOT get a second attempt or evaluator feedback.\n\n"
        "=== PROBLEM SPECIFICATION ===\n"
        f"{problem_desc}\n\n"
        "=== EXISTING SEED FILE (solver.py) ===\n"
        "Replace ONLY the function body between `# EVOLVE-BLOCK-START` and `# EVOLVE-BLOCK-END`.\n"
        "Do NOT modify any code outside the markers. Output ONLY valid Python code inside a single ```python``` block "
        "containing the replacement function(s) that belong between `# EVOLVE-BLOCK-START` and `# EVOLVE-BLOCK-END`.\n\n"
        f"```python\n{seed_code}\n```\n"
    )
    return prompt, seed_code


def _extract_scores(eval_res: Dict[str, Any], primary_metric: str) -> Tuple[Optional[float], Dict[str, Optional[float]], str]:
    scores = {
        str(e["metric"]): (float(e["score"]) if e.get("score") is not None else None)
        for e in eval_res.get("scores", {}).get("scores", [])
    }
    ins = eval_res.get("insights", {}).get("insights", [])
    first_ins = f"[{ins[0].get('label', '')}] {ins[0].get('text', '')}" if ins else ""
    return scores.get(primary_metric), scores, first_ins


def run_oneshot_code_experiment(
    experiment_key: str,
    project_id: str,
    location: str,
    model: str,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute Mode B: One-Shot Pure LLM Code Generation audited by the exact 3-tier evaluator."""
    prompt, seed_code = build_oneshot_code_prompt(experiment_key)
    ev_mod = slot_eval if experiment_key == "slot_optimizer" else stand_eval

    if dry_run:
        gen0_train = ev_mod.evaluate_candidate_files_isolated({"solver.py": seed_code}, split="train")
        p_score, _, p_ins = _extract_scores(gen0_train, ev_mod.PRIMARY_METRIC)
        return {
            "mode": "dry_run",
            "experiment_key": experiment_key,
            "prompt_bytes": len(prompt.encode("utf-8")),
            "gen0_train_score": p_score,
            "gen0_insight": p_ins,
        }

    print(f"\n[Mode B] Prompting {model} (one-shot, 0 verifier retries) for {experiment_key}...")
    llm_text, llm_latency_ms, usage = call_vertex_gemini(
        project_id=project_id,
        location=location,
        model=model,
        prompt=prompt,
        temperature=0.2,
    )
    extracted = extract_python_block(llm_text)
    candidate_code = splice_into_evolve_block(seed_code, extracted)

    split_results: Dict[str, Any] = {}
    for sp in ("train", "heldout", "hero"):
        res = ev_mod.evaluate_candidate_files_isolated({"solver.py": candidate_code}, split=sp)
        primary, all_scores, insight = _extract_scores(res, ev_mod.PRIMARY_METRIC)
        split_results[sp] = {
            "feasible": primary is not None,
            "primary_score": primary,
            "scores": all_scores,
            "insight": insight,
        }

    out = {
        "mode": "pure_llm_oneshot_code",
        "experiment_key": experiment_key,
        "model": model,
        "project_id": project_id,
        "location": location,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "llm_generation_ms": round(llm_latency_ms, 1),
        "usage_metadata": usage,
        "splits": split_results,
        "generated_code": candidate_code,
    }

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    short = "slot" if experiment_key == "slot_optimizer" else "stand"
    (ARTIFACTS_DIR / f"{short}_oneshot_solver.py").write_text(candidate_code, encoding="utf-8")
    (ARTIFACTS_DIR / f"{short}_oneshot_result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    tr = split_results["train"]
    hd = split_results["heldout"]
    hr = split_results["hero"]
    print(f"  LLM gen time : {llm_latency_ms:.0f} ms")
    print(f"  Train (14sc) : {tr['primary_score'] if tr['feasible'] else 'DISQUALIFIED'} | {tr['insight'][:140]}")
    print(f"  Held  ( 5sc) : {hd['primary_score'] if hd['feasible'] else 'DISQUALIFIED'} | {hd['insight'][:140]}")
    print(f"  Hero  ( 1sc) : {hr['primary_score'] if hr['feasible'] else 'DISQUALIFIED'} | {hr['insight'][:140]}")
    return out


def build_direct_hero_schedule_prompt() -> Tuple[str, Any, Any]:
    """Build direct LLM-in-the-loop scheduling prompt for STAND_HERO_01."""
    hero = stand_eval.load_stand_scenarios(split="hero")[0]
    cfg = load_airport_config(hero.airport_code)
    stands_summary = [
        {
            "stand_id": s.stand_id,
            "gate_id": s.gate_id,
            "is_contact": s.is_contact,
            "sector": s.sector,
            "max_icao_code": s.max_icao_code,
            "mars_conflicts_with": list(s.mars_conflicts_with),
            "vip_capable": s.vip_capable,
        }
        for s in cfg.stands
    ]
    flights_summary = [
        {
            "flight_id": f.flight_id,
            "airline": f.airline,
            "sector": f.sector,
            "icao_code": f.icao_code,
            "pax": f.pax_arr + f.pax_dep,
            "baseline_stand_id": f.baseline_stand_id,
            "eibt_min": f.eibt_min,
            "eobt_min": f.eobt_min,
            "is_locked": f.is_locked,
            "is_vip": f.is_vip,
        }
        for f in hero.flights
    ]
    prompt = (
        "You are an airport Stand & Gate controller. Assign every flight below to a valid stand_id "
        "satisfying ALL hard ramp safety rules:\n"
        "1. Locked flights (is_locked=true) MUST stay on baseline_stand_id.\n"
        "2. Zero overlap with blocked_stands intervals.\n"
        "3. ICAO fit: B<=C<=E<=F (flight icao_code <= stand max_icao_code).\n"
        "4. Sector fit: DOM->DOM/SWING, INT->INT/SWING.\n"
        "5. Same-stand gap >= 15 min (standard), >= 20 min (if either flight is E/F), >= 25 min on SWING sector flip.\n"
        "6. MARS lock: stands in mars_conflicts_with cannot overlap within 10 min buffer.\n"
        "7. Maximize contact stands and minimize swaps from baseline_stand_id.\n\n"
        f"Blocked Stands (minutes from 00:00): {json.dumps(hero.blocked_stands)}\n"
        f"Stands ({len(stands_summary)}): {json.dumps(stands_summary)}\n"
        f"Flights ({len(flights_summary)}): {json.dumps(flights_summary)}\n\n"
        'Return ONLY JSON of the form: {"assignments": [{"flight_id": "...", "stand_id": "..."}]}'
    )
    return prompt, cfg, hero


def run_direct_hero_schedule_probe(
    project_id: str,
    location: str,
    model: str,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Execute Mode A: Direct Pure LLM-in-the-Loop schedule on STAND_HERO_01 & audit with 8 hard gates."""
    prompt, cfg, hero = build_direct_hero_schedule_prompt()
    if dry_run:
        return {
            "mode": "dry_run_direct_hero",
            "scenario_id": hero.scenario_id,
            "prompt_bytes_egressed_if_live": len(prompt.encode("utf-8")),
        }

    print(f"\n[Direct LLM Schedule Probe] Sending STAND_HERO_01 (33 flights) directly to {model}...")
    llm_text, llm_latency_ms, usage = call_vertex_gemini(
        project_id=project_id,
        location=location,
        model=model,
        prompt=prompt,
        temperature=0.2,
        response_mime_type="application/json",
    )

    parse_error: Optional[str] = None
    assignments: List[StandAssignment] = []
    stand_map = cfg.stand_map
    try:
        cleaned = llm_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
        parsed = json.loads(cleaned)
        raw_asgns = parsed.get("assignments", []) if isinstance(parsed, dict) else parsed
        for item in raw_asgns:
            fid = str(item.get("flight_id", ""))
            sid = str(item.get("stand_id", ""))
            gid = stand_map[sid].gate_id if sid in stand_map else str(item.get("gate_id", "UNKNOWN"))
            assignments.append(StandAssignment(flight_id=fid, stand_id=sid, gate_id=gid, reason="Direct LLM"))
    except Exception as exc:
        parse_error = f"{type(exc).__name__}: {exc}"

    plan = StandPlan(scenario_id=hero.scenario_id, policy_name=f"direct_llm_{model}", assignments=tuple(assignments))
    val = validate_stand_plan(cfg, hero, plan)
    kpis: Optional[Dict[str, float]] = None
    if val.gate_summary.get("completeness_and_ids", False):
        kpis = {k: round(v, 2) for k, v in compute_plan_kpis(cfg, hero, plan).items()}

    out = {
        "mode": "direct_llm_schedule_solver",
        "scenario_id": hero.scenario_id,
        "model": model,
        "project_id": project_id,
        "location": location,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "latency_ms": round(llm_latency_ms, 1),
        "raw_schedule_bytes_egressed": len(prompt.encode("utf-8")),
        "usage_metadata": usage,
        "parse_error": parse_error,
        "validation": val.to_dict(),
        "kpis": kpis,
        "plan": plan.to_dict(),
    }
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS_DIR / "stand_direct_llm_hero.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    print(
        f"  Direct LLM result: latency={llm_latency_ms:.0f}ms | valid={val.is_valid} | "
        f"hard_violations={val.hard_violation_count} | raw_schedule_egressed={len(prompt.encode('utf-8'))} bytes"
    )
    for v in val.violations[:5]:
        print(f"    - [{v.gate}] {v.message}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Pure LLM baselines (Mode B one-shot code + Direct Hero probe).")
    parser.add_argument("--project-id", default=os.environ.get("GCP_PROJECT_ID", "sd-proj-382223"))
    parser.add_argument("--location", default="global", help="Vertex AI Gemini region (default: global for gemini-3.8-flash)")
    parser.add_argument("--model", default="gemini-3.8-flash", help="Vertex AI Gemini model (default: gemini-3.8-flash)")
    parser.add_argument("--experiment", default="both", choices=("slot", "stand", "both"))
    parser.add_argument(
        "--include-direct-hero",
        action="store_true",
        help="Also run direct LLM-in-the-loop JSON schedule probe on STAND_HERO_01",
    )
    parser.add_argument(
        "--direct-only",
        action="store_true",
        help="Run ONLY the fast (~5s) direct Pure LLM schedule probe on STAND_HERO_01 for the Gantt view",
    )
    parser.add_argument("--dry-run", action="store_true", help="Offline prompt & evaluator check (zero GCP calls)")
    args = parser.parse_args()

    print("=" * 78)
    print("PURE LLM BASELINE BENCHMARK (Direct Schedule Gantt Audit + Optional Mode B)")
    print("=" * 78)
    print(f"Target Project : {args.project_id} ({args.location})")
    print(f"Gemini Model   : {args.model}")
    print(f"Direct Only    : {args.direct_only} | Experiments: {args.experiment}")

    if not args.direct_only:
        targets = ["slot_optimizer", "stand_gate_optimizer"] if args.experiment == "both" else (
            ["slot_optimizer"] if args.experiment == "slot" else ["stand_gate_optimizer"]
        )
        for exp_key in targets:
            res = run_oneshot_code_experiment(
                experiment_key=exp_key,
                project_id=args.project_id,
                location=args.location,
                model=args.model,
                dry_run=args.dry_run,
            )
            if args.dry_run:
                print(f"  [DRY-RUN] {exp_key}: prompt={res['prompt_bytes']} bytes, gen0_train={res['gen0_train_score']}")

    if args.direct_only or args.include_direct_hero or args.dry_run:
        d_res = run_direct_hero_schedule_probe(
            project_id=args.project_id,
            location=args.location,
            model=args.model,
            dry_run=args.dry_run,
        )
        if args.dry_run:
            print(
                f"  [DRY-RUN] direct_hero ({d_res['scenario_id']}): "
                f"raw_schedule_bytes_if_live={d_res['prompt_bytes_egressed_if_live']} bytes"
            )

    if args.dry_run:
        print("\n[DRY-RUN] PASSED! Run without --dry-run on Cloudtop to capture live Pure LLM baselines.")
    else:
        print(f"\nSaved Pure LLM baseline artifacts to {ARTIFACTS_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
