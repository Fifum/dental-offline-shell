"""3.20 «Принять поставку → Завести карточку»: a new material (with its photos and the other fields of its card) or a piece of
equipment made right from the screen of a delivery; the new material is at once in «Что пришло» and in the delivery, the
equipment is put on the books and shown in «Состав поставки». The forms are the usual ones (editMaterial, editEquipment)."""
import base64
import io
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import replica  # noqa: E402
from main import Api  # noqa: E402
from PIL import Image  # noqa: E402


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


def pic(color, size=(64, 48)):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


d = dbm.DB(); demo.ensure_demo(d, force=True)
a = Api(d, W())
replica.install(d)

# ------------------------------------------------------- a new material with its photos
u1, u2 = a.equipment_photo_upload("салфетки-упаковка.png", pic((30, 90, 200))), a.equipment_photo_upload("салфетки-штрихкод.png", pic((200, 200, 200)))
mid = a.save_material({"name": "Салфетки бумажные", "unit": "уп", "price": 85, "category": "Гигиена", "code": "SF-100",
                       "photos": [u1["file_id"], u2["file_id"]]})
m = a.material(mid)
check("the first photo is the main one", m["photo_id"] == u1["file_id"], m.get("photo_id"))
check("both photos in the card's gallery, in their order", m["photos"] == [u1["file_id"], u2["file_id"]], m.get("photos"))
check("the other fields of the card", (m["unit"], m["price"], m["category"], m["code"]) == ("уп", 85, "Гигиена", "SF-100"))
docs = d.q("SELECT kind, file_id FROM material_docs WHERE material_id=? AND deleted=0 ORDER BY created_at", (mid,))
check("the photos are documents «Фото» of the card (they go to the other computers with it)", [x["file_id"] for x in docs if x["kind"] == "photo"] == [u1["file_id"], u2["file_id"]], docs)
check("they go to the other computers", d.one("SELECT 1 AS x FROM sync_dirty WHERE tbl='material_docs'") is not None)

# a saved card keeps its gallery: «photos» is only for a new card
u3 = a.equipment_photo_upload("ещё.png", pic((1, 200, 1)))
a.save_material({"id": mid, "name": "Салфетки бумажные 100 шт", "photos": [u3["file_id"]]})
m = a.material(mid)
check("editing a card: «photos» changes nothing", m["photos"] == [u1["file_id"], u2["file_id"]] and m["name"] == "Салфетки бумажные 100 шт", m["photos"])

# never a patient's file
pid = d.one("SELECT id FROM patients LIMIT 1")["id"]
pf = a._files.add(pid, "snimok.png", base64.b64decode(pic((1, 2, 3)).split(",", 1)[1]), {"kind": "photo"})
m2 = a.save_material({"name": "Перчатки нитриловые", "photos": [pf["id"], "F-nope"]})
check("a patient's file or an unknown id is not attached", not a.material(m2)["photos"] and not a.material(m2)["photo_id"])
m3 = a.save_material({"name": "Маски медицинские"})
check("a new card without photos as before", not a.material(m3)["photos"])

# the new material is at once in «Что пришло» and is received in this delivery
rows = a.materials("", False, False, None)
check("the new material is in the list of the picker", any(x["id"] == mid for x in rows))
before = next(x for x in rows if x["id"] == mid)["balance"]
a.stock_receive({"number": "НК-77", "lines": [{"material_id": mid, "qty": 10, "price": 85}]})
after = next(x for x in a.materials("", False, False, None) if x["id"] == mid)["balance"]
check("received in the delivery", after - before == 10, (before, after))

# ------------------------------------------------------- rights
check("the storekeeper uploads the photos of a new card (or one with «Оборудование»)",
      auth.METHOD_PERMS.get("equipment_photo_upload") == ("equipment", "stock_edit"), auth.METHOD_PERMS.get("equipment_photo_upload"))
check("a new card: «Склад: приход, списание»", auth.METHOD_PERMS.get("save_material") == "stock_edit")
check("a piece of equipment: «Оборудование»", auth.METHOD_PERMS.get("save_equipment") == "equipment")

# ------------------------------------------------------- the screens
ui = ROOT / "app" / "ui"
nurse = (ui / "stock-nurse.js").read_text(encoding="utf-8")
stock_js = (ui / "stock.js").read_text(encoding="utf-8")
eqcard = (ui / "stock-eqcard.js").read_text(encoding="utf-8")
css = (ui / "styles-stocknurse.css").read_text(encoding="utf-8")


