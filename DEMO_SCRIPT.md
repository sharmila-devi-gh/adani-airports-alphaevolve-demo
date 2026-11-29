# Live Demo Script & Presenter Talk Track
## Adani Airports (AAHL) — Google Cloud AlphaEvolve Dual Airside Optimizer

**Target Audience:** Airport COO / AOCC Leadership, Digital Transformation / Aviio Product Owners, Enterprise & AI Architects  
**Duration:** 12 minutes (+ 3–5 min Q&A) · *(Includes a 3-minute condensed executive flow at the end)*  
**Core Message:** Google Cloud **AlphaEvolve** discovers superior, safety-verified optimization algorithms **offline** and ships **sub-second, deterministic Python code** to production — delivering **0 hard safety violations (8/8 PASS)** in **`< 15 ms`**, with **0 runtime LLM tokens** and **0 raw operational data egress**.

> **Benchmark Transparency Note:** All scenarios in this demo (`NMIA` and `CSMIA`, 40 deterministic replay cases) use **illustrative synthetic schedules** modeled on realistic ICAO/MARS/curfew physics. True airport baseline KPIs are captured during Days 1–30 shadow replay inside the customer VPC.

---

## 0. Pre-Flight Checklist (5 Minutes Before the Meeting)

Run from `adani-airports-alphaevolve-demo/`:

1. **Confirm live artifacts are present** *(optional but strongly recommended for maximum impact in Tabs 3 & 4)*:
   - `artifacts/slot_optimizer/evolved_slot_solver.py` & `slot_evolution_trace.json`
   - `artifacts/stand_gate_optimizer/evolved_stand_solver.py` & `stand_evolution_trace.json`
   - `artifacts/pure_llm_baseline/slot_oneshot_result.json`, `stand_oneshot_result.json`, `stand_direct_llm_hero.json`
2. **Launch the UI** (either local or your deployed Cloud Run URL):
   ```bash
   source .venv/bin/activate
   streamlit run frontend/app.py
   ```
3. **Check the left sidebar:**
   - Verify both **Exp #1** and **Exp #2** show the green **`● Live AlphaEvolve Winner`** pill *(if you haven't run one yet, the amber `◐ Reference Preview` pill clearly explains it — never fake provenance)*.
   - Keep browser zoom at **100%** so all 6 KPI cards and the Gantt chart fit cleanly above the fold.

---

## 1. Minute-by-Minute Walkthrough (12 Minutes)

### Opening — Framing the Airside Optimization Problem `(0:00 – 1:30)`

- **Screen:** Start on the top header banner (Tab 1 visible).
- **Say:**
  > *"Airside operations have two tightly coupled scheduling bottlenecks: upstream **Slot Feasibility** (deciding which seasonal, ad-hoc, and GA requests fit within runway, wake-separation, terminal pax, and apron caps) and downstream **Stand & Gate Allocation** (re-planning 22+ stands during morning fog, AOG stand blocks, and aircraft tail swaps).*
  >
  > *Most teams hit a wall between two extremes: static legacy rules that leave capacity and jetbridges on the table, or prompting an LLM directly — which is too slow, non-deterministic, and unsafe for ramp physics.*
  >
  > *Today we'll show a third paradigm: **Google Cloud AlphaEvolve**. AlphaEvolve uses Gemini **offline** to evolve and mathematically verify better Python optimization code against our exact hard safety rules. In production, we run **pure deterministic Python** — sub-second, zero runtime LLM tokens, zero hallucinations, and zero flight data leaving your VPC."*

---

### Act 1 — Tab 1: Wave-1 Slot Feasibility Workbench (`Score`) `(1:30 – 3:30)`

