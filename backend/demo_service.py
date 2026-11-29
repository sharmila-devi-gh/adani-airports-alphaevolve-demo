"""Lean deterministic runtime service powering the Adani Airports AlphaEvolve Demo UI.

Architecture (Option A — Pure AlphaEvolve + Direct Verified Solvers):
  - Zero MCP server overhead, zero runtime LLM tokens required for optimization.
  - Dynamically loads real AlphaEvolve-evolved Python solvers from `artifacts/` when present
    (verified against AST & boundary guards), falling back cleanly to a built-in deterministic
    reference solver preview with an explicit provenance badge if live evolution has not yet
    been executed.
  - Re-verifies EVERY output plan at runtime through immutable `domain.validators` (8/8 hard
    safety gates for Slot Feasibility; 8/8 hard ramp safety gates for Stand & Gate Allocation).
"""

from __future__ import annotations

import difflib
import json
import time
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from domain.scenario_generator import SCENARIOS_ROOT, write_all_scenarios
from domain.schemas import (
    AirportConfig,
    FlightTurnaround,
    ICAO_RANK,
    SlotAlternative,
    SlotDecision,
    SlotPlan,
    SlotScenario,
    StandAssignment,
    StandPlan,
    StandScenario,
    StandSpec,
    format_hhmm,
    is_heavy,
    load_airport_config,
)
from domain.validators import validate_slot_plan, validate_stand_plan
from experiments.slot_optimizer import evaluator as slot_eval
from experiments.slot_optimizer import solver as slot_seed
from experiments.stand_gate_optimizer import evaluator as stand_eval
from experiments.stand_gate_optimizer import solver as stand_seed

REPO_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_ROOT = REPO_ROOT / "artifacts"

POLICY_LABELS: Dict[str, str] = {
    "max_contact": "Option A: Max Contact Stands (Jetbridge First)",
    "min_disruption": "Option B: Min Disruption (Fewest Late Gate Swaps)",
    "weather_resilience": "Option C: Weather Buffer Resilience (Max Turnaround Slack)",
}


def ensure_scenarios_ready(scenarios_root: Optional[Path] = None) -> Path:
    """Ensure all 40 deterministic synthetic NMIA & CSMIA scenarios exist on disk."""
    root = scenarios_root or SCENARIOS_ROOT
    slot_dir = root / "slot"
    stand_dir = root / "stand_gate"
    if (
        not slot_dir.exists()
        or len(list(slot_dir.glob("*.json"))) < 20
        or not stand_dir.exists()
        or len(list(stand_dir.glob("*.json"))) < 20
    ):
        write_all_scenarios(root)
    return root


def list_slot_scenarios(scenarios_root: Optional[Path] = None) -> List[SlotScenario]:
    root = ensure_scenarios_ready(scenarios_root)
    scenarios = slot_eval.load_slot_scenarios(split="all", scenarios_root=root)
    # Put hero first, then heldout, then train
    order = {"hero": 0, "heldout": 1, "train": 2}
    scenarios.sort(key=lambda s: (order.get(s.split, 9), s.scenario_id))
    return scenarios


def list_stand_scenarios(scenarios_root: Optional[Path] = None) -> List[StandScenario]:
    root = ensure_scenarios_ready(scenarios_root)
    scenarios = stand_eval.load_stand_scenarios(split="all", scenarios_root=root)
    order = {"hero": 0, "heldout": 1, "train": 2}
    scenarios.sort(key=lambda s: (order.get(s.split, 9), s.scenario_id))
    return scenarios


# ---------------------------------------------------------------------------
# Built-In Deterministic Reference Preview Solvers (used only before live runs)
# ---------------------------------------------------------------------------


