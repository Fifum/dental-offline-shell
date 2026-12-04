"""«Моя смена» on the nurse's phone (variant А): «Перерыв» / «Закончить перерыв» as `shift_marks` kinds break / back, whose minutes
every computer sums into its timesheet (`time_marks.break_min`, taken off the hours; «Обычный перерыв» a setting); `shift_days` —
each employee's plan, fact, status and checklist by day, worked out by every computer and written only when changed (a quiet
replica table: two computers' versions are no conflict); «Задачи на смену» — a checklist per position the director keeps in the
program and the person's ticks (`shift_checks`); the cloud's and the Wi-Fi's op «shift» break / back / check; a phone pulls only
its own days and ticks; the program's tab «Чек-лист смены»; the phone's card, screen and pages. Any day: the dates are today's."""
import copy
import json
import os
import re
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["DD_STOCK_CLOUD_DEMO"] = "1"  # (the laptops of the test are in demo mode)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
import stock_cloud  # noqa: E402
import timesheet  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]
T = date.today()
DAY = T.isoformat()
YDAY = (T - timedelta(days=1)).isoformat()


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


def refuses(name, fn, text):
    try:
        fn()
    except (ValueError, phone_lan.PhoneError) as e:
        check(name, text.lower() in str(e).lower(), str(e))
        return
    FAIL.append(f"{name}: no error")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


def laptop(name):
    """A computer of the clinic: two nurses and an administrator (accounts made here), a cabinet with a chair; the nurse ira has
    a shift 09:00–18:00 today and yesterday."""
    d = dbm.DB(Path(tempfile.mkdtemp()) / f"{name}.db")
    a = Api(d, W())
    auth.Auth(d)
    with d.tx() as c:
        for lg, nm, role in (("ira", "Смирнова Ирина Петровна", "nurse"), ("olga", "Козлова Ольга", "nurse"),
                             ("anna", "Белова Анна", "admin")):
            c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,?,?)",
                      (lg, nm, "Медсестра" if role == "nurse" else "Администратор", role, "active", "2025-01-01"))
        c.execute("INSERT INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
                  "VALUES('LOC-1','Кабинет 1','cabinet','','Кресло 1',1,0,'','2026-12-01','2026-12-01')")
        for d_ in (DAY, YDAY):
            c.execute('INSERT INTO work_shifts(person, date, start, "end", note, user_name, updated_at) VALUES(?,?,?,?,?,?,?)',
                      ("login:ira", d_, "09:00", "18:00", "", "Директор", d_ + " 07:00:00"))
    replica.install(d)
    return d, a


def tm(d, login, day=DAY):
    return d.q('SELECT came, "left", edited, break_min FROM time_marks WHERE id=?', (f"login:{login}|{day}",))


def sday(d, login, day=DAY):
    return d.one("SELECT * FROM shift_days WHERE id=?", (f"{login}|{day}",))


def dirty(d, tbl):
    return d.one("SELECT COUNT(*) AS n FROM sync_dirty WHERE tbl=?", (tbl,))["n"]


def clear_dirty(d):
    with d.tx() as c:
        c.execute("DELETE FROM sync_dirty")


# ======================================================================== the replica, the cloud's tables, the catch-up
for t in ("shift_days", "shift_checks"):
    check(f"{t} is replicated and quiet (each computer works it out or the person ticks it: no conflict to show)",
          t in replica.BY_NAME and replica.BY_NAME[t].quiet)
    check(f"the cloud of the stock carries {t} (laptop side)", t in stock_cloud.TABLES)
check("other tables are not quiet", not replica.BY_NAME["time_marks"].quiet and not replica.BY_NAME["staff_tasks"].quiet)
check("CATCHUP 3.32 or later (it ships as 3.32.0, after 3.31) with time_marks.break_min: an older computer skipped the new rows and the column",
      tuple(map(int, replica.CATCHUP.split("."))) >= (3, 32) and "break_min" in replica.CATCHUP_COLS.get("time_marks", []), replica.CATCHUP)
d0 = dbm.DB(Path(tempfile.mkdtemp()) / "c.db")
Api(d0, W())
replica.install(d0)
with d0.tx() as c:
    c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('catchup', '3.27')")
    c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('scloud_seq', '77')")
replica.install(d0)
check("the catch-up asks the cloud of the stock for everything again",
      d0.one("SELECT v FROM sync_state WHERE k='catchup'")["v"] == replica.CATCHUP and not d0.one("SELECT v FROM sync_state WHERE k='scloud_seq'"))
