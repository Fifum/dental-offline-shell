"""3.19.3: leaving the demo leaves nothing made in it — the stock and the equipment included — and brings back what the clinic had
before; a computer that left the demo with an older version loses the leftovers once (demo_sandbox.py)."""
import base64
import io
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import config  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import demo_sandbox as ds  # noqa: E402
import replica  # noqa: E402
from main import Api  # noqa: E402
from PIL import Image  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


TMP = Path(tempfile.mkdtemp())
buf = io.BytesIO(); Image.new("RGB", (300, 200), (40, 120, 200)).save(buf, "PNG")
PNG = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
buf2 = io.BytesIO(); Image.new("RGB", (300, 200), (200, 60, 40)).save(buf2, "PNG")
PNG2 = "data:image/png;base64," + base64.b64encode(buf2.getvalue()).decode()


def n(d, sql, args=()):
    return d.one(sql, args)["n"]


def dump(d) -> dict:
    """Every row of every table of the sandbox (what has to be as it was before the demo)."""
    have = {r["name"] for r in d.q("SELECT name FROM sqlite_master WHERE type='table'")}
    out = {}
    for t in ds.SANDBOX:
        if t in have:
            out[t] = sorted(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) for r in d.q(f'SELECT * FROM "{t}"'))
    return out


def dump_copy(path) -> dict:
    c = sqlite3.connect(str(path)); c.row_factory = sqlite3.Row
    out = {}
    for t in json.loads(c.execute("SELECT v FROM info WHERE k='tables'").fetchone()[0]):
        out[t] = sorted(json.dumps(dict(r), ensure_ascii=False, sort_keys=True, default=str) for r in c.execute(f'SELECT * FROM "{t}"'))
    c.close()
    return out


def diff(a, b):
    return {t: (len(a.get(t, [])), len(b.get(t, []))) for t in set(a) | set(b) if a.get(t, []) != b.get(t, [])}


check("the sandbox: the stock, equipment, requests, CRM, money …",
      {"materials", "stock_moves", "stock_docs", "stock_lots", "stock_requests", "stock_approvals", "stock_orders", "equipment",
       "equipment_events", "equipment_requests", "equipment_moves", "equipment_receipts", "equipment_plans", "equipment_purchases",
       "material_docs", "equipment_docs", "patient_files", "crm_leads", "expenses", "lab_orders", "certificates", "waitlist"}
      <= set(ds.SANDBOX), ds.SANDBOX)
check("…not accounts, positions, templates, the price list, settings or the journal",
      not {"users", "staff_roles", "templates", "services", "audit", "stock_settings", "crm_settings"} & set(ds.SANDBOX))
check("the wiped tables are DB.wipe's", set(dbm.DB.LOCAL_TABLES) | {"notes", "patients"} == ds.WIPED)

# ================================================ A. a program installed in the demo (the case of the screenshot) ==
config.save_settings({"demo": True})
dA = dbm.DB(TMP / "fresh.db")
aA = Api(dA, W())
demo.ensure_demo(dA, force=True)
replica.install(dA)
copy = ds.keep_path(dA)
check("A: a just-installed program keeps its tables at the first start in the demo", ds.active(dA) and copy.exists(), copy)
before = dump_copy(copy)
check("A: the copy was made before the demo stock came", not any("demo_" in r for r in before.get("materials", [])), before.get("materials"))
check("A: the demo stock is there", n(dA, "SELECT COUNT(*) n FROM materials WHERE id LIKE 'demo_%'") > 10)
pid = dA.one("SELECT id FROM patients LIMIT 1")["id"]
cab = aA.stock_location_save({"name": "Кабинет № 1", "kind": "cabinet"})
rq = aA.stock_request_save({"location_id": cab, "priority": "urgent", "lines": [{"material_id": "demo_m10", "qty": 20}], "send": True})
use = aA.stock_use({"kind": "writeoff", "lines": [{"material_id": "demo_m5", "qty": 1}], "date": "2026-11-28", "time": "13:48",
                    "reason": "Испорчен"})
