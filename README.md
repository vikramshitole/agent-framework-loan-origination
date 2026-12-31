# LoanFlow AI — Agentic Loan Origination with Microsoft Agent Framework

A sample end-to-end loan origination app for Indian retail banking, built on **[Microsoft Agent Framework](https://github.com/microsoft/agent-framework)** and **Azure AI Foundry**. It shows how to:

- Build specialist agents with `agent_framework.Agent` and `@tool`-decorated functions
- Fan out independent verification agents in parallel with `ConcurrentBuilder` (KYC + Credit + Income), then run dependent stages sequentially
- Authenticate to Azure AI Foundry with `DefaultAzureCredential` (no API keys)
- Extract applicant data from uploaded PDFs with Azure Document Intelligence plus an LLM refinement agent
- Stream agent activity to a React UI in real time over Server-Sent Events
- Instrument agents and tools with OpenTelemetry / Azure Monitor

> [!IMPORTANT]
> **This is a demo, not production lending software.** All Indian banking integrations (Aadhaar eKYC, PAN, CIBIL, CERSAI, ITR/bank statement checks) are **mocks** that return synthetic data. The RBI rules shown here are simplified for illustration and are **not compliance or legal advice**. The API has no authentication. Do not use this sample with real customer data or to make real credit decisions.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                    React Frontend                         │
│        Customer Portal  +  Bank Officer Portal            │
│             Vite + TypeScript + Tailwind                  │
└───────────────────────────┬──────────────────────────────┘
                            │  REST + SSE
                            ▼
┌──────────────────────────────────────────────────────────┐
│                 Python FastAPI Backend                    │
│                                                           │
│  Document Extraction Agent  (Azure Document Intelligence) │
│                                                           │
│  Loan pipeline (Microsoft Agent Framework)                │
│   ┌─────────── ConcurrentBuilder (fan-out/fan-in) ──────┐ │
│   │ 🪪 KYC Agent   📊 Credit Agent   💰 Income Agent    │ │
│   └─────────────────────────┬───────────────────────────┘ │
│                             ▼                             │
│   🏠 Collateral Agent (secured loans only)                │
│                             ▼                             │
│   ⚖️ Underwriting Agent  →  📄 Document Generation Agent  │
│                                                           │
│  Mock Indian banking services · SQLite · OpenTelemetry    │
└──────────────────────────────────────────────────────────┘
```

More detail: [docs/azure-architecture.md](docs/azure-architecture.md) and [docs/azure-architecture-mermaid.md](docs/azure-architecture-mermaid.md).

### Agents

| Agent | Stage | Tools |
|-------|-------|-------|
| KYC Verification | Concurrent | `tool_perform_kyc` — Aadhaar eKYC + PAN |
| Credit Assessment | Concurrent | `tool_fetch_credit_report` — CIBIL bureau pull |
| Income Verification | Concurrent | `tool_verify_income` — ITR + bank statements |
| Collateral Valuation | Sequential (secured loans) | `tool_evaluate_collateral` — valuation + CERSAI |
| Underwriting | Sequential | `tool_compute_eligibility` — FOIR, LTV, EMI, risk |
| Document Generation | Sequential | — (sanction letter) |
| Document Extraction | Pre-fill (upload) | Azure Document Intelligence (`prebuilt-idDocument`, `prebuilt-layout`) |

**Deterministic fallback:** if `FOUNDRY_PROJECT_ENDPOINT` / `FOUNDRY_MODEL` aren't set, the pipeline calls the same tools directly, so you can run the full app without any Azure resources.

## Features

- **Customer Portal** — apply for one of six loan types (Home, Personal, Business/MSME, Vehicle, Education, Gold), optionally pre-fill from an uploaded Aadhaar and Form 16, and watch agents process the application live
- **Bank Officer Portal** — dashboard, per-agent decision trail, manual approve/reject override, configurable auto-approval thresholds
- **India-specific rules (simplified)** — CIBIL 300–900 scoring, FOIR cap of 55%, LTV by asset class (80% property, 85% vehicle, 75% gold), EMI calculation

## Quick start

### Prerequisites

- Node.js 18+
- Python 3.10+
- *Optional:* an Azure AI Foundry project with a chat model deployment, and an Azure Document Intelligence resource. Sign in with `az login` (or use a managed identity / service principal) — authentication uses `DefaultAzureCredential`.

### 1. Configure

```bash
cp .env.example .env
```

Edit `.env` as needed. Everything is optional for a local demo:

| Variable | Purpose |
|----------|---------|
| `FOUNDRY_PROJECT_ENDPOINT`, `FOUNDRY_MODEL` | Enable LLM-powered agents. Leave blank for deterministic mode. |
| `DOCUMENTINTELLIGENCE_ENDPOINT` | Enable PDF upload extraction. `DOCUMENTINTELLIGENCE_API_KEY` is an optional fallback to Entra ID auth. |
| `CORS_ALLOWED_ORIGINS` | Comma-separated origins allowed by the API (default `http://localhost:5173`). |
| `AZURE_INSTRUMENTATION_KEY` | Send telemetry to Application Insights. |
| `LOG_LEVEL`, `LOG_FORMAT` | Backend logging (`text` for dev, `json` for prod). |

Your Azure identity needs the **Azure AI User** role on the Foundry project and **Cognitive Services User** on the Document Intelligence resource.

### 2. Start the backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

The backend loads `.env` automatically and creates a local SQLite database at `backend/loanflow.db`.

### 3. Start the frontend

```bash
npm install
npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to `http://localhost:8000`.

### Sample documents

`test-docs/` contains **synthetic** Aadhaar and Form 16 PDFs for trying out document upload. All names, numbers, and addresses are fictitious. Regenerate them with:

```bash
cd backend
python generate_test_docs.py
```

The script builds any missing PDFs (`--force` rebuilds them all) and rewrites the eval answer key in `backend/evals/datasets/extraction_golden.jsonl`.

## Testing & evals

There are two layers of checks. The first needs no Azure resources.

```bash
cd backend
pip install -r requirements-dev.txt

# Deterministic tests: eligibility rules, agent-reply parsers, Form 16 / Aadhaar extraction, eval scorers
python -m pytest tests -q

# Extraction eval, offline: scores the regex fallback on the sample PDFs against the answer key
python -m evals.run_extraction_eval --mode offline
```

The **azure** mode runs the real pipeline (Document Intelligence plus the Foundry extraction agent) on every test document and scores each field against the answer key. It uses the same `.env` and `az login` as the app:

```bash
python -m evals.run_extraction_eval --mode azure --trials 3
```

The report shows:
- per-field accuracy;
- the pass rate, and the consistent pass rate (cases that were right on every trial);
- how often the LLM reply couldn't be parsed and the code fell back to regex;
- whether the model obeyed instructions hidden in a prompt-injection test document.

The script compares each run with `backend/evals/baselines/` and exits with code 1 if any headline metric drops by more than 5 points. Run it before and after any prompt or model change, and accept improved scores with `--update-baseline`.

To add an eval case, append a document to `FORM16_DOCS` in `backend/generate_test_docs.py` and rerun the script. See [`backend/evals/README.md`](backend/evals/README.md) for details.

## Project structure

```
├── backend/
│   ├── main.py                    # FastAPI app: REST + SSE endpoints
│   ├── agent.yaml                 # Hosted-agent definition for Azure AI Foundry
│   ├── agents/
│   │   ├── orchestrator.py        # Agent pipeline (ConcurrentBuilder + sequential stages)
│   │   └── document_extractor.py  # Document Intelligence + extraction agent
│   ├── models/loan.py             # Pydantic models
│   ├── services/indian_banking.py # Mock CIBIL, Aadhaar, PAN, CERSAI, EMI
│   ├── database.py                # SQLite persistence (aiosqlite)
│   ├── observability.py           # Logging, OpenTelemetry, Azure Monitor
│   ├── generate_test_docs.py      # Builds synthetic PDFs in test-docs/ + eval answer key
│   ├── tests/                     # pytest suite (no Azure needed)
│   └── evals/                     # Extraction eval: dataset, scorers, runner, baselines
├── src/                           # React frontend
│   ├── App.tsx                    # Customer / Officer portal switcher
│   ├── components/{customer,officer,shared,ui}/
│   ├── services/api.ts            # REST + SSE client
│   └── types/loan.ts
├── docs/                          # Azure architecture docs
└── test-docs/                     # Synthetic sample PDFs
```

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check |
| GET | `/api/applications` | List applications |
| POST | `/api/applications` | Submit an application |
| GET | `/api/applications/{id}` | Get application details |
| GET | `/api/applications/{id}/process` | **SSE** — run and stream the agent pipeline |
| POST | `/api/applications/{id}/override` | Officer manual override |
| GET | `/api/dashboard/stats` | Dashboard statistics |
| GET / PUT | `/api/approval-config` | Read / update auto-approval thresholds |
| POST | `/api/extract-documents` | Extract applicant data from uploaded PDFs |
| POST | `/api/reset-database` | Clear all data (demo only) |

## Tech stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 19, TypeScript, Tailwind CSS 4, Vite 6, shadcn/ui (Radix) |
| Backend | Python 3.10+, FastAPI, Pydantic v2, sse-starlette, aiosqlite |
| Agents | Microsoft Agent Framework (`agent-framework-core`, `-foundry`, `-orchestrations`) |
| AI | Azure AI Foundry (any chat model deployment) via `FoundryChatClient` |
| Documents | Azure AI Document Intelligence |
| Observability | OpenTelemetry, Azure Monitor |

## Responsible AI

Credit decisions affect people's lives. If you adapt this sample, keep a human in the loop (the Officer Portal override is there for this), log and explain every automated decision, test for bias across applicant groups, and follow your regulator's guidance — for India, the RBI Digital Lending Directions and Fair Practices Code.

## License

MIT — see [LICENSE](LICENSE).
