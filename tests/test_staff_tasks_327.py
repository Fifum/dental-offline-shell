"""3.27 «Задачи»: a task one employee sets for another (the right «Задачи сотрудникам: ставить», the director's by default),
seen in the program (the bell, the window «Задачи») and in the phone, marked «Сделано» by the one who got it. The rows of
`staff_tasks` travel with the replica and the cloud of the stock (CATCHUP 3.27); a phone pulls the tasks given to its person or
set by them (every task with the right), a position without the stock pulls too (only its own rows); the ops `task_done` (the
assignee only) and `task_add` (with the right) on the clinic's Wi-Fi and in the edge function; the due's state and label by the
clock (run with tests/run_dated.py --only staff_tasks)."""
import copy
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["DD_STOCK_CLOUD_DEMO"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
import staff_tasks as stm  # noqa: E402
import stock_cloud  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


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


PEOPLE = (("boss", "Кравцова Ольга Петровна", "Директор", "director"), ("ira", "Смирнова Ирина", "Медсестра", "nurse"),
          ("anna", "Белова Анна", "Менеджер склада", "stock_manager"), ("doc", "Иванов Сергей", "Врач", "doctor"),
          ("gone", "Уволенная Вера", "Медсестра", "nurse"))


def laptop(name):
    d = dbm.DB(Path(tempfile.mkdtemp()) / f"{name}.db")
    a = Api(d, W())
    auth.Auth(d)
    with d.tx() as c:
        for lg, nm, pos, role in PEOPLE:
            c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,?,?)",
                      (lg, nm, pos, role, "dismissed" if lg == "gone" else "active", "2025-01-01"))
    replica.install(d)
    return d, a


def user(d, login):
    return dict(d.one("SELECT * FROM users WHERE login=?", (login,)))


def as_(u, fn):
    auth.set_current_user(u)
    try:
        return fn()
    finally:
        auth.set_current_user(None)


# ======================================================================== the right, the replica, the cloud's tables
check("the right «Задачи сотрудникам: ставить» comes after the older ones (the order of the saved lists; 3.30 adds its own after it)",
      ("tasks_assign", "Задачи сотрудникам: ставить") in auth.PERMS
      and all(auth.PERM_KEYS.index(k) > auth.PERM_KEYS.index("tasks_assign") for k in ("stock_control", "stock_control_all"))
      and auth.PERM_KEYS.index("tasks_assign") == auth.PERM_KEYS.index("stock_control") - 1)
check("… in the group «Управление»", "tasks_assign" in dict(auth.PERM_GROUPS)["Управление"])
check("the director has it, no base position has it (3.30: but the управляющий)", "tasks_assign" in auth.ROLES["director"]["perms"]
      and "tasks_assign" in auth.ROLES["chief"]["perms"]
      and not any("tasks_assign" in v["perms"] for k, v in auth.ROLES.items() if k not in ("director", "chief")))
check("a position saved before 3.27 does not get it by itself",
      "tasks_assign" not in auth._merge(["stock_view"], auth.PERM_KEYS[:auth.PERM_KEYS.index("tasks_assign")], auth.ROLES["nurse"]["perms"]))
check("… a position given it has it", "tasks_assign" in auth._merge(["stock_view", "tasks_assign"], auth.PERM_KEYS, []))
mp = auth.METHOD_PERMS
check("one's own tasks for everyone; setting, cancelling and the people with the right",
      mp["tasks"] == mp["task_done"] == auth.ANY_USER and mp["task_add"] == mp["task_cancel"] == mp["task_people"] == "tasks_assign")
check("the journal keeps setting, doing and cancelling", {"task_add", "task_done", "task_cancel"} <= set(auth.AUDITED))
check("staff_tasks is replicated", "staff_tasks" in replica.BY_NAME)
check("CATCHUP 3.27 or later: a computer still on 3.26 skipped the tasks", tuple(map(int, replica.CATCHUP.split("."))) >= (3, 27), replica.CATCHUP)
check("the cloud of the stock carries staff_tasks (laptop side)", "staff_tasks" in stock_cloud.TABLES)
d0 = dbm.DB(Path(tempfile.mkdtemp()) / "c.db")
Api(d0, W())
replica.install(d0)
with d0.tx() as c:
    c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('catchup', '3.26')")
    c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('scloud_seq', '77')")
