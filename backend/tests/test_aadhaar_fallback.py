"""Checks for filling Aadhaar gender/city/state/pincode from the card's OCR text.

Document Intelligence's prebuilt-idDocument model often returns only name, DOB,
number and the street line of the address. These tests cover the text fallback
that fills the rest, on both our synthetic cards and the real-card layout.
"""
import json
import os

import pytest

from agents.document_extractor import _fill_aadhaar_gaps_from_text
from conftest import GOLDEN_PATH, TEST_DOCS_DIR

pypdfium2 = pytest.importorskip("pypdfium2")


def _empty(address=""):
    return {"full_name": "", "date_of_birth": "", "gender": "", "address": address,
            "city": "", "state": "", "pincode": "", "aadhaar_number": ""}


def _aadhaar_cases():
    seen, cases = set(), []
    with open(GOLDEN_PATH, encoding="utf-8") as fh:
        for line in fh:
            c = json.loads(line)
            if c["aadhaar_file"] not in seen:
                seen.add(c["aadhaar_file"])
                cases.append(c)
    return cases


@pytest.mark.parametrize("case", _aadhaar_cases(), ids=lambda c: c["aadhaar_file"])
def test_synthetic_aadhaar_text_fills_missing_fields(case):
    pdf = pypdfium2.PdfDocument(os.path.join(TEST_DOCS_DIR, case["aadhaar_file"]))
    content = "\n".join(p.get_textpage().get_text_range() for p in pdf)
    exp = case["expected"]

    got = _fill_aadhaar_gaps_from_text(_empty(exp["address"]), content)

    assert got["gender"] == exp["gender"]
    assert got["city"] == exp["city"]
    assert got["state"] == exp["state"]
    assert got["pincode"] == exp["pincode"]


def test_real_aadhaar_layout_with_address_block():
    # Real cards print gender as 'पुरुष / MALE' and put city/state/PIN inside the address.
    address = "S/O Ramesh Kumar, Flat 12, Shanti Apartments, Kothrud, Pune, Maharashtra - 411038"
    content = (
        "भारत सरकार\nGovernment of India\nAarav Kumar\nजन्म तिथि / DOB: 15/05/1990\n"
        "पुरुष / MALE\n9876 5432 1012\nAddress:\n" + address
    )
    got = _fill_aadhaar_gaps_from_text(_empty(address), content)
    assert got == {**_empty(address), "gender": "male", "city": "Pune",
                   "state": "Maharashtra", "pincode": "411038"}


def test_female_is_not_read_as_male():
    got = _fill_aadhaar_gaps_from_text(_empty(), "महिला / FEMALE")
    assert got["gender"] == "female"


def test_existing_values_are_never_overwritten():
    data = {**_empty("Bandra West, Mumbai, Maharashtra 400050"),
            "gender": "female", "city": "Thane", "state": "Goa", "pincode": "111111"}
    assert _fill_aadhaar_gaps_from_text(dict(data), "Gender MALE  Pin Code 400050") == data


def test_aadhaar_number_is_not_mistaken_for_pincode():
    got = _fill_aadhaar_gaps_from_text(_empty("123, MG Road"), "9876 5432 1012\n123456789012")
    assert got["pincode"] == ""
