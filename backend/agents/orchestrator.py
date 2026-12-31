"""
Loan Origination Agent Framework.

Uses Microsoft Agent Framework (https://github.com/microsoft/agent-framework)
to implement a multi-agent orchestration for loan origination.

Architecture (based on microsoft/agent-framework hosted agents sample):
- Each agent gets its own FoundryChatClient(credential=DefaultAzureCredential())
- Independent verification agents (KYC, Credit, Income) run concurrently
  via ConcurrentBuilder from agent_framework_orchestrations
- The concurrent workflow is exposed as an agent-like entry point:
    workflow = ConcurrentBuilder(participants=[...]).build()
    workflow_agent = workflow.as_agent()
- Dependent stages (Collateral, Underwriting, Sanction) run sequentially
- Falls back to deterministic direct tool calls when no Azure endpoint is configured

Pipeline flow:
  [KYC + Credit + Income] (concurrent) -> (Collateral) -> Underwriting -> Sanction
"""

from __future__ import annotations

import asyncio
import re
import os
import time
import uuid
from datetime import datetime
from typing import Annotated, AsyncGenerator, Optional

from pydantic import Field

from observability import (
    get_correlation_id,
    log_error,
    log_llm_call,
    log_stage_transition,
    log_tool_call,
    logger,
    set_application_id,
    trace_span,
)
from models.loan import (
    AadhaarInfo,
    AgentActivity,
    AgentType,
    ApplicationStatus,
    ActivityStatus,
    ChatMessage,
    CreditBureauReport,
    EmploymentInfo,
    IncomeVerification,
    KYCResult,
    LoanApplication,
    LoanStage,
    LoanType,
    PANInfo,
    RiskCategory,
    SSEEvent,
    UnderwritingDecision,
)
from database import get_approval_config
from services.indian_banking import (
    compute_eligibility,
    evaluate_collateral,
    fetch_credit_report,
    perform_kyc,
    verify_income,
)

# ── Microsoft Agent Framework imports ────────────────────────────────────────

from agent_framework import Agent, tool
from agent_framework_orchestrations import ConcurrentBuilder

try:
    from agent_framework.foundry import FoundryChatClient
    from azure.identity import DefaultAzureCredential

    # FoundryChatClient reads FOUNDRY_PROJECT_ENDPOINT and FOUNDRY_MODEL from the
    # environment. When either is missing, agents fall back to deterministic tool calls.
    _foundry_endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
    _foundry_model = os.environ.get("FOUNDRY_MODEL", "").strip()

    if _foundry_endpoint and _foundry_model:
        _credential = DefaultAzureCredential()
        _foundry_available = True
    else:
        _credential = None
        _foundry_available = False
except Exception:
    _credential = None
    _foundry_available = False


# ── Agent names ──────────────────────────────────────────────────────────────

AGENT_NAMES: dict[AgentType, str] = {
    AgentType.ORCHESTRATOR: "Orchestrator Agent",
    AgentType.INTAKE: "Customer Intake Agent",
    AgentType.KYC: "KYC Verification Agent",
    AgentType.CREDIT: "Credit Assessment Agent",
    AgentType.UNDERWRITING: "Underwriting Agent",
    AgentType.DOCUMENT_GEN: "Document Generation Agent",
}


# ── Helpers ──────────────────────────────────────────────────────────────────


def _uid() -> str:
    return str(uuid.uuid4())


def _now() -> str:
    return datetime.utcnow().isoformat()


def _activity(
    agent_type: AgentType,
    action: str,
    detail: str,
    status: ActivityStatus = ActivityStatus.RUNNING,
) -> AgentActivity:
    return AgentActivity(
        id=_uid(),
        agent_type=agent_type,
        agent_name=AGENT_NAMES[agent_type],
        action=action,
        detail=detail,
        status=status,
        timestamp=_now(),
    )


def _chat(agent_type: AgentType, content: str) -> ChatMessage:
    return ChatMessage(
        id=_uid(),
        role="agent",
        agent_type=agent_type,
        content=content,
        timestamp=_now(),
    )


def _fmt_inr(val: float) -> str:
    return f"\u20b9{val:,.0f}"


# ══════════════════════════════════════════════════════════════════════════════
# Tool functions registered with Microsoft Agent Framework @tool decorator.
# These wrap the mock Indian banking services and are callable by agents.
# ══════════════════════════════════════════════════════════════════════════════


@tool(approval_mode="never_require")
async def tool_perform_kyc(
    aadhaar_number: Annotated[str, Field(description="12-digit Aadhaar number")],
    pan_number: Annotated[str, Field(description="10-character PAN number")],
) -> str:
    """Perform KYC verification using Aadhaar eKYC and PAN verification gateways."""
    kyc = await perform_kyc(aadhaar_number, pan_number)
    return (
        f"KYC Status: {kyc.kyc_status}\n"
        f"Aadhaar: {kyc.aadhaar.number} (verified={kyc.aadhaar.verified})\n"
        f"PAN: {kyc.pan.number} (verified={kyc.pan.verified})\n"
        f"CKYC Number: {kyc.ckyc_number or 'N/A'}"
    )