replica.install(d0)
check("the catch-up of 3.27 (or a later one) asks the cloud of the stock for everything again",
      d0.one("SELECT v FROM sync_state WHERE k='catchup'")["v"] == replica.CATCHUP and not d0.one("SELECT v FROM sync_state WHERE k='scloud_seq'"))
cols = {r[1] for r in d0.conn.execute("PRAGMA table_info(staff_tasks)")}
check("the row: who, to whom, what, by when, the status — nothing of a patient",
      cols == {"id", "created_by", "created_name", "created_pos", "assignee", "assignee_name", "title", "details", "due", "status",
               "done_at", "done_by", "created_at", "updated_at"} and not any("patient" in c for c in cols), cols)

# ======================================================================== the due: its state and label by the clock
NOW = datetime.now().replace(second=0, microsecond=0)
T0 = NOW.date()
day = lambda n: (T0 + timedelta(days=n)).isoformat()  # noqa: E731
check("due: an empty one, a date, a date and time, «ДД.ММ.ГГГГ», a «T»",
      stm.clean_due("") == "" and stm.clean_due(day(0)) == day(0) and stm.clean_due(f"{day(1)} 9:05") == f"{day(1)} 09:05"
      and stm.clean_due(f"{T0.day:02d}.{T0.month:02d}.{T0.year} 12:00") == f"{day(0)} 12:00" and stm.clean_due(f"{day(2)}T18:30") == f"{day(2)} 18:30")
refuses("due: not a date", lambda: stm.clean_due("в пятницу"), "Срок: укажите дату")
refuses("due: no such day", lambda: stm.clean_due("2027-02-30"), "такой даты нет")
refuses("due: no such time", lambda: stm.clean_due(f"{day(0)} 24:10"), "такого времени нет")
st = lambda due: (stm.due_state(due, NOW), stm.due_label(due, NOW))  # noqa: E731
check("no due", st("") == ("none", "без срока"))
check("today without a time", st(day(0)) == ("today", "сегодня"), st(day(0)))
later_hm = (NOW + timedelta(minutes=1)).strftime("%H:%M") if NOW.strftime("%H:%M") < "23:59" else None
if later_hm and (NOW + timedelta(minutes=1)).date() == T0:
    check("today by a time still ahead", st(f"{day(0)} {later_hm}") == ("today", f"сегодня до {later_hm}"), st(f"{day(0)} {later_hm}"))
if NOW.strftime("%H:%M") > "00:00":
    check("today by a time already past: late", st(f"{day(0)} 00:00")[0] == "late", st(f"{day(0)} 00:00"))
check("yesterday: late by 1 day", st(day(-1)) == ("late", "просрочено на 1 день"), st(day(-1)))
check("2 days ago: «просрочено на 2 дня»", st(day(-2)) == ("late", "просрочено на 2 дня"), st(day(-2)))
check("11 days ago: «дней»", st(day(-11))[1] == "просрочено на 11 дней", st(day(-11)))
check("tomorrow by a time", st(f"{day(1)} 12:00") == ("tomorrow", "завтра до 12:00"), st(f"{day(1)} 12:00"))
d5 = T0 + timedelta(days=5)
check("later: the day and the month (the year only when it is another one)",
      st(day(5)) == ("later", f"{d5.day} {stm.MONTHS[d5.month - 1]}" + (f" {d5.year}" if d5.year != T0.year else "")), st(day(5)))
check("from: the position in the genitive, else the name", stm.from_label("Директор", "Кравцова Ольга") == "От директора"
      and stm.from_label("Менеджер склада", "") == "От менеджера склада" and stm.from_label("Техник", "Кравцова Ольга") == "Задача от: Кравцова О.")

