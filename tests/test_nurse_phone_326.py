"""3.26 the nurse's phone, part A: «Я на месте» / «Ухожу» as rows of `shift_marks` (the cloud of the stock, or the computer on
the clinic's Wi-Fi), which every computer puts into its own timesheet once and the same whatever the order; a mark made at the
computer leaves a row too; the doctors' hours by chair for the phone (`doc_hours`, no patients) written only by the computer that
talks to Dentist Plus and only when they changed; the table travels with the replica and the cloud of the stock (CATCHUP 3.26);
a phone sees only its own person's marks; the edge function and the phone app carry the routes, the op and the screens."""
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
import dp_main  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
import stock_cloud  # noqa: E402
import timesheet  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]
DAY = "2026-12-04"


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
    """A computer of the clinic: the same two nurses (accounts made here), two cabinets with a chair."""
    d = dbm.DB(Path(tempfile.mkdtemp()) / f"{name}.db")
    a = Api(d, W())
    auth.Auth(d)
    with d.tx() as c:
        for lg, nm in (("ira", "Смирнова Ирина Петровна"), ("olga", "Козлова Ольга")):
            c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,?,?)",
                      (lg, nm, "Медсестра", "nurse", "active", "2025-01-01"))
        for lid, nm, ch in (("LOC-1", "Кабинет 1", "Кресло 1"), ("LOC-2", "Кабинет 2", "Кресло 2")):
            c.execute("INSERT INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
                      "VALUES(?,?,'cabinet','',?,1,0,'','2026-12-01','2026-12-01')", (lid, nm, ch))
    replica.install(d)
    return d, a


def tm(d, login, day=DAY):
    return d.q("SELECT came, \"left\", edited FROM time_marks WHERE id=?", (f"login:{login}|{day}",))


def row(d, login, kind, at, rid, source="phone"):
    with d.tx() as c:
        c.execute("INSERT INTO shift_marks(id, login, kind, at, date, location_id, source, applied_at, result, created_at, updated_at) "
                  "VALUES(?,?,?,?,?,'LOC-1',?,NULL,NULL,?,?)", (rid, login, kind, at, at[:10], source, at, at))


def done(d, rid):
    r = d.one("SELECT result FROM shift_marks_done WHERE id=?", (rid,))
    return r and r["result"]


def dirty(d, tbl):
    return d.one("SELECT COUNT(*) AS n FROM sync_dirty WHERE tbl=?", (tbl,))["n"]


def sync(src, node_src, dst, node_dst, only=None):
    """What two computers do (stamp → versions); `only` = the tables that travel (the cloud of the stock carries no time_marks)."""
    replica.stamp(src, node_src)
    items = [x for x in replica.changes_since(src, 0, limit=100000) if not only or x["t"] in only]
    return replica.apply_versions(dst, items, node_dst)


# ======================================================================== the replica and the cloud's tables
check("shift_marks is replicated, its own record of what was applied is not",
      "shift_marks" in replica.BY_NAME and "shift_marks_done" not in replica.BY_NAME)
check("CATCHUP 3.26 or later: a computer still on 3.25 skipped the marks", tuple(map(int, replica.CATCHUP.split("."))) >= (3, 26), replica.CATCHUP)
check("the cloud of the stock carries shift_marks (laptop side)", "shift_marks" in stock_cloud.TABLES)
d0 = dbm.DB(Path(tempfile.mkdtemp()) / "c.db")
Api(d0, W())
replica.install(d0)
with d0.tx() as c:
    c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('catchup', '3.24')")
    c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('scloud_seq', '77')")
replica.install(d0)
check("the catch-up of 3.26 asks the cloud of the stock for everything again",
      d0.one("SELECT v FROM sync_state WHERE k='catchup'")["v"] == replica.CATCHUP and not d0.one("SELECT v FROM sync_state WHERE k='scloud_seq'"))
