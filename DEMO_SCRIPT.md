# Detailed Presenter Demo Script — Pure LLM vs. Google Cloud AlphaEvolve
## Adani Airports — Stand & Gate Disruption Recovery

**Format:** Single-page Executive Control Tower (**STEP 1 → STEP 4**, zero tab switching)  
**Target Time:** 7–9 minutes (+ 3–5 min Q&A)  
**Designed for Non-Aviation Presenters:** Every airport acronym and technical term is **expanded in full** both in the Quick Reference Table below and inline inside the exact spoken talk track so you can present fluently without an aviation background.

> **Benchmark Transparency Note:** This demo uses synthetic airport replay data modeled on Navi Mumbai International Airport (NMIA) and Mumbai Chhatrapati Shivaji Maharaj International Airport (CSMIA) rules. True production baselines are captured inside the customer Virtual Private Cloud (VPC) during a Days 1–30 shadow pilot.

---

## 1. Complete Airport Nomenclature & Acronym Expansion Guide

Read through this 2-minute legend once before presenting — every abbreviation that appears on screen is expanded and translated into everyday language:

| Abbreviation / Term on Screen | Full Expansion | Plain-English Meaning & Everyday Analogy |
| :--- | :--- | :--- |
| **AAHL** | **Adani Airports Holdings Limited** | Adani's airport operating group managing Navi Mumbai, Mumbai, and other Indian airports. |
| **NMIA** | **Navi Mumbai International Airport** | New greenfield Mumbai-region airport (22 stands in this demo, 4 flexible MARS bays). |
| **CSMIA** | **Chhatrapati Shivaji Maharaj International Airport** | Existing Mumbai airport (high-density brownfield airport with Terminal 1 / Terminal 2 split and remote busing stands). |
| **AOCC** | **Airport Operations Control Center** | The airport's 24/7 "mission control" nerve center where Duty Managers coordinate gates, runways, and disruptions. |
| **Stand vs. Gate** | **Aircraft Parking Stand** vs. **Terminal Boarding Gate** | A **Stand** is the painted parking spot on the concrete tarmac where the plane parks (`S01`, `S12`, `R01`). A **Gate** is the numbered terminal door passengers walk through to board that stand. |
| **Contact Stand (`C`) vs. Remote Stand (`R`)** | **Contact (Jetbridge) Stand** vs. **Remote Apron Stand** | **Contact (`C`)** = attached directly to the terminal with an enclosed jetbridge (passengers walk straight onto the aircraft — fast, comfortable, high passenger satisfaction). **Remote (`R`)** = parked out in the middle of the tarmac; passengers must climb stairs and ride shuttle buses (slow, expensive, causes missed connections). |
| **MARS** | **Multi-Aircraft Ramp System** | A flexible "convertible" parking bay designed to maximize tarmac capacity. One MARS bay can park **EITHER 1 giant widebody aircraft** (e.g., Boeing 777 on `S12`) **OR 2 smaller narrowbody aircraft side-by-side** (e.g., two Airbus A320s on `S12A` and `S12B`) — **never both at the same time!** Preventing a widebody from overlapping either of its two narrowbody sub-stands is called a **MARS lock** (enforced with a mandatory **10-minute safety buffer**). |
| **ICAO Wingspan Codes (`B`, `C`, `E`, `F`)** | **International Civil Aviation Organization Aerodrome Reference Codes** | Standardized airplane wingspan size classes (like compact / mid-size / SUV / semi-truck parking bays):<br>• **Code `B`:** Small private/business jets (wingspan 15–24m)<br>• **Code `C`:** Standard domestic jets like Airbus A320 & Boeing 737 (wingspan 24–36m)<br>• **Code `E`:** Large international widebodies like Boeing 777, Boeing 787, Airbus A350 (wingspan 52–65m)<br>• **Code `F`:** Superjumbo aircraft like Airbus A380 & Boeing 747-8 (wingspan 65–80m)<br>A larger aircraft physically cannot park inside a smaller stand's painted safety envelope. |
| **AOG** | **Aircraft on Ground** | Aviation term meaning an airplane has suffered a mechanical/technical breakdown and cannot move under its own power. In our scenario, an **AOG incident blocks Stand `S14`**, shutting down the entire `MARS_3` bay (`S14`, `S14A`, and `S14B`) from `06:10` to `07:40` (shown as **AOG BLOCKED** red bars on the Gantt chart). |
| **Tail Swap** | **Aircraft Registration / Type Substitution** | When an airline swaps out the assigned physical aircraft ("tail number") at the last minute. In our scenario, **Air India `AI-611 / AI-612`** swaps from a smaller Code `C` Airbus A320 (scheduled on `S12A`) to a much wider Code `E` Boeing 777 — immediately breaking both wingspan fit and MARS adjacency rules! |
| **DOM / INT / SWING** | **Domestic / International / Swing (Dual-Use) Gates** | **DOM** = Domestic passengers only. **INT** = International passengers only (isolated sterile customs & immigration zone). **SWING** = a convertible gate that can serve Domestic or International flights, *provided* security clears the gate during a mandatory **25-minute changeover sweep buffer** whenever flipping sectors. |
| **EIBT / EOBT** | **Estimated In-Block Time / Estimated Off-Block Time** | **EIBT** = time the aircraft parks and wheel chocks ("blocks") are placed on arrival. **EOBT** = time wheel chocks are removed and the aircraft pushes back for departure. The time in between is the **turnaround**. |
| **Turnaround Buffer** | **Minimum Inter-Flight Stand Separation** | Mandatory safety cushion between one aircraft pushing back (EOBT) and the next aircraft parking (EIBT) at the same stand so fuel trucks, baggage loaders, and jetbridges clear safely: **15 minutes** for narrowbody jets, **20 minutes** for heavy widebodies (`E`/`F`). |
| **Locked (On-Blocks) Flight** | **Already Parked Aircraft** | An aircraft that has **already landed and parked** at its stand before the `06:10` disruption trigger (shown in slate grey on the Gantt). It cannot be reassigned or teleported! |
| **Short-Connect Passengers** | **Tight Connecting / Transit Passengers** | Passengers transferring between two flights with very little spare time (in our scenario, **38 passengers** arriving on international flight `AI-101` connecting onto domestic flight `6E-405`). If either flight is exiled to a remote bus stand, those 38 passengers miss their connection. |
| **Split-Stay Tow** | **Mid-Turnaround Aircraft Towing** | Towing an aircraft with a tractor from an arrival gate to a remote parking bay (and optionally back) during a long layover — legal only when tow timing stays safely inside the turnaround window. |
| **FIDS / GHA** | **Flight Information Display System / Ground Handling Agents** | **FIDS** = the departure/gate screens passengers read inside the terminal. **GHA** = tarmac ground crews operating jetbridges, baggage tractors, fuel trucks, and passenger shuttle buses. |
| **Before AlphaEvolve Baseline** | **Generation-0 (Gen-0) Starting Rule** | The simple, legacy rule-based Python heuristic given to AlphaEvolve as a starting point before evolution begins. It clears safety conflicts lazily by pushing displaced flights out to remote tarmac bus stands first. |
| **Pareto-Optimal Options** | **Multi-Objective Trade-Off Frontier** | Instead of forcing one rigid schedule, offering **3 equally safe (`8/8 PASS`) executive options** representing distinct business trade-offs: **Option A** (maximum jetbridges), **Option B** (minimum last-minute gate changes), and **Option C** (maximum delay cushion for worsening fog). |
| **L1 Advisory vs. L2 Approval** | **Autonomy Governance Levels 1 & 2** | **L1 (Advisory Only):** System recommends plans; zero automated changes. **L2 (Human-in-the-Loop Release):** Duty Manager reviews a verified `8/8 PASS` plan and clicks **Approve** before syncing updates to terminal screens (FIDS) and ground crews (GHA). |
| **AST (Tier 1 Verifier)** | **Abstract Syntax Tree** | Automated static code inspection of the Python program's structure before execution — mathematically guaranteeing zero randomness, zero external network calls, and zero unauthorized code tampering. |

