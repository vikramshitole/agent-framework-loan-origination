"""
Document Extraction Agent — extracts applicant data from Aadhaar and Form 16 PDFs.

Uses Azure Document Intelligence prebuilt models:
  - ``prebuilt-idDocument`` for Aadhaar (structured field extraction)
  - ``prebuilt-layout`` with Markdown output for Form 16 (then regex / LLM)

Authentication follows the Azure SDK recommended pattern:
  DefaultAzureCredential (managed identity / az login) is tried first;
  falls back to API key via DOCUMENTINTELLIGENCE_API_KEY if set.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import time
from datetime import datetime
from typing import Annotated, Any, Optional

from pydantic import Field

from agent_framework import Agent, tool
from models.loan import ExtractedDocumentData
from observability import log_error, log_tool_call, logger

# ── SDK imports (optional at runtime) ────────────────────────────────────────

try:
    from azure.identity import DefaultAzureCredential
    _identity_available = True
except Exception:  # pragma: no cover
    DefaultAzureCredential = None  # type: ignore[assignment,misc]
    _identity_available = False

try:
    from azure.ai.documentintelligence import DocumentIntelligenceClient
    from azure.ai.documentintelligence.models import (
        AnalyzeResult,
        DocumentContentFormat,
    )
    from azure.core.credentials import AzureKeyCredential
    from azure.core.exceptions import HttpResponseError
    _di_sdk_available = True
except Exception:  # pragma: no cover
    DocumentIntelligenceClient = None  # type: ignore[assignment,misc]
    AnalyzeResult = None  # type: ignore[assignment,misc]
    DocumentContentFormat = None  # type: ignore[assignment,misc]
    AzureKeyCredential = None  # type: ignore[assignment,misc]
    HttpResponseError = Exception  # type: ignore[assignment,misc]
    _di_sdk_available = False

# ── Azure / FoundryChatClient setup (mirrors orchestrator.py) ────────────────


def _env(name: str) -> str:
    """Return a stripped env var or empty string."""
    return os.environ.get(name, "").strip()


_foundry_configured = bool(_env("FOUNDRY_PROJECT_ENDPOINT") and _env("FOUNDRY_MODEL"))
_di_endpoint = _env("DOCUMENTINTELLIGENCE_ENDPOINT") or _env("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
_di_api_key = _env("DOCUMENTINTELLIGENCE_API_KEY") or _env("AZURE_DOCUMENT_INTELLIGENCE_API_KEY")

try:
    from agent_framework.foundry import FoundryChatClient

    if _foundry_configured and _identity_available:
        _credential = DefaultAzureCredential()
        _foundry_available = True
    else:
        _credential = None
        _foundry_available = False
except Exception:
    _credential = None
    _foundry_available = False


# ── Azure Document Intelligence client ───────────────────────────────────────
# Authentication order (following Azure SDK best practice):
#   1. DefaultAzureCredential  (managed identity / az login / env SP)
#   2. AzureKeyCredential      (explicit API key in env var)

def _build_di_client() -> Optional[Any]:
    """Build a DocumentIntelligenceClient using DefaultAzureCredential or API key."""
    if not _di_sdk_available or not _di_endpoint:
        return None

    # Prefer DefaultAzureCredential (recommended by Azure samples)
    if _identity_available:
        try:
            credential = DefaultAzureCredential()
            client = DocumentIntelligenceClient(endpoint=_di_endpoint, credential=credential)
            logger.info("Document Intelligence client created with DefaultAzureCredential")
            return client
        except Exception as exc:
            logger.warning("DefaultAzureCredential failed for Document Intelligence: %s", exc)

    # Fallback to API key
    if _di_api_key:
        credential = AzureKeyCredential(_di_api_key)
        client = DocumentIntelligenceClient(endpoint=_di_endpoint, credential=credential)
        logger.info("Document Intelligence client created with API key")
        return client

    logger.warning("No credential available for Document Intelligence")
    return None


_di_client: Any = _build_di_client()


# ── Aadhaar extraction via prebuilt-idDocument ───────────────────────────────

def _field_str(fields: dict, name: str) -> str:
    """Safely read a string-valued field from a Document Intelligence result."""
    f = fields.get(name)
    if f is None:
        return ""
    return (
        getattr(f, "value_string", None)
        or getattr(f, "content", None)
        or ""
    ).strip()


def _field_date(fields: dict, name: str) -> str:
    """Read a date field and return YYYY-MM-DD (or empty string)."""
    f = fields.get(name)
    if f is None:
        return ""
    d = getattr(f, "value_date", None)
    if d is not None:
        try:
            return d.strftime("%Y-%m-%d")
        except Exception:
            pass
    raw = getattr(f, "content", None) or ""
    return _normalize_date(raw)


def _field_address(fields: dict, name: str) -> dict:
    """Read an address field and return components."""
    f = fields.get(name)
    if f is None:
        return {}
    addr_obj = getattr(f, "value_address", None)
    if addr_obj is not None:
        return {
            "street": getattr(addr_obj, "street_address", None) or getattr(addr_obj, "road", None) or "",
            "city": getattr(addr_obj, "city", None) or "",
            "state": getattr(addr_obj, "state", None) or "",
            "postal_code": getattr(addr_obj, "postal_code", None) or "",
            "full": getattr(f, "content", None) or "",
        }
    raw = getattr(f, "content", None) or ""
    return {"full": raw}


def _extract_aadhaar_prebuilt(result: Any) -> dict:
    """Extract Aadhaar fields from a prebuilt-idDocument AnalyzeResult."""
    data: dict = {
        "full_name": "",
        "date_of_birth": "",
        "gender": "",
        "address": "",
        "city": "",
        "state": "",
        "pincode": "",
        "aadhaar_number": "",
    }

    docs = getattr(result, "documents", None) or []
    if not docs:
        logger.warning("prebuilt-idDocument returned no documents for Aadhaar")
        return _fill_aadhaar_gaps_from_text(data, getattr(result, "content", "") or "")

    fields = docs[0].fields or {}

    # Name
    first = _field_str(fields, "FirstName")
    last = _field_str(fields, "LastName")
    if first or last:
        data["full_name"] = f"{first} {last}".strip()

    # DOB
    data["date_of_birth"] = _field_date(fields, "DateOfBirth")

    # Gender / Sex
    sex = _field_str(fields, "Sex") or _field_str(fields, "Gender")
    if sex:
        data["gender"] = _normalize_gender(sex)

    # Document number → Aadhaar number
    doc_number = _field_str(fields, "DocumentNumber")
    if doc_number:
        digits = re.sub(r"\D", "", doc_number)
        if len(digits) == 12:
            data["aadhaar_number"] = digits

    # Address
    addr = _field_address(fields, "Address")
    data["address"] = addr.get("full", "")
    data["city"] = addr.get("city", "")
    data["state"] = addr.get("state", "")
    pincode = addr.get("postal_code", "")
    if pincode:
        pin_digits = re.search(r"\b(\d{6})\b", pincode)
        data["pincode"] = pin_digits.group(1) if pin_digits else pincode

    # Region fallback for state
    if not data["state"]:
        data["state"] = _field_str(fields, "Region")

    # Log extracted field confidence
    for fname in ("FirstName", "LastName", "DateOfBirth", "Sex", "DocumentNumber", "Address"):
        f = fields.get(fname)
        if f is not None:
            logger.info(
                "  Aadhaar field %s: confidence=%.2f content=%r",
                fname,
                getattr(f, "confidence", 0.0),
                getattr(f, "content", "")[:60],
            )

    # prebuilt-idDocument often omits Sex and returns only the street line of the
    # address, so fill any gaps from the card's full OCR text.
    return _fill_aadhaar_gaps_from_text(data, getattr(result, "content", "") or "")


# ── Aadhaar text fallback (gender / city / state / pincode) ─────────────────

_INDIAN_STATES = (
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat",
    "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab",
    "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh",
    "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh",
    "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Jammu and Kashmir", "Ladakh",
    "Lakshadweep", "Puducherry",
)


def _normalize_gender(value: str) -> str:
    v = value.strip().lower()
    if v in ("m", "male"):
        return "male"
    if v in ("f", "female"):
        return "female"
    return "other" if v else ""


def _latin_only(text: str) -> str:
    """Drop Devanagari/other non-ASCII script and stray separators from a value."""
    text = re.sub(r"[^\x20-\x7E]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" /:-|")


def _labeled_value(content: str, label: str) -> str:
    """Value printed next to (or on the line after) an English label such as 'City'.

    Handles bilingual labels like 'City / शहर Pune' and table cells where the
    label and value land on separate lines.
    """
    lines = content.replace("\r", "").splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"\s*\|?\s*{label}\b(.*)$", line, re.IGNORECASE)
        if not m:
            continue
        value = _latin_only(m.group(1))
        if value:
            return value
        for nxt in lines[i + 1:i + 3]:
            value = _latin_only(nxt)
            if value:
                return value
    return ""


def _find_state(text: str) -> str:
    for state in sorted(_INDIAN_STATES, key=len, reverse=True):  # longest first
        if re.search(rf"\b{re.escape(state)}\b", text, re.IGNORECASE):
            return state
    return ""


def _city_before_state(address: str, state: str) -> str:
    """'..., Kothrud, Pune, Maharashtra - 411001' -> 'Pune'."""
    parts = [p.strip() for p in re.split(r"[,\n]", address) if p.strip()]
    for i, part in enumerate(parts):
        if state.lower() in part.lower() and i > 0:
            city = re.sub(r"^(?:Dist(?:rict)?|VTC|PO)\s*[:.-]?\s*", "", parts[i - 1], flags=re.IGNORECASE)
            city = re.sub(r"\d", "", city).strip(" -")
            if city:
                return city
    return ""


def _fill_aadhaar_gaps_from_text(data: dict, content: str) -> dict:
    """Fill empty gender/city/state/pincode from the Aadhaar's OCR text. Never overwrites."""
    if not content:
        return data
    address = data.get("address", "")

    if not data.get("gender"):
        g = _labeled_value(content, r"(?:Gender|Sex)")
        m = re.search(r"\b(female|male|transgender)\b", g or content, re.IGNORECASE)
        if m:
            data["gender"] = _normalize_gender(m.group(1))

    if not data.get("pincode"):
        m = re.search(r"\b(?:Pin\s*Code|Pincode|PIN)\D{0,40}?(\d{6})\b", content, re.IGNORECASE)
        m = m or re.search(r"\b(\d{6})\b", address)  # e.g. '..., Maharashtra - 411001'
        if m:
            data["pincode"] = m.group(1)

    if not data.get("state"):
        data["state"] = _find_state(_labeled_value(content, "State")) or _find_state(address)

    if not data.get("city"):
        data["city"] = _labeled_value(content, r"(?:City|District)") or (
            _city_before_state(address, data["state"]) if data.get("state") else ""
        )

    return data


