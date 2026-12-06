"""PDF payslip generation with ReportLab (FR-04)."""
from io import BytesIO

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

BRAND = colors.HexColor("#4f46e5")
INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#64748b")
LINE = colors.HexColor("#e2e8f0")
SOFT = colors.HexColor("#eef2ff")


def money(v):
    return f"{settings.CURRENCY} {float(v):,.2f}"


def render_payslip_pdf(record):
    """Return PDF bytes for a PayrollRecord."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"Payslip {record.period_label}")
    ss = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=ss["Title"], textColor=colors.white, fontSize=18, alignment=0, leading=22)
    sub = ParagraphStyle("s", parent=ss["Normal"], textColor=colors.HexColor("#c7d2fe"), fontSize=9)
    label = ParagraphStyle("l", parent=ss["Normal"], textColor=MUTED, fontSize=8, leading=10)
    val = ParagraphStyle("v", parent=ss["Normal"], textColor=INK, fontSize=10, leading=13, fontName="Helvetica-Bold")
    small = ParagraphStyle("sm", parent=ss["Normal"], textColor=MUTED, fontSize=8, leading=11)

    emp = record.employee
    width = A4[0] - 36 * mm

    header = Table(
        [[Paragraph(settings.COMPANY_NAME, h), Paragraph(f"<b>PAYSLIP</b><br/>{record.period_label}", ParagraphStyle(
            "r", parent=sub, alignment=2, fontSize=11, textColor=colors.white, leading=15))],
         [Paragraph("AI-Powered Employee Management System", sub), ""]],
        colWidths=[width * 0.62, width * 0.38],
    )
    header.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND),
        ("LEFTPADDING", (0, 0), (-1, -1), 14), ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, 0), 14), ("BOTTOMPADDING", (0, -1), (-1, -1), 14),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("SPAN", (1, 0), (1, 1)),
    ]))

    def cell(l, v):
        return [Paragraph(l.upper(), label), Paragraph(str(v), val)]

    info_rows = [
        [cell("Employee", emp.get_full_name()), cell("Employee ID", emp.employee_code)],
        [cell("Designation", emp.designation), cell("Department", emp.department.name)],
        [cell("CNIC", emp.cnic), cell("Salary Grade", emp.salary_grade)],
        [cell("Absent Days", record.absent_days),
         cell("Processed On", record.processed_at.strftime("%d %b %Y") if record.processed_at else "-")],
    ]
    info = Table([[Table([[a[0]], [a[1]]]), Table([[b[0]], [b[1]]])] for a, b in info_rows],
                 colWidths=[width / 2, width / 2])
    info.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -2), 0.5, LINE), ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    earnings = Table(
        [["Earnings", "Amount", "Deductions", "Amount"],
         ["Basic Salary", money(record.basic_salary), f"Absence ({record.absent_days} day(s))", money(record.deductions)],
         ["Allowances", money(record.allowances), "", ""],
         ["Gross Earnings", money(record.basic_salary + record.allowances), "Total Deductions", money(record.deductions)]],
        colWidths=[width * 0.3, width * 0.2, width * 0.3, width * 0.2],
    )
    earnings.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SOFT), ("TEXTCOLOR", (0, 0), (-1, 0), BRAND),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9.5), ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LINEBEFORE", (2, 0), (2, -1), 0.5, LINE),
    ]))

    net = Table([["NET SALARY", money(record.net_salary)]], colWidths=[width * 0.6, width * 0.4])
    net.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), INK), ("TEXTCOLOR", (0, 0), (-1, -1), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 13),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12), ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
    ]))

    story = [
        header, Spacer(1, 14), info, Spacer(1, 16), earnings, Spacer(1, 14), net, Spacer(1, 18),
        Paragraph("Net Salary = Basic Salary + Allowances − Absence Deductions (Basic ÷ 30 × absent days).", small),
        Paragraph(f"Record #{record.pk}{' (amendment of #' + str(record.supersedes_id) + ')' if record.supersedes_id else ''}"
                  " · This is a system-generated payslip and does not require a signature.", small),
    ]
    doc.build(story)
    return buf.getvalue()
