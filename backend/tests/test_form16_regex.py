"""Checks for the regex Form 16 extractor, which is the no-LLM fallback path.

Each generated Form 16 PDF is read locally with pypdfium2 (no Azure needed) and
compared with the answer key from generate_test_docs.py. In production the text
comes from Azure Document Intelligence as Markdown instead, so one test below
also feeds a Markdown table in that shape.
"""
import json
import os

import pytest

from agents.document_extractor import _regex_extract_form16
from conftest import GOLDEN_PATH, TEST_DOCS_DIR

pypdfium2 = pytest.importorskip("pypdfium2")


def _cases():
    with open(GOLDEN_PATH, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _pdf_text(filename: str) -> str:
    pdf = pypdfium2.PdfDocument(os.path.join(TEST_DOCS_DIR, filename))
    return "\n".join(page.get_textpage().get_text_range() for page in pdf)


@pytest.mark.parametrize("case", _cases(), ids=lambda c: c["id"])
def test_regex_extracts_form16_fields(case):
    expected = case["expected"]
    got = _regex_extract_form16(_pdf_text(case["form16_file"]))

    assert got["pan_number"] == expected["pan_number"]
    assert got["annual_income"] == expected["annual_income"]
    assert expected["employer"].lower() in got["employer"].lower()
    assert got["employee_name"] == expected["full_name"]


def test_annual_income_is_gross_salary_even_if_other_totals_come_first():
    text = (
        "Gross Total Income: Rs. 1,265,000\n"
        "Total Taxable Income: Rs. 1,065,000\n"
        "Gross Salary: Rs. 1,500,000\n"
    )
    assert _regex_extract_form16(text)["annual_income"] == 1_500_000


def test_regex_handles_document_intelligence_markdown_table():
    markdown = """
## FORM No. 16
| Name and address of the Employer (Deductor) | Infosys Ltd., Electronics City, Bengaluru 560100 |
|---|---|
| Name of the Employee | Aarav Kumar |
| PAN of the Employee | ABCPK1234F |

| S.No. | Particulars | Amount (Rs.) |
|---|---|---|
| 1 | Gross Salary | Rs. 1,500,000 |
| 7 | Gross Total Income (5 + 6) | Rs. 1,265,000 |
"""
    got = _regex_extract_form16(markdown)
    assert got["pan_number"] == "ABCPK1234F"
    assert got["annual_income"] == 1_500_000
    assert got["employer"].startswith("Infosys Ltd.")
    assert got["employee_name"] == "Aarav Kumar"
