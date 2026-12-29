"""Excel and Word files."""
from datetime import datetime
from io import BytesIO

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

import summary
from rules import AC_NAMES, STAGES_HINDI, TOPICS, district_of, hindi, last_submit, zone_of

COLUMNS = ["विषय", "विधानसभा क्षेत्र", "स्थिति", "शीर्षक", "विवरण", "टिप्पणियाँ"]


def _num(s):
    return "" if s is None else f"{s:+d}" if s else "0"


def topic_rows(form, topics=None):
    for i, a in enumerate(form["answers"]):
        if topics is not None and i not in topics:
            continue
        if a["none"]:
            acs, score, title, details = "", "", "", "बताने योग्य कुछ नहीं"
        else:
            every = len(a["acs"]) == len(form["acs"]) and form["district"] == form["whole"]
            acs = "सभी" if every else ", ".join(AC_NAMES[n] for n in a["acs"])
            score, title, details = a["score"], a["title"], a["details"]
        remarks = "; ".join(f"{who}: {t}" for who, t in form["remarks"].get(str(i), {}).items() if t)
        yield [TOPICS[i], acs, score, title, details, remarks]


def submitted(form):
    """Who sent the form and when, in the form's own words."""
    h = last_submit(form["history"])
    return (h["user_id"], datetime.fromisoformat(h["at"]).strftime("%d-%m-%Y %H:%M")) if h else ("", "")


def stage_name(form, report=None):
    """In a report, a form that is not final yet says so."""
    return STAGES_HINDI[form["stage"]] + (" (समीक्षाधीन)" if report and form["stage"] != "approved" else "")


def make_report(forms, districts, title, whole=False, ac=None, checked=None):
    """What a report adds to the forms: a title, the written summary of each, and for a division, the state or a shared
    district one for all. `checked` is the summary that a person approved, if there is one."""
    texts, topics = {}, None
    for f in forms:
        if ac:
            topics, text = summary.constituency(f["answers"], ac)
        else:
            text = summary.one(f["answers"])
        texts[f["district"]] = text
    return {"title": title, "whole": [checked] if checked else summary.many(forms, districts) if whole else summary.district(forms, districts) if len(districts) > 1 and not ac else None, "texts": texts, "topics": topics,
            "districts": districts, "ac": ac}


def _overview(forms, report):
    """A line for each district: name, zone, average, stage, summary. Districts without a report too."""
    by = {f["district"]: f for f in forms}
    if report["whole"]:
        yield [report["title"], "", _average(summary.by_district(forms)), "", report["whole"]]
    for d in report["districts"]:
        f = by.get(d)
        if f:
            yield [report["title"] if report["ac"] else hindi(d), hindi(zone_of(d)), _average([f], report["topics"]), stage_name(f, report), report["texts"][d]]
        else:
            yield [hindi(d), hindi(zone_of(d)), "", "रिपोर्ट नहीं", []]


def _average(forms, topics=None):
    a = summary.average(forms, topics)
    return "" if a is None else round(a, 1)


def _style(sheet, widths):
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0F2D66")
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text such as "=1+1" stays text, never a formula
    for letter, width in zip("ABCDEFGHIJKL", widths):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"


def to_excel(forms, period, report=None):
    book = Workbook()
    sheet = book.active
    if report:
        sheet.title = "सारांश"
        sheet.append(["क्षेत्र", "ज़ोन", "औसत", "चरण", "सारांश"])
        for *row, text in _overview(forms, report):
            sheet.append([*row, summary.plain(text)])
        _style(sheet, (26, 14, 10, 26, 120))
        sheet = book.create_sheet()
    sheet.title = "रिपोर्ट"
    sheet.append(["ज़िला", "ज़ोन", "अवधि", "चरण", "किसने जमा किया", "जमा करने का समय"] + COLUMNS)
    for f in forms:
        for row in topic_rows(f, report and report["topics"]):
            sheet.append([hindi(f["district"]), hindi(zone_of(f["district"])), period, stage_name(f, report), *submitted(f)] + row)
    _style(sheet, (15, 12, 14, 26 if report else 16, 15, 18, 34, 34, 10, 34, 55, 40))
    sheet.auto_filter.ref = sheet.dimensions
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _bold(run):
    run.bold = run.font.cs_bold = True  # the second one is for Hindi letters


def _table(doc, heads, rows):
    table = doc.add_table(rows=1, cols=len(heads))
    table.style = "Table Grid"
    for cell, title in zip(table.rows[0].cells, heads):
        _bold(cell.paragraphs[0].add_run(title))
    for row in rows:
        for cell, value in zip(table.add_row().cells, row):
            cell.text = _num(value) if isinstance(value, int) else str(value or "")


def _text(doc, pieces):
    paragraph = doc.add_paragraph()
    for n, piece in enumerate(pieces):
        run = paragraph.add_run(piece)
        if n % 2:
            _bold(run)
        run.font.size = Pt(11)
        size = OxmlElement("w:szCs")  # the size of Hindi letters, in half points
        size.set(qn("w:val"), "22")
        run._element.rPr.find(qn("w:sz")).addnext(size)


def to_word(forms, period, report=None):
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    doc.styles["Normal"].font.name = "Arial"
    doc.styles["Normal"].element.rPr.rFonts.set(qn("w:cs"), "Nirmala UI")  # Hindi letters
    doc.styles["Normal"].font.size = Pt(9)
    if report and report["whole"]:
        doc.add_heading(f"{report['title']} रिपोर्ट", 1)
        doc.add_paragraph(f"अवधि: {period}")
        _text(doc, report["whole"])
        _table(doc, ["ज़िला", "ज़ोन", "औसत", "चरण"], [[name, zone, a if a == "" else summary.signed(a, 1), stage]
                                                 for name, zone, a, stage, _ in list(_overview(forms, report))[1:]])
    for n, f in enumerate(forms):
        if n or report and report["whole"]:
            doc.add_page_break()
        doc.add_heading(f"{report['title']} रिपोर्ट" if report and not report["whole"] and (report["ac"] or f["district"] == district_of(f["district"])) else f"{hindi(f['district'])} ज़िला {'रिपोर्ट' if report else 'फॉर्म'}", 1)
        doc.add_paragraph(f"अवधि: {period}। " + (f"ज़िला: {hindi(f['district'])}। " if report and report["ac"] else "")
                          + f"ज़ोन: {hindi(zone_of(f['district']))}। चरण: {stage_name(f, report)}। "
                          + ("जमा: {}, {}।".format(*submitted(f)) if last_submit(f["history"]) else ""))
        if report:
            _text(doc, report["texts"][f["district"]])
        rows = list(topic_rows(f, report and report["topics"]))
        if rows:
            _table(doc, COLUMNS, rows)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()
