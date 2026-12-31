"""Checks for the functions that turn free-text agent replies into numbers.

These sit between the LLM and the underwriting maths. If one silently misreads a
reply, the loan decision is wrong even though the model did its job, so they are
tested against many realistic phrasings, including negative ones.
"""
import pytest

from agents.orchestrator import (
    _parse_credit_response,
    _parse_income_response,
    _parse_kyc_response,
)

# ── KYC ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "reply",
    [
        "KYC Status: Verified. Aadhaar and PAN match.",
        "Both Aadhaar eKYC and PAN have been verified successfully.",
        "KYC verification successful for applicant Aarav Kumar.",
    ],
)
def test_kyc_positive_replies(reply):
    assert _parse_kyc_response(reply) == "verified"


@pytest.mark.parametrize(
    "reply",
    [
        "KYC status: unverified",                               # used to be read as verified
        "The applicant's PAN is not verified.",                 # used to be read as verified
        "PAN verified, but Aadhaar verification failed.",
        "Name mismatch between Aadhaar and PAN.",
        "Unable to verify Aadhaar at this time.",
        "KYC could not be verified due to a UIDAI timeout.",
        "I have started the KYC check.",                        # no verdict at all
    ],
)
def test_kyc_negative_or_unclear_replies_are_not_verified(reply):
    assert _parse_kyc_response(reply) != "verified"


# ── Credit score ────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "reply, expected",
    [
        ("Credit Score: 782 (Excellent)", 782),
        ("The applicant has a CIBIL score of 745.", 745),
        ("CIBIL score is 812 out of 900", 812),
        ("**Score**: 690", 690),
    ],
)
def test_credit_score_is_read(reply, expected):
    assert _parse_credit_response(reply) == expected


@pytest.mark.parametrize(
    "reply",
    [
        "Credit report fetched. The applicant looks creditworthy.",
        "Score: 1234",  # out of CIBIL range 300–900
    ],
)
def test_credit_score_missing_returns_none_instead_of_a_made_up_default(reply):
    assert _parse_credit_response(reply) is None


# ── Annual income ───────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "reply, expected",
    [
        ("Annual Income: ₹15,00,000", 1_500_000),
        ("Annual income: Rs. 1,500,000 verified via ITR", 1_500_000),
        ("Verified annual income of ₹ 7,20,000.", 720_000),
        ("Annual Income: INR 18 lakh", 1_800_000),
        ("annual income: 1.2 crore", 12_000_000),
    ],
)
def test_annual_income_is_read(reply, expected):
    assert _parse_income_response(reply) == pytest.approx(expected)


def test_income_missing_returns_none_instead_of_a_made_up_default():
    assert _parse_income_response("Income verified against bank statements.") is None