# ======================================================================== one computer: set, do, cancel
A, aA = laptop("A")
boss, ira, anna, doc = (user(A, x) for x in ("boss", "ira", "anna", "doc"))
T = aA._tasks
t1 = T.add(boss, {"assignee": "ira", "title": "  Проверить сроки   годности анестетиков ", "details": "Всё, что истекает до конца месяца",
                  "due": f"{day(0)} 12:00"}, now=NOW)
check("a task: who set it (login, name, position), to whom, what, by when, open",
      t1["created_by"] == "boss" and t1["created_name"] == "Кравцова Ольга Петровна" and t1["created_pos"] == "Директор"
      and t1["assignee"] == "ira" and t1["assignee_name"] == "Смирнова Ирина" and t1["title"] == "Проверить сроки годности анестетиков"
      and t1["due"] == f"{day(0)} 12:00" and t1["status"] == "open" and t1["id"].startswith("ST-") and t1["from"] == "От директора", t1)
refuses("an empty «что сделать» is refused", lambda: T.add(boss, {"assignee": "ira", "title": "  "}), "Напишите, что сделать")
refuses("a dismissed employee gets no task", lambda: T.add(boss, {"assignee": "gone", "title": "x"}), "Выберите сотрудника")
refuses("an unknown one neither", lambda: T.add(boss, {"assignee": "nobody", "title": "x"}), "Выберите сотрудника")
refuses("a bad due is refused", lambda: T.add(boss, {"assignee": "ira", "title": "x", "due": "скоро"}), "Срок")
check("the title and the details are cut to their length", len(T.add(boss, {"assignee": "doc", "title": "я" * 500, "details": "д" * 5000})["title"]) == 200
      and len(A.one("SELECT details FROM staff_tasks WHERE assignee='doc'")["details"]) == 1000)
t2 = T.add(boss, {"assignee": "ira", "title": "Сдать журнал стерилизации", "due": day(-2)}, now=NOW)
t3 = T.add(boss, {"assignee": "ira", "title": "Заказать перчатки", "due": day(1)}, now=NOW)
t4 = T.add(boss, {"assignee": "ira", "title": "Без срока"}, now=NOW)
again = T.add(boss, {"id": "ST-op12345678", "assignee": "anna", "title": "С телефона"})
check("a phone's id: the same operation again is the same task", T.add(boss, {"id": "ST-op12345678", "assignee": "anna", "title": "С телефона"})["id"]
      == again["id"] == "ST-op12345678" and A.one("SELECT COUNT(*) AS n FROM staff_tasks WHERE id='ST-op12345678'")["n"] == 1)
refuses("a bad id is refused", lambda: T.add(boss, {"id": "X; drop", "assignee": "anna", "title": "x"}), "Неверный номер")
mine = T.mine("ira", now=NOW)
check("mine: the late first, then by the due, without a due last", [x["id"] for x in mine] == [t2["id"], t1["id"], t3["id"], t4["id"]]
      and [x["state"] for x in mine] == ["late", stm.due_state(t1["due"], NOW), "tomorrow", "none"], [(x["title"], x["state"]) for x in mine])
check("the open count", T.open_count("ira") == 4 and T.open_count("IRA") == 4 and T.open_count("anna") == 1)
refuses("«Сделано» of someone else's task is refused", lambda: T.done(anna, t1["id"]), "только тот, кому её поставили")
refuses("… the setter's too", lambda: T.done(boss, t1["id"]), "только тот, кому её поставили")
dn = T.done(ira, t1["id"])
check("«Сделано»: done, when, by whom", dn["status"] == "done" and dn["done_by"] == "ira" and dn["done_at"] and dn["state"] == "done", dn)
check("… again: still done, the time kept", T.done(ira, t1["id"])["done_at"] == dn["done_at"])
check("… one open less", T.open_count("ira") == 3)
refuses("cancelling a done task is refused", lambda: T.cancel(boss, t1["id"]), "уже сделали")
refuses("only the setter cancels", lambda: T.cancel(anna, t3["id"]), "только тот, кто её поставил")
cx = T.cancel(boss, t3["id"])
check("«Отменить»: cancelled", cx["status"] == "cancelled" and cx["state"] == "cancelled" and T.open_count("ira") == 2)
refuses("«Сделано» of a cancelled task is refused", lambda: T.done(ira, t3["id"]), "отменили")
sb = T.set_by("boss", now=NOW)
check("«Поставленные мной»: every one, the newest first", {x["id"] for x in sb} >= {t1["id"], t2["id"], t3["id"], t4["id"]}
      and sb[0]["created_at"] >= sb[-1]["created_at"])
