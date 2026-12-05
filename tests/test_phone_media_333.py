"""3.33 the phone: «Инструменты» and «Как обрабатывать» on the clinic's Wi-Fi (app/phone_lan.py) and in the app (phone/app.js).
/p/pull gives instrument_moves to whoever sees the equipment (a scan shows «4 шт» and the place); /p/media gives a video or an
instruction of a card by a short-lived signed address of this computer (/s/media/…, with ranges) or says calmly why not; a phone
uploads a clip in pieces (/p/media_begin → media_chunk … → media_end → media_job: made small here) or a PDF (/p/media_pdf), only
its own upload; the ops «Сломан или затупился» (instrument_writeoff, «Оборудование»), «Отправить на стерилизацию» (set_mark) and
«Не хватает инструмента» (set_missing) — «Оборудование» or «Журнал стерилизации»; a repeat is done once. Then the app: the rows of
«Что сделать?» (variant «Б»), the player, the upload, the styles and a service worker that never keeps a clip."""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["DD_STOCK_CLOUD_DEMO"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import media  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


def make_clip(path, seconds=2, w=320, h=240, rate=15):
    """A short clip as a phone would send it (H.264), made here so the test needs no files."""
    import av
    import numpy as np
    out = av.open(str(path), "w")
    vs = out.add_stream("libx264", rate=rate)
    vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
    for i in range(seconds * rate):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, : (i * 11) % w] = (200, 30, 30)
        for pk in vs.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
            out.mux(pk)
    for pk in vs.encode():
        out.mux(pk)
    out.close()


# ======================================================================== one computer, its staff, instruments
d = dbm.DB(Path(tempfile.mkdtemp()) / "L.db")
a = Api(d, W())
A = auth.Auth(d)
replica.install(d)
PIN = "582614"
PEOPLE = (("boss", "Кравцова Ольга Петровна", "director"), ("keep", "Иванов Иван", "storekeeper"), ("ira", "Смирнова Ирина", "nurse"),
          ("anna", "Белова Анна", "stock_manager"), ("nobody", "Гость Без Прав", ""))
with d.tx() as c:
    for lg, nm, role in PEOPLE:
        c.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,'active','2025-01-01')", (lg, nm, role, role))
    c.execute("INSERT OR REPLACE INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
              "VALUES('LOC-1', 'Кабинет хирургии', 'cabinet', '', '', 1, 1, '', datetime('now'), datetime('now'))")
    c.execute("INSERT INTO materials(id, name, unit, price, active) VALUES('M1', 'Перчатки нитриловые M', 'уп.', 420, 1)")
ins = a.instrument_save({"name": "Щипцы для удаления моляров верхней челюсти", "qty": 4, "location_id": "LOC-1", "unit": "шт"})["id"]
mir = a.instrument_save({"name": "Зеркало стоматологическое", "qty": 3, "unit": "шт"})["id"]
sid = a.instrument_set_save({"name": "Набор терапевтический № 3", "location_id": "LOC-1", "items": [{"id": mir, "qty": 2}, {"id": ins, "qty": 1}]})["id"]
pl = phone_lan.PhoneLan(a, d, A)
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
phone_lan.store_devices(d, [{"id": f"dev-{lg}", "name": "Телефон", "login": lg, "pin_hash": auth.hash_password(PIN), "token_hash": sha("tok-" + lg),
                             "revoked": False} for lg, *_ in PEOPLE])
H = {}
for lg, *_ in PEOPLE:
    H[lg] = {"X-DD-Session": pl.handle("login", {"pin": PIN}, {"X-DD-Device": "tok-" + lg})["session"]}


def P(login, name, body=None):
    """(code, answer) of /p/<name> as the HTTP layer gives it (server.py _phone_post)."""
    try:
        return 200, pl.handle(name, body or {}, H[login], "127.0.0.1")
    except phone_lan.PhoneError as e:
        return e.code, {"error": str(e)}
    except auth.AuthError as e:
        return e.code, {"error": str(e)}
    except (ValueError, KeyError, TypeError) as e:
        return 400, {"error": str(e)}