def body(src, start):
    i = src.index(start)
    j = src.index(") {", i) + 2  # the body, not the braces of the parameters
    depth = 0
    for k in range(j, len(src)):
        depth += {"{": 1, "}": -1}.get(src[k], 0)
        if depth == 0:
            return src[i:k + 1]
    return src[i:]


rc = body(nurse, "async function openReceiveScreen")
check("«Завести карточку» next to the scanner of «Что пришло»", 'pickerHtml(snStep(2, "Что пришло"), "Пришло", "", ncBtn)' in rc
      and 'id="rcNew"' in rc and "Завести карточку</span>" in rc)
check("the picker puts the buttons after the scanner's", 'id="pkScan" title="Сканер штрихкода">${SN_ICON.scan}</button>${tools}</div>' in nurse)
check("«Ничего не найдено» offers it with what was typed", "Ничего не найдено</b>${o.empty ? o.empty(q) : \"\"}" in nurse
      and "Нет в справочнике?" in rc and "Завести карточку${q ?" in rc and '$$("#pkRows [data-nc]")' in rc)
check("only with the rights: a material — «Склад: приход, списание», equipment — «Оборудование»",
      'const nc = {mat: can("stock_edit"), eq: can("equipment")};' in rc and "nc.mat || nc.eq ?" in rc)
check("both allowed: a menu «Материал» / «Оборудование»; one — that form at once",
      'if (!(nc.mat && nc.eq)) return newCard(nc.mat ? "mat" : "eq", name);' in rc and '"Материал"' in rc and '"Оборудование"' in rc)
check("the menu closes on Esc and a click beside it", 'e.key === "Escape"' in rc and '"mousedown", out, true' in rc)
check("the menu is not a hidden dropdown menu (dd-menu is shown only inside an open .dd)", '"sn-menu sn-nc-menu"' in rc and "dd-menu" not in rc)
check("a material: the usual card form, with the supplier of the invoice", 'editMaterial({name, supplier_id: $("#rcSup").value}, {receive: true, onSaved:' in rc)
check("…then it is in «Что пришло» and in the delivery (1 to start with)", "await load();" in rc and "if (!qtyOf(id)) st.lines.push({material_id: id, qty: 1" in rc
      and "pk.setQ(m.name || name);" in rc)
check("the picker can show a name", "setQ: v => {" in nurse)
check("equipment: the usual card form, the day and the invoice in it, back to the delivery",
      "editEquipment({name, purchase_date: $(\"#rcDate\").value || iso(new Date()), comment: from}" in rc and "onSaved: async (id, f) =>" in rc
      and "st.eqs.push(" in rc and "cartDraw();" in rc)
check("«Состав поставки» shows the equipment put on the books, the sum counts it", "Оборудование · на учёте" in rc
      and "st.eqs.reduce((a, x) => a + (+x.price || 0) * (+x.qty || 1), 0)" in rc)
check("«Оприходовать» with equipment only: its cards are its receipt, nothing to send",
      "if (!f.lines.length && st.eqs.length) { toast(\"Поставка принята\" + eqs); return stockHome(); }" in rc)
em = body(stock_js, "function editMaterial")
check("the material form: no starting stock in a delivery (the delivery is it)", "const noStart = receive || count;" in em
      and "${m.id || noStart ? \"\" :" in em and "start_qty: m.id || noStart ? null" in em)
check("the material form of a new card has its photos", 'id="mPh"' in em and "eqPhStrip($(\"#mPh\", box), newPh" in em
      and "...(m.id ? {} : {photos: newPh})" in em)
check("the material form says where the card goes", "После сохранения материал появится в «Что пришло» и сразу попадёт в эту поставку" in em)
ee = body(eqcard, "async function editEquipment")
check("the equipment form: onSaved instead of opening the card", "async function editEquipment(e, {onSaved, hint} = {})" in eqcard
      and "if (onSaved) onSaved(id, f); else openEquipment(id);" in ee)
check("styles: the button, the menu, the equipment in the delivery", all(x in css for x in (".sn-newcard{", ".sn-nc-menu{", ".sn-rc-eqh{", ".sn-pick .empty>span{")))

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
