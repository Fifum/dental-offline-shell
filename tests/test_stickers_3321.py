"""3.32.1 the stickers: a material prints the same sticker 40 × 30 mm as a piece of equipment (the QR, the number, the clinic,
the name), not a bare QR; «Печать наклеек» prints the stickers of the whole list on the screen, one per label, in its order;
the QR leads to the clinic's phone app address, and a build with its own address moves the clinic there at start, with or
without the cloud (a clinic that never had an address keeps the text QR)."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import config  # noqa: E402
import crm  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import replica  # noqa: E402
import stock  # noqa: E402
import stock_cloud  # noqa: E402
from main import Api  # noqa: E402


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


class Mem:
    def __init__(self): self.d = {"url": "", "token": "", "device": "", "tenant": "", "name": "", "last_tenant": ""}
    def load(self): return dict(self.d)
    def save(self, x): self.d.update(x)


FAIL, OK = [], [0]
OLD, OWN = config.DEFAULT_PHONE_URL, "https://clinic-own.vercel.app"


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:300]}")


d = dbm.DB(); demo.ensure_demo(d, force=True)
a = Api(d, W())
S = a._stock


def set_url(u):
    with d.tx() as c:
        c.execute("DELETE FROM stock_settings WHERE k='phone_url'")
        if u:
            c.execute("INSERT INTO stock_settings(k, v, updated_at) VALUES('phone_url', ?, '2026-12-01 10:00:00')", (u,))


eq = [r["id"] for r in d.q("SELECT id FROM equipment ORDER BY inv_number LIMIT 4")]
mats = [r["id"] for r in d.q("SELECT id FROM materials ORDER BY name LIMIT 4")]
check("the demo has equipment and materials", len(eq) >= 3 and len(mats) >= 3, (len(eq), len(mats)))

# ------------------------------------------------------------------------------ the stickers of a list --
set_url(OWN)
want = list(reversed(eq))
st = a.equipment_stickers(want + ["no-such-id"])
check("equipment: one sticker per item, in the order of the screen, an unknown id is skipped",
      [s["id"] for s in st] == want, [s["id"] for s in st])
e0 = S.equipment(want[0], money=False)
check("equipment: the number, the name and a PNG QR", st[0]["number"] == e0["inv_number"] and st[0]["name"] == e0["name"]
      and st[0]["png"].startswith("data:image/png;base64,") and "clinic" in st[0], st[0].keys())
check("equipment: the QR leads to the clinic's address", st[0]["link"] and st[0]["png"] == crm.qr_data_uri(S.qr_text(e0)),
      S.qr_text(e0))
check("equipment: the address is the stored one", S.qr_text(e0).startswith(OWN + "/e/"), S.qr_text(e0))
check("equipment: the same QR as the card's own label", st[0]["png"] == a.equipment_qr(want[0])["png"])

ms = a.material_stickers(mats + ["nope"])
check("materials: one sticker per item, in order", [s["id"] for s in ms] == mats, [s["id"] for s in ms])
m0 = d.one("SELECT * FROM materials WHERE id=?", (mats[0],))
check("materials: the number (or the code), the name, the QR with the link",
      ms[0]["number"] == (m0["number"] or m0["code"] or "") and ms[0]["name"] == m0["name"] and ms[0]["link"]
      and ms[0]["png"] == crm.qr_data_uri(S.material_qr_text(m0)) and S.material_qr_text(m0).startswith(OWN + "/m/"),
      S.material_qr_text(m0))
check("materials: the same QR as the card's label", ms[0]["png"] == a.material_qr(mats[0])["png"])
check("an empty list prints nothing", a.equipment_stickers([]) == [] and a.material_stickers(None) == [])
check("at most 1000 stickers at once", len(a.equipment_stickers(eq * 400)) == 1000)

set_url("")
st = a.equipment_stickers(eq[:1])
check("no address: the QR holds the text of the item, the number first",
      not st[0]["link"] and S.qr_text(S.equipment(eq[0], money=False)).startswith("Инв. № "))

# ------------------------------------------------------------------------------------------- the rights --
P = auth.METHOD_PERMS
check("the rights of the list = the rights of one sticker", P["equipment_stickers"] == P["equipment_qr"]
      and P["material_stickers"] == P["material_qr"], (P.get("equipment_stickers"), P.get("material_stickers")))

# ------------------------------------------------ the build's own address at start, without the cloud --
def laptop(stored=None):
    x = dbm.DB(Path(tempfile.mkdtemp()) / "a.db")
    stock.Stock(x)
    replica.install(x)
    if stored is not None:
        with x.tx() as c:
            c.execute("INSERT INTO stock_settings(k, v, updated_at) VALUES('phone_url', ?, '2026-11-01 10:00:00')", (stored,))
    return x


def stored(x):
    r = x.one("SELECT v FROM stock_settings WHERE k='phone_url'")
    return r and r["v"]


keep = stock_cloud.PHONE_URL
try:
    stock_cloud.PHONE_URL = OWN
    x = laptop(OLD); stock_cloud.StockCloud(x, store=Mem(), node="na")
    check("start: the neutral address stored moves to the build's own (no cloud needed)", stored(x) == OWN, stored(x))
    x = laptop(); stock_cloud.StockCloud(x, store=Mem(), node="na")
    check("start: a clinic without an address gets none (its stickers keep the text)", stored(x) is None, stored(x))
    x = laptop("https://chosen.example.org"); stock_cloud.StockCloud(x, store=Mem(), node="na")
    check("start: an address the clinic chose stays", stored(x) == "https://chosen.example.org", stored(x))
    stock_cloud.PHONE_URL = OLD
    x = laptop(OLD); stock_cloud.StockCloud(x, store=Mem(), node="na")
    check("start: the neutral build changes nothing", stored(x) == OLD, stored(x))
finally:
    stock_cloud.PHONE_URL = keep

# ------------------------------------------------------------------------------------------- the screens --
UI = ROOT / "app" / "ui"
js = {n: (UI / n).read_text(encoding="utf-8") for n in ("stock.js", "stock-eqsection.js", "stock-eqcard.js", "stock-matcard.js")}
css = (UI / "styles-eqcard.css").read_text(encoding="utf-8")
check("one sticker for both: the material card prints printStickers, not a bare QR",
      "printStickers([" in js["stock-matcard.js"] and "mt-sticker" not in js["stock-matcard.js"] and ".mt-sticker" not in css)
check("the equipment card prints the same sticker", "printStickers([" in js["stock-eqcard.js"] and "function stickerHtml" in js["stock-eqcard.js"])
check("«Печать наклеек» on the materials list and on the equipment register",
      'id="stLabels"' in js["stock.js"] and "printListStickers(\"material\"" in js["stock.js"]
      and 'id="eqStickers"' in js["stock-eqsection.js"] and "printListStickers(\"equipment\"" in js["stock-eqsection.js"])
check("many stickers are asked about first, then printed in one go",
      "await ask(`Напечатать ${ids.length}" in js["stock.js"] and "api.equipment_stickers(ids)" in js["stock.js"]
      and "api.material_stickers(ids)" in js["stock.js"])
check("one sticker per label page", ".eq-sticker+.eq-sticker{break-before:page}" in css.replace(" ", ""))
fit = js["stock-eqcard.js"][js["stock-eqcard.js"].index("async function eqStickerFit("):]
check("the number stays on one line, smaller if it must (a material's «МТ-0006» broke as «МТ-000» / «6»)",
      'num.style.whiteSpace = "nowrap"; shrink(num, num, 6.5)' in fit
      and fit.index('num.style.whiteSpace = "nowrap"') < fit.index("const out = box.innerHTML"))
check("the list's question is answered in its own dialog by the visual QA (ask is a const: window.ask never reaches it)",
      "window.ask" not in (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
      and "const ask = " in (UI / "app.js").read_text(encoding="utf-8"))

print(f"stickers 3.32.1: {OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