check("A: a write-off made in the demo is done at once", use["status"] == "done" and use["doc_id"], use)
rdoc = aA.stock_receive({"lines": [{"material_id": "demo_m1", "qty": 5, "price": 60, "lot": "L-1", "expires": "2027-12-01"}]})
mid = aA.save_material({"name": "Материал из демо", "unit": "шт", "price": 10, "start_qty": 3})
wdoc = aA.stock_write_off({"lines": [{"material_id": mid, "qty": 1}], "reason": "Тест"})
eid = aA.save_equipment({"name": "стоматологическая установка", "price": 1000})
aA.equipment_event({"equipment_id": eid, "kind": "service", "date": "2026-11-28", "text": "ТО"})
oid = aA.stock_order_save({"lines": [{"material_id": "demo_m3", "qty": 2, "price": 300}]})
ph = aA.stock_photo_set("material", "demo_m2", "m.png", PNG)
ph2 = aA.stock_photo_set("equipment", eid, "e.png", PNG)
files_dir = config.data_dir() / "files" / "_stock"
check("A: the photos are on the disk", any(files_dir.glob(ph["photo_id"] + "*")) and any(files_dir.glob(ph2["photo_id"] + "*")))
made = {"stock_requests": rq["id"], "stock_approvals": use["id"], "stock_docs": wdoc, "materials": mid, "equipment": eid,
        "stock_orders": oid}
for t, rid in made.items():
    check(f"A: made in the demo: {t}", dA.one(f"SELECT 1 AS x FROM {t} WHERE id=?", (rid,)))

r = aA.save_settings({"demo": False})
check("A: the demo is off", not config.load_settings().get("demo") and not r.get("demo"), r.get("demo"))
for t, rid in made.items():
    check(f"A: gone after the demo: {t}", not dA.one(f"SELECT 1 AS x FROM {t} WHERE id=?", (rid,)), rid)
for t in ("materials", "stock_moves", "stock_lots", "stock_docs", "stock_requests", "stock_approvals", "stock_orders", "equipment",
          "equipment_events", "equipment_docs", "material_docs", "suppliers", "service_materials", "expenses"):
    check(f"A: nothing of the demo in {t}", n(dA, f"SELECT COUNT(*) n FROM {t}") == len(before.get(t, [])), n(dA, f"SELECT COUNT(*) n FROM {t}"))
check("A: every table of the sandbox is as before the demo", dump(dA) == before, diff(dump(dA), before))
check("A: the photos went to files/_deleted", not any(files_dir.glob(ph["photo_id"] + "*")) and not any(files_dir.glob(ph2["photo_id"] + "*"))
      and any((config.data_dir() / "files" / "_deleted").glob(ph["photo_id"] + "*")))
check("A: the copy is gone", not copy.exists() and not ds.active(dA) and not ds._flag(dA))
replica.stamp(dA, config.node_id())
check("A: the rows of the demo never leave this computer (no versions of them to send)",
      not dA.one("SELECT 1 AS x FROM sync_rows WHERE tbl='stock_requests' AND base IS NOT NULL"))

# ======================================== B. a clinic with its own stock goes into the demo and out of it ==
config.save_settings({"demo": False})
dB = dbm.DB(TMP / "real.db")
aB = Api(dB, W())
replica.install(dB)
M = aB.save_material({"name": "Композит клиники", "unit": "г", "price": 300, "start_qty": 0})
place = aB.stock_location_save({"name": "Кабинет № 2", "kind": "cabinet"})
aB.stock_receive({"lines": [{"material_id": M, "qty": 10, "price": 300, "lot": "K-7", "expires": "2027-06-01"}]})
aB.stock_write_off({"lines": [{"material_id": M, "qty": 2}], "reason": "Брак"})
E = aB.save_equipment({"name": "Автоклав клиники", "price": 400000})
rqB = aB.stock_request_save({"location_id": place, "lines": [{"material_id": M, "qty": 1}], "send": True})["id"]
oB = aB.stock_order_save({"lines": [{"material_id": M, "qty": 5, "price": 290}]})
with dB.tx() as c:  # a lead of the CRM about a real patient (DB.wipe takes those whose patient is not loaded)
    c.execute("INSERT INTO crm_leads(id, name, phone, patient_id, stage, created_by, created_at) VALUES('L-real', 'Пациент', '1', 'p-77', 'new', 'Администратор', '2026-11-20 10:00:00')")
