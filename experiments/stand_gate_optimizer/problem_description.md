# Close-Behind Unified Stand & Gate Allocation Optimizer

Evolve a fast, deterministic Python algorithm inside the evolve block of `solver.py` implementing:
`solve_stand_scenario(config: AirportConfig, scenario: StandScenario) -> Dict[str, StandPlan]`

Return **3 strictly feasible, Pareto-diverse `StandPlan`s** with exact keys:
1. `"max_contact"` — maximize pax-weighted contact-stand (jetbridge) share & airline preferred-pier affinity.
2. `"min_disruption"` — minimize late gate/stand swaps from `baseline_stand_id` (especially within `trigger_time_min + 45`) and tows.
3. `"weather_resilience"` — maximize excess turnaround & MARS buffer slack between consecutive flights to absorb fog/squall delays.

## Objective (`stand_composite_score`, 0–100)
Each plan is scored on 4 KPIs (0–100, via `compute_plan_kpis`):
- `contact_stand_share_pct`: Pax-weighted contact-stand share (85%) + airline preferred-pier match (15%).
- `stability_score`: Preserving `baseline_stand_id` for unlocked flights (imminent swaps `<= trigger_time_min + 45` weighted 2x).
- `tow_and_buffer_score`: Low towing moves (45%) + mean excess turnaround/MARS slack up to 30m (55%).
- `connect_and_vip_score`: Pax-weighted short-connect transfer feasibility (65%) + VIP contact/VIP-capable stand compliance (35%).

`stand_composite_score` = **60%** mean balanced quality across all 3 plans + **30%** specialization (`10%` each: `max_contact` contact share, `min_disruption` stability, `weather_resilience` tow/buffer) + **10%** genuine non-dominated Pareto diversity (`compute_pareto_diversity`).

## 8 Hard Ramp Safety Gates (ANY violation on ANY policy -> `score=None`)
1. Every flight in `scenario.flights` appears once; `asgn.gate_id == config.stand_map[asgn.stand_id].gate_id`.
2. Locked flights (`f.is_locked`) MUST stay on `f.baseline_stand_id` with `requires_tow=False`.
3. Zero overlap with `scenario.blocked_stands[stand_id]` AOG intervals.
4. `icao_fits(f.icao_code, stand.max_icao_code)` and `sector_compatible(f.sector, stand.sector)` (`SWING` takes `DOM`/`INT`).
5. Zero same-stand overlap; gap `>= stand_buffer_widebody_min` (heavy `E`/`F`) else `stand_buffer_standard_min`; `SWING` sector flip needs `>= swing_sector_changeover_min`.
6. MARS conflicts (`stand.mars_conflicts_with`) cannot overlap within `mars_lock_buffer_min`.
7. If `requires_tow=True`: `tow_to_stand_id != stand_id` (valid ICAO/sector), `eibt_min + 25 <= tow_start_min`, `tow_start_min + tow_duration_min <= eobt_min - 15`.
8. Pure deterministic stdlib only; **p95 solve time `<= 500 ms`** for all 3 plans combined.

## Exact Data Model & Immutable Helpers (NEVER use `getattr`)
- `config`: `airport_code`, `stands`, `stand_map`, `airline_pier_preferences`, `turnaround_rules`, `terminal`, `transfer_time_min(s1, s2)`.
- `StandSpec`: `stand_id`, `gate_id`, `pier`, `is_contact`, `sector`, `max_icao_code`, `mars_group`, `mars_role`, `mars_conflicts_with`, `vip_capable`.
- `StandScenario`: `scenario_id`, `airport_code`, `trigger_time_min`, `weather_alert_active`, `blocked_stands`, `flights`, `flight_map`.
- `FlightTurnaround`: `flight_id`, `airline`, `sector`, `icao_code`, `pax_arr`, `pax_dep`, `baseline_stand_id`, `baseline_gate_id`, `eibt_min`, `eobt_min`, `is_locked`, `is_vip`, `short_connects` (`target_flight_id`, `pax_count`, `min_connect_min`).
- Immutable helpers in `solver.py`: `POLICY_KEYS`, `extract_stand_rules(config)`, `is_leg_feasible(config, scenario, stand_id, start_min, end_min, icao_code, sector, stand_occs)`, `compute_plan_kpis(config, scenario, plan)`, `compute_pareto_diversity(plans, kpis)`, `icao_fits`, `sector_compatible`, `is_heavy`.
- AST Guard blocks: `getattr`, `setattr`, `eval`, `exec`, `open`, `random`, `os`, `sys`, `time`.

## High-Impact Algorithmic Ideas
- **Baseline-Preserving Repair + Relocate/Swap Local Search:** For `min_disruption`, freeze non-conflicting baseline flights first and repair conflicts via minimal 1-move/2-swap ejection chains (falling back cleanly to heavy+INT constrained ordering if a flight gets blocked).
- **MARS & Contact Packing:** Place Code `F`/`E` widebodies first, protect MARS widebody bays when narrowbody demand peaks, co-locate short-connect flight pairs on the same pier, and place VIPs on `vip_capable` contact stands.
- **Fast KPI-Guided Polish:** Start from policy-tailored constructive plans and run deterministic single-flight relocate and pairwise-swap hill-climbing directly optimizing each policy's objective well under 500 ms.