async def _analyze_aadhaar(pdf_bytes: bytes) -> dict:
    """Analyze Aadhaar PDF with prebuilt-idDocument and return structured fields."""
    start = time.time()
    try:
        result = await asyncio.to_thread(
            _run_prebuilt_id_document, pdf_bytes
        )
        data = _extract_aadhaar_prebuilt(result)
    except Exception as exc:
        duration_ms = (time.time() - start) * 1000
        log_tool_call(
            tool_name="prebuilt_idDocument",
            params={"document_label": "Aadhaar", "pdf_size_bytes": len(pdf_bytes)},
            duration_ms=duration_ms,
            status="error",
            error=str(exc),
        )
        raise ValueError(f"Aadhaar PDF extraction failed: {exc}") from exc

    duration_ms = (time.time() - start) * 1000
    log_tool_call(
        tool_name="prebuilt_idDocument",
        params={"document_label": "Aadhaar", "pdf_size_bytes": len(pdf_bytes)},
        duration_ms=duration_ms,
        status="success",
        result=f"name={data.get('full_name')!r}",
    )
    return data


def _run_prebuilt_id_document(pdf_bytes: bytes) -> Any:
    """Synchronous call to begin_analyze_document with prebuilt-idDocument."""
    poller = _di_client.begin_analyze_document(
        "prebuilt-idDocument",
        body=io.BytesIO(pdf_bytes),
    )
    return poller.result()


