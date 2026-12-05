"""3.31 the doctor in the phone and «Что сделать?» after a scan. The right «stock_request» (the built-in «Врач»): requests and
consumption of his cabinet as the nurse's — a write-off of his waits for the stock manager, he never sees a price. His home
«Крупные плитки»: the card «Моя смена» with his own hours (doctor_hours carries the doctor's login) and the nurse of his
cabinet (`cab_now`, a setting of the stock the computer publishes from today's marks), six tiles; «Заказать материалы» with
«−» / «+» in the row and one «Отправить заявку»; «Мои заявки»; «Нормы расхода» without the money (boss:norms loses `cost` for
whoever lacks «accounting», in the cloud and on the Wi-Fi). A scan opens «Что сделать?» for every role (equipment: its card)."""
import json
import os
import re
import sys
import tempfile
from datetime import date, timedelta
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


def refuses(name, fn, text):
    try:
        fn()
    except (ValueError, phone_lan.PhoneError, auth.AuthError) as e:
        check(name, text.lower() in str(e).lower(), str(e))
        return
    FAIL.append(f"{name}: no error")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


EP = auth.Auth.effective_perms
SR = "stock_request"
# ======================================================================== the right and the position
LATER = [k for k in auth.PERM_KEYS if k.startswith("kb_")]  # 3.34 «База знаний»: the rights added after it
check("the new right goes after the older ones (the order of the saved lists) and in «Склад» after «stock_view»",
      auth.PERM_KEYS[auth.PERM_KEYS.index(SR) + 1:] == LATER and dict(auth.PERM_GROUPS)["Склад"][:2] == ["stock_view", SR])
check("the built-in «Врач» has it (the director has every right), nobody else by the position", SR in auth.ROLES["doctor"]["perms"]
      and not any(SR in v["perms"] for k, v in auth.ROLES.items() if k not in ("doctor", "director")))
check("the doctor has no stock right beyond it: no receiving, no approving, no money",
      not {"stock_ops", "stock_edit", "stock_approve", "stock_control", "accounting"} & set(EP({"role": "doctor"})))
DOC_METHODS = ("stock_requests", "stock_request", "stock_request_save", "stock_request_cancel", "stock_use", "stock_use_options",
               "stock_approvals", "stock_approval", "stock_approval_cancel")
for m in DOC_METHODS:
    need = auth.METHOD_PERMS[m]
    check(f"the method {m} lets the doctor in", SR in (need if isinstance(need, tuple) else (need,)), need)
for m in ("stock_receive", "stock_transfer", "stock_approval_decide", "stock_request_accept", "stock_request_reject", "material_set"):
    need = auth.METHOD_PERMS[m]
    check(f"… not {m}", not set(need if isinstance(need, tuple) else (need,)) & set(EP({"role": "doctor"})), need)

d0 = dbm.DB(Path(tempfile.mkdtemp()) / "R.db")
auth.Auth(d0)
old = json.dumps(auth.PERM_KEYS[:auth.PERM_KEYS.index(SR)])  # what a list saved before 3.31 knew
d0.conn.execute("INSERT INTO staff_roles(key, title, base, perms, known, sort, updated_at) VALUES('doctor', 'Врач', 'doctor', ?, ?, 3, '')",
                (json.dumps(["schedule_view", "patients_view", "medcard_view", "medcard_edit", "stock_view"]), old))
d0.conn.execute("INSERT INTO staff_roles(key, title, base, perms, known, sort, updated_at) VALUES('p_orto', 'Ортодонт', 'doctor', ?, ?, 7, '')",
                (json.dumps(["schedule_view", "medcard_edit", "stock_view"]), old))
d0.conn.execute("INSERT INTO staff_roles(key, title, base, perms, known, sort, updated_at) VALUES('p_adm', 'Администратор', 'admin', ?, ?, 8, '')",
                (json.dumps(["schedule_view", "stock_view"]), old))