check("a row of shift_marks made here is a change to send", (row(d0, "x", "in", DAY + " 08:00:00", "SM-c1"), replica.stamp(d0, "nC"),
      d0.one("SELECT 1 AS x FROM sync_rows WHERE tbl='shift_marks'"))[2] is not None)

# ======================================================================== the marks on one computer
A, aA = laptop("A")
r = timesheet.phone_mark(A, "ira", "in", DAY + " 08:52:10", "LOC-1", "op00000001")
check("«Я на месте» from the phone (Wi-Fi): the row of the phone", r["id"] == "SM-op00000001"
      and A.one("SELECT login, kind, location_id, source FROM shift_marks WHERE id='SM-op00000001'")
      == {"login": "ira", "kind": "in", "location_id": "LOC-1", "source": "phone"}, r)
check("… is in this computer's timesheet at once, at the phone's time", tm(A, "ira") == [{"came": "08:52", "left": None, "edited": 0}], tm(A, "ira"))
check("… recorded as applied here, the replicated row untouched",
      done(A, "SM-op00000001") == "ok" and A.one("SELECT applied_at FROM shift_marks WHERE id='SM-op00000001'")["applied_at"] is None)
timesheet.phone_mark(A, "ira", "in", DAY + " 08:52:10", "LOC-1", "op00000001")
check("the same operation again: one row, one mark", A.one("SELECT COUNT(*) AS n FROM shift_marks WHERE login='ira'")["n"] == 1
      and tm(A, "ira")[0]["came"] == "08:52")
refuses("«Ухожу» before «Я на месте» is refused", lambda: timesheet.phone_mark(A, "olga", "out", DAY + " 09:00:00", "", "op00000002"),
        "Сначала начните смену")  # 3.29: «Начать смену» / «Завершить смену»
check("… and leaves no row", not A.one("SELECT 1 AS x FROM shift_marks WHERE login='olga'"))
refuses("an unknown mark is refused", lambda: timesheet.phone_mark(A, "ira", "lunch", DAY + " 12:00:00"), "Неизвестная отметка")
timesheet.phone_mark(A, "ira", "out", DAY + " 18:02:00", "LOC-1", "op00000003")
check("«Ухожу»: the leaving", tm(A, "ira") == [{"came": "08:52", "left": "18:02", "edited": 0}], tm(A, "ira"))

# the same whatever the order and however many times (the rows meet a computer by two roads: the cloud and the clinic network)
u = dict(A.one("SELECT * FROM users WHERE login='ira'"))
at = lambda hm: datetime.strptime(f"{DAY} {hm}", "%Y-%m-%d %H:%M")  # noqa: E731
timesheet.apply_mark(A, u, "in", at("08:52"))
timesheet.apply_mark(A, u, "out", at("13:00"))
check("a mark that came again or late changes nothing (an arrival inside the day never opens it again)",
      timesheet.apply_mark(A, u, "in", at("14:00")) == "ok" and tm(A, "ira")[0]["left"] == "18:02", tm(A, "ira"))
timesheet.apply_mark(A, u, "in", at("08:40"))
check("the earliest arrival of the day is kept", tm(A, "ira")[0]["came"] == "08:40", tm(A, "ira"))
timesheet.apply_mark(A, u, "in", at("19:10"))
check("an arrival after the leaving opens the day again (she came back)", tm(A, "ira")[0]["left"] is None, tm(A, "ira"))
timesheet.apply_mark(A, u, "out", at("20:30"))
timesheet.apply_mark(A, u, "out", at("19:00"))
check("the latest leaving is kept", tm(A, "ira")[0]["left"] == "20:30", tm(A, "ira"))
check("a leaving without an arrival is not written", timesheet.apply_mark(A, u, "out", at("10:00").replace(day=5)) == "Сначала отметьте приход"
      and not tm(A, "ira", "2026-12-05"))
