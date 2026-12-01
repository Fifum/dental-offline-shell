"""3.22.1: the Excel files of the reports the clinic's bot and mail send are workbooks to read, not a dump of rows (a clinic said the
table was ugly). Checked on the real reports of a demo clinic (the day, the week, the month): they open in openpyxl without a single
warning; «Сводка» first, a sheet for every list that has rows; money is a number with the format «… ₽» (Excel sums it), its totals
match the report; problems are red; the lists keep their header on top and have a filter; the notes are merged and tall enough;
sheet names are unique and legal; the plain «Excel» of the screens (xlsx.build) is as before."""
import io
import os
import sys
import tempfile
import warnings
import zipfile
from datetime import date, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import openpyxl  # noqa: E402
import xlsx  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


def load(data):
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # openpyxl warns about anything it cannot read
        return openpyxl.load_workbook(io.BytesIO(data))


def cells(ws):
    return [c for row in ws.iter_rows() for c in row if c.value not in (None, "")]


def find(ws, text):
    return next((c for c in cells(ws) if c.value == text), None)


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


# ------------------------------------------------------------------ the writer
b = xlsx.Book()
s1 = b.sheet("Сводка")
s2 = b.sheet("Сводка")
s3 = b.sheet("Расходы: [день]/*?")
check("sheet names: unique and legal", [s.name for s in b.sheets] == ["Сводка", "Сводка (2)", "Расходы   день"], [s.name for s in b.sheets])
s1.title("Заголовок", "подзаголовок")
s1.section("Раздел")
s1.pairs([("Деньги", 1500.5, "money", "bad", "пояснение")], big=True)
s1.table(["Что", "Сумма", "Доля"], ["text", "money", "pct"], [["a", 1000, 0.5], [("b", "bad"), (-200, "bad"), 0.25]],
         total=["Итого", 800, 1], filter=True, freeze=True)
s1.note("Длинная заметка " * 30)
wb = load(b.bytes())
ws = wb["Сводка"]
c = find(ws, 1500.5)
check("money is a number with ₽, kopecks shown when there are any", c and "₽" in c.number_format and ".00" in c.number_format, c and c.number_format)
c = find(ws, 1000)
check("whole rubles without kopecks, zero as a dash", c and c.number_format.startswith('#,##0" ₽"') and '"—"' in c.number_format, c and c.number_format)
check("problems are red", find(ws, -200).font.color.rgb.endswith("B42318") and find(ws, "b").font.color.rgb.endswith("B42318"))
t = find(ws, "Итого")
check("the total row is bold on a band", t.font.b and t.fill.fgColor.rgb.endswith("F8FAFC"))
h = find(ws, "Сумма")
check("the header is bold on grey, clear of the filter", h.font.b and h.fill.fgColor.rgb.endswith("F2F4F7") and h.alignment.indent == 2)
check("the list scrolls under its header and has a filter", ws.freeze_panes == f"A{h.row + 1}" and ws.auto_filter.ref == f"A{h.row}:C{h.row + 2}",
      (ws.freeze_panes, ws.auto_filter.ref))
check("a percent is a number", find(ws, 0.5).number_format.startswith("0%"))
note = next(c for c in cells(ws) if str(c.value).startswith("Длинная заметка"))
check("a note is merged across the sheet and tall enough", any(str(m).startswith(f"A{note.row}:") for m in ws.merged_cells.ranges)
      and ws.row_dimensions[note.row].height and ws.row_dimensions[note.row].height > 30, ws.row_dimensions[note.row].height)
check("no grid, fits the width of a page", ws.sheet_view.showGridLines is False and ws.page_setup.fitToWidth == 1 and ws.sheet_properties.pageSetUpPr.fitToPage)
check("the title runs on one line (not merged: a merge cuts it)", not any(str(m).startswith("A1:") for m in ws.merged_cells.ranges))
z = zipfile.ZipFile(io.BytesIO(b.bytes()))
check("the filter is named for Excel", "_xlnm._FilterDatabase" in z.read("xl/workbook.xml").decode())

