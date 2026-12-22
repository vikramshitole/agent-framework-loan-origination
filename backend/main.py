"""
LoanFlow AI — FastAPI Backend
Exposes REST + SSE endpoints for the loan origination pipeline.
Agents are built with Microsoft Agent Framework (https://github.com/microsoft/agent-framework).

Run:
    cd backend && uvicorn main:app --reload --port 8000
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime

from dotenv import find_dotenv, load_dotenv

# Load .env (searched upward from this file) before importing agents, which read
# configuration at import time.
load_dotenv(find_dotenv())

from fastapi import FastAPI, HTTPException, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

from agents.orchestrator import run_loan_pipeline
from agents.document_extractor import extract_from_documents
from database import (
    init_db, reset_db, save_application,
    get_application as db_get_application,
    list_applications as db_list_applications,
    next_app_counter,
    get_approval_config as db_get_approval_config,
    save_approval_config as db_save_approval_config,
)
from observability import get_correlation_id, logger, set_correlation_id, log_event, log_error
from models.loan import (
    ApplicationStatus,
    ApprovalConfig,
    LoanApplication,
    LoanStage,
    LoanType,
    OfficerOverrideRequest,
    SubmitApplicationRequest,
    AgentActivity,
    AgentType,
    ActivityStatus,
)

# ── App ──────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="LoanFlow AI",
    description="Agentic Loan Origination for Indian Banks — powered by Microsoft Agent Framework + GPT 5.4",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    # Comma-separated list; defaults to the Vite dev server.
    allow_origins=[
        o.strip()
        for o in os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173").split(",")
        if o.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Database lifecycle ──────────────────────────────────────────────────────


@app.on_event("startup")
async def startup():
    await init_db()
    logger.info("SQLite database initialized (loanflow.db)")


# ── Correlation ID Middleware ────────────────────────────────────────────


@app.middleware("http")
async def add_correlation_id(request, call_next):
    """Add correlation ID to all requests for distributed tracing."""
    correlation_id = request.headers.get(
        "X-Correlation-ID",
        request.headers.get("X-Request-ID", str(uuid.uuid4())[:12]),
    )
    set_correlation_id(correlation_id)
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id

    # Log the request
    log_event(
        event_type="http_request",
        agent_name=request.url.path,
        details={"method": request.method, "status_code": response.status_code},
    )

    return response

# ── Endpoints ────────────────────────────────────────────────────────────────


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "LoanFlow AI Backend", "version": "0.1.0"}


@app.get("/api/applications")
async def list_applications_endpoint():
    """Return all applications (most recent first)."""
    apps = await db_list_applications()
    return [a.model_dump() for a in apps]


@app.get("/api/applications/{app_id}")
async def get_application(app_id: str):
    app_obj = await db_get_application(app_id)
    if not app_obj:
        raise HTTPException(status_code=404, detail="Application not found")
    return app_obj.model_dump()


@app.post("/api/applications")
async def submit_application(req: SubmitApplicationRequest):
    """
    Create a new loan application and return its ID.
    The pipeline is NOT started here — use the SSE endpoint to stream processing.
    """
    counter = await next_app_counter()

    app_id = str(uuid.uuid4())
    app_number = f"LF-2026-{counter:05d}"

    loan_app = LoanApplication(
        id=app_id,
        application_number=app_number,
        loan_type=req.loan_type,
        requested_amount=req.requested_amount,
        requested_tenure_months=req.requested_tenure_months,
        purpose=req.purpose,
        applicant=req.applicant,
        current_stage=LoanStage.KYC_VERIFICATION,
        status=ApplicationStatus.SUBMITTED,
        created_at=datetime.utcnow().isoformat(),
        updated_at=datetime.utcnow().isoformat(),
    )

    await save_application(loan_app)

    log_event(
        event_type="application_submitted",
        agent_name="API",
        details={
            "application_id": app_id,
            "application_number": app_number,
            "loan_type": req.loan_type.value,
            "requested_amount": req.requested_amount,
        },
    )

    return {"id": app_id, "application_number": app_number}


@app.get("/api/applications/{app_id}/process")
async def process_application_sse(app_id: str):
    """
    SSE endpoint — streams agent activity, chat messages, and stage
    changes as the orchestrator pipeline runs.

    Frontend connects with:
        const es = new EventSource(`/api/applications/${id}/process`);
    """
    loan_app = await db_get_application(app_id)
    if not loan_app:
        log_event(
            event_type="error",
            agent_name="process_application_sse",
            details={"error": "Application not found", "application_id": app_id},
        )
        raise HTTPException(status_code=404, detail="Application not found")

    log_event(
        event_type="pipeline_started",
        agent_name="orchestrator",
        details={"application_id": app_id, "application_number": loan_app.application_number},
    )

    async def event_generator():
        final_state_saved = False
        async for sse_event in run_loan_pipeline(loan_app):
            if sse_event.event == "complete":
                await save_application(loan_app)
                final_state_saved = True
                log_event(
                    event_type="pipeline_completed",
                    agent_name="orchestrator",
                    details={"application_id": app_id, "final_status": loan_app.status.value},
                )
            yield {
                "event": sse_event.event,
                "data": json.dumps(sse_event.data),
            }
        if not final_state_saved:
            await save_application(loan_app)
            log_event(
                event_type="pipeline_completed",
                agent_name="orchestrator",
                details={"application_id": app_id, "final_status": loan_app.status.value},
            )

    return EventSourceResponse(
        event_generator(),
        ping=15,              # send SSE comment every 15s to keep connection alive
        ping_message_factory=lambda: "keepalive",
    )


@app.post("/api/applications/{app_id}/override")
async def officer_override(app_id: str, req: OfficerOverrideRequest):
    """Allow bank officer to manually approve or reject an application."""
    loan_app = await db_get_application(app_id)
    if not loan_app:
        raise HTTPException(status_code=404, detail="Application not found")

    # Validate transitions from pending_approval
    if loan_app.status == ApplicationStatus.PENDING_APPROVAL:
        if req.new_status not in (ApplicationStatus.APPROVED, ApplicationStatus.REJECTED):
            raise HTTPException(
                status_code=400,
                detail="Pending approval applications can only be approved or rejected",
            )
        # On approval, ensure stage is set to SANCTION for pipeline resumption
        if req.new_status == ApplicationStatus.APPROVED:
            loan_app.current_stage = LoanStage.SANCTION

    loan_app.status = req.new_status
    loan_app.updated_at = datetime.utcnow().isoformat()
    loan_app.agent_activities.append(
        AgentActivity(
            id=str(uuid.uuid4()),
            agent_type=AgentType.ORCHESTRATOR,
            agent_name="Officer Override",
            action=f"Manual {req.new_status.value}",
            detail=req.remarks or "No remarks",
            status=ActivityStatus.COMPLETED,
            timestamp=datetime.utcnow().isoformat(),
        )
    )

    await save_application(loan_app)
    return loan_app.model_dump()


@app.get("/api/dashboard/stats")
async def dashboard_stats():
    """Aggregate stats for the officer dashboard."""
    apps = await db_list_applications()
    pending_statuses = {
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.IN_REVIEW,
        ApplicationStatus.KYC_PENDING,
        ApplicationStatus.CREDIT_CHECK_PENDING,
        ApplicationStatus.UNDERWRITING,
        ApplicationStatus.PENDING_APPROVAL,
    }
    approved_statuses = {ApplicationStatus.APPROVED, ApplicationStatus.SANCTIONED}

    return {
        "total_applications": len(apps),
        "pending_review": sum(1 for a in apps if a.status in pending_statuses),
        "approved": sum(1 for a in apps if a.status in approved_statuses),
        "rejected": sum(1 for a in apps if a.status == ApplicationStatus.REJECTED),
        "disbursed": sum(1 for a in apps if a.status == ApplicationStatus.DISBURSED),
        "total_disbursed_amount": sum(
            (a.underwriting.approved_amount if a.underwriting and a.underwriting.approved_amount else a.requested_amount)
            for a in apps
            if a.status in (ApplicationStatus.DISBURSED, ApplicationStatus.SANCTIONED)
        ),
        "average_processing_days": 2,
        "pending_approval": sum(1 for a in apps if a.status == ApplicationStatus.PENDING_APPROVAL),
    }


@app.get("/api/approval-config")
async def get_approval_config():
    """Return the current approval gate configuration."""
    config = await db_get_approval_config()
    return config.model_dump()


@app.put("/api/approval-config")
async def update_approval_config(config: ApprovalConfig):
    """Update the approval gate configuration."""
    await db_save_approval_config(config)
    log_event(
        event_type="approval_config_updated",
        agent_name="API",
        details=config.model_dump(),
    )
    return config.model_dump()


@app.post("/api/reset-database")
async def reset_database():
    """Drop all application data and recreate tables. Use with caution."""
    await reset_db()
    log_event(
        event_type="database_reset",
        agent_name="API",
        details={"action": "All application data deleted, tables recreated"},
    )
    return {"status": "ok", "message": "Database reset successfully. All applications deleted."}


MAX_PDF_SIZE = 10 * 1024 * 1024  # 10 MB


@app.post("/api/extract-documents")
async def extract_documents(
    aadhaar_pdf: UploadFile = File(..., description="Aadhaar card PDF"),
    form16_pdf: UploadFile = File(..., description="Form 16 salary certificate PDF"),
):
    """Extract applicant information from uploaded Aadhaar and Form 16 PDFs using AI."""
    # Validate file types
    for upload, label in [(aadhaar_pdf, "Aadhaar"), (form16_pdf, "Form 16")]:
        if upload.content_type and upload.content_type != "application/pdf":
            raise HTTPException(
                status_code=400,
                detail=f"{label} file must be a PDF (got {upload.content_type})",
            )

    # Read and validate sizes
    aadhaar_bytes = await aadhaar_pdf.read()
    form16_bytes = await form16_pdf.read()

    for data, label in [(aadhaar_bytes, "Aadhaar"), (form16_bytes, "Form 16")]:
        if len(data) > MAX_PDF_SIZE:
            raise HTTPException(
                status_code=400,
                detail=f"{label} PDF exceeds maximum size of 10 MB",
            )
        if len(data) == 0:
            raise HTTPException(
                status_code=400,
                detail=f"{label} PDF file is empty",
            )

    log_event(
        event_type="document_extraction_started",
        agent_name="Document Extraction Agent",
        details={
            "aadhaar_size": len(aadhaar_bytes),
            "form16_size": len(form16_bytes),
        },
    )

    try:
        result = await extract_from_documents(aadhaar_bytes, form16_bytes)
        log_event(
            event_type="document_extraction_completed",
            agent_name="Document Extraction Agent",
            details={"extracted_name": result.full_name, "has_pan": bool(result.pan_number)},
        )
        return result.model_dump()
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        log_error(
            error_type="document_extraction",
            message=str(e),
            exception=e,
        )
        raise HTTPException(status_code=500, detail=f"Document extraction failed: {str(e)}")
