"""Creates CSV, Excel and PDF files."""
import csv
import datetime
import io
import os
import re
import subprocess
import sys
from decimal import Decimal
from xml.sax.saxutils import escape

# Families of fonts with accents and the euro sign: macOS, then those of Linux. Text, bold, italic, bold italic, code.
FONTS = [["/System/Library/Fonts/Supplemental/" + f + ".ttf" for f in ("Arial", "Arial Bold", "Arial Italic", "Arial Bold Italic", "Courier New")]]
FONTS += [[f"{folder}/{f}.ttf".replace("-.", ".") for f in (f"{n}Sans-{r}", f"{n}Sans-Bold", f"{n}Sans-{i}", f"{n}Sans-Bold{i}", f"{n}{m}")]
          for folder, n, r, i, m in [
              *((f, "Liberation", "Regular", "Italic", "Mono-Regular") for f in (
                  "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/liberation",
                  "/usr/share/fonts/liberation-sans", "/usr/share/fonts/liberation-fonts", "/usr/share/fonts/truetype")),
              *((f, "DejaVu", "", "Oblique", "SansMono") for f in (
                  "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF", "/usr/share/fonts/dejavu", "/usr/share/fonts/dejavu-sans-fonts",
                  "/usr/share/fonts/truetype"))]]
ACCENT = "#1f4e79"


REGION = None  # "us", "uk" or "eu", found once; "region" in the settings takes priority
DATES = {"us": "%m/%d/%Y", "uk": "%d/%m/%Y", "eu": "%d/%m/%Y"}


def region():
    """How this computer writes figures: us 1,234.50 and 12/31/2026, uk 1,234.50 and 31/12/2026, eu 1 234,50."""
    global REGION
    if REGION is None:
        try:
            locale = next((v for v in map(os.environ.get, ("LC_ALL", "LC_NUMERIC", "LANG")) if v), "") if sys.platform != "darwin" else \
                subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True,
                                    timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            locale = ""
        m = re.search(r"rg=([a-z]{2})", locale) or re.search(r"_([A-Za-z]{2})\b", locale)
        country = m[1].upper() if m else ""
        REGION = "us" if country == "US" else "uk" if country in ("GB", "IE", "AU", "NZ", "IN", "SG", "MT") else "eu"
    return REGION


def figure(v, places=None):
    """1234.5 -> '1 234,50' (with non-breaking spaces) or '1,234.50'."""
    if places is None:
        places = max(2, -v.normalize().as_tuple().exponent) if isinstance(v, Decimal) and v != v.to_integral() else \
            0 if v == int(v) else 2
    t = f"{v:,.{places}f}"
    return t.replace(",", "\u00a0").replace(".", ",") if region() == "eu" else t


def column_places(rows, i):
    """Decimals shown for a whole column: None when it holds no numbers."""
    numbers = [r[i] for r in rows if isinstance(r[i], (int, float, Decimal)) and not isinstance(r[i], bool)]
    if not numbers:
        return None
    if all(v == int(v) for v in numbers) and not any(isinstance(v, Decimal) and v.as_tuple().exponent < 0 for v in numbers):
        return 0
    exact = [-v.normalize().as_tuple().exponent for v in numbers if isinstance(v, Decimal)]
    return min(6, max([2, *exact]))


def to_csv(names, rows):
    """For the spreadsheets of this region: '1234,50;' or '1234.50,', accents recognized."""
    mark = "," if region() == "eu" else "."
    def cell(v):
        if v is None:
            return ""
        if isinstance(v, float):
            return f"{v:.6f}".rstrip("0").rstrip(".").replace(".", mark)
        if isinstance(v, Decimal):
            return f"{v:f}".replace(".", mark)
        if isinstance(v, datetime.date):
            return v.strftime(DATES[region()])
        text = str(v)
        return "'" + text if text[:1] in "=@" and text else text  # never run as a formula by a spreadsheet
    out = io.StringIO(newline="")
    w = csv.writer(out, delimiter=";" if mark == "," else ",")
    w.writerow([cell(n) for n in names])
    w.writerows([cell(v) for v in r] for r in rows)
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(tables):
    """One sheet for each (title, column names, rows)."""
    import xlsxwriter
    out = io.BytesIO()
    book = xlsxwriter.Workbook(out, {"in_memory": True})
    used = set()
    for title, names, rows in tables:
        name = base = re.sub(r"[\[\]:*?/\\']", " ", title).strip()[:28] or "Result"
        n = 2
        while name.lower() in used:
            name, n = f"{base} {n}", n + 1
        used.add(name.lower())
        fill_sheet(book, book.add_worksheet(name), names, rows)
    book.close()
    return out.getvalue()


