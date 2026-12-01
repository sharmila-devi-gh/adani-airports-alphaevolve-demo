# Detailed CXO Presenter Demo Script — Pure LLM vs. Google Cloud AlphaEvolve
## Adani Airports — Stand Disruption Recovery

**Primary Flow:** Tab 2 — **`🎬 CXO Animated Story`** (4-Chapter 2D Airport Apron Map + Smooth Flight-Glide Gantt — **5–6 min**)  
**Optional Q&A Deep-Dive:** Tab 1 — **`🛠️ Live Control Tower`** (STEP 1–4 Live Run, Comparison Table & L2 Governance — **2–3 min**)  
**Designed for Non-Aviation Presenters:** Every airport acronym and technical term is **expanded in full** both in the Quick Reference Table below and inline inside the exact spoken talk track so you can present fluently to a CXO audience without an aviation background.

> **Benchmark Transparency Note:** This demo uses synthetic airport replay data modeled on Navi Mumbai International Airport (NMIA) and Mumbai Chhatrapati Shivaji Maharaj International Airport (CSMIA) rules. True production baselines are captured inside the customer Virtual Private Cloud (VPC) during a Days 1–30 shadow pilot.

---

## 1. Complete Airport Nomenclature & Acronym Expansion Guide

Review this 2-minute legend once before presenting — every abbreviation shown on screen is expanded and translated into plain executive language:

| Abbreviation / Term on Screen | Full Expansion | Plain-English Meaning & Everyday Analogy |
| :--- | :--- | :--- |
| **AAHL** | **Adani Airports Holdings Limited** | Adani's airport operating group managing Navi Mumbai, Mumbai, and other Indian airports. |
| **NMIA** | **Navi Mumbai International Airport** | Greenfield Mumbai-region airport (**22 aircraft stands** in this demo: Pier A Domestic, Pier B Swing MARS, Pier C International MARS, and 6 Remote Apron pads). |
| **CSMIA** | **Chhatrapati Shivaji Maharaj International Airport** | Existing Mumbai airport (high-density brownfield airport with Terminal 1 / Terminal 2 split and heavy remote busing). |
| **AOCC** | **Airport Operations Control Center** | The airport's 24/7 "mission control" nerve center where Duty Managers coordinate parking stands, runways, and disruptions. |
| **Stand (vs. Gate)** | **Aircraft Parking Stand** (paired 1:1 with Terminal Boarding Gate) | A **Stand** is the painted parking spot on the concrete tarmac where the airplane parks (`S01`, `S12`, `R01`). Each contact stand connects directly to its paired boarding gate via an enclosed aerobridge. |
| **Contact Stand (`C`) vs. Remote Stand (`R`)** | **Contact (Aerobridge / Jetbridge) Stand** vs. **Remote Apron Stand** | **Contact (`C`)** = attached directly to the terminal concourse with an aerobridge (passengers walk straight off the plane — fast, comfortable, high customer satisfaction). **Remote (`R`)** = parked across the taxiway on the open tarmac; passengers must climb stairs and ride shuttle buses (**+14 min transfer penalty**, higher ground cost, missed connections). |
| **MARS** | **Multi-Aircraft Ramp System** | A flexible "convertible" concrete bay on Piers B & C that maximizes tarmac capacity. One MARS complex (e.g., `MARS 2`) can park **EITHER 1 giant widebody aircraft** (`S12`) **OR 2 smaller narrowbody aircraft side-by-side** (`S12A` + `S12B`) — **never both at the same time!** Enforcing this mutual exclusion with a mandatory **10-minute safety buffer** is called a **MARS lock**. |
| **ICAO Wingspan Codes (`B`, `C`, `E`, `F`)** | **International Civil Aviation Organization Aerodrome Reference Codes** | Standardized airplane wingspan size classes (like compact / mid-size / SUV / semi-truck parking bays):<br>• **Code `B`:** Private/business jets (15–24m)<br>• **Code `C`:** Narrowbody domestic jets like Airbus A320 & Boeing 737 (24–36m)<br>• **Code `E`:** Widebody international jets like Boeing 777, Boeing 787, Airbus A350 (52–65m)<br>• **Code `F`:** Superjumbo jets like Airbus A380 & Boeing 747-8 (65–80m) |
| **AOG** | **Aircraft on Ground** | Aviation term meaning an airplane has suffered a mechanical breakdown and cannot move under its own power. In our scenario, an **AOG incident blocks `S14`**, shutting down all of Pier C's **`MARS 3` (`S14`, `S14A`, `S14B`)** from `06:10` to `07:40 IST` — shown in **purple (`AOG BLOCKED`)** so **red is reserved exclusively for hard safety conflicts**. |
| **Tail Swap** | **Aircraft Registration / Type Substitution** | When an airline swaps out the assigned physical airplane ("tail") at the last minute. Here, **Air India `AI-612`** swaps from a Code `C` narrowbody (scheduled on `S12A`) to a much wider Code `E` Boeing 777 widebody — immediately breaking wingspan fit and MARS rules. |
| **DOM / INT / SWING** | **Domestic / International / Swing (Dual-Use) Stands** | **DOM** = Domestic passengers only. **INT** = International passengers only (isolated sterile customs & immigration zone). **SWING** = convertible stand that can switch between Domestic and International, *only* after a mandatory **25-minute security sweep buffer**. |
| **EIBT / EOBT** | **Estimated In-Block Time / Estimated Off-Block Time** | **EIBT** = time the aircraft parks and wheel chocks ("blocks") are placed on arrival. **EOBT** = time chocks are removed and the aircraft pushes back for departure. |
| **Turnaround Buffer** | **Minimum Inter-Flight Stand Separation** | Mandatory safety cushion between one plane pushing back and the next plane pulling into the same bay: **15 minutes** for narrowbodies, **20 minutes** for heavy widebodies (`E`/`F`). |
| **Locked (On-Blocks)** | **Already Parked Aircraft** | Planes already parked at their stand before the `06:10 IST` trigger (shown in **slate grey**). They cannot be moved or teleported. |
| **Short-Connect Passengers** | **Tight Connecting / Transit Passengers** | **38 passengers** arriving on international flight `AI-101` connecting tightly onto domestic flight `6E-405`. Exiling either plane to a remote bus stand causes missed connections. |
| **Split-Stay Tow** | **Mid-Turnaround Aircraft Towing** | Towing an aircraft with a tractor to a second stand during a long layover — legal only when tow timing fits safely inside the turnaround window. |
| **FIDS / GHA** | **Flight Information Display System / Ground Handling Agents** | **FIDS** = terminal departure & gate screens read by passengers. **GHA** = tarmac ground crews running aerobridges, baggage tractors, fuel trucks, and passenger buses. |
| **Before AlphaEvolve Baseline** | **Generation-0 (Gen-0) Rule Baseline** | The traditional rule-based Python heuristic given to AlphaEvolve before evolution begins — clears conflicts lazily by dumping planes onto remote bus stands first. |
| **Pareto-Optimal Options** | **Multi-Objective Trade-Off Frontier** | **3 equally safe (`8/8 PASS`) executive choices**: **Opt A** (maximum aerobridges), **Opt B** (fewest late gate swaps), and **Opt C** (maximum delay cushion for worsening fog). |
| **L1 Advisory vs. L2 Approval** | **Autonomy Governance Levels 1 & 2** | **L1 (Advisory Only):** Recommendations only; zero automatic changes. **L2 (Human-in-the-Loop Release):** Duty Manager reviews a verified `8/8 PASS` plan and clicks **Approve** before syncing to FIDS & GHA. |
| **AST (Tier 2 Verifier)** | **Abstract Syntax Tree** | Automated static code security check guaranteeing pure deterministic Python (zero randomness, zero file/network access, zero tampering outside the evolved block). |