for t, need in (("shift_days", {"id", "login", "date", "plan_start", "plan_end", "came", "left", "break_min", "fact_min", "late_min",
                                "early_min", "status", "edited", "checklist", "break_usual", "updated_at"}),
                ("shift_checks", {"id", "login", "date", "item", "title", "done", "at", "updated_at"})):
    cols = {r[1] for r in d0.conn.execute(f"PRAGMA table_info({t})")}
    check(f"{t}: the person, the day, the plan and the fact — nothing of a patient", cols == need and not any("patient" in c for c in cols), cols)
check("time_marks has the break", "break_min" in {r[1] for r in d0.conn.execute("PRAGMA table_info(time_marks)")})

# ======================================================================== the break: the rules and the minutes
at = lambda hm, d=DAY: f"{d} {hm}:00"  # noqa: E731
check("a break lasts until the end of the break", timesheet.day_break([("in", at("08:52")), ("break", at("13:00")), ("back", at("13:30")),
                                                                        ("out", at("18:04"))]) == 30)
check("two breaks are summed; one still open is not counted yet",
      timesheet.day_break([("in", at("08:00")), ("break", at("10:00")), ("back", at("10:10")), ("break", at("13:00")), ("back", at("13:25")),
                           ("break", at("16:00"))]) == 35)
check("the leaving ends a break; a broken time is skipped",
      timesheet.day_break([("in", at("08:00")), ("break", at("17:40")), ("out", "кривое время"), ("out", at("18:00"))]) == 20)
check("a break marked twice counts from the first", timesheet.day_break([("break", at("12:00")), ("break", at("12:05")), ("back", at("12:30"))]) == 30)
for kind, last, why in (("out", None, "Сначала начните смену"), ("out", "in", ""), ("out", "break", ""), ("out", "back", ""),
                        ("break", None, "Сначала начните смену"), ("break", "out", "Сначала начните смену"), ("break", "break", "Перерыв уже идёт"),
                        ("break", "in", ""), ("break", "back", ""), ("back", "in", "Перерыв не начат"), ("back", None, "Перерыв не начат"),
                        ("back", "break", ""), ("in", "out", ""), ("in", None, "")):
    check(f"mark_rule {kind} after {last}", timesheet.mark_rule(kind, last) == why, timesheet.mark_rule(kind, last))
check("the kinds of a mark", timesheet.KINDS == ("in", "out", "break", "back"))

A, aA = laptop("A")
for k, (kind, hm) in enumerate((("in", "08:52"), ("break", "13:00"), ("back", "13:30"), ("out", "18:04"))):
    timesheet.phone_mark(A, "ira", kind, at(hm), "LOC-1", f"op{k:08d}")
check("the phone's day in this computer's timesheet: the arrival, the leaving, the break of 30 min",
      tm(A, "ira") == [{"came": "08:52", "left": "18:04", "edited": 0, "break_min": 30}], tm(A, "ira"))
cell = timesheet.Timesheet(A).period(T, T)["rows"]
cell = next(r for r in cell if r["key"].startswith("u:") and r["name"].startswith("Смирнова"))["cells"][DAY]
check("the timesheet takes the break off the hours (08:52–18:04 − 30 min = 8 h 42 min)", cell["fact_min"] == 522 and cell["break"] == 30, cell)
refuses("a break before the start of the shift is refused", lambda: timesheet.phone_mark(A, "olga", "break", at("10:00"), "", "opb00001"),
        "Сначала начните смену")
timesheet.phone_mark(A, "olga", "in", at("09:00"), "", "opb00002")
timesheet.phone_mark(A, "olga", "break", at("11:00"), "", "opb00003")
refuses("a second break while one goes on is refused", lambda: timesheet.phone_mark(A, "olga", "break", at("11:05"), "", "opb00004"), "Перерыв уже идёт")
check("an open break is not in the timesheet yet", (tm(A, "olga")[0]["break_min"] or 0) == 0, tm(A, "olga"))
timesheet.phone_mark(A, "olga", "back", at("11:20"), "", "opb00005")
refuses("the end of a break without a break is refused", lambda: timesheet.phone_mark(A, "olga", "back", at("11:30"), "", "opb00006"), "Перерыв не начат")
check("… closed: 20 min", tm(A, "olga")[0]["break_min"] == 20, tm(A, "olga"))
check("the same op again is one mark", (timesheet.phone_mark(A, "olga", "out", at("17:00"), "", "opb00007"),
                                        timesheet.phone_mark(A, "olga", "out", at("17:00"), "", "opb00007"),
                                        A.one("SELECT COUNT(*) AS n FROM shift_marks WHERE id='SM-opb00007'")["n"])[2] == 1)