@tool(approval_mode="never_require")
async def tool_fetch_credit_report(
    pan_number: Annotated[str, Field(description="PAN number for credit bureau lookup")],
) -> str:
    """Fetch credit report from CIBIL TransUnion bureau."""
    report = await fetch_credit_report(pan_number)
    return (
        f"Bureau: {report.bureau}\n"
        f"Score: {report.score} ({report.score_category})\n"
        f"Active Loans: {report.active_loans}\n"
        f"Overdue Accounts: {report.overdue_accounts}\n"
        f"Total Outstanding: {_fmt_inr(report.total_outstanding)}"
    )


@tool(approval_mode="never_require")
async def tool_verify_income(
    employment_type: Annotated[str, Field(description="salaried, self_employed, or business")],
    monthly_income: Annotated[float, Field(description="Monthly income in INR")],
) -> str:
    """Verify applicant income through ITR records and bank statement analysis."""
    employment = EmploymentInfo(
        type=employment_type,
        employer="Tech Corp India Pvt. Ltd.",
        designation="Senior Engineer",
        monthly_income=monthly_income,
        years_of_experience=8,
        industry_type="Information Technology",
    )
    income = await verify_income(employment)
    return (
        f"Annual Income: {_fmt_inr(income.annual_income)}\n"
        f"ITR Filed: {income.itr_years} years\n"
        f"Avg Monthly Balance: {_fmt_inr(income.average_monthly_balance)}\n"
        f"Status: {income.verification_status}"
    )


@tool(approval_mode="never_require")
async def tool_evaluate_collateral(
    loan_type: Annotated[str, Field(description="Loan type: home, vehicle, or gold")],
    declared_value: Annotated[float, Field(description="Declared value of collateral in INR")],
) -> str:
    """Evaluate collateral value and check CERSAI registry for encumbrances."""
    collateral = await evaluate_collateral(LoanType(loan_type), declared_value)
    return (
        f"Type: {collateral.type}\n"
        f"Description: {collateral.description}\n"
        f"Estimated Value: {_fmt_inr(collateral.estimated_value)}\n"
        f"LTV Ratio: {collateral.ltv_ratio * 100:.0f}%\n"
        f"CERSAI Check: {'Clear \u2705' if collateral.cersai_check else 'N/A'}"
    )


@tool(approval_mode="never_require")
async def tool_compute_eligibility(
    loan_type: Annotated[str, Field(description="Loan product type")],
    amount: Annotated[float, Field(description="Requested loan amount in INR")],
    tenure: Annotated[int, Field(description="Requested tenure in months")],
    monthly_income: Annotated[float, Field(description="Monthly income in INR")],
    credit_score: Annotated[int, Field(description="CIBIL credit score")],
    existing_emis: Annotated[float, Field(description="Existing monthly EMI obligations in INR")],
) -> str:
    """Compute loan eligibility, EMI, and FOIR based on RBI guidelines."""
    result = await compute_eligibility(
        LoanType(loan_type), amount, tenure, monthly_income, credit_score, existing_emis
    )
    return (
        f"Eligible: {result.eligible}\n"
        f"Max Loan: {_fmt_inr(result.max_loan_amount)}\n"
        f"Recommended: {_fmt_inr(result.recommended_amount)}\n"
        f"Rate: {result.interest_rate}% p.a.\n"
        f"EMI: {_fmt_inr(result.emi)}/month\n"
        f"FOIR: {result.foir * 100:.1f}%\n"
        f"Reasons: {'; '.join(result.reasons)}"
    )


# ══════════════════════════════════════════════════════════════════════════════
# Specialist Agents — each built with agent_framework.Agent
# ══════════════════════════════════════════════════════════════════════════════


def _make_agent(name: str, instructions: str, tools: list) -> Optional[Agent]:
    """Create an Agent with FoundryChatClient if available, otherwise return None.

    Each agent gets its own FoundryChatClient instance (per Microsoft sample pattern).
    """
    if not _foundry_available:
        return None
    return Agent(
        client=FoundryChatClient(credential=_credential),
        name=name,
        instructions=instructions,
        tools=tools,
    )


# Create the specialist agents (None when no LLM key is configured)
kyc_agent = _make_agent(
    name="KYC_Verification_Agent",
    instructions=(
        "You are a KYC Verification Agent for an Indian bank. "
        "Use the tool_perform_kyc tool to verify the applicant's Aadhaar and PAN. "
        "Report verification results clearly."
    ),
    tools=[tool_perform_kyc],
)

credit_agent = _make_agent(
    name="Credit_Assessment_Agent",
    instructions=(
        "You are a Credit Assessment Agent. "
        "Use tool_fetch_credit_report to pull the applicant's CIBIL TransUnion score. "
        "Analyze the credit profile and report findings."
    ),
    tools=[tool_fetch_credit_report],
)

income_agent = _make_agent(
    name="Income_Verification_Agent",
    instructions=(
        "You are an Income Verification Agent. "
        "Use tool_verify_income to verify income through ITR and bank statements. "
        "Report the verification results."
    ),
    tools=[tool_verify_income],
)

collateral_agent = _make_agent(
    name="Collateral_Valuation_Agent",
    instructions=(
        "You are a Collateral Valuation Agent. "
        "Use tool_evaluate_collateral to assess collateral value and check CERSAI. "
        "Report the valuation results."
    ),
    tools=[tool_evaluate_collateral],
)

