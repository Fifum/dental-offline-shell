"""3.30 «Управляющий» and the director in the phone: the built-in position «Управляющий» (stock_control — purchases and
shortages up to the limit the director sets, 30 000 ₽ by default) and the director's «stock_control_all» above it. A purchase
(an order to a supplier) and a shortage (what a count found less than the book) wait as rows of stock_approvals of the kinds
«purchase» and «shortage»: approved, a purchase becomes the order of the id its form names, a shortage the moves of the count;
«Пересчитать» sends the shortage back with a task to the one who counted; «Передать директору» marks one above the limit. The
phone (the cloud of the stock and the clinic's Wi-Fi) decides and passes them on; the computer publishes «В клинике N из M»
and the month's figures (`boss:*`, for these two only); stock_orders travel through the cloud (CATCHUP 3.30)."""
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
import stock_flow  # noqa: E402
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
# ======================================================================== the rights and the position
check("two new rights in «Склад», after every older one (the order of the saved lists)",
      auth.PERM_KEYS[auth.PERM_KEYS.index("stock_control"):][:2] == ["stock_control", "stock_control_all"]  # 3.31 appends stock_request after them
      and auth.PERM_KEYS.index("stock_control") > auth.PERM_KEYS.index("tasks_assign")
      and {"stock_control", "stock_control_all"} <= set(dict(auth.PERM_GROUPS)["Склад"]))
check("the built-in «Управляющий»: the stock, the approvals up to the limit, the tasks, the reports — not above the limit",
      auth.ROLES["chief"]["title"] == "Управляющий"
      and {"stock_view", "stock_edit", "stock_approve", "stock_control", "tasks_assign", "reports", "shifts_edit"} <= set(auth.ROLES["chief"]["perms"])
      and "stock_control_all" not in auth.ROLES["chief"]["perms"] and "staff" not in auth.ROLES["chief"]["perms"])
check("the director has both", {"stock_control", "stock_control_all"} <= set(EP({"role": "director"})))
check("nobody else has them by the position", not any(p in v["perms"] for k, v in auth.ROLES.items() if k not in ("director", "chief")
                                                      for p in ("stock_control", "stock_control_all")))
check("the methods: decide with any of the three, pass with the control, the limit saved by the director only",
      set(auth.METHOD_PERMS["stock_approval_decide"]) == {"stock_approve", "stock_control", "stock_control_all"}
      and set(auth.METHOD_PERMS["stock_approval_pass"]) == {"stock_control", "stock_control_all"}
      and auth.METHOD_PERMS["stock_limits_save"] == "stock_control_all" and "stock_limits" in auth.METHOD_PERMS)
check("the journal: «Передать директору» and the limit", "stock_approval_pass" in auth.AUDITED and "stock_limits_save" in auth.AUDITED)

# a clinic's own «Управляющий» made before 3.30 and the founder's own position
d0 = dbm.DB(Path(tempfile.mkdtemp()) / "R.db")
auth.Auth(d0)
old = json.dumps(auth.PERM_KEYS[:auth.PERM_KEYS.index("stock_control")])
d0.conn.execute("INSERT INTO staff_roles(key, title, base, perms, known, sort, updated_at) VALUES('p_upr', 'Управляющий', 'admin', ?, ?, 5, '')",
                (json.dumps(["reports", "stock_view"]), old))
d0.conn.execute("INSERT INTO staff_roles(key, title, base, perms, known, sort, updated_at) VALUES('founder', 'Учредитель', 'admin', ?, ?, 50, '')",
                (json.dumps(["reports", "accounting", "equipment", "equipment_approve"]), old))
d0.conn.commit()
R = auth.roles(d0)
check("the clinic's own «Управляющий» gets the control once, the built-in one is not shown twice",
      "stock_control" in R["p_upr"]["perms"] and "stock_control_all" not in R["p_upr"]["perms"] and "chief" not in R, list(R))
check("the founder's own position (agrees the purchases of equipment) agrees those of materials too",
      {"stock_control", "stock_control_all"} <= set(R["founder"]["perms"]), R["founder"]["perms"])
