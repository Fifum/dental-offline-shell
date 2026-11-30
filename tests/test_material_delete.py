"""3.21.2: «Удалить карточку» of a material — a clinic asked that only the director deletes a card made by mistake
(no machinations with the stock).

Checked: the administrator and the storekeeper with the right to edit the stock are refused by the server and see
«Удалить карточку может директор» in the card's menu; the director deletes; a card with something on the stock is not
deleted until the balance is written off (or counted, when it is below zero), so nothing leaves the stock without a
document; the history of the card stays, its norms of the services go; the journal names the card (not its id), once.
The JS parts are checked statically."""
import json
import os
import socket
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
from main import Api  # noqa: E402
from server import ClinicServer  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


d = dbm.DB(); demo.ensure_demo(d, force=True)
a = Api(d, W())

# ------------------------------------------------------------------ rights
check("the right of the method is still «Справочник, приход, списание»", auth.METHOD_PERMS.get("delete_material") == "stock_edit")
check("no id-only journal line: the method writes its own with the card's name", "delete_material" not in auth.AUDITED)

s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
ClinicServer(a, d, port=PORT, host="127.0.0.1").start()


def call(kind, name, *args, token=""):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{kind}/{name}", data=json.dumps(list(args)).encode(),
                                 headers={"Content-Type": "application/json", "X-Session": token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


TD = call("auth", "bootstrap", {"name": "Директор Клиники", "login": "dir", "password": "secret1"})[1]["token"]
TOK = {}
for login, role in (("keeper", "storekeeper"), ("adm", "admin")):
    call("auth", "register", {"name": login, "login": login, "password": "secret1"})
    u = next(x for x in call("auth", "staff_list", token=TD)[1]["staff"] if x["login"] == login)
    call("auth", "staff_save", {"id": u["id"], "role": role, "status": "active"}, token=TD)
    TOK[login] = call("auth", "login", login, "secret1")[1]["token"]


def active(mid):
    return d.one("SELECT active FROM materials WHERE id=?", (mid,))["active"]


def journal(action):
    return d.q("SELECT * FROM audit WHERE action=? ORDER BY id", (action,))


# a card made by mistake, with a starting balance and a norm of a service
code, mid = call("api", "save_material", {"name": "Тестовый матерьял", "unit": "шт", "code": "T-1", "price": 10,
                                          "start_qty": 5}, token=TD)
check("a card is made", code == 200 and mid, (code, mid))
svc = d.one("SELECT id FROM services WHERE active=1 LIMIT 1")["id"]
with d.tx() as c:
    c.execute("INSERT INTO service_materials(service_id, material_id, qty) VALUES(?,?,1)", (svc, mid))

# ------------------------------------------------------------------ not the director
for login in ("keeper", "adm"):
    code, card = call("api", "material", mid, token=TOK[login])
    check(f"{login}: may edit the card", code == 200 and card["can"]["edit"], card.get("can"))
    check(f"{login}: may not delete it (the menu says who does)", card["can"].get("delete") is False, card.get("can"))
    code, r = call("api", "delete_material", mid, token=TOK[login])
    check(f"{login}: the server refuses", code >= 400 and "может только директор" in (r.get("error") or ""), (code, r))
    check(f"{login}: the card stays", active(mid) == 1)
code, card = call("api", "material", mid, token=TD)
check("the director may delete", code == 200 and card["can"].get("delete") is True, card.get("can"))

# ------------------------------------------------------------------ a balance first
code, r = call("api", "delete_material", mid, token=TD)
check("a card with a balance is refused", code >= 400 and "нельзя удалить: на складе числится 5 шт" in (r.get("error") or "")
      and "спишите остаток" in r["error"], (code, r))
check("…and stays, with its norm", active(mid) == 1 and d.one("SELECT 1 AS x FROM service_materials WHERE material_id=?", (mid,)))
check("nothing in the journal yet", not journal("Удаление карточки материала"))

code, _ = call("api", "stock_write_off", {"reason": "Карточка заведена по ошибке", "lines": [{"material_id": mid, "qty": 7}]}, token=TD)
bal = a._stock.balance(mid)
if bal < 0:  # the write-off went below zero (allowed with a warning in some clinics): a count is asked then
    code, r = call("api", "delete_material", mid, token=TD)
    check("below zero: a count is asked", code >= 400 and "проведите инвентаризацию" in (r.get("error") or ""), (code, r))
    call("api", "stock_inventory", {"lines": [{"material_id": mid, "actual": 0}]}, token=TD)
else:
    call("api", "stock_write_off", {"reason": "Карточка заведена по ошибке", "lines": [{"material_id": mid, "qty": bal}]}, token=TD)
check("the balance is zero now", a._stock.balance(mid) == 0, a._stock.balance(mid))
moves = d.q("SELECT * FROM stock_moves WHERE material_id=?", (mid,))

# ------------------------------------------------------------------ the director deletes
code, r = call("api", "delete_material", mid, token=TD)
check("the director deletes", code == 200 and r is True, (code, r))
check("the card is gone from the lists", active(mid) == 0 and all(x["id"] != mid for x in a._stock.materials()))
check("its history stays", len(d.q("SELECT * FROM stock_moves WHERE material_id=?", (mid,))) == len(moves) >= 2)
check("its card still opens for the history", (a._stock.material(mid) or {}).get("active") == 0)
check("the norms of the services go", not d.one("SELECT 1 AS x FROM service_materials WHERE material_id=?", (mid,)))
j = journal("Удаление карточки материала")
check("the journal names the card and who deleted it", len(j) == 1 and "«Тестовый матерьял»" in j[0]["detail"]
      and "арт. T-1" in j[0]["detail"] and j[0]["user_name"] == "Директор Клиники", j)
check("no line with the bare id", not d.q("SELECT 1 AS x FROM audit WHERE action='Удаление материала'"))
code, r = call("api", "delete_material", mid, token=TD)
check("once more: nothing to do, no second journal line", code == 200 and len(journal("Удаление карточки материала")) == 1, (code, r))

# a card without a balance is deleted at once
code, mid2 = call("api", "save_material", {"name": "Пустая карточка", "unit": "уп"}, token=TD)
code, r = call("api", "delete_material", mid2, token=TD)
check("a card without anything on the stock is deleted at once", code == 200 and active(mid2) == 0, (code, r))

# ------------------------------------------------------------------ the program itself (no employees) may
d3 = dbm.DB(Path(tempfile.mkdtemp()) / "solo.db"); demo.ensure_demo(d3, force=True)
a3 = Api(d3, W())
m3 = a3.save_material({"name": "Без сотрудников", "unit": "шт"})
check("a clinic without employees: the window deletes", a3.delete_material(m3) is True
      and d3.one("SELECT active FROM materials WHERE id=?", (m3,))["active"] == 0)
check("…and the card says it may", (a3.material(a3.save_material({"name": "Ещё", "unit": "шт"})) or {}).get("can", {}).get("delete") is True)

# ------------------------------------------------------------------ JS (static)
UI = ROOT / "app" / "ui"
sj = (UI / "stock.js").read_text(encoding="utf-8")
mc = (UI / "stock-matcard.js").read_text(encoding="utf-8")
allui = "".join(p.read_text(encoding="utf-8") for p in UI.glob("*.js"))
check("«Убрать из справочника» is «Удалить карточку» now", "Убрать из справочника" not in allui and "Удалить карточку" in sj and "Удалить карточку" in mc)
check("the editor shows the button to the director only", '${m.id && matMayDelete() ? `<button class="btn ghost small danger" id="mDel">Удалить карточку</button>`' in sj
      and 'const matMayDelete = () => can("stock_edit") && (!ME || ME.role === "director");' in sj)
md = sj[sj.index("async function matDelete("):sj.index("async function openStockDoc(")]
check("one flow for both places", "del.onclick = () => matDelete(m," in sj and 'if (k === "del") return matDelete(m, mtClose);' in mc)
check("the flow reads the card anew (the balance of now)", "f = await api.material(m.id)" in md)
check("a balance: no delete, the write-off is offered with its reason",
      'ok: "Списать остаток"' in md and 'openStockDoc("writeoff"' in md and 'reason: "Карточка заведена по ошибке"' in md
      and md.index('openStockDoc("writeoff"') < md.index("api.delete_material"))
check("below zero: a count", "Проведите инвентаризацию" in md)
check("a typo is fixed, not deleted", "исправьте её: «Редактировать»" in md)
check("the question says what stays", 'ask(`Удалить карточку «${f.name}»?`' in md and "История поставок и движения сохранится" in md
      and "журнал действий" in md)
check("the card's menu: the director deletes, the others read who does",
      '(c.delete ? ["del", "Удалить карточку"] : ["nodel", "Удалить карточку может директор"])' in mc
      and '${k === "nodel" ? "disabled" : ""}' in mc)
css = (UI / "styles-eqcard.css").read_text(encoding="utf-8")
check("a disabled item looks disabled, «Удалить карточку» is red", ".eqc-menu button:disabled{" in css and ".eqc-menu button.danger-t{color:var(--danger)}" in css)
check("a deleted card says so", "Карточка удалена. История поставок и движения сохранилась" in mc)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
