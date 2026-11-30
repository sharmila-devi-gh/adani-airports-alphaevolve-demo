# Adani Airports — AlphaEvolve Dual-Optimizer Airside Demo

End-to-end Google Cloud **AlphaEvolve** demonstration for multi-airport airside operations, showcasing **offline evolutionary algorithm discovery** paired with **sub-second, 100% hard-safety-verified deterministic Python execution** (zero runtime LLM tokens, zero MCP/agent infrastructure overhead):

1. **Experiment #1 — Wave-1 Slot Feasibility & Alternative-Slot Optimizer (`experiments/slot_optimizer/`):** Validates seasonal, ad-hoc airline, and General Aviation (GA) slot requests against declared runway capacity (hourly & rolling 15-minute caps), terminal passenger throughput, curfew/wake-separation rules, and apron/MARS envelopes — returning Top-3 workable alternative slots with structured constraint reasoning.
2. **Experiment #2 — Close-Behind Stand & Gate Optimizer (`experiments/stand_gate_optimizer/`):** Evolves **Top-3 Pareto-diverse Stand & Gate plans** (`Max Contact Stands`, `Min Disruption`, `Weather Buffer Resilience`) across 22 stands with ICAO wingspan limits, MARS widebody/twin-narrowbody locks, Dom/Int swing gates, AOG stand blocks, VIP stands, short-connect transfers, and split-stay tows.

> **Split-Architecture Privacy-by-Design:** Synthetic/operational airport replay datasets remain strictly client-side under `domain/scenarios/` (git-ignored). Only the seed algorithm code inside `# EVOLVE-BLOCK` markers and anonymous scalar evaluation scores/diagnostics cross to the AlphaEvolve API (`raw_scenario_bytes_egressed = 0`).

---

## Repository Structure

```text
adani-airports-alphaevolve-demo/
├── domain/                          # NMIA & CSMIA JSON config packs, schemas, 8+8 hard safety validators, 40-scenario generator
│   ├── configs/                     # nmia_config.json & csmia_config.json (declarative multi-airport portability)
│   └── scenarios/                   # Generated synthetic Slot & Stand replay suites (git-ignored JSON)
├── experiments/
│   ├── slot_optimizer/              # Exp #1: Wave-1 Slot Feasibility seed solver, 3-tier AST/safety evaluator & brief
│   └── stand_gate_optimizer/        # Exp #2: Close-Behind Stand & Gate Top-3 Pareto seed solver, 3-tier evaluator & brief
├── backend/
│   └── demo_service.py              # Lean artifact-aware runtime loader, live safety re-validator & benchmark service
├── frontend/
│   └── app.py                       # Decoupled 2-tab Streamlit + Plotly UI (Demo 1 Stand & Gate / Demo 2 Slot + Pure LLM vs AE & Verifiers)
├── scripts/
│   ├── alphaevolve_client.py        # Zero-dependency Discovery Engine v1alpha REST client
│   ├── verify_gcp_env.sh            # GCP auth, API enablement & AlphaEvolve session smoke check
│   ├── run_slot_evolution.py        # Client-side AlphaEvolve controller for Experiment #1
│   ├── run_stand_evolution.py       # Client-side AlphaEvolve controller for Experiment #2
│   └── run_pure_llm_baseline.py     # Mode B One-Shot Pure LLM Code & Direct Hero Schedule benchmark
├── artifacts/                       # Saved AlphaEvolve winners, learning curves, diffs & hero comparisons
├── tests/                           # Automated verification suite (unittest, zero external deps)
├── .env.example                     # Default GCP (`sd-proj-382223` / `asia-south1`) & AlphaEvolve settings
├── Dockerfile                       # Single-container Cloud Run image
└── requirements.txt                 # Minimal UI dependencies (`streamlit`, `plotly`, `pandas`)
```

---

## Quickstart Guide

### 1. Authenticate to GCP (`sd-proj-382223`) & Verify AlphaEvolve Access
```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project sd-proj-382223
gcloud auth application-default set-quota-project sd-proj-382223

cp .env.example .env
chmod +x scripts/verify_gcp_env.sh scripts/run_slot_evolution.py scripts/run_stand_evolution.py
./scripts/verify_gcp_env.sh --enable --check-ae
```

### 2. Generate Synthetic Replay Scenarios & Run Automated Test Suite (Offline)
```bash
python3 -m domain.scenario_generator
python3 -m unittest discover -s tests -v
```

### 3. Run Live AlphaEvolve Experiments (`sd-proj-382223` / `adani-airports-alphaevolve-engine`)
```bash
# Experiment #1 — Wave-1 Slot Feasibility Optimizer (~4-6 min for 20 programs; Ctrl-C safe):
python3 scripts/run_slot_evolution.py --dry-run
python3 scripts/run_slot_evolution.py --max-programs 20 --concurrency 4

# Experiment #2 — Close-Behind Stand & Gate Optimizer (~4-6 min for 20 programs; Ctrl-C safe):
python3 scripts/run_stand_evolution.py --dry-run
python3 scripts/run_stand_evolution.py --max-programs 20 --concurrency 4

# Optional: Capture live Pure LLM Baseline (Mode B One-Shot Code + Direct Hero Schedule Audit):
python3 scripts/run_pure_llm_baseline.py --dry-run
python3 scripts/run_pure_llm_baseline.py --experiment both --include-direct-hero
```

### 4. Launch the Interactive Demo UI Locally
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run frontend/app.py
```

The UI automatically loads your live AlphaEvolve winners from `artifacts/slot_optimizer/evolved_slot_solver.py` and `artifacts/stand_gate_optimizer/evolved_stand_solver.py` as soon as they exist (with a transparent Reference Preview mode if an experiment has not been run yet).

### 5. Deploy Single-Container Demo to Cloud Run (`asia-south1`)
```bash
gcloud run deploy adani-airports-alphaevolve-demo \
  --source . \
  --project sd-proj-382223 \
  --region asia-south1 \
  --allow-unauthenticated
```