# the plain «Excel» of the screens is as before
old = load(xlsx.build("Таблица", ["Имя", "Сумма"], [["Анна", "12 500 ₽"], ["Олег", 300]]))
o = old.worksheets[0]
check("xlsx.build: one sheet, header row, money-looking text becomes a number", o["A1"].value == "Имя" and o["A1"].font.b and o["B2"].value == 12500
      and o["B3"].value == 300)

# ------------------------------------------------------------------ the real reports of a clinic
d = dbm.DB(); demo.ensure_demo(d, force=True)
a = Api(d, W())
auth.Auth(d)
T = date.today().isoformat()
a.cash_shift_open({"open_cash": 5000})
a._daily.save({"amount": 640, "category": "Хозяйственные расходы", "method": "Наличные из кассы", "comment": "Вода", "doc": True}, "Анна", "anna", True)
a._daily.save({"amount": 450.5, "category": "Транспорт и доставка", "method": "Наличные из кассы", "comment": "Такси", "doc": False}, "Анна", "anna", True)
D = a._daily
rep = D.report(T, a.cash_day(T))
wb = load(D.xlsx(rep))
check("the day: «Сводка» first, then the lists", wb.sheetnames[0] == "Сводка" and "Расходы" in wb.sheetnames, wb.sheetnames)
sv = wb["Сводка"]
check("the day: the title", sv["A1"].value == f"Отчёт за {T[8:10]}.{T[5:7]}.{T[:4]}" and sv["A1"].font.sz == 16)
lab = find(sv, "Расходы за день")
check("the day: the expenses as a number", lab and sv.cell(lab.row, 2).value == 1090.5 and "₽" in sv.cell(lab.row, 2).number_format,
      lab and sv.cell(lab.row, 2).value)
nd = find(sv, "из них без документов")
check("the day: without documents in red", nd and sv.cell(nd.row, 2).value == 450.5 and sv.cell(nd.row, 2).font.color.rgb.endswith("B42318"))
check("the day: the cash shift", find(sv, "Кассовые смены") and find(sv, "Смена"))
ex = wb["Расходы"]
tot = find(ex, "Итого")
check("the expenses: every row and the total", tot and ex.cell(tot.row, 3).value == 1090.5 and find(ex, "Такси") and find(ex, "нет").font.color.rgb.endswith("B42318"))
check("the expenses: a filter and the header on top", ex.auto_filter.ref and ex.freeze_panes)
empty = D.report((date.today() - timedelta(days=40)).isoformat(), {})
wb0 = load(D.xlsx(empty))
check("a day without anything: still a clean file (only the lists that have rows)", wb0.sheetnames[:2] == ["Сводка", "Расходы"]
      and not {"Передачи", "Склад"} & set(wb0.sheetnames) and find(wb0["Расходы"], "Расходов за день нет."), wb0.sheetnames)

for kind in ("week", "month"):
    rp = a._prep.build(kind)
    wbp = load(a._prep.xlsx(rp))
    sp = wbp["Сводка"]
    check(f"the {kind}: «Сводка» with money against the previous period", wbp.sheetnames[0] == "Сводка" and find(sp, "Поступило денег")
          and find(sp, "Прошлая неделя" if kind == "week" else "Прошлый месяц"), wbp.sheetnames)
    net = find(sp, "Итог движения денег")
    check(f"the {kind}: the net movement is the report's", net and sp.cell(net.row, 2).value == rp["money"]["net"], net and sp.cell(net.row, 2).value)
    if kind == "month":
        check("the month: the profit", find(sp, "Чистая прибыль") and sp.cell(find(sp, "Чистая прибыль").row, 2).value == rp["pnl"]["net"])

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f_ in FAIL:
    print("  FAIL", f_)
sys.exit(1 if FAIL else 0)
