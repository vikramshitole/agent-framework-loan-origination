"""
Mock Indian Banking Services.
Simulates CIBIL, Aadhaar eKYC, PAN verification, CERSAI,
income verification, and eligibility/EMI calculations.
"""

from __future__ import annotations

import asyncio
import math
import random
import re
from datetime import datetime

from models.loan import (
    AadhaarInfo,
    CollateralInfo,
    CreditBureauReport,
    EligibilityResult,
    EmploymentInfo,
    IncomeVerification,
    KYCResult,
    LoanType,
    PANInfo,
)


# ── Helpers ──────────────────────────────────────────────────────────────────

async def _delay(lo: float = 0.8, hi: float = 1.5) -> None:
    await asyncio.sleep(random.uniform(lo, hi))


def _rand(lo: int, hi: int) -> int:
    return random.randint(lo, hi)


# ── Aadhaar eKYC (mock UIDAI) ───────────────────────────────────────────────

async def verify_aadhaar(aadhaar_number: str) -> AadhaarInfo:
    await _delay(0.8, 1.5)
    last4 = aadhaar_number[-4:]
    return AadhaarInfo(
        number=f"XXXX-XXXX-{last4}",
        name="Demo Applicant",
        dob="1990-05-15",
        address="123, MG Road, Pune, Maharashtra 411001",
        verified=True,
    )


# ── PAN Verification (mock NSDL) ────────────────────────────────────────────

async def verify_pan(pan_number: str) -> PANInfo:
    await _delay(0.6, 1.2)
    upper = pan_number.upper()
    return PANInfo(
        number=upper,
        name="Demo Applicant",
        verified=bool(re.match(r"^[A-Z]{5}[0-9]{4}[A-Z]$", upper)),
    )


# ── Full KYC ────────────────────────────────────────────────────────────────

async def perform_kyc(aadhaar_number: str, pan_number: str) -> KYCResult:
    aadhaar, pan = await asyncio.gather(
        verify_aadhaar(aadhaar_number),
        verify_pan(pan_number),
    )
    all_verified = aadhaar.verified and pan.verified
    return KYCResult(
        aadhaar=aadhaar,
        pan=pan,
        ckyc_number=f"CKYC{_rand(1_000_000, 9_999_999)}" if all_verified else None,
        kyc_status="verified" if all_verified else "failed",
        verified_at=datetime.utcnow().isoformat() if all_verified else None,
    )


# ── Credit Bureau (mock CIBIL / Experian) ───────────────────────────────────

async def fetch_credit_report(pan_number: str) -> CreditBureauReport:
    await _delay(1.0, 2.0)
    score = _rand(580, 870)
    if score >= 800:
        cat = "excellent"
    elif score >= 700:
        cat = "good"
    elif score >= 600:
        cat = "fair"
    else:
        cat = "poor"

    return CreditBureauReport(
        bureau="CIBIL",
        score=score,
        score_category=cat,
        active_loans=_rand(0, 4),
        overdue_accounts=_rand(1, 3) if score < 650 else 0,
        total_outstanding=float(_rand(50_000, 2_000_000)),
        enquiries_last_6_months=_rand(0, 5),
        oldest_account_age=_rand(12, 180),
        report_date=datetime.utcnow().isoformat(),
    )


# ── Income Verification ─────────────────────────────────────────────────────

async def verify_income(employment: EmploymentInfo) -> IncomeVerification:
    await _delay(0.8, 1.5)

    is_business = employment.type in ("business", "self_employed")
    balance_factor = 0.3 + random.random() * 0.4

    # Business applicants: more income variability, fewer consistent ITR years
    if is_business:
        itr_years = _rand(1, 3)
        # Business income can fluctuate — use 80% of declared for conservative estimate
        effective_monthly = employment.monthly_income * (0.7 + random.random() * 0.2)
    else:
        itr_years = _rand(3, 5)
        effective_monthly = employment.monthly_income

    return IncomeVerification(
        employment=employment,
        annual_income=effective_monthly * 12,
        itr_filed=True,
        itr_years=itr_years,
        bank_statement_months=6,
        average_monthly_balance=round(effective_monthly * balance_factor),
        verification_status="verified",
    )


# ── Collateral Valuation ────────────────────────────────────────────────────