---

## 2. Pre-Demo 30-Second Launch Check

```bash
cd ~/SD_Projs/adani-airports-alphaevolve-demo
source .venv/bin/activate
streamlit run frontend/app.py --server.port 8501 --server.address 0.0.0.0
```

- Open `http://localhost:8501` (or your Cloud Run URL).
- Keep the left sidebar collapsed so the clean white Control Tower fills the screen.

---

## 3. Word-for-Word Detailed Walkthrough (STEP 1 → STEP 4 · 7–9 Minutes)

### Opening — The Core Problem `(0:00 – 0:45)`
- **Screen:** Top white header (`GOOGLE CLOUD · ALPHAEVOLVE LIVE CONTROL TOWER` — **Adani Airports — Stand & Gate Disruption Recovery**).
- **Say:**
  > *"Thank you for joining. Today I want to demonstrate **Google Cloud AlphaEvolve** on one of the hardest real-time operational problems inside any major airport: **Stand and Gate Disruption Recovery** — deciding where to park dozens of incoming airplanes when weather, broken gates, and last-minute aircraft swaps hit all at once.*
  >
  > *More importantly, we're going to run a live head-to-head between a **Pure Large Language Model (Standard GenAI)** and **Google Cloud AlphaEvolve** using the exact same underlying Gemini model (`gemini-3.8-flash`), audited by the exact same hard physical safety verifiers."*

