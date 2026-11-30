# Simplified Live Demo Script — Pure LLM vs. Google Cloud AlphaEvolve
## Focus: Demo 1 — Airport Stand & Gate Allocation ("06:10 Fog Over Mumbai")

**Duration:** 6–8 minutes (2 tabs only — zero clutter!)  
**No airport background needed:** Every aviation term is explained in plain English below.  
**Core Punchline:**
- **Pure LLM** typically breaks **1–6+ hard ramp/MARS/buffer rules**, takes **5–25 seconds**, is **non-deterministic**, and requires **sending live flight schedules to an LLM on every event**.
- **Google Cloud AlphaEvolve** evolves pure deterministic Python offline against strict verifiers — delivering **0 hard violations (8/8 PASS)** in **`< 15 ms`**, with **0 runtime LLM tokens** and **0 raw data egress**.

> **Benchmark Note:** All schedules use synthetic airport replay data modeled on Navi Mumbai (NMIA) & Mumbai (CSMIA) physics. Real airport baselines are captured inside the customer VPC during a shadow pilot.

---

## 1. Plain-English Airport Glossary (2-Minute Presenter Prep)

Use these everyday analogies if anyone asks (or to feel 100% confident presenting):

| Term on Screen | What It Actually Means (Plain English) |
| :--- | :--- |
| **Stand vs. Gate** | A **Stand** is the physical parking spot on the tarmac for an airplane. A **Gate** is the terminal door passengers walk through to board that spot. |
| **Contact Stand vs. Remote Stand** | **Contact Stand** = has a jetbridge (passengers walk straight onto the plane — best experience). **Remote Stand** = parked far away on the tarmac; passengers must take a shuttle bus (slow, hurts ratings, causes missed connections). |
| **MARS** *(Multi-Aircraft Ramp System)* | A flexible "convertible" parking bay. It can hold **EITHER 1 giant widebody plane** (like a Boeing 777 on `S12`) **OR 2 smaller narrowbody planes side-by-side** (`S12A` + `S12B`) — **never both at once!** Preventing those from overlapping is called a **MARS lock**. |
| **ICAO Code (`B`, `C`, `E`, `F`)** | Plane wingspan size classes (like compact / SUV / truck / semi-truck parking spaces): **`B`** = private jet, **`C`** = standard domestic plane (Airbus A320 / Boeing 737), **`E`** = large widebody (Boeing 777 / 787), **`F`** = superjumbo (Airbus A380). A bigger plane physically cannot park in a smaller spot. |
| **AOG** *(Aircraft on Ground)* | A plane had a mechanical breakdown at a gate and cannot move, shutting down that parking spot (and its linked MARS spots) for hours. In our demo, **`S14` goes AOG**, locking `S14`, `S14A`, and `S14B`. |
| **Tail Swap** | An airline swaps the scheduled airplane at the last minute. In our demo, **Air India `AI-612`** swaps from a small Code `C` (A320) to a huge Code `E` (Boeing 777) — so it no longer fits its original spot `S12A`! |
| **DOM / INT / SWING Stands** | **DOM** = Domestic passengers only; **INT** = International (customs/immigration zone). **SWING** = a gate that can switch between Domestic and International, *but* requires a mandatory **25-minute security sweep** ("changeover buffer") between them. |
| **Turnaround Buffer** (`EIBT` / `EOBT`) | `EIBT` = arrival parking time; `EOBT` = departure pushback time. Between one plane leaving a stand and the next arriving, airports enforce a mandatory **15-minute** (small plane) or **20-minute** (widebody) safety cushion so baggage/fuel trucks clear safely. |
| **Locked (On-Blocks) Flight** | A plane that has **already landed and parked** at its gate before 06:10. You cannot magically teleport it to another stand! |
| **Short-Connect Passengers** | Transit passengers with a tight layover (e.g., 38 passengers transferring from `AI-101` to `6E-405`). If they get put on a remote bus stand, they miss their connection. |
| **Pareto-Optimal Plans** | Instead of forcing one rigid schedule, offering **3 equally safe (8/8 PASS) options** with transparent trade-offs: **Option A** (most jetbridges), **Option B** (fewest disruptive last-minute gate changes), **Option C** (biggest delay cushion for fog). |
| **L1 Advisory vs. L2 Approval** | **L1** = system only recommends; **L2** = human duty manager clicks **Approve** before gate changes go live to passenger display boards. |