underwriting_agent = _make_agent(
    name="Underwriting_Agent",
    instructions=(
        "You are an Underwriting Agent for an Indian bank. "
        "Use tool_compute_eligibility to calculate loan eligibility per RBI guidelines. "
        "Provide a clear approve/reject decision with reasoning."
    ),
    tools=[tool_compute_eligibility],
)

sanction_agent = _make_agent(
    name="Document_Generation_Agent",
    instructions=(
        "You are a Document Generation Agent. "
        "Generate a formal sanction letter summarizing the approved loan terms. "
        "Include application number, loan type, sanctioned amount, rate, and tenure."
    ),
    tools=[],
)

orchestrator_agent = _make_agent(
    name="Orchestrator_Agent",
    instructions=(
        "You are the Loan Orchestrator Agent. You coordinate specialist agents "
        "to process loan applications end-to-end for Indian banks. "
        "Route each application through KYC, Credit, Income, Collateral (if secured), "
        "Underwriting, and Sanction stages."
    ),
    tools=[],
)


# ══════════════════════════════════════════════════════════════════════════════
# Pipeline stage handlers — each calls the corresponding agent's tool
# ══════════════════════════════════════════════════════════════════════════════

# ── Response Parsing from Concurrent Agents ──────────────────────────────────

def _extract_text_content(msg) -> str:
    """Extract text content from Message object (compatible with agent framework)."""
    text = getattr(msg, "text", None)
    if isinstance(text, str) and text:
        return text

    content = getattr(msg, "content", None)
    if isinstance(content, str) and content:
        return content

    contents = getattr(msg, "contents", None)
    if contents:
        extracted_parts: list[str] = []
        for item in contents:
            if isinstance(item, str):
                extracted_parts.append(item)
                continue

            item_text = getattr(item, "text", None)
            if isinstance(item_text, str) and item_text:
                extracted_parts.append(item_text)
                continue

            item_value = getattr(item, "value", None)
            if isinstance(item_value, str) and item_value:
                extracted_parts.append(item_value)

        if extracted_parts:
            return "\n".join(extracted_parts)

    return str(msg)


_KYC_NEGATIVE = re.compile(
    r"\b(not\s+verified|unverified|failed|failure|mismatch|rejected|"
    r"could\s+not\s+(?:be\s+)?verif\w*|unable\s+to\s+verif\w*)\b",
    re.IGNORECASE,
)
_KYC_POSITIVE = re.compile(
    r"\bverified\b|\bverification\s+(?:successful|passed|complete[d]?)\b",
    re.IGNORECASE,
)
_CREDIT_SCORE = re.compile(r"score[^0-9]{0,25}(\d{3})\b", re.IGNORECASE)
_ANNUAL_INCOME = re.compile(
    r"annual\s+income[^0-9]{0,30}?(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr)?\b",
    re.IGNORECASE,
)
_INCOME_MULTIPLIER = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
                      "crore": 1e7, "crores": 1e7, "cr": 1e7}


def _parse_kyc_response(text: str) -> str:
    """Parse KYC status from agent text: 'verified' or 'pending'.

    Any negative phrase wins over a positive one ("not verified", "unverified",
    "PAN verified but Aadhaar failed" all count as not verified).
    """
    if _KYC_NEGATIVE.search(text):
        return "pending"
    if _KYC_POSITIVE.search(text):
        return "verified"
    return "pending"


def _parse_credit_response(text: str) -> Optional[int]:
    """Parse a CIBIL score (300–900) from agent text. Returns None if not found."""
    for match in _CREDIT_SCORE.finditer(text):
        score = int(match.group(1))
        if 300 <= score <= 900:
            return score
    return None


def _parse_income_response(text: str) -> Optional[float]:
    """Parse annual income from agent text. Returns None if not found.

    Handles "Annual income: ₹15,00,000", "annual income of Rs. 1,500,000",
    "Annual Income: INR 15 lakh".
    """
    match = _ANNUAL_INCOME.search(text)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    unit = (match.group(2) or "").lower()
    value *= _INCOME_MULTIPLIER.get(unit, 1)
    return value if value > 0 else None


# ── Concurrent Orchestration ─────────────────────────────────────────────────

def _build_verification_workflow(app: LoanApplication) -> Optional[Agent]:
    """Build a concurrent workflow for KYC, Credit, and Income verification.

    Following the Microsoft Agent Framework pattern:
    1. Build concurrent workflow via ConcurrentBuilder
    2. Expose the workflow as an agent via workflow.as_agent()
    This returns an agent-compatible wrapper that can be run like any other agent.
    """
    if not all([kyc_agent, credit_agent, income_agent]):
        return None

    participants = [kyc_agent, credit_agent, income_agent]
    workflow = ConcurrentBuilder(participants=participants).build()

    # Newer Agent Framework releases expose workflows through as_agent().
    if hasattr(workflow, "as_agent"):
        workflow_agent = workflow.as_agent()
    else:
        workflow_agent = Agent(client=workflow)

    return workflow_agent


