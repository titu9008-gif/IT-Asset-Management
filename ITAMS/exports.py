"""Excel (.xlsx) and PDF exports of the report sections produced by ITAMS.reports."""
import io
import re
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Frame, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

from .reports import CURRENCY, format_cell

BRAND = '4F46E5'
FORMULA_STARTS = ('=', '+', '-', '@', '\t', '\r')
WIDE_COLUMNS = 9  # tables with this many columns or more are printed on sideways A4 pages


# ------------------------------------------------------------------ Excel
def _sheet_title(title, used):
    base = re.sub(r'[\[\]:*?/\\]', ' ', title).strip()[:31] or 'Sheet'
    name, n = base, 2
    while name.lower() in used:
        suffix = f' ({n})'
        name, n = base[:31 - len(suffix)] + suffix, n + 1
    used.add(name.lower())
    return name


def _pdf_text(text):
    """The PDF's built-in font has no taka sign (it would print an empty box), so the PDF writes 'Tk '."""
    return text.replace(CURRENCY, 'Tk ')


def _put(cell, value):
    """Write one value. Text is always stored as text, so a name such as '=1+1' can never run as a formula."""
    if isinstance(value, Decimal):
        cell.value, cell.number_format = float(value), f'"{CURRENCY}"#,##0.00'
    elif isinstance(value, datetime):
        cell.value, cell.number_format = value.replace(tzinfo=None), 'yyyy-mm-dd hh:mm'
    elif isinstance(value, date):
        cell.value, cell.number_format = value, 'yyyy-mm-dd'
    elif isinstance(value, str):
        cell.value = value
        if value.startswith(FORMULA_STARTS):
            cell.data_type = 's'
    else:
        cell.value = value


def build_xlsx(report, sections):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Summary'
    used = {'summary'}
    ws['A1'] = 'ITAMS report'
    ws['A1'].font = Font(bold=True, size=16, color=BRAND)
    ws['A2'], ws['B2'] = 'Generated', report['generated'].strftime('%Y-%m-%d %H:%M')
    ws['A3'], ws['B3'] = 'Filters', report['filter_text']
    ws['A5'] = 'Key figures'
    ws['A5'].font = Font(bold=True)
    for i, k in enumerate(report['kpis'], start=6):
        ws.cell(i, 1, k['label'])
        _put(ws.cell(i, 2), k['value'])
    ws.column_dimensions['A'].width, ws.column_dimensions['B'].width = 30, 40
    head_fill, thin = PatternFill('solid', fgColor=BRAND), Side(style='thin', color='D0D5DD')
    for sec in sections:
        sh = wb.create_sheet(_sheet_title(sec.title, used))
        sh.append(sec.headers)
        for c in sh[1]:
            c.font, c.fill = Font(bold=True, color='FFFFFF'), head_fill
            c.alignment = Alignment(vertical='center', wrap_text=True)
        for r in sec.rows:
            sh.append([None] * len(sec.headers))
            for j, v in enumerate(r['cells'], start=1):
                _put(sh.cell(sh.max_row, j), v)
        if sec.totals:
            sh.append([None] * len(sec.headers))
            for j, v in enumerate(sec.totals, start=1):
                c = sh.cell(sh.max_row, j)
                _put(c, v)
                c.font, c.border = Font(bold=True), Border(top=thin)
        for j, h in enumerate(sec.headers, start=1):
            longest = max([len(str(h))] + [len(format_cell(r['cells'][j - 1])) for r in sec.rows[:200]])
            sh.column_dimensions[get_column_letter(j)].width = min(max(longest + 2, 10), 48)
        sh.freeze_panes = 'A2'
        if sec.rows:
            sh.auto_filter.ref = f'A1:{get_column_letter(len(sec.headers))}{1 + len(sec.rows)}'
    for sheet in wb.worksheets:
        _a4_print_setup(sheet, wide=sheet.max_column >= WIDE_COLUMNS)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _a4_print_setup(sheet, wide):
    """Print on A4, every column on one page width, header row repeated on each printed page."""
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.orientation = 'landscape' if wide else 'portrait'
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0  # as many pages tall as needed
    sheet.page_margins.left = sheet.page_margins.right = 0.4
    sheet.page_margins.top = sheet.page_margins.bottom = 0.6
    sheet.print_options.horizontalCentered = True
    if sheet.title != 'Summary':
        sheet.print_title_rows = '1:1'
    sheet.oddFooter.center.text = 'Page &P of &N'