real = dump(dB)
bal0 = aB._stock.balance(M)
aB.save_settings({"demo": True})
check("B: going into the demo keeps the clinic's tables", ds.active(dB) and ds.keep_path(dB).exists())
check("B: the stock stays in the demo", aB._stock.balance(M) == bal0)
# in the demo: the real stock is used and changed, new things are made, real rows are deleted
aB.stock_write_off({"lines": [{"material_id": M, "qty": 3}], "reason": "В демо"})
aB.save_material({"id": M, "name": "Композит клиники", "unit": "г", "price": 999})
aB.stock_request_cancel(rqB)
E2 = aB.save_equipment({"name": "Установка из демо", "price": 1})
aB.equipment_set({"id": E, "status": "repair"})
rqB2 = aB.stock_request_save({"location_id": place, "lines": [{"material_id": M, "qty": 4}], "send": True})
apB = aB.stock_use({"kind": "consume", "lines": [{"material_id": M, "qty": 1}], "reason": "Расход", "draft": True})
with dB.tx() as c:
    c.execute("DELETE FROM stock_orders WHERE id=?", (oB,))
    c.execute("DELETE FROM stock_lots")
check("B: the demo changed the stock", aB._stock.balance(M) == bal0 - 3 and not dB.one("SELECT 1 AS x FROM stock_orders WHERE id=?", (oB,)))
dirty0 = {r["k"] for r in dB.q("SELECT k FROM sync_dirty WHERE tbl='materials'")}
with dB.tx() as c:
    c.execute("DELETE FROM sync_dirty")  # as if the changes of the demo were stamped already (they go up only from here)
aB.save_settings({"demo": False})
after = dump(dB)
check("B: every table of the sandbox is as before the demo", after == real, diff(after, real))
check("B: the balance is back", aB._stock.balance(M) == bal0, aB._stock.balance(M))
check("B: the price is back", dB.one("SELECT price FROM materials WHERE id=?", (M,))["price"] == 300)
check("B: the request is open again", dB.one("SELECT status FROM stock_requests WHERE id=?", (rqB,))["status"] == "new")
check("B: the order deleted in the demo is back", dB.one("SELECT 1 AS x FROM stock_orders WHERE id=?", (oB,)))
check("B: the lot is back", dB.one("SELECT lot FROM stock_lots WHERE material_id=?", (M,))["lot"] == "K-7")
check("B: the equipment is in use again", dB.one("SELECT status FROM equipment WHERE id=?", (E,))["status"] == "in_use")
check("B: what the demo made is gone", not dB.one("SELECT 1 AS x FROM equipment WHERE id=?", (E2,))
      and not dB.one("SELECT 1 AS x FROM stock_requests WHERE id=?", (rqB2["id"],))
      and not dB.one("SELECT 1 AS x FROM stock_approvals WHERE id=?", (apB["id"],)))
check("B: the CRM lead of a real patient is back", dB.one("SELECT 1 AS x FROM crm_leads WHERE id='L-real'"))
dirty = {(r["tbl"], r["k"]) for r in dB.q("SELECT tbl, k FROM sync_dirty")}
check("B: what came back goes to the other computers and the cloud of the stock (replicated)",
      ("materials", replica.ks([M])) in dirty and ("stock_orders", replica.ks([oB])) in dirty and ("stock_requests", replica.ks([rqB])) in dirty,
      sorted(dirty)[:10])
check("B: a row the demo did not touch gets no new version", ("suppliers", replica.ks(["x"])) not in dirty
      and ("stock_locations", replica.ks([place])) not in dirty, dirty0)
check("B: the copy is gone", not ds.keep_path(dB).exists() and not ds.active(dB))

# a copy that is not this database's is never used
dB2 = dbm.DB(TMP / "stray.db")
Api(dB2, W())
ds.begin(dB2)
with dB2.tx() as c:
    c.execute("INSERT INTO materials(id, name, unit, price, active) VALUES('M-after', 'после копии', 'шт', 1, 1)")
ds._set_flag(dB2, ds.FLAG, "1999-01-01 00:00:00.000")
ds.end(dB2)
check("a stray copy (another database's mark) is not applied", dB2.one("SELECT 1 AS x FROM materials WHERE id='M-after'"))
check("…and is deleted", not ds.keep_path(dB2).exists())
# a copy left while the program is not in the demo is forgotten at the start, never applied over real work later
ds.begin(dB2)
config.save_settings({"demo": False})
Api(dB2, W())
check("a copy is forgotten at a start out of the demo", not ds.active(dB2) and not ds.keep_path(dB2).exists())