async def _run_concurrent_verification_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    """
    Run KYC, Credit Check, and Income Verification concurrently using agent framework.

    This stage replaces 3 sequential stages with parallel execution.
    All 3 agents receive context and execute simultaneously.
    Results aggregated before underwriting stage.
    """
    set_application_id(app.id)
    log_stage_transition(
        stage="verification",
        status="started",
        application_id=app.id,
    )

    # Emitted initial status
    yield SSEEvent(event="chat", data=_chat(
        AgentType.ORCHESTRATOR,
        "🔍 Running concurrent verification: KYC, Credit Check, and Income Verification…"
    ).model_dump())

    pan = app.applicant.pan if app.applicant and hasattr(app.applicant, "pan") else "ABCDE1234F"
    aadhaar = app.applicant.aadhaar if app.applicant and hasattr(app.applicant, "aadhaar") else "123456781234"

    applicant_annual_income = getattr(app.applicant, "annual_income", 0) or 0
    applicant_emp_type = getattr(app.applicant, "employment_type", "salaried") or "salaried"
    if hasattr(applicant_emp_type, "value"):
        applicant_emp_type = applicant_emp_type.value
    applicant_monthly_income = applicant_annual_income / 12 if applicant_annual_income > 0 else 60000.0

    verification_prompt = f"""Verify applicant:
- Name: {app.applicant.full_name if app.applicant else 'Unknown'}
- Aadhaar: {aadhaar}
- PAN: {pan}
- Loan: {app.loan_type.value} - Rs{app.requested_amount:,.0f}
- Employment Type: {applicant_emp_type}
- Monthly Income: Rs{applicant_monthly_income:,.0f}
- Annual Income: Rs{applicant_annual_income:,.0f}

Execute your verification task and report results clearly."""

    # Try concurrent execution if LLM available
    if not _foundry_available:
        logger.info("No LLM configured, falling back to sequential direct tool execution")
        async for event in _run_kyc_stage(app):
            yield event
        async for event in _run_credit_stage(app):
            yield event
        async for event in _run_income_stage(app):
            yield event
        return

    # Execute concurrent workflow
    start = time.time()
    try:
        workflow = _build_verification_workflow(app)
        if workflow is None:
            raise RuntimeError("Could not build verification workflow")

        # Emit a heartbeat so the SSE connection stays alive during long LLM calls
        yield SSEEvent(event="chat", data=_chat(
            AgentType.ORCHESTRATOR,
            "⏳ Agents are processing — this may take a moment when using LLM reasoning…"
        ).model_dump())

        # Run concurrent agents with OTel tracing
        with trace_span(
            "concurrent_verification",
            application_id=app.id,
            agent_count=3,
            loan_type=app.loan_type.value,
        ):
            result = await workflow.run(verification_prompt)

        # Extract outputs (messages from all agents)
        outputs = []
        if hasattr(result, 'messages'):
            outputs = result.messages
        elif hasattr(result, 'get_outputs'):
            outputs = result.get_outputs()
        elif isinstance(result, list):
            outputs = result

        duration_ms = (time.time() - start) * 1000

        # Parse and aggregate results
        kyc_verified = False
        credit_score = 700
        annual_income = applicant_annual_income if applicant_annual_income > 0 else 600000

        for msg in outputs:
            role = getattr(msg, 'role', None)
            author = getattr(msg, 'author_name', None) or getattr(msg, 'name', None) or ""
            content = _extract_text_content(msg)

            # ConcurrentBuilder includes the original user prompt in the aggregated conversation.
            if role == "user":
                continue

            if not author:
                logger.warning(f"Skipping concurrent verification message without author: {content[:80]}...")
                continue

            logger.info(f"Agent {author}: {content[:80]}...")
            author_lower = author.lower()

            if "kyc" in author_lower:
                kyc_verified = _parse_kyc_response(content) == "verified"
                app.kyc = KYCResult(
                    kyc_status='verified' if kyc_verified else 'failed',
                    aadhaar=AadhaarInfo(number=aadhaar, name=app.applicant.full_name, dob=app.applicant.date_of_birth, address=app.applicant.address, verified=kyc_verified),
                    pan=PANInfo(number=pan, name=app.applicant.full_name, verified=kyc_verified),
                    ckyc_number=f"CKYC{uuid.uuid4().hex[:8].upper()}" if kyc_verified else None,
                    verified_at=_now() if kyc_verified else None,
                )
                yield SSEEvent(event="chat", data=_chat(AgentType.KYC, f"✅ KYC: {content}").model_dump())

            elif "credit" in author_lower:
                parsed_score = _parse_credit_response(content)
                if parsed_score is None:
                    logger.warning(
                        "parse_fallback: could not read credit score from credit agent; using default 700"
                    )
                    parsed_score = 700
                credit_score = parsed_score
                score_cat = 'excellent' if credit_score >= 800 else 'good' if credit_score >= 700 else 'fair' if credit_score >= 600 else 'poor'
                app.credit_report = CreditBureauReport(
                    bureau='CIBIL',
                    score=credit_score,
                    score_category=score_cat,
                    active_loans=1,
                    overdue_accounts=0,
                    total_outstanding=0,
                    enquiries_last_6_months=1,
                    oldest_account_age=36,
                    report_date=_now(),
                )
                yield SSEEvent(event="chat", data=_chat(AgentType.CREDIT, f"📊 Credit: {content}").model_dump())

            elif "income" in author_lower:
                parsed_income = _parse_income_response(content)
                if parsed_income is None:
                    logger.warning(
                        "parse_fallback: could not read annual income from income agent; "
                        "using applicant-declared income %s", annual_income
                    )
                else:
                    annual_income = parsed_income
                emp_type_val = getattr(app.applicant, "employment_type", "salaried") or "salaried"
                if hasattr(emp_type_val, "value"):
                    emp_type_val = emp_type_val.value
                app.income_verification = IncomeVerification(
                    employment=EmploymentInfo(
                        type=emp_type_val,
                        employer='Employer (from LLM)',
                        monthly_income=annual_income / 12,
                        years_of_experience=0,
                        industry_type='unknown',
                    ),
                    annual_income=annual_income,
                    itr_filed=True,
                    itr_years=3,
                    bank_statement_months=6,
                    average_monthly_balance=annual_income / 12 * 2,
                    verification_status='verified',
                )
                yield SSEEvent(event="chat", data=_chat(AgentType.UNDERWRITING, f"💰 Income: {content}").model_dump())

        log_tool_call(tool_name="concurrent_verification", params={"agents": 3}, duration_ms=duration_ms, status="success")

        # Update stage based on loan type
        if app.loan_type in (LoanType.HOME, LoanType.VEHICLE, LoanType.GOLD):
            app.current_stage = LoanStage.COLLATERAL_VALUATION
        else:
            app.current_stage = LoanStage.UNDERWRITING
            app.status = ApplicationStatus.UNDERWRITING

        yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})

        log_stage_transition(
            stage="verification",
            status="completed",
            application_id=app.id,
            duration_ms=duration_ms,
        )

    except Exception as e:
        duration_ms = (time.time() - start) * 1000
        log_error(
            error_type="concurrent_verification",
            message=str(e),
            exception=e,
            context={"application_id": app.id},
        )
        logger.error(f"Concurrent verification failed, falling back: {e}")

        # Fallback to sequential
        try:
            async for event in _run_kyc_stage(app):
                yield event
            async for event in _run_credit_stage(app):
                yield event
            async for event in _run_income_stage(app):
                yield event
        except Exception as fallback_error:
            log_error("fallback_verification", str(fallback_error), fallback_error, {})
            raise


