# LoanFlow AI — Azure Architecture Diagrams (Mermaid)

## 1. High-Level Azure Architecture

```mermaid
graph TB
    subgraph Users["👤 Users"]
        Customer["Customer<br/>(Loan Applicant)"]
        Officer["Bank Officer<br/>(Reviewer)"]
    end

    subgraph Azure["☁️ Azure Cloud"]

        subgraph AppHost["Azure App Service / Azure Container Apps"]

            subgraph Frontend["Frontend — React 19 SPA"]
                CP["Customer Portal<br/>• Apply for Loan<br/>• Upload Documents<br/>• Track Applications"]
                OP["Officer Portal<br/>• Dashboard &amp; Stats<br/>• Review Applications<br/>• Approve / Reject"]
            end

            subgraph Backend["Backend — FastAPI :8000"]
                API["REST API + SSE Streaming"]
                DocExtractor["Document Extractor Agent<br/>(PDF Upload Processing)"]
                Pipeline["Agent Pipeline<br/>(Microsoft Agent Framework)"]
                DB[("SQLite<br/>loanflow.db")]
            end
        end

        subgraph AzureAI["Azure AI Services"]
            Foundry["Azure AI Foundry<br/>(Azure OpenAI)<br/>Model: GPT 5.4"]
            DocIntel["Azure Document<br/>Intelligence<br/>• prebuilt-idDocument<br/>• prebuilt-layout"]
            AgentServer["Azure AI Agent Server<br/>(HOBO — agent.yaml)"]
        end

        subgraph Observability["Observability"]
            AppInsights["Azure Monitor<br/>Application Insights"]
            OTel["OpenTelemetry<br/>OTLP Exporter"]
        end

        Identity["Azure Identity<br/>(DefaultAzureCredential)<br/>Managed Identity / SPN / CLI"]
    end

    subgraph External["🏦 External Banking APIs (Mocked)"]
        UIDAI["UIDAI — Aadhaar eKYC"]
        NSDL["NSDL — PAN Verification"]
        CIBIL["CIBIL TransUnion — Credit Bureau"]
        ITR["ITR + Bank Statements"]
        CERSAI["CERSAI — Collateral Registry"]
        RBI["RBI Norms — Eligibility"]
    end

    Customer -->|HTTPS| CP
    Officer -->|HTTPS| OP
    CP -->|"/api/* (REST + SSE)"| API
    OP -->|"/api/* (REST + SSE)"| API

    API --> DB
    API --> Pipeline
    API --> DocExtractor

    Pipeline -->|FoundryChatClient| Foundry
    DocExtractor -->|"Aadhaar &amp; Form 16 PDFs"| DocIntel
    Pipeline -->|"Tool Calls"| External

    Pipeline -.->|Traces &amp; Logs| AppInsights
    API -.->|Correlation IDs| AppInsights
    AppInsights --- OTel

    Foundry -.-|Auth| Identity
    DocIntel -.-|Auth| Identity
    AppInsights -.-|Connection String| Identity
    AgentServer -.-|"Hosts Agents"| Foundry

    style Azure fill:#e6f3ff,stroke:#0078d4,stroke-width:2px
    style AzureAI fill:#fff3e0,stroke:#ff8f00,stroke-width:2px
    style Observability fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style AppHost fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style Frontend fill:#e8eaf6,stroke:#3f51b5,stroke-width:1px
    style Backend fill:#fce4ec,stroke:#c62828,stroke-width:1px
    style External fill:#fff8e1,stroke:#f57f17,stroke-width:2px
    style Users fill:#f1f8e9,stroke:#558b2f,stroke-width:2px
```

---

## 2. Agent Pipeline — Concurrent + Sequential Phases

```mermaid
flowchart TD
    Start(["📋 Loan Application Submitted"])

    subgraph Concurrent["⚡ CONCURRENT PHASE — ConcurrentBuilder (~2s)"]
        direction LR
        KYC["🔍 KYC Agent<br/>Aadhaar eKYC + PAN"]
        Credit["📊 Credit Agent<br/>CIBIL TransUnion"]
        Income["💰 Income Agent<br/>ITR + Bank Statements"]
    end

    Aggregate["Aggregate Results"]

    Collateral{"Secured Loan?<br/>(Home / Vehicle / Gold)"}
    CollateralAgent["🏠 Collateral Agent<br/>CERSAI Registry Check"]

    Underwriting["⚖️ Underwriting Agent<br/>RBI Norms + FOIR + LTV"]

    ApprovalGate{"🚦 Approval Gate<br/>High Risk / Above Threshold?"}
    PendingApproval["⏸️ Pending Officer Approval"]
    OfficerAction{"Officer Decision"}

    Sanction["📄 Sanction Agent<br/>Document Generation"]
    Disbursement(["✅ Disbursement Complete"])
    Rejected(["❌ Application Rejected"])

    Start --> Concurrent
    KYC --> Aggregate
    Credit --> Aggregate
    Income --> Aggregate
    Aggregate --> Collateral
    Collateral -->|Yes| CollateralAgent
    Collateral -->|No| Underwriting
    CollateralAgent --> Underwriting
    Underwriting --> ApprovalGate
    ApprovalGate -->|"Auto-Approved"| Sanction
    ApprovalGate -->|"Needs Review"| PendingApproval
    PendingApproval --> OfficerAction
    OfficerAction -->|Approved| Sanction
    OfficerAction -->|Rejected| Rejected
    Sanction --> Disbursement

    style Concurrent fill:#e3f2fd,stroke:#1565c0,stroke-width:2px
    style ApprovalGate fill:#fff3e0,stroke:#e65100,stroke-width:2px
    style Disbursement fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    style Rejected fill:#ffebee,stroke:#c62828,stroke-width:2px
    style PendingApproval fill:#fff8e1,stroke:#f57f17,stroke-width:2px
```

