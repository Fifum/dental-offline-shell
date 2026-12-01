"""A minimal .xlsx writer (no extra libraries): one sheet, a bold header row, numbers stay numbers.

Cells that look like money or counts on the screen («12 500 ₽», «37%», «2,5 мм») are written as numbers so
Excel can sum them; everything else is text.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from xml.sax.saxutils import escape

_NUM = re.compile(r"^-?[\d\s  ]+(?:[.,]\d+)?$")


def _number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v or "").strip()
    s = re.sub(r"\s*(₽|руб\.?|%|шт\.?|мм)$", "", s)
    if s and _NUM.match(s) and re.search(r"\d", s):
        s = re.sub(r"[\s  ]", "", s).replace(",", ".")
        if len(s.replace("-", "").split(".")[0]) >= 10 or (s.startswith("0") and len(s) > 1 and not s.startswith("0.")):
            return None  # phone numbers, INN, codes with leading zeros — keep as text
        try:
            return float(s) if "." in s else int(s)
        except ValueError:
            return None
    return None


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref, v, style=0):
    n = _number(v)
    st = f' s="{style}"' if style else ""
    if n is not None and style == 0:
        return f'<c r="{ref}"><v>{n}</v></c>'
    text = escape(str(v if v is not None else "")).replace("\n", "&#10;")
    return f'<c r="{ref}" t="inlineStr"{st}><is><t xml:space="preserve">{text}</t></is></c>'


def build(title: str, headers: list, rows: list) -> bytes:
    headers = [str(h) for h in headers][:200]
    rows = [list(r)[:200] for r in rows][:100000]
    ncol = max([len(headers)] + [len(r) for r in rows] + [1])
    widths = [min(60, max([len(str(headers[i])) if i < len(headers) else 0] + [len(str(r[i])) for r in rows if i < len(r)] + [6]) + 2)
              for i in range(ncol)]
    out_rows = []
    if headers:
        out_rows.append('<row r="1">' + "".join(_cell(f"{_col(i)}1", h, 1) for i, h in enumerate(headers)) + "</row>")
    off = 2 if headers else 1
    for j, r in enumerate(rows):
        out_rows.append(f'<row r="{j + off}">' + "".join(_cell(f"{_col(i)}{j + off}", v) for i, v in enumerate(r)) + "</row>")
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             + ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' if headers else "")
             + f"<cols>{cols}</cols><sheetData>{''.join(out_rows)}</sheetData></worksheet>")
    name = escape(re.sub(r"[\[\]:*?/\\]", " ", title or "Таблица")[:31] or "Таблица")
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>",
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def file_name(title) -> str:
    t = re.sub(r'[\\/:*?"<>|]+', " ", str(title or "Таблица")).strip()[:80] or "Таблица"
    return f"{t} {datetime.now():%Y-%m-%d}.xlsx"


# ====================================================================== 3.22.1: report workbooks
# The reports the clinic's bot and mail send (the day, the week, the month): a sheet «Сводка» with the title, the main figures and
# small tables, and one clean sheet for every long list. Money is a number with the format «12 500 ₽» (Excel sums it), totals are
# bold on a band, problems are red, headers stay on top, lists have a filter, every sheet prints on the width of a page.
INK, MUTED, LINE, HEAD, BAND, RED, GREEN = "1F2937", "667085", "E4E7EC", "F2F4F7", "F8FAFC", "B42318", "067647"
NUMERIC = {"money", "money_s", "int", "hours", "pct"}
WIDE = 1.12  # a Cyrillic letter of Calibri is wider than the «0» Excel measures columns in
_FMT = {"money": '#,##0" ₽";[Red]-#,##0" ₽";"—"', "money2": '#,##0.00" ₽";[Red]-#,##0.00" ₽";"—"',
        "money_s": '#,##0" ₽";-#,##0" ₽";"—"', "money_s2": '#,##0.00" ₽";-#,##0.00" ₽";"—"',  # a move of money: negative is not a problem
        "money0": '#,##0" ₽";[Red]-#,##0" ₽";0" ₽"', "int": '#,##0;-#,##0;"—"', "hours": '0.0" ч";-0.0" ч";"—"', "pct": '0%;-0%;"—"'}


class _Styles:
    """The fonts, fills, borders, formats and cell formats of a workbook, each made once."""

    def __init__(self):
        self.fonts = ['<font><sz val="11"/><color rgb="FF1F2937"/><name val="Calibri"/><family val="2"/></font>']
        self.fills = ['<fill><patternFill patternType="none"/></fill>', '<fill><patternFill patternType="gray125"/></fill>']
        self.borders = ["<border><left/><right/><top/><bottom/><diagonal/></border>"]
        self.fmts = {}
        self.xfs = ['<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>']
        self._idx = {}

    def _one(self, lst, xml):
        key = (id(lst), xml)
        if key not in self._idx:
            lst.append(xml)
            self._idx[key] = len(lst) - 1
        return self._idx[key]

    def font(self, b=False, i=False, sz=11, color=INK):
        return self._one(self.fonts, f'<font>{"<b/>" if b else ""}{"<i/>" if i else ""}<sz val="{sz}"/><color rgb="FF{color}"/>'
                                     '<name val="Calibri"/><family val="2"/></font>')

    def fill(self, rgb):
        return self._one(self.fills, f'<fill><patternFill patternType="solid"><fgColor rgb="FF{rgb}"/><bgColor indexed="64"/></patternFill></fill>') if rgb else 0

    def border(self, kind):
        side = lambda tag, st, c: f'<{tag} style="{st}"><color rgb="FF{c}"/></{tag}>'  # noqa: E731
        xml = {"row": f"<border><left/><right/><top/>{side('bottom', 'thin', LINE)}<diagonal/></border>",
               "head": f"<border><left/><right/><top/>{side('bottom', 'medium', '98A2B3')}<diagonal/></border>",
               "total": f"<border><left/><right/>{side('top', 'thin', MUTED)}{side('bottom', 'thin', MUTED)}<diagonal/></border>",
               "section": f"<border><left/><right/><top/>{side('bottom', 'medium', INK)}<diagonal/></border>",
               "card": f"<border>{side('left', 'thick', INK)}<right/><top/><bottom/><diagonal/></border>"}.get(kind)
        return self._one(self.borders, xml) if xml else 0

    def fmt(self, code):
        if not code:
            return 0
        if code not in self.fmts:
            self.fmts[code] = 164 + len(self.fmts)
        return self.fmts[code]

    def xf(self, font=0, fill=0, border=0, fmt=0, h=None, wrap=False, indent=0):
        al = (f'<alignment vertical="center"{f" horizontal={chr(34)}{h}{chr(34)}" if h else ""}{" wrapText=" + chr(34) + "1" + chr(34) if wrap else ""}'
              f'{f" indent={chr(34)}{indent}{chr(34)}" if indent else ""}/>')
        return self._one(self.xfs, f'<xf numFmtId="{fmt}" fontId="{font}" fillId="{fill}" borderId="{border}" xfId="0" applyNumberFormat="1" '
                                   f'applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">{al}</xf>')

    def named(self, kind="text", var="", value=None):
        """A cell format by its kind (text, money, int, hours, pct, center, label, th, th_r, title, sub, section, note, big) and
        its variant (bad, good, muted, bold, total, card)."""
        t = var == "total"
        color = RED if var == "bad" else GREEN if var == "good" else MUTED if var == "muted" else INK
        if kind == "title":
            return self.xf(self.font(True, sz=16, color="111827"))
        if kind == "sub":
            return self.xf(self.font(sz=10, color=MUTED))
        if kind == "section":
            return self.xf(self.font(True, sz=12, color="111827"), border=self.border("section"))
        if kind == "note":
            return self.xf(self.font(i=True, sz=9.5, color=MUTED), h="left", wrap=True)
        if kind == "aside":  # a short remark next to a value: grey, on one line
            return self.xf(self.font(sz=10, color=MUTED), h="left")
        if kind in ("th", "th_r", "th_rf"):
            return self.xf(self.font(True, sz=10, color="344054"), self.fill(HEAD), self.border("head"), h="left" if kind == "th" else "right",
                           wrap=True, indent=2 if kind == "th_rf" else 0)
        if kind == "label":
            return self.xf(self.font(var in ("bold", "total"), color=color if var != "total" else INK), self.fill(BAND) if t else 0,
                           self.border("total" if t else "row"), h="left", wrap=True, indent=1 if var == "indent" else 0)
        if kind == "big":  # a main figure next to its label
            code = _FMT["money2"] if isinstance(value, float) and value % 1 else _FMT["money0"]
            return self.xf(self.font(True, sz=13, color=color), border=self.border("row"), fmt=self.fmt(code), h="right")
        code = None
        if kind in ("money", "money_s"):
            code = _FMT[kind + "2"] if isinstance(value, float) and value % 1 else _FMT[kind]
        elif kind in _FMT:
            code = _FMT[kind]
        h = "right" if kind in NUMERIC else "center" if kind == "center" else "left"
        return self.xf(self.font(var in ("bold", "total"), color=color if var not in ("bold", "total") or var == "bad" else INK),
                       self.fill(BAND) if t else 0, self.border("total" if t else "row"), self.fmt(code), h=h, wrap=kind == "text")

    def xml(self):
        fm = "".join(f'<numFmt numFmtId="{i}" formatCode="{escape(c, {chr(34): "&quot;"})}"/>' for c, i in self.fmts.items())
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                + (f'<numFmts count="{len(self.fmts)}">{fm}</numFmts>' if self.fmts else "")
                + f'<fonts count="{len(self.fonts)}">{"".join(self.fonts)}</fonts><fills count="{len(self.fills)}">{"".join(self.fills)}</fills>'
                + f'<borders count="{len(self.borders)}">{"".join(self.borders)}</borders>'
                + '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                + f'<cellXfs count="{len(self.xfs)}">{"".join(self.xfs)}</cellXfs>'
                + '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def _v(x, kind):
    """A value given alone, as (value, variant) or as (value, variant, kind) — a row of its own kind in a table."""
    if not isinstance(x, tuple):
        return x, "", kind
    return x + (kind,) if len(x) == 2 else (x[0], "", kind) if len(x) == 1 else x[:3]


def _shown(v, kind):
    """About how many characters a value takes on the screen (for the width of its column)."""
    if v is None or v == "":
        return 1
    if kind in NUMERIC | {"big"} and isinstance(v, (int, float)):
        return len(f"{v:,.0f}") + (5 if kind in ("money", "money_s", "big") and isinstance(v, float) and v % 1 else 2)
    return max(len(x) for x in str(v).split("\n")) * WIDE


class Sheet:
    def __init__(self, book, name, widths=None):
        self.book, self.name, self.fixed = book, name, list(widths or [])
        self.rows = []      # [(cells, height)], cells: [(value, style id, kind)]
        self.merges = []    # (row, first col, last col)
        self.freeze = None  # the row under which the sheet scrolls
        self.filter = None  # (row, cols, last row)
        self.cols = len(self.fixed)

    def _row(self, cells, height=None):
        self.rows.append((cells, height))
        self.cols = max(self.cols, len(cells))
        return len(self.rows)

    def cell(self, value, kind="text", var=""):
        return (value, self.book.st.named(kind, var, value), kind)

    def blank(self, height=8):
        self._row([], height)

    def title(self, text, sub=""):
        self._row([self.cell(text, "title")], 28)
        if sub:
            self._row([self.cell(sub, "sub")], 17)
        self.blank(6)

    def section(self, text):
        self.blank(14)
        self._row([self.cell(text, "section")], 22)
        self.merges.append((len(self.rows), 1, 0))  # the line under it spans the sheet

    def note(self, text):
        r = self._row([self.cell(text, "note")], None)
        self.merges.append((r, 1, 0))

    def pairs(self, items, big=False):
        """Label | value [| a note]: items = [(label, value, kind, variant[, note])]."""
        for it in items:
            label, value, kind, var = (list(it) + ["money", ""])[:4]
            note = it[4] if len(it) > 4 else ""
            k = "big" if big and kind == "money" else kind
            cells = [self.cell(label, "label", "indent" if var == "indent" else ("total" if var == "total" else "")),
                     self.cell(value, k, "total" if var == "total" else "" if var == "indent" else var)]
            if note:
                cells.append(self.cell(note, "aside"))
            self._row(cells)

    def table(self, headers, kinds, rows, total=None, filter=False, freeze=False):
        """A table with a header row, its rows (a cell: the value or (value, variant)) and the total row."""
        th_r = "th_rf" if filter and rows else "th_r"
        hr = self._row([self.cell(h, th_r if k in NUMERIC else "th") for h, k in zip(headers, kinds)], None)
        for r in rows:
            cells = []
            for i, k in enumerate(kinds):
                v, var, kk = _v(r[i] if i < len(r) else "", k)
                cells.append(self.cell(v, kk, var))
            self._row(cells)
        if total:
            self._row([self.cell(_v(total[i], k)[0] if i < len(total) else "", k, "total") for i, k in enumerate(kinds)])
        if freeze:
            self.freeze = hr
        if filter and rows:
            self.filter = (hr, len(kinds), hr + len(rows))
        return hr

    # ------------------------------------------------------------ XML --
    def _widths(self):
        w = [0.0] * self.cols
        merged = {r for r, _, _ in self.merges}
        for i, (cells, _) in enumerate(self.rows, 1):
            if i in merged:
                continue
            for j, (v, _s, kind) in enumerate(cells):
                if kind in ("title", "sub", "aside"):
                    continue  # runs over the empty cells to its right
                n = min(_shown(v, kind), 18) if kind in ("th", "th_r", "th_rf") else _shown(v, kind) * (1.2 if kind == "big" else 1)
                if kind in ("th", "th_r", "th_rf") and self.filter and i == self.filter[0]:
                    n += 4 if kind == "th_rf" else 3  # the button of the filter
                w[j] = max(w[j], min(n, 46 if kind in ("text", "label", "note") else 60))
        out = []
        for j in range(self.cols):
            auto = max(9.0, min(50.0, w[j] + 2.5))
            out.append(max(self.fixed[j], auto) if j < len(self.fixed) and self.fixed[j] else auto)
        return out

    def _height(self, cells, widths):
        lines = 1
        for j, (v, _s, kind) in enumerate(cells):
            if kind == "note" and v not in (None, "") and j < len(widths):
                wide = sum(widths) if kind == "note" else widths[j]
                per = max(1, int((wide - 1.5) / WIDE))
                lines = max(lines, sum(max(1, -(-len(part) // per)) for part in str(v).split("\n")))
        return None if lines == 1 else round(15.0 * lines + 2, 1)

    def xml(self):
        widths = self._widths()
        last = _col(max(self.cols, 1) - 1)
        out = []
        for i, (cells, height) in enumerate(self.rows, 1):
            ht = height or self._height(cells, widths)
            attr = f' ht="{ht}" customHeight="1"' if ht else ""
            body = []
            for j, (v, s, _k) in enumerate(cells):
                ref = f"{_col(j)}{i}"
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    body.append(f'<c r="{ref}" s="{s}"><v>{v}</v></c>')
                elif v in (None, ""):
                    body.append(f'<c r="{ref}" s="{s}"/>')
                else:
                    t = escape(str(v)).replace("\n", "&#10;")
                    body.append(f'<c r="{ref}" t="inlineStr" s="{s}"><is><t xml:space="preserve">{t}</t></is></c>')
            if i in {r for r, _, _ in self.merges} and cells:  # the band of a title or a section is drawn across the sheet
                s = cells[0][1]
                body += [f'<c r="{_col(j)}{i}" s="{s}"/>' for j in range(len(cells), self.cols)]
            out.append(f'<row r="{i}"{attr}>{"".join(body)}</row>')
        cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w:.1f}" customWidth="1"/>' for i, w in enumerate(widths))
        pane = (f'<pane ySplit="{self.freeze}" topLeftCell="A{self.freeze + 1}" activePane="bottomLeft" state="frozen"/>'
                f'<selection pane="bottomLeft" activeCell="A{self.freeze + 1}" sqref="A{self.freeze + 1}"/>' if self.freeze else "")
        merges = [f"A{r}:{last}{r}" for r, _, _ in self.merges if self.cols > 1]
        flt = f'<autoFilter ref="A{self.filter[0]}:{_col(self.filter[1] - 1)}{self.filter[2]}"/>' if self.filter else ""
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>'
                f'<sheetViews><sheetView showGridLines="0" workbookViewId="0"{" tabSelected=" + chr(34) + "1" + chr(34) if self is self.book.sheets[0] else ""}>'
                f'{pane}</sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/>'
                f"<cols>{cols}</cols><sheetData>{''.join(out)}</sheetData>{flt}"
                + (f'<mergeCells count="{len(merges)}">{"".join(f"<mergeCell ref={chr(34)}{m}{chr(34)}/>" for m in merges)}</mergeCells>' if merges else "")
                + '<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/>'
                + f'<pageSetup paperSize="9" orientation="{"landscape" if sum(widths) > 100 else "portrait"}" fitToWidth="1" fitToHeight="0"/>'
                + "</worksheet>")


class Book:
    """A workbook of several sheets: book.sheet(name) → Sheet; book.bytes() → the .xlsx file."""

    def __init__(self):
        self.st = _Styles()
        self.sheets: list[Sheet] = []

    def sheet(self, name, widths=None) -> Sheet:
        base = re.sub(r"[\[\]:*?/\\]", " ", str(name or "Лист")).strip()[:31] or "Лист"
        n, k = base, 2
        while n.lower() in {s.name.lower() for s in self.sheets}:
            n = f"{base[:27]} ({k})"
            k += 1
        s = Sheet(self, n, widths)
        self.sheets.append(s)
        return s

    def bytes(self) -> bytes:
        if not self.sheets:
            self.sheet("Отчёт")
        sheets = [s.xml() for s in self.sheets]  # the styles are made while the sheets are written
        names = [escape(s.name, {'"': "&quot;"}) for s in self.sheets]
        defined = "".join(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
                          f"'{escape(s.name)}'!$A${s.filter[0]}:${_col(s.filter[1] - 1)}${s.filter[2]}</definedName>"
                          for i, s in enumerate(self.sheets) if s.filter)
        files = {
            "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                      for i in range(len(sheets)))
            + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
            "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
            "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews><workbookView activeTab="0"/></bookViews><sheets>'
            + "".join(f'<sheet name="{n}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
            + "</sheets>" + (f"<definedNames>{defined}</definedNames>" if defined else "") + "</workbook>",
            "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                      for i in range(len(sheets)))
            + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
            "xl/styles.xml": self.st.xml(),
        }
        for i, x in enumerate(sheets):
            files[f"xl/worksheets/sheet{i + 1}.xml"] = x
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for k, v in files.items():
                z.writestr(k, v)
        return buf.getvalue()