with A.tx() as c:
    c.execute("UPDATE time_marks SET came='09:00', \"left\"=NULL, edited=1 WHERE id=?", ("login:ira|" + DAY,))
timesheet.apply_mark(A, u, "in", at("08:30"))
check("a day corrected by hand keeps its arrival", tm(A, "ira")[0]["came"] == "09:00", tm(A, "ira"))
timesheet.apply_mark(A, u, "out", at("17:00"))
timesheet.apply_mark(A, u, "out", at("18:30"))
check("… and gets only an empty time filled", tm(A, "ira")[0]["left"] == "17:00", tm(A, "ira"))

# a mark of someone this computer does not know yet waits, then is given up; a broken time is put aside
row(A, "ghost", "in", DAY + " 08:00:00", "SM-ghost")
check("an unknown employee's mark waits", timesheet.apply_phone_marks(A, today=date(2026, 12, 6)) == 0 and not done(A, "SM-ghost"))
check("… and is given up after some days", timesheet.apply_phone_marks(A, today=date(2026, 12, 8)) == 1
      and done(A, "SM-ghost") == "сотрудник не найден на этом компьютере", done(A, "SM-ghost"))
row(A, "ira", "in", "вчера утром", "SM-bad")
check("a broken time is put aside", timesheet.apply_phone_marks(A) == 1 and done(A, "SM-bad") == "неверное время отметки")
with A.tx() as c:
    c.execute("DELETE FROM shift_marks WHERE id IN ('SM-ghost', 'SM-bad')")
check("applying writes nothing to send of shift_marks (no clash between computers)",
      not A.one("SELECT 1 AS x FROM shift_marks WHERE COALESCE(applied_at, '')<>'' AND source='phone'"))

# the button of the program: the phone shows the same day, the other computers put it into their timesheets
o = dict(A.one("SELECT * FROM users WHERE login='olga'"))
aA._ts.clock(o, "in", now=datetime(2026, 12, 4, 9, 5))
pc = A.one("SELECT * FROM shift_marks WHERE login='olga'")
check("«Я пришёл» at the computer leaves a row for the phone", pc and pc["id"].startswith("SMC-") and pc["source"] == "pc"
      and pc["kind"] == "in" and pc["at"] == DAY + " 09:05:00" and done(A, pc["id"]) == "ok", pc)
check("… applied here already: not again", timesheet.apply_phone_marks(A) == 0 and tm(A, "olga")[0]["came"] == "09:05")
aA._ts.clock(o, "in", now=datetime(2026, 12, 4, 9, 6), source="phone")
check("a mark the computer applies for a phone leaves no second row", A.one("SELECT COUNT(*) AS n FROM shift_marks WHERE login='olga'")["n"] == 1)

# ======================================================================== two computers: each applies every mark once
B, aB = laptop("B")
with A.tx() as c:  # A's day of ira back to what the phone said
    c.execute("DELETE FROM time_marks")
    c.execute("DELETE FROM shift_marks_done WHERE id LIKE 'SM-%'")
timesheet.apply_phone_marks(A)
sync(A, "nA", B, "nB", only={"shift_marks"})  # laptops that meet only through the cloud of the stock
check("B has the rows (nothing of time_marks came)", B.one("SELECT COUNT(*) AS n FROM shift_marks")["n"] == 3 and not B.q("SELECT * FROM time_marks"))
n = timesheet.apply_phone_marks(B)
check("B puts every mark into its own timesheet: the phone's and the computer's", n == 3
      and tm(B, "ira") == [{"came": "08:52", "left": "18:02", "edited": 0}] and tm(B, "olga")[0]["came"] == "09:05", (n, tm(B, "ira"), tm(B, "olga")))
check("B sends nothing back of them", dirty(B, "shift_marks") == 0 and timesheet.apply_phone_marks(B) == 0)
sync(A, "nA", B, "nB")
sync(B, "nB", A, "nA")
for nm, d in (("A", A), ("B", B)):
    check(f"{nm}: after the clinic network one day of ira, the same times", tm(d, "ira") == [{"came": "08:52", "left": "18:02", "edited": 0}], tm(d, "ira"))
    check(f"{nm}: nothing applied twice", timesheet.apply_phone_marks(d) == 0)