async def _run_kyc_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    act = _activity(AgentType.KYC, "KYC Verification", "Verifying Aadhaar & PAN via eKYC gateway\u2026")
    yield SSEEvent(event="activity", data=act.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.KYC,
        "I am now verifying your identity documents through the government eKYC gateway. This usually takes a few seconds\u2026"
    ).model_dump())

    set_application_id(app.id)
    log_stage_transition(
        stage="kyc_verification",
        status="started",
        application_id=app.id,
    )

    try:
        start = time.time()
        kyc = await perform_kyc("123456781234", "ABCDE1234F")
        duration_ms = (time.time() - start) * 1000
        log_tool_call(
            tool_name="perform_kyc",
            params={"aadhaar_number": "123456781234", "pan_number": "ABCDE1234F"},
            duration_ms=duration_ms,
            status="success",
        )
        app.kyc = kyc
    except Exception as e:
        duration_ms = (time.time() - start) * 1000
        log_tool_call(
            tool_name="perform_kyc",
            params={"aadhaar_number": "123456781234", "pan_number": "ABCDE1234F"},
            duration_ms=duration_ms,
            status="error",
            error=str(e),
        )
        log_error(
            error_type="kyc_verification",
            message="KYC verification failed",
            exception=e,
            context={"application_id": app.id},
        )
        raise

    done = act.model_copy(update={
        "status": ActivityStatus.COMPLETED,
        "detail": f"KYC {kyc.kyc_status}. CKYC: {kyc.ckyc_number or 'N/A'}",
        "duration_ms": 1800,
    })
    yield SSEEvent(event="activity", data=done.model_dump())

    if kyc.kyc_status == "verified":
        yield SSEEvent(event="chat", data=_chat(
            AgentType.KYC,
            f"\u2705 Your identity has been verified successfully.\n"
            f"\u2022 Aadhaar: {kyc.aadhaar.number}\n"
            f"\u2022 PAN: {kyc.pan.number}\n"
            f"\u2022 CKYC Number: {kyc.ckyc_number}\n\n"
            f"Moving on to credit assessment."
        ).model_dump())
        app.current_stage = LoanStage.CREDIT_CHECK
        app.status = ApplicationStatus.CREDIT_CHECK_PENDING
        log_stage_transition(
            stage="kyc_verification",
            status="completed",
            application_id=app.id,
            details="KYC verified successfully",
        )
        yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})
    else:
        yield SSEEvent(event="chat", data=_chat(
            AgentType.KYC, "\u274c KYC verification failed. Please ensure your Aadhaar and PAN details are correct."
        ).model_dump())


async def _run_credit_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    act = _activity(AgentType.CREDIT, "Credit Bureau Pull", "Fetching CIBIL TransUnion report\u2026")
    yield SSEEvent(event="activity", data=act.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.CREDIT, "Pulling your credit report from CIBIL TransUnion. Please wait\u2026"
    ).model_dump())

    pan = app.applicant.pan if app.applicant and hasattr(app.applicant, "pan") else "ABCDE1234F"
    start = time.time()
    report = await fetch_credit_report(pan)
    duration_ms = (time.time() - start) * 1000
    log_tool_call(
        tool_name="fetch_credit_report",
        params={"pan_number": pan},
        duration_ms=duration_ms,
        status="success",
    )
    app.credit_report = report

    done = act.model_copy(update={
        "status": ActivityStatus.COMPLETED,
        "detail": f"CIBIL Score: {report.score} ({report.score_category})",
        "duration_ms": 1500,
    })
    yield SSEEvent(event="activity", data=done.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.CREDIT,
        f"\U0001f4ca Credit Report Summary:\n"
        f"\u2022 CIBIL Score: **{report.score}** ({report.score_category})\n"
        f"\u2022 Active Loans: {report.active_loans}\n"
        f"\u2022 Overdue Accounts: {report.overdue_accounts}\n"
        f"\u2022 Total Outstanding: {_fmt_inr(report.total_outstanding)}\n\n"
        f"Proceeding to income verification."
    ).model_dump())

    app.current_stage = LoanStage.INCOME_VERIFICATION
    app.status = ApplicationStatus.IN_REVIEW
    yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})