seq = [0]


def op(login, f, oid=None):
    seq[0] += 1
    return P(login, "op", {"op": oid or f"insop{seq[0]:05d}xx", **f})


# ======================================================================== me() and the pull
me = {lg: P(lg, "me")[1]["user"]["can"] for lg, *_ in PEOPLE}
check("me(): «sets» — «Оборудование» or «Журнал стерилизации» (the storekeeper, the nurse, the director)",
      me["keep"]["sets"] and me["ira"]["sets"] and me["boss"]["sets"] and not me["anna"]["sets"] and not me["nobody"]["sets"], me)
check("phone_lan: instrument_moves among the tables of the equipment", "instrument_moves" in phone_lan.EQUIP_T)


def pulled(login):
    rows, since = [], 0
    for _ in range(30):
        code, r = P(login, "pull", {"since": since})
        rows += r.get("rows") or []
        since = r.get("next") or since
        if not r.get("more"):
            break
    return rows


rk = pulled("keep")
mv = [x["row"] for x in rk if x["t"] == "instrument_moves" and x["row"]]
check("/p/pull: the storekeeper gets the moves of the instruments (how many and where)",
      any(m["equipment_id"] == ins and m["to_loc"] == "LOC-1" and m["qty"] == 4 for m in mv), mv[:3])
check("… the nurse too (she sees the equipment)", any(x["t"] == "instrument_moves" for x in pulled("ira")))
check("… nobody without the stock or the equipment", not any(x["t"] in phone_lan.EQUIP_T for x in pulled("nobody")))
check("… the instrument and the set are rows of equipment with their section",
      {x["row"]["section"] for x in rk if x["t"] == "equipment" and x["row"] and x["row"]["id"] in (ins, sid)} == {"instrument", "set"})

# ======================================================================== upload from the phone on the Wi-Fi
tmp = Path(tempfile.mkdtemp())
clip = tmp / "IMG_0001.MOV"
make_clip(clip)
raw = clip.read_bytes()
code, r = P("ira", "media_begin", {"owner": "equipment", "oid": ins, "name": clip.name, "size": len(raw), "title": "x"})
check("upload: the nurse (no «Оборудование») may not", code == 403, (code, r))
code, r = P("anna", "media_begin", {"owner": "equipment", "oid": ins, "name": clip.name, "size": len(raw), "title": "x"})
check("… the stock manager neither — to equipment only with «Оборудование»", code == 400 and "Оборудование" in r["error"], (code, r))
code, r = P("keep", "media_begin", {"owner": "equipment", "oid": ins, "name": "notes.txt", "size": 100, "title": "x"})
check("… only a video is taken", code == 400 and "видео" in r["error"].lower(), (code, r))
code, b = P("keep", "media_begin", {"owner": "equipment", "oid": ins, "name": clip.name, "size": len(raw), "title": "Обработка щипцов после удаления"})
check("media_begin: the id and the piece's size (4 MB)", code == 200 and b["id"].startswith("U") and b["chunk"] == 4 * 1024 * 1024, (code, b))
code, r = P("ira", "media_chunk", {"id": b["id"], "offset": 0, "data": base64.b64encode(raw[:100]).decode()})
check("… another person cannot send pieces into it", code == 404, (code, r))
step, got = 20_000, 0
for off in range(0, len(raw), step):
    code, r = P("keep", "media_chunk", {"id": b["id"], "offset": off, "data": base64.b64encode(raw[off:off + step]).decode()})
    got = r.get("got", got)
code, r = P("keep", "media_chunk", {"id": b["id"], "offset": 0, "data": base64.b64encode(raw[:step]).decode()})
check("media_chunk: all of it, a piece sent again taken once", got == len(raw) and r.get("got") == len(raw), (got, len(raw), r))
code, e = P("keep", "media_end", {"id": b["id"]})
check("media_end: a job of compression", code == 200 and e["job"].startswith("J"), (code, e))
code, r = P("ira", "media_job", {"job": e["job"]})
check("… another person does not see the job", code == 404, (code, r))
j = {}
for _ in range(600):
    code, j = P("keep", "media_job", {"job": e["job"]})
    if j.get("state") in ("done", "error"):
        break
    time.sleep(0.1)