---

## 2. Pre-Demo 30-Second Launch Check

- **Live Cloud Run Link (Recommended):** Open `https://adani-airports-alphaevolve-demo-986688136486.us-central1.run.app/` in Chrome (signed into your `@google.com` account).
- **Local Fallback:**
  ```bash
  cd ~/SD_Projs/adani-airports-alphaevolve-demo && source .venv/bin/activate
  streamlit run frontend/app.py --server.port 8501 --server.address 0.0.0.0
  ```
- **Presenter Prep:**
  1. Collapse any browser bookmarks bar (`Ctrl+Shift+B` / `Cmd+Shift+B`) so the full 16:9 theatre fits cleanly with zero scrolling.
  2. Click the **`🎬 CXO Animated Story`** tab right before you begin (or switch to it live as you open — the Chapter 1 arrival animation starts automatically the moment the tab opens!).
  3. Keep **`Pause after each chapter`** checked (default) so you control the pace like keynote slides — click **`▶ Next Chapter`** (or press **`→`** / **`Space`** after clicking inside the stage) to advance one chapter at a time! *(Uncheck it only if you want hands-free continuous autoplay.)*

---

## 3. Primary CXO Keynote Walkthrough — Tab 2: `🎬 CXO Animated Story` (5–6 Minutes)

### Opening — Frame the Executive Question `(0:00 – 0:30)`
- **Screen:** Top header (`Adani Airports — Stand Disruption Recovery`), Tab 2 (**`🎬 CXO Animated Story`**) active on **`✈️ 2D Apron Map`** and **`1. Crisis Hits`**.
- **Say:**
  > *"Thank you for your time. Today I want to show **Google Cloud AlphaEvolve** tackling one of the most complex real-time operational bottlenecks in an airport: **Stand Disruption Recovery** — deciding where to park dozens of aircraft when fog, mechanical breakdowns, and last-minute aircraft swaps hit simultaneously.*
  >
  > *We are going to watch a 4-chapter live replay of **Navi Mumbai International Airport (NMIA)** — comparing traditional rules, a **Pure Large Language Model (`gemini-3.8-flash`)**, and **Google Cloud AlphaEvolve** using the exact same Gemini model and the exact same 8 physical safety gates."*

---

### Chapter 1 — `1. Crisis Hits` (`0:30 – 1:30`)
- **Visual on Screen:**
  - The 2D Apron Map shows NMIA's real layout: **Pier A (Domestic)**, **Pier B (`MARS 1 & 2`)**, **Pier C (`MARS 3 & 4`)**, **Taxiway Echo**, and the bottom **Remote Apron (`R01–R06`)**.
  - The clock sweeps smoothly into the disruption window; **purple hatched `AOG BLOCKED`** locks down all of **`MARS 3` (`S14 / S14A / S14B`)**; **crimson conflict rings** pulse over displaced superjumbo **`LH-756`** and overlapping stands; the crimson **8-Gate Verifier scan beam** sweeps across and flashes red on the bottom gate strip.
- **Say:**
  > *"It is **06:10 AM IST** at **Navi Mumbai International Airport (NMIA)** — 33 morning-bank flights competing for 22 parking stands. Four real-world disruptions hit at once:*
  > 1. ***Morning Fog** compresses arrival times across the bank.*
  > 2. ***Purple `AOG BLOCKED` on Pier C:** An **Aircraft on Ground (AOG)** mechanical breakdown immobilizes a plane at Stand `S14`. Because `S14` is a **MARS — Multi-Aircraft Ramp System** convertible bay that holds either 1 widebody OR 2 narrowbodies, that single breakdown shuts down all three bays (`S14`, `S14A`, `S14B`) and displaces superjumbo **Lufthansa `LH-756` (Code F)**.*
  > 3. ***Last-Minute Tail Swap:** Air India `AI-612` swaps from an Airbus A320 narrowbody to a widebody Boeing 777 that no longer fits its original bay.*
  > 4. ***38 Short-Connect Passengers** (`AI-101` international → `6E-405` domestic) risk missing their flight if pushed onto tarmac shuttle buses.*
  >
  > *Notice our color language: **purple** is the AOG maintenance bay; **red** is strictly reserved for **hard physical safety conflicts** — and right now the 8-Gate Verifier flags **4 hard ramp conflicts**."*