# ================================ C. a computer that left the demo with 3.19.2 (the state of the screenshot) ==
config.save_settings({"demo": True})
dC = dbm.DB(TMP / "old.db")
aC = Api(dC, W())
demo.ensure_demo(dC, force=True)
replica.install(dC)
cabC = aC.stock_location_save({"name": "Кабинет № 1", "kind": "cabinet"})
rqC = aC.stock_request_save({"location_id": cabC, "lines": [{"material_id": "demo_m10", "qty": 20}], "send": True})
useC = aC.stock_use({"kind": "writeoff", "lines": [{"material_id": "demo_m5", "qty": 1}], "reason": "Испорчен"})
pendC = aC.stock_use({"kind": "consume", "lines": [{"material_id": "demo_m8", "qty": 2}], "reason": "Расход", "draft": True})
rdC = aC.stock_receive({"lines": [{"material_id": "demo_m1", "qty": 5, "price": 60, "lot": "L-9", "expires": "2027-12-01"}]})
wdC = aC.stock_write_off({"lines": [{"material_id": "demo_m2", "qty": 1}], "reason": "Тест"})
eqC = aC.save_equipment({"name": "стоматологическая установка", "price": 1})
eqrC = aC.equipment_request_save({"equipment_id": "demo_e3", "kind": "repair", "description": "Не греет"})
phC = aC.stock_photo_set("equipment", "demo_e3", "e.png", PNG)  # into the gallery of the card (equipment_docs)
phC2 = aC.stock_photo_set("equipment", "demo_e4", "e2.png", PNG2)  # …this one real equipment shows too (below)
# what 3.19.2 did: no copy, and DB.wipe() took the demo's own rows only
ds.forget(dC)
config.save_settings({"demo": False})
dC.wipe()
check("C: 3.19.2 left the request, the write-off, the documents and the lots",
      dC.one("SELECT 1 AS x FROM stock_requests WHERE id=?", (rqC["id"],)) and dC.one("SELECT 1 AS x FROM stock_approvals WHERE id=?", (useC["id"],))
      and n(dC, "SELECT COUNT(*) n FROM stock_lots WHERE material_id LIKE 'demo_%'") > 0
      and dC.one("SELECT 1 AS x FROM stock_docs WHERE id=?", (wdC,)) and not dC.one("SELECT 1 AS x FROM stock_moves WHERE doc_id=?", (wdC,)))
# the clinic's real work after that
with dC.tx() as c:
    c.execute("DELETE FROM db_flags WHERE k=?", (ds.ONCE,))
stockC = aC._stock
MR = stockC.save_material({"name": "Перчатки клиники", "unit": "пара", "price": 9, "start_qty": 0})
rrC = stockC.receive({"lines": [{"material_id": MR, "qty": 100, "price": 9}]}, "Админ")
rqR = aC._sflow.save_request({"location_id": cabC, "lines": [{"material_id": MR, "qty": 10}], "send": True}, "adm", "Админ", True)
mixed = {"id": "RQ-mixed"}  # a request with a real line too (made before the demo materials went)
with dC.tx() as c:
    c.execute("INSERT INTO stock_requests(id, number, lines, status, created_at) VALUES('RQ-mixed', '9', ?, 'new', '2026-11-20 10:00:00')",
              (json.dumps([{"material_id": MR, "qty": 1}, {"material_id": "demo_m1", "qty": 1}]),))
inv = stockC.inventory({"lines": [{"material_id": MR, "actual": 100}]}, "Админ")
check("C: a count without differences has no moves", inv["diffs"] == [] and not dC.one("SELECT 1 AS x FROM stock_moves WHERE doc_id=?", (inv["id"],)))
with dC.tx() as c:  # a write-off another computer sent whose moves have not come yet
    c.execute("INSERT INTO stock_docs(id, kind, number, date, total, user_name, created_at) VALUES('W-other', 'writeoff', '7', '2026-11-29', 5, 'x', '2026-11-29 09:00:00')")
