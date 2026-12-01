"""3.22.2 «Инвентаризация → Завести карточку» (a clinic asked for a button in sight on the screens of the count): a material or a
piece of equipment found in the count but missing in the list gets its card right there — the usual forms (editMaterial,
editEquipment) — and is at once a row of this count: a material with 0 by the books (the count makes its surplus), a piece of
equipment already «Найдено» with a note. The rows typed before stay; the rights are those of «Новый материал» / «Добавить
оборудование»."""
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
from main import Api  # noqa: E402


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


d = dbm.DB(); demo.ensure_demo(d, force=True)
a = Api(d, W())

# ------------------------------------------------------- a material found in the count
mid = a.save_material({"name": "Валики ватные, рулон", "unit": "уп", "price": 120, "category": "Гигиена", "code": "VV-02"})
row = next((x for x in a.materials("", False, False, None) if x["id"] == mid), None)
check("the new card is in the list of the count, 0 by the books", row is not None and row["balance"] == 0, row and row["balance"])
r = a.stock_inventory({"comment": "годовая", "lines": [{"material_id": mid, "actual": 14}]})
check("the count makes its stock: a surplus of what was found", [(x["book"], x["actual"], x["diff"]) for x in r["diffs"]] == [(0, 14, 14)], r["diffs"])
mv = d.one("SELECT qty, price, kind FROM stock_moves WHERE material_id=? ORDER BY id DESC LIMIT 1", (mid,))
check("…a move «Инвентаризация» at the card's price", (mv["qty"], mv["price"], mv["kind"]) == (14, 120, "inventory"), mv)
check("the balance is what was found", next(x for x in a.materials("", False, False, None) if x["id"] == mid)["balance"] == 14)

# a count of one place: the new card is 0 there and the surplus goes to that place
lid = a.stock_location_save({"name": "Кабинет 3 (проверка)", "kind": "cabinet"})
m2 = a.save_material({"name": "Салфетки нагрудные", "unit": "шт", "price": 4})
at = next(x for x in a.materials("", False, False, lid) if x["id"] == m2)
check("in a place: the new card is in its list with 0", at["balance"] == 0, at["balance"])
a.stock_inventory({"location_id": lid, "lines": [{"material_id": m2, "actual": 50}]})
check("…the surplus lands in that place", next(x for x in a.materials("", False, False, lid) if x["id"] == m2)["balance"] == 50)
check("…and not in the main stock", next(x for x in a.materials("", False, False, "") if x["id"] == m2)["balance"] == 0)

# ------------------------------------------------------- a piece of equipment found in the check
eid = a.save_equipment({"name": "Аппарат воздушно-абразивный", "serial": "AF-20417", "category": "Медицинское оборудование"})
check("the new piece is in the list of the check", any(e["id"] == eid for e in a.equipment_list("", False)))
res = a.equipment_inventory_batch([{"id": eid, "found": True, "comment": "Карточка заведена при инвентаризации", "condition": "ok"}])
check("checked with the others in one go", res["done"] == 1 and not res["not_found"] and not res["diffs"], res)
log = next((x for x in a.equipment_inventory_log() if x["equipment_id"] == eid), None)
check("«История» shows it found, with the note", log is not None and log["found"] and "Карточка заведена при инвентаризации" in log["text"], log)
li = (a.equipment(eid) or {}).get("last_inventory") or {}
check("the card knows the day of its check", li.get("found") and li.get("date"), li)

# ------------------------------------------------------- rights: as «Новый материал» / «Добавить оборудование»
check("a material card and its count: «Склад: приход, списание, инвентаризация»",
      auth.METHOD_PERMS.get("save_material") == "stock_edit" and auth.METHOD_PERMS.get("stock_inventory") == "stock_edit")
check("a piece of equipment and its check: «Оборудование»",
      auth.METHOD_PERMS.get("save_equipment") == "equipment" and auth.METHOD_PERMS.get("equipment_inventory_batch") == "equipment")

# ------------------------------------------------------- the screens
ui = ROOT / "app" / "ui"
stock_js = (ui / "stock.js").read_text(encoding="utf-8")
css = (ui / "styles-stock.css").read_text(encoding="utf-8")
guide = (ROOT / "docs" / "Руководство Dental Desk.md").read_text(encoding="utf-8")


def body(src, start):
    i = src.index(start)
    j = src.index(") {", i) + 2  # the body, not the braces of the parameters
    depth = 0
    for k in range(j, len(src)):
        depth += {"{": 1, "}": -1}.get(src[k], 0)
        if depth == 0:
            return src[i:k + 1]
    return src[i:]


check("the tabs: «Материалы» with «Склад: приход…», «Оборудование» with «Оборудование»",
      'inv_mat: can("stock_edit"), inv_eq: can("equipment")' in stock_js)