# ------------------------------------------------------------------ PDF
def build_pdf(report, sections):
    buf = io.BytesIO()
    margin = 12 * mm
    doc = BaseDocTemplate(buf, pagesize=A4, title='ITAMS report', author='ITAMS')
    page = {'portrait': A4, 'landscape': landscape(A4)}
    widths_by = {k: v[0] - 2 * margin for k, v in page.items()}

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont('Helvetica', 7.5)
        canvas.setFillColor(colors.HexColor('#64748b'))
        canvas.drawString(margin, 8 * mm, 'ITAMS · IT Asset Management System')
        canvas.drawRightString(canvas._pagesize[0] - margin, 8 * mm, f'Page {d.page}')
        canvas.restoreState()

    def is_wide(sec):
        return len(sec.headers) >= WIDE_COLUMNS

    # A4 upright for everything, except very wide tables, which get sideways A4 pages.
    current = 'landscape' if sections and is_wide(sections[0]) else 'portrait'
    order = [current] + [k for k in page if k != current]
    doc.addPageTemplates([PageTemplate(id=k, pagesize=page[k], onPage=footer,
                                       frames=[Frame(margin, 14 * mm, page[k][0] - 2 * margin, page[k][1] - 28 * mm, id=k, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)])
                          for k in order])
    width = widths_by[current]
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle('h1', parent=ss['Title'], alignment=0, textColor=colors.HexColor('#' + BRAND), fontSize=20)
    h2 = ParagraphStyle('h2', parent=ss['Heading2'], textColor=colors.HexColor('#0f172a'), spaceBefore=14, spaceAfter=4, fontSize=13, keepWithNext=1)
    small = ParagraphStyle('small', parent=ss['Normal'], fontSize=8, textColor=colors.HexColor('#64748b'))
    note = ParagraphStyle('note', parent=small, keepWithNext=1)
    cell = ParagraphStyle('cell', parent=ss['Normal'], fontSize=7.5, leading=9)
    cell_r = ParagraphStyle('cell_r', parent=cell, alignment=2)
    head = ParagraphStyle('head', parent=cell, textColor=colors.white, fontName='Helvetica-Bold')
    head_r = ParagraphStyle('head_r', parent=head, alignment=2)
    bold = ParagraphStyle('bold', parent=cell, fontName='Helvetica-Bold')
    bold_r = ParagraphStyle('bold_r', parent=bold, alignment=2)

    def p(value, style):
        return Paragraph(escape(_pdf_text(format_cell(value))), style)

    story = [Paragraph('ITAMS report', h1),
             Paragraph(f"Generated {report['generated']:%Y-%m-%d %H:%M} · {escape(report['filter_text'])}", small), Spacer(1, 6)]
    kp = [[Paragraph(f"<font size=7 color='#64748b'>{escape(k['label'])}</font><br/><b>{escape(_pdf_text(str(k['value'])))}</b>", cell) for k in report['kpis'][i:i + 4]]
          for i in range(0, len(report['kpis']), 4)]
    kt = Table(kp, colWidths=[width / 4] * 4)
    kt.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), .5, colors.HexColor('#e5e9f2')), ('INNERGRID', (0, 0), (-1, -1), .5, colors.HexColor('#e5e9f2')),
                            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')), ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]))
    story.append(kt)
    for sec in sections:
        wanted = 'landscape' if is_wide(sec) else 'portrait'
        if wanted != current:
            story += [NextPageTemplate(wanted), PageBreak()]
            current = wanted
        width = widths_by[current]
        story.append(Paragraph(escape(sec.title), h2))
        if sec.note:
            story.append(Paragraph(escape(sec.note), note))
        if not sec.rows:
            story += [Spacer(1, 3), Paragraph('No records.', cell)]
            continue
        n = len(sec.headers)
        def longest(j):
            lens = [len(format_cell(r['cells'][j])) for r in sec.rows[:150]]
            if sec.totals and sec.totals[j] is not None:
                lens.append(len(format_cell(sec.totals[j])))
            return max(lens, default=0)
        weights = [min(max(len(str(h)), longest(j), 6), 38) * 1.15 + 3 for j, h in enumerate(sec.headers)]
        widths = [width * w / sum(weights) for w in weights]
        data = [[Paragraph(escape(h), head_r if j in sec.numeric else head) for j, h in enumerate(sec.headers)]]
        for r in sec.rows:
            data.append([p(v, cell_r if j in sec.numeric else cell) for j, v in enumerate(r['cells'])])
        if sec.totals:
            data.append([p(v, bold_r if j in sec.numeric else bold) if v is not None else '' for j, v in enumerate(sec.totals)])
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#' + BRAND)), ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                 ('LINEBELOW', (0, 0), (-1, -1), .25, colors.HexColor('#e5e9f2')), ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                 ('LEFTPADDING', (0, 0), (-1, -1), 4), ('RIGHTPADDING', (0, 0), (-1, -1), 4)]
        for i, r in enumerate(sec.rows, start=1):
            if r['css'] == 'danger-row':
                style.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#fef2f2')))
            elif r['css'] == 'warn-row':
                style.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#fffbeb')))
            elif i % 2 == 0:
                style.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#f8fafc')))
        if sec.totals:
            style.append(('LINEABOVE', (0, -1), (-1, -1), .8, colors.HexColor('#94a3b8')))
        t.setStyle(TableStyle(style))
        story.append(t)

    doc.build(story)
    return buf.getvalue()