d0.conn.execute("UPDATE staff_roles SET known=?, perms=? WHERE key='p_upr'", (json.dumps(auth.PERM_KEYS), json.dumps(["reports", "stock_view"])))
d0.conn.commit()
check("taken away later, it stays away", "stock_control" not in auth.roles(d0)["p_upr"]["perms"])

# ======================================================================== the replica and the cloud's tables
check("CATCHUP 3.30: a computer still on 3.29 skipped the orders the cloud wrote", tuple(map(int, replica.CATCHUP.split("."))) >= (3, 30), replica.CATCHUP)
check("stock_orders travel through the cloud of the stock", "stock_orders" in stock_cloud.TABLES)
check("… and no phone gets them (the Wi-Fi's tables of the stock)", "stock_orders" not in phone_lan.STOCK_T)

# ======================================================================== one computer
d = dbm.DB(Path(tempfile.mkdtemp()) / "L.db")
a = Api(d, W())
A = auth.Auth(d)
PEOPLE = (("boss", "Кравцова Ольга Петровна", "Директор", "director"), ("upr", "Новикова Светлана Игоревна", "Управляющий", "chief"),
          ("anna", "Белова Анна", "Менеджер склада", "stock_manager"), ("ira", "Смирнова Ирина", "Медсестра", "nurse"))
with d.tx() as c:
    for lg, nm, pos, role in PEOPLE:
        c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,'active','2025-01-01')", (lg, nm, pos, role))
    c.execute("INSERT INTO suppliers(id, name) VALUES('S1', 'Дентал-Снаб')")
    for mid, nm, price in (("M1", "Перчатки нитриловые M", 420), ("M2", "Анестетик Убистезин", 95), ("M3", "Композит Estelite A3", 2150)):
        c.execute("INSERT INTO materials(id, name, unit, price, active) VALUES(?, ?, 'уп.', ?, 1)", (mid, nm, price))
    c.execute("INSERT OR REPLACE INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
              "VALUES('LOC-3', 'Кабинет №3', 'cabinet', '', '', 1, 1, '', datetime('now'), datetime('now'))")
    for mid, q, loc in (("M1", 10, ""), ("M2", 20, ""), ("M1", 8, "LOC-3")):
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


F = stock_flow
fl = a._sflow
check("the limit: 30 000 ₽ by default, no budget", fl.limits()["limit"] == 30000 and fl.limits()["budget"] == 0, fl.limits())
refuses("the управляющий does not set the limit", lambda: as_("upr", lambda: a.stock_limits_save({"limit": 1})), "директор")
r = as_("boss", lambda: a.stock_limits_save({"limit": "25 000", "budget": 60000}))
check("the director sets the limit and the budget (rows of the stock's settings: the cloud and the phones have them)",
      r["limit"] == 25000 and r["budget"] == 60000 and d.one("SELECT v FROM stock_settings WHERE k='purchase_limit'")["v"] == "25000", r)
refuses("a limit below zero is refused", lambda: as_("boss", lambda: a.stock_limits_save({"limit": -5})), "от 0")
check("may_decide: the управляющий up to the limit, the director above, a write-off by stock_approve",
      fl.may_decide({"stock_control"}, "purchase", 25000) and not fl.may_decide({"stock_control"}, "purchase", 25000.5)
      and fl.may_decide({"stock_control_all"}, "shortage", 10 ** 6) and not fl.may_decide({"stock_approve"}, "purchase", 1))

ORD = {"supplier_id": "S1", "lines": [{"material_id": "M1", "qty": 20, "price": 420}, {"material_id": "M2", "qty": 50, "price": 95},
                                      {"material_id": "M3", "qty": 1, "price": 2150}], "comment": "к пятнице"}
n_orders = d.one("SELECT COUNT(*) AS n FROM stock_orders")["n"]
p1 = as_("anna", lambda: a.stock_order_save(ORD))
check("the stock manager's order waits as a purchase (no order yet)", isinstance(p1, dict) and p1["status"] == "pending" and "согласован" in p1["message"]
      and d.one("SELECT COUNT(*) AS n FROM stock_orders")["n"] == n_orders, p1)