check("the timesheets of A and B agree", tm(A, "olga") == tm(B, "olga") and len(A.q("SELECT * FROM time_marks")) == len(B.q("SELECT * FROM time_marks")))

# ======================================================================== the cloud of the stock (its protocol, in memory)
class Fake:
    """dd.push / dd.pull / dd.write of cloud/stock/schema.sql, in memory (as tests/test_stock_cloud.py)."""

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
s1 = stock_cloud.StockCloud(C1, store=Mem(), node="nC1", transport=FakeHttp)
s2 = stock_cloud.StockCloud(C2, store=Mem(), node="nC2", transport=FakeHttp)
s1.join(FAKE.code, "C1")
s2.join(FAKE.code, "C2")
s1.sync()
s2.sync()
# what opShift of the edge function writes for the phone of ira
mark = {"id": "SM-cloudop0001", "login": "ira", "kind": "in", "at": "2026-12-03 08:47:31", "date": "2026-12-03", "location_id": "LOC-1",
        "source": "phone", "applied_at": None, "result": None, "created_at": "2026-12-03 08:47:31", "updated_at": "2026-12-03 08:47:31"}
FAKE.phone_write("pdev1", {"t": "shift_marks", "k": replica.ks([mark["id"]]), "row": mark})
r1 = s1.sync()
check("C1 took the phone's mark from the cloud and put it into its timesheet", r1["ok"]
      and tm(C1, "ira", "2026-12-03") == [{"came": "08:47", "left": None, "edited": 0}], (r1, tm(C1, "ira", "2026-12-03")))
check("… sending nothing back", s1.pending() == 0 and s1.sync()["pushed"] == 0, s1.pending())
s2.sync()
check("C2 (the cloud only, no clinic network) applies it too", tm(C2, "ira", "2026-12-03") == [{"came": "08:47", "left": None, "edited": 0}])
o1 = dict(C1.one("SELECT * FROM users WHERE login='olga'"))
timesheet.Timesheet(C1).clock(o1, "in", now=datetime(2026, 12, 3, 9, 1))
s1.sync()
pcrow = [x for (t, _k), x in FAKE.rows.items() if t == "shift_marks" and x["row"] and x["row"]["login"] == "olga"]
check("a mark made at C1 goes to the cloud (the phone of olga shows it)", len(pcrow) == 1 and pcrow[0]["row"]["source"] == "pc", pcrow)
s2.sync()
check("… and into C2's timesheet", tm(C2, "olga", "2026-12-03") == [{"came": "09:01", "left": None, "edited": 0}], tm(C2, "olga", "2026-12-03"))

# ======================================================================== the doctors' hours by chair (no patients)
check("short names hold their initials together", stock_cloud.short_name("Иванов Андрей Петрович") == "Иванов А. П."
      and stock_cloud.short_name("Петрова Мария") == "Петрова М." and stock_cloud.short_name("Сидоров") == "Сидоров")