d0.conn.commit()
R = auth.roles(d0)
check("a «Врач» the director edited before 3.31 gets the right once (a right added later)", SR in R["doctor"]["perms"], R["doctor"]["perms"])
check("… the clinic's own position made from «Врач» too", SR in R["p_orto"]["perms"], R["p_orto"]["perms"])
check("… an administrator's does not", SR not in R["p_adm"]["perms"], R["p_adm"]["perms"])
d0.conn.execute("UPDATE staff_roles SET known=?, perms=? WHERE key='p_orto'", (json.dumps(auth.PERM_KEYS), json.dumps(["stock_view"])))
d0.conn.commit()
check("taken away later, it stays away", SR not in auth.roles(d0)["p_orto"]["perms"])

# ======================================================================== one computer
d = dbm.DB(Path(tempfile.mkdtemp()) / "L.db")
a = Api(d, W())
A = auth.Auth(d)
PEOPLE = (("boss", "Кравцова Ольга Петровна", "Директор", "director", None), ("doc", "Иванов Андрей Петрович", "Врач", "doctor", "7"),
          ("doc2", "Петрова Мария Олеговна", "Врач", "doctor", None), ("anna", "Белова Анна", "Менеджер склада", "stock_manager", None),
          ("ira", "Смирнова Ирина", "Медсестра", "nurse", None))
with d.tx() as c:
    for lg, nm, pos, role, did in PEOPLE:
        c.execute("INSERT INTO users(login, name, position, role, status, created_at, doctor_id) VALUES(?,?,?,?,'active','2025-01-01',?)",
                  (lg, nm, pos, role, did))
    for mid, nm, price in (("M1", "Перчатки нитриловые M", 420), ("M2", "Анестетик Убистезин", 95)):
        c.execute("INSERT INTO materials(id, name, unit, price, active) VALUES(?, ?, 'уп.', ?, 1)", (mid, nm, price))
    for lid, nm, ch in (("LOC-1", "Кабинет №1", "Кресло 1"), ("LOC-3", "Кабинет №3", "Кресло 3")):
        c.execute("INSERT OR REPLACE INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
                  "VALUES(?, ?, 'cabinet', '', ?, 1, 1, '', datetime('now'), datetime('now'))", (lid, nm, ch))
    for mid, q, loc in (("M1", 10, ""), ("M2", 20, ""), ("M1", 8, "LOC-1"), ("M2", 6, "LOC-1")):
        c.execute("INSERT INTO stock_moves(material_id, qty, price, kind, reason, user_name, at, location_id) VALUES(?,?,0,'receipt','','t',"
                  "datetime('now','-1 hour'),?)", (mid, q, loc))
replica.install(d)


def user(login):
    return dict(d.one("SELECT * FROM users WHERE login=?", (login,)))


def as_(login, fn):
    auth.set_current_user(user(login))
    try:
        return fn()
    finally:
        auth.set_current_user(None)


bal = lambda mid, loc: d.one("SELECT COALESCE(SUM(qty),0) AS q FROM stock_moves WHERE material_id=? AND location_id=?", (mid, loc))["q"]
h = as_("doc", lambda: a.stock_home())
check("the stock home: the doctor orders and records, does not receive, issue or write off at once",
      h["can"]["use"] and h["can"]["request"] and not h["can"]["receive"] and not h["can"]["issue"] and not h["can"]["direct"]
      and not h["can"]["approve"], h["can"])
rq = as_("doc", lambda: a.stock_request_save({"location_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 2}, {"material_id": "M2", "qty": 5}],
                                              "priority": "normal", "send": True}))