def fill_sheet(book, sheet, names, rows):
    head = book.add_format({"bold": True, "bg_color": "#DCE6F1", "bottom": 1})
    for i, name in enumerate(names):
        sheet.write_string(0, i, str(name), head)
        places = column_places(rows, i)
        number = book.add_format({"num_format": "0" if not places else "#,##0." + "0" * places})
        date = book.add_format({"num_format": "mm/dd/yyyy" if region() == "us" else "dd/mm/yyyy"})
        width = len(str(name))
        for n, r in enumerate(rows, 1):
            v = r[i]
            if v is None:
                continue
            if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
                sheet.write_number(n, i, v, number)
                width = max(width, len(figure(v, places or 0)))
            elif isinstance(v, datetime.date):
                sheet.write_datetime(n, i, v if isinstance(v, datetime.datetime)
                                     else datetime.datetime(v.year, v.month, v.day), date)
                width = max(width, 10)
            else:
                sheet.write_string(n, i, str(v))
                width = max(width, len(str(v)))
        sheet.set_column(i, i, min(60, width + 3))
    sheet.freeze_panes(1, 0)
    if rows:
        sheet.autofilter(0, 0, len(rows), len(names) - 1)


def markdown_table(names, rows):
    """A calculation result as a Markdown table, with the figures of this region."""
    places = [column_places(rows, i) for i in range(len(names))]

    def cell(v, p):
        if v is None:
            return ""
        if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
            return figure(v, p)
        if isinstance(v, datetime.date):
            return v.strftime(DATES[region()])
        return re.sub(r"([\\|*_`\[\]<>])", r"\\\1", " ".join(str(v).split()))
    lines = ["| " + " | ".join(cell(str(n), None) for n in names) + " |",
             "|" + "|".join("---" if p is None else "---:" for p in places) + "|"]
    return "\n".join(lines + ["| " + " | ".join(cell(v, p) for v, p in zip(r, places)) + " |" for r in rows])