H, _ = laptop("H")
T0 = date(2026, 12, 4)
d1, d2, d3 = T0.isoformat(), (T0 + timedelta(days=1)).isoformat(), (T0 + timedelta(days=2)).isoformat()
H.meta_set("dp_chairs", json.dumps([{"id": 3, "title": "Кресло 1"}, {"id": 4, "title": "Кресло 2"}], ensure_ascii=False))
with H.tx() as c:
    c.execute("INSERT INTO doctors(id, name, branch_id, data, synced_at) VALUES('7', 'Иванов Андрей Петрович', NULL, '{}', '2026-12-01')")
    c.execute("INSERT INTO doctors(id, name, branch_id, data, synced_at) VALUES('8', 'Петрова Мария', NULL, '{}', '2026-12-01')")
    for doc, dd_, ch, f, t in (("8", d1, "3", "15:00", "21:00"), ("7", d1, "3", "09:00", "15:00"), ("7", d1, "", "08:00", "09:00"),
                              ("8", d2, "4", "10:00", "14:00"), ("7", d3, "3", "09:00", "15:00"), ("9", d1, "4", "09:00", "12:00")):
        c.execute("INSERT INTO dp_schedule(doctor_id, day, chair_id, branch_id, time_from, time_to, synced_at) VALUES(?,?,?,?,?,?,?)",
                  (doc, dd_, ch, "", f, t, "2026-12-01"))
    c.execute("INSERT INTO patients(id, name, phone) VALUES('p1', 'Сидоров Пётр Ильич', '+7 900 111-22-33')")
v = stock_cloud.doctor_hours(H, T0)
check("today and tomorrow, by the chair's title, in time order", v == {"days": {
    d1: [{"chair": "Кресло 1", "doctor": "Иванов А. П.", "from": "09:00", "to": "15:00"},
         {"chair": "Кресло 1", "doctor": "Петрова М.", "from": "15:00", "to": "21:00"}],
    d2: [{"chair": "Кресло 2", "doctor": "Петрова М.", "from": "10:00", "to": "14:00"}]}}, v)
blob = json.dumps(v, ensure_ascii=False)
check("a shift without a chair and an unknown doctor are left out; nothing of the patients",
      "08:00" not in blob and "Сидоров" not in blob and "900" not in blob
      and all(set(x) == {"chair", "doctor", "from", "to"} for xs in v["days"].values() for x in xs), blob)

sh = stock_cloud.StockCloud(H, store=Mem(), node="nH", transport=FakeHttp)
role, login = ["follower"], [True]
dp_main.role, dp_main._has_login = (lambda db: role[0]), (lambda s=None: login[0])
hours = lambda: H.one("SELECT v, updated_at FROM stock_settings WHERE k='doc_hours'")  # noqa: E731
check("another computer than the one of Dentist Plus writes nothing", sh._publish_hours(T0) is False and hours() is None)
role[0], login[0] = "main", False
check("the main one without the login of Dentist Plus (demo) writes nothing", sh._publish_hours(T0) is False and hours() is None)
login[0] = True
with H.tx() as c:
    c.execute("DELETE FROM sync_dirty")
check("the main one with its login writes the hours", sh._publish_hours(T0) is True and json.loads(hours()["v"])["days"] == v["days"], hours())
check("… as a replicated setting of the stock (it goes to the cloud and the phones)", dirty(H, "stock_settings") == 1)
first = hours()
with H.tx() as c:
    c.execute("DELETE FROM sync_dirty")
check("nothing changed: nothing written", sh._publish_hours(T0) is False and hours() == first and dirty(H, "stock_settings") == 0)
with H.tx() as c:
    c.execute("UPDATE dp_schedule SET time_to='16:00' WHERE doctor_id='7' AND day=?", (d1,))
check("the schedule changed: written again", sh._publish_hours(T0) is True and '"16:00"' in hours()["v"])
role[0] = "solo"
check("a computer on its own (solo) is the one of Dentist Plus", sh._publish_hours(T0 + timedelta(days=1)) is True
      and d3 in json.loads(hours()["v"])["days"])

# ======================================================================== the phone on the clinic's Wi-Fi
L, aL = laptop("L")
pl = phone_lan.PhoneLan(aL, L, auth.Auth(L))
ui, pi = pl._user("ira")
uo, po = pl._user("olga")
dev = {"id": "dev1", "login": "ira"}
check("a nurse may use the phone of the stock", ui and {"stock_view", "stock_ops"} <= pi, pi)
op = lambda u, p, f, n=[0]: (n.__setitem__(0, n[0] + 1), pl.op(u, p, dev, {"op": f"lanop{n[0]:05d}x", **f}, "127.0.0.1"))[1]  # noqa: E731
for _ in range(2):  # (a clock that crosses midnight between the two marks: once more)
    day0 = date.today().isoformat()
    rin = op(ui, pi, {"kind": "shift", "what": "in", "location_id": "LOC-1"})
    rout = op(ui, pi, {"kind": "shift", "what": "out", "location_id": "LOC-1"})
    if date.today().isoformat() == day0:
        break