---

## 2. Pre-Demo Launch (2 Commands)

```bash
# Make sure you ran live baselines & evolution on Cloudtop once beforehand:
#   python3 scripts/run_pure_llm_baseline.py --experiment stand --include-direct-hero
#   python3 scripts/run_stand_evolution.py --max-programs 20 --concurrency 4

source .venv/bin/activate
streamlit run frontend/app.py
```

In the left sidebar, confirm **`Demo 1 — Stand & Gate Allocation (Primary)`** is selected (this is the default). You will only use **2 tabs**.

---

## 3. Simple 4-Step Live Walkthrough (6–8 Minutes)

### Step 1 — Set the Scene `(0:00 – 1:00)`
- **Screen:** Top banner + **`1. Live Stand & Gate Optimizer (Aviio Gantt)`** with `STAND_HERO_01 — 06:10 Fog Over Mumbai` selected.
- **Say:**
  > *"Let's look at a real high-stakes math problem every major airport faces daily. It's 06:10 AM during morning fog. Thirty-three flights need parking spots across 22 gates — and three things break at once: fog shifts arrival times, a gate (`S14`) goes out of service because a plane broke down, and an airline swaps a small domestic plane for a giant Boeing 777 that no longer fits its gate.*
  >
  > *Today I want to show you why **prompting a Pure LLM fails** on this class of problem — and how **Google Cloud AlphaEvolve** solves it in milliseconds with 100% verified safety."*

---

### Step 2 — Tab 1: Show the Broken Schedule → AlphaEvolve Fix `(1:00 – 3:30)`
- **Click 1 — Select `🔴 Disrupted Baseline (Unresolved Hard Conflicts)`:**
  - Point to the red **`FAIL`** safety card, red conflict bars on the Gantt chart, and the red **`AOG BLOCKED`** bands on `S14/S14A/S14B`.
  - Point out that **`✅ L2 Approve & Release`** at the bottom is **disabled** — unsafe schedules cannot be released.
  - **Say:** *"Without re-planning, 4 hard physical safety rules are broken — a Boeing 777 is assigned to a small spot, a jumbo jet overlaps a broken gate, and adjacent flexible bays (MARS) collide."*
- **Click 2 — Select `⚪ Gen-0 Remote-First Baseline`:**
  - **Say:** *"A simple legacy rule clears the safety conflicts (`8/8 PASS`), but it does it lazily — pushing lots of flights out to remote bus stands and reshuffling almost every gate."*
- **Click 3 — Click `🟢 Option A: Max Contact Stands`, then `🔵 Option B: Min Disruption`, then `🟡 Option C: Weather Buffer Resilience`:**
  - **Say:** *"Now look at AlphaEvolve. In **under 15 milliseconds** — with zero LLM calls at runtime — it generates **3 safe (8/8 PASS) options** so the duty manager picks the business trade-off they want: Option A puts the most passengers on jetbridges, Option B avoids last-minute gate swaps, and Option C leaves extra time cushions in case the fog worsens."*
- **Click 4 (Governance):** Click **`✅ L2 Approve & Release`**, then **`🛑 Kill-Switch: Revert to L1 Advisory`**.
  - **Say:** *"Humans stay in control — 1-click release only unlocks when all 8 safety checks pass, with an instant kill-switch and audit log."*

---

### Step 3 — Tab 2: Pure LLM vs. AlphaEvolve `(3:30 – 5:30)` *(Main Punchline!)*
- **Click:** **`2. Pure LLM vs. AlphaEvolve & Verifiers`**
- **Point to the Red vs. Green Executive Contrast Banner & Operational Reality Matrix:**
  - **Say:**
    > *"Now to the most important question: **Why not just prompt Gemini directly?** Look at the side-by-side comparison:*
    >
    > - ***Pure LLM (Direct Prompting):** Typically breaks **1–6+ hard ramp/MARS/buffer rules** across 33 flights, takes **5–25 seconds** per trigger, is **non-deterministic** (different answer every run), and requires **sending sensitive live flight schedules to an LLM on every event**.*
    > - ***Pure LLM Mode B (One-Shot Code):** Even if you ask an LLM once to write Python code without a verifier loop, it regularly gets **DISQUALIFIED** on unseen edge cases (like MARS locks or AOG blocks) or produces weak scores.*
    > - ***Google Cloud AlphaEvolve:** Runs Gemini **offline** in a closed feedback loop against strict automated verifiers to discover a better Python algorithm. In production, you run pure deterministic Python: **0 hard violations (8/8 PASS)** in **`< 15 ms`**, **0 runtime LLM tokens**, and **0 raw data egress**."*