with dC.tx() as c:
    c.execute("INSERT OR REPLACE INTO sync_rows(tbl, k, ver, base) VALUES('stock_docs', ?, ?, '{}')",
              (replica.ks(["W-other"]), replica.make_ver("othernode1", 1764400000000)))
with dC.tx() as c:
    c.execute("UPDATE equipment SET photo_id=? WHERE id=?", (phC2["photo_id"], eqC))
    # the document of the approved demo write-off came back from the cloud of the stock with its version
    c.execute("INSERT OR REPLACE INTO sync_rows(tbl, k, ver, base) VALUES('stock_docs', ?, ?, '{}')",
              (replica.ks([useC["doc_id"]]), replica.make_ver("cloudnode", 1764400000000)))
aC3 = Api(dC, W())  # 3.19.3 starts
for what, sql, rid in (("the request of demo materials", "SELECT 1 AS x FROM stock_requests WHERE id=?", rqC["id"]),
                       ("the write-off of the demo gel", "SELECT 1 AS x FROM stock_approvals WHERE id=?", useC["id"]),
                       ("the draft of demo materials", "SELECT 1 AS x FROM stock_approvals WHERE id=?", pendC["id"]),
                       ("its document, though its version came from the cloud", "SELECT 1 AS x FROM stock_docs WHERE id=?", useC["doc_id"]),
                       ("the receipt without moves", "SELECT 1 AS x FROM stock_docs WHERE id=?", rdC),
                       ("the write-off without moves", "SELECT 1 AS x FROM stock_docs WHERE id=?", wdC),
                       ("the request for demo equipment", "SELECT 1 AS x FROM equipment_requests WHERE id=?", eqrC if isinstance(eqrC, str) else eqrC.get("id")),
                       ("the photo of demo equipment", "SELECT 1 AS x FROM patient_files WHERE id=?", phC["photo_id"]),
                       ("its place in the gallery", "SELECT 1 AS x FROM equipment_docs WHERE file_id=?", phC["photo_id"])):
    check(f"C: gone once: {what}", not dC.one(sql, (rid,)), rid)
check("C: the lots of demo materials are gone", n(dC, "SELECT COUNT(*) n FROM stock_lots WHERE material_id LIKE 'demo_%'") == 0)
for what, sql, rid in (("the real material", "SELECT 1 AS x FROM materials WHERE id=?", MR),
                       ("the real receipt", "SELECT 1 AS x FROM stock_docs WHERE id=?", rrC),
                       ("the real request", "SELECT 1 AS x FROM stock_requests WHERE id=?", rqR["id"]),
                       ("a request with one real line", "SELECT 1 AS x FROM stock_requests WHERE id=?", mixed["id"]),
                       ("the count without differences", "SELECT 1 AS x FROM stock_docs WHERE id=?", inv["id"]),
                       ("a document another computer sent", "SELECT 1 AS x FROM stock_docs WHERE id=?", "W-other"),
                       ("a photo real equipment shows", "SELECT 1 AS x FROM patient_files WHERE id=?", phC2["photo_id"]),
                       ("equipment made by hand (nothing tells it from real equipment)", "SELECT 1 AS x FROM equipment WHERE id=?", eqC)):
    check(f"C: stays: {what}", dC.one(sql, (rid,)), rid)
check("C: the real balance stays", stockC.balance(MR) == 100, stockC.balance(MR))
dirtyC = {(r["tbl"], r["k"]) for r in dC.q("SELECT tbl, k FROM sync_dirty")}
check("C: the deletions are replicated (the cloud of the stock and the other computers lose them too)",
      ("stock_requests", replica.ks([rqC["id"]])) in dirtyC and ("stock_approvals", replica.ks([useC["id"]])) in dirtyC
      and ("stock_docs", replica.ks([wdC])) in dirtyC)
check("C: once", ds._flag(dC, ds.ONCE) == ds.ONCE_VER and ds.once(dC) is None)

# a clinic that never had the demo stock: a write-off document without moves is not touched
config.save_settings({"demo": False})
dD = dbm.DB(TMP / "never.db")
Api(dD, W())
with dD.tx() as c:
    c.execute("DELETE FROM db_flags WHERE k=?", (ds.ONCE,))
    c.execute("INSERT INTO stock_docs(id, kind, number, date, total, user_name, created_at) VALUES('W-lone', 'writeoff', '1', '2026-11-01', 0, 'x', '2026-11-01 10:00:00')")