async def _run_income_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    act = _activity(AgentType.UNDERWRITING, "Income Verification", "Verifying income via ITR & bank statements\u2026")
    yield SSEEvent(event="activity", data=act.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.UNDERWRITING, "Verifying your income details through ITR records and bank statement analysis\u2026"
    ).model_dump())

    employment_type = getattr(app.applicant, "employment_type", "salaried") or "salaried"
    # Convert enum to string if needed
    if hasattr(employment_type, "value"):
        employment_type = employment_type.value
    annual_income = getattr(app.applicant, "annual_income", 0) or 0
    monthly_income = annual_income / 12 if annual_income > 0 else 60000.0
    employment = EmploymentInfo(
        type=employment_type,
        employer=None,
        designation=None,
        monthly_income=monthly_income,
        years_of_experience=0,
        industry_type="unknown",
    )
    start = time.time()
    income = await verify_income(employment)
    duration_ms = (time.time() - start) * 1000
    log_tool_call(
        tool_name="verify_income",
        params={"employment_type": employment_type, "monthly_income": monthly_income},
        duration_ms=duration_ms,
        status="success",
    )
    app.income_verification = income

    done = act.model_copy(update={
        "status": ActivityStatus.COMPLETED,
        "detail": f"Annual Income: {_fmt_inr(income.annual_income)}",
        "duration_ms": 1300,
    })
    yield SSEEvent(event="activity", data=done.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.UNDERWRITING,
        f"\U0001f4b0 Income Verification Complete:\n"
        f"\u2022 Employment: {income.employment.type} at {income.employment.employer}\n"
        f"\u2022 Monthly Income: {_fmt_inr(income.employment.monthly_income)}\n"
        f"\u2022 ITR Filed: {income.itr_years} years\n"
        f"\u2022 Avg Monthly Balance: {_fmt_inr(income.average_monthly_balance)}"
    ).model_dump())

    if app.loan_type in (LoanType.HOME, LoanType.VEHICLE, LoanType.GOLD):
        app.current_stage = LoanStage.COLLATERAL_VALUATION
    else:
        app.current_stage = LoanStage.UNDERWRITING
        app.status = ApplicationStatus.UNDERWRITING
    yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})


async def _run_collateral_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    act = _activity(AgentType.UNDERWRITING, "Collateral Valuation", "Evaluating collateral & CERSAI check\u2026")
    yield SSEEvent(event="activity", data=act.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.UNDERWRITING, "Evaluating your collateral and checking CERSAI registry for encumbrances\u2026"
    ).model_dump())

    start = time.time()
    collateral = await evaluate_collateral(app.loan_type, app.requested_amount * 1.2)
    duration_ms = (time.time() - start) * 1000
    log_tool_call(
        tool_name="evaluate_collateral",
        params={"loan_type": str(app.loan_type), "declared_value": app.requested_amount * 1.2},
        duration_ms=duration_ms,
        status="success",
    )
    app.collateral = collateral

    done = act.model_copy(update={
        "status": ActivityStatus.COMPLETED,
        "detail": f"Value: {_fmt_inr(collateral.estimated_value)} | LTV: {collateral.ltv_ratio * 100:.0f}%",
        "duration_ms": 1800,
    })
    yield SSEEvent(event="activity", data=done.model_dump())

    cersai_line = "\u2022 CERSAI: No existing charge found \u2705" if collateral.cersai_check else ""
    yield SSEEvent(event="chat", data=_chat(
        AgentType.UNDERWRITING,
        f"\U0001f3e0 Collateral Assessment:\n"
        f"\u2022 Type: {collateral.type}\n"
        f"\u2022 Description: {collateral.description}\n"
        f"\u2022 Market Value: {_fmt_inr(collateral.estimated_value)}\n"
        f"\u2022 LTV Ratio: {collateral.ltv_ratio * 100:.0f}%\n"
        f"{cersai_line}"
    ).model_dump())

    app.current_stage = LoanStage.UNDERWRITING
    app.status = ApplicationStatus.UNDERWRITING
    yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})