# ── Form 16 extraction via prebuilt-layout (Markdown) ────────────────────────

async def _analyze_form16_markdown(pdf_bytes: bytes) -> str:
    """Analyze Form 16 PDF with prebuilt-layout and return Markdown content."""
    start = time.time()
    try:
        result = await asyncio.to_thread(
            _run_prebuilt_layout_markdown, pdf_bytes
        )
        markdown = _markdown_from_result(result)
    except Exception as exc:
        duration_ms = (time.time() - start) * 1000
        log_tool_call(
            tool_name="prebuilt_layout",
            params={"document_label": "Form 16", "pdf_size_bytes": len(pdf_bytes)},
            duration_ms=duration_ms,
            status="error",
            error=str(exc),
        )
        raise ValueError(f"Form 16 PDF extraction failed: {exc}") from exc

    if not markdown.strip():
        raise ValueError("Form 16 PDF did not yield readable content from Azure Document Intelligence")

    duration_ms = (time.time() - start) * 1000
    page_count = len(getattr(result, "pages", None) or [])
    log_tool_call(
        tool_name="prebuilt_layout",
        params={
            "document_label": "Form 16",
            "pdf_size_bytes": len(pdf_bytes),
            "page_count": page_count,
        },
        duration_ms=duration_ms,
        status="success",
        result=f"markdown_chars={len(markdown)}",
    )
    logger.info(
        "Document Intelligence extracted %d chars from Form 16 (%d pages)",
        len(markdown),
        page_count,
    )
    return markdown