check("sync_breaks again changes nothing", timesheet.sync_breaks(A) == 0)
# a day corrected by hand keeps its break; one corrected without a break gets the phone's
ts = timesheet.Timesheet(A)
ira = next(p["key"] for p in timesheet.people(A) if p.get("name", "").startswith("Смирнова"))
ts.save({"person": ira, "date": DAY, "came": "08:50", "left": "18:04", "break_min": "45"}, "Директор")
check("the director's break (45) is kept", tm(A, "ira")[0]["break_min"] == 45 and tm(A, "ira")[0]["edited"] == 1, tm(A, "ira"))
timesheet.sync_breaks(A)
check("… sync_breaks does not touch a day corrected by hand", tm(A, "ira")[0]["break_min"] == 45, tm(A, "ira"))
ts.save({"person": ira, "date": DAY, "came": "08:50", "left": "18:04", "note": "без перерыва в форме"}, "Директор")
check("a correction without the field keeps the break written", tm(A, "ira")[0]["break_min"] == 45, tm(A, "ira"))
with A.tx() as c:
    c.execute("UPDATE time_marks SET break_min=NULL WHERE id=?", ("login:ira|" + DAY,))
timesheet.sync_breaks(A)
check("a day corrected by hand with no break gets the phone's one", tm(A, "ira")[0]["break_min"] == 30, tm(A, "ira"))
refuses("a break is a number", lambda: ts.save({"person": ira, "date": DAY, "came": "08:50", "left": "18:04", "break_min": "полчаса"}), "число минут")
refuses("a break of 0–600 min", lambda: ts.save({"person": ira, "date": DAY, "came": "08:50", "left": "18:04", "break_min": "700"}), "от 0 до 600")
refuses("a break longer than the day", lambda: ts.save({"person": ira, "date": DAY, "came": "08:50", "left": "09:10", "break_min": "30"}),
        "длиннее рабочего дня")
ts.save({"person": ira, "date": YDAY, "came": "09:00", "left": "18:00", "break_min": ""}, "Директор")
check("an empty break in a correction stays empty (a break of the phone can still come)", tm(A, "ira", YDAY)[0]["break_min"] is None, tm(A, "ira", YDAY))
with A.tx() as c:
    c.execute('DELETE FROM time_marks WHERE id=?', ("login:ira|" + YDAY,))
check("«Обычный перерыв»: 30 min unless set", timesheet.settings(A)["break_usual"] == 30)
check("… saved as the other settings of the timesheet", timesheet.save_settings(A, {"break_usual": "45"})["break_usual"] == 45)
refuses("… from 0 to 120 min", lambda: timesheet.save_settings(A, {"break_usual": "500"}), "120")
timesheet.save_settings(A, {"break_usual": 30})

# ======================================================================== «Задачи на смену»: the list of a position
L1 = timesheet.save_checklist(A, "nurse", [{"title": "  Подготовить   кабинет к приёму "}, {"title": ""}, "Сдать инструменты на стерилизацию",
                                            {"id": "BAD id!", "title": "Обработать поверхности"}])
check("the list: the titles in order, the spaces tidied, the empty left out, each with an id",
      [x["title"] for x in L1] == ["Подготовить кабинет к приёму", "Сдать инструменты на стерилизацию", "Обработать поверхности"]
      and all(re.fullmatch(r"[0-9a-f]{8}", x["id"]) for x in L1) and len({x["id"] for x in L1}) == 3, L1)
L2 = timesheet.save_checklist(A, "nurse", [L1[2], {"title": "Новый пункт"}, L1[0]])
check("saved again: an item keeps its id (its ticks stay with it), a new one gets one",
      L2[0]["id"] == L1[2]["id"] and L2[2]["id"] == L1[0]["id"] and L2[1]["id"] not in {x["id"] for x in L1}, L2)
check("checklists() by position", timesheet.checklists(A) == {"nurse": L2}, timesheet.checklists(A))
refuses("no more than 30 items", lambda: timesheet.save_checklist(A, "nurse", [f"Пункт {n}" for n in range(31)]), "не больше 30")
refuses("a position that is not there", lambda: timesheet.save_checklist(A, "nobody", ["Пункт"]), "Должность не найдена")
check("a title is cut to 120 characters", len(timesheet.save_checklist(A, "admin", ["Я" * 300])[0]["title"]) == 120)
check("an empty list removes it", timesheet.save_checklist(A, "admin", []) == [] and "admin" not in timesheet.checklists(A))
sl = aA.shift_lists()
nr = next((x for x in sl["roles"] if x["key"] == "nurse"), None)
check("the program's tab: every position but the director's, the nurse's list, how many people",
      nr and nr["items"] == L2 and nr["people"] == 2 and not any(x["key"] == "director" for x in sl["roles"])
      and sl["max"] == 30 and sl["item_max"] == 120, sl)
