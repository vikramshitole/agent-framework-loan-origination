"""Generate dummy Aadhaar and Form 16 PDFs for testing document extraction."""

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm, cm
from reportlab.lib.colors import HexColor, black, white
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Spacer, Paragraph, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
import os

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "test-docs")
os.makedirs(OUT_DIR, exist_ok=True)

styles = getSampleStyleSheet()

header_style = ParagraphStyle("Header", parent=styles["Heading1"], fontSize=14, alignment=TA_CENTER, spaceAfter=2*mm)
sub_header = ParagraphStyle("SubHeader", parent=styles["Heading2"], fontSize=11, alignment=TA_CENTER, spaceAfter=4*mm, textColor=HexColor("#333333"))
normal_center = ParagraphStyle("NormalCenter", parent=styles["Normal"], alignment=TA_CENTER, fontSize=10)
label_style = ParagraphStyle("Label", parent=styles["Normal"], fontSize=9, textColor=HexColor("#555555"))
value_style = ParagraphStyle("Value", parent=styles["Normal"], fontSize=10, leading=14)
bold_value = ParagraphStyle("BoldValue", parent=styles["Normal"], fontSize=10, leading=14, fontName="Helvetica-Bold")
section_head = ParagraphStyle("SectionHead", parent=styles["Heading3"], fontSize=11, spaceBefore=6*mm, spaceAfter=3*mm, textColor=HexColor("#1a5276"))
small_style = ParagraphStyle("Small", parent=styles["Normal"], fontSize=8, textColor=HexColor("#777777"), alignment=TA_CENTER)

BLUE = HexColor("#1a5276")
LIGHT_BG = HexColor("#eaf2f8")
BORDER = HexColor("#aaaaaa")


# ─── Aadhaar Card PDF ────────────────────────────────────────────────────────

def generate_aadhaar(filename, name, dob, gender, address, city, state, pincode, aadhaar_number):
    path = os.path.join(OUT_DIR, filename)
    doc = SimpleDocTemplate(path, pagesize=A4, topMargin=2*cm, bottomMargin=2*cm)
    story = []

    # Header
    story.append(Paragraph("भारत सरकार / Government of India", normal_center))
    story.append(Spacer(1, 2*mm))
    story.append(Paragraph("UNIQUE IDENTIFICATION AUTHORITY OF INDIA (UIDAI)", header_style))
    story.append(Spacer(1, 1*mm))
    story.append(HRFlowable(width="80%", thickness=1, color=BLUE, spaceAfter=4*mm))
    story.append(Paragraph("AADHAAR — आधार", sub_header))

    # Info table
    info_data = [
        [Paragraph("Full Name / पूरा नाम", label_style), Paragraph(name, bold_value)],
        [Paragraph("Date of Birth / जन्म तिथि", label_style), Paragraph(f"DOB: {dob}", value_style)],
        [Paragraph("Gender / लिंग", label_style), Paragraph(gender, value_style)],
        [Paragraph("Address / पता", label_style), Paragraph(address, value_style)],
        [Paragraph("City / शहर", label_style), Paragraph(city, value_style)],
        [Paragraph("State / राज्य", label_style), Paragraph(state, value_style)],
        [Paragraph("Pin Code / पिन कोड", label_style), Paragraph(pincode, value_style)],
    ]

    info_table = Table(info_data, colWidths=[55*mm, 100*mm])
    info_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 3*mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3*mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 4*mm),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 8*mm))

    # Aadhaar number
    formatted = f"{aadhaar_number[:4]} {aadhaar_number[4:8]} {aadhaar_number[8:]}"
    aadhaar_style = ParagraphStyle("AadhaarNum", parent=styles["Normal"], fontSize=16, fontName="Courier-Bold", alignment=TA_CENTER, spaceAfter=2*mm)
    story.append(Paragraph("Aadhaar Number / आधार संख्या", ParagraphStyle("lbl", parent=label_style, alignment=TA_CENTER)))
    story.append(Paragraph(formatted, aadhaar_style))
    story.append(Spacer(1, 6*mm))
    story.append(HRFlowable(width="80%", thickness=0.5, color=BORDER, spaceAfter=4*mm))
    story.append(Paragraph("This is an electronically generated document. No signature required.", small_style))
    story.append(Paragraph("Issued by UIDAI, Government of India", small_style))

    doc.build(story)
    print(f"  ✅ {path}")


