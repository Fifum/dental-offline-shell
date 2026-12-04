"""«Перерыв» / «Закончить перерыв» at the computer — the menu of the user and the tab «Табель», for whoever has no phone (the
administrator at the desk). The same rows of `shift_marks` (break / back) as the phone's «Моя смена»: the rules of the phone, the
break taken off the hours at once on this computer and by every other one from the rows, a break begun on the phone ended at the
computer and the other way round, «Я ушёл» on a break ends it. Any day: the dates are today's."""
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import timesheet  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]
T = date.today()
DAY = T.isoformat()


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


def refuses(name, fn, text):
    try:
        fn()
    except ValueError as e:
        check(name, text.lower() in str(e).lower(), str(e))
        return
    FAIL.append(f"{name}: no error")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


def laptop(name):
    """A computer of the clinic: the administrator anna (no phone) and the nurse ira (with a phone), a shift 09:00–18:00 today."""
    d = dbm.DB(Path(tempfile.mkdtemp()) / f"{name}.db")
    Api(d, W())
    auth.Auth(d)
    with d.tx() as c:
        for lg, nm, role in (("anna", "Белова Анна", "admin"), ("ira", "Смирнова Ирина Петровна", "nurse")):
            c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,?,?)",
                      (lg, nm, "Администратор" if role == "admin" else "Медсестра", role, "active", "2025-01-01"))
        for p in ("login:anna", "login:ira"):
            c.execute('INSERT INTO work_shifts(person, date, start, "end", note, user_name, updated_at) VALUES(?,?,?,?,?,?,?)',
                      (p, DAY, "09:00", "18:00", "", "Директор", DAY + " 07:00:00"))
    return d


def user(d, login):
    return dict(d.one("SELECT * FROM users WHERE login=?", (login,)))


def tm(d, login):
    r = d.one('SELECT came, "left", break_min FROM time_marks WHERE id=?', (f"login:{login}|{DAY}",))
    return dict(r) if r else None


def at(hm):
    h, m = map(int, hm.split(":"))
    return datetime.combine(T, datetime.min.time()).replace(hour=h, minute=m)


A = laptop("A")
ts = timesheet.Timesheet(A)
anna = user(A, "anna")

# ======================================================================== the administrator at the desk: the whole day at the computer
me = ts.me(anna, at("08:40"))
check("before the arrival: she may mark a break later, none goes on", me["can_break"] is True and me["break_since"] is None
      and me["break_min"] == 0 and me["state"] == "out", me)
refuses("a break before «Я пришёл» is refused", lambda: ts.clock(anna, "break", at("08:45")), "Сначала отметьте приход")
ts.clock(anna, "in", at("08:52"))
refuses("the end of a break without a break is refused", lambda: ts.clock(anna, "back", at("09:00")), "Перерыв не начат")
me = ts.clock(anna, "break", at("13:00"))
check("«Перерыв»: the menu says since when", me["break_since"] == "13:00" and me["state"] == "in", me)
row = A.one("SELECT * FROM shift_marks WHERE login='anna' AND kind='break'")
check("… a row of shift_marks like the phone's (source pc, applied here already)", row and row["source"] == "pc" and row["date"] == DAY
      and row["at"] == f"{DAY} 13:00:00" and A.one("SELECT 1 AS x FROM shift_marks_done WHERE id=?", (row["id"],)), dict(row or {}))
refuses("a second break while one goes on is refused, saying since when", lambda: ts.clock(anna, "break", at("13:05")),
        "Перерыв уже идёт (с 13:00)")
check("an open break is not in the timesheet yet", (tm(A, "anna")["break_min"] or 0) == 0, tm(A, "anna"))
me = ts.clock(anna, "back", at("13:30"))
check("«Закончить перерыв»: 30 min in the timesheet at once", tm(A, "anna") == {"came": "08:52", "left": None, "break_min": 30}
      and me["break_since"] is None and me["break_min"] == 30, (tm(A, "anna"), me))
ts.clock(anna, "break", at("16:00"))
me = ts.clock(anna, "out", at("16:20"))
check("«Я ушёл» on a break ends it: 30 + 20 min, counted at once", tm(A, "anna") == {"came": "08:52", "left": "16:20", "break_min": 50}
      and me["state"] == "left" and me["break_since"] is None, (tm(A, "anna"), me))
