"""3.32 «Новый материал по фото»: a phone photographs a package, the clinic's computer reads it and the phone shows a draft of
the card to check. The reading is on the computer, never in the cloud: Windows OCR (app/mat_recog.py, rules for the name, the
maker, the pack, the barcode, «годен до», the lot) and, when the program's AI is on, the AI (a model that sees pictures gets
the photo — ai.look, without making anything anonymous: a package carries no patient data; one that does not, the text).
On the Wi-Fi the phone asks the computer itself (phone_lan: recog / recog_get); over the internet the photo waits in the
cloud (dd.recog) and a laptop 3.32 takes it (stock_cloud.recog_step) — the text's reading in a second, the AI's after.
`material_new` makes the card as «Новая карточка» does (the next «МТ-…», the photo its photo, `qty` received at once);
only a «stock_edit» right does (the stock manager, the управляющий, the director — not the nurse or the doctor)."""
import base64
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["DD_STOCK_CLOUD_DEMO"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import ai  # noqa: E402
import auth  # noqa: E402
import db as dbm  # noqa: E402
import mat_recog as mr  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
import stock_cloud  # noqa: E402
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


# what Windows OCR read on a made-up package (ru and en-US readings of every line, as mat_recog.ocr gives them)
LINES = [{"lang": "ru", "text": "ДЕНТАКС", "h": 55, "y": 273, "x": 243},
         {"lang": "ru", "text": "Флоурест", "h": 78, "y": 408, "x": 248},
         {"lang": "ru", "text": "Композит текучий светоотверждаемый", "h": 29, "y": 496, "x": 246},
         {"lang": "ru", "text": "А2 2 шприца по 2 г", "h": 34, "y": 562, "x": 269},
         {"lang": "ru", "text": "годен до 2028-06 серия 240611", "h": 21, "y": 644, "x": 246},
         {"lang": "ru", "text": "4 607123 456781", "h": 17, "y": 668, "x": 811},
         {"lang": "en-US", "text": "AEHTAKC", "h": 55, "y": 273, "x": 243},
         {"lang": "en-US", "text": "@noypecT", "h": 78, "y": 408, "x": 248},
         {"lang": "en-US", "text": "KOMn03VIT CBeTOOTBepxaaeMblV1", "h": 29, "y": 496, "x": 246},
         {"lang": "en-US", "text": "A2 2 1.unpnua no 2 r", "h": 34, "y": 562, "x": 269},
         {"lang": "en-US", "text": "roaeH 2028-06 cepng 240611", "h": 21, "y": 644, "x": 246},
         {"lang": "en-US", "text": "4 607123 456781", "h": 17, "y": 668, "x": 811}]
def _jpeg():
    import io

    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (48, 32), (200, 120, 90)).save(b, "JPEG")
    return b.getvalue()


JPEG = _jpeg()

# ======================================================================== the rules
check("EAN-13: the check digit", mr.ean_ok("4607123456781") and not mr.ean_ok("4607123456782") and not mr.ean_ok("12345"))
check("EAN-8 too", mr.ean_ok("96385074"))
f = mr.parse(LINES, "", ["Анестезия", "Пломбировочные", "Расходники"])
check("the barcode from the digits under the bars", f.get("barcode") == "4607123456781", f)
check("«годен до» and the lot", f.get("expires") == "2028-06" and f.get("lot") == "240611", f)
check("the pack and the unit it is counted in", f.get("form") == "2 шприца по 2 г" and f.get("unit") == "шт", f)
check("the maker: a line in capitals, its Cyrillic title-cased", f.get("manufacturer") == "Дентакс", f)
check("the name: the tallest line, the shade (Latin, not a Cyrillic «А2»), what it is",
      f.get("name") == "Флоурест A2, композит текучий светоотверждаемый", f)