- **Click:** Ensure **`1. Wave-1 Slot Feasibility (Score)`** is active and **`SLOT_HERO_01 [NMIA · HERO]`** is selected.
- **Point out the KPI Row:**
  > *"Here is NMIA's morning arrival bank with 36 immutable historic slots and 6 incoming high-priority requests. Look at the baseline — a naive FIFO `+15/+30/+45m` bump rule pushes requests straight into the `07:05` MARS apron saturation wall and gets **0% acceptance** on this peak bank."*
  >
  > *"Now look at the AlphaEvolve Slot Optimizer running live right here in milliseconds: it checks bidirectional fine shifts, turnaround elasticity, and MARS headroom, clears all **8/8 hard safety gates** (hourly & 15-min runway caps, wake separation, Dom/Int pax/hr, curfew, and Hall-matching MARS envelope), and unlocks valid slots without touching a single historic slot."*
- **Live Interaction (Wow Moment #1):**
  - **Drag** the **`Weather Runway Capacity Factor`** slider from `1.00` down to **`0.85`** (simulating Mumbai morning fog reducing runway acceptance rate).
  - Watch the red dashed **15-Min Declared Cap** line drop and the entire schedule re-optimize **instantly**.
  - **Click** **`Inspect Ranked Top-3 Workable Alternatives & Constraint Reasoning`**:
    > *"Notice we don't just return 'Rejected' — for every shifted or blocked request, the Slot Coordinator gets up to 3 individually verified workable alternatives labeled by trade-off (`Closest Time`, `Zero Apron Contention`, `Peak-Smoothed`) with exact constraint reasoning attached."*

---

### Act 2 — Tab 2: Stand & Gate Gantt Console (`Aviio`) `(3:30 – 6:30)`

- **Click:** **`2. Stand & Gate Gantt Console (Aviio)`** → confirm **`STAND_HERO_01 [NMIA · HERO] — 06:10 Fog Over Mumbai`** is selected.
- **Click:** Expand **`⚡ Live Disruption Triggers`**:
  > *"At 06:10, four real-world disruptions hit NMIA simultaneously: fog compresses inbound ETAs, **AI-611/AI-612** swaps from a narrowbody A320 on `S12A` to a widebody **B777 (Code E)** — breaking wingspan and MARS locks — **Stand S14 goes AOG** locking the entire `MARS_3` bay (`S14/S14A/S14B`) and displacing a Code F **LH-756**, while **38 international short-connect passengers** need to transfer from `AI-101` to `6E-405` alongside a VIP charter."*
- **Click Sequence on the Radio Selector (Visual Storytelling!):**
  1. **Click `🔴 Disrupted Baseline (Unresolved Hard Conflicts)`:**
     - Point to the red **`FAIL`** KPI card, the crimson conflict bars on the Gantt, and the red hatched **`AOG BLOCKED`** zones on `S14/S14A/S14B`.
     - Point out that the **`✅ L2 Approve & Release`** button at the bottom is **physically disabled** whenever hard safety violations > 0.
  2. **Click `⚪ Gen-0 Remote-First Baseline`:**
     - *"A conservative legacy heuristic clears the conflicts quickly — `8/8 PASS` — but how? It dumps disrupted flights out to remote stands (hurting contact-stand share and busing passengers) and causes massive late gate swaps."*
  3. **Click `🟢 Option A: Max Contact Stands` → `🔵 Option B: Min Disruption` → `🟡 Option C: Weather Buffer Resilience`:**
     - *"Instead of forcing one rigid answer, AlphaEvolve evolved a single deterministic solver that generates **3 genuinely distinct, Pareto-optimal re-plans simultaneously in milliseconds**, every single one verified **8/8 PASS**:*
       - ***Option A** maximizes jetbridge/contact-stand passenger share and airline pier affinity.*
       - ***Option B** protects gate stability — minimizing disruptive late gate swaps near trigger time.*
       - ***Option C** maximizes excess turnaround and MARS buffer slack so a second 15-minute fog wave won't trigger domino conflicts."*
- **Scroll slightly to the Pareto Scatter + Governance Controls (Wow Moment #2):**
  - Point to the **Pareto Frontier scatter plot** (showing all 3 AlphaEvolve options dominating Gen-0 on Contact % vs. Stability).
  - Read two bullets from the **AOCC Duty Manager Executive Briefing**.
  - **Click `✅ L2 Approve & Release`** → green confirmation toast + entry appears in the **Immutable Session Governance Audit Trail**.
  - **Click `🛑 Kill-Switch: Revert to L1 Advisory`** → *"One click instantaneously reverts the console to advisory-only mode with full audit logging."*

---

### Act 3 — Tab 3: Pure LLM vs. AlphaEvolve `(6:30 – 8:30)`

- **Click:** **`3. Pure LLM vs. AlphaEvolve`**
- **Say (Pause here — this directly answers the #1 executive question!):**
  > *"Every executive rightly asks: 'Why do we need AlphaEvolve instead of just prompting Gemini directly with our flight schedule?' This tab gives you the honest, measured side-by-side answer."*
- **Point to the Red vs. Green Executive Contrast Cards & Operational Reality Matrix:**
  > *"When you prompt a **Pure LLM directly** as a live schedule solver, it typically breaks **1–6+ hard ramp/MARS/buffer rules**, takes **5–25 seconds** per trigger, is **non-deterministic** across repeated runs, and forces you to **send live flight schedules to an LLM on every operational event**.*
  >
  > ***AlphaEvolve** flips every single one of those axes: **0 hard violations (8/8 PASS)**, **`< 15 ms`** local execution (~1,000× faster), **100% deterministic**, **0 runtime LLM tokens**, and **0 raw data egress**."*
- **Point to the Mode B Grouped Bar Chart (`Gen-0` vs. `Pure LLM One-Shot Code` vs. `AlphaEvolve Winner`):**
  > *"We even tested **Mode B** — giving Gemini the exact same specification and seed file to write `solver.py` in a single shot without AlphaEvolve's iterative verifier loop. Look across Train, Unseen Held-Out, and Hero: without verifier-guided evolution, one-shot LLM code either gets **DISQUALIFIED** by our AST/safety verifier on unseen edge cases or plateaus well below AlphaEvolve's Pareto frontier."*
- *(If live direct hero audit is populated)* Expand **`Inspect Hard Safety Violation(s) Caught on Direct LLM Output`** to show real MARS/buffer/AOG violations caught by `validate_stand_plan`.

---

### Act 4 — Tab 4: AlphaEvolve Discovery Studio `(8:30 – 10:30)`

- **Click:** **`4. AlphaEvolve Discovery Studio`** (toggle between Exp #1 and Exp #2).
- **Walk through the 3 proof elements:**
  1. **Evolutionary Learning Curve:** *"Every blue dot is a verified-safe candidate; every red `X` is a candidate automatically caught and rejected by our 3-tier AST, latency, or 8-gate safety verifier — and that exact diagnostic feedback guides the next generation up the green frontier. Critically, we evolve strictly on 14 training cases and verify generalization on 5 **unseen held-out** cases."*
  2. **Real Python Code Diff (`Gen-0 → AlphaEvolve Winner`):** *"No opaque neural black box — your engineering and safety teams can code-review, unit-test, and version-control the exact Python diff AlphaEvolve discovered inside `# EVOLVE-BLOCK`."*
  3. **Zero-Data-Egress Privacy Audit:** *"Look at the `raw_scenario_bytes_egressed` column: **`0` bytes on every single iteration**. Only the Python algorithm snippet and anonymous scalar scores cross to Google Cloud; your schedules never leave the airport VPC."*

---

### Act 5 — Tab 5: NMIA ↔ CSMIA Portability & 90-Day Plan `(10:30 – 12:00)`

- **Click:** **`5. NMIA ↔ CSMIA Portability & 90-Day Plan`**
- **Say:**
  > *"Adani doesn't operate one airport — you operate a diverse portfolio from greenfield **NMIA** to high-density brownfield **CSMIA** (T1/T2 split, 10 remote bays). Look at this live 40-scenario benchmark: the **exact same evolved Slot and Stand Python algorithms** achieve **100% hard safety compliance** and double-digit lift across **both** NMIA and CSMIA with **zero code changes** — purely by swapping declarative JSON airport config packs."*
- **Close on the 30/60/90-Day Roadmap Table:**
  > *"Our recommended path is deliberately low-risk: **Days 1–30**, run purely offline shadow replay on 30 days of historical NMIA/CSMIA logs inside your VPC to capture real baselines and evolve site-tuned solvers; **Days 31–60**, run L1 side-by-side advisory inside Aviio; **Days 61–90**, enable 1-click L2 Duty Manager release with instant L1 kill-switch and replicate across the AAHL network via config packs."*

---

## 2. Executive & Technical Q&A Cheat Sheet

| Likely Question | Crisp, Credible Answer |
| :--- | :--- |
| **"How is AlphaEvolve different from a traditional MIP/CP solver (Gurobi / CPLEX / OR-Tools)?"** | Traditional MILP/CP solvers require weeks of OR PhD modeling to linearize non-linear rules (MARS adjacency buffers, SWING changeover gaps, short-connect transfer times, Pareto diversity) and often stall beyond real-time latency budgets under disruption. AlphaEvolve automatically discovers **custom domain-specific heuristics + local search** directly against your exact non-linear Python verifier — running in **`< 15 ms`** with zero commercial solver seat licenses. (And it can even evolve warm-starts/heuristics *around* OR-Tools if desired!) |
| **"Can the optimizer ever hallucinate an unsafe gate or break an ICAO/MARS rule?"** | **No.** First, no LLM runs at production time — only deterministic Python executes. Second, every single output plan is re-audited at runtime by our immutable **8-gate hard safety verifier** (`domain/validators.py`), and the L2 release gate is physically locked if `hard_violation_count > 0`. |
| **"Does our confidential flight, airline, or passenger schedule leave our VPC?"** | **No — `0` raw operational bytes egress.** During offline discovery, all replay scenarios stay inside your VPC; only the seed Python code and anonymized scalar scores (`0–100`) reach the AlphaEvolve API. At runtime, the evolved Python runs 100% locally inside your VPC / Cloud Run. |
| **"What happens when airport geometry or rules change (e.g., new pier or curfew update)?"** | Physical stands, MARS locks, wingspan caps, buffers, and curfews live in declarative **JSON config packs** (`nmia_config.json`, `csmia_config.json`), completely decoupled from the solver code. For major structural shifts, you simply re-run a 5-minute offline AlphaEvolve refresh against updated replay logs. |
| **"Why not just use an agentic LLM + MCP servers for this?"** | LLMs excel at unstructured judgment, communication, and orchestration — whereas combinatorial airside math is **"an optimizer's job"**. Shipping the evolved solver as a lean, sub-second deterministic function gives you 1,000× lower latency and 100% safety today, and it can effortlessly be wrapped as a tool/API inside any future agentic platform (e.g., Aviio / ADK) whenever you're ready. |
| **"Are these numbers from real Adani airport data?"** | No — these are **illustrative synthetic NMIA/CSMIA benchmarks** built to demonstrate the exact constraint physics and safety verifiers safely. True production lift is quantified in **Days 1–30** using AAHL's own historical replay logs inside your VPC. |

---

## 3. Condensed 3-Minute Executive Pitch (If Time Gets Cut Short)

If the meeting is compressed to 3 minutes, hit **3 screens only**:
1. **Tab 2 (`STAND_HERO_01`):** Toggle **`🔴 Disrupted Baseline`** (red AOG/MARS conflicts, release locked) → **`🟢 Option A: Max Contact`** & **`🔵 Option B: Min Disruption`** (`8/8 PASS` in `< 15 ms`, Pareto scatter, click **L2 Approve** + **L1 Kill-Switch**). *(90 sec)*
2. **Tab 3 (`Pure LLM vs. AlphaEvolve`):** Highlight the red/green executive cards (*Pure LLM breaks 1–6+ hard rules in 5–25s vs. AlphaEvolve 0 violations in `< 15 ms` with 0 runtime tokens & 0 data egress*) + Mode B bar chart. *(60 sec)*
3. **Tab 5 (`NMIA ↔ CSMIA`):** Show 100% hard-safe generalization across both airports with zero code changes + 30/60/90-day low-risk shadow pilot. *(30 sec)*