---

### Chapter 2 — `2. Rule Baseline` (`1:30 – 2:15`)
- **Action:** Click **`▶ Next Chapter`** (or **`2. Rule Baseline`**).
- **Visual on Screen:** Aircraft shift cleanly out of the red conflicts; the verifier beam sweeps **green (`8/8 PASS`)** — **but watch the bottom `REMOTE APRON` (`R01–R06`) fill up** while Contact Stand Share drops!
- **Say:**
  > *"First, how does a traditional **Before AlphaEvolve** rule-based script handle this? It clears all **8 safety gates (`8/8 PASS`)** — zero red conflicts. **Look closely at the bottom of the apron, though:** to stay safe quickly, legacy rules dump displaced aircraft across **Taxiway Echo** onto the **Remote Apron bus stands**. Every remote plane adds a **14-minute bus transfer penalty**, stresses ground bus fleets, and jeopardizes tight passenger connections."*

---

### Chapter 3 — `3. Pure LLM (Failed)` (`2:15 – 3:30`)
- **Action:** Click **`▶ Next Chapter`** (or **`3. Pure LLM (Failed)`**).
  - *(Optional live proof if a CXO asks "did Gemini really do that live?": click **`⚡ Re-Run Live Gemini`** in the top utility strip — it calls live Vertex AI `gemini-3.8-flash` in ~4 seconds and updates the stage live!)*
- **Visual on Screen:**
  - The apron clock sweeps right to the peak collision window (`~08:10 IST`).
  - **Dramatic Visual:** Inside **`MARS 2` (Pier B)**, narrowbody **`FL-010` (`S12B`)** flashes **pulsing crimson red** right next to widebody **`AI-612` (`S12`)** with the callout **`✗ MARS WINGTIP LOCK`**, alongside buffer breaches on **`R01`/`R02`**!
  - The red verifier scan beam sweeps across, stamping **`⛔ REJECTED BY 8-GATE VERIFIER`** across Taxiway Echo and illuminating red KPI tiles: **`FAIL (3)`**, **`~4.4 s` latency**, **`10,421 B` live schedule egressed**.
- **Say:**
  > *"Now the question every leadership team asks: **Why not just send this flight schedule to Gemini and ask an LLM to assign the stands?** Here is the exact real output from **`gemini-3.8-flash`** audited by the exact same 8-Gate Ramp Verifier:*
  > - ***Fails Hard Physical Safety:** Look right inside **`MARS 2` on Pier B** — Gemini parked a narrowbody on `S12B` while Boeing 777 widebody `AI-612` is still occupying the overlapping parent bay `S12` — a **physical MARS wingtip collision hazard**, plus two turnaround buffer breaches on Remote Stands `R01` and `R02`. Instantly **blocked from release**.*
  > - ***Operational & Privacy Bottlenecks:** It took **over 4 seconds** (typically 5–25s at scale), is **non-deterministic** across repeated runs, and required sending **over 10,000 bytes of live flight schedules** out to an LLM API on every single disruption."*

---