async def evaluate_collateral(
    loan_type: LoanType, declared_value: float
) -> CollateralInfo:
    await _delay(1.0, 2.0)
    type_map = {
        LoanType.HOME: "property",
        LoanType.VEHICLE: "vehicle",
        LoanType.GOLD: "gold",
    }
    coll_type = type_map.get(loan_type, "none")
    market_value = declared_value * (0.85 + random.random() * 0.2) if coll_type != "none" else 0

    ltv_map = {"property": 0.80, "vehicle": 0.85, "gold": 0.75, "fixed_deposit": 0.90, "none": 0.0}

    desc_map = {
        "property": "2 BHK Flat, Pune",
        "vehicle": "Maruti Suzuki Swift 2025",
        "gold": "22K Gold Jewellery",
    }

    return CollateralInfo(
        type=coll_type,
        description=desc_map.get(coll_type, "N/A"),
        estimated_value=round(market_value),
        ltv_ratio=ltv_map.get(coll_type, 0),
        cersai_check=True if coll_type == "property" else None,
        valuation_date=datetime.utcnow().isoformat(),
    )


# ── Eligibility & EMI ───────────────────────────────────────────────────────

BASE_RATES: dict[LoanType, float] = {
    LoanType.HOME: 8.5,
    LoanType.PERSONAL: 12.0,
    LoanType.BUSINESS: 11.0,
    LoanType.VEHICLE: 9.0,
    LoanType.EDUCATION: 8.0,
    LoanType.GOLD: 7.5,
}

MAX_TENURE: dict[LoanType, int] = {
    LoanType.HOME: 360,
    LoanType.PERSONAL: 60,
    LoanType.BUSINESS: 120,
    LoanType.VEHICLE: 84,
    LoanType.EDUCATION: 180,
    LoanType.GOLD: 36,
}


def calculate_emi(principal: float, annual_rate: float, tenure_months: int) -> float:
    r = annual_rate / 12 / 100
    if r == 0:
        return principal / tenure_months
    return round(
        (principal * r * math.pow(1 + r, tenure_months))
        / (math.pow(1 + r, tenure_months) - 1)
    )


async def compute_eligibility(
    loan_type: LoanType,
    requested_amount: float,
    requested_tenure: int,
    monthly_income: float,
    credit_score: int,
    existing_emis: float = 0,
    employment_type: str = "salaried",
) -> EligibilityResult:
    await _delay(0.5, 1.0)

    is_business = employment_type in ("business", "self_employed")

    rate = BASE_RATES[loan_type]
    # Business applicants get a 0.5% rate premium due to income volatility
    if is_business:
        rate += 0.5

    if credit_score >= 800:
        rate -= 0.5
    elif credit_score >= 750:
        rate -= 0.25
    elif credit_score < 650:
        rate += 1.5
    elif credit_score < 700:
        rate += 0.75

    max_tenure = min(requested_tenure, MAX_TENURE[loan_type])

    # Business: stricter FOIR (50%) vs salaried (55%) per RBI norms
    max_foir = 0.50 if is_business else 0.55
    available_for_emi = monthly_income * max_foir - existing_emis

    r = rate / 12 / 100
    if r > 0:
        max_loan = round(
            (available_for_emi * (math.pow(1 + r, max_tenure) - 1))
            / (r * math.pow(1 + r, max_tenure))
        )
    else:
        max_loan = round(available_for_emi * max_tenure)

    eligible = credit_score >= 600 and max_loan > 0
    recommended = min(requested_amount, max_loan)
    emi = calculate_emi(recommended, rate, max_tenure) if eligible else 0
    foir = (emi + existing_emis) / monthly_income if monthly_income > 0 else 1.0

    reasons: list[str] = []
    if credit_score < 600:
        reasons.append("Credit score below minimum threshold of 600")
    if foir > max_foir:
        reasons.append(f"FOIR exceeds {max_foir*100:.0f}% — reduce loan amount or tenure")
    if requested_amount > max_loan:
        reasons.append(f"Max eligible amount is ₹{max_loan:,.0f}")
    if is_business:
        reasons.append(f"Business profile: FOIR capped at {max_foir*100:.0f}%, rate premium +0.50%")
    if eligible and not reasons:
        reasons.append("All eligibility criteria met")

    return EligibilityResult(
        eligible=eligible,
        max_loan_amount=max(0.0, float(max_loan)),
        recommended_amount=float(recommended) if eligible else 0,
        interest_rate=round(rate, 2),
        max_tenure_months=max_tenure,
        emi=float(emi),
        foir=round(foir, 2),
        reasons=reasons,
    )