check("media_job: made small here — done, 100 %, «было … → …»", j.get("state") == "done" and j.get("pct") == 100 and j.get("before_mb") is not None
      and "after_mb" in j, j)
vid = (j.get("result") or {}).get("doc")
row = d.one("SELECT * FROM equipment_docs WHERE id=?", (vid,)) if vid else None
check("… a «Видео» of the instrument's card with its length", row and row["kind"] == "video" and row["title"] == "Обработка щипцов после удаления"
      and 1.5 <= json.loads(row["media"])["dur"] <= 2.6, dict(row) if row else j)
check("… recorded in the journal as from the phone", d.one("SELECT COUNT(*) AS n FROM audit WHERE action='Видео карточки (телефон)' AND user_name='Иванов Иван'")["n"] == 1)
check("… and it goes to the phones by the pull", any(x["t"] == "equipment_docs" and x["row"] and x["row"]["id"] == vid and x["row"]["kind"] == "video"
                                                    and json.loads(x["row"]["media"] or "{}").get("dur") for x in pulled("ira")))
code, b2 = P("keep", "media_begin", {"owner": "equipment", "oid": ins, "name": "VID_2.mp4", "size": 1000, "title": "Лишнее"})
code, r = P("keep", "media_cancel", {"id": b2["id"]})
code2, r2 = P("keep", "media_chunk", {"id": b2["id"], "offset": 0, "data": base64.b64encode(b"x" * 10).decode()})
check("media_cancel: the upload is gone", code == 200 and code2 == 404, (code, r, code2, r2))

pdf = b"%PDF-1.4\n1 0 obj<</Type /Page>>endobj\n2 0 obj<</Type /Page>>endobj\n3 0 obj<</Type /Pages>>endobj\n%%EOF"
code, r = P("keep", "media_pdf", {"owner": "equipment", "oid": ins, "name": "Инструкция.pdf", "data": base64.b64encode(pdf).decode(),
                                  "title": "Инструкция по эксплуатации"})
man = d.one("SELECT * FROM equipment_docs WHERE equipment_id=? AND kind='manual' AND deleted=0", (ins,))
check("media_pdf: an instruction of the card with its pages", code == 200 and man and json.loads(man["media"])["pages"] == 2 and r.get("message"), (code, r))
code, r = P("keep", "media_pdf", {"owner": "equipment", "oid": ins, "name": "x.pdf", "data": base64.b64encode(b"hello").decode()})
check("… only a PDF", code == 400 and "PDF" in r["error"], (code, r))
code, r = P("anna", "media_pdf", {"owner": "material", "oid": "M1", "name": "Перчатки.pdf", "data": base64.b64encode(pdf).decode(), "title": "Паспорт"})
check("… to a material with «Склад: справочник» (the stock manager)", code == 200, (code, r))
code, r = P("ira", "media_pdf", {"owner": "material", "oid": "M1", "name": "Перчатки.pdf", "data": base64.b64encode(pdf).decode()})
check("… not the nurse", code == 403, (code, r))

# ======================================================================== /p/media: the signed address, or calmly why not
code, r = P("ira", "media", {"owner": "equipment", "doc": vid})
check("/p/media: the nurse watches the video by an address of this computer (/s/media/…)", code == 200 and r["video"] is True
      and r["url"].startswith(f"/s/media/{row['file_id']}?e=") and r["mime"] == "video/mp4" and r["title"] == "Обработка щипцов после удаления"
      and r["dur"] > 1, (code, r))
check("… its first frame while it loads", (r.get("poster") or "").startswith("data:image/"), str(r.get("poster"))[:40])


class Hd:
    """A stand-in for the request handler of the server."""
    def __init__(self, path, rng=""):
        self.path, self.headers, self.command = path, {"Range": rng} if rng else {}, "GET"
        self.code, self.sent, self.wfile = None, {}, io.BytesIO()
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.sent[k] = v
    def end_headers(self): pass