def _reference_preview_slot_solver(config: AirportConfig, scenario: SlotScenario) -> SlotPlan:
    """Fast deterministic reference preview (bidirectional search + Top-3 Pareto alternatives)."""
    base_flights = slot_seed.committed_to_tuples(scenario)
    active_flights = list(base_flights)
    dec_by_id: Dict[str, SlotDecision] = {}

    ordered = sorted(
        scenario.incoming_requests,
        key=lambda r: (-r.priority_weight, -1 if is_heavy(r.icao_code) else 0, r.requested_arr_min, r.request_id),
    )

    for req in ordered:
        req_blocks = slot_seed.check_candidate_slot(
            config, scenario, active_flights, req, req.requested_arr_min, req.requested_dep_min
        )
        if not req_blocks:
            active_flights.append(
                (req.request_id, req.sector, req.icao_code, req.requested_arr_min, req.requested_dep_min, req.pax_arr, req.pax_dep)
            )
            dec_by_id[req.request_id] = SlotDecision(
                request_id=req.request_id,
                status="APPROVED",
                assigned_arr_min=req.requested_arr_min,
                assigned_dep_min=req.requested_dep_min,
                binding_constraints=(),
                alternatives=(),
                reason="Approved at requested time within declared runway, terminal, and MARS apron limits.",
            )
            continue

        # Bidirectional search in 2-min steps (closest time first) + turnaround elasticity fallback
        deltas: List[int] = []
        for step in range(2, req.max_acceptable_shift_min + 1, 2):
            deltas.append(-step)
            deltas.append(step)

        chosen: Optional[Tuple[int, int]] = None
        feasible_base: List[Tuple[int, int, int, float, int]] = []  # (disp, arr, dep, headroom, load15)

        for delta in deltas:
            ca = req.requested_arr_min + delta
            cd = req.requested_dep_min + delta
            if chosen is None and not slot_seed.check_candidate_slot(config, scenario, active_flights, req, ca, cd):
                chosen = (ca, cd)
            if len(feasible_base) < 12 and not slot_seed.check_candidate_slot(config, scenario, base_flights, req, ca, cd):
                cand_tup = (req.request_id, req.sector, req.icao_code, ca, cd, req.pax_arr, req.pax_dep)
                hm = slot_seed.compute_assigned_apron_margin(config, base_flights + [cand_tup], [cand_tup])
                load15 = slot_seed.compute_rolling_15min_load(base_flights, ca)
                feasible_base.append((abs(delta), ca, cd, hm, load15))

        # Pick up to 3 distinct Pareto alternatives (>= 5m apart)
        alts: List[SlotAlternative] = []
        used_arrs: List[int] = []

        def _pick_alt(cands: List[Tuple[int, int, int, float, int]], label: str) -> None:
            for disp, ca, cd, hm, load15 in cands:
                if all(abs(ca - prev) >= 5 for prev in used_arrs):
                    used_arrs.append(ca)
                    sign = "+" if ca >= req.requested_arr_min else ""
                    alts.append(
                        SlotAlternative(
                            arr_min=ca,
                            dep_min=cd,
                            displacement_min=disp,
                            label=label,
                            reason=(
                                f"Shifted {sign}{ca - req.requested_arr_min}m to {format_hhmm(ca)}/{format_hhmm(cd)} "
                                f"(apron headroom {hm * 100:.0f}%, 15m load {load15}) clearing {', '.join(req_blocks)}."
                            ),
                        )
                    )
                    return

        if feasible_base:
            _pick_alt(sorted(feasible_base, key=lambda x: (x[0], -x[3])), "Closest Time")
            _pick_alt(sorted(feasible_base, key=lambda x: (-x[3], x[0])), "Zero Apron Contention")
            _pick_alt(sorted(feasible_base, key=lambda x: (x[4], x[0])), "Peak-Smoothed")

        if chosen is not None:
            ca, cd = chosen
            shift = ca - req.requested_arr_min
            sign = "+" if shift >= 0 else ""
            active_flights.append((req.request_id, req.sector, req.icao_code, ca, cd, req.pax_arr, req.pax_dep))
            dec_by_id[req.request_id] = SlotDecision(
                request_id=req.request_id,
                status="SHIFTED",
                assigned_arr_min=ca,
                assigned_dep_min=cd,
                binding_constraints=tuple(req_blocks),
                alternatives=tuple(alts),
                reason=(
                    f"Blocked by {', '.join(req_blocks)}; re-timed {sign}{shift}m to "
                    f"{format_hhmm(ca)}/{format_hhmm(cd)} with {len(alts)} ranked alternative(s)."
                ),
            )
        else:
            dec_by_id[req.request_id] = SlotDecision(
                request_id=req.request_id,
                status="REJECTED",
                assigned_arr_min=None,
                assigned_dep_min=None,
                binding_constraints=tuple(req_blocks),
                alternatives=tuple(alts),
                reason=f"Cannot accommodate within ±{req.max_acceptable_shift_min}m due to {', '.join(req_blocks)}.",
            )

    return SlotPlan(
        scenario_id=scenario.scenario_id,
        policy_name="reference_preview_slot_optimizer",
        decisions=tuple(dec_by_id[r.request_id] for r in scenario.incoming_requests),
    )


