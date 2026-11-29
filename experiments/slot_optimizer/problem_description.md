# Wave-1 Slot Feasibility & Alternative-Slot Optimizer

## Objective
Evolve a fast, deterministic Python combinatorial optimization algorithm inside `# EVOLVE-BLOCK-START` / `# EVOLVE-BLOCK-END` in `solver.py` implementing `solve_slot_scenario(config, scenario) -> SlotPlan`.

Given an `AirportConfig` (`NMIA` or `CSMIA`) and a `SlotScenario` containing:
- `committed_slots`: Historic/already-approved flight pairs in `Score` (immutable, protected under IATA grandfather rights).
- `incoming_requests`: A peak-bank surge of seasonal new, ad-hoc airline, and General Aviation (GA) slot requests (each with `priority_weight`, `is_vip`, `sector`, `icao_code`, `pax_arr`, `pax_dep`, `requested_arr_min`, `requested_dep_min`, `min_turn_min`, `max_turn_min`, and `max_acceptable_shift_min`).
- `weather_capacity_factor`: Temporary Runway Acceptance Rate (AAR) scaling (e.g. 0.80–1.00 during fog or monsoon squalls).

The solver must produce a strictly feasible `SlotPlan` maximizing `slot_composite_score` (0–100) across four coupled objectives:
1. **Weighted Acceptance Rate (40%):** Maximize priority-weighted acceptance of incoming requests (`APPROVED` = 1.00 credit, `SHIFTED` = 0.92 credit, `REJECTED` = 0.00). High-priority widebodies, VIP charters, and seasonal requests carry higher `priority_weight`.
2. **Schedule Displacement Efficiency (25%):** Minimize `max(|assigned_arr - req_arr|, |assigned_dep - req_dep|)` across granted slots. Fine 1–10 min shifts and flexible turnaround adjustments within `[min_turn_min, max_turn_min]` outperform coarse +15/+30 min bumps.
3. **Downstream Apron & MARS Headroom (20%):** Preserve widebody/MARS and narrowbody apron buffer during peak banks so downstream Stand & Gate Allocation inherits a resilient schedule rather than a fragile one.
4. **Top-3 Workable Alternative Diversity & Reasoning (15%):** For every request that cannot be approved as-is (`SHIFTED` or `REJECTED`), provide up to 3 distinct, individually feasible `SlotAlternative` options (separated by >= 5 min) representing meaningful trade-offs (`Closest Time`, `Zero Apron Contention`, `Peak-Smoothed`) with clear operational reasoning strings.

## Hard Safety Constraints (ANY single violation returns `score=None`)
1. **Completeness:** Every incoming request appears exactly once with valid status (`APPROVED`, `SHIFTED`, or `REJECTED`) and consistent assigned times.
2. **Turnaround & Shift Bounds:** `min_turn_min <= dep - arr <= max_turn_min` and `max(|arr - req_arr|, |dep - req_dep|) <= max_acceptable_shift_min`.
3. **Curfew Compliance:** No arrival or departure inside `config.runway.curfew_windows_min`.
4. **Runway Declared Capacity:** Every sliding 60-min window `<= int(declared_atm_per_hour * weather_capacity_factor)` and every rolling 15-min window `<= int(declared_atm_per_15min * weather_capacity_factor)`.
5. **Wake-Turbulence Separation:** Single-runway separation `>= min_separation_heavy_behind_min` (2 min) when a Heavy (`E`/`F`) precedes a Narrowbody (`B`/`C`), and `>= min_separation_standard_min` (1 min) otherwise.
6. **Terminal Pax/Hr Caps:** Every 60-min window stays within `dom_pax_per_hour` and `int_pax_per_hour`.
7. **Apron / MARS Envelope:** Simultaneous widebodies and narrowbodies stay within the exact Hall-matching physical bay envelope.
8. **Alternative Feasibility:** Every listed `SlotAlternative` must individually satisfy all hard constraints against `committed_slots` and include a non-empty `label` and `reason`.
9. **Determinism & Latency:** Pure Python standard library only (no `random`, `time`, `os`, `sys`, or I/O); strictly deterministic; p95 solve time `< 500 ms` per scenario.

## Exact Data Model & Immutable Helpers (Do NOT use `getattr` or guess field names)
- Use the immutable helper `extract_capacity_limits(config, scenario)` (already imported in `solver.py`) to obtain exact caps as a dict:
  `{"atm_60", "atm_15", "sep_standard_min", "sep_heavy_behind_min", "curfew_windows_min", "dom_pax_per_hour", "int_pax_per_hour", "mars_w", "ded_w", "ded_n", "stand_buffer_min"}`.
- Exact `AirportConfig` fields: `config.runway` (`declared_atm_per_hour`, `declared_atm_per_15min`, `min_separation_standard_min`, `min_separation_heavy_behind_min`, `curfew_windows_min`), `config.terminal_capacity` (`dom_pax_per_hour`, `int_pax_per_hour`), `config.turnaround_rules` (`stand_buffer_standard_min`). (There is NO `config.terminals` attribute.)
- Exact `SlotRequest` fields: `request_id`, `airline`, `flight_number`, `sector` (`"DOM"`/`"INT"`), `icao_code` (`"B"`/`"C"`/`"E"`/`"F"`), `pax_arr`, `pax_dep`, `requested_arr_min`, `requested_dep_min`, `min_turn_min`, `max_turn_min`, `max_acceptable_shift_min`, `priority_weight`, `is_vip`, `request_type`.
- Exact immutable helpers already in `solver.py`: `committed_to_tuples(scenario)`, `extract_capacity_limits(config, scenario)`, `check_candidate_slot(config, scenario, active_flights, req, arr_min, dep_min)`, `compute_assigned_apron_margin(config, final_flights, assigned_flights)`, `compute_rolling_15min_load(flights, target_min)`, `is_heavy(icao_code)`, `format_hhmm(minute)`.
- AST Security Guard: NEVER call `getattr`, `setattr`, `eval`, `exec`, `open`, or import `random`, `os`, `sys`, `time`.

## Algorithmic Exploration Ideas
- **Fast Pre-Filtering via Precomputed Minute Arrays:** Calling `check_candidate_slot` hundreds of times per request is exact but slow (`~0.25 ms` per call). Precomputing lightweight per-minute occupancy arrays (runway movement counts, wake separation occupancy, terminal pax rolling sums, widebody/narrowbody apron counts) lets you screen thousands of `(arr, dep)` candidates in microseconds and call `check_candidate_slot` only to confirm feasible candidates!
- **Priority & Scarcity Ordering:** Order requests by `priority_weight`, widebody/MARS scarcity (`E`/`F`), VIP status, and feasibility tightness (fewest feasible windows first) instead of FIFO.
- **Bidirectional Fine-Grained Search + Turnaround Elasticity:** Explore both negative (earlier) and positive (later) 1-minute increments plus stretching/compressing turnaround within `[min_turn_min, max_turn_min]` to fit narrow runway/wake/apron gaps.
- **Congestion Shadow Pricing & Multi-Start / Local Search:** Evaluate multiple orderings or perform swap/ejection local search (e.g., shifting a low-priority narrowbody onto an off-peak shoulder to unlock a high-priority slot or boost `compute_assigned_apron_margin`) well within the 500 ms budget.
- **Pareto Alternative Ranking:** Explicitly select up to 3 distinct alternatives (`>= 5 min` apart) optimizing (1) `Closest Time` (min displacement), (2) `Zero Apron Contention` (max apron/MARS margin), and (3) `Peak-Smoothed` (lowest 15-min rolling runway load).