check("… saved through the program", aA.shift_list_save("nurse", L2) == L2)
check("the rights: «Графики работы» or «Сотрудники»", auth.METHOD_PERMS.get("shift_lists") == ("shifts_edit", "staff")
      and auth.METHOD_PERMS.get("shift_list_save") == ("shifts_edit", "staff"))

# ======================================================================== shift_days: the phone's plan and history
clear_dirty(A)
n1 = timesheet.publish_days(A, T)
r = sday(A, "ira")
check("today's day of ira: the plan, the arrival and leaving, the break, the fact, the status, the list, the usual break",
      n1 > 0 and r and (r["plan_start"], r["plan_end"], r["came"], r["left"], r["break_min"], r["fact_min"], r["status"], r["edited"],
                        r["break_usual"]) == ("09:00", "18:00", "08:50", "18:04", 30, 524, "ok", 1, 30)
      and json.loads(r["checklist"]) == L2, dict(r or {}))
y = sday(A, "ira", YDAY)
check("yesterday: in the plan, no mark — «absent» only for one who marks", y and y["status"] == "absent" and y["came"] is None, dict(y or {}))
o = sday(A, "olga")
check("olga (no plan): her marks and her position's list", o and o["plan_start"] is None and o["came"] == "09:00" and o["break_min"] == 20
      and json.loads(o["checklist"]) == L2, dict(o or {}))
check("anna (no plan, no marks, no list): no row", sday(A, "anna") is None)
check("the rows are changes to send", dirty(A, "shift_days") >= 3)
clear_dirty(A)
check("worked out again: nothing written (the same content is no new version)", timesheet.publish_days(A, T) == 0 and dirty(A, "shift_days") == 0)
timesheet.save_checklist(A, "admin", ["Открыть кассу"])
check("a list for the administrators: anna gets today's row", timesheet.publish_days(A, T) == 1 and json.loads(sday(A, "anna")["checklist"])[0]["title"] == "Открыть кассу")
with A.tx() as c:  # yesterday had the list it had
    c.execute("UPDATE shift_days SET checklist=? WHERE id=?", (json.dumps([{"id": "old00001", "title": "Старый пункт"}], ensure_ascii=False), "ira|" + YDAY))
timesheet.save_checklist(A, "nurse", [L2[0]])
timesheet.publish_days(A, T)
check("a new list: today's day takes it, the past day keeps its own",
      json.loads(sday(A, "ira")["checklist"]) == [L2[0]] and json.loads(sday(A, "ira", YDAY)["checklist"])[0]["id"] == "old00001")
timesheet.save_checklist(A, "nurse", L2)
timesheet.publish_days(A, T)
old = (T.replace(day=1) - timedelta(days=40)).isoformat()
with A.tx() as c:
    c.execute("INSERT INTO shift_days(id, login, date, checklist, updated_at) VALUES(?,?,?,?,?)", ("ira|" + old, "ira", old, "[]", old))
    c.execute("INSERT INTO shift_checks(id, login, date, item, title, done, at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
              (f"ira|{old}|x", "ira", old, "x", "x", 1, old, old))
    c.execute("UPDATE users SET status='blocked' WHERE login='anna'")
timesheet.publish_days(A, T)
check("the days before the window, their ticks and the rows of one dismissed are removed",
      sday(A, "ira", old) is None and not A.q("SELECT 1 FROM shift_checks WHERE date=?", (old,)) and sday(A, "anna") is None)
with A.tx() as c:
    c.execute("UPDATE users SET status='active' WHERE login='anna'")
a_, b_ = timesheet.days_window(T)
check("the window: from the first of the previous month to tomorrow", a_ == (T.replace(day=1) - timedelta(days=1)).replace(day=1)
      and b_ == T + timedelta(days=1), (a_, b_))
check("one login only (the Wi-Fi's pull) touches no other row", (timesheet.publish_days(A, T, logins=["ira"]), sday(A, "olga") is not None)[1])

# ======================================================================== the ticks
it = L2[1]
r = timesheet.check_item(A, "IRA", it["id"], True, at("09:10"))
check("a tick: the row of the person's day and item", r == {"id": f"ira|{DAY}|{it['id']}", "item": it["id"], "done": True, "at": at("09:10")}
      and A.one("SELECT done, title FROM shift_checks WHERE id=?", (r["id"],)) == {"done": 1, "title": it["title"]}, r)