ap1 = d.one("SELECT * FROM stock_approvals WHERE id=?", (p1["id"],))
form1 = json.loads(ap1["payload"])
check("… a row of stock_approvals «purchase»: the total, the summary of names, the order's id and number fixed",
      ap1["kind"] == "purchase" and ap1["status"] == "pending" and abs(ap1["total"] - (20 * 420 + 50 * 95 + 2150)) < 0.01
      and ap1["summary"].startswith("Перчатки") and form1["order_id"].startswith("PO-") and form1["number"] and form1["supplier_name"] == "Дентал-Снаб",
      (dict(ap1), form1))
row = fl.approval(p1["id"])
check("… shown with «over», the supplier, not passed", row["over"] is False and row["supplier_name"] == "Дентал-Снаб" and not row["passed"]
      and row["kind_title"] == "Закупка", {k: row.get(k) for k in ("over", "supplier_name", "passed", "kind_title")})
r = as_("upr", lambda: a.stock_approval_decide(p1["id"], "approve"))
o = d.one("SELECT * FROM stock_orders WHERE id=?", (form1["order_id"],))
check("the управляющий approves (within the limit): the order of the fixed id, «ordered», who agreed in its author",
      r["status"] == "approved" and r["doc_id"] == form1["order_id"] and o and o["status"] == "ordered" and "согласовал(а) Новикова" in o["user_name"]
      and len(json.loads(o["lines"])) == 3, (r.get("status"), dict(o) if o else None))
refuses("decided once: «already decided»", lambda: as_("upr", lambda: a.stock_approval_decide(p1["id"], "approve")), "")

big = {"supplier_id": "S1", "lines": [{"material_id": "M3", "qty": 15, "price": 2150}]}
p2 = as_("upr", lambda: a.stock_order_save(big))
check("the управляющий's own purchase above the limit waits too", isinstance(p2, dict) and p2["status"] == "pending", p2)
check("… marked «over»", fl.approval(p2["id"])["over"] is True)
refuses("… he cannot approve it: «решает директор»", lambda: as_("upr", lambda: a.stock_approval_decide(p2["id"], "approve")), "решает директор")
r = as_("upr", lambda: a.stock_approval_pass(p2["id"]))
pp = json.loads(d.one("SELECT payload FROM stock_approvals WHERE id=?", (p2["id"],))["payload"])["passed"]
check("«Передать директору»: who and when on the card, still pending", pp["by"] == "upr" and pp["at"] and r["status"] == "pending", pp)
cn = fl.counts("anna", approver=True, control=True)
check("the badges: a purchase waiting is «to_control», not a write-off «to_approve»", cn["to_control"] == 1 and cn["to_approve"] == 0, cn)
refuses("rejecting without a reason is refused", lambda: as_("boss", lambda: a.stock_approval_decide(p2["id"], "reject")), "причин")
r = as_("boss", lambda: a.stock_approval_decide(p2["id"], "reject", "Дорого, есть дешевле"))
check("the director rejects with the reason the author sees", r["status"] == "rejected" and r["answer"] == "Дорого, есть дешевле", r)
p3 = as_("upr", lambda: a.stock_order_save({"supplier_id": "S1", "lines": [{"material_id": "M2", "qty": 10, "price": 95}]}))
check("the управляющий's own purchase within the limit: ordered at once (the order's id)", isinstance(p3, str) and p3.startswith("PO-")
      and d.one("SELECT status FROM stock_orders WHERE id=?", (p3,))["status"] == "ordered", p3)
check("… and recorded as an approved purchase (the month's budget counts it)",
      d.one("SELECT status FROM stock_approvals WHERE kind='purchase' AND doc_id=?", (p3,))["status"] == "approved")
lim = fl.limits()
check("the budget: what the approved purchases of the month took", abs(lim["spent"] - (20 * 420 + 50 * 95 + 2150 + 950)) < 0.01, lim)

# a shortage: the nurse counts her cabinet
inv = as_("ira", lambda: a.stock_inventory({"location_id": "LOC-3", "lines": [{"material_id": "M1", "actual": 5}], "comment": "пересчёт"}))
check("the nurse's count: the shortage is not written, it waits", inv.get("held") and inv.get("shortage") and inv["diffs"] == []
      and d.one("SELECT COALESCE(SUM(qty),0) AS q FROM stock_moves WHERE material_id='M1' AND location_id='LOC-3'")["q"] == 8, inv)