---

### STEP 1 — Active Airport Disruption Scenario `(0:45 – 2:00)`
- **Screen:** **`STEP 1 — Active Airport Disruption Scenario`** (`06:10 Fog Over Mumbai — NMIA Peak Morning Bank`).
- **Click:** Expand **`⚡ View Live Disruption Triggers`** so the audience can see the 4 simultaneous events.
- **Say (Notice every airport term is expanded naturally!):**
  > *"Here is our live scenario at **Navi Mumbai International Airport (NMIA)** at **06:10 AM** during peak morning arrivals. We have **33 flights** competing for **22 aircraft parking stands** — some are **Contact Stands** connected directly to terminal jetbridges, and some are **Remote Stands** out on the tarmac that require shuttle buses.*
  >
  > *At 06:10 AM, four real-world disruptions hit simultaneously:*
  > 1. ***Morning Fog** compresses arrival times across the bank.*
  > 2. ***A Tail Swap** — Air India flight `AI-612` swaps at the last minute from a medium domestic **Airbus A320 (ICAO wingspan Code C)** to a huge international **Boeing 777 widebody (ICAO Code E)**, which physically no longer fits its original parking spot `S12A`.*
  > 3. ***An AOG — Aircraft on Ground — mechanical breakdown** immobilizes a plane at **Stand `S14`**, blocking that gate for 90 minutes. Because `S14` is a **MARS — Multi-Aircraft Ramp System** convertible bay that can hold either 1 widebody OR 2 narrowbodies side by side (`S14A` and `S14B`), that single breakdown shuts down all three bays and displaces a superjumbo **Code F Lufthansa flight (`LH-756`)**.*
  > 4. ***Passenger & VIP Protection** — **38 short-connect transit passengers** must make a tight connection from international arrival `AI-101` to domestic departure `6E-405`, alongside a VIP charter.*
  >
  > *Immediately, **4 hard physical safety rules** in the morning schedule are broken."*
- **Click:** Collapse the triggers strip to keep the screen crisp.

---

### STEP 2 — Live Head-to-Head: Pure GenAI vs. AlphaEvolve + Verifiers `(2:00 – 4:30)`
- **Screen:** Scroll to **`STEP 2 — Run Live Head-to-Head: Pure GenAI vs. AlphaEvolve`**.
- **Click (Live Proof):** Click **`Run`** so the audience watches **live Vertex AI `gemini-3.8-flash`** (~4s) AND **live AlphaEvolve** (`~6 ms`) execute head-to-head right in front of them!
- **Point to the Two Status Strips & Side-by-Side Cards (`APPROACH 01 — STANDARD GENAI` vs. `APPROACH 02 — GOOGLE CLOUD ALPHAEVOLVE`):**
  - **Say:**
    > *"Now to the question every executive asks: **Why can't we just send this flight schedule to Gemini and ask the LLM to assign the gates?** Look at the real live head-to-head using the exact same **`gemini-3.8-flash`** model:*
    >
    > - ***Approach 01 — Pure LLM (Left Red Card):** Pure LLM **fails the physical ramp safety audit**. Even with every rule written cleanly in the prompt, Pure LLMs typically break **1 to 6+ hard ramp, MARS, and turnaround buffer rules** — and here live, Gemini broke **3 hard safety rules** (red pills **`✗ G6 Buffers`** and **`✗ G7 MARS`**). It also took **~4.4 seconds** (typically 5–25 seconds on larger banks), is **non-deterministic** across repeated runs, and required sending **over 10,000 bytes of live flight schedules** to an LLM API on every single disruption.*
    > - ***Approach 02 — Google Cloud AlphaEvolve (Right Blue Card):** AlphaEvolve flips the paradigm completely. Instead of calling an LLM at runtime for every flight delay, AlphaEvolve uses Gemini **offline** inside a closed evolutionary loop against strict automated verifiers to **discover a better deterministic Python optimization algorithm**. In production, you run pure compiled Python:*
    >   - ***0 hard safety violations (`8/8 PASS` — every single green pill `G1` through `G8` passes!)***
    >   - ***`~6 milliseconds` runtime (`< 15 ms` target — roughly 700× faster than Pure LLM!)***
    >   - ***100% bit-for-bit deterministic***
    >   - ***0 runtime LLM tokens** (pennies to run on Cloud Run) and **0 bytes of raw flight data egress**."*
