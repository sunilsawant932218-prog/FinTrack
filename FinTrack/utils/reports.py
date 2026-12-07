"""PDF (reportlab) and Excel (openpyxl) report builders for FinTrack."""
from datetime import datetime
from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .analytics import OVERALL, fmt_money

EMERALD = colors.HexColor("#059669")
NAVY = colors.HexColor("#0b1220")
SLATE = colors.HexColor("#475569")
ZEBRA = colors.HexColor("#f1f5f9")
GRID = colors.HexColor("#e2e8f0")
RED = colors.HexColor("#dc2626")


def _pdf_money(value, symbol):
    # The built-in PDF fonts have no rupee glyph, so spell it out.
    if symbol == "₹":
        return fmt_money(value, "Rs. ", indian=True)
    return fmt_money(value, symbol)


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------
def build_pdf(scope, report, user_name, symbol):
    """scope is 'month' or 'year'. Returns a BytesIO positioned at 0."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=16 * mm, bottomMargin=18 * mm,
        title=f"FinTrack {report['label']}", author="FinTrack",
    )
    base = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=base["Title"], fontName="Helvetica-Bold", fontSize=20,
                        textColor=NAVY, alignment=0, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=base["Normal"], fontSize=9.5, textColor=SLATE, spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12.5,
                        textColor=NAVY, spaceBefore=14, spaceAfter=6)
    cell = ParagraphStyle("cell", parent=base["Normal"], fontSize=8.5, leading=10.5)

    def money(v):
        return _pdf_money(v, symbol)

    def table(data, widths, right_cols=(), repeat=1, total_row=False):
        t = Table(data, colWidths=widths, repeatRows=repeat)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), EMERALD),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, GRID),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
        for c in right_cols:
            style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
        if total_row:
            style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                      ("LINEABOVE", (0, -1), (-1, -1), 0.8, NAVY)]
        t.setStyle(TableStyle(style))
        return t

    title = "Monthly Expense Report" if scope == "month" else "Annual Expense Summary"
    story = [
        Paragraph(f"FinTrack: {title}", h1),
        Paragraph(f"{escape(report['label'])} &nbsp;|&nbsp; {escape(user_name)} &nbsp;|&nbsp; "
                  f"Generated {datetime.now():%d %b %Y}", sub),
    ]

    # Summary strip
    summary = Table(
        [["Income", "Expenses", "Net savings"],
         [money(report["income"]), money(report["expense"]), money(report["savings"])]],
        colWidths=[60 * mm] * 3,
    )
    summary.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, 0), 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), SLATE),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"), ("FONTSIZE", (0, 1), (-1, 1), 14),
        ("TEXTCOLOR", (2, 1), (2, 1), EMERALD if report["savings"] >= 0 else RED),
        ("BOX", (0, 0), (-1, -1), 0.5, GRID), ("INNERGRID", (0, 0), (-1, -1), 0.25, GRID),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story += [summary]

    if scope == "year":
        story.append(Paragraph("Month by month", h2))
        rows = [["Month", "Income", "Expenses", "Savings", "Savings rate"]]
        for m in report["months"]:
            rows.append([m["label"], money(m["income"]), money(m["expense"]), money(m["savings"]),
                         f"{m['rate']:.0f}%" if m["rate"] is not None else "-"])
        rows.append(["Total", money(report["income"]), money(report["expense"]), money(report["savings"]), ""])
        story.append(table(rows, [38 * mm, 36 * mm, 36 * mm, 36 * mm, 30 * mm], right_cols=(1, 2, 3, 4), total_row=True))

    if report["categories"]:
        story.append(Paragraph("Expenses by category", h2))
        rows = [["Category", "Amount", "Share"]]
        rows += [[c["category"], money(c["total"]), f"{c['share']:.1f}%"] for c in report["categories"]]
        story.append(table(rows, [80 * mm, 50 * mm, 40 * mm], right_cols=(1, 2)))

    if scope == "month" and report.get("budgets"):
        story.append(Paragraph("Budget check", h2))
        rows = [["Budget", "Limit", "Spent", "Used"]]
        for b in report["budgets"]:
            rows.append(["Overall" if b["category"] == OVERALL else b["category"],
                         money(b["limit"]), money(b["spent"]), f"{b['pct']:.0f}%"])
        story.append(table(rows, [60 * mm, 40 * mm, 40 * mm, 30 * mm], right_cols=(1, 2, 3)))

    if scope == "month":
        story.append(Paragraph("Transaction history", h2))
        if report["transactions"]:
            rows = [["Date", "Type", "Category", "Note", "Amount"]]
            for t in report["transactions"]:
                sign = "+" if t["type"] == "income" else "-"
                rows.append([t["date"], t["type"].title(), t["category"],
                             Paragraph(escape(t["note"] or ""), cell), f"{sign}{money(t['amount'])}"])
            story.append(table(rows, [24 * mm, 20 * mm, 30 * mm, 66 * mm, 32 * mm], right_cols=(4,)))
        else:
            story.append(Paragraph("No transactions in this month.", sub))

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(SLATE)
        canvas.drawString(16 * mm, 10 * mm, "FinTrack")
        canvas.drawRightString(A4[0] - 16 * mm, 10 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    buf.seek(0)
    return buf


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------
HEADER_FILL = PatternFill("solid", fgColor="059669")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TOTAL_FONT = Font(bold=True)


def _text(ws, row, col, value):
    """Write text as a string so user input like '=SUM(A1)' is never run as a formula."""
    c = ws.cell(row=row, column=col, value=value)
    c.data_type = "s"
    return c


def _header(ws, row, labels):
    for i, label in enumerate(labels, 1):
        c = ws.cell(row=row, column=i, value=label)
        c.fill, c.font = HEADER_FILL, HEADER_FONT
        c.alignment = Alignment(horizontal="center" if i > 1 else "left")


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def build_excel(scope, report, user_name, symbol):
    num = f'"{symbol}"#,##0.00'
    wb = Workbook()

    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = f"FinTrack: {'Monthly' if scope == 'month' else 'Annual'} report"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"{report['label']} for {user_name}"
    ws.append([])
    _header(ws, 4, ["Measure", "Amount"])
    for i, (label, val) in enumerate(
        [("Income", report["income"]), ("Expenses", report["expense"]), ("Net savings", report["savings"])], 5
    ):
        ws.cell(row=i, column=1, value=label)
        c = ws.cell(row=i, column=2, value=round(val, 2))
        c.number_format = num
    _widths(ws, [28, 18])

    if scope == "year":
        ms = wb.create_sheet("Monthly summary")
        _header(ms, 1, ["Month", "Income", "Expenses", "Savings", "Savings rate"])
        for r, m in enumerate(report["months"], 2):
            ms.cell(row=r, column=1, value=m["label"])
            for col, key in ((2, "income"), (3, "expense"), (4, "savings")):
                ms.cell(row=r, column=col, value=round(m[key], 2)).number_format = num
            rate = ms.cell(row=r, column=5, value=(m["rate"] / 100) if m["rate"] is not None else None)
            rate.number_format = "0%"
        last = len(report["months"]) + 2
        ms.cell(row=last, column=1, value="Total").font = TOTAL_FONT
        for col, letter in ((2, "B"), (3, "C"), (4, "D")):
            c = ms.cell(row=last, column=col, value=f"=SUM({letter}2:{letter}{last - 1})")
            c.number_format, c.font = num, TOTAL_FONT
        ms.freeze_panes = "A2"
        _widths(ms, [16, 16, 16, 16, 14])

    cs = wb.create_sheet("Categories")
    _header(cs, 1, ["Category", "Amount", "Share"])
    for r, c in enumerate(report["categories"], 2):
        _text(cs, r, 1, c["category"])
        cs.cell(row=r, column=2, value=round(c["total"], 2)).number_format = num
        cs.cell(row=r, column=3, value=c["share"] / 100).number_format = "0.0%"
    cs.freeze_panes = "A2"
    _widths(cs, [22, 18, 12])

    ts = wb.create_sheet("Transactions")
    _header(ts, 1, ["Date", "Type", "Category", "Note", "Amount"])
    for r, t in enumerate(report["transactions"], 2):
        ts.cell(row=r, column=1, value=datetime.strptime(t["date"], "%Y-%m-%d")).number_format = "dd mmm yyyy"
        ts.cell(row=r, column=2, value=t["type"].title())
        _text(ts, r, 3, t["category"])
        _text(ts, r, 4, t["note"] or "")
        amt = t["amount"] if t["type"] == "income" else -t["amount"]
        ts.cell(row=r, column=5, value=round(amt, 2)).number_format = num
    ts.freeze_panes = "A2"
    ts.auto_filter.ref = f"A1:E{max(2, len(report['transactions']) + 1)}"
    _widths(ts, [14, 11, 18, 44, 16])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