def _run_prebuilt_layout_markdown(pdf_bytes: bytes) -> Any:
    """Synchronous call to begin_analyze_document with prebuilt-layout + Markdown."""
    poller = _di_client.begin_analyze_document(
        "prebuilt-layout",
        body=io.BytesIO(pdf_bytes),
        output_content_format=DocumentContentFormat.MARKDOWN,
    )
    return poller.result()


def _markdown_from_result(result: Any) -> str:
    """Build per-page Markdown from an AnalyzeResult."""
    raw_content = getattr(result, "content", "") or ""
    page_chunks: list[str] = []
    for page in getattr(result, "pages", None) or []:
        spans = getattr(page, "spans", None) or []
        page_parts: list[str] = []
        for span in spans:
            offset = getattr(span, "offset", None)
            length = getattr(span, "length", None)
            if offset is None or length is None:
                continue
            chunk = raw_content[offset:offset + length].strip()
            if chunk:
                page_parts.append(chunk)
        page_md = "\n".join(page_parts).strip()
        if page_md:
            page_chunks.append(f"## Page {page.page_number}\n{page_md}")

    return "\n\n".join(page_chunks).strip() if page_chunks else raw_content.strip()


# ── Helpers for Form 16 regex extraction ─────────────────────────────────────

def _normalize_document_text(text: str) -> str:
    normalized_lines: list[str] = []
    for raw_line in text.replace("\r", "").splitlines():
        line = raw_line.strip()
        if not line:
            normalized_lines.append("")
            continue
        if line.startswith("|") and line.count("|") >= 2:
            cells = [c.strip() for c in line.strip("|").split("|")]
            cells = [c for c in cells if c and not re.fullmatch(r"[-: ]+", c)]
            if len(cells) == 2:
                normalized_lines.append(f"{cells[0]}: {cells[1]}")
                continue
            if len(cells) >= 3:
                if re.fullmatch(r"\d+", cells[0]) or not cells[0].strip():
                    normalized_lines.append(f"{cells[1]}: {cells[2]}")
                else:
                    normalized_lines.append(f"{cells[0]}: {' '.join(cells[1:])}")
                continue
        line = re.sub(r"^#+\s*", "", line)
        line = line.replace("**", "")
        line = re.sub(r"\s+", " ", line).strip()
        normalized_lines.append(line)
    normalized = "\n".join(normalized_lines)
    return re.sub(r"\n{3,}", "\n\n", normalized).strip()


def _extract_labeled_value(text: str, *patterns: str) -> str:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip(" :-|")
    return ""