- **Click 1 (Real Proof):** Expand **`Inspect Exact Pure LLM Violation(s) Caught Live by the 8-Gate Verifier`**:
  - **Say:** *"Look at the third violation right here: Gemini parked narrowbody flight `FL_010` on `S12B` while Boeing 777 widebody `AI_612` was parked on the overlapping **MARS** parent stand `S12` — a physical wingtip collision hazard! Plus two turnaround buffer breaches on Remote Stands `R01` and `R02`."*
  - Collapse the expander.
- **Click 2 (Verifiers Button — Crucial Moment!):** Click the **`ℹ️ 8-Gate Ramp Verifier`** button on the top-right of `STEP 2` to open the clean modal dialog:
  - **Say:**
    > *"You might ask: **How do we guarantee AlphaEvolve never hallucinates or cheats?** Every candidate algorithm during evolution — and every plan at runtime — passes through our **3-Tier Deterministic Verifier**:*
    > - ***Tier 1 (8 Hard Physical Ramp Safety Gates — Zero Tolerance):** Checks every single flight for: **(G1)** valid stand & matching terminal gate, **(G2)** already-parked locked aircraft never moved, **(G3)** zero overlap with **AOG (Aircraft on Ground)** blocked bays, **(G4)** **ICAO wingspan** size fit, **(G5)** **Domestic vs. International** security segregation, **(G6)** zero overlaps plus mandatory **15–20 minute turnaround** and **25-minute Swing gate security sweep** buffers, **(G7)** **MARS (Multi-Aircraft Ramp System)** widebody vs. twin-narrowbody lock buffers, and **(G8)** legal **split-stay tow** timing. **One single violation anywhere = immediate disqualification.***
    > - ***Tier 2 (Code Security, Determinism & Speed):** Uses an **Abstract Syntax Tree (AST)** static guard to allow pure deterministic Python only (blocking randomness, file/network access, and tampering), double-runs to guarantee determinism, and enforces a hard `< 500 ms` speed cap.*
    > - ***Tier 3 (Business Quality & Generalization Score, 0–100):** Only algorithms passing Tiers 1 & 2 at 100% get scored on jetbridge passenger share, gate stability, fog delay cushions, short-connect/VIP protection, and trade-off diversity. We evolve on **14 training scenarios** and verify on **5 completely unseen held-out scenarios** — achieving a **+24 point jump** on unseen disruptions with **zero raw flight data leaving the airport VPC**."*
  - Close the modal dialog.

---

### STEP 3 — Live Interactive Gantt Comparison `(4:30 – 6:45)`
- **Screen:** Scroll to **`STEP 3 — Choose Recovery Strategy & Inspect Live Stand & Gate Gantt`**.
- **Explain the Gantt axes briefly (10 sec):** *"Every row on the left is one of our 22 parking stands — `(C·E)` means a **Contact Jetbridge Stand** up to **ICAO Code E** widebodies; `(R·C)` means a **Remote Bus Stand** for **Code C** narrowbodies. Time runs left to right across the morning bank, with the orange vertical line at the `06:10` fog trigger, and the pink **`AOG BLOCKED`** bars showing the broken `S14/S14A/S14B` stands."*
- **Click Sequence on the Radio Selector:**
  1. **Click `🟠 Pure LLM Output (gemini-3.8-flash)`:**
     - Point directly to the **crimson red conflict bars** on the Gantt (`FAIL (3)`, `4,434 ms`, `10,421B schedule sent to LLM`).
     - **Say:** *"You can visually see Gemini's unsafe schedule right on the airport Gantt — crimson red hard safety violations on `R01`, `R02`, and `S12B`, taking over 4 seconds."*
  2. **Click `⚪ Before AlphaEvolve Baseline`:**
     - **Say:** *"Next is our **Before AlphaEvolve Baseline** — a traditional rule-based script. It clears all 8 safety gates (`8/8 PASS`), so there are no red bars, **but look at the cost to passengers**: it lazily dumps flights down to the bottom **Remote (`R`) bus stands**, hurting jetbridge share and reshuffling almost every gate."*
  3. **Click `🟢 Option A: Max Contact Stands (AlphaEvolve)` → `🔵 Option B: Min Disruption (AlphaEvolve)` → `🟡 Option C: Weather Buffer Resilience (AlphaEvolve)`:**
     - **Say:** *"Now look at **AlphaEvolve**. Every time we click, it runs our evolved deterministic Python live in **`~6 milliseconds`**, producing **3 equally safe (`8/8 PASS`) Pareto-optimal strategies** so the **Airport Operations Control Center (AOCC)** Duty Manager chooses the exact business trade-off needed right now:*
       - ***Option A (Max Contact Stands):** Packs maximum passengers onto terminal jetbridges and protects our **38 short-connect passengers** (`AI-101 → 6E-405`).*
       - ***Option B (Min Disruption):** Preserves original gate assignments wherever safely possible to prevent chaotic last-minute gate changes on terminal **Flight Information Display System (FIDS)** screens.*
       - ***Option C (Weather Buffer Resilience):** Maximizes extra turnaround cushion between planes so if Mumbai fog worsens by another 15 minutes, the schedule absorbs it without cascading delays."*