refuses("no break after the leaving", lambda: ts.clock(anna, "break", at("16:30")), "Вы уже отметили уход")
cell = next(r for r in ts.period(T, T)["rows"] if r["name"].startswith("Белова"))["cells"][DAY]
check("the timesheet takes the breaks off the hours (08:52–16:20 − 50 min = 6 h 38 min)", cell["fact_min"] == 398 and cell["break"] == 50, cell)
me = ts.clock(anna, "in", at("17:00"))
check("coming back after the leaving reopens the day; no break goes on", me["state"] == "in" and me["break_since"] is None, me)

# ======================================================================== the nurse: a break begun on the phone, ended at the computer
ira = user(A, "ira")
timesheet.phone_mark(A, "ira", "in", f"{DAY} 08:55:00", "", "pcb00001")
timesheet.phone_mark(A, "ira", "break", f"{DAY} 12:00:00", "", "pcb00002")
me = ts.me(ira, at("12:10"))
check("the phone's break is seen at the computer", me["state"] == "in" and me["break_since"] == "12:00", me)
ts.clock(ira, "back", at("12:40"))
check("… and ended there: 40 min", tm(A, "ira")["break_min"] == 40, tm(A, "ira"))
ts.clock(ira, "break", at("15:00"))
last = A.one("SELECT kind FROM shift_marks WHERE login='ira' AND date=? ORDER BY at DESC, id DESC LIMIT 1", (DAY,))["kind"]
check("a break begun at the computer: the phone may end it by its own rule", timesheet.mark_rule("back", last) == "", last)
timesheet.phone_mark(A, "ira", "back", f"{DAY} 15:15:00", "", "pcb00003")
check("… ended on the phone: 40 + 15 min", tm(A, "ira")["break_min"] == 55, tm(A, "ira"))

# ======================================================================== another computer of the clinic gets the same day from the rows
B = laptop("B")
cols = [r[1] for r in A.conn.execute("PRAGMA table_info(shift_marks)")]
with B.tx() as c:
    for r in A.q("SELECT * FROM shift_marks"):
        c.execute(f"INSERT INTO shift_marks({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", [r[k] for k in cols])
timesheet.apply_phone_marks(B, T)
check("another computer: anna's day with her computer's breaks", tm(B, "anna") == {"came": "08:52", "left": None, "break_min": 50},
      tm(B, "anna"))
check("another computer: ira's breaks of the phone and of the computer", tm(B, "ira") == {"came": "08:55", "left": None, "break_min": 55},
      tm(B, "ira"))

# ======================================================================== an account without a login, an unknown mark
doc = {"doctor_id": 7, "name": "Врач"}
check("an account without a login has no break", ts.me(doc, at("10:00"))["can_break"] is False)
ts.clock(doc, "in", at("09:00"))
refuses("… and cannot mark one", lambda: ts.clock(doc, "break", at("10:00")), "своей учётной записью")
refuses("an unknown mark is refused", lambda: ts.clock(anna, "lunch", at("17:10")), "Неизвестная отметка")

# ======================================================================== the program
idx = (ROOT / "app" / "ui" / "index.html").read_text(encoding="utf-8")
fs = (ROOT / "app" / "ui" / "finstaff.js").read_text(encoding="utf-8")
check("the menu of the user: «Перерыв» right after «Я пришёл»", '<button id="ucClock" hidden>Я пришёл</button><button id="ucBreak" hidden>Перерыв</button>' in idx)
check("… shown only during the day, «Закончить перерыв (с …)» on a break",
      'const canBreak = me => !!(me && me.can && me.can_break && me.state === "in");' in fs and "br.hidden = !canBreak(CLOCK);" in fs
      and "`Закончить перерыв (с ${CLOCK.break_since})`" in fs)
check("… one mark for both places", 'api.time_clock(end ? "back" : "break")' in fs and 'if (canBreak(CLOCK)) clockBreak(CLOCK);' in fs
      and 'if (tb) tb.onclick = () => clockBreak(me);' in fs)
check("«Табель»: the button next to «Я ушёл» and the break in the line", 'id="tsBreak">${me.break_since ? "Закончить перерыв" : "Перерыв"}' in fs
      and "${breakNote(me)}" in fs)
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("the visual QA opens the menu on a break", '"menu/user-break"' in vq)

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
