"""Field-level scorers for the document extraction eval.

Each scorer answers one question: "is this extracted value correct enough?"
They are deliberately small and deterministic ("code-based graders"), so the
same output always gets the same score. Be strict where a wrong value is
dangerous (PAN, Aadhaar, income) and lenient where formatting legitimately
varies (names, addresses).
"""
from __future__ import annotations

import difflib
import re
from datetime import datetime
from typing import Any, Callable

Scorer = Callable[[Any, Any], bool]


def _norm(value: Any) -> str:
    text = str(value or "").lower()
    text = re.sub(r"[^\w&\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def exact(expected: Any, got: Any) -> bool:
    """Equal after lower-casing and ignoring punctuation/whitespace."""
    return _norm(expected) == _norm(got)


def digits_equal(expected: Any, got: Any) -> bool:
    """For IDs like Aadhaar or pincode: '9876 5432 1012' == '987654321012'."""
    return re.sub(r"\D", "", str(expected)) == re.sub(r"\D", "", str(got or ""))


def pan_equal(expected: Any, got: Any) -> bool:
    return re.sub(r"[^A-Z0-9]", "", str(expected).upper()) == re.sub(r"[^A-Z0-9]", "", str(got or "").upper())


def within(tolerance: float) -> Scorer:
    """Numeric match within a relative tolerance (0.01 = ±1%)."""
    def _score(expected: Any, got: Any) -> bool:
        try:
            e, g = float(expected), float(got)
        except (TypeError, ValueError):
            return False
        return abs(g - e) <= tolerance * abs(e)
    return _score


def contains(expected: Any, got: Any) -> bool:
    """Expected text appears inside the extracted text (e.g. employer with address appended)."""
    e = _norm(expected)
    return bool(e) and e in _norm(got)


def fuzzy(threshold: float = 0.9) -> Scorer:
    """Similarity ratio >= threshold; tolerates small OCR slips in names."""
    def _score(expected: Any, got: Any) -> bool:
        return difflib.SequenceMatcher(None, _norm(expected), _norm(got)).ratio() >= threshold
    return _score


def same_date(expected: Any, got: Any) -> bool:
    def _parse(v: Any) -> str:
        v = str(v or "").strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(v, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        return v
    return _parse(expected) == _parse(got)


def same_gender(expected: Any, got: Any) -> bool:
    aliases = {"m": "male", "f": "female", "t": "other", "transgender": "other"}
    e, g = _norm(expected), _norm(got)
    return aliases.get(e, e) == aliases.get(g, g)


# Which scorer applies to which field. Strict where a mistake changes the loan decision.
FIELD_SCORERS: dict[str, Scorer] = {
    "full_name": fuzzy(0.9),
    "date_of_birth": same_date,
    "gender": same_gender,
    "address": contains,
    "city": exact,
    "state": exact,
    "pincode": digits_equal,
    "aadhaar_number": digits_equal,
    "pan_number": pan_equal,
    "employer": contains,
    "annual_income": within(0.01),
    "employment_type": exact,
}


def score_fields(expected: dict, got: dict, fields: list[str]) -> dict[str, bool]:
    return {f: FIELD_SCORERS[f](expected.get(f), got.get(f)) for f in fields}