- **Point briefly to the `Side-by-Side Comparison` table right below the Gantt:** *"One table tells the whole story — Pure LLM fails safety in ~4,400 ms; Before AlphaEvolve passes safety with weak passenger experience; AlphaEvolve passes **8/8 safety gates** in **`~6 ms`** across 3 executive options."*

---

### STEP 4 — Executive Approval & Human Governance Gate `(6:45 – 7:30)`
- **Screen:** Scroll to **`STEP 4 — Executive Approval & Human Governance Gate (L2 / L1)`** at the bottom.
- **Click 1:** Click the emerald green **`✅ Approve & Release (L2)`** button → show the green confirmation banner & new row added to the audit table.
- **Click 2:** Click **`🛑 Kill-Switch: Revert to L1 Advisory`** → show instant rollback to advisory mode.
- **Say (Closing Statement):**
  > *"Finally, safety-critical airport operations always keep humans in command. AlphaEvolve recommends verified plans; the **L2 Approve** button physically unlocks only when all **8/8 hard ramp safety gates pass**; every release logs an immutable audit record before syncing to **Flight Information Display System (FIDS)** screens and **Ground Handling Agents (GHA)**; and operators always have a 1-click **L1 Kill-Switch**.*
  >
  > *And because the physical airport layout lives in a declarative JSON file, the exact same evolved optimizer generalizes cleanly across both greenfield **Navi Mumbai (NMIA)** and brownfield **Mumbai (CSMIA)** — ready for a low-risk Days 1–30 offline shadow replay inside your VPC."*

---

## 4. Crisp Executive Q&A Cheat Sheet

| Likely Audience Question | Plain-English, Credible Answer |
| :--- | :--- |
| **"Is the Gantt chart static or computed live?"** | The **input disruption** (`06:10 Fog Over Mumbai`, 33 flights) is fixed so the walkthrough is reproducible, while **all AlphaEvolve & Before-AlphaEvolve Gantt schedules and 8-gate safety checks are computed live on the fly in `~6 ms`** directly from the evolved Python file. |
| **"Why is this better than traditional Operations Research solvers (like Gurobi / CPLEX)?"** | Traditional linear solvers take weeks of specialist mathematical modeling to encode non-linear ramp physics (MARS locks, 25-minute Swing sweeps, short-connect walking times, 3 Pareto options) and can stall past real-time budgets under disruption. AlphaEvolve automatically discovers fast domain heuristics directly against your exact Python rules in minutes, running in `< 15 ms` with zero solver seat licenses. |
| **"Can AlphaEvolve ever hallucinate an unsafe gate?"** | **No.** No LLM runs at production time — only deterministic, human-reviewable Python executes, and every output is double-checked by the immutable 8-gate safety verifier before the L2 Approve button even unlocks. |
| **"Does our confidential airline or passenger data leave our airport VPC?"** | **No — 0 bytes.** During offline evolution, all historical scenarios stay inside your VPC; only the algorithm code and anonymous `0–100` scores cross to AlphaEvolve. At runtime, everything runs 100% locally. |
| **"Can the same architecture solve other airport bottlenecks?"** | **Yes!** Open the left sidebar and switch to **Wave-1 Slot Feasibility** to see the exact same AlphaEvolve + 3-tier verifier pattern solving upstream runway capacity, wake-turbulence separation, curfew, and terminal passenger throughput optimization. |
