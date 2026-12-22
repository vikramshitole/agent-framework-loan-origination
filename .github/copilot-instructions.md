# Copilot Instructions — LoanFlow AI

## Build & Run Commands

### Frontend (React + Vite)

```bash
npm install
npm run dev          # Vite dev server on :5173, proxies /api → localhost:8000
npm run build        # tsc -b --noCheck && vite build
npm run lint         # eslint .
```

### Backend (Python FastAPI)

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

### Running Both Together

Start the backend first (`uvicorn`), then the frontend (`npm run dev`). The Vite dev server proxies all `/api` requests to `http://localhost:8000` (configured in `vite.config.ts`).

## Architecture

This is a **dual-stack application**: a React 19 frontend and a Python FastAPI backend communicating via REST + SSE (Server-Sent Events).

### Agent Pipeline (Backend)

The core business logic is a multi-agent loan origination pipeline built on **Microsoft Agent Framework** (`agent_framework.Agent` + `@tool` decorator):

1. **Concurrent phase** — KYC, Credit Check, and Income Verification agents run in parallel via `ConcurrentBuilder` from `agent_framework_orchestrations`
2. **Sequential phase** — Collateral Valuation → Underwriting → Sanction runs in order
3. **Document Extraction Agent** — A separate pre-processing agent (`backend/agents/document_extractor.py`) that uses Azure Document Intelligence to extract data from uploaded PDFs. Aadhaar PDFs are analyzed with `prebuilt-idDocument` for structured field extraction; Form 16 PDFs use `prebuilt-layout` with Markdown output. The LLM agent refines the merged results when `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_MODEL` are set; otherwise regex extraction is used for Form 16 fields. Authentication uses `DefaultAzureCredential` (recommended), falling back to API key.

The pipeline is in `backend/agents/orchestrator.py`. Each agent uses `@tool`-decorated functions that wrap mock Indian banking services in `backend/services/indian_banking.py`.

When `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_MODEL` are set, agents use `FoundryChatClient` with `DefaultAzureCredential` for LLM-powered reasoning. Without it, agents fall back to **deterministic direct tool calls** — no API key needed for development.

### Real-Time Streaming

The pipeline streams progress to the frontend via SSE:
- Backend: `GET /api/applications/{id}/process` yields `SSEEvent` objects (defined in `models/loan.py`)
- Frontend: `streamPipeline()` in `src/services/api.ts` connects with `EventSource` and dispatches typed callbacks (`onActivity`, `onChat`, `onStageChange`, `onComplete`, `onError`)

### Dual Portal Frontend

`App.tsx` switches between two portals via `portalMode` state:
- **Customer Portal** (`src/components/customer/`) — Three tabs:
  - **Apply for Loan** — Manual loan application form
  - **Upload Documents** — Upload Aadhaar + Form 16 PDFs; AI extracts data and auto-fills the Apply form
  - **My Applications** — Track and view application status with real-time agent chat
- **Officer Portal** (`src/components/officer/`) — Dashboard stats, review applications, manual approve/reject override

### Data Flow & Case Convention

The backend uses **snake_case** (Python/Pydantic), the frontend uses **camelCase** (TypeScript). The `mapApplication()` function in `src/services/api.ts` handles the bidirectional mapping. When adding new fields, update both `backend/models/loan.py` and `src/types/loan.ts`, then add the mapping in `api.ts`.

## Key Conventions

### Frontend

- **Path alias**: `@/` maps to `src/` (configured in both `vite.config.ts` and `tsconfig.json`)
- **UI components**: shadcn/ui (new-york style) with Radix primitives in `src/components/ui/`. Configured via `components.json`
- **Styling**: Tailwind CSS 4 with a custom Radix-based color scale (`neutral`, `accent`, `accent-secondary`) using CSS variables. Colors are defined in `tailwind.config.js`
- **CSS utility**: Use `cn()` from `@/lib/utils` (clsx + tailwind-merge) for conditional class merging
- **Notifications**: Use `sonner` (`toast()`) for user-facing notifications
- **Icons**: Lucide React (primary), Phosphor Icons (via Spark proxy plugin — do not remove `createIconImportProxy()` from `vite.config.ts`)

### Backend

- **Models**: All domain models are Pydantic v2 in `backend/models/loan.py`. Use `model_dump()` / `model_validate()` (not deprecated `.dict()` / `.parse_obj()`)
- **Database**: SQLite via `aiosqlite` — applications stored as JSON blobs in `backend/loanflow.db`. The `database.py` module handles all persistence
- **Agent tools**: Decorated with `@tool(approval_mode="never_require")` from `agent_framework`. Tool parameters use `Annotated[type, Field(description=...)]` for agent comprehension
- **Observability**: Structured logging + OpenTelemetry via `backend/observability.py`. Use `log_event()`, `log_tool_call()`, `log_stage_transition()` for instrumentation. Supports Azure Monitor when `AZURE_INSTRUMENTATION_KEY` is set

### Environment Variables

Copy `.env.example` to `.env`. Key variables:
- `FOUNDRY_PROJECT_ENDPOINT` + `FOUNDRY_MODEL` — enable LLM-powered agents (optional for dev)
- `CORS_ALLOWED_ORIGINS` — origins allowed by the backend (defaults to `http://localhost:5173`)
- `AZURE_INSTRUMENTATION_KEY` — enables Azure Monitor telemetry (optional)
- `LOG_LEVEL` / `LOG_FORMAT` — control backend logging (`text` for dev, `json` for prod)
