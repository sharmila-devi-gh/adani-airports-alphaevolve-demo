# Simplified Live Demo Script — Pure LLM vs. Google Cloud AlphaEvolve
## Adani Airports — Stand & Gate Disruption Recovery ("06:10 Fog Over Mumbai")

**Duration:** 5–7 minutes (Single-page Control Tower: **STEP 1 → STEP 4**, zero tab switching!)  
**No airport background needed:** Every aviation term is explained in plain English below.  
**Core Punchline:**
- **Pure LLM (`gemini-3.8-flash`)** typically breaks **1–6+ hard ramp/MARS/buffer rules** (3 live violations caught here!), takes **5–25 seconds** (`4.4s` measured), is **non-deterministic**, and requires **sending live flight schedules to an LLM on every event**.
- **Google Cloud AlphaEvolve** evolves pure deterministic Python offline against strict verifiers — delivering **0 hard violations (8/8 PASS)** in **`< 15 ms`** (`~6 ms` measured!), with **0 runtime LLM tokens** and **0 raw data egress**.

> **Benchmark Note:** All schedules use synthetic airport replay data modeled on Navi Mumbai (NMIA) & Mumbai (CSMIA) physics. Real airport baselines are captured inside the customer VPC during a shadow pilot.

---

## 1. Plain-English Airport Glossary (2-Minute Presenter Prep)

| Term on Screen | What It Actually Means (Plain English) |
| :--- | :--- |
| **Stand vs. Gate** | A **Stand** is the physical parking spot on the tarmac for an airplane. A **Gate** is the terminal door passengers walk through to board that spot. |
| **Contact Stand vs. Remote Stand** | **Contact Stand** = has a jetbridge (passengers walk straight onto the plane — best experience). **Remote Stand** = parked far away on the tarmac; passengers must take a shuttle bus (slow, hurts ratings, causes missed connections). |
| **MARS** *(Multi-Aircraft Ramp System)* | A flexible "convertible" parking bay. It can hold **EITHER 1 giant widebody plane** (like a Boeing 777 on `S12`) **OR 2 smaller narrowbody planes side-by-side** (`S12A` + `S12B`) — **never both at once!** Preventing overlap is called a **MARS lock**. |
| **ICAO Code (`B`, `C`, `E`, `F`)** | Plane wingspan size classes (like compact / SUV / truck / semi-truck parking spaces): **`B`** = private jet, **`C`** = domestic Airbus A320 / Boeing 737, **`E`** = widebody Boeing 777 / 787, **`F`** = superjumbo A380. A bigger plane cannot park in a smaller spot. |
| **AOG** *(Aircraft on Ground)* | A plane broke down mechanically at a gate and cannot move, shutting down that parking spot (and its adjacent MARS spots). Here, **`S14` goes AOG**, locking `S14`, `S14A`, and `S14B`. |
| **Tail Swap** | An airline swaps the plane at the last minute. Here, **Air India `AI-612`** swaps from a small Code `C` (A320) to a huge Code `E` (Boeing 777) — so it no longer fits its original spot `S12A`! |
| **DOM / INT / SWING Stands** | **DOM** = Domestic only; **INT** = International (customs/immigration zone). **SWING** = can switch between Domestic & International, *but* requires a mandatory **25-minute security sweep** ("changeover buffer") between them. |
| **Turnaround Buffer** | Mandatory **15-minute** (small plane) or **20-minute** (widebody) safety cushion between one plane pushing back and the next arriving at the same spot. |
| **Locked (On-Blocks) Flight** | A plane already parked at its gate before 06:10 — you cannot teleport it! |
| **Short-Connect Passengers** | Transit passengers with tight layovers (38 pax transferring `AI-101 → 6E-405`). Remote busing makes them miss their onward flight. |
| **Before AlphaEvolve Baseline** | The starting legacy rule-based Python heuristic before AlphaEvolve evolution — clears conflicts lazily by pushing flights to remote bus stands first. |
| **L1 Advisory vs. L2 Approval** | **L1** = system recommends only; **L2** = human duty manager clicks **Approve** before gate changes go live to passenger display boards. |

---

## 2. Simple 4-Step Live Walkthrough (5–7 Minutes — One Clean Page)

### STEP 1 — Set the Scene `(0:00 – 1:00)`
- **Screen:** Top Control Tower header + **`STEP 1: Active Airport Disruption Scenario`** (`STAND_HERO_01 · 06:10 Fog Over Mumbai`).
- **Optional Click:** Expand **`⚡ View Live Disruption Triggers`** briefly.
- **Say:**
  > *"It's 06:10 AM at Navi Mumbai Airport during morning fog. Thirty-three flights need gates across 22 stands — and three disruptions hit at once: fog shifts arrivals, Gate `S14` goes out of service because a plane broke down (AOG), and an airline swaps a small plane for a huge Boeing 777 that no longer fits its gate. Four hard physical safety rules are immediately broken."*