async def _run_underwriting_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    act = _activity(AgentType.UNDERWRITING, "Underwriting Decision", "Running risk model & eligibility engine\u2026")
    yield SSEEvent(event="activity", data=act.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.UNDERWRITING, "Running our AI-powered risk assessment model. Calculating your eligibility\u2026"
    ).model_dump())

    monthly_income = app.income_verification.employment.monthly_income if app.income_verification else 60000
    credit_score = app.credit_report.score if app.credit_report else 700
    existing_emis = (app.credit_report.total_outstanding if app.credit_report else 0) * 0.03
    emp_type = getattr(app.applicant, "employment_type", "salaried") or "salaried"
    if hasattr(emp_type, "value"):
        emp_type = emp_type.value

    start = time.time()
    eligibility = await compute_eligibility(
        app.loan_type, app.requested_amount, app.requested_tenure_months,
        monthly_income, credit_score, existing_emis,
        employment_type=emp_type,
    )
    duration_ms = (time.time() - start) * 1000
    log_tool_call(
        tool_name="compute_eligibility",
        params={
            "loan_type": str(app.loan_type),
            "amount": app.requested_amount,
            "tenure_months": app.requested_tenure_months,
            "monthly_income": monthly_income,
            "credit_score": credit_score,
        },
        duration_ms=duration_ms,
        status="success",
    )
    app.eligibility = eligibility

    risk_score = max(0, min(100, 100 - (credit_score - 300) / 6))
    if risk_score < 25:
        risk_cat = "low"
    elif risk_score < 50:
        risk_cat = "medium"
    elif risk_score < 75:
        risk_cat = "high"
    else:
        risk_cat = "very_high"

    app.underwriting = UnderwritingDecision(
        decision="approve" if eligibility.eligible else "reject",
        risk_category=RiskCategory(risk_cat),
        risk_score=round(risk_score),
        conditions=(
            ["Standard terms apply", "Property insurance required for home loan"]
            if eligibility.eligible
            else ["Does not meet minimum eligibility"]
        ),
        approved_amount=eligibility.recommended_amount if eligibility.eligible else None,
        approved_rate=eligibility.interest_rate if eligibility.eligible else None,
        approved_tenure=eligibility.max_tenure_months if eligibility.eligible else None,
        remarks="; ".join(eligibility.reasons),
        decided_at=_now(),
    )

    decision_label = "APPROVE" if eligibility.eligible else "REJECT"
    done = act.model_copy(update={
        "status": ActivityStatus.COMPLETED,
        "detail": f"Decision: {decision_label} | Risk: {round(risk_score)}",
        "duration_ms": 2000,
    })
    yield SSEEvent(event="activity", data=done.model_dump())

    if eligibility.eligible:
        # ── Approval gate: check if officer review is required ──
        config = await get_approval_config()
        needs_approval = False
        approval_reasons = []
        if config.require_approval_high_risk and risk_cat in ("high", "very_high"):
            needs_approval = True
            approval_reasons.append(f"Risk category: {risk_cat}")
        if config.amount_threshold_enabled and app.requested_amount > config.amount_threshold:
            needs_approval = True
            approval_reasons.append(f"Amount {_fmt_inr(app.requested_amount)} exceeds threshold {_fmt_inr(config.amount_threshold)}")

        if needs_approval:
            yield SSEEvent(event="chat", data=_chat(
                AgentType.UNDERWRITING,
                f"\u2705 **Loan Eligible — Pending Officer Approval**\n\n"
                f"\u2022 Requested Amount: {_fmt_inr(app.requested_amount)}\n"
                f"\u2022 Eligible Amount: {_fmt_inr(eligibility.recommended_amount)}\n"
                f"\u2022 Interest Rate: {eligibility.interest_rate}% p.a.\n"
                f"\u2022 EMI: {_fmt_inr(eligibility.emi)}/month\n"
                f"\u2022 Risk: {risk_cat} ({round(risk_score)}/100)\n\n"
                f"**Approval required:** {'; '.join(approval_reasons)}\n"
                f"Awaiting bank officer review before sanction can proceed."
            ).model_dump())
            app.current_stage = LoanStage.SANCTION
            app.status = ApplicationStatus.PENDING_APPROVAL
        else:
            yield SSEEvent(event="chat", data=_chat(
                AgentType.UNDERWRITING,
                f"\U0001f389 **Loan Approved!**\n\n"
                f"\u2022 Approved Amount: {_fmt_inr(eligibility.recommended_amount)}\n"
                f"\u2022 Interest Rate: {eligibility.interest_rate}% p.a.\n"
                f"\u2022 Tenure: {eligibility.max_tenure_months} months\n"
                f"\u2022 EMI: {_fmt_inr(eligibility.emi)}/month\n"
                f"\u2022 FOIR: {eligibility.foir * 100:.1f}%\n\n"
                + "\n".join(eligibility.reasons)
            ).model_dump())
            app.current_stage = LoanStage.SANCTION
            app.status = ApplicationStatus.APPROVED
    else:
        yield SSEEvent(event="chat", data=_chat(
            AgentType.UNDERWRITING,
            "\u274c **Application Not Approved**\n\nReasons:\n"
            + "\n".join(f"\u2022 {r}" for r in eligibility.reasons)
            + "\n\nPlease review and consider adjusting your loan amount or improving eligibility factors."
        ).model_dump())
        app.status = ApplicationStatus.REJECTED

    yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})