def _normalize_date(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return value


# ── Agent tool (for LLM path — Form 16 refinement) ──────────────────────────

@tool(approval_mode="never_require")
async def tool_extract_document_data(
    aadhaar_text: Annotated[str, Field(description="Structured fields extracted from Aadhaar PDF (JSON)")],
    form16_text: Annotated[str, Field(description="Markdown content extracted from Form 16 PDF")],
) -> str:
    """Extract structured applicant information from Aadhaar and Form 16 document content.

    From Aadhaar: full name, date of birth, gender, address, city, state, pincode, aadhaar number.
    From Form 16: PAN number, employer name, annual income (Gross Salary, Part B row 1), employment type.
    """
    result = _regex_extract_form16(form16_text)
    return json.dumps(result, indent=2)


def _regex_extract_form16(form16_text: str) -> dict:
    """Extract Form 16 fields from Markdown text via regex."""
    text = _normalize_document_text(form16_text)
    data: dict = {
        "pan_number": "",
        "employer": "",
        "annual_income": 0,
        "employment_type": "salaried",
        "employee_name": "",
    }

    data["employee_name"] = _extract_labeled_value(
        text,
        r"Name\s+of\s+the\s+Employee(?:\s*\([^)\n]*\))?\s*:?[ \t]*([^\n]+)",
    )

    pan_match = re.search(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b", text)
    if pan_match:
        data["pan_number"] = pan_match.group(1)

    # Annual income = Gross Salary (Part B row 1). Labels are tried in priority order;
    # Gross Total Income is only a last resort for forms with no Gross Salary row.
    amount = r"[:\s]*[₹Rs.\s]*([\d,]+(?:\.\d{2})?)"
    for label in (r"Gross\s+Salary", r"Salary\s+as\s+per\s+section\s+17\s*\(1\)", r"Gross\s+Total\s+Income"):
        income_match = re.search(label + amount, text, re.IGNORECASE)
        if income_match:
            try:
                data["annual_income"] = float(income_match.group(1).replace(",", ""))
                break
            except ValueError:
                continue

    employer_match = re.search(
        # The label is often "Name and address of the Employer (Deductor)"; consume the
        # bracketed suffix so it isn't returned as part of the name. [:\s]* also lets
        # the value start on the next line when the PDF wraps it.
        r"Name\s+(?:and\s+address\s+)?of\s+the\s+(?:Employer|Deductor)"
        r"(?:\s*\((?:Employer|Deductor)\))?[:\s]*([^\n]+)",
        text, re.IGNORECASE,
    )
    if employer_match:
        data["employer"] = employer_match.group(1).strip()

    data["employment_type"] = "salaried"
    return data


# ── Agent definition ─────────────────────────────────────────────────────────

_EXTRACTION_INSTRUCTIONS = """You are a Document Extraction Agent for an Indian bank's loan origination system.

You receive:
1. **Aadhaar structured fields** — JSON extracted via Azure Document Intelligence prebuilt-idDocument
2. **Form 16 Markdown** — layout content from Azure Document Intelligence prebuilt-layout

Your task: Use the tool_extract_document_data tool, then merge the Aadhaar structured
fields with the Form 16 extraction results.

Return your final answer as valid JSON with exactly these fields:
{
  "full_name": "...",
  "date_of_birth": "YYYY-MM-DD",
  "gender": "male|female|other",
  "address": "...",
  "city": "...",
  "state": "...",
  "pincode": "...",
  "aadhaar_number": "12-digit number",
  "pan_number": "10-character PAN",
  "employer": "...",
  "annual_income": <number>,
  "employment_type": "salaried"
}

annual_income is the GROSS SALARY: Form 16 Part B, row 1 "Gross Salary" (salary as per
section 17(1)), before any exemptions or deductions. Do NOT use "Gross Total Income",
"Income chargeable under Salaries" or "Total Taxable Income"; those are lower, post-deduction
figures. Return it as a plain number in rupees (e.g. 1500000), with no commas or currency.

Be precise. Use the structured Aadhaar fields directly. Extract Form 16 values from the Markdown. Do not invent data."""

document_extraction_agent: Optional[Agent] = None
if _foundry_available:
    document_extraction_agent = Agent(
        client=FoundryChatClient(credential=_credential),
        name="Document_Extraction_Agent",
        instructions=_EXTRACTION_INSTRUCTIONS,
        tools=[tool_extract_document_data],
    )


# ── Main extraction function ────────────────────────────────────────────────

async def extract_from_documents(
    aadhaar_pdf_bytes: bytes,
    form16_pdf_bytes: bytes,
) -> ExtractedDocumentData:
    """Extract applicant data from Aadhaar and Form 16 PDFs.

    - Aadhaar: prebuilt-idDocument → structured fields (name, DOB, gender, address, doc number)
    - Form 16: prebuilt-layout → Markdown → regex / LLM extraction (PAN, employer, income)
    """
    start = time.time()

    if _di_client is None:
        raise ValueError(
            "Azure Document Intelligence is not configured. "
            "Set DOCUMENTINTELLIGENCE_ENDPOINT and ensure DefaultAzureCredential "
            "or DOCUMENTINTELLIGENCE_API_KEY is available."
        )

    # Run both analyses concurrently
    aadhaar_task = asyncio.create_task(_analyze_aadhaar(aadhaar_pdf_bytes))
    form16_task = asyncio.create_task(_analyze_form16_markdown(form16_pdf_bytes))

    aadhaar_fields = await aadhaar_task
    form16_markdown = await form16_task

    logger.info(
        "Extraction complete: Aadhaar name=%r, Form16 markdown=%d chars",
        aadhaar_fields.get("full_name"),
        len(form16_markdown),
    )

    # Merge: Aadhaar structured fields + Form 16 regex/LLM
    if document_extraction_agent and _foundry_available:
        extracted = await _extract_with_agent(
            json.dumps(aadhaar_fields, indent=2), form16_markdown
        )
        # Ensure Aadhaar prebuilt values take precedence over LLM guesses
        for key in ("full_name", "date_of_birth", "gender", "address", "city",
                     "state", "pincode", "aadhaar_number"):
            if aadhaar_fields.get(key):
                extracted[key] = aadhaar_fields[key]
    else:
        logger.info("No LLM configured — using regex-based Form 16 extraction")
        form16_data = _regex_extract_form16(form16_markdown)
        extracted = {
            **aadhaar_fields,
            "pan_number": form16_data.get("pan_number", ""),
            "employer": form16_data.get("employer", ""),
            "annual_income": form16_data.get("annual_income", 0),
            "employment_type": form16_data.get("employment_type", "salaried"),
        }
        # If Aadhaar name is empty, try Form 16 employee name
        if not extracted.get("full_name"):
            extracted["full_name"] = form16_data.get("employee_name", "")

    duration_ms = (time.time() - start) * 1000
    log_tool_call(
        tool_name="extract_from_documents",
        params={
            "aadhaar_fields_found": sum(1 for v in aadhaar_fields.values() if v),
            "form16_markdown_len": len(form16_markdown),
        },
        duration_ms=duration_ms,
        status="success",
    )

    return ExtractedDocumentData(**extracted)


async def _extract_with_agent(aadhaar_json: str, form16_text: str) -> dict:
    """Use the LLM agent to extract and merge structured data from both documents."""
    prompt = (
        f"Extract applicant information from these documents:\n\n"
        f"=== AADHAAR CARD (structured fields) ===\n{aadhaar_json}\n\n"
        f"=== FORM 16 (Markdown) ===\n{form16_text}\n\n"
        f"Call the tool to extract data, then return the final merged JSON."
    )

    try:
        result = await document_extraction_agent.run(prompt)

        response_text = ""
        if hasattr(result, "messages"):
            for msg in result.messages:
                role = getattr(msg, "role", None)
                if role == "assistant":
                    text = getattr(msg, "text", None) or getattr(msg, "content", "")
                    if isinstance(text, str):
                        response_text = text
        elif hasattr(result, "text"):
            response_text = result.text
        elif isinstance(result, str):
            response_text = result

        json_match = re.search(r"\{[^{}]*\}", response_text, re.DOTALL)
        if json_match:
            return json.loads(json_match.group())

        logger.warning("Could not parse JSON from agent response, falling back to regex")
        return _regex_extract_form16(form16_text)

    except Exception as e:
        log_error("document_extraction_agent", f"Agent extraction failed: {e}", e)
        logger.warning("Agent extraction failed, falling back to regex: %s", e)
        return _regex_extract_form16(form16_text)