check("the category: the clinic's own word first", f.get("category") == "Пломбировочные", f)
check("the Latin reading of a Cyrillic line is not taken", "AEHTAKC" not in json.dumps(f, ensure_ascii=False), f)
f2 = mr.parse(LINES, "4600000000008", ())
check("a barcode the phone scanned wins (if its check digit is right)", f2.get("barcode") == "4600000000008", f2)
check("without the clinic's categories — the program's own", f2.get("category") in mr.CATS, f2)
check("nothing read, nothing made up", mr.parse([], "", ()) == {})
check("units: «уп.» / «мл» / «карпулы»", (mr.unit_of("10 уп.") or "") == "уп" and mr.unit_of("флакон 30 мл") in ("фл", "мл"), mr.unit_of("10 уп."))
c = mr.clean({"name": "Флоурест А2", "manufacturer": "ДЕНТАКС", "lot": "Серия 240611", "expires": "06.2028", "barcode": "4607123456782",
              "unit": "шприц", "category": "пломбировочный материал", "x": "y"}, ["Пломбировочные"])
check("the AI's answer is cleaned: the shade in Latin, the maker title-cased, «Серия» off, the date, a wrong barcode out",
      c.get("name") == "Флоурест A2" and c.get("manufacturer") == "Дентакс" and c.get("lot") == "240611"
      and c.get("expires") == "2028-06" and not c.get("barcode") and "x" not in c, c)
check("… the category is the clinic's", c.get("category") == "Пломбировочные", c)

# ======================================================================== recognize(): the rules, then the AI
seen, drafts = [], []


def see_ok(prompt, text, b64):
    seen.append((prompt(True), prompt(False), text, b64))
    return 'Вот ответ: {"name": "Флоурест А2", "manufacturer": "Дентакс", "category": "Пломбировочные", "description": ' \
           '"Композит текучий светоотверждаемый", "barcode": ""}'


r = mr.recognize(JPEG, "", cats=["Пломбировочные"], examples=["Перчатки нитриловые M"], see=see_ok, ocr_fn=lambda b: LINES,
                 first=drafts.append)
check("with the AI: its fields, the rules fill what it missed", r["engine"] == "ai" and r["fields"]["name"] == "Флоурест A2"
      and r["fields"]["expires"] == "2028-06" and r["fields"]["barcode"] == "4607123456781", r)
check("the reading of the text first (the phone fills the fields at once)", len(drafts) == 1 and drafts[0]["engine"] == "ocr"
      and drafts[0]["fields"]["lot"] == "240611", drafts)
check("the AI gets the photo, the text read on it, the clinic's categories and examples of its names",
      seen and seen[0][3] == base64.b64encode(JPEG).decode() and "Флоурест" in seen[0][2] and "Пломбировочные" in seen[0][0]
      and "Перчатки нитриловые M" in seen[0][0], seen[:1])
check("… two tasks: to look at the picture, to read the text", seen and seen[0][0] != seen[0][1], seen[:1])


def see_off(prompt, text, b64):
    raise ValueError("ИИ выключен")


r = mr.recognize(JPEG, "", see=see_off, ocr_fn=lambda b: LINES)
check("the AI off: the rules alone, said why", r["engine"] == "ocr" and r["fields"]["lot"] == "240611" and r["error"] == "ИИ выключен", r)
r = mr.recognize(JPEG, "", see=lambda *a: 1 / 0, ocr_fn=lambda b: LINES)
check("the AI failing never stops the rules", r["engine"] == "ocr" and "ИИ не ответил" in r["error"], r)
r = mr.recognize(JPEG, "", see=lambda *a: "не знаю", ocr_fn=lambda b: [])
check("nothing read, the AI with nothing: an empty draft (the person fills it)", r["engine"] == "none" and r["fields"] == {}, r)