- **Point to the Mode B Bar Chart (`Gen-0` vs. `Pure LLM One-Shot` vs. `AlphaEvolve Winner`)** and *(if run)* expand the **Direct LLM Hard Safety Violations** table showing real violations caught by the verifier.

---

### Step 4 — Tab 2 (Bottom): What Are the Verifiers Used? `(5:30 – 7:00)`
- **Scroll to:** **`What Are the Verifiers Used? (3-Tier Deterministic Gate Funnel)`** right on Tab 2.
- **Say:**
  > *"AlphaEvolve is only as trustworthy as its verifiers. Every candidate program — and every Pure LLM baseline — is judged locally inside an isolated sandbox by **3 strict verifier tiers**:*
  >
  > 1. ***Tier 1 — Code Security, Determinism & Speed Verifier:*** *Inspects the Python syntax tree (AST) to block randomness, file/network access, or sneaky reflection (`random`, `os`, `eval`, `getattr`); ensures zero edits outside the allowed evolve block; runs the solver twice to prove identical outputs; and enforces a hard `<= 500 ms` speed cap.*
  > 2. ***Tier 2 — 8 Hard Physical Ramp Safety Verifiers (Zero Tolerance):*** *Checks every single flight across all 3 plans for: (1) valid stand & matching gate, (2) already-parked locked flights never moved, (3) zero overlap with broken AOG stands, (4) wingspan size fit, (5) Domestic vs. International security zones, (6) mandatory 15–20 min turnaround & 25 min Swing security sweep buffers, (7) MARS widebody vs. twin-narrowbody locks, and (8) legal tow timing. **One single violation anywhere = DISQUALIFIED (`score = None`).***
  > 3. ***Tier 3 — Business Quality & Overfitting Verifier (0–100 Score):*** *Only programs that pass Tiers 1 & 2 at 100% earn a score combining jetbridge passenger share, minimized late gate swaps, delay buffer slack, short-connect/VIP protection, and Top-3 Pareto diversity. Crucially, AlphaEvolve trains on **14 scenarios** and is independently audited on **5 unseen held-out scenarios** + **1 hero scenario** to prove real generalization."*
- *(Optional for architects)* Expand **`Inspect Real AlphaEvolve Python Diff`** to show that the output is clean, human-reviewable Python code with `0` raw scenario bytes sent to the cloud.

---

## 4. Quick 5-Question Q&A Cheat Sheet

| Question | Simple Answer |
| :--- | :--- |
| **"Can AlphaEvolve ever hallucinate an unsafe gate?"** | **No.** No LLM runs at production time — only deterministic Python runs, and every output is double-checked by our 8 hard safety verifiers before the L2 Approve button even unlocks. |
| **"Does our live airport flight data go to Google's LLM?"** | **No — 0 bytes.** During offline evolution, all flight scenarios stay inside your VPC; only Python code and anonymous 0–100 scores cross to AlphaEvolve. At runtime, everything executes locally. |
| **"Why is this better than traditional OR solvers (like Gurobi)?"** | Traditional solvers take weeks of PhD linear modeling and struggle to stay under real-time budgets with messy rules like MARS locks, Swing sweeps, and 3 Pareto trade-offs. AlphaEvolve evolves custom domain heuristics directly against your exact Python rules in minutes, running in `< 15 ms` with zero solver license fees. |
| **"What if our airport adds gates or changes rules?"** | Airport layout and rules live in a simple JSON config file — swap the JSON (e.g., NMIA → CSMIA) with zero code changes, or re-run a 5-minute AlphaEvolve refresh. |
| **"Do you have another use case?"** | Yes — toggle **`Demo 2 — Slot Feasibility`** in the sidebar to see the exact same AlphaEvolve + 3-tier verifier architecture solving upstream runway & terminal slot allocation! |