sh = d.one("SELECT * FROM stock_approvals WHERE id=?", (inv["shortage"],))
shf = json.loads(sh["payload"])
check("… a row «shortage»: the place, the count's document, 3 уп. by 420 ₽", sh["kind"] == "shortage" and sh["location_id"] == "LOC-3"
      and shf["doc_id"] == inv["id"] and shf["lines"][0]["qty"] == 3 and abs(sh["total"] - 1260) < 0.01, (dict(sh), shf))
check("… the count's document exists (the moves will point at it)", d.one("SELECT kind FROM stock_docs WHERE id=?", (inv["id"],))["kind"] == "inventory")
r = as_("upr", lambda: a.stock_approval_decide(sh["id"], "recount", "Проверьте нижнюю полку"))
t = d.one("SELECT * FROM staff_tasks WHERE id=?", ("ST-rc-" + sh["id"],))
check("«Пересчитать»: the shortage goes back, the one who counted gets a task for today",
      r["status"] == "recount" and t and t["assignee"] == "ira" and t["title"].startswith("Пересчитать:") and "Кабинет №3" in t["title"]
      and "нижнюю полку" in t["details"] and t["due"] == date.today().isoformat(), (r.get("status"), dict(t) if t else None))
inv2 = as_("ira", lambda: a.stock_inventory({"location_id": "LOC-3", "lines": [{"material_id": "M1", "actual": 5}]}))
r = as_("upr", lambda: a.stock_approval_decide(inv2["shortage"], "approve"))
mv = d.q("SELECT * FROM stock_moves WHERE uid LIKE ?", (f"n-{inv2['shortage']}-%",))
check("«Утвердить»: the moves of the count, fixed uids, the count's document, the reason",
      r["status"] == "approved" and len(mv) == 1 and mv[0]["qty"] == -3 and mv[0]["kind"] == "inventory" and mv[0]["doc_id"] == inv2["id"]
      and mv[0]["reason"] == "Недостача по инвентаризации" and "утвердил(а)" in mv[0]["user_name"], [dict(x) for x in mv])
fl.stock.write_shortage(json.loads(d.one("SELECT payload FROM stock_approvals WHERE id=?", (inv2["shortage"],))["payload"]), "x", inv2["shortage"])
check("… written twice (another computer, the cloud) is written once", len(d.q("SELECT 1 FROM stock_moves WHERE uid LIKE ?", (f"n-{inv2['shortage']}-%",))) == 1)
inv3 = as_("upr", lambda: a.stock_inventory({"location_id": "LOC-3", "lines": [{"material_id": "M1", "actual": 4}]}))
check("the управляющий's own count within the limit: written at once", not inv3.get("held") and len(inv3["diffs"]) == 1, inv3)

# the stock home
h = as_("upr", lambda: a.stock_home())
check("the stock home: «control» for the управляющий, the limits", h["can"]["control"] and not h["can"]["control_all"] and h["limits"]["limit"] == 25000,
      {k: h.get(k) for k in ("can", "limits")})

# ======================================================================== the phone on the clinic's Wi-Fi
pl = phone_lan.PhoneLan(a, d, A)
dev = {"id": "dev1", "login": ""}
seq = [0]


def op(login, f):
    u, p = pl._user(login)
    seq[0] += 1
    return pl.op(u, p, dev, {"op": f"bossop{seq[0]:05d}x", **f}, "127.0.0.1")


uu, pu = pl._user("upr")
ub, pb = pl._user("boss")
ui, pi = pl._user("ira")
check("me(): the управляющий controls, the director above the limit too", phone_lan.me(uu, pu, "")["can"]["control"]
      and not phone_lan.me(uu, pu, "")["can"]["control_all"] and phone_lan.me(ub, pb, "")["can"]["control_all"])