ds.once(dD)
check("D: without the demo stock ever here, documents without moves stay", dD.one("SELECT 1 AS x FROM stock_docs WHERE id='W-lone'"))

# ================================================ E. joining a clinic network from the demo ==
config.save_settings({"demo": True})
dE = dbm.DB(TMP / "join.db")
aE = Api(dE, W())
cabE = aE.stock_location_save({"name": "Кабинет", "kind": "cabinet"})
rqE = aE.stock_request_save({"location_id": cabE, "lines": [{"material_id": "demo_m10", "qty": 1}], "send": True})
eqE = aE.save_equipment({"name": "Компрессор из демо", "price": 1})
import p2p  # noqa: E402
p2p._leave_demo(dE)
check("E: joining a clinic from the demo leaves nothing of it", not dE.one("SELECT 1 AS x FROM stock_requests WHERE id=?", (rqE["id"],))
      and not dE.one("SELECT 1 AS x FROM equipment WHERE id=?", (eqE,)) and not dE.one("SELECT 1 AS x FROM stock_locations WHERE id=?", (cabE,))
      and not config.load_settings().get("demo"))

# ================================================ the hooks and the words ==
main_src = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
check("the switch keeps the tables on the way in and brings them back on the way out",
      "demo_sandbox.begin(self._db)" in main_src and "demo_sandbox.end(self._db)" in main_src
      and main_src.index("demo_sandbox.begin(self._db)") < main_src.index("self._db.wipe()  # never mix") < main_src.index("demo_sandbox.end(self._db)"))
check("the start: a copy in the demo, the leftovers once out of it", "demo_sandbox.begin(db, late=True)" in main_src and "demo_sandbox.once(db)" in main_src)
check("joining a clinic from the demo", "demo_sandbox.end(db)" in (ROOT / "app" / "p2p.py").read_text(encoding="utf-8"))
js = (ROOT / "app" / "ui" / "app.js").read_text(encoding="utf-8")
check("the question says the stock goes too", js.count("Всё, что сделано в демо-режиме, будет удалено — склад и оборудование тоже.") == 2)
check("…and that the stock comes back", js.count("Склад и оборудование вернутся к сегодняшнему виду, когда вы выключите демо.") == 2)
guide = (ROOT / "docs" / "Руководство Dental Desk.md").read_text(encoding="utf-8")
check("the guide says so", "Всё, что сделано в демо-режиме, удаляется, когда его выключают" in guide)

# 3.21.4: a clinic just made on a new computer («Создать клинику на этом компьютере» turns the demo off) — the demo turned on
# in Settings has its stock and equipment at once, not only after the program is opened again
import p2p  # noqa: E402
d4 = dbm.DB(Path(tempfile.mkdtemp()) / "home.db")
config.save_settings({"demo": True, "clinic_key": "", "cloud_key": ""})  # a just-installed program: no clinic yet
a4 = Api(d4, W())  # the program opens (a fresh install starts in the demo), then the first-run screen
p2p.create_clinic(db=d4, fresh=True)
check("a new clinic leaves the demo, its stock too", not config.load_settings().get("demo")
      and not d4.one("SELECT 1 AS x FROM materials LIMIT 1"), d4.one("SELECT COUNT(*) AS n FROM materials")["n"])
a4.save_settings({"demo": True})
n_mat = d4.one("SELECT COUNT(*) AS n FROM materials")["n"]
n_eq = d4.one("SELECT COUNT(*) AS n FROM equipment")["n"]
check("the demo turned on: its stock is there at once", n_mat >= 10 and d4.one("SELECT 1 AS x FROM materials WHERE id='demo_m1'"), n_mat)
check("…its equipment and lots too", n_eq >= 5 and d4.one("SELECT 1 AS x FROM stock_docs WHERE id='demo_r2'"), n_eq)
check("…with numbers МТ-…", all(r["number"] for r in d4.q("SELECT number FROM materials")))
check("…and only once (another start adds nothing)", (Api(d4, W()) and d4.one("SELECT COUNT(*) AS n FROM materials")["n"]) == n_mat)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  ✗", f)
sys.exit(1 if FAIL else 0)