timesheet.check_item(A, "ira", it["id"], False, at("09:12"))
check("… taken back: the same row", A.one("SELECT done, at FROM shift_checks WHERE id=?", (r["id"],)) == {"done": 0, "at": at("09:12")}
      and A.one("SELECT COUNT(*) AS n FROM shift_checks WHERE login='ira'")["n"] == 1)
refuses("an item that is not on the day's list", lambda: timesheet.check_item(A, "ira", "zzzz0000", True, at("09:15")), "Такого пункта нет")
refuses("a day without a list", lambda: timesheet.check_item(A, "ira", it["id"], True, at("09:15", "2020-01-01")), "Такого пункта нет")

# ======================================================================== two computers: the same days are no conflict
B, aB = laptop("B")
timesheet.save_checklist(B, "nurse", L2)
replica.install(A)
replica.stamp(A, "nA")
replica.stamp(B, "nB")
timesheet.phone_mark(B, "ira", "in", at("08:30"), "", "opB00001")  # B saw another arrival before A's marks came
timesheet.publish_days(B, T)
replica.stamp(B, "nB")
items_a = [x for x in replica.changes_since(A, 0, limit=100000) if x["t"] in ("shift_days", "shift_checks", "shift_marks", "work_shifts",
                                                                                "staff_settings", "time_marks")]
items_b = [x for x in replica.changes_since(B, 0, limit=100000) if x["t"] in ("shift_days", "shift_checks", "shift_marks", "work_shifts",
                                                                                "staff_settings", "time_marks")]
replica.apply_versions(B, items_a, "nB")
replica.apply_versions(A, items_b, "nA")
check("two computers' versions of shift_days: no conflict shown",
      not A.q("SELECT 1 FROM sync_conflicts WHERE tbl IN ('shift_days','shift_checks')")
      and not B.q("SELECT 1 FROM sync_conflicts WHERE tbl IN ('shift_days','shift_checks')"))
check("the tick came to B", B.one("SELECT done FROM shift_checks WHERE id=?", (f"ira|{DAY}|{it['id']}",)) == {"done": 0})

# ======================================================================== the cloud of the stock (its protocol, in memory)
class Fake:
    """dd.push / dd.pull of cloud/stock/schema.sql, in memory (as tests/test_nurse_phone_326.py)."""

    def __init__(self):
        self.rows, self.seq, self.devices, self.code = {}, 0, {}, "DDS-TEST-TEST-TEST-TEST"

    def handle(self, path, f, token):
        if path == "/v1/join":
            dev = f"d{len(self.devices) + 1}"
            self.devices[f"tok-{dev}"] = dev
            return {"device": dev, "token": f"tok-{dev}", "tenant": "t1", "name": "Тестовая", "api": 1}
        if token not in self.devices:
            raise stock_cloud.StockCloudError("Этот компьютер отключён от облака склада", 401)
        if path == "/v1/status":
            return {"tenant": "t1", "name": "Тестовая", "seq": self.seq, "phone_code": "ABCD-EFGH", "device": self.devices[token], "devices": []}
        if path == "/v1/push":
            acc = []
            for c in f["changes"]:
                assert c["t"] in stock_cloud.TABLES
                cur = self.rows.get((c["t"], c["k"]))
                if cur and cur["ver"] == c["ver"]:
                    acc.append([c["t"], c["k"]]); continue
                self.seq += 1
                self.rows[(c["t"], c["k"])] = {"t": c["t"], "k": c["k"], "ver": c["ver"], "vv": c["vv"], "row": c["row"], "pbase": c["pbase"],
                                               "pvv": c["pvv"], "origin": (cur or c)["origin"] or c["origin"], "seq": self.seq}
                acc.append([c["t"], c["k"]])
            return {"accepted": acc, "rejected": [], "seq": self.seq, "skipped": []}
        if path == "/v1/pull":
            rows = sorted((r for r in self.rows.values() if r["seq"] > int(f.get("since") or 0)), key=lambda r: r["seq"])[:500]
            return {"rows": copy.deepcopy(rows), "seq": self.seq, "more": False}
        if path == "/v1/staff":
            return {"ok": True, "staff": len(f["staff"])}
        raise stock_cloud.StockCloudError("Не найдено", 404)

    def phone_write(self, node, it):
        n = int(time.time() * 1000)
        self.seq += 1
        self.rows[(it["t"], it["k"])] = {"t": it["t"], "k": it["k"], "ver": f"{n:015d}.{node}.abcdef", "vv": {node: n}, "row": it["row"],
                                         "pbase": None, "pvv": None, "origin": node, "seq": self.seq}