with A.tx() as c:
    c.execute("UPDATE staff_tasks SET updated_at=? WHERE id=?", ((NOW - timedelta(days=40)).strftime("%Y-%m-%d %H:%M:%S"), t3["id"]))
check("… a cancelled one older than a month drops out, an open one never", t3["id"] not in {x["id"] for x in T.set_by("boss", now=NOW)}
      and t2["id"] in {x["id"] for x in T.set_by("boss", now=NOW)})
check("whom a task can be given: the active ones", [p["login"] for p in T.people()] == ["anna", "doc", "boss", "ira"]
      and next(p for p in T.people() if p["login"] == "anna")["role_title"] == "Менеджер склада", T.people())

# the Api: as the employee (the server sets the acting user)
r = as_(boss, aA.tasks)
check("Api.tasks of the director: mine, the ones set, the people", r["can_assign"] and {"mine", "set", "people"} <= set(r) and r["login"] == "boss")
r = as_(ira, aA.tasks)
check("… of a nurse: only mine", not r["can_assign"] and "set" not in r and len(r["mine"]) == 2, r)
check("Api.status: the open tasks of the one who asks (the bell)", as_(ira, aA.status).get("tasks_mine") == 2
      and as_(anna, aA.status).get("tasks_mine") == 1 and "tasks_mine" not in aA.status())
x = as_(boss, lambda: aA.task_add({"assignee": "doc", "title": "Подписать акт", "request_id": "req-1"}))
check("Api.task_add once per request", as_(boss, lambda: aA.task_add({"assignee": "doc", "title": "Подписать акт", "request_id": "req-1"}))["id"] == x["id"])
check("Api.task_done / task_cancel as the employee", as_(doc, lambda: aA.task_done(x["id"]))["status"] == "done"
      and as_(boss, lambda: aA.task_cancel(t4["id"]))["status"] == "cancelled")
refuses("the program itself (no employee) has no tasks", aA.tasks, "учётной записью")

# ======================================================================== two computers: the rows travel
B, aB = laptop("B")


def sync(src, node_src, dst, node_dst):
    replica.stamp(src, node_src)
    return replica.apply_versions(dst, replica.changes_since(src, 0, limit=100000), node_dst)


sync(A, "nA", B, "nB")
check("a task set on A is on B", B.one("SELECT title, status FROM staff_tasks WHERE id=?", (t2["id"],)) == {"title": "Сдать журнал стерилизации", "status": "open"})
aB._tasks.done(user(B, "ira"), t2["id"])
sync(B, "nB", A, "nA")
check("«Сделано» on B comes back to A", A.one("SELECT status, done_by FROM staff_tasks WHERE id=?", (t2["id"],)) == {"status": "done", "done_by": "ira"})


# ======================================================================== the cloud of the stock (its protocol, in memory)
class Fake:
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
                    acc.append([c["t"], c["k"]])
                    continue
                self.seq += 1
                self.rows[(c["t"], c["k"])] = {"t": c["t"], "k": c["k"], "ver": c["ver"], "vv": c["vv"], "row": c["row"], "pbase": c["pbase"],
                                               "pvv": c["pvv"], "origin": (cur or c)["origin"] or c["origin"], "seq": self.seq}
                acc.append([c["t"], c["k"]])
            return {"accepted": acc, "rejected": [], "seq": self.seq, "skipped": []}
        if path == "/v1/pull":
            rows = sorted((r for r in self.rows.values() if r["seq"] > int(f.get("since") or 0)), key=lambda r: r["seq"])[:500]
            return {"rows": copy.deepcopy(rows), "seq": self.seq, "more": False}
        if path in ("/v1/staff", "/v1/phones", "/v1/photos"):
            return {"ok": True, "phones": [], "photos": []}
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


