"""3.24.7 the phone app at a build's own address: brand.json «phone_url» is where the QR codes, the stickers and the links of the
stock lead. A clinic that already has the neutral address stored moves to the build's own once (the setting is replicated,
so its other computers follow), an address the clinic chose itself is never touched, and the neutral build keeps the
project's own address. The phone app opened from the internet links to its own address, not to a fixed one."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import config  # noqa: E402
import db as dbm  # noqa: E402
import replica  # noqa: E402
import server  # noqa: E402
import stock  # noqa: E402
import stock_cloud  # noqa: E402

FAIL, OK = [], [0]
OLD = "https://dental-desk-stock.vercel.app"
OWN = "https://clinic-own.vercel.app"


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:300]}")


class Mem:
    def __init__(self): self.d = {"url": "", "token": "", "device": "", "tenant": "", "name": "", "last_tenant": ""}
    def load(self): return dict(self.d)
    def save(self, x): self.d.update(x)


def laptop(stored=None):
    d = dbm.DB(Path(tempfile.mkdtemp()) / "a.db")
    stock.Stock(d)
    replica.install(d)
    if stored is not None:
        with d.tx() as c:
            c.execute("INSERT INTO stock_settings(k, v, updated_at) VALUES('phone_url', ?, '2026-11-01 10:00:00')", (stored,))
        clear(d)
    return d, stock_cloud.StockCloud(d, store=Mem(), node="na")


def clear(d):
    with d.tx() as c:
        c.execute("DELETE FROM sync_dirty")


def stored(d):
    r = d.one("SELECT v FROM stock_settings WHERE k='phone_url'")
    return r and r["v"]


def dirty(d):
    return bool(d.one("SELECT 1 AS x FROM sync_dirty WHERE tbl='stock_settings'"))


# ---------------------------------------------------------------------------------------- the neutral build --
check("the neutral build: the project's own address", config.PHONE_URL == OLD == config.DEFAULT_PHONE_URL
      and stock_cloud.PHONE_URL == OLD and server.CLOUD_APP == OLD, config.PHONE_URL)
d, sc = laptop()
sc._ensure_phone_url()
check("neutral: a clinic without the setting gets the project's address", stored(d) == OLD, stored(d))
d, sc = laptop(OLD)
sc._ensure_phone_url()
check("neutral: the stored address stays as it is, nothing to sync", stored(d) == OLD and not dirty(d), stored(d))

# ------------------------------------------------------------------------- a build with its own address --
check("brand.json «phone_url»: the build's own address (no trailing slash), only https",
      config.phone_url_of({"phone_url": OWN + "/"}) == OWN and config.phone_url_of({}) == OLD
      and config.phone_url_of({"phone_url": "http://plain.example.org"}) == OLD
      and config.phone_url_of({"phone_url": "https://x.org/path"}) == OLD)
stock_cloud.PHONE_URL = server.CLOUD_APP = OWN   # what config.PHONE_URL gives such a build
cfg = server.phone_config(False).decode("utf-8")
check("the phone app on the clinic's Wi-Fi links to the build's address", f"window.DD_CLOUD_APP = {json.dumps(OWN)};" in cfg, cfg)

d, sc = laptop(OLD)
sc._ensure_phone_url()
check("a clinic on the neutral address moves to the build's own once", stored(d) == OWN, stored(d))
check("… and the change goes to the clinic's other computers and the cloud", dirty(d))
check("the QR for a phone leads there", sc.phone_url() == OWN)
s = stock.Stock(d)
check("a sticker of equipment and a label of a material printed now lead there",
      s.qr_text({"inv_number": "ОС-0001", "name": "x"}) == OWN + "/e/%D0%9E%D0%A1-0001"
      and s.material_qr_text({"number": "МТ-0147", "name": "x"}).startswith(OWN + "/m/"), s.qr_text({"inv_number": "ОС-0001", "name": "x"}))
clear(d)
sc._ensure_phone_url()
check("only once: nothing to change the second time", stored(d) == OWN and not dirty(d))

d, sc = laptop(OLD + "/")
sc._ensure_phone_url()
check("the neutral address with a slash moves too", stored(d) == OWN, stored(d))
d, sc = laptop("https://other.example.org")
sc._ensure_phone_url()
check("an address the clinic chose itself is never touched", stored(d) == "https://other.example.org" and not dirty(d), stored(d))
d, sc = laptop()
sc._ensure_phone_url()
check("a new clinic gets the build's address at once", stored(d) == OWN, stored(d))
stock_cloud.PHONE_URL = server.CLOUD_APP = config.PHONE_URL

# ------------------------------------------------------------------------------------------- the phone app --
app = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
check("the phone app from the internet links to the address it was opened at",
      'CLOUD_APP = window.DD_CLOUD_APP || (LOCAL ? "https://dental-desk-stock.vercel.app" : location.origin);' in app)
fn = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")
sch = (ROOT / "cloud" / "stock" / "schema.sql").read_text(encoding="utf-8")
check("the cloud allows the addresses of dd.origins, the table is in the schema",
      "extraOrigins.has(o)" in fn and "await loadOrigins();" in fn and "create table if not exists dd.origins(" in sch)

print(f"{OK[0]} checks passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