FAKE = Fake()


class FakeHttp:
    def __init__(self, url, token=""):
        self.token = token

    def post(self, path, body=None):
        return json.loads(json.dumps(FAKE.handle(path, json.loads(json.dumps(body or {})), self.token)))


class Mem:
    def __init__(self): self.d = {"url": "", "token": "", "device": "", "tenant": "", "name": "", "last_tenant": ""}
    def load(self): return dict(self.d)
    def save(self, x): self.d.update(x)


C1, _ = laptop("C1")
C2, _ = laptop("C2")
for d_ in (C1, C2):
    timesheet.save_checklist(d_, "nurse", L2)
s1 = stock_cloud.StockCloud(C1, store=Mem(), node="nC1", transport=FakeHttp)
s2 = stock_cloud.StockCloud(C2, store=Mem(), node="nC2", transport=FakeHttp)
s1.join(FAKE.code, "C1")
s2.join(FAKE.code, "C2")
s1.sync()
cday = [x["row"] for (t_, _k), x in FAKE.rows.items() if t_ == "shift_days" and x["row"] and x["row"]["login"] == "ira" and x["row"]["date"] == DAY]
check("the cloud's sync works the days out and sends them (the phone pulls its own)", len(cday) == 1 and cday[0]["plan_start"] == "09:00"
      and json.loads(cday[0]["checklist"]) == L2, cday)
check("… once: the next sync sends no day again", s1.sync()["pushed"] == 0)
s2.sync()
check("C2 works out the same day: no new version, no conflict", s2.sync()["pushed"] == 0
      and not C2.q("SELECT 1 FROM sync_conflicts WHERE tbl='shift_days'"))
# what opShift «check» of the edge function writes for the phone of ira; and a «break» / «back» of the phone
tick = {"id": f"ira|{DAY}|{L2[0]['id']}", "login": "ira", "date": DAY, "item": L2[0]["id"], "title": L2[0]["title"], "done": 1,
        "at": at("09:05"), "updated_at": at("09:05")}
FAKE.phone_write("pdev1", {"t": "shift_checks", "k": replica.ks([tick["id"]]), "row": tick})
for k, (kind, hm) in enumerate((("in", "08:55"), ("break", "12:00"), ("back", "12:40"))):
    m = {"id": f"SM-cl{k:06d}", "login": "ira", "kind": kind, "at": at(hm), "date": DAY, "location_id": "LOC-1", "source": "phone",
         "applied_at": None, "result": None, "created_at": at(hm), "updated_at": at(hm)}
    FAKE.phone_write("pdev1", {"t": "shift_marks", "k": replica.ks([m["id"]]), "row": m})
s2.sync()
check("C2 took the tick", C2.one("SELECT done FROM shift_checks WHERE id=?", (tick["id"],)) == {"done": 1})
check("… and the phone's break into its timesheet (40 min)", tm(C2, "ira") and tm(C2, "ira")[0]["break_min"] == 40, tm(C2, "ira"))
check("… and its day says so", sday(C2, "ira")["break_min"] == 40 and sday(C2, "ira")["came"] == "08:55", dict(sday(C2, "ira")))

# ======================================================================== the phone on the clinic's Wi-Fi
L, aL = laptop("L")
timesheet.save_checklist(L, "nurse", L2)
pl = phone_lan.PhoneLan(aL, L, auth.Auth(L))
ui, pi = pl._user("ira")
uo, po = pl._user("olga")
dev = {"id": "dev1", "login": "ira"}
op = lambda u, p, f, n=[0]: (n.__setitem__(0, n[0] + 1), pl.op(u, p, dev, {"op": f"lanop{n[0]:05d}y", **f}, "127.0.0.1"))[1]  # noqa: E731
refuses("«Перерыв» before the start over Wi-Fi", lambda: op(uo, po, {"kind": "shift", "what": "break"}), "Сначала начните смену")
for _ in range(2):  # (a clock that crosses midnight between the marks: once more)
    day0 = date.today().isoformat()
    rin = op(ui, pi, {"kind": "shift", "what": "in", "location_id": "LOC-1"})
    rb = op(ui, pi, {"kind": "shift", "what": "break"})
    rk = op(ui, pi, {"kind": "shift", "what": "back"})
    if date.today().isoformat() == day0:
        break