C1, aC1 = laptop("C1")
C2, _ = laptop("C2")
s1 = stock_cloud.StockCloud(C1, store=Mem(), node="nC1", transport=FakeHttp)
s2 = stock_cloud.StockCloud(C2, store=Mem(), node="nC2", transport=FakeHttp)
s1.join(FAKE.code, "C1")
s2.join(FAKE.code, "C2")
tc = aC1._tasks.add(user(C1, "boss"), {"assignee": "ira", "title": "Пересчитать остатки", "due": day(3)})
s1.sync()
check("a task goes up to the cloud of the stock", any(k[0] == "staff_tasks" for k in FAKE.rows))
s2.sync()
check("… and down to another computer", C2.one("SELECT title FROM staff_tasks WHERE id=?", (tc["id"],)) == {"title": "Пересчитать остатки"})
k = json.dumps([tc["id"]])
row = {**FAKE.rows[("staff_tasks", k)]["row"], "status": "done", "done_at": "2026-12-04 10:00:00", "done_by": "ira"}
FAKE.phone_write("pdev1", {"t": "staff_tasks", "k": k, "row": row})
s1.sync()
check("«Сделано» from a phone (a row the cloud wrote) comes to the computer", C1.one("SELECT status, done_by FROM staff_tasks WHERE id=?", (tc["id"],))
      == {"status": "done", "done_by": "ira"})

# ======================================================================== the phone on the clinic's Wi-Fi
L, aL = laptop("L")
with L.tx() as c:
    c.execute("INSERT INTO materials(id, name, unit, active) VALUES('M1', 'Перчатки M', 'уп.', 1)")
    # a position without the stock (as «Техник» of the visual QA): the phone has no screens of its own for it yet
    c.execute("UPDATE users SET perms=? WHERE login='doc'", (json.dumps({"perms": ["schedule_view", "lab"], "known": auth.PERM_KEYS}),))
pl = phone_lan.PhoneLan(aL, L, auth.Auth(L))
ub, pb = pl._user("boss")
ui, pi = pl._user("ira")
ud, pd = pl._user("doc")
dev = {"id": "dev1", "login": ""}
seq = [0]


def op(u, p, f):
    seq[0] += 1
    return pl.op(u, p, dev, {"op": f"lanop{seq[0]:05d}x", **f}, "127.0.0.1")


check("the director may set tasks on the phone, a nurse and a doctor may not",
      "tasks_assign" in pb and "tasks_assign" not in pi and "tasks_assign" not in pd)
ta = op(ub, pb, {"kind": "task_add", "assignee": "ira", "title": "Проверить автоклав", "details": "до обеда", "due": day(0)})
check("op «task_add» (the director): the task of the phone's operation", ta["id"] == f"ST-lanop{seq[0]:05d}x"
      and ta["message"] == "Задача поставлена: Смирнова Ирина"
      and L.one("SELECT created_by, assignee, due, status FROM staff_tasks WHERE id=?", (ta["id"],))
      == {"created_by": "boss", "assignee": "ira", "due": day(0), "status": "open"}, ta)
check("… once: the same op again is answered as before", pl.op(ub, pb, dev, {"op": f"lanop{seq[0]:05d}x", "kind": "task_add", "assignee": "ira",
                                                                            "title": "Проверить автоклав"}, "127.0.0.1").get("repeated"))