p4 = as_("anna", lambda: a.stock_order_save({"supplier_id": "S1", "lines": [{"material_id": "M3", "qty": 13, "price": 2150}]}))
p5 = as_("anna", lambda: a.stock_order_save({"supplier_id": "S1", "lines": [{"material_id": "M1", "qty": 5, "price": 420}]}))
rows = pl.pull(uu, pu, {"since": 0})["rows"]
check("the управляющий's phone pulls the purchases waiting", {p4["id"], p5["id"]} <= {x["row"]["id"] for x in rows if x["t"] == "stock_approvals" and x["row"]})
check("… and never the orders", not any(x["t"] == "stock_orders" for x in rows))
refuses("the phone: above the limit the управляющий's «Согласовать» is refused", lambda: op("upr", {"kind": "decide", "id": p4["id"], "action": "approve"}),
        "решает директор")
r = op("upr", {"kind": "pass", "id": p4["id"]})
check("the phone: «Передать директору»", r["message"] == "Передано директору"
      and json.loads(d.one("SELECT payload FROM stock_approvals WHERE id=?", (p4["id"],))["payload"])["passed"]["by"] == "upr", r)
refuses("the nurse cannot pass anything on", lambda: op("ira", {"kind": "pass", "id": p4["id"]}), "")
r = op("upr", {"kind": "decide", "id": p5["id"], "action": "approve"})
check("the phone: the управляющий approves a purchase within the limit — the order is written", r["message"] == "Закупка согласована — заказ записан"
      and d.one("SELECT status FROM stock_orders WHERE id=?", (json.loads(d.one("SELECT payload FROM stock_approvals WHERE id=?", (p5["id"],))["payload"])["order_id"],))["status"] == "ordered", r)
r = op("boss", {"kind": "decide", "id": p4["id"], "action": "approve"})
check("the phone: the director approves the one above the limit", r["message"] == "Закупка согласована — заказ записан"
      and d.one("SELECT status FROM stock_approvals WHERE id=?", (p4["id"],))["status"] == "approved", r)
inv4 = as_("ira", lambda: a.stock_inventory({"location_id": "LOC-3", "lines": [{"material_id": "M1", "actual": 3}]}))
r = op("upr", {"kind": "decide", "id": inv4["shortage"], "action": "recount"})
check("the phone: «Пересчитать»", r["message"] == "Отправлено на пересчёт" and d.one("SELECT status FROM stock_approvals WHERE id=?", (inv4["shortage"],))["status"] == "recount", r)

# ======================================================================== what the computer publishes for these phones
td = date.today().isoformat()
with d.tx() as c:
    for p in ("login:ira", "login:anna", "login:upr"):
        c.execute('INSERT OR REPLACE INTO work_shifts(person, date, start, "end", note, user_name, updated_at) VALUES(?,?,?,?,?,?,?)',
                  (p, td, "09:00", "18:00", "", "t", td))
    c.execute('INSERT INTO time_marks(id, person, date, came, "left", note, by, edited, updated_at) VALUES(?,?,?,?,?,?,?,0,?)',
              ("TM1", "login:ira", td, "08:55", None, "", "t", td))
    c.execute('INSERT INTO time_marks(id, person, date, came, "left", note, by, edited, updated_at) VALUES(?,?,?,?,?,?,?,0,?)',
              ("TM2", "login:anna", td, "09:01", "13:00", "", "t", td))
sn = stock_cloud.staff_now(d)
check("«В клинике N из M»: who came and has not left, of everyone planned today — two numbers", sn == {"date": td, "in": 1, "of": 3}, sn)
check("… nothing for a day nobody works", stock_cloud.staff_now(d, date.today() + timedelta(days=40))["of"] == 0)
bd = a._boss_data()
check("the month's figures: the cost, the doctors, the norms — no patients", set(bd) == {"boss:month", "boss:norms"}
      and bd["boss:month"]["month"] == td[:7] and "by_doctor" in bd["boss:month"] and "services" in bd["boss:norms"]
      and "patient" not in json.dumps(bd, ensure_ascii=False), bd)
sc = a._scloud()
check("the computer's cloud worker gets the figures' function", sc.boss is not None)
sc._publish_boss(force=True)
check("published: «staff_now» and «boss:*» as settings of the stock", {r["k"] for r in d.q("SELECT k FROM stock_settings WHERE k IN ('staff_now','boss:month','boss:norms')")}
      == {"staff_now", "boss:month", "boss:norms"})