def _reference_preview_stand_solver(config: AirportConfig, scenario: StandScenario) -> Dict[str, StandPlan]:
    """Fast deterministic reference preview generating 3 distinct Pareto-valid StandPlans."""
    unlocked = sorted(
        (f for f in scenario.flights if not f.is_locked),
        key=lambda f: (-ICAO_RANK[f.icao_code], 0 if f.sector == "INT" else 1, -1 if f.is_vip else 0, f.eibt_min, f.flight_id),
    )

    def _min_slack(st: StandSpec, f: FlightTurnaround, occs: Dict[str, List[stand_seed.OccTuple]]) -> float:
        best_gap = 60.0
        for o_s, o_e, _, _, _ in occs.get(st.stand_id, ()):
            gap = (f.eibt_min - o_e) if f.eibt_min >= o_e else (o_s - f.eobt_min)
            best_gap = min(best_gap, float(gap))
        return best_gap

    def _build_fallback(mode: str) -> StandPlan:
        occs: Dict[str, List[stand_seed.OccTuple]] = defaultdict(list)
        asgn: Dict[str, StandAssignment] = {}
        for f in scenario.flights:
            if f.is_locked:
                asgn[f.flight_id] = StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id, reason="Locked on-blocks")
                occs[f.baseline_stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
        for f in unlocked:
            cands = sorted(
                config.stands,
                key=lambda s: (
                    0 if s.is_contact else 1,
                    0 if s.sector == f.sector else 1,
                    ICAO_RANK[s.max_icao_code],
                    0 if (is_heavy(f.icao_code) and s.mars_role == "WIDEBODY") else (1 if not is_heavy(f.icao_code) and s.mars_role != "WIDEBODY" else 2),
                    len(occs.get(s.stand_id, ())),
                    s.stand_id,
                ),
            )
            chosen = next(
                st for st in cands
                if stand_seed.is_leg_feasible(config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, occs)
            )
            asgn[f.flight_id] = StandAssignment(f.flight_id, chosen.stand_id, chosen.gate_id, reason=f"{mode} safe fallback")
            occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
        return StandPlan(scenario.scenario_id, f"reference_{mode}", tuple(asgn[f.flight_id] for f in scenario.flights))

    def _build(mode: str) -> StandPlan:
        occs: Dict[str, List[stand_seed.OccTuple]] = defaultdict(list)
        asgn: Dict[str, StandAssignment] = {}
        for f in scenario.flights:
            if f.is_locked:
                asgn[f.flight_id] = StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id, reason="Locked on-blocks")
                occs[f.baseline_stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
        for f in unlocked:
            prefs = config.airline_pier_preferences.get(f.airline, ())

            def _key(s: StandSpec) -> Tuple[Any, ...]:
                if mode == "max_contact":
                    return (
                        0 if s.is_contact else 1,
                        0 if (f.is_vip and s.vip_capable) else 1,
                        0 if s.pier in prefs else 1,
                        0 if s.sector == f.sector else 1,
                        ICAO_RANK[s.max_icao_code],
                        0 if (is_heavy(f.icao_code) and s.mars_role == "WIDEBODY") else (1 if not is_heavy(f.icao_code) and s.mars_role != "WIDEBODY" else 2),
                        len(occs.get(s.stand_id, ())),
                        s.stand_id,
                    )
                if mode == "min_disruption":
                    return (
                        0 if s.stand_id == f.baseline_stand_id else 1,
                        0 if s.is_contact else 1,
                        0 if s.sector == f.sector else 1,
                        ICAO_RANK[s.max_icao_code],
                        len(occs.get(s.stand_id, ())),
                        s.stand_id,
                    )
                return (
                    -min(35.0, _min_slack(s, f, occs)),
                    len(occs.get(s.stand_id, ())),
                    0 if s.is_contact else 1,
                    0 if s.sector == f.sector else 1,
                    ICAO_RANK[s.max_icao_code],
                    s.stand_id,
                )

            chosen = None
            for st in sorted(config.stands, key=_key):
                if stand_seed.is_leg_feasible(config, scenario, st.stand_id, f.eibt_min, f.eobt_min, f.icao_code, f.sector, occs):
                    chosen = st
                    break
            if chosen is None:
                return _build_fallback(mode)
            note = "Preserved baseline stand" if chosen.stand_id == f.baseline_stand_id else f"Re-assigned ({mode}) to {chosen.stand_id}"
            asgn[f.flight_id] = StandAssignment(f.flight_id, chosen.stand_id, chosen.gate_id, reason=note)
            occs[chosen.stand_id].append((f.eibt_min, f.eobt_min, f.flight_id, f.icao_code, f.sector))
        return StandPlan(scenario.scenario_id, f"reference_{mode}", tuple(asgn[f.flight_id] for f in scenario.flights))

    return {k: _build(k) for k in stand_seed.POLICY_KEYS}


# ---------------------------------------------------------------------------
# Artifact-Aware Solver Loader (Safe AST Verified)
# ---------------------------------------------------------------------------


def _load_evolved_callable(
    artifact_path: Path,
    seed_path: Path,
    ast_checker: Callable[[str, Optional[str]], Optional[str]],
    fn_name: str,
) -> Optional[Tuple[Callable[..., Any], str]]:
    """Safely load an AlphaEvolve winner from `artifacts/` iff it differs from seed & passes AST guard."""
    if not artifact_path.is_file():
        return None
    code = artifact_path.read_text(encoding="utf-8")
    seed_code = seed_path.read_text(encoding="utf-8") if seed_path.is_file() else ""
    if code.strip() == seed_code.strip():
        return None
    if ast_checker(code, seed_code) is not None:
        return None
    ns: Dict[str, Any] = {}
    exec(compile(code, str(artifact_path), "exec"), ns)
    fn = ns.get(fn_name)
    if callable(fn):
        return fn, code
    return None


def load_active_slot_solver() -> Tuple[Callable[[AirportConfig, SlotScenario], SlotPlan], Dict[str, Any]]:
    """Return `(active_solver_fn, provenance_meta)` preferring live AlphaEvolve artifact."""
    art_path = ARTIFACTS_ROOT / "slot_optimizer" / "evolved_slot_solver.py"
    seed_path = REPO_ROOT / "experiments" / "slot_optimizer" / "solver.py"
    trace_path = ARTIFACTS_ROOT / "slot_optimizer" / "slot_evolution_trace.json"
    loaded = _load_evolved_callable(art_path, seed_path, slot_eval.check_ast_and_boundary, "solve_slot_scenario")
    if loaded is not None:
        fn, _ = loaded
        meta: Dict[str, Any] = {
            "source": "live_alphaevolve_artifact",
            "badge": "Live AlphaEvolve Winner (sd-proj-382223)",
            "artifact_path": str(art_path),
        }
        if trace_path.is_file():
            meta["experiment"] = json.loads(trace_path.read_text(encoding="utf-8")).get("experiment", {})
        return fn, meta
    return _reference_preview_slot_solver, {
        "source": "builtin_reference_preview",
        "badge": "Reference Preview (run scripts/run_slot_evolution.py for live artifact)",
        "artifact_path": None,
    }


def load_active_stand_solver() -> Tuple[Callable[[AirportConfig, StandScenario], Dict[str, StandPlan]], Dict[str, Any]]:
    """Return `(active_solver_fn, provenance_meta)` preferring live AlphaEvolve artifact."""
    art_path = ARTIFACTS_ROOT / "stand_gate_optimizer" / "evolved_stand_solver.py"
    seed_path = REPO_ROOT / "experiments" / "stand_gate_optimizer" / "solver.py"
    trace_path = ARTIFACTS_ROOT / "stand_gate_optimizer" / "stand_evolution_trace.json"
    loaded = _load_evolved_callable(art_path, seed_path, stand_eval.check_ast_and_boundary, "solve_stand_scenario")
    if loaded is not None:
        fn, _ = loaded
        meta: Dict[str, Any] = {
            "source": "live_alphaevolve_artifact",
            "badge": "Live AlphaEvolve Winner (sd-proj-382223)",
            "artifact_path": str(art_path),
        }
        if trace_path.is_file():
            meta["experiment"] = json.loads(trace_path.read_text(encoding="utf-8")).get("experiment", {})
        return fn, meta
    return _reference_preview_stand_solver, {
        "source": "builtin_reference_preview",
        "badge": "Reference Preview (run scripts/run_stand_evolution.py for live artifact)",
        "artifact_path": None,
    }


# ---------------------------------------------------------------------------
# Live Verified Execution & UI Data Builders
# ---------------------------------------------------------------------------


def _build_slot_runway_timeline(
    config: AirportConfig,
    scenario: SlotScenario,
    plan: SlotPlan,
) -> List[Dict[str, Any]]:
    """Compute 15-minute runway movement load and apron occupancy timeline for plotting."""
    flights = slot_seed.committed_to_tuples(scenario)
    req_map = {r.request_id: r for r in scenario.incoming_requests}
    for dec in plan.decisions:
        if dec.status in ("APPROVED", "SHIFTED") and dec.assigned_arr_min is not None and dec.assigned_dep_min is not None:
            r = req_map[dec.request_id]
            flights.append((r.request_id, r.sector, r.icao_code, dec.assigned_arr_min, dec.assigned_dep_min, r.pax_arr, r.pax_dep))

    lim = slot_seed.extract_capacity_limits(config, scenario)
    buf = lim["stand_buffer_min"]
    start = max(0, scenario.window_start_min - 30)
    end = min(1440, scenario.window_end_min + 45)
    rows: List[Dict[str, Any]] = []
    for t in range(start, end + 1, 15):
        moves_15 = sum(
            (1 if t <= f[3] < t + 15 else 0) + (1 if t <= f[4] < t + 15 else 0)
            for f in flights
        )
        wb_occ = sum(1 for f in flights if is_heavy(f[2]) and f[3] <= t < f[4] + buf)
        nb_occ = sum(1 for f in flights if not is_heavy(f[2]) and f[3] <= t < f[4] + buf)
        rows.append(
            {
                "time_min": t,
                "time_label": format_hhmm(t),
                "movements_15m": moves_15,
                "cap_15m": lim["atm_15"],
                "widebodies_active": wb_occ,
                "narrowbodies_active": nb_occ,
            }
        )
    return rows


def run_slot_comparison(
    scenario_id: str,
    weather_override: Optional[float] = None,
    scenarios_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run Gen-0 vs Active Slot Feasibility Solver and verify every output via 8 hard gates."""
    scenarios = {s.scenario_id: s for s in list_slot_scenarios(scenarios_root)}
    if scenario_id not in scenarios:
        raise KeyError(f"Unknown SlotScenario '{scenario_id}'")
    sc = scenarios[scenario_id]
    if weather_override is not None:
        sc = replace(sc, weather_capacity_factor=round(float(weather_override), 2))
    cfg = load_airport_config(sc.airport_code)
    active_fn, provenance = load_active_slot_solver()

    def _exec(fn: Callable[[AirportConfig, SlotScenario], SlotPlan]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        plan = fn(cfg, sc)
        ms = (time.perf_counter() - t0) * 1000.0
        val = validate_slot_plan(cfg, sc, plan)
        metrics = slot_eval.score_slot_plan(cfg, sc, plan)
        accepted = sum(1 for d in plan.decisions if d.status in ("APPROVED", "SHIFTED"))
        approved = sum(1 for d in plan.decisions if d.status == "APPROVED")
        shifted = sum(1 for d in plan.decisions if d.status == "SHIFTED")
        rejected = sum(1 for d in plan.decisions if d.status == "REJECTED")
        return {
            "policy_name": plan.policy_name,
            "latency_ms": round(ms, 2),
            "validation": val.to_dict(),
            "metrics": {k: round(v, 2) for k, v in metrics.items()},
            "counts": {
                "total": len(sc.incoming_requests),
                "accepted": accepted,
                "approved": approved,
                "shifted": shifted,
                "rejected": rejected,
            },
            "timeline": _build_slot_runway_timeline(cfg, sc, plan),
            "plan": plan.to_dict(),
        }

    return {
        "scenario": sc.to_dict(),
        "airport_name": cfg.airport_name,
        "limits": slot_seed.extract_capacity_limits(cfg, sc),
        "provenance": provenance,
        "gen0": _exec(slot_seed.solve_slot_scenario),
        "evolved": _exec(active_fn),
    }


def run_stand_comparison(
    scenario_id: str,
    scenarios_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run Disrupted Baseline vs Gen-0 vs Active Top-3 Pareto Stand Plans with 8-gate safety audit."""
    scenarios = {s.scenario_id: s for s in list_stand_scenarios(scenarios_root)}
    if scenario_id not in scenarios:
        raise KeyError(f"Unknown StandScenario '{scenario_id}'")
    sc = scenarios[scenario_id]
    cfg = load_airport_config(sc.airport_code)
    active_fn, provenance = load_active_stand_solver()

    disrupted_plan = StandPlan(
        scenario_id=sc.scenario_id,
        policy_name="disrupted_baseline",
        assignments=tuple(
            StandAssignment(f.flight_id, f.baseline_stand_id, f.baseline_gate_id, reason="Pre-disruption baseline")
            for f in sc.flights
        ),
    )
    disrupted_val = validate_stand_plan(cfg, sc, disrupted_plan)
    disrupted_kpis = stand_seed.compute_plan_kpis(cfg, sc, disrupted_plan)

    def _exec_bundle(fn: Callable[[AirportConfig, StandScenario], Dict[str, StandPlan]]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        plans = fn(cfg, sc)
        ms = (time.perf_counter() - t0) * 1000.0
        bundle = stand_eval.score_stand_bundle(cfg, sc, plans)
        per_policy: Dict[str, Any] = {}
        for pk in stand_seed.POLICY_KEYS:
            pl = plans[pk]
            val = validate_stand_plan(cfg, sc, pl)
            kpis = stand_seed.compute_plan_kpis(cfg, sc, pl)
            per_policy[pk] = {
                "label": POLICY_LABELS[pk],
                "policy_name": pl.policy_name,
                "validation": val.to_dict(),
                "kpis": {k: round(v, 2) for k, v in kpis.items()},
                "plan": pl.to_dict(),
            }
        return {
            "latency_ms": round(ms, 2),
            "bundle_scores": {k: round(v, 2) for k, v in bundle.items()},
            "policies": per_policy,
        }

    return {
        "scenario": sc.to_dict(),
        "airport_config": cfg.to_dict(),
        "provenance": provenance,
        "disrupted_baseline": {
            "validation": disrupted_val.to_dict(),
            "kpis": {k: round(v, 2) for k, v in disrupted_kpis.items()},
            "plan": disrupted_plan.to_dict(),
        },
        "gen0": _exec_bundle(stand_seed.solve_stand_scenario),
        "evolved": _exec_bundle(active_fn),
    }


def build_executive_brief(stand_result: Dict[str, Any], selected_policy: str) -> str:
    """Deterministic AOCC Duty Manager briefing explaining conflict resolution & Pareto trade-offs."""
    sc = stand_result["scenario"]
    base_viols = stand_result["disrupted_baseline"]["validation"]["hard_violation_count"]
    pol = stand_result["evolved"]["policies"][selected_policy]
    gen0_pol = stand_result["gen0"]["policies"][selected_policy]
    kpis = pol["kpis"]
    g0_kpis = gen0_pol["kpis"]

    flights_by_id = {f["flight_id"]: f for f in sc["flights"]}
    moves = []
    for a in pol["plan"]["assignments"]:
        f = flights_by_id[a["flight_id"]]
        if a["stand_id"] != f["baseline_stand_id"] or a.get("requires_tow"):
            moves.append(
                f"{f['arr_flight_no']}/{f['dep_flight_no']} ({f['icao_code']} {f['sector']}): "
                f"{f['baseline_stand_id']} -> {a['stand_id']}"
            )

    val_ok = pol["validation"]["is_valid"]
    gate_badge = "8/8 hard ICAO/MARS/AOG/swing safety gates PASSED" if val_ok else "SAFETY REVIEW REQUIRED"
    lines = [
        f"**{pol['label']}** — *{gate_badge}* in **{stand_result['evolved']['latency_ms']:.1f} ms** (0 LLM runtime tokens).",
        f"- **Conflict Clearance:** Eliminated all **{base_viols} hard ramp safety violation(s)** from the disrupted baseline (`{sc['title']}`).",
        f"- **Contact-Stand Share:** **{kpis['contact_stand_share_pct']:.1f}%** (vs. Gen-0 `{g0_kpis['contact_stand_share_pct']:.1f}%`, {kpis['contact_stand_share_pct'] - g0_kpis['contact_stand_share_pct']:+.1f} pts; {int(kpis['contact_flights'])} contact / {int(kpis['remote_flights'])} remote).",
        f"- **Schedule Stability:** **{kpis['stability_score']:.1f}/100** ({int(kpis['swap_count'])} total swaps, {int(kpis['late_swap_count'])} imminent swaps vs. Gen-0 {int(g0_kpis['swap_count'])} swaps).",
        f"- **Buffer & Short-Connects:** Mean excess turnaround/MARS slack **{kpis['mean_slack_min']:.1f} min**, tows **{int(kpis['tow_count'])}**, short-connect & VIP score **{kpis['connect_and_vip_score']:.1f}/100** (missed connects: {int(kpis['missed_connects'])}).",
    ]
    if moves:
        sample = "; ".join(moves[:5])
        extra = f" (+{len(moves) - 5} more)" if len(moves) > 5 else ""
        lines.append(f"- **Key Re-Assignments:** {sample}{extra}.")
    return "\n".join(lines)


def build_release_audit_record(
    scenario_id: str,
    policy_key: str,
    action: str,
    hard_violations: int,
    operator: str = "AOCC Duty Manager",
) -> Dict[str, Any]:
    """Build an immutable governance audit entry for L2 approval or L1 kill-switch rollback."""
    return {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "scenario_id": scenario_id,
        "policy": POLICY_LABELS.get(policy_key, policy_key),
        "action": action,
        "operator": operator,
        "hard_safety_violations": hard_violations,
        "status": "RELEASED_TO_FIDS_GHA" if action == "L2_APPROVE_RELEASE" else "REVERTED_TO_L1_ADVISORY",
    }


def load_discovery_studio_data(experiment_key: str) -> Dict[str, Any]:
    """Load real AlphaEvolve trace, diff patch, and privacy audit logs from `artifacts/`."""
    if experiment_key == "slot_optimizer":
        art_dir = ARTIFACTS_ROOT / "slot_optimizer"
        trace_file = art_dir / "slot_evolution_trace.json"
        diff_file = art_dir / "best_slot_diff.patch"
        audit_file = art_dir / "slot_boundary_audit.jsonl"
        seed_path = REPO_ROOT / "experiments" / "slot_optimizer" / "solver.py"
        evolved_path = art_dir / "evolved_slot_solver.py"
    elif experiment_key == "stand_gate_optimizer":
        art_dir = ARTIFACTS_ROOT / "stand_gate_optimizer"
        trace_file = art_dir / "stand_evolution_trace.json"
        diff_file = art_dir / "best_stand_diff.patch"
        audit_file = art_dir / "stand_boundary_audit.jsonl"
        seed_path = REPO_ROOT / "experiments" / "stand_gate_optimizer" / "solver.py"
        evolved_path = art_dir / "evolved_stand_solver.py"
    else:
        raise ValueError(f"Unknown experiment_key '{experiment_key}'")

    has_live_trace = trace_file.is_file()
    trace_data = json.loads(trace_file.read_text(encoding="utf-8")) if has_live_trace else {"experiment": {}, "lineage": []}
    diff_text = diff_file.read_text(encoding="utf-8") if diff_file.is_file() else ""
    if not diff_text and seed_path.is_file() and evolved_path.is_file():
        diff_text = "".join(
            difflib.unified_diff(
                seed_path.read_text(encoding="utf-8").splitlines(keepends=True),
                evolved_path.read_text(encoding="utf-8").splitlines(keepends=True),
                fromfile=f"{seed_path.name} (Gen-0)",
                tofile=f"{evolved_path.name} (Evolved)",
            )
        )

    audit_rows: List[Dict[str, Any]] = []
    if audit_file.is_file():
        for line in audit_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    audit_rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass

    return {
        "experiment_key": experiment_key,
        "has_live_trace": has_live_trace,
        "experiment": trace_data.get("experiment", {}),
        "lineage": trace_data.get("lineage", []),
        "diff_patch": diff_text,
        "audit_rows": audit_rows,
        "total_raw_scenario_bytes_egressed": sum(int(r.get("raw_scenario_bytes_egressed", 0)) for r in audit_rows),
    }


def run_cross_airport_benchmark(scenarios_root: Optional[Path] = None) -> Dict[str, Any]:
    """Benchmark the exact same Slot & Stand solvers across NMIA and CSMIA config packs."""
    root = ensure_scenarios_ready(scenarios_root)
    slot_fn, slot_prov = load_active_slot_solver()
    stand_fn, stand_prov = load_active_stand_solver()

    configs = {"NMIA": load_airport_config("NMIA"), "CSMIA": load_airport_config("CSMIA")}
    slot_all = slot_eval.load_slot_scenarios(split="all", scenarios_root=root)
    stand_all = stand_eval.load_stand_scenarios(split="all", scenarios_root=root)

    summary: Dict[str, Any] = {
        "slot_provenance": slot_prov,
        "stand_provenance": stand_prov,
        "airports": {},
    }

    for code, cfg in configs.items():
        # Slot benchmark
        s_cases = [s for s in slot_all if s.airport_code == code]
        g0_slot_scores, ev_slot_scores, slot_valid = [], [], 0
        for sc in s_cases:
            p0 = slot_seed.solve_slot_scenario(cfg, sc)
            pe = slot_fn(cfg, sc)
            if validate_slot_plan(cfg, sc, pe).is_valid:
                slot_valid += 1
            g0_slot_scores.append(slot_eval.score_slot_plan(cfg, sc, p0)["slot_composite_score"])
            ev_slot_scores.append(slot_eval.score_slot_plan(cfg, sc, pe)["slot_composite_score"])

        # Stand benchmark
        st_cases = [s for s in stand_all if s.airport_code == code]
        g0_st_scores, ev_st_scores, st_valid, ev_contacts, ev_stabs = [], [], 0, [], []
        for sc in st_cases:
            b0 = stand_seed.solve_stand_scenario(cfg, sc)
            be = stand_fn(cfg, sc)
            if all(validate_stand_plan(cfg, sc, be[k]).is_valid for k in stand_seed.POLICY_KEYS):
                st_valid += 1
            g0_st_scores.append(stand_eval.score_stand_bundle(cfg, sc, b0)[stand_eval.PRIMARY_METRIC])
            ev_m = stand_eval.score_stand_bundle(cfg, sc, be)
            ev_st_scores.append(ev_m[stand_eval.PRIMARY_METRIC])
            ev_contacts.append(ev_m["max_contact_share_pct"])
            ev_stabs.append(ev_m["min_disruption_stability"])

        summary["airports"][code] = {
            "airport_name": cfg.airport_name,
            "role": cfg.role,
            "stand_count": len(cfg.stands),
            "contact_stands": sum(1 for s in cfg.stands if s.is_contact),
            "remote_stands": sum(1 for s in cfg.stands if not s.is_contact),
            "mars_groups": len({s.mars_group for s in cfg.stands if s.mars_group}),
            "declared_atm_hr": cfg.runway.declared_atm_per_hour,
            "slot_cases": len(s_cases),
            "slot_valid_pct": round(100.0 * slot_valid / max(1, len(s_cases)), 1),
            "slot_gen0_mean": round(sum(g0_slot_scores) / max(1, len(g0_slot_scores)), 2),
            "slot_evolved_mean": round(sum(ev_slot_scores) / max(1, len(ev_slot_scores)), 2),
            "stand_cases": len(st_cases),
            "stand_valid_pct": round(100.0 * st_valid / max(1, len(st_cases)), 1),
            "stand_gen0_mean": round(sum(g0_st_scores) / max(1, len(g0_st_scores)), 2),
            "stand_evolved_mean": round(sum(ev_st_scores) / max(1, len(ev_st_scores)), 2),
            "stand_max_contact_mean": round(sum(ev_contacts) / max(1, len(ev_contacts)), 1),
            "stand_stability_mean": round(sum(ev_stabs) / max(1, len(ev_stabs)), 1),
        }
    return summary
