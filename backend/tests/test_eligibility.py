"""Deterministic checks for the eligibility engine (no LLM involved).

These pin down business rules: score thresholds, rate adjustments, tenure caps
and FOIR limits. If someone changes a rule, a test here should fail on purpose.
"""
import asyncio

import pytest

from models.loan import LoanType
from services.indian_banking import calculate_emi, compute_eligibility


def elig(**overrides):
    args = dict(
        loan_type=LoanType.HOME,
        requested_amount=3_000_000,
        requested_tenure=240,
        monthly_income=150_000,
        credit_score=760,
        existing_emis=0,
        employment_type="salaried",
    )
    args.update(overrides)
    return asyncio.run(compute_eligibility(**args))


# ── Credit score threshold ──────────────────────────────────────────────────

def test_score_599_is_rejected():
    result = elig(credit_score=599)
    assert result.eligible is False
    assert any("below minimum threshold of 600" in r for r in result.reasons)


def test_score_600_is_eligible():
    assert elig(credit_score=600).eligible is True


# ── Interest rate adjustments (HOME base rate = 8.5%) ───────────────────────

@pytest.mark.parametrize(
    "score, expected_rate",
    [
        (820, 8.0),   # >= 800: -0.50
        (800, 8.0),
        (799, 8.25),  # >= 750: -0.25
        (750, 8.25),
        (749, 8.5),   # 700–749: base
        (700, 8.5),
        (699, 9.25),  # 650–699: +0.75
        (650, 9.25),
        (649, 10.0),  # < 650: +1.50
    ],
)
def test_rate_by_credit_band(score, expected_rate):
    assert elig(credit_score=score).interest_rate == expected_rate


def test_business_applicant_pays_half_percent_more():
    salaried = elig(employment_type="salaried")
    business = elig(employment_type="business")
    assert business.interest_rate == pytest.approx(salaried.interest_rate + 0.5)


# ── Tenure caps ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "loan_type, cap",
    [(LoanType.PERSONAL, 60), (LoanType.GOLD, 36), (LoanType.VEHICLE, 84), (LoanType.HOME, 360)],
)
def test_tenure_is_capped_per_loan_type(loan_type, cap):
    assert elig(loan_type=loan_type, requested_tenure=480).max_tenure_months == cap


# ── FOIR (fixed obligations to income ratio) ────────────────────────────────

def test_business_foir_is_stricter_than_salaried():
    salaried = elig(employment_type="salaried")
    business = elig(employment_type="business")
    assert business.max_loan_amount < salaried.max_loan_amount
    assert any("FOIR capped at 50%" in r for r in business.reasons)


def test_recommended_amount_never_exceeds_max_loan():
    result = elig(requested_amount=50_000_000)
    assert result.recommended_amount == result.max_loan_amount
    assert any("Max eligible amount" in r for r in result.reasons)
    assert result.foir <= 0.55 + 0.01  # rounding tolerance


def test_existing_emis_that_use_up_all_capacity_make_applicant_ineligible():
    result = elig(monthly_income=100_000, existing_emis=60_000)  # 60% > 55% FOIR
    assert result.eligible is False
    assert result.recommended_amount == 0


def test_comfortable_application_is_approved_in_full():
    result = elig(requested_amount=1_000_000, monthly_income=200_000, credit_score=780)
    assert result.eligible is True
    assert result.recommended_amount == 1_000_000
    assert result.reasons == ["All eligibility criteria met"]


# ── EMI formula ─────────────────────────────────────────────────────────────

def test_emi_matches_standard_formula():
    # ₹10 lakh at 12% for 12 months is a textbook EMI of ₹88,848.79.
    assert calculate_emi(1_000_000, 12.0, 12) == pytest.approx(88_848.79, abs=1)