check("… not again when nothing changed", sc._publish_boss(force=True) is False)
keys = lambda u, p: {json.loads(x["k"])[0] for x in pl.pull(u, p, {"since": 0})["rows"] if x["t"] == "stock_settings"}
kn, ku, kb = keys(ui, pi), keys(uu, pu), keys(ub, pb)
check("the nurse's phone gets no «boss:*», «staff_now» it may", not any(k.startswith("boss:") for k in kn) and "staff_now" in kn, kn)
check("the управляющий's: the norms, not the month's money", "boss:norms" in ku and "boss:month" not in ku, ku)
check("the director's: both", {"boss:norms", "boss:month"} <= kb, kb)
check("boss_sees: the same rule as the cloud's", phone_lan.boss_sees({"stock_control"}, '["boss:norms"]') and not phone_lan.boss_sees({"stock_control"}, '["boss:month"]')
      and phone_lan.boss_sees({"stock_view"}, '["purchase_limit"]') and not phone_lan.boss_sees({"stock_view"}, '["boss:norms"]'))

# ======================================================================== the cloud (static: Deno is not here)
ts = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")


def fn(src, name):
    i = src.index(f"function {name}(")
    return src[i:src.index("\n}\n", i)]


check("index.ts: stock_orders in TABLES, not in the phones' STOCK_T", '"shift_checks", "stock_orders",' in ts  # 3.34: the lessons' tables follow
      and '"stock_orders"' not in ts[ts.index("const STOCK_T"):ts.index("const EQUIP_T")])
check("index.ts: me() — control and control_all", 'control: p.has("stock_control") || p.has("stock_control_all"), control_all: p.has("stock_control_all")' in ts)
dc = fn(ts, "decideControl")
check("index.ts: decide — a purchase or a shortage goes to decideControl", "if (CONTROL.has(a.data.kind)) return decideControl(ctx, a, f);" in fn(ts, "opDecide"))
check("index.ts: the limit from «purchase_limit», 30 000 by default; above it only stock_control_all",
      'one(ctx, "stock_settings", "purchase_limit")' in fn(ts, "limitOf") and "const LIMIT_DEFAULT = 30000;" in ts
      and '!ctx.perms.has("stock_control_all") && Number(a.data.total || 0) > lim' in dc and "решает директор" in dc)
check("index.ts: an approved purchase writes the order of the form's id; a shortage the moves n-<id>-<i>",
      'form.order_id' in dc and 't: "stock_orders"' in dc and 'status: "ordered"' in dc and "`n-${a.data.id}-${i}`" in dc and '"Недостача по инвентаризации"' in dc)
check("index.ts: «Пересчитать» — status recount and a task to the counter", '"recount"' in dc and '"ST-rc-" + a.data.id' in fn(ts, "recountTask"))
check("index.ts: the messages are the Wi-Fi's", all(m in dc for m in ("Закупка согласована — заказ записан", "Недостача утверждена и списана",
                                                                    "Отправлено на пересчёт", "Отклонено")))
check("index.ts: «pass» is an op", "pass: opPass" in ts and 'form.passed = { by: ctx.user.login, name: who(ctx), at }' in fn(ts, "opPass"))
check("index.ts: ppull — the control sees every approval, «boss:*» by bossSees", '"stock_control", "stock_control_all"].some((x) => ctx.perms.has(x))' in fn(ts, "ppull")
      and 'if (x.t === "stock_settings" && !bossSees(ctx, x.k)) continue;' in fn(ts, "ppull") and 'if (key === "boss:month") return ctx.perms.has("stock_control_all");' in fn(ts, "bossSees"))
check("the Wi-Fi's messages are the cloud's", phone_lan.decided("purchase", "approve") == "Закупка согласована — заказ записан"
      and phone_lan.decided("shortage", "approve") == "Недостача утверждена и списана" and phone_lan.decided("shortage", "recount") == "Отправлено на пересчёт")

# ======================================================================== the phone (static)
ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")
check("the phone: the director and the управляющий come before the stock manager in the route",
      "case undefined: return nurse() ? viewNurse() : director() ? viewDirector() : chief() ? viewChief() : manager() ? viewManager() : " in ph)