check("op «shift» in: the mark, the message with the time", rin["kind"] == "in" and rin["message"].startswith("Смена начата в ")
      and rin["message"].endswith(rin["at"][11:16]), rin)
check("op «shift» out", rout["kind"] == "out" and rout["message"].startswith("Смена завершена в "), rout)
tl = tm(L, "ira", rin["at"][:10])
check("… in the timesheet of this computer at once", tl and tl[0]["came"] == rin["at"][11:16] and tl[0]["left"], tl)
refuses("«Ухожу» first over Wi-Fi is refused", lambda: op(uo, po, {"kind": "shift", "what": "out"}), "Сначала начните смену")
refuses("a cabinet that is not there is refused", lambda: op(uo, po, {"kind": "shift", "what": "in", "location_id": "LOC-x"}), "Кабинет не найден")
refuses("an unknown mark is refused", lambda: op(uo, po, {"kind": "shift", "what": "lunch"}), "Неизвестная отметка")  # 3.29: «break» is one
timesheet.Timesheet(L).clock(dict(L.one("SELECT * FROM users WHERE login='olga'")), "in", now=datetime.now())
with L.tx() as c:
    c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES('doc_hours', ?, '2026-12-04')", (json.dumps({"days": {}}),))
pull_i = pl.pull(ui, pi, {"since": 0})["rows"]
pull_o = pl.pull(uo, po, {"since": 0})["rows"]
mi = [x for x in pull_i if x["t"] == "shift_marks"]
mo = [x for x in pull_o if x["t"] == "shift_marks"]
check("a phone pulls its own person's marks only", len(mi) == 2 and all(x["row"]["login"] == "ira" for x in mi)
      and len(mo) == 1 and mo[0]["row"]["login"] == "olga" and mo[0]["row"]["source"] == "pc", (mi, mo))
check("the doctors' hours come to the nurse's phone", any(x["t"] == "stock_settings" and x["row"] and x["row"]["k"] == "doc_hours" for x in pull_i))
with L.tx() as c:
    c.execute("DELETE FROM shift_marks WHERE login='olga'")
gone = [x for x in pl.pull(ui, pi, {"since": 0})["rows"] if x["t"] == "shift_marks" and x["row"] is None]
check("a deleted mark goes to every phone (it carries nobody's data)", len(gone) == 1, gone)

# ======================================================================== the edge function and the phone app
fn = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")
tables = re.search(r"const TABLES = \[([^\]]+)\]", fn).group(1)
check("the edge function: shift_marks among its tables", '"shift_marks"' in tables)
pp = fn[fn.index("async function ppull"):fn.index("async function ppull") + 2500]
check("ppull: one's own marks only (login), a deleted row to all",
      "x.t === SHIFT_T" in pp and "String(x.row.login || \"\").toLowerCase() === String(ctx.user.login).toLowerCase()" in pp and "!x.row ||" in pp)
osh = fn[fn.index("async function opShift"):fn.index("const OPS")]
check("opShift: the rights of a phone, the cabinet checked, «out» only after «in», the op's id, the clinic's time",
      "need(ctx," in osh and "await place(ctx, lid)" in osh and "markRule(kind," in osh and "Сначала начните смену" in fn and '"SM-" + clean(f.op, 80)' in osh
      and "localNow(ctx)" in osh and "shift: opShift" in fn)