check("op «shift» in / break / back: the client's words with the time", rin["message"].startswith("Смена начата в ")
      and rb["kind"] == "break" and rb["message"] == "Перерыв с " + rb["at"][11:16]
      and rk["kind"] == "back" and rk["message"] == "Перерыв закончен в " + rk["at"][11:16], (rin, rb, rk))
refuses("«Закончить перерыв» twice", lambda: op(ui, pi, {"kind": "shift", "what": "back"}), "Перерыв не начат")
item = L2[1]["id"]
rc = op(ui, pi, {"kind": "shift", "what": "check", "item": item, "done": 1})
check("op «shift» check: today's list worked out first, the tick written", rc["done"] is True and rc["message"] == "Отмечено"
      and L.one("SELECT done FROM shift_checks WHERE id=?", (f"ira|{rc['at'][:10]}|{item}",)) == {"done": 1}, rc)
check("… taken back", op(ui, pi, {"kind": "shift", "what": "check", "item": item, "done": 0})["message"] == "Отметка снята")
refuses("… an item that is not on her list", lambda: op(ui, pi, {"kind": "shift", "what": "check", "item": "nope0000", "done": 1}),
        "Такого пункта нет")
op(uo, po, {"kind": "shift", "what": "in"})
op(uo, po, {"kind": "shift", "what": "check", "item": item, "done": 1})
pull = pl.pull(ui, pi, {"since": 0})
rows = pull.get("rows") or pull.get("changes") or []
own = [x for x in rows if x["t"] in ("shift_days", "shift_checks")]
check("her pull: her own days and ticks only", own and all(x["row"] is None or x["row"]["login"] == "ira" for x in own)
      and any(x["t"] == "shift_days" and x["row"] and x["row"]["date"] == date.today().isoformat() for x in own)
      and any(x["t"] == "shift_checks" for x in own), [(x["t"], (x["row"] or {}).get("login")) for x in own][:12])
check("the Wi-Fi's op and filter", phone_lan.OPS["shift"][2] is phone_lan.PhoneLan._shift and phone_lan.OWN_T == {"shift_days", "shift_checks"})

# ======================================================================== the edge function
fn = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")
tables = fn[fn.index("const TABLES"):fn.index("];", fn.index("const TABLES"))]
check("the edge function: shift_days and shift_checks among its tables", '"shift_days"' in tables and '"shift_checks"' in tables)
pp = fn[fn.index("async function ppull"):fn.index("async function ppull") + 2500]
check("ppull: one's own days and ticks only (login), a deleted row to all", "OWN_T.has(x.t)" in pp and "!x.row ||" in pp
      and 'const OWN_T = new Set(["shift_days", "shift_checks"])' in fn)
osh = fn[fn.index("async function opShift("):fn.index("async function opShiftCheck")]
check("opShift: in / out / break / back by the rules, check to opShiftCheck", 'if (f.what === "check") return opShiftCheck(ctx, f);' in osh
      and '["in", "out", "break", "back"].includes(f.what)' in osh and "markRule(kind," in osh and "MARK_MSG[kind]" in osh)
check("the same op again answers with the mark it made (a lost answer is no refusal), only the person's own",
      "const had = await one(ctx, SHIFT_T, id);" in osh and 'String(had.data.login || "").toLowerCase() === login' in osh
      and osh.index("const had") < osh.index("markRule(kind,"))
check("the rules and words as the computer's", all(x in fn for x in ('"Сначала начните смену"', '"Перерыв уже идёт"', '"Перерыв не начат"',
                                                                      'in: "Смена начата в "', 'out: "Смена завершена в "', 'break: "Перерыв с "',
                                                                      'back: "Перерыв закончен в "')))
ock = fn[fn.index("async function opShiftCheck"):fn.index("async function opShiftCheck") + 1200]
lit = ock[ock.index("row: {") + 6:ock.index("} }]")]
keys = set(re.findall(r"(?:^|,)\s*(\w+)(?=\s*(?::|,|$))", lit.strip()))
check("opShiftCheck: an item of her day's list, the row of the tick, nothing of a patient", "one(ctx, DAYS_T, login" in ock
      and "Такого пункта нет в чек-листе смены" in ock and "patient" not in ock.lower()
      and keys == {"id", "login", "date", "item", "title", "done", "at", "updated_at"}, keys)

# ======================================================================== the phone app
app = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")
check("the phone pulls its own days and ticks", 'const PERSONAL = new Set(["shift_marks", "staff_tasks", "shift_days", "shift_checks"])' in app
      and 'else if (t === "shift_days")' in app and 'else if (t === "shift_checks")' in app)