h = Hd(r["url"], "bytes=0-99")
media.serve(h, r["url"].split("?")[0], a._files.stock_file_path)
check("… the address plays with ranges (206)", h.code == 206 and len(h.wfile.getvalue()) == 100 and h.sent.get("Content-Type") == "video/mp4", (h.code, h.sent))
code, r = P("anna", "media", {"owner": "equipment", "doc": man["id"]})
check("/p/media: an instruction — the PDF by the same kind of address (the phone opens it in its viewer)", code == 200 and r["video"] is False
      and r["url"].startswith("/s/media/") and r["mime"] == "application/pdf" and r["pages"] == 2, (code, r))
h = Hd(r["url"])
media.serve(h, r["url"].split("?")[0], a._files.stock_file_path)
check("… served as a PDF", h.code == 200 and h.wfile.getvalue().startswith(b"%PDF"), h.code)
with d.tx() as c:  # a clip filmed on another computer whose file has not come here yet
    c.execute("INSERT INTO material_docs(id, material_id, kind, title, file_id, created_by, created_at, deleted, media) "
              "VALUES('MD-far', 'M1', 'video', 'Как надевать', 'F-not-here', 'x', datetime('now'), 0, '{\"dur\": 40}')")
code, r = P("ira", "media", {"owner": "material", "doc": "MD-far"})
check("/p/media: a clip not on this computer yet — 404 and why, calmly", code == 404 and "ещё не пришло" in r["error"], (code, r))
code, r = P("ira", "media", {"owner": "equipment", "doc": "nothing"})
check("… an unknown one — 404", code == 404, (code, r))
code, r = P("nobody", "media", {"owner": "equipment", "doc": vid})
check("… nobody without the stock or the equipment — 403", code == 403, (code, r))
code, r = P("ira", "media", {"owner": "material", "doc": vid})
check("… a document of equipment is not taken for a material's", code == 404, (code, r))

# ======================================================================== the ops of an instrument and a set
total = lambda eid: sum(v for v in a._ins.balances(eid).get(eid, {}).values())
code, r = op("ira", {"kind": "instrument_writeoff", "id": ins, "qty": 1, "reason": "Сломан или затупился"})
check("«Сломан или затупился»: not without «Оборудование»", code == 403 and total(ins) == 4, (code, r))
code, r = op("keep", {"kind": "instrument_writeoff", "id": ins, "qty": 1, "reason": "Сломан или затупился"}, "insop-writeoff-1")
check("«Сломан или затупился»: one written off from where it is", code == 200 and total(ins) == 3 and r["message"] == "Списано 1 шт", (code, r))
check("… with its reason in the moves", d.one("SELECT reason FROM instrument_moves WHERE equipment_id=? AND kind='writeoff'", (ins,))["reason"]
      == "Сломан или затупился")
code, r = op("keep", {"kind": "instrument_writeoff", "id": ins, "qty": 1, "reason": "Сломан или затупился"}, "insop-writeoff-1")
check("… a repeat after a lost answer is done once", code == 200 and r.get("repeated") and total(ins) == 3, (code, r))
code, r = op("keep", {"kind": "instrument_writeoff", "id": sid, "qty": 1})
check("… a set is not an instrument", code == 400, (code, r))
code, r = op("anna", {"kind": "set_mark", "id": sid, "state": "processing"})
check("«Отправить на стерилизацию»: not without «Оборудование» or «Журнал стерилизации»", code == 403, (code, r))
code, r = op("ira", {"kind": "set_mark", "id": sid, "state": "processing"})
check("… the nurse sends the set (the right of the journal)", code == 200 and d.one("SELECT set_state FROM equipment WHERE id=?", (sid,))["set_state"]
      == "processing" and "стерилизац" in r["message"], (code, r))