### Chapter 4 — `4. AlphaEvolve` (`3:30 – 4:45`)
- **Action:** Click **`▶ Next Chapter`** (or **`4. AlphaEvolve`**).
- **Visual on Screen:**
  - Re-assigned aircraft land smoothly into **Pier A, Pier B, and Pier C aerobridge bays** with subtle emerald halos; **`MARS 3` (purple AOG)** stays completely untouched; **zero red conflicts anywhere on the airport**.
  - The **emerald green 8-Gate Verifier beam** sweeps across, lighting up all 8 green chips (`✓ G1` → `✓ G8`), stamping **`✓ 8/8 RAMP GATES VERIFIED · 6.3 ms · 0 VIOLATIONS`**, and showing **`0 B` Data Egress**.
  - Three green strategy pills appear under the headline: **`Opt A: Max Contact`** · **`Opt B: Min Disruption`** · **`Opt C: Weather Buffer`**.
- **Action:** Click **`Opt B: Min Disruption`** → **`Opt C: Weather Buffer`** → back to **`Opt A: Max Contact`** to show live KPI updates (`Contact %`, `Swaps`).
- **Say:**
  > *"Now watch **Google Cloud AlphaEvolve**. Instead of calling an LLM at runtime for every delayed flight, AlphaEvolve uses Gemini **offline** inside a closed evolutionary loop against our strict automated verifiers to **discover a faster, smarter deterministic Python algorithm**. In production, zero LLMs run — only pure, auditable Python:*
  > - ***`8/8 PASS` — Zero hard safety violations** (not a single red indicator anywhere on the apron).*
  > - ***`~6 milliseconds` solve latency** — roughly **700× faster** than Pure LLM.*
  > - ***`0` runtime LLM tokens & `0 bytes` of operational data egress** — runs 100% locally inside your VPC.*
  > - ***3 Executive Trade-Off Options simultaneously:** The **Airport Operations Control Center (AOCC)** Duty Manager chooses in real time between **Opt A (Max Contact Stands)** for passenger experience, **Opt B (Min Disruption)** to keep terminal **FIDS** screens calm with fewer late swaps, or **Opt C (Weather Buffer)** for extra turnaround cushion if Mumbai fog worsens."*

---

### The "Flight-Glide" Encore & Verifier Proof `(4:45 – 5:45)`
- **Action 1 (Visual Showstopper):** Click **`📊 Flight-Glide Gantt`** in the top-right pill switch of the theatre.
  - Click **`1. Crisis Hits`** → then click **`4. AlphaEvolve`** (and toggle `Opt A` / `Opt B` / `Opt C`)!
  - **Visual:** All **33 real flight bars physically glide smoothly across the 22 stand rows**, lifting cleanly out of the purple `AOG BLOCKED` and crimson conflict rows into safe contact stands!
  - **Say:** *"For your operations planners, one click switches from the 2D apron to the **Flight-Glide Gantt** — you can literally watch every displaced aircraft glide out of the purple AOG bays and crimson conflicts into verified stands in 6 milliseconds, with zero overlaps across the entire 4-hour morning bank."*
- **Action 2 (Trust & Guardrails — 30 sec):** Click **`ℹ️ 8-Gate Ramp Verifier`** right above the theatre to open the clean 3-Tier Verifier dialog:
  - **Say:** *"Everything is protected by our **3-Tier Deterministic Verifier**: **Tier 1** enforces all **8 hard physical ramp safety gates** with zero tolerance; **Tier 2** uses an **Abstract Syntax Tree (AST)** guard to verify pure deterministic Python with zero network/file access and a hard `< 500 ms` speed cap; and **Tier 3** scores business KPIs across **14 training scenarios** and **5 completely unseen held-out scenarios** — achieving a **+24 point generalization jump** on unseen disruptions."*
  - Close the dialog.

---

## 4. Optional Deep-Dive & Governance Walkthrough — Tab 1: `🛠️ Live Control Tower` `(2–3 Min, If Requested)`

Click the **`🛠️ Live Control Tower`** tab to reveal the full interactive **STEP 1 → STEP 4 Control Tower**:

1. **STEP 1 (Before `Run`):** Shows the live **Disrupted Baseline Stand Gantt** upfront with the 4 conflicts highlighted in crimson and purple `AOG BLOCKED` bays.
2. **STEP 2 (`Run`):** Click **`Run`** to watch live `gemini-3.8-flash` vs. AlphaEvolve execute side by side with the two executive summary cards and expandable **`Inspect Exact Pure LLM Violation(s)`** table.
3. **STEP 3 (Simplified Two-Row Pills & Comparison Matrix):**
   - Clean Row 1 pills: `[ Disrupted ]` `[ Before AlphaEvolve ]` `[ Pure LLM (Failed) ]` `[ AlphaEvolve (Verified) ]`
   - Clean Row 2 Strategy pills (shown only under AlphaEvolve): `[ Option A: Max Contact ]` `[ Option B: Min Disruption ]` `[ Option C: Weather Resilience ]`
   - Scroll slightly to highlight the **Side-by-Side Comparison Table** (`Safety`, `Contact %`, `Stability`, `Buffer/Tow`, `Conn/VIP`, `Swaps`, `Latency`).
4. **STEP 4 (Human-in-the-Loop Governance):**
   - Click the emerald green **`✅ Approve & Release 'Option A: Max Contact' (L2)`** button → logs an immutable audit row before syncing to **FIDS** and **Ground Handling Agents (GHA)**.
   - Click **`🛑 Kill-Switch: Revert to L1 Advisory`** → demonstrates instant human rollback to advisory-only mode.
   - **Closing Line:** *"AlphaEvolve recommends verified plans; humans remain firmly in command — the Approve button physically unlocks only when all 8/8 hard safety gates pass, and because the airport layout is declarative JSON, the exact same engine generalizes cleanly from greenfield **NMIA** to brownfield **CSMIA** for a low-risk Days 1–30 shadow pilot inside your VPC."*

---

## 5. Crisp CXO Q&A Cheat Sheet

| Likely CXO Question | Plain-English, Credible Answer |
| :--- | :--- |
| **"Is the animation pre-recorded or driven by real live data?"** | **100% real live data.** Every aircraft position, purple AOG block, crimson MARS wingtip collision, flight glide, and `6.3 ms` timing is rendered directly from the live Python solver and live `gemini-3.8-flash` output — and clicking **`⚡ Re-Run Live Gemini`** refreshes the Vertex AI call on stage. |
| **"Does this optimize boarding gates too, or only stands?"** | This demo optimizes **aircraft parking stands** (where each contact stand pairs 1:1 with its aerobridge gate). Independent multi-gate boarding lounges or shared bus-gate pooling can be added directly as a Gate 9 constraint in Phase 2 without changing the AlphaEvolve architecture. |
| **"Why is this better than traditional OR solvers (Gurobi / CPLEX)?"** | Traditional MILP solvers take weeks of specialist modeling to encode non-linear ramp physics (MARS locks, 25-min Swing sweeps, short-connect walks, 3 Pareto options) and can stall unpredictably under severe disruption. AlphaEvolve discovers fast domain heuristics directly against your exact Python business rules in minutes, running deterministically in `< 15 ms` with zero solver seat licenses. |
| **"Can AlphaEvolve ever hallucinate an unsafe stand?"** | **No.** Zero LLMs run at production time — only deterministic, human-reviewable Python executes, double-checked by the immutable 8-gate safety verifier before L2 Approve even unlocks. |
| **"Does confidential airline or passenger data ever leave our VPC?"** | **No — 0 bytes.** During offline evolution, all historical scenarios stay inside your VPC; only the algorithm code and anonymous `0–100` scores cross to AlphaEvolve. At runtime, everything runs 100% locally. |
| **"Can this same pattern solve other airport bottlenecks?"** | **Yes!** Because the domain physics live in a modular verifier, the exact same AlphaEvolve + 3-tier verifier pattern applies directly to upstream runway slot feasibility, baggage/ground crew rostering, and fuel/towing dispatch. |