check("the routes of «Моя смена»", 'case "shift": return p[1] === "list" ? viewShiftList() : p[1] === "results" ? viewShiftResults() : '
      'p[1] === "history" ? viewShiftHistory(qs) : viewShift();' in app)
check("the client's words on the phone", 'const MARK_T = { in: "Начать смену", out: "Завершить смену", break: "Перерыв", back: "Закончить перерыв" };' in app
      and "Я на месте" not in app.split("function shiftCard")[1].split("function nurseGo")[0] and "Я снова на месте" in app)
vn = app[app.index("function viewNurse"):app.index("function nurseGo")]
check("the home: the card «Моя смена» on top (four states), the task card and the tiles under it",
      "${shiftCard(c)}${taskCardHtml(mt)}" in vn and all(x in vn for x in ('id="msStart"', 'id="msBreak"', 'id="msBack"', 'id="msAgain"', "не начата",
                                                                "Смена завершена в&nbsp;", "Начать смену")))
check("the stock manager's home (3.28) has the same card, her shift marked without a cabinet",
      "${shiftCard()}${taskCardHtml(mt)}" in app and "const shiftCab = () => (nurse() ? cab() : undefined);" in app
      and '(c === undefined ? (b.disabled = true, markShift("in", "")) : withCab(' in app and "const c = shiftCab(), d = today()" in app
      and "function shiftHtml" not in app and 'id="came"' not in app)
check("the screen: the timer, «Завершить смену» asked first, «Перерыв», the current task, the plan, the rows",
      all(x in vn for x in ('id="msClk"', 'id="msEnd"', "confirm(\"Завершить смену?", "Текущая задача", "Отметить выполнение",
                            "План смены", "Задачи на смену", "Поручения", "Результаты смены", "История смен")))
check("the ticks: the op «shift» check, quiet, at once on the screen", 'kind: "shift", what: "check", item: it.id' in vn
      and "S.ticks" in vn and ", true)" in vn)
check("a tick in the queue is not a mark of the shift", 'q.body.kind === "shift" && q.body.what !== "check"' in app)
check("the timer ticks only on its own screen", "clearInterval(S.tick); S.tick = null;" in app and "S.tick = setInterval(" in vn)
check("no inline styles (the page allows none): the bars' widths from data-pct", "style=" not in vn and "function widths(" in app
      and 'data-pct="${pct(' in vn)
code = re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", vn, flags=re.S))  # (the comments say «never the patients»)
check("the doctors of her chair, never the patients", "doctorsOf(c)" in code and "patient" not in code.lower())
check("the styles of the card and the screen; big buttons (60 px and more)", all(x in css for x in (".ms-card{", ".ms-st{", ".ms-btns button{min-height:62px",
                                                                                                   ".ms-acts>*{min-height:60px", ".ms-ck{", ".ms-mon button{flex:none;width:60px;height:60px",
                                                                                                   ".ms-card.brk{", ".ms-chip.now{")))
check("the old green strip is gone", ".came{" not in css and ".shift{" not in css and "shiftNow" not in app and "dayPlan" not in app)
check("the phone's files are cached anew (after 3.28's 11)", int(re.search(r'const V = "dd-stock-(\d+)"', sw).group(1)) >= 12)

# ======================================================================== the program and the visual QA
idx = (ROOT / "app" / "ui" / "index.html").read_text(encoding="utf-8")
fs = (ROOT / "app" / "ui" / "finstaff.js").read_text(encoding="utf-8")
shj = (ROOT / "app" / "ui" / "shifts.js").read_text(encoding="utf-8")
check("«Графики работы» → «Чек-лист смены» for those who keep the schedules or the staff",
      '<button data-k="list" data-perm-any="shifts_edit,staff"' in idx and 'if (S.shTab === "list") return loadShiftLists();' in shj
      and "async function loadShiftLists()" in fs and "function editShiftList(key)" in fs and "api.shift_list_save(key," in fs)
check("the correction of a day has the break (empty is not 0); the settings have the usual break", 'id="tmB"' in fs
      and 'break_min: $("#tmB").value, note' in fs
      and 'id="tgB"' in fs and 'break_usual: $("#tgB").value' in fs and "перерыв ${c.break} мин" in fs)
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("the visual QA walks the new screens", all(x in vq for x in ('"#/shift"', '"#/shift/list"', '"#/shift/results"', '"#/shift/history"',
                                                                  "phone/nurse-shift-break", "phone/nurse-home-break", "phone/nurse-shift-left",
                                                                  '"#msStart"', '"shifts/list-edit"', '"shifts/mark-edit"')))

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