code, r = op("ira", {"kind": "set_mark", "id": sid, "state": "sterile"})
check("… «стерилен» comes only from a cycle of the journal", code == 400, (code, r))
code, r = op("ira", {"kind": "set_missing", "id": sid, "note": ""})
check("«Не хватает инструмента»: what is missing must be said", code == 400, (code, r))
code, r = op("ira", {"kind": "set_missing", "id": sid, "note": "нет зеркала"})
ev = d.one("SELECT * FROM equipment_events WHERE equipment_id=? AND kind='note' ORDER BY id DESC", (sid,))
check("… a line of the set's history the stock manager sees", code == 200 and ev and "нет зеркала" in ev["text"] and ev["user_name"] == "Смирнова Ирина",
      (code, r, dict(ev) if ev else None))
code, r = op("anna", {"kind": "set_missing", "id": sid, "note": "нет зеркала"})
check("… not without the rights", code == 403, (code, r))
check("OPS: the three ops with the rights of the contract", phone_lan.OPS["instrument_writeoff"][0] == ("equipment",)
      and set(phone_lan.OPS["set_mark"][0]) == {"equipment", "sterilization"} and set(phone_lan.OPS["set_missing"][0]) == {"equipment", "sterilization"})

# ======================================================================== the app (static)
ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")


def fn(src, name):
    i = src.find(f"function {name}(")
    j = src.find("\nfunction ", i + 10)
    k = src.find("\nasync function ", i + 10)
    ends = [x for x in (j, k) if x > 0]
    return src[i:min(ends) if ends else None] if i >= 0 else ""


wa, vw = fn(ph, "whatActs"), fn(ph, "viewWhat")
check("«Что сделать?»: the videos and the instruction are its rows (after the main action; first for an instrument)",
      "mediaActs(t, id)" in wa and 'e.section === "instrument"' in wa and 'e.section === "set"' in wa)
ma = fn(ph, "mediaActs")
check("… «Смотреть видео» with the first video's title and length, «Открыть инструкцию» «PDF · N страниц»",
      all(x in ma for x in ("Смотреть видео", "Открыть инструкцию", "durTxt(v.dur)", "pagesTxt(p.pages)", '"PDF"')))
check("… an instrument: «Сломан или затупился» / «списать 1 шт» with «Оборудование»",
      all(x in wa for x in ("Сломан или затупился", "списать 1", 'can("equipment_edit")')) and 'kind: "instrument_writeoff"' in ph
      and 'reason: "Сломан или затупился"' in ph and "confirm(" in fn(ph, "insWriteoff"))
check("… a set: «Отправить на стерилизацию» / «набор использован», «Не хватает инструмента» / «сообщить менеджеру склада»",
      all(x in wa for x in ("Отправить на стерилизацию", "набор использован", "Не хватает инструмента", "сообщить менеджеру склада", "canSets()"))
      and 'kind: "set_mark", id: e.id, state: "processing"' in ph and 'kind: "set_missing"' in ph)
check("… «Открыть карточку»: «где и сколько, ещё N видео»", "где и сколько" in vw and "ещё ${more}&nbsp;видео" in vw)
check("… a card with only a video still asks (the rows count), nothing at all — straight to the card", "location.replace(card)" in vw)
check("… what was found: a line drawing, «4 шт» and the place; a set — its sterility and «N предметов»",
      all(x in vw for x in ("insPic(e)", "insWhere(id)", "setChip(e)", '"предмет", "предмета", "предметов"')))
sc = fn(ph, "setChip")
check("… «Стерилен до 24.12», «Истекает 07.12» (≤ 3 days), «На обработке», «Брак»",
      all(x in sc for x in ("Стерилен до", "Истекает", "days(u) <= 3", "На обработке", "Брак")))
check("… the drawings by the name", all(f"{k}:" in ph for k in ("mirror", "probe", "tweezers", "forceps", "excavator"))
      and all(w in ph for w in ("/зеркал/", "/зонд/", "/пинцет/", "/щипц/", "/экскаватор/", "/набор/")))