check("… told by the rights", 'const director = () => myPerms().includes("stock_control_all");' in ph
      and 'const chief = () => myPerms().includes("stock_control") && !director();' in ph)
check("the phone: the screens of the tiles", all(f'case "{k}": return' in ph for k in ("dec", "places", "cabs", "invs", "norms", "budget", "bydoc", "cost",
                                                                                     "losses", "fin", "reports", "ctl")))
check("the phone: the управляющий's home — three numbers, the first purchase, six tiles",
      all(x in fn(ph, "viewChief") for x in ('"Закупки"', '"Списания"', '"Недостачи"', "Остатки всех складов", "Кабинеты", "Сроки годности",
                                             "Инвентаризация", "Нормы расхода", "Поставить задачу", "Ждут вашего решения")))
check("the phone: the director's home — his orders, the summary of the month, six tiles",
      all(x in fn(ph, "viewDirector") for x in ("ordersHtml(set)", "Стоимость запасов", "Расход за месяц", "Недостачи и потери", "Финансовая сводка",
                                                "Бюджет закупок", "Расход по&nbsp;врачам", "Себестоимость лечения", "Отчёты")))
check("the phone: «Ждут решения» — by kind, the director's «Только вы решаете» / «Может решить и управляющий»",
      all(x in fn(ph, "viewDec") for x in ("Только вы решаете", "Может решить и управляющий", '["Закупки", P, "p"]', '["Недостачи", N, "n"]')))
cc = fn(ph, "ctrlCard")
check("the phone: above the limit — «решает директор» and «Передать директору»; a shortage «Утвердить» / «Пересчитать»",
      "решает директор" in cc and 'data-pass="' in cc and "Передать директору" in cc and "Утвердить" in cc and 'data-recount="' in cc
      and "Закупка сверх бюджета" in cc and "не&nbsp;хватает" in cc)
check("the phone: the ops «pass» and «decide recount»", 'kind: "pass"' in ph and 'action: "recount"' in ph)
check("the phone: the stock manager's write-offs are write-offs only (3.28)", "!CTRL.has(a.kind)" in ph.split("const waitAps = () =>")[1][:160])
check("the phone: «В клинике N из M» from «staff_now» of today", 'boss("staff_now")' in fn(ph, "staffNow") and "v.date === today()" in fn(ph, "staffNow"))
check("the phone: the big buttons for them too", "const nu = nurse() || manager() || chief() || director()" in ph)
check("the phone: the styles of the new pieces", all(x in css for x in (".cnts{", ".cn.hot", ".pass{", ".sum{", ".sr .v small.down", ".tkc-due.late", ".bud .bar")))
check("the phone: a new cache for the new screens", int(re.search(r'const V = "dd-stock-(\d+)"', sw).group(1)) >= 13)
check("the phone: every icon it draws is there", all(re.search(rf"\b{i}: '", ph) for i in ("store", "gauge", "pen", "rub", "wallet", "docu", "minusc",
                                                                                       "tooth", "chart", "fwd", "clock")))

# ======================================================================== the program (static)
sn_js = (ROOT / "app" / "ui" / "stock-nurse.js").read_text(encoding="utf-8")
lots = (ROOT / "app" / "ui" / "stock-lots.js").read_text(encoding="utf-8")
stk = (ROOT / "app" / "ui" / "stock.js").read_text(encoding="utf-8")
check("the program: a purchase or a shortage opens with its own buttons", "function openControl(" in sn_js and "Согласовать и записать заказ" in sn_js
      and "Утвердить и списать" in sn_js and "api.stock_approval_pass(id)" in sn_js and '"recount"' in sn_js)
check("the program: «Порог и бюджет» in «Закупки» for the director", "async function editLimits(" in lots and 'can("stock_control_all")' in lots
      and "api.stock_limits_save(" in lots)
check("the program: a purchase that waits and a held shortage are said", "const orderSaved = " in lots and "function invDone(" in stk
      and "ждёт решения управляющего или директора" in stk)
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("visual QA: the управляющий's and the director's phones seeded and shot", "async def boss_track" in vq and '("phone/chief-home", "#/")' in vq
      and '("phone/director-home", "#/")' in vq and "boss_track(browser, ids)" in vq)

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