refuses("op «task_add» without the right is refused", lambda: op(ui, pi, {"kind": "task_add", "assignee": "doc", "title": "x"}), "нет на это права")
refuses("… to a dismissed employee too", lambda: op(ub, pb, {"kind": "task_add", "assignee": "gone", "title": "x"}), "Выберите сотрудника")
tb = op(ub, pb, {"kind": "task_add", "assignee": "doc", "title": "Подписать заказ-наряды"})
refuses("op «task_done» of someone else's task is refused", lambda: op(ui, pi, {"kind": "task_done", "id": tb["id"]}), "только тот")
refuses("op «task_done» of an unknown task", lambda: op(ui, pi, {"kind": "task_done", "id": "ST-nope0000"}), "не найдена")
dn = op(ui, pi, {"kind": "task_done", "id": ta["id"]})
check("op «task_done» by the nurse: done", dn["message"] == "Отмечено: сделано"
      and L.one("SELECT status, done_by FROM staff_tasks WHERE id=?", (ta["id"],)) == {"status": "done", "done_by": "ira"}, dn)
check("… the action journal has it, marked «телефон»", L.one("SELECT 1 AS x FROM audit WHERE action='Задача сделана (телефон)'") is not None)
check("a position without the stock: op «task_done» of its own task", op(ud, pd, {"kind": "task_done", "id": tb["id"]})["message"] == "Отмечено: сделано")
orig = pl._session
pl._session = lambda h: (ui, pi, dev)  # (the session itself is checked as for every route)
refuses("/p/people without the right is refused", lambda: pl.handle("people", {}, {}, ""), "нет на это права")
pl._session = lambda h: (ub, pb, dev)
check("/p/people for the director: the active employees", [p["login"] for p in pl.handle("people", {}, {}, "")["people"]] == ["anna", "doc", "boss", "ira"])
pl._session = orig
pull_b = pl.pull(ub, pb, {"since": 0})["rows"]
pull_i = pl.pull(ui, pi, {"since": 0})["rows"]
pull_d = pl.pull(ud, pd, {"since": 0})["rows"]
tid = lambda rows: sorted(x["row"]["id"] for x in rows if x["t"] == "staff_tasks" and x["row"])  # noqa: E731
check("the director's phone (the right) pulls every task", tid(pull_b) == sorted([ta["id"], tb["id"]]), tid(pull_b))
check("the nurse's phone: only the tasks given to her", tid(pull_i) == [ta["id"]], tid(pull_i))
check("a position without the stock pulls too — no refusal, only its own rows", tid(pull_d) == [tb["id"]]
      and not any(x["t"] in phone_lan.STOCK_T | phone_lan.EQUIP_T for x in pull_d), [x["t"] for x in pull_d])
check("… the stock still goes to the nurse", any(x["t"] == "materials" for x in pull_i))
with L.tx() as c:
    c.execute("DELETE FROM staff_tasks WHERE id=?", (tb["id"],))
check("a deleted task goes to every phone (it carries nobody's data)",
      any(x["t"] == "staff_tasks" and x["row"] is None for x in pl.pull(ui, pi, {"since": 0})["rows"]))
check("the Wi-Fi ops: anyone does their own, setting needs the right", phone_lan.OPS["task_done"][0] is None
      and phone_lan.OPS["task_add"][0] == ("tasks_assign",) and phone_lan.TASK_T == "staff_tasks")

# ======================================================================== the edge function
fn = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")
check("the edge function: staff_tasks among its tables", '"staff_tasks"' in re.search(r"const TABLES = \[([^\]]+)\]", fn).group(1))
pp = fn[fn.index("async function ppull"):fn.index("// --------------------------------------------------------------------------------------------------- stock operations")]
check("ppull: everyone pulls (no refusal for a position without the stock)", "нет доступа к складу" not in pp and "throw" not in pp)
check("ppull: tasks given to them or set by them, all with the right, a deleted row to all",
      "x.t === TASK_T" in pp and "!x.row || taskSeen(ctx, x.row)" in pp and 'ctx.perms.has("tasks_assign")' in pp
      and "row.assignee" in pp and "row.created_by" in pp)
od = fn[fn.index("async function opTaskDone"):fn.index("async function opTaskAdd")]
check("opTaskDone: the assignee only, a cancelled one refused, a version expected, the clinic's time",
      "!== login" in od and '"cancelled"' in od and "expect: t.ver" in od and "localNow(ctx)" in od)
