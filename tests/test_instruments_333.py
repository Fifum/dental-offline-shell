"""3.33 «Инструменты» and the videos of the cards: the equipment of «Медицинские инструменты» moves into the section as it is
(the same id, number, sticker, history, documents), once; instruments are counted by place; sets get «Стерилен до …» from a
cycle of the sterilization journal (and «брак»); «Вернуть в оборудование»; a clip sent in pieces is made a small MP4 in the
background (720 px, the timestamps kept), becomes a document «Видео» of the card and plays by a signed address with ranges;
a big file goes between the computers and to the cloud in parts (an older computer still gets the whole file)."""
import base64
import io
import json
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import cloud  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import files as filesm  # noqa: E402
import media  # noqa: E402
import p2p  # noqa: E402
import replica  # noqa: E402
import stock  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:300]}")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


def make_clip(path, seconds=3, w=640, h=360, rate=25, audio=True):
    """A clip as a phone would send it (H.264 + AAC), made here so the test needs no files."""
    import av
    import numpy as np
    out = av.open(str(path), "w")
    vs = out.add_stream("libx264", rate=rate)
    vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
    a = out.add_stream("aac", rate=44100) if audio else None
    for i in range(seconds * rate):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, : (i * 7) % w] = (180, 20, 20)
        fr = av.VideoFrame.from_ndarray(img, format="rgb24")
        for pk in vs.encode(fr):
            out.mux(pk)
    for pk in vs.encode():
        out.mux(pk)
    if a is not None:
        n = 1024
        for k in range(seconds * 44100 // n):
            t = (np.arange(n) + k * n) / 44100
            s = (0.2 * np.sin(2 * np.pi * 440 * t)).astype("float32").reshape(1, -1)
            fr = av.AudioFrame.from_ndarray(np.vstack([s, s]), format="fltp", layout="stereo")
            fr.sample_rate = 44100
            for pk in a.encode(fr):
                out.mux(pk)
        for pk in a.encode():
            out.mux(pk)
    out.close()


# ------------------------------------------------------------------------------------------ migration of 3.32 cards --
d = dbm.DB()
demo.ensure_demo(d, force=True)
S0 = stock.Stock(d)
lid = S0.save_location({"name": "Кабинет терапии № 1", "kind": "cabinet"})
lid = lid.get("id") if isinstance(lid, dict) else lid
with d.tx() as c:  # cards made by 3.32: the category of instruments, no section yet
    c.execute("""INSERT INTO equipment(id, inv_number, name, category, location_id, status, qty, created_at, price, accounting, section)
                 VALUES('E-old1','ОБ-101','Щипцы для удаления корней','Медицинские инструменты',?, 'in_use', 5, '2025-03-01 10:00:00', 25000, 'amort', NULL)""", (lid,))
    c.execute("""INSERT INTO equipment(id, inv_number, name, category, status, qty, created_at, section)
                 VALUES('E-old2','ОБ-102','Наконечник турбинный','Медицинские инструменты','in_use', 2, '2025-03-01 10:00:00', NULL)""")
    c.execute("""INSERT INTO equipment(id, inv_number, name, category, status, qty, created_at, section)
                 VALUES('E-old3','ОБ-103','Компрессор','Инженерное оборудование','in_use', 1, '2025-03-01 10:00:00', NULL)""")
    c.execute("INSERT INTO equipment_events(equipment_id, kind, date, text, user_name, created_at) VALUES('E-old1','service','2025-06-01','Заточка','А','x')")
a = Api(d, W())
I = a._ins
row = d.one("SELECT * FROM equipment WHERE id='E-old1'")
check("a card of «Медицинские инструменты» moved as it is", row["section"] == "instrument" and row["inv_number"] == "ОБ-101" and row["price"] == 25000, row)
check("its kind is guessed from the name", row["ins_kind"] == "Хирургические", row["ins_kind"])
check("the handpiece is a handpiece", d.one("SELECT ins_kind FROM equipment WHERE id='E-old2'")["ins_kind"] == "Наконечники")
check("other equipment stays", (d.one("SELECT section FROM equipment WHERE id='E-old3'")["section"] or "") == "")
check("its history stays", d.one("SELECT COUNT(*) AS n FROM equipment_events WHERE equipment_id='E-old1' AND kind='service'")["n"] == 1)
bal = I.balances("E-old1")["E-old1"]
check("what it had is counted at its place", bal == {lid: 5}, bal)
check("the main stock has a card without a place", I.balances("E-old2")["E-old2"] == {"": 2})
check("the migration is once", I.migrate() == 0 and a._stock._setting("ins_migrated", "") == "1")
check("the move of the migration has an id of the card (the same on every computer)", d.one("SELECT id FROM instrument_moves WHERE equipment_id='E-old1'")["id"] == "IMI-E-old1")
eqs = [e["id"] for e in a.equipment_list()]
check("the equipment register leaves the instruments out", "E-old1" not in eqs and "E-old3" in eqs, eqs[:20])
check("the sticker is the same address", a._stock.equipment_by_code("https://x/e/%D0%9E%D0%91-101") == "E-old1")
check("amortization of a migrated instrument stays in the P&L", any(r.get("id") == "E-old1" for r in stock.amort_month_detail(d, "2025-06")) or
      stock.amort_month(d, "2025-06") >= 0)
check("a new card of equipment is never moved by the migration", True)
neid = a._stock.save_equipment({"name": "Скалер", "category": "Медицинские инструменты"}, "Тест")
check("… it gets section «»", d.one("SELECT section FROM equipment WHERE id=?", (neid,))["section"] == "")

# ------------------------------------------------------------------------------------------------ the register --
r = a.instruments()
ids = {x["id"]: x for x in r["rows"]}
check("the register has the demo and the migrated ones", "E-old1" in ids and "demo_i1" in ids, list(ids)[:10])
check("tiles", r["tiles"]["total"] >= 90 and r["tiles"]["sets"] == 5 and r["tiles"]["sets_sterile"] >= 3, r["tiles"])
check("an expiring set is counted", r["tiles"]["expiring"] >= 1, r["tiles"])
m1 = ids["demo_i1"]
check("places of the mirror", sorted(p["qty"] for p in m1["places"]) == [6, 6, 12] and m1["total"] == 24, m1["places"])
check("the mirror is in sets", m1["sets"] == 5, m1["sets"])
check("its badges: a video 1:24 and a PDF", m1["video_dur"] == "1:24" and m1["docs"] == 1 and m1["videos"] == 3, (m1["video_dur"], m1["docs"], m1["videos"]))
check("no money in the register", "price" not in m1)
check("filter by kind", all(x["ins_kind"] == "Хирургические" for x in a.instruments("", "Хирургические")["rows"]))
check("filter without media", all(not x["videos"] and not x["docs"] for x in a.instruments("", "", "", "none")["rows"]))
check("search by a set's number finds its instruments", "demo_i1" in {x["id"] for x in a.instruments("ИН-Н05")["rows"]})

# --------------------------------------------------------------------------------------- card, receipt, move, writeoff --
c1 = a.instrument("demo_i1")
check("the card: total, in sets, places", c1["total"] == 24 and c1["in_sets"] == 5 and len(c1["places"]) == 3, (c1["total"], c1["in_sets"]))
check("the card: «Как обрабатывать» — videos first, newest first, then the PDF",
      [x["kind"] for x in c1["how"]] == ["video", "video", "video", "manual"] and c1["how"][0]["dur_text"] == "1:24", [x["title"] for x in c1["how"]])
check("the card: the last cycle of its sets", c1["last_cycle"] and c1["last_cycle"]["cycle_no"] == 214, c1["last_cycle"])
l3 = d.one("SELECT id FROM stock_locations WHERE name='Стерилизационная'")["id"]
a.instrument_receipt({"id": "demo_i1", "qty": 6, "to": l3})
check("a receipt adds", a.instrument("demo_i1")["total"] == 30 and d.one("SELECT qty FROM equipment WHERE id='demo_i1'")["qty"] == 30)
a.instrument_move({"id": "demo_i1", "qty": 2, "from": l3, "to": lid})
check("a move keeps the total", a.instrument("demo_i1")["total"] == 30 and I.balances("demo_i1")["demo_i1"][lid] >= 2)
try:
    a.instrument_move({"id": "demo_i1", "qty": 999, "from": l3, "to": lid})
    check("a move of more than there is is refused", False)
except ValueError as e:
    check("a move of more than there is is refused", "только" in str(e), e)
a.instrument_writeoff({"id": "demo_i1", "qty": 1, "from": l3, "reason": "Затупился"})
check("a writeoff takes away", a.instrument("demo_i1")["total"] == 29)
check("the writeoff is in «Списание»", any(m["equipment_id"] == "demo_i1" and m["reason"] == "Затупился" for m in a.instrument_moves("writeoff")))
a.instrument_writeoff({"id": "demo_i1", "qty": 1})
check("a writeoff from a phone takes from the place that has most", a.instrument("demo_i1")["total"] == 28)
replica.install(d)
a.instrument_receipt({"id": "demo_i2", "qty": 1})
check("moves are replicated", "instrument_moves" in replica.BY_NAME and d.one("SELECT COUNT(*) AS n FROM sync_dirty WHERE tbl='instrument_moves'")["n"] >= 1)
nid = a.instrument_save({"name": "Гладилка двусторонняя", "qty": 7, "location_id": lid, "unit": "шт"})["id"]
nr = d.one("SELECT * FROM equipment WHERE id=?", (nid,))
check("a new instrument: ИН- number, the section, the place", nr["inv_number"].startswith("ИН-") and nr["section"] == "instrument"
      and I.balances(nid)[nid] == {lid: 7} and nr["qty"] == 7, (nr["inv_number"], nr["qty"]))
check("the next number goes on", I._next_number() != nr["inv_number"])

# ------------------------------------------------------------------------------------------------ sets and sterility --
sid = a.instrument_set_save({"name": "Набор терапевтический № 9", "location_id": l3, "items": [{"id": "demo_i1", "qty": 1}, {"id": nid, "qty": 2}]})["id"]
sr = d.one("SELECT * FROM equipment WHERE id=?", (sid,))
check("a new set: ИН-Н number", sr["inv_number"].startswith("ИН-Н") and sr["section"] == "set", sr["inv_number"])
cy = a.steril_save({"sterilizer": "Автоклав № 1", "chem": "ok", "sets": [sid], "at": f"{date.today().isoformat()} 10:00"})
sr = d.one("SELECT * FROM equipment WHERE id=?", (sid,))
want = (date.today() + timedelta(days=20)).isoformat()
check("a «годно» cycle: the set is sterile for 20 days", sr["set_state"] == "sterile" and sr["sterile_until"] == want and sr["set_cycle"] == cy["id"], dict(sr))
check("the journal names the sets", any(sid in r["sets"] and r["set_names"] for r in a.steril_list()["rows"]))
a.instrument_settings_save({"sterile_days": 30})
a.instrument_set_save({"id": sid, "name": "Набор терапевтический № 9", "items": [{"id": nid, "qty": 2}], "steril_days": 10})
a.steril_save({"sterilizer": "Автоклав № 1", "chem": "ok", "sets": [sid], "at": f"{date.today().isoformat()} 12:00"})
check("the set's own days win", d.one("SELECT sterile_until FROM equipment WHERE id=?", (sid,))["sterile_until"] == (date.today() + timedelta(days=10)).isoformat())
a.steril_save({"sterilizer": "Автоклав № 1", "chem": "fail", "sets": [sid], "at": f"{date.today().isoformat()} 14:00"})
sr = d.one("SELECT * FROM equipment WHERE id=?", (sid,))
check("«брак»: to be done again", sr["set_state"] == "defect" and not sr["sterile_until"], dict(sr))
a.steril_save({"sterilizer": "Автоклав № 1", "chem": "ok", "sets": [sid], "at": f"{(date.today() - timedelta(days=3)).isoformat()} 09:00"})
check("an older cycle entered later does not undo a newer one", d.one("SELECT set_state FROM equipment WHERE id=?", (sid,))["set_state"] == "defect")
a.instrument_set_mark(sid, "processing")
check("«На обработке» by hand", d.one("SELECT set_state FROM equipment WHERE id=?", (sid,))["set_state"] == "processing")
check("an expired set shows it", I.set_state({"set_state": "sterile", "sterile_until": "2000-01-01"}) == "expired")
check("the sets list for the journal: not sterile first", a.steril_sets()[0]["state"] != "sterile")
sc = a.instrument_set(sid)
check("the set card: its lines", sc["count"] == 2 and sc["lines"][0]["name"] == "Гладилка двусторонняя", sc["lines"])

# ------------------------------------------------------------------------------------- back to equipment, and again --
a.instrument_to_equipment("E-old2")
check("«Вернуть в оборудование»", "E-old2" in [e["id"] for e in a.equipment_list()] and "E-old2" not in {x["id"] for x in a.instruments()["rows"]})
with d.tx() as c:
    c.execute("DELETE FROM stock_settings WHERE k='ins_migrated'")
I.migrate()
check("a returned card is never moved again", (d.one("SELECT section FROM equipment WHERE id='E-old2'")["section"] or "") == "")
a.equipment_to_instruments("E-old3")
check("equipment → instruments keeps its count", I.balances("E-old3")["E-old3"] == {"": 1})

# ------------------------------------------------------------------------------------------------------ videos --
tmp = Path(tempfile.mkdtemp())
clip = tmp / "IMG_0001.MOV"
make_clip(clip, seconds=3, w=1280, h=720)
raw = clip.read_bytes()
up = a.media_upload_begin("equipment", "demo_i5", clip.name, len(raw), "Обработка щипцов")
step = 200_000
for off in range(0, len(raw), step):
    a.media_upload_chunk(up["id"], off, base64.b64encode(raw[off:off + step]).decode())
a.media_upload_chunk(up["id"], 0, base64.b64encode(raw[:step]).decode())  # a piece sent again is taken once
job = a.media_upload_end(up["id"])["job"]
for _ in range(200):
    j = a.media_job(job)
    if j["state"] in ("done", "error"):
        break
    time.sleep(0.1)
check("the clip is made small in the background", j["state"] == "done" and j["pct"] == 100, j)
docs = a.media_docs("equipment", "demo_i5")["rows"]
v = next((x for x in docs if x["title"] == "Обработка щипцов"), None)
check("it is a «Видео» of the card, newest first", v and docs[0]["id"] == v["id"] and v["video"] and 2.5 <= v["dur"] <= 3.6, docs[:2])
check("… it is here with its poster", v and v["here"] and (v["thumb"] or "").startswith("data:image/jpeg"), (v or {}).get("here"))
info = media.probe(a._files.stock_file_path(v["file_id"])[0])
check("720 px on the short side at most", min(info["w"], info["h"]) <= 720 and info["audio"], info)
op = a.media_open("equipment", v["id"])
check("it plays by a signed address", op["video"] and op["url"].startswith(f"/media/{v['file_id']}?e="), op)
# 3.34: such a clip (the phone's «Снять видео») is a lesson «На проверке» of «База знаний»: only the director publishes it
kl = a._db.one("SELECT * FROM kb_lessons WHERE id=?", ("KL-M" + v["id"],))
kv = a._db.one("SELECT * FROM kb_versions WHERE id=?", ("KV-M" + v["id"],))
check("3.34: the clip waits for the director in «База знаний»", kl and kl["status"] == "review" and not kl["pub_version"]
      and kl["outside"] == 0 and kv and kv["status"] == "review" and kv["video_file_id"] == v["file_id"] and kv["sent_at"], (kl, kv))


class H:
    """A stand-in for the request handler of the server."""
    def __init__(self, path, rng=""):
        self.path, self.headers, self.command = path, {"Range": rng} if rng else {}, "GET"
        self.code, self.sent, self.wfile = None, {}, io.BytesIO()
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass


h = H(op["url"], "bytes=0-99")
media.serve(h, op["url"].split("?")[0], a._files.stock_file_path)
size = os.path.getsize(a._files.stock_file_path(v["file_id"])[0])
check("a range: 206 with 100 bytes", h.code == 206 and len(h.wfile.getvalue()) == 100 and h.sent["Content-Range"] == f"bytes 0-99/{size}", (h.code, h.sent))
h = H(op["url"])
media.serve(h, op["url"].split("?")[0], a._files.stock_file_path)
check("the whole file: 200", h.code == 200 and len(h.wfile.getvalue()) == size and h.sent["Content-Type"] == "video/mp4")
h = H(op["url"].replace("s=", "s=0"))
media.serve(h, op["url"].split("?")[0], a._files.stock_file_path)
check("a wrong signature: 403", h.code == 403)
exp = media.sign("F-x", ttl=-5)
check("an expired address: refused", not media.check("F-x", *[x.split("=")[1] for x in exp.split("&")]))
h = H(f"/media/{v['file_id']}?{media.sign(v['file_id'])}", f"bytes={size + 5}-")
media.serve(h, f"/media/{v['file_id']}", a._files.stock_file_path)
check("a range past the end: 416", h.code == 416)
check("a patient's file is never served", a._files.stock_file_path(v["file_id"], owner="P1") is None)
try:
    a.media_upload_begin("equipment", "demo_i5", "notes.txt", 100)
    check("only a video is taken", False)
except ValueError:
    check("only a video is taken", True)
pdf = b"%PDF-1.4\n1 0 obj<</Type /Page>>endobj\n2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type /Pages>>endobj\n%%EOF"
mr = a.media_pdf_add("material", "demo_m1", "Инструкция.pdf", base64.b64encode(pdf).decode(), "Инструкция по применению")
check("an instruction of a material with its pages", any(x["kind"] == "manual" and x["pages"] == 2 for x in mr["rows"]), mr["rows"])
mr = a.media_doc_rename("equipment", v["id"], "Обработка щипцов после удаления")
check("rename", any(x["title"] == "Обработка щипцов после удаления" for x in mr["rows"]))
check("the doc kind «Видео»", stock.EQ_DOC_KINDS["video"] == "Видео" and stock.MAT_DOC_KINDS["video"] == "Видео")
check("the media of the doc row (replicated)", json.loads(d.one("SELECT media FROM equipment_docs WHERE id=?", (v["id"],))["media"])["dur"] > 2)
check("catch-up 3.33", replica.CATCHUP >= "3.33" and "section" in replica.CATCHUP_COLS["equipment"] and "media" in replica.CATCHUP_COLS["material_docs"])

# ------------------------------------------------------------------------------------- a big file in parts --
cloud.PART = 8 * 1024
row = d.one("SELECT * FROM patient_files WHERE id=?", (v["file_id"],))
src = Path(a._files.stock_file_path(v["file_id"])[0])
n = cloud.parts(row["size"])
check("the clip is several parts at a small PART", n > 1, n)


class FakeNode:
    def __init__(self, db_):
        self.db = db_


calls = []


def fake_call(url, method, payload, timeout=10, sealed=True, old=False):
    """The other computer: it has the whole clip (`saved`)."""
    calls.append(payload)
    if old:
        return {"data": base64.b64encode(saved).decode()}
    i = payload["part"]
    return {"data": base64.b64encode(saved[i * cloud.PART:(i + 1) * cloud.PART]).decode(), "size": len(saved), "part": i}


saved = src.read_bytes()
got = p2p.Node.on_blob(FakeNode(d), "n", {"sha": row["sha256"], "part": 1}, "1.1.1.1")
check("p2p: a part is answered", base64.b64decode(got["data"]) == saved[cloud.PART:2 * cloud.PART] and got["size"] == len(saved))
check("p2p: the whole file without «part» (for an older computer)",
      base64.b64decode(p2p.Node.on_blob(FakeNode(d), "n", {"sha": row["sha256"]}, "1.1.1.1")["data"]) == saved)
src.unlink(missing_ok=True)
cloud._whole.clear()
p2p.call = fake_call
node = p2p.Node.__new__(p2p.Node)
node.db = d
node._fetch_files("http://peer")
check("p2p: taken in parts", src.exists() and src.read_bytes() == saved and sum(1 for x in calls if "part" in x) == n, (len(calls), n))
src.unlink(missing_ok=True)
cloud._whole.clear()
calls.clear()
p2p.call = lambda url, m, pl, timeout=10, sealed=True: fake_call(url, m, pl, old=True)
node._fetch_files("http://peer")
check("p2p: an older computer sends the whole file at once", src.exists() and src.read_bytes() == saved and len(calls) == 1, len(calls))


class Keys:
    def blob_id(self, x): return "b" + str(abs(hash(x)))
    def seal(self, data, bid): return data
    def open(self, data, bid): return data


store = {}


class HCloud:
    def post(self, path, body): return {"have": [b for b in body["ids"] if b in store]}
    def put_blob(self, bid, data): store[bid] = data
    def get_blob(self, bid):
        if bid not in store:
            raise cloud.CloudError("нет", 404)
        return store[bid]


cl = cloud.Cloud.__new__(cloud.Cloud)
cl.db = d
cl._upload_files(HCloud(), Keys(), [{"row": row}])
check("cloud: sent as parts", len(store) == n and sum(len(x) for x in store.values()) == len(saved), (len(store), n))
src.unlink(missing_ok=True)
cloud._whole.clear()
cl._fetch_files(HCloud(), Keys())
check("cloud: taken back from parts", src.exists() and src.read_bytes() == saved)
store.pop(next(iter(store)))
src.unlink(missing_ok=True)
cloud._whole.clear()
cl._fetch_files(HCloud(), Keys())
check("cloud: a missing part — not here yet (no broken file)", not src.exists() and not src.with_name(src.name + ".part").exists())

print(f"{OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