---

## 3. Data Flow — Request Lifecycle

```mermaid
sequenceDiagram
    actor Customer
    actor Officer
    participant SPA as React SPA
    participant API as FastAPI Backend
    participant DB as SQLite
    participant Agents as Agent Framework
    participant LLM as Azure OpenAI<br/>(GPT 5.4)
    participant DocAI as Azure Doc<br/>Intelligence
    participant Banks as Banking APIs<br/>(Mocked)
    participant Monitor as Azure Monitor

    Note over Customer, Monitor: LOAN APPLICATION FLOW

    Customer->>SPA: Upload Aadhaar + Form 16 PDFs
    SPA->>API: POST /api/extract-documents
    API->>DocAI: prebuilt-idDocument (Aadhaar)
    DocAI-->>API: Name, DOB, Address, ID
    API->>DocAI: prebuilt-layout (Form 16)
    DocAI-->>API: Salary, Employer, PAN
    API-->>SPA: ExtractedDocumentData
    SPA-->>Customer: Review extracted data

    Customer->>SPA: Submit loan application
    SPA->>API: POST /api/applications
    API->>DB: Store application
    API-->>SPA: Application ID

    Customer->>SPA: Start processing
    SPA->>API: GET /api/applications/{id}/process (SSE)
    API->>Monitor: Correlation ID + start trace

    par Concurrent Verification
        API->>Agents: KYC Agent
        Agents->>LLM: Reason about KYC
        Agents->>Banks: Aadhaar eKYC + PAN
        Banks-->>Agents: KYC results
    and
        API->>Agents: Credit Agent
        Agents->>LLM: Reason about credit
        Agents->>Banks: CIBIL query
        Banks-->>Agents: Credit score
    and
        API->>Agents: Income Agent
        Agents->>LLM: Reason about income
        Agents->>Banks: ITR + bank stmts
        Banks-->>Agents: Income data
    end

    Agents-->>API: Aggregated results
    API-->>SPA: SSE: verification_complete

    API->>Agents: Underwriting Agent
    Agents->>LLM: Eligibility assessment
    Agents->>Banks: RBI norms calculation
    Banks-->>Agents: Eligibility result
    Agents-->>API: Underwriting decision
    API-->>SPA: SSE: underwriting_complete

    alt Needs Officer Approval
        API->>DB: Status → pending_approval
        API-->>SPA: SSE: pending_approval
        Officer->>SPA: Review application
        SPA->>API: POST /api/applications/{id}/override
        API->>DB: Update decision
        API->>Agents: Sanction Agent (resume)
    else Auto-Approved
        API->>Agents: Sanction Agent
    end

    Agents->>LLM: Generate sanction letter
    Agents-->>API: Sanction document
    API->>DB: Status → disbursement
    API-->>SPA: SSE: disbursement_complete
    API->>Monitor: End trace + metrics

    SPA-->>Customer: Loan sanctioned!
```

---

## 4. Azure Services Map

```mermaid
graph LR
    subgraph Compute["Compute"]
        AppService["Azure App Service<br/>or Container Apps"]
    end

    subgraph AI["AI + Cognitive"]
        OpenAI["Azure AI Foundry<br/>(OpenAI GPT 5.4)"]
        DocIntel["Azure Document<br/>Intelligence"]
        AgentSrv["Azure AI<br/>Agent Server"]
    end

    subgraph Monitoring["Monitoring"]
        Insights["Application<br/>Insights"]
        OTel["OpenTelemetry<br/>Collector"]
    end

    subgraph Security["Identity &amp; Security"]
        AAD["Azure Identity<br/>(DefaultAzureCredential)"]
    end

    AppService -->|"Agent Framework<br/>FoundryChatClient"| OpenAI
    AppService -->|"PDF extraction<br/>prebuilt models"| DocIntel
    AppService -.->|"Traces &amp; Logs"| Insights
    Insights --- OTel
    AgentSrv -->|"Hosts"| OpenAI

    AAD -.->|Authenticates| OpenAI
    AAD -.->|Authenticates| DocIntel
    AAD -.->|Authenticates| Insights

    style Compute fill:#e8eaf6,stroke:#283593,stroke-width:2px
    style AI fill:#fff3e0,stroke:#e65100,stroke-width:2px
    style Monitoring fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    style Security fill:#fce4ec,stroke:#b71c1c,stroke-width:2px
```

---

## Azure Services Inventory

| Service | Purpose | Auth |
|---|---|---|
| **Azure AI Foundry (OpenAI)** | GPT 5.4 — powers all 7 agents | `DefaultAzureCredential` |
| **Azure Document Intelligence** | PDF extraction (Aadhaar, Form 16) | `DefaultAzureCredential` (key fallback) |
| **Azure Monitor / App Insights** | Distributed tracing, logs, metrics | Connection string |
| **Azure Identity** | Unified managed-identity auth | Managed Identity / SPN / CLI |
| **Azure AI Agent Server** | Hosted agent deployment (HOBO) | Environment variables |
| **Azure App Service / ACA** | Application hosting | N/A (deployment target) |
