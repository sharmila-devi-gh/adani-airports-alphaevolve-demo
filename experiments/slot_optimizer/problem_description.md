# Wave-1 Slot Feasibility & Alternative-Slot Optimizer

Evolve a fast, deterministic Python algorithm inside the evolve block of `solver.py` implementing `solve_slot_scenario(config: AirportConfig, scenario: SlotScenario) -> SlotPlan`.

## Objective (`slot_composite_score`, 0–100)
Given `committed_slots` (immutable IATA historic slots), `incoming_requests` (peak-bank seasonal/ad-hoc/GA requests), and `weather_capacity_factor`, output a strictly feasible `SlotPlan` maximizing:
1. **Weighted Acceptance Rate (40%):** Priority-weighted credit (`APPROVED`=1.00, `SHIFTED`=0.92, `REJECTED`=0.00).
2. **Displacement Efficiency (25%):** Priority-weighted `1 - max(|arr - req_arr|, |dep - req_dep|) / max_acceptable_shift_min`. Fine 1–5 min shifts & turnaround elasticity beat coarse +15m bumps.
3. **Apron & MARS Headroom (20%):** Remaining widebody/MARS & narrowbody margin across newly assigned windows (`compute_assigned_apron_margin`), scaled by acceptance fraction.
4. **Top-3 Alternative Diversity (15%):** For every `SHIFTED` or `REJECTED` request, up to 3 distinct individually-feasible `SlotAlternative`s (`>= 5 min` apart) with distinct labels (`Closest Time`, `Zero Apron Contention`, `Peak-Smoothed`) and clear `reason` text.

## Hard Safety Gates (ANY single violation -> `score=None`)
1. Every incoming request appears once with valid status (`APPROVED`/`SHIFTED`/`REJECTED`).
2. `min_turn_min <= dep - arr <= max_turn_min` and `max(|arr - req_arr|, |dep - req_dep|) <= max_acceptable_shift_min`.
3. Neither arrival nor departure falls in `curfew_windows_min`.
4. Sliding 60-min movements `<= atm_60`; sliding 15-min movements `<= atm_15`.
5. Wake separation: `>= sep_heavy_behind_min` (2m) when Heavy (`E`/`F`) precedes Narrowbody (`B`/`C`), else `>= sep_standard_min` (1m).
6. Sliding 60-min Dom/Int passenger throughput `<= dom_pax_per_hour` / `int_pax_per_hour`.
7. Simultaneous widebodies & narrowbodies respect Hall-matching apron/MARS envelope (`mars_w`, `ded_w`, `ded_n` + `stand_buffer_min`).
8. Every listed `SlotAlternative` individually passes all gates against `committed_slots`.
9. Pure deterministic stdlib only; **p95 solve time `<= 500 ms`**.

## Exact Data Model & Immutable Helpers (NEVER use `getattr` or guess attributes)
- Call `lim = extract_capacity_limits(config, scenario)` (already defined in `solver.py`) for exact keys:
  `atm_60`, `atm_15`, `sep_standard_min`, `sep_heavy_behind_min`, `curfew_windows_min`, `dom_pax_per_hour`, `int_pax_per_hour`, `mars_w`, `ded_w`, `ded_n`, `stand_buffer_min`.
- Exact `AirportConfig` attributes: `config.runway`, `config.terminal_capacity`, `config.turnaround_rules` (NO `.terminals`).
- Exact `SlotRequest` attributes: `request_id`, `airline`, `flight_number`, `sector` (`"DOM"`/`"INT"`), `icao_code` (`"B"`/`"C"`/`"E"`/`"F"`), `pax_arr`, `pax_dep`, `requested_arr_min`, `requested_dep_min`, `min_turn_min`, `max_turn_min`, `max_acceptable_shift_min`, `priority_weight`, `is_vip`, `request_type`.
- Immutable helpers in `solver.py`: `committed_to_tuples(scenario)`, `extract_capacity_limits(config, scenario)`, `check_candidate_slot(config, scenario, active_flights, req, arr_min, dep_min)`, `compute_assigned_apron_margin(config, final_flights, assigned_flights)`, `compute_rolling_15min_load(flights, target_min)`, `is_heavy(icao_code)`, `format_hhmm(minute)`.
- AST Security Guard blocks: `getattr`, `setattr`, `eval`, `exec`, `open`, `random`, `os`, `sys`, `time`.

## High-Impact Algorithmic Ideas
- **O(1) Minute-Array Pre-Filter:** Precompute per-minute arrays (0..1800) for movement counts, heavy/light arrival-departure occupancy, Dom/Int pax prefix sums, and active widebody/narrowbody apron counts using `extract_capacity_limits()`. Screen hundreds of `(arr, dep)` pairs (including earlier negative shifts and turnaround stretch/compression) in microseconds, then confirm winners with `check_candidate_slot()` — cutting p95 latency below 25 ms!
- **Scarcity & Priority Packing + Local Search:** Sort by `priority_weight`, widebody/MARS scarcity, and fewest-feasible-windows; test multiple deterministic orderings or 1-swap ejections to pack more high-weight flights and maximize `compute_assigned_apron_margin`.
- **Pareto Top-3 Alternatives:** For each `SHIFTED`/`REJECTED` request, pick 3 feasible alternatives (`>= 5m` apart) optimizing (1) minimum shift (`Closest Time`), (2) maximum local apron headroom (`Zero Apron Contention`), and (3) minimum 15-min rolling runway load (`Peak-Smoothed`).