# ======================================================================== ai.look: no anonymizing, the picture to a seeing model
calls = []
ai_settings, ai_chat, ai_can = ai.settings, ai._chat, ai.can_see
try:
    ai.settings = lambda: {"enabled": True, "provider": "local", "timeout": 30}
    ai._chat = lambda msgs, s: calls.append((msgs, s)) or "ok"
    ai.can_see = lambda s=None: True
    ai.look("смотри", "читай", "штрихкод 4607123456781 тел 89161234567", "QUJD")
    check("a seeing model gets the picture and the task to look", calls and calls[-1][0][1].get("images") == ["QUJD"]
          and calls[-1][0][0]["content"] == "смотри", calls[-1:])
    check("… the digits are not made anonymous (a package has no patient data)", "4607123456781" in calls[-1][0][1]["content"]
          and "89161234567" in calls[-1][0][1]["content"], calls[-1:])
    check("… a long enough wait for a model on a processor", calls[-1][1]["timeout"] >= 120, calls[-1][1])
    ai.can_see = lambda s=None: False
    ai.look("смотри", "читай", "Флоурест", "QUJD")
    check("a model without pictures gets the text and the task to read", "images" not in calls[-1][0][1]
          and calls[-1][0][0]["content"] == "читай", calls[-1:])
    refuses("… with no text either: said so", lambda: ai.look("смотри", "читай", "", "QUJD"), "не видит картинок")
    ai.settings = lambda: {"enabled": False}
    refuses("the AI off", lambda: ai.look("смотри", "читай", "x", ""), "выключен")
finally:
    ai.settings, ai._chat, ai.can_see = ai_settings, ai_chat, ai_can
