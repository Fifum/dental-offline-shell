"""3.28 the stock manager's workstation in the phone («Плитки и решения»): a write-off waiting for a decision on the home, six
tiles, «Заявки медсестёр» with «Выдать всё · N позиций» / «Выдать 1 из 2» when the main stock is short, «Списания на
проверке», «Все разделы». And the employee's tick «Может утверждать списания» (users.writeoff_approve, replicated, CATCHUP
3.28): NULL keeps the position, 1/0 is the director's choice; it adds or takes away the right «stock_approve» everywhere the
rights are read (the program, the phone on the clinic's Wi-Fi, the list the cloud of the stock gets)."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["DD_STOCK_CLOUD_DEMO"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
import stock_cloud  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


EP = auth.Auth.effective_perms
# ======================================================================== the tick: the rights it gives and takes
check("_tick: nothing is «as the position», 1/0 and true/false are the choice", auth._tick(None) is None and auth._tick("") is None
      and auth._tick(1) is True and auth._tick("1") is True and auth._tick(0) is False and auth._tick(True) is True and auth._tick("x") is None)
check("the stock manager approves by the position", "stock_approve" in EP({"role": "stock_manager"}))
check("… the tick taken off: no more", "stock_approve" not in EP({"role": "stock_manager", "writeoff_approve": 0})
      and "stock_edit" in EP({"role": "stock_manager", "writeoff_approve": 0}))
check("the storekeeper does not approve by the position", "stock_approve" not in EP({"role": "storekeeper"}))
check("… the tick put on: approves, the other rights stay, in the order of the list",
      EP({"role": "storekeeper", "writeoff_approve": 1}) == [p for p in auth.PERM_KEYS if p in set(auth.ROLES["storekeeper"]["perms"]) | {"stock_approve"}])
check("the director has everything whatever the tick", EP({"role": "director", "writeoff_approve": 0}) == list(auth.PERM_KEYS))
check("the employee's own list of rights: the tick works on it too", "stock_approve" in
      EP({"role": "nurse", "perms": json.dumps({"perms": ["stock_view", "stock_ops"], "known": auth.PERM_KEYS}), "writeoff_approve": 1}))

# ======================================================================== the replica
check("users.writeoff_approve travels to the other computers", "writeoff_approve" not in replica.BY_NAME["users"].skip)
check("CATCHUP 3.28 with the new column: a computer still on 3.27 asks for the users again",
      tuple(map(int, replica.CATCHUP.split("."))) >= (3, 28) and "writeoff_approve" in replica.CATCHUP_COLS["users"], replica.CATCHUP)

# ======================================================================== one computer: the director sets the tick
d = dbm.DB(Path(tempfile.mkdtemp()) / "L.db")
a = Api(d, W())
A = auth.Auth(d)
PEOPLE = (("boss", "Кравцова Ольга Петровна", "Директор", "director"), ("ira", "Смирнова Ирина", "Медсестра", "nurse"),
          ("anna", "Белова Анна", "Менеджер склада", "stock_manager"), ("kolya", "Петров Николай", "Кладовщик", "storekeeper"),
          ("adm", "Орлова Мария", "Администратор", "admin"))
with d.tx() as c:
    for lg, nm, pos, role in PEOPLE:
        c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,'active','2025-01-01')", (lg, nm, pos, role))
replica.install(d)
cols = {r[1] for r in d.conn.execute("PRAGMA table_info(users)")}
check("the column is made on an old database", "writeoff_approve" in cols)


def user(login):
    return dict(d.one("SELECT * FROM users WHERE login=?", (login,)))


boss = user("boss")
check("a new employee: as the position (no choice stored)", user("anna")["writeoff_approve"] is None
      and A.public_user(user("anna"))["writeoff_approve"] is None)
r = A.staff_save(boss, {"id": user("kolya")["id"], "writeoff_approve": True})
check("the storekeeper given the tick: stored, in the card and in the rights", user("kolya")["writeoff_approve"] == 1
      and r["writeoff_approve"] is True and "stock_approve" in r["perms"], r)
check("… the journal says it", d.one("SELECT detail FROM audit WHERE action='Изменены права сотрудника' ORDER BY id DESC LIMIT 1")["detail"]
      .endswith("· может утверждать списания"))
r = A.staff_save(boss, {"id": user("anna")["id"], "writeoff_approve": False})
check("the stock manager without it: stored 0, no «stock_approve»", user("anna")["writeoff_approve"] == 0 and "stock_approve" not in r["perms"]
      and d.one("SELECT detail FROM audit ORDER BY id DESC LIMIT 1")["detail"].endswith("· не утверждает списания"))
A.staff_save(boss, {"id": user("anna")["id"], "position": "Менеджер склада"})
check("a save without the field keeps the choice", user("anna")["writeoff_approve"] == 0)
A.staff_save(boss, {"id": user("adm")["id"], "writeoff_approve": True})
check("the same as the position is not stored (the position may change later)", user("adm")["writeoff_approve"] is None)
A.staff_save(boss, {"id": user("kolya")["id"], "role": "stock_manager"})
check("… a new position that approves by itself: the choice goes back to «as the position»", user("kolya")["writeoff_approve"] is None)
A.staff_save(boss, {"id": user("kolya")["id"], "role": "storekeeper", "writeoff_approve": 1})
# an employee with «Сотрудники» but without the right to approve cannot give the tick
with d.tx() as c:
    c.execute("UPDATE users SET perms=? WHERE login='adm'", (json.dumps({"perms": ["staff", "stock_view"], "known": auth.PERM_KEYS}),))
try:
    A.staff_save(user("adm"), {"id": user("ira")["id"], "writeoff_approve": True})
    FAIL.append("a right one has not is given by the tick: no error")
except auth.AuthError as e:
    check("nobody gives by the tick a right they have not", "утверждение" in str(e).lower() or "нельзя выдать" in str(e).lower(), str(e))
check("… nothing changed", user("ira")["writeoff_approve"] is None)
with d.tx() as c:
    c.execute("UPDATE users SET perms=NULL WHERE login='adm'")

# ======================================================================== the cloud of the stock gets the rights with the tick
sc = stock_cloud.StockCloud(d) if hasattr(stock_cloud, "StockCloud") else None
if sc is not None:
    staff = {x["login"]: x for x in sc._staff_list()}
    check("the list for the cloud: the storekeeper with the tick approves, the manager without it does not",
          "stock_approve" in staff["kolya"]["perms"] and "stock_approve" not in staff["anna"]["perms"], {k: v.get("perms") for k, v in staff.items()})

# ======================================================================== the phone on the clinic's Wi-Fi
with d.tx() as c:
    c.execute("INSERT INTO materials(id, name, unit, active) VALUES('M1', 'Перчатки M', 'уп.', 1)")
    c.execute("INSERT INTO materials(id, name, unit, active) VALUES('M2', 'Анестетик Убистезин', 'карп.', 1)")
    c.execute("INSERT OR REPLACE INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
              "VALUES('LOC-1', 'Кабинет 1', 'cabinet', '', 'Кресло 1', 1, 1, '', datetime('now'), datetime('now'))")
    for mid, q, loc in (("M1", 10, ""), ("M2", 1, ""), ("M1", 3, "LOC-1")):
        c.execute("INSERT INTO stock_moves(material_id, qty, price, kind, reason, user_name, at, location_id) VALUES(?,?,0,'receive','','t',"
                  "datetime('now','-1 hour'),?)", (mid, q, loc))
pl = phone_lan.PhoneLan(a, d, A)
dev = {"id": "dev1", "login": ""}
seq = [0]


def op(login, f):
    u, p = pl._user(login)
    seq[0] += 1
    return pl.op(u, p, dev, {"op": f"mgrop{seq[0]:05d}x", **f}, "127.0.0.1")


def refuses(name, fn, text):
    try:
        fn()
    except (ValueError, phone_lan.PhoneError, auth.AuthError) as e:
        check(name, text.lower() in str(e).lower(), str(e))
        return
    FAIL.append(f"{name}: no error")


ua, pa = pl._user("anna")
uk, pk = pl._user("kolya")
ma, mk = phone_lan.me(ua, pa, ""), phone_lan.me(uk, pk, "")
check("me(): the manager without the tick handles the requests and does not approve",
      ma["can"]["handle_requests"] and not ma["can"]["approve"] and ma["can"]["transfer"], ma["can"])
check("me(): the storekeeper with the tick approves", mk["can"]["approve"] and mk["can"]["handle_requests"], mk["can"])
auth.set_current_user(user("ira"))
try:
    w = a.stock_use({"kind": "writeoff", "location_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 1}], "reason": "Брак",
                     "comment": "Упаковка вскрыта"})
finally:
    auth.set_current_user(None)
check("the nurse's write-off waits", w["status"] == "pending", w)
pulled = pl.pull(ua, pa, {"since": 0})["rows"]
check("the manager pulls the nurse's write-off (on her home: «Ждут вашего решения»)",
      any(x["t"] == "stock_approvals" and x["row"] and x["row"]["id"] == w["id"] for x in pulled))
refuses("without the tick the manager's «Согласовать» is refused", lambda: op("anna", {"kind": "decide", "id": w["id"], "action": "approve"}),
        "нет на это права")
res = op("kolya", {"kind": "decide", "id": w["id"], "action": "approve"})
check("the storekeeper with the tick approves: written off", res["message"] == "Согласовано и списано"
      and d.one("SELECT status, decided_by FROM stock_approvals WHERE id=?", (w["id"],)) == {"status": "approved", "decided_by": "kolya"}, res)

rq = op("ira", {"kind": "request", "location_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 2}, {"material_id": "M2", "qty": 3}]})
check("the nurse's request from the phone", rq["number"] and d.one("SELECT status FROM stock_requests WHERE id=?", (rq["id"],))["status"] == "new", rq)
check("… the manager pulls it («Заявки медсестёр»)", any(x["t"] == "stock_requests" and x["row"] and x["row"]["id"] == rq["id"]
                                                          for x in pl.pull(ua, pa, {"since": 0})["rows"]))
res = op("anna", {"kind": "transfer", "from_id": "", "to_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 2}, {"material_id": "M2", "qty": 1}],
                  "request_ids": [rq["id"]], "comment": f"По заявке № {rq['number']}"})
row = d.one("SELECT status, issued FROM stock_requests WHERE id=?", (rq["id"],))
check("«Выдать 1 из 2»: what the main stock has is issued, the request stays partly open",
      row["status"] == "partial" and json.loads(row["issued"]) == {"M1": 2, "M2": 1}, row)
bal = {r["material_id"]: r["q"] for r in d.q("SELECT material_id, SUM(qty) AS q FROM stock_moves WHERE location_id='LOC-1' GROUP BY material_id")}
check("… the cabinet got it", bal.get("M1") == 3 - 1 + 2 and bal.get("M2") == 1, bal)
rq2 = op("ira", {"kind": "request", "location_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 1}]})
op("anna", {"kind": "request_reject", "id": rq2["id"], "answer": "Остаток в кабинете есть"})
check("«Отклонить заявку» with the reason the nurse sees", d.one("SELECT status, answer FROM stock_requests WHERE id=?", (rq2["id"],))
      == {"status": "rejected", "answer": "Остаток в кабинете есть"})

# ======================================================================== the screens (static)
ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
check("the phone: the manager is told by the rights (not the director, the administrator or a doctor)",
      all(x in ph.split("const manager = () =>")[1][:300] for x in ('"stock_edit"', '"stock_approve"', "!nurse()", '"staff"', '"schedule_edit"',
                                                                  '"medcard_edit"')))
check("the phone: her home, «Заявки медсестёр», «Все разделы», the journal",
      "nurse() ? viewNurse() : director() ? viewDirector() : chief() ? viewChief() : manager() ? viewManager() : viewHome()" in ph and 'case "mreq": return viewMreq();' in ph
      and 'case "all": return viewAll();' in ph and 'case "log": return viewLog();' in ph)
check("the phone: «Ждут вашего решения» with «Согласовать» / «Отклонить»", "Ждут вашего решения" in ph and "Согласовать</button>" in ph
      and 'kind: "decide"' in ph and "data-no=" in ph)
check("the phone: the six tiles", all(t in ph for t in ("Заявки медсестёр", "Принять поставку", "Выдать в&nbsp;кабинет", "Списания на проверке",
                                                          "Заканчивается", "Сроки годности")))
check("the phone: «Выдать всё · N позиций», and what is short stays in the request", "Выдать всё · " in ph and "Не хватает:" in ph
      and "request_ids" in ph and "Выдать ${" in ph)
check("the phone: the tabs «Ждут выдачи» / «Выданы сегодня»", "Ждут выдачи" in ph and "Выданы сегодня" in ph)
check("the phone: the nurse sees what was issued today in «Получить со склада»", "Выдано сегодня" in ph)
pcss = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
check("the phone: the green «Согласовать» and the big buttons", "--okbtn:" in pcss and re.search(r"\.yes\{[^}]*background:var\(--okbtn\)", pcss)
      and re.search(r"\.give\{[^}]*min-height:6\d px|\.give\{[^}]*min-height:6\dpx", pcss))
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")
check("the phone: a new cache for the new screens", int(re.search(r'const V = "dd-stock-(\d+)"', sw).group(1)) >= 11)
st = (ROOT / "app" / "ui" / "staff.js").read_text(encoding="utf-8")
check("the program: «Может утверждать списания» in the employee's card", "Может утверждать списания" in st and "writeoff_approve" in st
      and 'id="seWo"' in st)
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("visual QA: the manager's phone with write-offs and requests seeded", "async def manager_track" in vq and '"AP-vqa-1"' in vq
      and '"RQ-vqa-3"' in vq and '("phone/manager-requests", "#/mreq")' in vq and "manager_track(browser, ids)" in vq)

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