check("his request goes to the stock («Новая»), his own", rq["status"] == "new" and rq["created_by"] == "doc" and len(rq["lines"]) == 2, rq)
as_("anna", lambda: a.stock_request_save({"location_id": "LOC-3", "lines": [{"material_id": "M1", "qty": 1}], "send": True}))
mine = as_("doc", lambda: a.stock_requests())
check("he sees his own requests only", [r["id"] for r in mine] == [rq["id"]], [r["id"] for r in mine])
u1 = as_("doc", lambda: a.stock_use({"kind": "consume", "location_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 1}]}))
check("his consumption waits for the stock manager — the stock does not change", u1["status"] == "pending" and bal("M1", "LOC-1") == 8, u1)
u2 = as_("doc", lambda: a.stock_use({"kind": "writeoff", "location_id": "LOC-1", "lines": [{"material_id": "M2", "qty": 1}], "reason": "Истёк срок"}))
check("… a write-off too", u2["status"] == "pending" and bal("M2", "LOC-1") == 6, u2)
as_("doc", lambda: a.stock_approval_cancel(u2["id"]))
check("he cancels his own while it waits", d.one("SELECT status FROM stock_approvals WHERE id=?", (u2["id"],))["status"] == "cancelled")
refuses("… not someone else's request", lambda: as_("doc2", lambda: a.stock_request_cancel(rq["id"])), "")
r = as_("doc", lambda: a.stock_request_cancel(rq["id"]))
check("he cancels his own request", r["status"] == "cancelled", r)

# ======================================================================== the phone on the clinic's Wi-Fi
pl = phone_lan.PhoneLan(a, d, A)
dev = {"id": "dev1", "login": ""}
seq = [0]


def op(login, f):
    u, p = pl._user(login)
    seq[0] += 1
    return pl.op(u, p, dev, {"op": f"docop{seq[0]:05d}xx", **f}, "127.0.0.1")


ud, pd = pl._user("doc")
ub, pb = pl._user("boss")
m = phone_lan.me(ud, pd, "")["can"]
check("me(): the doctor's phone has the stock, «use», «request» — no money, no receiving, no direct write-off",
      m["stock"] and m["use"] and m["request"] and not m["money"] and not m["receive"] and not m["direct"] and not m["transfer"]
      and not m["approve"] and not m["control"], m)
r = op("doc", {"kind": "request", "lines": [{"material_id": "M1", "qty": 3}], "location_id": "LOC-1", "priority": "normal", "need_date": "",
               "comment": ""})
check("the phone: «Отправить заявку»", r["message"].startswith("Заявка") and d.one("SELECT status, created_by FROM stock_requests WHERE id=?",
                                                                                (r["id"],))["created_by"] == "doc", r)
rid = r["id"]
r = op("doc", {"kind": "use", "what": "writeoff", "lines": [{"material_id": "M1", "qty": 1}], "location_id": "LOC-1", "reason": "Повреждено"})
check("the phone: «Испорчено или просрочено» waits", r["status"] == "pending" and "согласование" in r["message"] and bal("M1", "LOC-1") == 8, r)
r = op("doc", {"kind": "request_cancel", "id": rid})
check("the phone: he cancels his request", r["message"] == "Заявка отменена" and d.one("SELECT status FROM stock_requests WHERE id=?", (rid,))["status"] == "cancelled")
refuses("the phone: he does not receive", lambda: op("doc", {"kind": "receive", "lines": [{"material_id": "M1", "qty": 1}]}), "")
refuses("… nor move", lambda: op("doc", {"kind": "transfer", "from_id": "", "to_id": "LOC-1", "lines": [{"material_id": "M1", "qty": 1}]}), "")
refuses("… nor approve", lambda: op("doc", {"kind": "decide", "id": u1["id"], "action": "approve"}), "")

# the norms without the money, the month's figures not at all
NORMS = {"services": [{"id": "S1", "title": "Пломба", "cost": 812.5, "lines": [{"material_id": "M1", "qty": 1}]}], "month": date.today().isoformat()[:7]}
now = "2026-12-04 10:00:00"
with d.tx() as c:
    c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES('boss:norms', ?, ?)", (json.dumps(NORMS, ensure_ascii=False), now))
    c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES('boss:month', ?, ?)", (json.dumps({"cost": 1}), now))
sett = lambda u, p: {json.loads(x["k"])[0]: x["row"] for x in pl.pull(u, p, {"since": 0})["rows"] if x["t"] == "stock_settings" and x["row"]}
sd, sb = sett(ud, pd), sett(ub, pb)
check("the doctor's phone: «boss:norms» without the cost, no «boss:month»", "boss:norms" in sd and "boss:month" not in sd
      and "cost" not in json.loads(sd["boss:norms"]["v"])["services"][0] and json.loads(sd["boss:norms"]["v"])["services"][0]["lines"], sd.get("boss:norms"))
check("the director's: the cost stays", json.loads(sb["boss:norms"]["v"])["services"][0]["cost"] == 812.5)
check("boss_sees: the doctor the norms, not the month", phone_lan.boss_sees({SR}, '["boss:norms"]') and not phone_lan.boss_sees({SR}, '["boss:month"]'))
check("norms_no_money: a broken row gives nothing, not an error", json.loads(phone_lan.norms_no_money({"v": "{"})["v"]) == {})
check("the doctor's phone pulls his own requests only", {x["row"]["created_by"] for x in pl.pull(ud, pd, {"since": 0})["rows"]
                                                         if x["t"] == "stock_requests" and x["row"]} == {"doc"})

# ======================================================================== his hours and the nurse of his cabinet
T0 = date(2026, 12, 4)
d1 = T0.isoformat()
d.meta_set("dp_chairs", json.dumps([{"id": 3, "title": "Кресло 1"}, {"id": 4, "title": "Кресло 3"}], ensure_ascii=False))
with d.tx() as c:
    c.execute("INSERT INTO doctors(id, name, branch_id, data, synced_at) VALUES('7', 'Иванов Андрей Петрович', NULL, '{}', '2026-12-01')")
    c.execute("INSERT INTO doctors(id, name, branch_id, data, synced_at) VALUES('8', 'Петрова Мария Олеговна', NULL, '{}', '2026-12-01')")
    for doc, ch, f, t in (("7", "3", "09:00", "15:00"), ("8", "3", "15:00", "21:00")):
        c.execute("INSERT INTO dp_schedule(doctor_id, day, chair_id, branch_id, time_from, time_to, synced_at) VALUES(?,?,?,?,?,?,?)",
                  (doc, d1, ch, "", f, t, "2026-12-01"))
v = stock_cloud.doctor_hours(d, T0)["days"][d1]
check("doctor_hours: the doctor's login rides with his hours (users.doctor_id), a doctor without one has none",
      v == [{"chair": "Кресло 1", "doctor": "Иванов А. П.", "from": "09:00", "to": "15:00", "login": "doc"},
            {"chair": "Кресло 1", "doctor": "Петрова М. О.", "from": "15:00", "to": "21:00"}], v)
with d.tx() as c:
    c.execute("UPDATE users SET status='fired' WHERE login='doc'")
check("… not a fired user's", "login" not in stock_cloud.doctor_hours(d, T0)["days"][d1][0])
with d.tx() as c:
    c.execute("UPDATE users SET status='active' WHERE login='doc'")

td = date.today().isoformat()


def mark(i, login, kind, at, loc):
    with d.tx() as c:
        c.execute("INSERT INTO shift_marks(id, login, kind, at, date, location_id, source, applied_at, result, created_at, updated_at) "
                  "VALUES(?,?,?,?,?,?,'phone',NULL,'',?,?)", (i, login, kind, f"{td} {at}:00", td, loc, td, td))


mark("SM-1", "ira", "in", "08:50", "LOC-3")
mark("SM-2", "ira", "in", "09:10", "LOC-1")   # moved to cabinet 1
mark("SM-3", "anna", "in", "08:30", "LOC-3")
mark("SM-4", "anna", "out", "12:00", "")
mark("SM-5", "doc", "in", "08:55", "")         # the doctor's own mark has no cabinet
cn = stock_cloud.cab_now(d)
check("cab_now: who is in which cabinet now — the last cabinet, not who has left, names and positions only",
      cn == {"date": td, "locs": {"LOC-1": [{"login": "ira", "name": "Смирнова Ирина", "title": "Медсестра"}]}}, cn)
check("… nothing of patients", "patient" not in json.dumps(cn))
check("… a day without marks: no cabinets", stock_cloud.cab_now(d, date.today() + timedelta(days=3))["locs"] == {})
sc = a._scloud()
sc._publish_boss(force=True)
row = d.one("SELECT v FROM stock_settings WHERE k='cab_now'")
check("the computer publishes it as a setting of the stock (every phone of the stock has it)", row and json.loads(row["v"])["locs"] == cn["locs"], row)
check("… and the nurse's phone gets it", "cab_now" in sett(*pl._user("ira")))
mark("SM-6", "ira", "out", "18:00", "")
check("everyone gone: the published value is cleared once", sc._publish_boss(force=True) is True
      and json.loads(d.one("SELECT v FROM stock_settings WHERE k='cab_now'")["v"])["locs"] == {})
check("… and not written again", sc._publish_boss(force=True) is False)
check("no new table travels: CATCHUP stays", "cab_now" not in stock_cloud.TABLES and "cab_now" not in replica.BY_NAME)

# ======================================================================== the cloud (static: Deno is not here)
ts = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")


def fn(src, name):
    i = src.index(f"function {name}(")
    return src[i:src.index("\n}\n", i)]


check("index.ts: me() — the doctor's stock, use and request", '"stock_control_all", "stock_request"].some((x) => p.has(x))' in ts
      and 'use: p.has("stock_edit") || p.has("stock_ops") || p.has("stock_request")' in ts
      and 'request: p.has("stock_edit") || p.has("stock_ops") || p.has("stock_request")' in ts)
check("index.ts: use, request, cancels let him in", 'need(ctx, "stock_edit", "stock_ops", "stock_request");' in fn(ts, "opUse")
      and 'need(ctx, "stock_edit", "stock_ops", "stock_request");' in fn(ts, "opRequest")
      and 'need(ctx, "stock_edit", "stock_ops", "stock_approve", "stock_request");' in fn(ts, "opApprovalCancel")
      and 'need(ctx, "stock_edit", "stock_ops", "stock_approve", "stock_request");' in fn(ts, "opRequestStatus"))
check("index.ts: nothing else of the stock for him", not any('"stock_request"' in n for f in ("opReceive", "opDecide", "opTransfer", "opPass")
                                                                    for n in re.findall(r"need\(ctx[^)]*\)", fn(ts, f))))
check("index.ts: bossSees — the norms for the doctor, the month for the director", 'if (key === "boss:month") return ctx.perms.has("stock_control_all");' in fn(ts, "bossSees")
      and '...(key === "boss:norms" ? ["stock_request"] : [])' in fn(ts, "bossSees"))
check("index.ts: the norms lose the cost without the money", "delete s.cost" in fn(ts, "normsNoMoney")
      and 'if (x.t === "stock_settings" && row && !m.can.money && settingKey(x.k) === "boss:norms") row = normsNoMoney(row);' in fn(ts, "ppull"))

# ======================================================================== the phone (static)
ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")
check("the phone: the doctor is told by the medical card and «request» without writing off at once, after every other role",
      'const doctor = () => myPerms().includes("medcard_edit") && can("request") && !can("direct") && !nurse() && !manager() && !chief() && !director();' in ph)
check("… his home in the route, before the plain one", "manager() ? viewManager() : doctor() ? viewDoctor() : viewHome();" in ph)
check("… the big buttons", "const nu = nurse() || manager() || chief() || director() || doctor();" in ph)
check("the phone: the routes of his screens and «Что сделать?»", all(x in ph for x in ('case "order": return viewOrder(qs);', 'case "myreqs": return viewMyReqs();',
                                                                                     'case "w": return viewWhat(', 'case "e": return viewEq(id, qs);')))
vd = fn(ph, "viewDoctor")
check("the phone: his home — the six tiles of the design", all(x in vd for x in ("#/order", "#/use", "#/myreqs", "#/norms", "#/n/cabinet", "#/n/writeoff",
                                                                               "Заказать материалы", "Записать расход", "Мои заявки", "Нормы расхода",
                                                                               "Материалы кабинета", "Испорчено")))
check("the phone: his shift card — his hours and the nurse of his cabinet", "myHours(" in fn(ph, "docShiftCard") or "docHoursLine(" in fn(ph, "docShiftCard"))
check("… «Медсестра» from cab_now", 'boss("cab_now")' in ph or "cab_now" in fn(ph, "cabMates"))
vo = fn(ph, "viewOrder")
check("the phone: «Заказать материалы» — Куда, the frequent ones, «−» / «+» or «Добавить», «мало», one «Отправить заявку»",
      all(x in vo for x in ("Куда", "Часто заказываете", "Добавить", 'kind: "request"', "location_id: c")) and "мало: " in fn(ph, "cabLeft") and "Отправить заявку · " in ph)
check("the phone: no price on his screens", all("₽" not in fn(ph, f) and "money" not in fn(ph, f) for f in ("viewDoctor", "viewOrder", "viewMyReqs", "docShiftCard")))
check("the phone: a scan opens «Что сделать?»", "go(`#/w/${r.t}/${encodeURIComponent(r.id)}`)" in fn(ph, "found"))
wa = fn(ph, "whatActs")
check("«Что сделать?» — the nurse and the doctor: «Использовали», «Заказать ещё», «Испорчено или просрочено»; the nurse «Вернуть на склад»",
      all(x in wa for x in ("Использовали", "Заказать ещё", "Испорчено или просрочено", "Вернуть на склад")))
check("… the stock: «Принять поставку», «Выдать в кабинет», «Списать»; the управляющий and the director open the card first",
      all(x in wa for x in ("Принять поставку", "Выдать в кабинет", "Списать", "Открыть карточку", "const lead = chief() || director();")))
check("… equipment: «На месте», «Записать ТО или ремонт», «Состояние и место», «Сфотографировать» by the rights",
      all(x in wa for x in ("На месте", "Записать ТО или ремонт", "Состояние и место", "Сфотографировать", 'can("equipment_edit")')))
vw = fn(ph, "viewWhat")
check("… nothing to do: straight to the card", "replace" in vw and ("#/e/" in vw and "#/m/" in vw))
check("the phone: the card of equipment opens a step from «Что сделать?»", 'qs.get("do")' in fn(ph, "viewEq") or "?do=" in fn(ph, "viewEq"))
check("the phone: the styles of the new pieces", all(x in css for x in (".orow{", ".ostep", ".oadd", ".myrq", ".wact", ".ms-card.dsh")))
check("the phone: a new cache for the new screens", int(re.search(r'const V = "dd-stock-(\d+)"', sw).group(1)) >= 14)
check("the phone: every icon it draws is there", re.search(r"\bsend: '", ph))

# ======================================================================== the visual QA covers them
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("visual QA: the doctor's phone and «Что сделать?» of every role", "async def doctor_track(" in vq and "doctor_track(" in vq.split("async def doctor_track(")[1]
      or vq.count("doctor_track(") >= 2)
check("… «Что сделать?» seen by each role", all(f"phone/{r}-what" in vq for r in ("nurse", "manager", "chief", "director", "doctor")))

print(f"OK {OK[0]}, FAIL {len(FAIL)}")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