# ─── Form 16 PDF ─────────────────────────────────────────────────────────────

def generate_form16(filename, employee_name, pan, employer_name, employer_tan,
                    assessment_year, gross_salary, hra_exempt, std_deduction,
                    sec80c, sec80d, other_income=0):
    path = os.path.join(OUT_DIR, filename)
    doc = SimpleDocTemplate(path, pagesize=A4, topMargin=1.5*cm, bottomMargin=1.5*cm,
                            leftMargin=2*cm, rightMargin=2*cm)
    story = []

    taxable_income = gross_salary - hra_exempt - std_deduction - sec80c - sec80d + other_income
    if taxable_income < 0:
        taxable_income = 0

    # Tax slab computation (old regime simplified)
    tax = 0
    if taxable_income > 1_000_000:
        tax += (taxable_income - 1_000_000) * 0.30
        tax += 250_000 * 0.20
        tax += 250_000 * 0.05
    elif taxable_income > 750_000:
        tax += (taxable_income - 750_000) * 0.20
        tax += 250_000 * 0.05
    elif taxable_income > 500_000:
        tax += (taxable_income - 500_000) * 0.05
    cess = tax * 0.04
    total_tax = tax + cess

    # Header
    story.append(Paragraph("FORM No. 16", ParagraphStyle("F16Title", parent=styles["Title"], fontSize=16, alignment=TA_CENTER)))
    story.append(Paragraph(
        "[See rule 31(1)(a) of the Income-tax Rules, 1962]",
        ParagraphStyle("F16Sub", parent=styles["Normal"], fontSize=8, alignment=TA_CENTER, textColor=HexColor("#666666"))
    ))
    story.append(Spacer(1, 2*mm))
    story.append(Paragraph(
        "Certificate under section 203 of the Income-tax Act, 1961 for Tax Deducted at Source on Salary",
        ParagraphStyle("F16Desc", parent=styles["Normal"], fontSize=9, alignment=TA_CENTER, spaceAfter=4*mm)
    ))
    story.append(HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=4*mm))

    # Part A — Employer & Employee details
    story.append(Paragraph("PART A", section_head))
    part_a = [
        [Paragraph("Name and address of the Employer (Deductor)", label_style),
         Paragraph(employer_name, bold_value)],
        [Paragraph("TAN of the Employer", label_style),
         Paragraph(employer_tan, value_style)],
        [Paragraph("PAN of the Employer", label_style),
         Paragraph(employer_tan[:5] + "1234E", value_style)],
        [Paragraph("Name of the Employee", label_style),
         Paragraph(employee_name, bold_value)],
        [Paragraph("PAN of the Employee", label_style),
         Paragraph(pan, bold_value)],
        [Paragraph("Assessment Year", label_style),
         Paragraph(assessment_year, value_style)],
        [Paragraph("Period of Employment", label_style),
         Paragraph("01/04/2025 to 31/03/2026", value_style)],
    ]
    t = Table(part_a, colWidths=[75*mm, 90*mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5*mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5*mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 3*mm),
    ]))
    story.append(t)
    story.append(Spacer(1, 6*mm))

    # Part B — Income details
    story.append(Paragraph("PART B — Details of Salary Paid and Tax Deducted", section_head))

    def money(val):
        return f"Rs. {val:,.0f}"

    income_rows = [
        ["S.No.", "Particulars", "Amount (Rs.)"],
        ["1", "Gross Salary", money(gross_salary)],
        ["", "  (a) Salary as per section 17(1)", money(gross_salary)],
        ["2", "Less: Exemption under section 10", ""],
        ["", "  (a) House Rent Allowance u/s 10(13A)", money(hra_exempt)],
        ["3", "Balance (1 - 2)", money(gross_salary - hra_exempt)],
        ["4", "Less: Standard Deduction u/s 16(ia)", money(std_deduction)],
        ["5", "Income chargeable under 'Salaries' (3 - 4)", money(gross_salary - hra_exempt - std_deduction)],
        ["6", "Add: Any other income reported", money(other_income)],
        ["7", "Gross Total Income (5 + 6)", money(gross_salary - hra_exempt - std_deduction + other_income)],
        ["8", "Deductions under Chapter VI-A", ""],
        ["", "  (a) Section 80C (PPF, ELSS, etc.)", money(sec80c)],
        ["", "  (b) Section 80D (Medical Insurance)", money(sec80d)],
        ["9", "Total Deductions (8a + 8b)", money(sec80c + sec80d)],
        ["10", "Total Taxable Income (7 - 9)", money(taxable_income)],
        ["11", "Tax on Total Income", money(tax)],
        ["12", "Health & Education Cess (4%)", money(cess)],
        ["13", "Total Tax Payable (11 + 12)", money(total_tax)],
        ["14", "Tax Deducted at Source (TDS)", money(total_tax)],
    ]

    it = Table(income_rows, colWidths=[15*mm, 100*mm, 50*mm])
    it.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2*mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2*mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 2*mm),
        ("ALIGN", (2, 0), (2, -1), "RIGHT"),
        # Highlight totals
        ("BACKGROUND", (0, -5), (-1, -5), LIGHT_BG),
        ("FONTNAME", (0, -5), (-1, -5), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), LIGHT_BG),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
    ]))
    story.append(it)
    story.append(Spacer(1, 8*mm))

    # Footer
    story.append(Paragraph(
        f"Verified — {employer_name}",
        ParagraphStyle("footer", parent=styles["Normal"], fontSize=9, alignment=TA_RIGHT)
    ))
    story.append(Paragraph(
        "This is a computer-generated Form 16 and does not require a physical signature.",
        small_style
    ))

    doc.build(story)
    print(f"  ✅ {path}")