def to_pdf(markdown):
    """Lays out Markdown on A4 pages. Returns (bytes, number of pages)."""
    from markdown_it import MarkdownIt
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (CondPageBreak, HRFlowable, ListFlowable, ListItem, Paragraph, Preformatted,
                                    SimpleDocTemplate, Spacer, Table, TableStyle)
    if "Text" not in pdfmetrics.getRegisteredFontNames():
        files = next((f for f in FONTS if all(map(os.path.exists, f))), ["Vera.ttf", "VeraBd.ttf", "VeraIt.ttf", "VeraBI.ttf", "Vera.ttf"])
        for name, file in zip(("Text", "Text-B", "Text-I", "Text-BI", "Code"), files, strict=True):  # Vera comes with reportlab
            pdfmetrics.registerFont(TTFont(name, file))
        pdfmetrics.registerFontFamily("Text", normal="Text", bold="Text-B", italic="Text-I", boldItalic="Text-BI")
    glyphs = pdfmetrics.getFont("Text").face.charToGlyph
    markdown = markdown.replace(" ", " ").replace("‑", "-")
    markdown = "".join(c for c in markdown if c in "\n\t" or ord(c) in glyphs)  # e.g. emojis

    body = ParagraphStyle("body", fontName="Text", fontSize=10.5, leading=15, spaceAfter=7)
    cell = ParagraphStyle("cell", parent=body, fontSize=9.5, leading=12.5, spaceAfter=0)
    quote = ParagraphStyle("quote", parent=body, leftIndent=12, textColor=colors.HexColor("#555555"))
    code = ParagraphStyle("code", fontName="Code", fontSize=8.5, leading=11, backColor=colors.HexColor("#f4f4f4"),
                          borderPadding=5, spaceBefore=6, spaceAfter=10)
    heads = {n: ParagraphStyle(f"h{n}", parent=body, fontName="Text-B", fontSize=s, leading=s * 1.3,
                               textColor=colors.HexColor(ACCENT), spaceBefore=b, spaceAfter=a)
             for n, s, b, a in ((1, 19, 0, 10), (2, 14, 12, 6), (3, 11.5, 9, 4))}
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=20 * mm,
                            bottomMargin=20 * mm, title="Document", author="")

    def inline(token):
        out = []
        for t in token.children or []:
            if t.type in ("text", "html_inline", "image"):
                out.append(escape(t.content))
            elif t.type in ("softbreak", "hardbreak"):
                out.append("<br/>")
            elif t.type == "code_inline":
                out.append(f'<font name="Code">{escape(t.content)}</font>')
            elif t.type in ("strong_open", "em_open", "s_open", "strong_close", "em_close", "s_close"):
                tag = {"strong": "b", "em": "i", "s": "strike"}[t.type.split("_")[0]]
                out.append(f"<{'/' if t.type.endswith('close') else ''}{tag}>")
        return "".join(out)

    def table(tokens):
        rows, styles = [], []
        for t in tokens:
            if t.type == "tr_open":
                rows.append([])
            elif t.type in ("th_open", "td_open"):
                align = {"right": TA_RIGHT, "center": TA_CENTER}.get(str(t.attrGet("style") or "").split(":")[-1], 0)
                style = ParagraphStyle("c", parent=cell, alignment=align, fontName="Text-B" if t.type == "th_open" else "Text")
            elif t.type == "inline":
                rows[-1].append((inline(t), style, t.content))
        n = len(rows[0])
        widths = [max(pdfmetrics.stringWidth(r[i][2], "Text-B", 9.5) for r in rows) + 14 for i in range(n)]
        if sum(widths) > doc.width:  # share the page: short columns keep their size
            fair = doc.width / n
            small = sum(w for w in widths if w <= fair)
            big = sum(w for w in widths if w > fair)
            widths = [w if w <= fair else w * (doc.width - small) / big for w in widths]
        else:
            widths = [w * min(doc.width / sum(widths), 1.6) for w in widths]
        styles = [("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor(ACCENT)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eaf0f6")),
                  ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#cccccc")),
                  ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
        return Table([[Paragraph(h, s) for h, s, _ in r] for r in rows], widths, repeatRows=1, hAlign="LEFT",
                     style=TableStyle(styles), spaceBefore=4, spaceAfter=10)

    def end(tokens, i):
        """Index of the token that closes tokens[i]."""
        return next(j for j in range(i + 1, len(tokens)) if tokens[j].level == tokens[i].level
                    and tokens[j].type == tokens[i].type.replace("_open", "_close"))

    def build(tokens, style=body):
        out, i = [], 0
        while i < len(tokens):
            t = tokens[i]
            if t.type == "heading_open":
                text = inline(tokens[i + 1])
                if t.tag == "h1" and doc.title == "Document":
                    doc.title = tokens[i + 1].content
                out += [CondPageBreak(35 * mm), Paragraph(text, heads[min(3, int(t.tag[1]))])]
                i += 2
            elif t.type == "paragraph_open":
                out.append(Paragraph(inline(tokens[i + 1]), style))
                i += 2
            elif t.type in ("bullet_list_open", "ordered_list_open"):
                last, items, j = end(tokens, i), [], i + 1
                while j < last:
                    k = end(tokens, j)
                    tight = ParagraphStyle("item", parent=style, spaceAfter=3)
                    items.append(ListItem(build(tokens[j + 1:k], tight) or [Spacer(1, 1)]))
                    j = k + 1
                ordered = t.type.startswith("ordered")
                out.append(ListFlowable(items, bulletType="1" if ordered else "bullet", leftIndent=16,
                                        bulletFontName="Text", bulletFontSize=10.5 if ordered else 12,
                                        bulletFormat="%s." if ordered else None,
                                        start=int(t.attrGet("start") or 1) if ordered else "•"))
                out.append(Spacer(1, 5))
                i = last
            elif t.type == "table_open":
                last = end(tokens, i)
                out.append(table(tokens[i + 1:last]))
                i = last
            elif t.type == "blockquote_open":
                last = end(tokens, i)
                out += build(tokens[i + 1:last], quote)
                i = last
            elif t.type in ("fence", "code_block"):
                lines = [l[k:k + 92] for l in t.content.rstrip().expandtabs(4).split("\n") for k in range(0, max(1, len(l)), 92)]
                out.append(Preformatted("\n".join(lines), code))
            elif t.type == "hr":
                out.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#bbbbbb"), spaceBefore=6,
                                      spaceAfter=10))
            elif t.type == "html_block":
                out.append(Paragraph(escape(t.content), style))
            i += 1
        return out

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Text", 8)
        canvas.setFillColor(colors.HexColor("#888888"))
        canvas.drawRightString(A4[0] - 20 * mm, 11 * mm, f"Page {d.page}")
        canvas.restoreState()

    story = build(MarkdownIt("commonmark").enable(["table", "strikethrough"]).parse(markdown))
    doc.build(story or [Spacer(1, 1)], onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue(), doc.page
