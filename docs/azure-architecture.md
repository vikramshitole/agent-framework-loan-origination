# LoanFlow AI - Azure Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────────────────────┐
│                                         AZURE CLOUD                                         │
│                                                                                             │
│  ┌───────────────────────────────────────────────────────────────────────────────────────┐   │
│  │                              AZURE APP SERVICE / ACA                                  │   │
│  │                                                                                       │   │
│  │  ┌─────────────────────┐          ┌──────────────────────────────────────────────┐    │   │
│  │  │   FRONTEND (SPA)    │          │            BACKEND (FastAPI)                  │    │   │
│  │  │                     │  /api/*  │                                               │    │   │
│  │  │  React 19 + Vite    │────────▶│  main.py (:8000)                              │    │   │
│  │  │  TypeScript         │  REST   │  ┌─────────────┐  ┌────────────────────────┐  │    │   │
│  │  │  Tailwind + Radix   │  + SSE  │  │ REST API    │  │ SSE Streaming          │  │    │   │
│  │  │                     │         │  │ Endpoints   │  │ (Real-time Agent Logs) │  │    │   │
│  │  │  ┌───────────────┐  │         │  └──────┬──────┘  └──────────┬─────────────┘  │    │   │
│  │  │  │Customer Portal│  │         │         │                    │                 │    │   │
│  │  │  │ - Apply Loan  │  │         │  ┌──────▼────────────────────▼──────────────┐  │    │   │
│  │  │  │ - Upload Docs │  │         │  │         AGENT PIPELINE                   │  │    │   │
│  │  │  │ - Track Status│  │         │  │    (Microsoft Agent Framework)            │  │    │   │
│  │  │  └───────────────┘  │         │  │                                          │  │    │   │
│  │  │  ┌───────────────┐  │         │  │  ┌──────────────────────────────────┐    │  │    │   │
│  │  │  │Officer Portal │  │         │  │  │  CONCURRENT PHASE                │    │  │    │   │
│  │  │  │ - Dashboard   │  │         │  │  │  (ConcurrentBuilder)             │    │  │    │   │
│  │  │  │ - Review Apps │  │         │  │  │                                  │    │  │    │   │
│  │  │  │ - Approve/Rej │  │         │  │  │  ┌──────────┐ ┌──────────────┐  │    │  │    │   │
│  │  │  └───────────────┘  │         │  │  │  │ KYC      │ │ Credit       │  │    │  │    │   │
│  │  └─────────────────────┘         │  │  │  │ Agent    │ │ Agent        │  │    │  │    │   │
│  │                                  │  │  │  │ (Aadhaar │ │ (CIBIL      │  │    │  │    │   │
│  │                                  │  │  │  │  + PAN)  │ │  Bureau)    │  │    │  │    │   │
│  │                                  │  │  │  └──────────┘ └──────────────┘  │    │  │    │   │
│  │                                  │  │  │  ┌──────────────────────────┐   │    │  │    │   │
│  │                                  │  │  │  │ Income Verification     │   │    │  │    │   │
│  │                                  │  │  │  │ Agent (ITR + Bank Stmt) │   │    │  │    │   │
│  │                                  │  │  │  └──────────────────────────┘   │    │  │    │   │
│  │                                  │  │  └──────────────────────────────────┘    │  │    │   │
│  │                                  │  │                                          │  │    │   │
│  │                                  │  │  ┌──────────────────────────────────┐    │  │    │   │
│  │                                  │  │  │  SEQUENTIAL PHASE               │    │  │    │   │
│  │                                  │  │  │                                  │    │  │    │   │
│  │                                  │  │  │  Collateral ──▶ Underwriting    │    │  │    │   │
│  │                                  │  │  │  Agent          Agent           │    │  │    │   │
│  │                                  │  │  │       │              │          │    │  │    │   │
│  │                                  │  │  │       │         ┌────▼────┐     │    │  │    │   │
│  │                                  │  │  │       │         │Approval │     │    │  │    │   │
│  │                                  │  │  │       │         │  Gate   │     │    │  │    │   │
│  │                                  │  │  │       │         │(Human)  │     │    │  │    │   │
│  │                                  │  │  │       │         └────┬────┘     │    │  │    │   │
│  │                                  │  │  │       │              │          │    │  │    │   │
│  │                                  │  │  │       └──────▶ Sanction ────▶   │    │  │    │   │
│  │                                  │  │  │                Agent            │    │  │    │   │
│  │                                  │  │  │            (Doc Generation)     │    │  │    │   │
│  │                                  │  │  └──────────────────────────────────┘    │  │    │   │
│  │                                  │  └──────────────────────────────────────────┘  │    │   │
│  │                                  │                                                │    │   │
│  │                                  │  ┌──────────────────────┐                      │    │   │
│  │                                  │  │  Document Extractor  │                      │    │   │
│  │                                  │  │  Agent (PDF Upload)  │                      │    │   │
│  │                                  │  └──────────┬───────────┘                      │    │   │
│  │                                  │             │                                   │    │   │
│  │                                  │  ┌──────────▼───────────┐                      │    │   │
│  │                                  │  │   SQLite (loanflow   │                      │    │   │
│  │                                  │  │   .db) Persistence   │                      │    │   │
│  │                                  │  └──────────────────────┘                      │    │   │
│  │                                  └────────────────────────────────────────────────┘    │   │
│  └───────────────────────────────────────────────────────────────────────────────────────┘   │
│                                           │                                                  │
│              ┌────────────────────────────┼─────────────────────────────────┐                │
│              │                            │                                 │                │
│              ▼                            ▼                                 ▼                │
│  ┌───────────────────────┐  ┌──────────────────────────┐  ┌──────────────────────────────┐  │
│  │  AZURE AI FOUNDRY     │  │  AZURE DOCUMENT          │  │  AZURE MONITOR               │  │
│  │  (Azure OpenAI)       │  │  INTELLIGENCE             │  │  (Application Insights)      │  │
│  │                       │  │                            │  │                              │  │
│  │  Model: GPT 5.4       │  │  prebuilt-idDocument       │  │  - Distributed Traces        │  │
│  │                       │  │  (Aadhaar PDF → fields)    │  │  - Structured Logs           │  │
│  │  FoundryChatClient    │  │                            │  │  - OpenTelemetry Spans       │  │
│  │  + DefaultAzure       │  │  prebuilt-layout           │  │  - Correlation IDs           │  │
│  │    Credential         │  │  (Form 16 PDF → Markdown)  │  │  - Agent Call Metrics        │  │
│  │                       │  │                            │  │                              │  │
│  │  Powers all 7 agents: │  │  + DefaultAzureCredential  │  │  OTEL_EXPORTER_OTLP_ENDPOINT│  │
│  │  KYC, Credit, Income, │  │  (fallback: API key)       │  │  AZURE_INSTRUMENTATION_KEY  │  │
│  │  Collateral, Underwr, │  │                            │  │                              │  │
│  │  Sanction, Orchestr.  │  │  Used by: Document         │  │  Agent Framework native      │  │
│  │                       │  │  Extractor Agent            │  │  OTel integration            │  │
│  └───────────────────────┘  └──────────────────────────────┘  └──────────────────────────────┘  │
│                                                                                             │
│  ┌───────────────────────────────────────────────────────────────────────────────────────┐   │
│  │                           AZURE IDENTITY (DefaultAzureCredential)                     │   │
│  │                                                                                       │   │
│  │   Unified auth for ALL Azure services — Managed Identity / Service Principal / CLI    │   │
│  │   No API keys needed for OpenAI or Monitor. Doc Intelligence has key fallback.        │   │
│  └───────────────────────────────────────────────────────────────────────────────────────┘   │
│                                                                                             │
│  ┌───────────────────────────────────────────────────────────────────────────────────────┐   │
│  │                      AZURE AI AGENT SERVER (agent.yaml - HOBO)                        │   │
│  │                                                                                       │   │
│  │   Declarative hosted agent config — protocol: responses, model: gpt-5.4               │   │
│  │   Environment passthrough: FOUNDRY_PROJECT_ENDPOINT, FOUNDRY_MODEL, ...               │   │
│  └───────────────────────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────────────────────┘

                              ┌──────────────────────────┐
                              │   EXTERNAL (MOCKED)      │
                              │   INDIAN BANKING APIs    │
                              │                          │
                              │   - UIDAI (Aadhaar eKYC) │
                              │   - NSDL (PAN verify)    │
                              │   - CIBIL TransUnion     │
                              │   - ITR / Bank Stmts     │
                              │   - CERSAI (Collateral)  │
                              │   - RBI Norms (Eligib.)  │
                              └──────────────────────────┘
```

## Data Flow Summary

```
                    ┌────────┐
                    │  User  │
                    │Browser │
                    └───┬────┘
                        │ HTTPS
                        ▼
               ┌─────────────────┐
               │  React SPA      │  Customer Portal: Apply / Upload / Track
               │  (Static Files) │  Officer Portal:  Dashboard / Review / Approve
               └────────┬────────┘
                        │ /api/* (REST + SSE)
                        ▼
               ┌─────────────────┐      ┌──────────────────┐
               │  FastAPI Backend │─────▶│  SQLite Database  │
               │  (:8000)        │      │  (loanflow.db)    │
               └───┬─────┬───┬──┘      └──────────────────┘
                   │     │   │
          ┌────────┘     │   └─────────────┐
          ▼              ▼                  ▼
  ┌───────────────┐ ┌──────────────┐ ┌─────────────────┐
  │ Azure AI      │ │ Azure Doc    │ │ Azure Monitor   │
  │ Foundry       │ │ Intelligence │ │ App Insights    │
  │ (GPT 5.4)    │ │              │ │ + OpenTelemetry │
  │               │ │ Aadhaar PDF  │ │                 │
  │ 7 AI Agents   │ │ Form 16 PDF  │ │ Traces, Logs,   │
  │ via Agent     │ │              │ │ Metrics, Corr.  │
  │ Framework     │ │              │ │ IDs             │
  └───────────────┘ └──────────────┘ └─────────────────┘
```

## Azure Services Inventory

| Azure Service | Purpose | Auth Method |
|---|---|---|
| **Azure AI Foundry (Azure OpenAI)** | LLM reasoning for all 7 agents (GPT 5.4) | DefaultAzureCredential |
| **Azure Document Intelligence** | PDF data extraction (Aadhaar, Form 16) | DefaultAzureCredential (key fallback) |
| **Azure Monitor / App Insights** | Distributed tracing, structured logs, metrics | Connection string |
| **Azure Identity** | Unified authentication across all services | Managed Identity / SPN / CLI |
| **Azure AI Agent Server** | Hosted agent deployment (HOBO pattern) | Environment variables |
| **Azure App Service / ACA** | Hosting (frontend + backend) | N/A (deployment target) |

## Agent Pipeline Detail

```
            ┌──────────────────────────────────────────────────┐
            │               LOAN APPLICATION SUBMITTED          │
            └──────────────────────┬───────────────────────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │    CONCURRENT VERIFICATION   │
                    │     (ConcurrentBuilder)       │
                    │    ~2s (parallel execution)   │
                    │                               │
                    │  ┌─────┐ ┌──────┐ ┌───────┐  │
                    │  │ KYC │ │Credit│ │Income │  │
                    │  └──┬──┘ └──┬───┘ └──┬────┘  │
                    │     │       │        │        │
                    └─────┼───────┼────────┼────────┘
                          └───────┼────────┘
                                  ▼
                    ┌─────────────────────────────┐
                    │   COLLATERAL VALUATION       │  (only for secured loans:
                    │   (Sequential)               │   Home, Vehicle, Gold)
                    └──────────────┬──────────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │   UNDERWRITING               │
                    │   (Eligibility + RBI Norms)  │
                    └──────────────┬──────────────┘
                                   │
                          ┌────────▼────────┐
                          │  APPROVAL GATE   │  (configurable human-in-the-loop)
                          │  Officer Review  │  High-risk / above-threshold
                          └────────┬────────┘
                                   │
                    ┌──────────────▼──────────────┐
                    │   SANCTION & DISBURSEMENT    │
                    │   (Document Generation)      │
                    └─────────────────────────────┘
```
