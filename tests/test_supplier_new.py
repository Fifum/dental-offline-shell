"""3.21.5 «+ Новый поставщик»: a supplier the list does not have yet is added right from «Принять поставку», «Приход по
накладной» and the card of a material — with the usual supplier form (editSupplier), only for those with «Справочник,
приход, списание»; the list reloads, the new supplier is chosen, nothing typed in the delivery is lost."""
import os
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
replica.install(d)

# ------------------------------------------------------- the server: the id comes back, the list has it
before = {x["id"] for x in a.suppliers()}
sid = a.save_supplier({"name": "  ООО «Новый Дент»  ", "phone": "+7 900 000-00-00", "inn": "7700000000", "comment": "пришли с первой поставкой"})
check("save_supplier gives the id of the new supplier (the list chooses it)", isinstance(sid, str) and sid and sid not in before, sid)
row = next((x for x in a.suppliers() if x["id"] == sid), None)
check("the new supplier is in the list at once, its name trimmed", row is not None and row["name"] == "ООО «Новый Дент»", row)
check("…with its phone, ИНН and comment", row and (row["phone"], row["inn"], row["comment"]) == ("+7 900 000-00-00", "7700000000", "пришли с первой поставкой"), row)
try:
    a.save_supplier({"name": "   "})
    check("a supplier without a name is refused", False)
except ValueError as e:
    check("a supplier without a name is refused (the form shows why)", "поставщик" in str(e).lower(), e)
mid = d.one("SELECT id FROM materials WHERE active=1 LIMIT 1")["id"]
doc = a.stock_receive({"supplier_id": sid, "number": "НД-1", "lines": [{"material_id": mid, "qty": 2, "price": 10}]})
got = d.one("SELECT supplier_id FROM stock_docs WHERE id=?", (doc,))
check("the delivery is taken from the new supplier", got and got["supplier_id"] == sid, got)
check("the new supplier goes to the other computers", d.one("SELECT 1 AS x FROM sync_dirty WHERE tbl='suppliers'") is not None)

# ------------------------------------------------------- rights
check("a new supplier: «Справочник, приход, списание» (stock_edit)", auth.METHOD_PERMS.get("save_supplier") == "stock_edit", auth.METHOD_PERMS.get("save_supplier"))
check("the list itself is read by a nurse too", "stock_ops" in auth.METHOD_PERMS.get("suppliers", ()), auth.METHOD_PERMS.get("suppliers"))

# ------------------------------------------------------- the screens
ui = ROOT / "app" / "ui"
nurse = (ui / "stock-nurse.js").read_text(encoding="utf-8")
stock_js = (ui / "stock.js").read_text(encoding="utf-8")
css = (ui / "styles-stock.css").read_text(encoding="utf-8")
html = (ui / "index.html").read_text(encoding="utf-8")


def body(src, start):
    i = src.index(start)
    j = src.index(") {", i) + 2  # the body, not the braces of the parameters
    depth = 0
    for k in range(j, len(src)):
        depth += {"{": 1, "}": -1}.get(src[k], 0)
        if depth == 0:
            return src[i:k + 1]
    return src[i:]


opt = body(stock_js, "function supNewOpt")
check("the item «+ Новый поставщик» at the end of the list, after a line", '<hr><option value="${SUP_NEW}">+ Новый поставщик</option>' in opt)
check("…only with stock_edit: a nurse has no such item", 'can("stock_edit") ?' in opt)
bind = body(stock_js, "function supNewBind")
check("binding it: only with stock_edit, once", '!can("stock_edit") || sel._supNew' in bind)
check("picking it opens the usual supplier form with onSaved", "editSupplier({}, {onSaved: async (id, f) =>" in bind)
check("until the form is saved the list keeps the supplier it had", "sel.value = was;" in bind and '["focus", "pointerdown", "keydown"]' in bind)
check("picking the item is not a change of the form under it", "e.stopImmediatePropagation();" in bind)
check("after saving: the list reloads, the new supplier is chosen", "await api.suppliers()" in bind and "supFill(sel, list);" in bind and "sel.value = id;" in bind)
check("…even when the list could not be read again", "if (!list.some(x => x.id === id)) list.push({id, name: f.name.trim()});" in bind)
check("…the form under it hears the change", 'sel.dispatchEvent(new Event("change", {bubbles: true}));' in bind)
check("…the other lists on the screen get it too, without changing their choice",
      'document.dispatchEvent(new CustomEvent("dd-suppliers", {detail: {sel, list}}));' in bind and "e.detail.sel !== sel) supFill(sel, e.detail.list)" in bind)
