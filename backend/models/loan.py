"""
Pydantic models for the Loan Origination system.
Maps to Indian banking domain concepts.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


# ── Enums ────────────────────────────────────────────────────────────────────

class LoanType(str, enum.Enum):
    HOME = "home"
    PERSONAL = "personal"
    BUSINESS = "business"
    VEHICLE = "vehicle"
    EDUCATION = "education"
    GOLD = "gold"


class LoanStage(str, enum.Enum):
    LEAD_CAPTURE = "lead_capture"
    KYC_VERIFICATION = "kyc_verification"
    CREDIT_CHECK = "credit_check"
    INCOME_VERIFICATION = "income_verification"
    COLLATERAL_VALUATION = "collateral_valuation"
    UNDERWRITING = "underwriting"
    SANCTION = "sanction"
    DISBURSEMENT = "disbursement"


class ApplicationStatus(str, enum.Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    IN_REVIEW = "in_review"
    KYC_PENDING = "kyc_pending"
    CREDIT_CHECK_PENDING = "credit_check_pending"
    UNDERWRITING = "underwriting"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SANCTIONED = "sanctioned"
    REJECTED = "rejected"
    DISBURSED = "disbursed"


class RiskCategory(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    VERY_HIGH = "very_high"


class AgentType(str, enum.Enum):
    ORCHESTRATOR = "orchestrator"
    INTAKE = "intake"
    KYC = "kyc"
    CREDIT = "credit"
    UNDERWRITING = "underwriting"
    DOCUMENT_GEN = "document_gen"


class ActivityStatus(str, enum.Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    WAITING = "waiting"


# ── Identity & KYC ──────────────────────────────────────────────────────────

class AadhaarInfo(BaseModel):
    number: str  # masked XXXX-XXXX-1234
    name: str
    dob: str
    address: str
    verified: bool


class PANInfo(BaseModel):
    number: str
    name: str
    verified: bool


class KYCResult(BaseModel):
    aadhaar: AadhaarInfo
    pan: PANInfo
    ckyc_number: Optional[str] = None
    kyc_status: str  # pending | verified | failed
    verified_at: Optional[str] = None


# ── Credit Bureau ────────────────────────────────────────────────────────────

class CreditBureauReport(BaseModel):
    bureau: str  # CIBIL | Experian | CRIF
    score: int
    score_category: str  # excellent | good | fair | poor
    active_loans: int
    overdue_accounts: int
    total_outstanding: float
    enquiries_last_6_months: int
    oldest_account_age: int  # months
    report_date: str


# ── Income ───────────────────────────────────────────────────────────────────

class EmploymentInfo(BaseModel):
    type: str  # salaried | self_employed | business
    employer: Optional[str] = None
    designation: Optional[str] = None
    monthly_income: float
    years_of_experience: float
    industry_type: str


class IncomeVerification(BaseModel):
    employment: EmploymentInfo
    annual_income: float
    itr_filed: bool
    itr_years: int
    bank_statement_months: int
    average_monthly_balance: float
    verification_status: str  # pending | verified | discrepancy


# ── Collateral ───────────────────────────────────────────────────────────────

class CollateralInfo(BaseModel):
    type: str  # property | vehicle | gold | fixed_deposit | none
    description: str
    estimated_value: float
    ltv_ratio: float
    cersai_check: Optional[bool] = None
    valuation_date: Optional[str] = None


# ── Eligibility ──────────────────────────────────────────────────────────────

class EligibilityResult(BaseModel):
    eligible: bool
    max_loan_amount: float
    recommended_amount: float
    interest_rate: float
    max_tenure_months: int
    emi: float
    foir: float
    reasons: list[str]


# ── Underwriting ─────────────────────────────────────────────────────────────

class UnderwritingDecision(BaseModel):
    decision: str  # approve | reject | refer
    risk_category: RiskCategory
    risk_score: float
    conditions: list[str]
    approved_amount: Optional[float] = None
    approved_rate: Optional[float] = None
    approved_tenure: Optional[int] = None
    remarks: str
    decided_at: str


# ── Agent Activity ───────────────────────────────────────────────────────────

class AgentActivity(BaseModel):
    id: str
    agent_type: AgentType
    agent_name: str
    action: str
    detail: str
    status: ActivityStatus
    timestamp: str
    duration_ms: Optional[int] = None


# ── Chat ─────────────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    id: str
    role: str  # customer | agent | system
    agent_type: Optional[AgentType] = None
    content: str
    timestamp: str
    metadata: Optional[dict] = None


# ── Applicant ────────────────────────────────────────────────────────────────

class EmploymentType(str, enum.Enum):
    SALARIED = "salaried"
    BUSINESS = "business"


class ApplicantInfo(BaseModel):
    full_name: str
    email: str
    phone: str
    date_of_birth: str = ""
    gender: str = "male"
    address: str = ""
    city: str = ""
    state: str = ""
    pincode: str = ""
    employment_type: EmploymentType = EmploymentType.SALARIED
    annual_income: float = 0  # INR per year


# ── Loan Application ────────────────────────────────────────────────────────

class LoanApplication(BaseModel):
    id: str = ""
    application_number: str = ""
    loan_type: LoanType
    requested_amount: float
    requested_tenure_months: int
    purpose: str = ""

    applicant: ApplicantInfo

    current_stage: LoanStage = LoanStage.LEAD_CAPTURE
    status: ApplicationStatus = ApplicationStatus.DRAFT

    kyc: Optional[KYCResult] = None
    credit_report: Optional[CreditBureauReport] = None
    income_verification: Optional[IncomeVerification] = None
    collateral: Optional[CollateralInfo] = None
    eligibility: Optional[EligibilityResult] = None
    underwriting: Optional[UnderwritingDecision] = None

    agent_activities: list[AgentActivity] = Field(default_factory=list)
    chat_history: list[ChatMessage] = Field(default_factory=list)

    created_at: str = ""
    updated_at: str = ""


# ── Approval Config ─────────────────────────────────────────────────────────

class ApprovalConfig(BaseModel):
    """Configurable flags for human-in-the-loop approval gate."""
    require_approval_high_risk: bool = False
    amount_threshold_enabled: bool = False
    amount_threshold: float = 1_000_000  # ₹10 lakh default


# ── API Request / Response ───────────────────────────────────────────────────

class SubmitApplicationRequest(BaseModel):
    loan_type: LoanType
    requested_amount: float
    requested_tenure_months: int
    purpose: str = ""
    applicant: ApplicantInfo


class OfficerOverrideRequest(BaseModel):
    new_status: ApplicationStatus
    remarks: str = ""


class SSEEvent(BaseModel):
    """Envelope for Server-Sent Events."""
    event: str  # activity | chat | stage_change | complete | error
    data: dict


class ExtractedDocumentData(BaseModel):
    """Structured data extracted from Aadhaar and Form 16 PDFs by the Document Extraction Agent."""
    full_name: str = ""
    date_of_birth: str = ""
    gender: str = ""
    address: str = ""
    city: str = ""
    state: str = ""
    pincode: str = ""
    aadhaar_number: str = ""
    pan_number: str = ""
    employer: str = ""
    annual_income: float = 0
    employment_type: str = "salaried"