lit = osh[osh.index("row: {") + 6:osh.index("} }]")]
keys = {x.split(":")[0].strip() for x in lit.split(",") if x.strip()}
check("opShift's row: nothing of a patient", "patient" not in osh.lower()
      and keys == {"id", "login", "kind", "at", "date", "location_id", "source", "applied_at", "result", "created_at", "updated_at"}, keys)
check("the Wi-Fi of the clinic: the same op and filter", phone_lan.OPS["shift"][2] is phone_lan.PhoneLan._shift and phone_lan.SHIFT_T == "shift_marks")

app = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")
check("a nurse on the phone: stock_ops without editing or approving the stock",
      'const nurse = () => { const p = (S.user && S.user.perms) || []; return p.includes("stock_ops") && !p.includes("stock_edit") && !p.includes("stock_approve"); };' in app)
check("routes: her home, «Записать расход», «Получить со склада», the tiles of the forms",
      'case undefined: return nurse() ? viewNurse() : director() ? viewDirector() : chief() ? viewChief() : manager() ? viewManager() : viewHome();' in app and 'case "use": return viewUse(qs);' in app
      and 'case "get": return viewGet();' in app and 'case "n": return nurseGo(p[1]);' in app)
ng = app[app.index("function nurseGo"):app.index("function viewGet")]
check("the tiles put her cabinet into the usual forms", all(f"{k}:" in ng for k in ("request", "writeoff", "return", "take", "cabinet"))
      and "#/do/request?new=1&loc=" in ng and "#/do/transfer?new=1&from=" in ng and "#/stock?loc=" in ng)
check("«Начать смену» / «Завершить смену» send the op «shift»", 'kind: "shift", what, location_id: c || ""' in app and 'markShift("in", cc)' in app
      and 'markShift("out", c)' in app)  # 3.28: the top «Д» is shared with the manager (no cabinet); 3.29: the card «Моя смена»
check("the doctor of her chair from «doc_hours»", 'D.set.get("doc_hours")' in app and "chairNorm(x.chair) === ch" in app)
_keep = re.search(r"function render\(\) \{[^\n]*\n[^\n]*/\^#\\/\(([^)]*)\)/", app)  # 3.25 added «pw»: the routes, not one line
check("a form or a step being filled is not redrawn by new data",
      bool(_keep) and {"do", "pin", "who", "use", "n\\/"} <= set(_keep.group(1).split("|")))
check("«Записать расход» sends the usual «use» of her cabinet", 'kind: "use", lines: [{ material_id: m.id, qty: String(n) }], location_id: c' in app)
pics = re.findall(r'\.\.\.\[([^\]]+)\]\.map\(\(n\) => `img/\$\{n\}\.webp`\)', sw)
names = re.findall(r'"(\w+)"', pics[0]) if pics else []
check("the pictures of materials are kept offline and are there", names and all((ROOT / "phone" / "img" / f"{n}.webp").exists() for n in names)
      and all(f'"{n}"' in app or f"{n}" in app for n in names), names)
check("the nurse's buttons are big (60 px): the forms, the ready numbers, the stepper's neighbours, the buttons of the shift",
      ".nurse .btn{min-height:60px" in css and ".qchips button{flex:1;height:60px" in css and ".nurse .seg button{min-height:60px" in css
      and ".ms-btns button{min-height:62px" in css and "min-height:70px" in css and ".nu .sheet .btn{min-height:60px" in css)
check("the card of step 2 has its own class (.one is the column of buttons of every screen)",
      ".ucard{" in css and not re.search(r"(^|\n)\.one\{", css) and 'class="ucard"' in app and 'class="acts one' in app)
check("a number held with its unit in the names of materials", "const GLUE_UNIT" in app and "mname(m)" in app)
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("visual QA has the nurse's track (both sizes, the targets of 60 px)", "async def nurse_track" in vq and "nurse_track(browser, ids)" in vq
      and "NURSE_SIZES = [(390, 844), (320, 640)]" in vq and "small-target" in vq)

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