o = ai._openai_images([{"role": "system", "content": "s"}, {"role": "user", "content": "t", "images": ["QUJD"]}])
check("an OpenAI-compatible service gets the picture as image_url", o[0] == {"role": "system", "content": "s"}
      and o[1]["content"][0] == {"type": "text", "text": "t"} and o[1]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,QUJD", o)

# ======================================================================== one computer: the Wi-Fi
d = dbm.DB(Path(tempfile.mkdtemp()) / "L.db")
a = Api(d, W())
A = auth.Auth(d)
with d.tx() as cx:
    for lg, nm, role in (("anna", "Белова Анна", "stock_manager"), ("ira", "Смирнова Ирина", "nurse"), ("doc", "Иванов Андрей", "doctor"),
                         ("boss", "Кравцова Ольга", "director")):
        cx.execute("INSERT INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,'active','2025-01-01')", (lg, nm, role, role))
    cx.execute("INSERT INTO materials(id, name, unit, category, barcode, number, active, created_at) "
               "VALUES('M1', 'Перчатки нитриловые M', 'уп', 'Расходники', '4600000000008', 'МТ-0147', 1, '2025-01-01')")
replica.install(d)
pl = phone_lan.PhoneLan(a, d, A)
pl.recognize = lambda data, barcode, first=None, **kw: (first and first({"fields": {"name": "Флоурест"}, "engine": "ocr"}),
                                                       {"fields": {**mr.parse(LINES, barcode, kw.get("cats") or ()), "name": "Флоурест A2"},
                                                        "engine": "ai", "error": "", "seconds": 0.1, "kw": sorted(kw)})[1]
dev = {"id": "dev1", "login": ""}
seq = [0]
for who_, ok in (("anna", True), ("boss", True), ("ira", False), ("doc", False)):
    u, p = pl._user(who_)
    check(f"me(): «Новый материал» for {who_}: {ok}", phone_lan.me(u, p, "")["can"]["newmat"] is ok, sorted(p))


def lan(login, name, body):
    u, p = pl._user(login)
    sess = "s-" + login
    with d.tx() as cx:
        cx.execute("INSERT OR IGNORE INTO phone_local_devices(id, token_hash, login, revoked) VALUES(?, ?, ?, 0)",
                   ("dev-" + login, phone_lan._sha("t-" + login), login))
        cx.execute("INSERT OR IGNORE INTO phone_local_sessions(token_hash, device_id, login, expires_at, last_seen, via) "
                   "VALUES(?, ?, ?, ?, ?, 'password')", (phone_lan._sha(sess), "dev-" + login, login, time.time() + 3600, time.time()))
    return u, p


def op(login, f):
    u, p = pl._user(login)
    seq[0] += 1
    return pl.op(u, p, dev, {"op": f"newmat{seq[0]:05d}xx", **f}, "127.0.0.1")


def wait_done(rid, s=5.0):
    t = time.time() + s
    while time.time() < t:
        g = pl.recog_get({"id": rid})
        if g["status"] == "done":
            return g
        time.sleep(0.02)
    return pl.recog_get({"id": rid})


ua, pa = pl._user("anna")
pl._session = lambda headers: (ua, pa, dev)  # signed in as the stock manager (the session's own checks are 3.25's)
check("hello: the computer is here, it reads at once", pl.handle("recog_hello", {}, {}) == {"ready": True})
B64 = base64.b64encode(JPEG).decode()
r = pl.handle("recog", {"op": "recogA0001xx", "data": B64, "barcode": ""}, {})
check("the photo is taken (its id the phone's own)", r["id"] == "recogA0001xx" and r["status"] == "wait", r)
g = wait_done("recogA0001xx")
check("… read on this computer: the draft of the card", g["status"] == "done" and g["result"]["fields"]["name"] == "Флоурест A2"
      and g["result"]["fields"]["lot"] == "240611", g)
check("… with the clinic's own categories and names (mat_recog.context)", g["result"].get("kw") == ["cats", "examples"]
      and "Расходники" in mr.context(d)["cats"] and len(mr.context(d)["examples"]) == 4, g)
check("… the photo kept for the card", phone_lan.PhoneLan._recog_file("recogA0001xx").exists())
r2 = pl.handle("recog", {"op": "recogA0001xx", "data": "", "barcode": ""}, {})
check("a repeat after a lost answer is the same photo", r2["id"] == "recogA0001xx", r2)
refuses("not a JPEG", lambda: pl.handle("recog", {"op": "recogA0002xx", "data": base64.b64encode(b"GIF89a....").decode()}, {}), "JPEG")
refuses("an id that is no id", lambda: pl.handle("recog", {"op": "../x", "data": B64}, {}), "Неверная")
refuses("an unknown photo", lambda: pl.handle("recog_get", {"id": "recogZZZZ01xx"}, {}), "сфотографируйте ещё раз")
ui, pi = pl._user("ira")
pl._session = lambda headers: (ui, pi, dev)
refuses("the nurse cannot (no «stock_edit»)", lambda: pl.handle("recog", {"op": "recogN0001xx", "data": B64}, {}), "нет на это права")
refuses("… nor make the card", lambda: op("ira", {"kind": "material_new", "name": "X"}), "нет")
pl._session = lambda headers: (ua, pa, dev)

refuses("a card needs a name", lambda: op("anna", {"kind": "material_new", "name": " "}), "название")
refuses("a barcode another card has", lambda: op("anna", {"kind": "material_new", "name": "Перчатки L", "barcode": "4600000000008"}),
        "уже указан")
refuses("a wrong «годен до» stops it before the card is made", lambda: op("anna", {"kind": "material_new", "name": "Y", "qty": 2,
                                                                                 "expires": "31.02.2028"}), "")
check("… no card was made", not d.one("SELECT 1 AS x FROM materials WHERE name='Y'"))
fl = g["result"]["fields"]
r = op("anna", {"kind": "material_new", "recog": "recogA0001xx", "qty": 3, **{k: fl[k] for k in ("name", "manufacturer", "description",
                                                                                                     "form", "unit", "category", "barcode",
                                                                                                     "expires", "lot")}})
m = d.one("SELECT * FROM materials WHERE id=?", (r["id"],))
check("the card: the next number, every field", m and m["number"] == "МТ-0148" and m["name"] == "Флоурест A2"
      and m["manufacturer"] == "Дентакс" and m["form"] == "2 шприца по 2 г" and m["barcode"] == "4607123456781"
      and m["category"] == "Пломбировочные" and r["number"] == "МТ-0148", (r, m))
check("… the answer says so", r["message"] == "Материал МТ-0148 добавлен и принят на склад", r)
check("… the photo of recognition is its main photo", m["photo_id"] and d.one("SELECT 1 AS x FROM material_docs WHERE id=?", ("MDP-" + f"newmat{seq[0]:05d}xx",)),
      m["photo_id"])
check("… and the photo file is gone from the queue", not phone_lan.PhoneLan._recog_file("recogA0001xx").exists())
lot = d.one("SELECT l.lot, l.expires, l.qty, m.location_id, m.kind FROM stock_lots l JOIN stock_moves m ON m.id=l.move_id WHERE l.material_id=?", (r["id"],))
check("… the package in hand received to the main stock with its lot and «годен до»", lot and lot["qty"] == 3 and lot["lot"] == "240611"
      and lot["expires"] == "2028-06-30" and not lot["location_id"] and lot["kind"] == "receipt", lot)
check("… written to the journal as «Материал в справочнике (телефон)»",
      d.one("SELECT 1 AS x FROM audit WHERE action LIKE 'Материал в справочнике%телефон%'") is not None)
r2 = op("anna", {"kind": "material_new", "name": "Перчатки L"})
check("without a photo and a quantity: just the card", r2["number"] == "МТ-0149" and r2["photo"] == "" and r2["doc_id"] == ""
      and r2["message"] == "Материал МТ-0149 добавлен", r2)
check("… «шт» when no unit", d.one("SELECT unit FROM materials WHERE id=?", (r2["id"],))["unit"] == "шт")

# ======================================================================== a laptop and the cloud's queue
Q = {"item": None, "done": [], "hot": True}


class FakeHttp:
    def __init__(self, url, token=""):
        pass

    def post(self, path, body=None):
        body = json.loads(json.dumps(body or {}))
        if path == "/v1/recog":
            Q["asked"] = body
            it, Q["item"] = Q["item"], None
            Q["polls"] = Q.get("polls", 0) + 1
            if isinstance(Q["hot"], int) and not isinstance(Q["hot"], bool):
                Q["hot"] -= 1
            return {"item": it, "recog": 1 if it else 0, "hot": bool(Q["hot"])}
        if path == "/v1/recog_done":
            Q["done"].append(body)
            return {"done": 1}
        raise stock_cloud.StockCloudError("Не найдено", 404)


class Mem:
    def __init__(self): self.d = {"url": "https://x", "token": "t", "device": "", "tenant": "", "name": "", "last_tenant": ""}
    def load(self): return dict(self.d)
    def save(self, x): self.d.update(x)


sc = stock_cloud.StockCloud(d, store=Mem(), node="n1", transport=FakeHttp, files=a._files, stock=a._stock)
sc.recognize = pl.recognize
Q["item"] = {"id": "cloudR0001xx", "data": B64, "barcode": "4600000000008"}
ai_en = ai.enabled
ai.enabled = lambda: False
try:
    worked, hot = sc.recog_step()
finally:
    ai.enabled = ai_en
check("a laptop without the AI leaves a photo a few seconds to one with it", Q["asked"].get("min_age") == stock_cloud.RECOG_LATE, Q.get("asked"))
check("it reads the photo: the text's draft first (partial), the full answer after",
      worked and hot and len(Q["done"]) == 2 and Q["done"][0].get("partial") is True and Q["done"][1]["id"] == "cloudR0001xx"
      and "partial" not in Q["done"][1] and Q["done"][1]["result"]["engine"] == "ai", Q["done"])
check("… the barcode the phone scanned goes with it", Q["done"][1]["result"]["fields"]["barcode"] == "4600000000008", Q["done"][1])
Q["hot"] = False
worked, hot = sc.recog_step()
check("nothing waiting, no phone open: the fast look ends", not worked and not hot and not sc.recog_hot)
sc.recog_hot, Q["hot"], Q["polls"] = True, 4, 0
stock_cloud.RECOG_POLL = 0.05
check("the loop runs in its own thread, one at a time", sc.recog_start() and not sc.recog_start())
sc._recog_thread.join(5)
check("… looks every few seconds while a phone has the screen open, then ends", not sc._recog_thread.is_alive()
      and not sc.recog_hot and Q["polls"] == 4, Q["polls"])

# ======================================================================== the cloud (static: Deno is not here)
ts = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")
sq = (ROOT / "cloud" / "stock" / "schema.sql").read_text(encoding="utf-8")
for route in ('"/p/recog_hello"', '"/p/recog"', '"/p/recog_get"', '"/v1/recog"', '"/v1/recog_done"'):
    check(f"the cloud has {route}", f"case {route}:" in ts)
check("the queue waits in its own table, nothing of it read in the cloud", "create table if not exists dd.recog(" in sq
      and "recog_until" in sq and "recog_at" in sq and "revoke all on dd.recog" in sq)
check("only «stock_edit» sends and asks", ts.count('need(ctx, "stock_edit");') >= 5 and "newmat: p.has(\"stock_edit\")" in ts)
check("material_new in the cloud's operations", "material_new: opMaterialNew" in ts and "async function opMaterialNew" in ts)
check("… the next number as the laptops make it", "async function nextMatNumber" in ts and 'return "МТ-0001"' in ts)
check("… the card and the receipt in one write", "await write(ctx, items);" in ts.split("async function opMaterialNew")[1].split("\n}\n")[0])
check("… the photo of recognition becomes the card's (no second upload)", "delete from dd.recog where tenant_id = ${ctx.tenant.id} and id = ${rid}" in ts)
check("a laptop 3.32 says it reads packages; the answer of /v1/photos says one waits", "if (!f.recog) return { photos: rows" in ts
      and "recogState(ctx)" in ts)
check("a laptop's draft (partial) keeps the photo its own", "claimed_by = ${ctx.device.id} returning id" in ts)

# ======================================================================== the phone (static)
ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")
vq = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("the screen «Новый материал» (#/newmat) for whoever has «newmat»", 'case "newmat": return viewNewMat(qs);' in ph
      and 'if (!can("newmat")) return page("Нет доступа"' in ph)
check("… a sync does not redraw it while it is filled", "use|order|newmat|" in ph)
check("… it opens from «Код не найден» (the barcode with it), «Все разделы» and the stock list",
      '#/newmat?bar=${encodeURIComponent(code)}' in ph and "if (can(\"newmat\")) l.push(NEWMAT);" in ph
      and "if (can(\"newmat\")) l.splice(1, 0, NEWMAT);" in ph and 'Добавить новый материал' in ph)
check("… the screen being open makes the computers look every few seconds", 'call("/p/recog_hello", {}, "session")' in ph)
check("… the photo goes to be read, its answer is asked for", 'call("/p/recog", { op: N.rid, data: N.data, barcode: N.f.barcode || "" }, "session")' in ph
      and 'call("/p/recog_get", { id: N.rid }, "session")' in ph)
check("… a package is sent bigger than a photo of a card (small print)", "shrink(file, NM_SIDE)" in ph and "NM_SIDE = 1600" in ph
      and "async function shrink(file, side = PHOTO_SIDE)" in ph)
check("… what the person typed is never overwritten by the reading", "if (f[k] && !N.mine.has(k))" in ph and "N.mine.add(k)" in ph)
check("… the field being typed in is not redrawn", "x !== typing && x !== document.activeElement" in ph)
check("… «Похоже, уже есть» by the barcode or the name", "function nmSimilar(f)" in ph and "тот же штрихкод" in ph)
check("… «Это он» gives that card the barcode if it has none", 'kind: "barcode", id: mid, barcode: bar' in ph)
check("… the card: one operation, the photo read or the one taken", 'kind: "material_new", op: N.op' in ph
      and "if (N.sent) body.recog = N.rid; else if (N.data) body.data = N.data;" in ph)
check("… «Принять сразу» for whoever receives", "const rec = can(\"receive\");" in ph and "Принять сразу" in ph)
check("… nothing waits for the reading: by hand without a photo", "Заполнить без фото" in ph)
check("the styles: no motion for whoever asked for less", "@media (prefers-reduced-motion:reduce){.mp-bar i{animation:none" in css)
check("… the new rules before the narrowest phone's (the last ones win)",
      css.index(".mp-box{") < css.index("/* the narrowest phone (320 px):"))
check("the app's files are new for every phone", int(re.search(r'const V = "dd-stock-(\d+)";', sw).group(1)) >= 15)
check("visual QA: the manager's «Новый материал» — the box, the reading, the card filled",
      all(x in vq for x in ('look("phone/manager-newmat")', 'look("phone/manager-newmat-reading")', 'look("phone/manager-newmat-filled")',
                            "def package_jpg()", "await newmat_flow(t, page, look, size, theme)")))
check("… the nurse's last screen is still «Моя смена» (its items are ticked)", vq.index('("phone/nurse-shift-list", "#/shift/list")]') > 0)

print(f"{OK[0]} passed, {len(FAIL)} failed")
for x in FAIL:
    print("FAIL", x)
sys.exit(1 if FAIL else 0)