async def _run_sanction_stage(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    act = _activity(AgentType.DOCUMENT_GEN, "Sanction Letter Generation", "Generating sanction letter & offer document\u2026")
    yield SSEEvent(event="activity", data=act.model_dump())
    yield SSEEvent(event="chat", data=_chat(
        AgentType.DOCUMENT_GEN, "Generating your official sanction letter and loan offer document\u2026"
    ).model_dump())

    await asyncio.sleep(1.5)

    done = act.model_copy(update={
        "status": ActivityStatus.COMPLETED, "detail": "Sanction letter generated", "duration_ms": 1500,
    })
    yield SSEEvent(event="activity", data=done.model_dump())

    approved_amt = app.underwriting.approved_amount if app.underwriting else 0
    approved_rate = app.underwriting.approved_rate if app.underwriting else 0
    approved_tenure = app.underwriting.approved_tenure if app.underwriting else 0

    yield SSEEvent(event="chat", data=_chat(
        AgentType.DOCUMENT_GEN,
        f"\U0001f4c4 **Sanction Letter Generated**\n\n"
        f"Application: {app.application_number}\n"
        f"Loan Type: {app.loan_type.value.upper()}\n"
        f"Sanctioned Amount: {_fmt_inr(approved_amt or 0)}\n"
        f"Rate: {approved_rate}% p.a.\n"
        f"Tenure: {approved_tenure} months\n\n"
        f"Please review and accept the terms to proceed with disbursement."
    ).model_dump())

    app.current_stage = LoanStage.DISBURSEMENT
    app.status = ApplicationStatus.SANCTIONED
    yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})


# ── Stage -> handler mapping ─────────────────────────────────────────────────

_STAGE_HANDLERS = {
    LoanStage.KYC_VERIFICATION: _run_concurrent_verification_stage,
    # LoanStage.CREDIT_CHECK: _run_credit_stage,  # Now handled concurrently in KYC stage
    # LoanStage.INCOME_VERIFICATION: _run_income_stage,  # Now handled concurrently in KYC stage
    LoanStage.COLLATERAL_VALUATION: _run_collateral_stage,
    LoanStage.UNDERWRITING: _run_underwriting_stage,
    LoanStage.SANCTION: _run_sanction_stage,
}

_STAGE_ORDER: list[LoanStage] = [
    LoanStage.KYC_VERIFICATION,
    LoanStage.CREDIT_CHECK,
    LoanStage.INCOME_VERIFICATION,
    LoanStage.COLLATERAL_VALUATION,
    LoanStage.UNDERWRITING,
    LoanStage.SANCTION,
    LoanStage.DISBURSEMENT,
]


# ══════════════════════════════════════════════════════════════════════════════
# Pipeline Orchestrator
# ══════════════════════════════════════════════════════════════════════════════


async def run_loan_pipeline(app: LoanApplication) -> AsyncGenerator[SSEEvent, None]:
    """
    Run the full loan origination pipeline, streaming SSE events.

    Uses agent_framework.Agent instances for each stage.
    With an LLM key configured, agents use AI reasoning via Agent.run().
    Without a key, the pipeline calls banking service tools directly,
    keeping the prototype fully functional.
    """
    # Orchestrator kick-off
    set_application_id(app.id)
    logger.info(f"Pipeline started for {app.application_number} (app_id={app.id})")

    kickoff_act = _activity(
        AgentType.ORCHESTRATOR,
        "Pipeline Started",
        f"Processing {app.application_number} \u2014 starting from {app.current_stage.value}",
        ActivityStatus.COMPLETED,
    )
    app.agent_activities.append(kickoff_act)
    yield SSEEvent(event="activity", data=kickoff_act.model_dump())

    kickoff_msg = _chat(
        AgentType.ORCHESTRATOR,
        f"\U0001f916 I'm the Loan Orchestrator Agent (Microsoft Agent Framework). "
        f"I'll coordinate all specialist agents to process your {app.loan_type.value} "
        f"loan application ({app.application_number}). Let's get started!"
    )
    app.chat_history.append(kickoff_msg)
    yield SSEEvent(event="chat", data=kickoff_msg.model_dump())

    # Emit initial stage_change so the frontend knows the current state on resumption
    yield SSEEvent(event="stage_change", data={"stage": app.current_stage.value, "status": app.status.value})

    start_idx = _STAGE_ORDER.index(app.current_stage) if app.current_stage in _STAGE_ORDER else 0

    for i in range(start_idx, len(_STAGE_ORDER)):
        stage = _STAGE_ORDER[i]
        app.current_stage = stage

        # Skip credit and income verification stages (handled concurrently in KYC stage)
        if stage in (LoanStage.CREDIT_CHECK, LoanStage.INCOME_VERIFICATION):
            continue

        handler = _STAGE_HANDLERS.get(stage)
        if handler is None:
            if stage == LoanStage.DISBURSEMENT:
                app.status = ApplicationStatus.DISBURSED
                yield SSEEvent(event="stage_change", data={"stage": stage.value, "status": app.status.value})
                msg = _chat(
                    AgentType.ORCHESTRATOR,
                    "\U0001f389 Congratulations! Your loan has been sanctioned and is ready for disbursement. "
                    "The amount will be credited to your account shortly."
                )
                app.chat_history.append(msg)
                yield SSEEvent(event="chat", data=msg.model_dump())
            break

        async for event in handler(app):
            # Persist activity and chat events on the app object so they
            # are saved to SQLite when the pipeline completes.
            if event.event == "activity":
                app.agent_activities.append(AgentActivity(**event.data))
            elif event.event == "chat":
                app.chat_history.append(ChatMessage(**event.data))
            yield event

        if app.status == ApplicationStatus.REJECTED:
            break

        if app.status == ApplicationStatus.PENDING_APPROVAL:
            break

    app.updated_at = _now()
    yield SSEEvent(event="complete", data=app.model_dump())