---

### STEP 2 — Head-to-Head: Pure LLM vs. AlphaEvolve + Verifiers `(1:00 – 3:00)`
- **Screen:** Scroll gently to **`STEP 2: Run Live Head-to-Head: Pure GenAI vs. AlphaEvolve`**.
- **Point to the Two Side-by-Side Cards (`APPROACH 01 — STANDARD GENAI` vs. `APPROACH 02 — GOOGLE CLOUD ALPHAEVOLVE`):**
  > *"Every executive asks: **Why not just prompt Gemini directly?** Look at the live head-to-head using the exact same `gemini-3.8-flash` model:*
  >
  > - ***Pure LLM (Left Card):** Fails the ramp audit — breaks **3 hard physical safety rules** (including a **MARS lock breach** where a widebody Boeing 777 collides with an adjacent narrowbody bay!), takes **~4.4 seconds** (typically 5–25s), is **non-deterministic**, and sends **10,421 bytes of live flight schedules** to an LLM on every event.*
  > - ***Google Cloud AlphaEvolve (Right Card):** Uses Gemini **offline** in a closed feedback loop against strict automated verifiers to evolve pure deterministic Python. In production, it delivers **0 hard violations (8/8 PASS)** in **`~6 ms`** (~700× faster!), **0 runtime LLM tokens**, and **0 bytes of flight data egress**."*
- **Click 1:** Expand **`Inspect Exact Pure LLM Violation(s) Caught Live by the 8-Gate Verifier`** (point out the exact MARS lock & buffer breaches!).
- **Click 2 (Verifiers):** Click the **`ℹ️ 8-Gate Ramp Verifier`** button on the right to pop open the modal:
  > *"Here is how we guarantee zero hallucinations — our **3-Tier Deterministic Verifier**:*
  > 1. ***Tier 1 (Code Security & Speed):*** *Static Python AST check blocks randomness/I/O, verifies determinism, and enforces `< 500 ms` speed.*
  > 2. ***Tier 2 (8 Hard Ramp Safety Gates):*** *Valid gates, locked flights frozen, zero AOG overlap, wingspan fit, Dom/Int security zones, 15–25m turnaround/sweep buffers, 10m MARS locks, and legal tows. **One single violation = DISQUALIFIED.***
  > 3. ***Tier 3 (Business Quality & Anti-Overfitting):*** *Only 100%-safe solvers are scored on jetbridges, gate stability, delay buffers, short-connects/VIPs, and Pareto diversity — evolved on 14 training scenarios and audited on **5 unseen held-out scenarios**."*
- Close the modal.

---

### STEP 3 — Live Interactive Gantt Comparison `(3:00 – 5:30)`
- **Screen:** Scroll to **`STEP 3: Choose Recovery Strategy & Inspect Live Stand & Gate Gantt`**.
- **Click across the Radio Selector to tell the visual story:**
  1. **Click `🟠 Pure LLM Output (gemini-3.8-flash)`:** Point to the **crimson red conflict bars** right on the Gantt (`FAIL`, `4.4s` latency, `10,421B` schedule sent to LLM).
  2. **Click `⚪ Before AlphaEvolve Baseline`:** Clears safety (`8/8 PASS`), but pushes flights out to remote bus stands and reshuffles gates.
  3. **Click `🟢 Option A: Max Contact Stands` → `🔵 Option B: Min Disruption` → `🟡 Option C: Weather Buffer Resilience`:**
     - *"In `~6 ms`, AlphaEvolve gives the duty manager **3 safe (8/8 PASS) options** right on the live Gantt — zero red conflicts, clear jetbridge vs. stability vs. fog-buffer trade-offs in the comparison table below."*

---

### STEP 4 — Human Governance Gate `(5:30 – 6:30)`
- **Screen:** Scroll to **`STEP 4: Executive Approval & Human Governance Gate (L2 / L1)`**.
- **Click:** Emerald green **`✅ Approve & Release (L2)`** button → then **`🛑 Kill-Switch: Revert to L1 Advisory`**.
- **Say:**
  > *"Humans stay 100% in control. The green L2 Approve button physically unlocks **only** when all 8 safety gates pass, logs an immutable audit trail, and gives operators a 1-click kill-switch back to advisory mode."*