check("the phone knows the moves of the instruments and the media of a card", 't === "instrument_moves"' in fn(ph, "index") and "addMedia(" in fn(ph, "index")
      and all(x in fn(ph, "addMedia") for x in ('"video", "manual"', "row.archived", "JSON.parse(row.media")))
vm = fn(ph, "viewMedia")
check("the player: a fresh address each time, <video controls playsinline preload=metadata>, calm errors",
      "mediaCall(t, did)" in vm and "<video controls playsinline preload=\"metadata\">" in vm and "fail(" in vm and "onerror" in vm
      and 'call("/p/media", { owner: t === "m" ? "material" : "equipment", doc: did }, "session")' in ph)
check("… where it comes from: the computer by Wi-Fi or the cloud", "идёт с&nbsp;компьютера клиники по&nbsp;Wi‑Fi" in vm and "из&nbsp;облака склада" in vm)
check("… the other videos and instructions of the item below it", "Ещё для ${whose}" in vm)
check("… a PDF opens in the phone's viewer (a window at the tap), or «Открыть PDF»", "window.open(" in fn(ph, "openPdf") and "Открыть PDF" in vm)
check("… a playing video is never redrawn by a sync", re.search(r"\|media\|", fn(ph, "render")) is not None
      and 'case "media": return viewMedia(' in ph)
up = fn(ph, "upMedia")
check("the upload on the Wi-Fi: begin → chunks → end → the job every 1.5 s; a PDF at once",
      all(x in up for x in ('"/p/media_begin"', '"/p/media_chunk"', '"/p/media_end"', '"/p/media_job"', '"/p/media_pdf"', '"/p/media_cancel"'))
      and "JOB_POLL = 1500" in ph)
check("… «Загружаем… 34 %», «Сжимаем видео… 46 % · было … → станет около …»",
      all(x in up for x in ("Загружаем…", "Сжимаем видео…", "было ", "станет около")))
mb = fn(ph, "mediaBlock")
check("… only on the Wi-Fi; over the internet «Загрузите видео в Wi-Fi клиники»", "LOCAL ?" in mb and "Загрузите видео в Wi‑Fi клиники" in mb
      and 'accept="video/*,application/pdf"' in mb and 'accept="video/*" capture="environment"' in mb)
check("… in the cards of equipment, instruments and materials", 'mediaBlock("e", e)' in fn(ph, "viewEq") and 'mediaBlock("m", m)' in fn(ph, "viewMaterial")
      and 'mediaBlock("e", e)' in fn(ph, "viewInsCard") and "viewInsCard(e)" in fn(ph, "viewEq"))
icons = ph[ph.index("const ICON = {"):ph.index("const ico = ")]
keys = set(re.findall(r"(?:^|[\s,{])([a-z0-9]+):\s*'", icons))
used = set(re.findall(r'ico\("([a-z0-9]+)"\)', ph)) | set(re.findall(r'icon: "([a-z0-9]+)"', ph)) | set(re.findall(r'add\([`"][^`"]*[`"], "([a-z0-9]+)"', ph))
check("every icon the phone draws is there", used <= keys, used - keys)
check("the styles of the new pieces", all(x in css for x in (".pv{", ".pdfi{", ".pdfv{", ".upw{", "svg.ins", ".ins-tag{", ".mrow.md{")))
check("… no word broken in a title", "word-break:normal" in css.split("3.33 «Инструменты»")[-1] and "hyphens:none" in css.split("3.33 «Инструменты»")[-1])
check("the service worker: a new cache", int(re.search(r'const V = "dd-stock-(\d+)"', sw).group(1)) >= 16)
check("… a clip and a range go straight to the network (never kept)", 'r.headers.has("range")' in sw and "media" in sw.split('r.headers.has("range")')[1][:60])
if shutil.which("node"):
    for f in ("app.js", "sw.js"):
        p = subprocess.run(["node", "--check", str(ROOT / "phone" / f)], capture_output=True, text=True)
        check(f"node --check phone/{f}", p.returncode == 0, p.stderr)

print(f"OK {OK[0]}, FAIL {len(FAIL)}")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