oa = fn[fn.index("async function opTaskAdd"):fn.index("// 3.27: whom a task can be given")]
check("opTaskAdd: the right, an active employee, «ST-<op>», nothing of a patient",
      'need(ctx, "tasks_assign")' in oa and "and active" in oa and '"ST-" + clean(f.op, 80)' in oa and "patient" not in oa.lower())
check("the ops and the route /p/people", "task_done: opTaskDone, task_add: opTaskAdd" in fn and 'case "/p/people"' in fn
      and 'need(ctx, "tasks_assign");\n  return { people:' in fn)

# ======================================================================== the screens (static: the harness draws them)
ui = ROOT / "app" / "ui"
idx = (ui / "index.html").read_text(encoding="utf-8")
check("the computer: the bell in the top bar, hidden until a login is known", 'id="tbTasks"' in idx and 'id="tasksBadge"' in idx
      and re.search(r'<button class="tb-bell" id="tbTasks"[^>]*hidden', idx))
check("the computer: tasks.js and styles-tasks.css with the version tag",
      re.search(r'styles-tasks\.css\?v=\d+\.\d+\.\d+', idx) and re.search(r'tasks\.js\?v=\d+\.\d+\.\d+', idx))
tjs = (ui / "tasks.js").read_text(encoding="utf-8")
check("the computer: the window «Задачи» — mine, the quick form, the ones I set, «Отменить» asks first",
      "async function openTasks" in tjs and "api.task_done" in tjs and "api.task_add" in tjs and "api.task_cancel" in tjs
      and "request_id: reqId()" in tjs and "await ask(" in tjs and "Не пишите данные пациентов" in tjs and "style=" not in tjs)
check("the computer: the count comes with the status", "function tasksStatus(st)" in tjs and "st.tasks_mine" in tjs
      and 'tasksStatus(st)' in (ui / "app.js").read_text(encoding="utf-8"))
ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
check("the phone: the tab «Задачи» with its badge in place of «Профиль» (the profile on the avatar)",
      't("#/tasks", "tasks", "Задачи"' in ph and 't("#/me", "user", "Профиль")' not in ph and 'class="av" href="#/me"' in ph)
check("the phone: the routes — a position with no screens has its tasks; the form is not redrawn under the finger",
      'p[0] === "tasks" ? (p[1] === "add" ? viewTaskAdd() : viewTasks()) : viewSoon()' in ph and 'case "tasks":' in ph
      and r"tasks\/add" in ph)
check("the phone: the nurse's bell and the first task with a big «Сделано»", 'class="nbell" href="#/tasks"' in ph
      and 'class="tkc-done" id="tdone"' in ph and "async function taskDone" in ph)
check("the phone: its ops", 'kind: "task_done"' in ph and 'kind: "task_add"' in ph and '"/p/people"' in ph)
check("the phone: everyone pulls, the scope (desk/own) resets the pull when it changes", "async function scopeTo(user)" in ph
      and 't === "staff_tasks"' in ph)
pcss = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
check("the phone: «Сделано» is 60 px (the nurse's gloves)", re.search(r"\.tkc-done\{[^}]*min-height:60px", pcss)
      and re.search(r"\.tki-done\{[^}]*min-height:60px", pcss))
check("the phone: a new cache for the new screens", re.search(r'const V = "dd-stock-(\d+)"', (ROOT / "phone" / "sw.js").read_text(encoding="utf-8"))
      and int(re.search(r'const V = "dd-stock-(\d+)"', (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")).group(1)) >= 10)
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("visual QA: tasks seeded for the nurse, the window and the phone's screens",
      '"ST-vqa-1", "vqa_nurse"' in vq and "await openTasks()" in vq and '("phone/tasks", "#/tasks")' in vq
      and '("phone/tasks-add", "#/tasks/add")' in vq and '("phone/nurse-tasks", "#/tasks")' in vq and "phone/soon-tasks" in vq)

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