check("one button for both screens, «Завести карточку» with the plus, as in «Принять поставку»",
      "const invNcBtn = (id, label = \"Завести карточку\") =>" in stock_js and "${SN_ICON.plus}<span>${label}</span></button>" in stock_js
      and 'class="btn inv-newcard"' in stock_js)

im = body(stock_js, "async function invMaterials")
check("materials: the button above the list, next to «Печать бланка», only with the right",
      'const nc = can("stock_edit");' in im and '<span class="grow"></span>${nc ? invNcBtn("invNew") : ""}<button class="btn ghost" id="invSheet">' in im)
check("materials: «Ничего не найдено» offers it with what was typed", "Нет в справочнике? " in im and "invNcLabel(name)" in im
      and "newCard(barcode ? {barcode} : {name})" in im)
check("materials: an unknown barcode of the scanner — a card with that barcode",
      "/^\\d{8,14}$/.test(r.barcode || \"\")" in im and "Завести карточку с этим штрихкодом" in im)
check("materials: an empty list has the button too (the table is there, hidden)", '<table class="tbl compact inv-t" ${mats.length ? "" : "hidden"}>' in im
      and "Заведите карточки — материалы появятся здесь ${invNcBtn(\"\")}" in im)
check("materials: the usual card form without a starting stock, the category of the filter",
      "editMaterial({...pre, ...(cat ? {category: cat} : {})}, {count: true, onSaved: async id => {" in im)
check("materials: the new card becomes the first row, not a new screen (the typed rows stay)",
      'tb.insertAdjacentHTML("afterbegin", invRows([m]));' in im and "mats.push(m);" in im
      and '$("[data-im]", tr).oninput = () => invRecount(body);' in im and 'invNewRow(tr, "[data-im]");' in im)
check("materials: «Провести» works once a card is in an empty list", 't.hidden = false; $("#invOk").disabled = false;' in im)

ie = body(stock_js, "async function invEquipment")
check("equipment: the button before «Отметить все найденными», only with the right",
      'const nc = can("equipment");' in ie and '${nc ? invNcBtn("ieNew") : ""}<button class="btn ghost" id="ieAll">' in ie)
check("equipment: the usual card form in the place being checked, back to the check",
      'editEquipment({name, ...(where && where !== "-" ? {location_id: where} : {})},' in ie
      and "После сохранения оборудование появится в этой инвентаризации отмеченным «Найдено»" in ie)
check("equipment: the new piece is the first row, «Найдено», with a note; the rows keep their marks",
      'tb.insertAdjacentHTML("afterbegin", rowHtml(e));' in ie and "bindRow(tr);" in ie and 'mark(tr, "1");' in ie
      and '$("[data-com]", tr).value = "Карточка заведена при инвентаризации";' in ie and "list.unshift(e);" in ie)
check("equipment: «Ничего не найдено» offers it with what was typed", "Нет в списке? ${invNcBtn(\"\", invNcLabel(q.value.trim()))}" in ie
      and "newCard(q.value.trim())" in ie)
check("equipment: an empty list (or place) has the button too", '<table class="tbl compact ie-t" ${list.length ? "" : "hidden"}>' in ie
      and "Заведите карточку — оборудование появится здесь ${invNcBtn(\"\")}" in ie)

em = body(stock_js, "function editMaterial")
check("the material form: no starting stock in a count (the count is it), its own hint",
      "const noStart = receive || count;" in em and "${m.id || noStart ? \"\" :" in em and "start_qty: m.id || noStart ? null" in em
      and "После сохранения материал появится в списке инвентаризации — впишите, сколько его нашли" in em)
check("the new row: marked «новая карточка», in sight, the cursor in it",
      "новая карточка" in stock_js and 'tr.classList.add("inv-new");' in stock_js and 'tr.scrollIntoView({block: "center"});' in stock_js)
check("styles: the button, «Ничего не найдено», the new row green (not the red of «Нет»)",
      all(x in css for x in (".inv-newcard{", ".inv-newcard svg{", ".inv-none{", "tr.inv-new td{background:var(--ok-soft)}", ".pill.inv-new-pill{")))
check("the guide tells of it with pictures", "**«Завести карточку»** над списком" in guide
      and "guide/img/x-inventory-newcard.jpg" in guide and "guide/img/x-inventory-newcard-eq.jpg" in guide
      and (ROOT / "docs" / "guide" / "img" / "x-inventory-newcard.jpg").exists()
      and (ROOT / "docs" / "guide" / "img" / "x-inventory-newcard-eq.jpg").exists())
check("no starting stock field is lost for «Новый материал» of «Остатки»", 'on("#stNew", () => editMaterial({}));' in stock_js)
check("the delivery keeps its own flow", re.search(r"editMaterial\(\{name, supplier_id: \$\(\"#rcSup\"\)\.value\}, \{receive: true, onSaved:",
                                                   (ui / "stock-nurse.js").read_text(encoding="utf-8")) is not None)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