# ─── Generate all documents ──────────────────────────────────────────────────

if __name__ == "__main__":
    print("Generating test documents...\n")

    # Aadhaar — matches the default applicant in CustomerPortal
    print("Aadhaar Card:")
    generate_aadhaar(
        filename="aadhaar_aarav_kumar.pdf",
        name="Aarav Kumar",
        dob="15/05/1990",
        gender="Male",
        address="123, MG Road",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        aadhaar_number="987654321012",
    )

    # Form 16 variants — same person, different income levels
    print("\nForm 16 documents:")

    generate_form16(
        filename="form16_aarav_720k.pdf",
        employee_name="Aarav Kumar",
        pan="ABCPK1234F",
        employer_name="TechNova Solutions Pvt. Ltd., Hinjewadi, Pune 411057",
        employer_tan="PNET12345A",
        assessment_year="2026-27",
        gross_salary=720_000,
        hra_exempt=72_000,
        std_deduction=75_000,
        sec80c=150_000,
        sec80d=25_000,
    )

    generate_form16(
        filename="form16_aarav_1500k.pdf",
        employee_name="Aarav Kumar",
        pan="ABCPK1234F",
        employer_name="Infosys Ltd., Electronics City, Bengaluru 560100",
        employer_tan="BLRI98765B",
        assessment_year="2026-27",
        gross_salary=1_500_000,
        hra_exempt=180_000,
        std_deduction=75_000,
        sec80c=150_000,
        sec80d=50_000,
        other_income=20_000,
    )

    generate_form16(
        filename="form16_aarav_3600k.pdf",
        employee_name="Aarav Kumar",
        pan="ABCPK1234F",
        employer_name="Microsoft India (R&D) Pvt. Ltd., Gachibowli, Hyderabad 500032",
        employer_tan="HYDM54321C",
        assessment_year="2026-27",
        gross_salary=3_600_000,
        hra_exempt=480_000,
        std_deduction=75_000,
        sec80c=150_000,
        sec80d=75_000,
        other_income=120_000,
    )

    print(f"\n✅ All documents generated in: {os.path.abspath(OUT_DIR)}")
