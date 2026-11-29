# Adani Airports — AlphaEvolve Dual-Optimizer Airside Demo

End-to-end Google Cloud **AlphaEvolve** demonstration for multi-airport airside operations, featuring **two coupled evolutionary optimizers** backed by deterministic safety verification and human-in-the-loop governance:

1. **Experiment #1 — Wave-1 Slot Feasibility & Alternative-Slot Optimizer (`experiments/slot_optimizer/`):** Validates seasonal, ad-hoc airline, and General Aviation (GA) slot requests against declared runway capacity (hourly & rolling 15-minute caps), terminal passenger throughput, curfew/separation rules, and apron/MARS stand envelopes — returning Top-3 workable alternative slots with structured constraint reasoning.
2. **Experiment #2 — Close-Behind Stand & Gate Optimizer (`experiments/stand_gate_optimizer/`):** Consumes clean upstream slot schedules and live flight-tracking triggers to evolve both a shock-resilient **Next-Day Stand/Gate Plan** and a **sub-second Rolling Conflict Re-Planner** (Pareto-optimizing contact-stand share, minimized late gate swaps, towing moves, and short-connect/VIP feasibility with 100% hard ICAO/MARS safety compliance).

> **Split-Architecture Privacy-by-Design:** Synthetic/operational airport schedules and replay datasets remain strictly client-side under `domain/scenarios/` and `experiments/*/data/` (git-ignored). Only the seed algorithm code inside `# EVOLVE-BLOCK` markers and scalar evaluation scores/insights cross to the AlphaEvolve API.

---

## Repository Structure (Phase 0 Scaffold)

```text
adani-airports-alphaevolve-demo/
├── domain/                          # Phase 1: NMIA & CSMIA config packs, shared schemas, hard safety validators
│   ├── configs/                     # Airport physical geometry & declared capacity profiles
│   └── scenarios/                   # Local synthetic slot & disruption replay suites (git-ignored JSON)
├── experiments/
│   ├── slot_optimizer/              # Phase 2: AlphaEvolve Exp #1 (Wave-1 Slot Feasibility Optimizer)
│   │   └── data/
│   └── stand_gate_optimizer/        # Phase 3: AlphaEvolve Exp #2 (Close-Behind Stand & Gate Optimizer)
│       └── data/
├── backend/
│   ├── mcp_solvers/                 # Phase 4: Deterministic Cloud Run MCP endpoints for evolved solvers
│   └── agents/                      # Phase 4: ADK agent layer, AOCC Copilot, L2/L3 guardrails & L1 kill-switch
├── frontend/                        # Phase 5: Interactive Aviio Airside Console + AlphaEvolve Discovery Studio
├── scripts/
│   ├── alphaevolve_client.py        # Zero-dependency Discovery Engine v1alpha REST client
│   └── verify_gcp_env.sh            # Phase 0 GCP auth, API enablement & session verification script
├── artifacts/                       # Evolution traces, Pareto fronts, diffs & benchmark outputs
├── tests/                           # Automated verification suite
├── .env.example                     # Default GCP (`sd-proj-382223` / `asia-south1`) & AlphaEvolve settings
├── Dockerfile                       # Cloud Run deployment image
└── requirements.txt                 # Python dependencies for UI & backend
```

---

## Phase 0 Setup & Verification

### 1. Authenticate to GCP (`sd-proj-382223`)
Run from an authenticated workstation or Cloud Shell:

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project sd-proj-382223
gcloud auth application-default set-quota-project sd-proj-382223
```

### 2. Verify Project Access & Required APIs
```bash
cp .env.example .env
./scripts/verify_gcp_env.sh                 # Check auth, project, and API status
./scripts/verify_gcp_env.sh --enable        # Enable any missing required APIs
./scripts/verify_gcp_env.sh --check-ae      # Smoke-test AlphaEvolve Discovery Engine session creation
```

Required APIs on `sd-proj-382223`:
- `discoveryengine.googleapis.com` (AlphaEvolve / Gemini Enterprise)
- `aiplatform.googleapis.com` (Vertex AI Gemini models)
- `run.googleapis.com` (Cloud Run MCP solvers & demo UI)
- `cloudbuild.googleapis.com` & `artifactregistry.googleapis.com` (container builds)

### 3. Generate Local Synthetic Replay Scenarios & Verify Tests (Offline — Zero Dependencies)
```bash
python3 -m domain.scenario_generator
python3 -m unittest discover -s tests -v
```

### 4. Phase 2 — Run Wave-1 Slot Feasibility Optimizer (Experiment #1)
```bash
# Offline dry-run (verifies EVOLVE-BLOCK markers, 3-tier AST/safety evaluator & Gen-0 baseline):
python3 scripts/run_slot_evolution.py --dry-run

# Live 5-program smoke test on sd-proj-382223:
python3 scripts/run_slot_evolution.py --smoke

# Full evolution run (20 programs, concurrency 4, ~4-6 min):
python3 scripts/run_slot_evolution.py --max-programs 20 --concurrency 4
```

### 5. Phase 3 — Run Close-Behind Stand & Gate Optimizer (Experiment #2)
```bash
# Offline dry-run (verifies EVOLVE-BLOCK markers, 8 hard ramp gates, Top-3 Pareto bundle & Gen-0 baseline):
python3 scripts/run_stand_evolution.py --dry-run

# Live 5-program smoke test on sd-proj-382223:
python3 scripts/run_stand_evolution.py --smoke

# Full evolution run (20 programs, concurrency 4, ~4-6 min):
python3 scripts/run_stand_evolution.py --max-programs 20 --concurrency 4
```

### 6. Push to GitHub
```bash
git push -u origin main
```