fill = body(stock_js, "function supFill")
check("refilling keeps the first option and the choice", "sel.options[0].outerHTML" in fill and "sel.value = v;" in fill and "supNewOpt()" in fill)

es = body(stock_js, "function editSupplier")
check("editSupplier(s, {onSaved})", "function editSupplier(s, {onSaved} = {})" in stock_js)
check("…goes back to the list it was opened from; from the tab «Поставщики» as before",
      "if (onSaved) onSaved(id, f); else stockSuppliers();" in es)
check("…over an open dialog it is a layer above it (the dialog keeps what was typed)",
      "over ? modalOver(html) : {box: modal(html), close: closeModal}" in es and '!wrap.classList.contains("leaving")' in es)
check("…the fields of the form are read in it, not in the dialog under it", '$("#sN", box).value' in es and '$("#sErr", box)' in es)
check("…one click saves once", "busy(e.currentTarget" in es)
check("…the fields: Название*, Телефон, ИНН, Комментарий", all(x in es for x in ("Название*<input", "Телефон<input", "ИНН<input", "Комментарий<input")))
check("…it says the supplier will be chosen", "После сохранения поставщик сразу будет выбран" in es)
mo = body(stock_js, "function modalOver")
check("the layer: the look of a dialog", '"modal-wrap modal-over"' in mo and '<div class="modal" role="dialog" aria-modal="true">' in mo)
check("…Esc closes it, not the dialog under it", 'e.key === "Escape"' in mo and "e.stopPropagation(); leave();" in mo and 'document.addEventListener("keydown", key, true)' in mo)
check("…a question above it answers its own keys", 'if (document.querySelector(".ask-wrap")) return;' in mo)
check("…a click beside it asks first when something was typed", "Закрыть без сохранения?" in mo and "if (e.target === wrap) leave();" in mo)
check("…× and «Отмена» close it; the focus goes back to the list", '$$("[data-close]", box).forEach(b => b.onclick = close);' in mo and "prev.focus()" in mo)
check("…the focus stays in it", 'e.key === "Tab"' in mo)
check("styles: the layer above the dialog, under the questions (70) and the toasts (60)", ".modal-wrap.modal-over{z-index:55}" in css)
check("the dialog under it is #modal (z-index 40)", '<div class="modal-wrap" id="modal" hidden>' in html)

rc = body(nurse, "async function openReceiveScreen")
check("«Принять поставку»: the item in «Поставщик»", '<select class="input" id="rcSup"><option value="">—</option>${sups.map(' in rc
      and '.join("")}${supNewOpt()}</select>' in rc)
check("…bound on the screen (the screen is not a dialog: the form opens over it)", 'supNewBind($("#rcSup"));' in rc)
check("…the delivery keeps its lines, number and date: nothing redraws the screen", "snScreen(" in rc and rc.count("snScreen(") == 1)
check("«Завести карточку» takes the supplier chosen there", 'editMaterial({name, supplier_id: $("#rcSup").value}' in rc)
sd = body(stock_js, "async function openStockDoc")
check("«Приход по накладной»: the item in «Поставщик»", 'id="dSup"' in sd and '${supNewOpt()}</select></label>' in sd and 'supNewBind($("#dSup", box));' in sd)
em = body(stock_js, "function editMaterial")
check("the card of a material: «Основной поставщик» has it too", "+ supNewOpt()); supNewBind(ms);" in em)
check("«Оприходовать» never sends the item itself", "SUP_NEW" not in rc and 'supplier_id: $("#rcSup").value' in rc)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
