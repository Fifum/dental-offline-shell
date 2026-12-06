"""3.33 the cloud of the stock: «Инструменты» and «Как обрабатывать» outside the clinic.

The edge function (cloud/stock/functions/stock/index.ts) runs here under Node (its types stripped) against a database and a
storage in memory: the phone's ops «Сломан или затупился» (instrument_writeoff), «Отправить на стерилизацию» (set_mark) and «Не
хватает инструмента» (set_missing) with their rights and refusals; the rows they write come down to a laptop and are what the
program itself makes (another laptop does the same in app/instruments.py); /p/media gives a signed URL of an hour or 409 while no
laptop has sent the file; the uploads of a phone answer 400; /v1/media_have, /v1/media_up (a signed upload URL, 20 MB, MP4 or
PDF, the clinic's room), /v1/media_forget. Without Node those parts are skipped (said so) and the static checks remain.

The laptop (app/stock_cloud.py `_media`): a real 2-second clip is made small (480 px) and PUT to a signed upload URL (a local
HTTP server here), a PDF goes as it is, an old «Инструкция» that is a photo stays; two a sync; a quiet sync asks nothing; the
copy of a deleted document is removed; a failure waits (less and less often), a file too big never goes, a cloud before 3.33 is
not asked every minute, a copy the cloud lost is sent again; the sync itself never fails for the videos."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ["DD_STOCK_CLOUD_DEMO"] = "1"  # the laptops of the test have the demo stock
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import media  # noqa: E402
import replica  # noqa: E402
import stock_cloud  # noqa: E402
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


def make_clip(path, seconds=2, w=320, h=240, rate=15, color=(200, 30, 30)):
    """A short clip as a phone would film it (H.264, 320 × 240), made here so the test needs no files."""
    import av
    import numpy as np
    out = av.open(str(path), "w")
    vs = out.add_stream("libx264", rate=rate)
    vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
    for i in range(seconds * rate):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, : (i * 11) % w] = color
        for pk in vs.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
            out.mux(pk)
    for pk in vs.encode():
        out.mux(pk)
    out.close()


TS_PATH = ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts"
TS = TS_PATH.read_text(encoding="utf-8")
SQL = (ROOT / "cloud" / "stock" / "schema.sql").read_text(encoding="utf-8")


def fn(src, name):
    i = src.index(f"function {name}(")
    return src[i:src.index("\n}\n", i)]


# ================================================================================ the edge function, as written --
tables = TS[TS.index("const TABLES = ["):TS.index("];", TS.index("const TABLES = ["))]
check("index.ts: instrument_moves among the tables a laptop pushes (as stock_cloud.TABLES)",
      '"instrument_moves"' in tables and "instrument_moves" in stock_cloud.TABLES
      and set(x.strip().strip('"') for x in tables.split("[", 1)[1].replace("\n", " ").split(",") if x.strip()) == set(stock_cloud.TABLES),
      tables)
check("index.ts: … and the phones that see the equipment pull them (EQUIP_T)",
      '"instrument_moves"' in TS[TS.index("const EQUIP_T"):TS.index("const EQ_MONEY")])
check("index.ts: the bucket «dd-media», 20 MB a file, MP4 and PDF only",
      'const MEDIA_BUCKET = "dd-media";' in TS and "const MEDIA_MAX = 20 * 1024 * 1024;" in TS
      and 'const MEDIA_EXT: Record<string, string> = { mp4: "video/mp4", pdf: "application/pdf" };' in TS)
check("index.ts: the three ops of a phone", 'instrument_writeoff: opInstrumentWriteoff, set_mark: opSetMark, set_missing: opSetMissing' in TS)
check("index.ts: «Сломан или затупился» — «Оборудование» only", 'need(ctx, "equipment");' in fn(TS, "opInstrumentWriteoff"))
check("index.ts: a set — «Оборудование» or «Журнал стерилизации»",
      'need(ctx, "equipment", "sterilization");' in fn(TS, "opSetMark") and 'need(ctx, "equipment", "sterilization");' in fn(TS, "opSetMissing"))
check("index.ts: me() — `sets` for whoever marks a set (phone_lan.me says the same)",
      'sets: p.has("equipment") || p.has("sterilization")' in TS)
for path in ("/v1/media_have", "/v1/media_up", "/v1/media_forget"):
    check(f"index.ts: the laptop's {path} (the laptop's token)", f'case "{path}": return json(req, await ' in TS
          and "await laptop(req)" in TS[TS.index(f'case "{path}"'):TS.index("\n", TS.index(f'case "{path}"'))])
check("index.ts: the phone's /p/media", 'case "/p/media": return json(req, await pmedia(await phone(req), f));' in TS)
check("index.ts: uploads from a phone — the clinic's Wi-Fi only", all(f'case "/p/{x}":' in TS for x in
      ("media_begin", "media_chunk", "media_end", "media_job", "media_cancel", "media_pdf")) and '"Видео загружают в Wi-Fi клиники", 400' in TS)
check("index.ts: the words of a file not sent yet", "Видео ещё не загружено в облако — откройте его в Wi-Fi клиники" in TS)
check("index.ts: a signed upload URL (upsert) and a signed URL of an hour",
      "object/upload/sign/${MEDIA_BUCKET}/" in TS and '"x-upsert": "true"' in fn(TS, "mediaUp")
      and "object/sign/${MEDIA_BUCKET}/" in TS and "const MEDIA_URL_S = 3600;" in TS)
check("index.ts: a demo clinic's videos go with it", "dropMedia(md.map(" in fn(TS, "dropTenant"))
HEAD = TS[:TS.index("import postgres")]
check("index.ts: the header says it", "/v1/media_have {ids}" in HEAD and "«instrument_writeoff»" in HEAD and "«dd-media»" in HEAD)
check("schema.sql: the private bucket «dd-media» (20 MB, video/mp4 and application/pdf)",
      "values ('dd-media', 'dd-media', false, 20971520, array['video/mp4', 'application/pdf'])" in SQL)
# the older checks of the file (3.30) still hold: stock_orders follows shift_checks (3.34: the lessons' tables after it)
check("index.ts: TABLES still has stock_orders after shift_checks", '"shift_checks", "stock_orders",' in TS)


# ================================================================================== the fake cloud of the stock --
class Fake:
    """dd.push / dd.pull / dd.write of cloud/stock/schema.sql in memory, the photos and phones empty, and the bucket «dd-media»
    (objects: path → {data, type}); `put_status` — what the storage answers a PUT; `refuse` — the media paths answer this
    error (a cloud before 3.33, or no network)."""

    def __init__(self):
        self.rows, self.seq, self.devices, self.code = {}, 0, {}, "DDS-TEST-TEST-TEST-TEST"
        self.objects, self.put_status, self.refuse, self.calls, self.port = {}, 200, None, [], 0

    def handle(self, path, f, token):
        self.calls.append(path)
        if path == "/v1/join":
            dev = f"d{len(self.devices) + 1}"
            self.devices[f"tok-{dev}"] = dev
            return {"device": dev, "token": f"tok-{dev}", "tenant": "t1", "name": "Тестовая", "api": 1}
        if token not in self.devices:
            raise stock_cloud.StockCloudError("Этот компьютер отключён от облака склада", 401)
        if path == "/v1/status":
            return {"tenant": "t1", "name": "Тестовая", "seq": self.seq, "phone_code": "ABCD-EFGH", "device": self.devices[token],
                    "devices": []}
        if path == "/v1/push":
            acc, rej = [], []
            for c in f["changes"]:
                assert c["t"] in stock_cloud.TABLES
                cur = self.rows.get((c["t"], c["k"]))
                if cur and cur["ver"] == c["ver"]:
                    acc.append([c["t"], c["k"]])
                    continue
                if (cur["ver"] if cur else None) != c.get("base"):
                    rej.append({"t": c["t"], "k": c["k"], "reason": "conflict"})
                    continue
                self.seq += 1
                self.rows[(c["t"], c["k"])] = {"t": c["t"], "k": c["k"], "ver": c["ver"], "vv": c["vv"], "row": c["row"],
                                               "pbase": c["pbase"], "pvv": c["pvv"], "origin": c["origin"], "seq": self.seq}
                acc.append([c["t"], c["k"]])
            return {"accepted": acc, "rejected": rej, "seq": self.seq}
        if path == "/v1/pull":
            lim = min(int(f.get("limit") or 500), 1000)
            rows = sorted((r for r in self.rows.values() if r["seq"] > int(f.get("since") or 0)), key=lambda r: r["seq"])[:lim]
            return {"rows": json.loads(json.dumps(rows)), "seq": self.seq, "more": len(rows) >= lim}
        if path == "/v1/staff":
            return {"ok": True}
        if path == "/v1/photos":
            return {"photos": [], "waiting": 0, "recog": 0, "hot": False}
        if path == "/v1/phones":
            return {"phones": []}
        if path.startswith("/v1/media"):
            if self.refuse:
                raise self.refuse
            if path == "/v1/media_have":
                there = {p.split("/", 1)[1].rsplit(".", 1)[0] for p in self.objects}
                return {"have": [i for i in f["ids"] if i in there]}
            if path == "/v1/media_up":
                assert f["ext"] in ("mp4", "pdf") and isinstance(f["size"], int)
                if f["size"] > 20 * 1024 * 1024:
                    raise stock_cloud.StockCloudError("Файл больше 20 МБ", 413)
                p = f"t1/{f['file_id']}.{f['ext']}"
                return {"url": f"http://127.0.0.1:{self.port}/storage/v1/object/upload/sign/dd-media/{p}?token=tok-{f['file_id']}",
                        "token": f"tok-{f['file_id']}", "path": p}
            if path == "/v1/media_usage":  # 3.34: the clinic's room
                used = sum(len(o.get("data") or b"") for o in self.objects.values())
                return {"used": used, "limit": 1_000_000_000, "media": used, "photos": 0}
            if path == "/v1/media_forget":
                n = 0
                for i in f["ids"]:
                    for x in ("mp4", "pdf"):
                        n += self.objects.pop(f"t1/{i}.{x}", None) is not None
                return {"done": n}
        raise stock_cloud.StockCloudError("Не найдено", 404)

    def phone_write(self, node, items):
        """dd.write: a phone's operation (the edge function checked `expect` already)."""
        for it in items:
            cur = self.rows.get((it["t"], it["k"]))
            vv = dict(cur["vv"] or {}) if cur else {}
            n = max(vv.get(node, 0) + 1, int(time.time() * 1000))
            vv[node] = n
            self.seq += 1
            self.rows[(it["t"], it["k"])] = {"t": it["t"], "k": it["k"], "ver": f"{n:015d}.{node}.abcdef", "vv": vv, "row": it["row"],
                                             "pbase": cur["row"] if cur else None, "pvv": cur["vv"] if cur else None,
                                             "origin": cur["origin"] if cur else node, "seq": self.seq}

    def count(self, path):
        return self.calls.count(path)


FAKE = Fake()


class Storage(BaseHTTPRequestHandler):
    """The signed upload URL of the bucket: PUT /storage/v1/object/upload/sign/dd-media/<path>?token=…"""

    def do_PUT(self):
        u = urlsplit(self.path)
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        pre = "/storage/v1/object/upload/sign/dd-media/"
        ok = u.path.startswith(pre) and "token=tok-" in u.query and FAKE.put_status < 400
        if ok:
            FAKE.objects[u.path[len(pre):]] = {"data": data, "type": self.headers.get("Content-Type"),
                                               "upsert": self.headers.get("x-upsert")}
        body = json.dumps({"Key": u.path} if ok else {"error": "boom"}).encode()
        self.send_response(200 if ok else (FAKE.put_status if FAKE.put_status >= 400 else 403))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


SRV = ThreadingHTTPServer(("127.0.0.1", 0), Storage)
FAKE.port = SRV.server_address[1]
threading.Thread(target=SRV.serve_forever, daemon=True).start()


class FakeHttp:
    def __init__(self, url, token=""):
        self.token = token

    def post(self, path, body=None):
        return json.loads(json.dumps(FAKE.handle(path, json.loads(json.dumps(body or {})), self.token)))


class Mem:
    def __init__(self): self.d = {"url": "", "token": "", "device": "", "tenant": "", "name": "", "last_tenant": ""}
    def load(self): return dict(self.d)
    def save(self, x): self.d.update(x)


def lan(src, dst, node):
    """What the clinic network does: every version of `src` goes to `dst`."""
    replica.stamp(src, "n" + node)
    return replica.apply_versions(dst, replica.changes_since(src, 0, 100000), "x")


# laptop A: the demo's instruments, sets and videos (rows only), in the cloud; laptop B: the same rows by the clinic network
A = dbm.DB(Path(tempfile.mkdtemp()) / "A.db")
api = Api(A, W())
auth.Auth(A)
api._demo_stock()
replica.install(A)
ca = stock_cloud.StockCloud(A, store=Mem(), node="nA", transport=FakeHttp)
check("A joins", ca.join(FAKE.code, "A")["ok"])
B = dbm.DB(Path(tempfile.mkdtemp()) / "B.db")
api_b = Api(B, W())
replica.install(B)
lan(A, B, "A")
check("B has A's instruments", B.one("SELECT COUNT(*) AS n FROM instrument_moves")["n"] == A.one("SELECT COUNT(*) AS n FROM instrument_moves")["n"] > 0)

# ======================================================================================== the laptop: _media --
tmp = Path(tempfile.mkdtemp())
WHO = "Петрова А. В."


def video_doc(owner, oid, title, color):
    clip = tmp / f"{title}.mp4"
    make_clip(clip, color=color)
    fr = api._files.add_stock_video(clip, clip.name, media.probe(clip), WHO)
    if owner == "material":
        did = api._stock.material_doc_add(oid, "video", title, fr["id"], WHO)
        t = "material_docs"
    else:
        did = api._stock.equipment_doc_add(oid, "video", title, fr["id"], WHO)
        t = "equipment_docs"
    with A.tx() as c:
        c.execute(f"UPDATE {t} SET media=? WHERE id=?", (media.media_json({"dur": 2.0, "w": 320, "h": 240}, fr["size"]), did))
    return did, fr["id"]


def pdf_doc(oid, title, tail=b""):
    data = b"%PDF-1.4\n1 0 obj<</Type /Page>>endobj\n2 0 obj<</Type /Page>>endobj\n" + tail + b"\n%%EOF\n"
    fr = api._files.add_stock_file(f"{title}.pdf", data, WHO)
    did = api._stock.equipment_doc_add(oid, "manual", title, fr["id"], WHO)
    with A.tx() as c:
        c.execute("UPDATE equipment_docs SET media=? WHERE id=?", (media.media_json({}, len(data), 2), did))
    return did, fr["id"], data


mat = A.one("SELECT id FROM materials WHERE active=1 ORDER BY id LIMIT 1")["id"]
dv, fv = video_doc("equipment", "demo_i1", "Обработка зеркала", (200, 30, 30))
dp, fp, pdf_bytes = pdf_doc("demo_i1", "Инструкция по обработке")
dm, fm = video_doc("material", mat, "Как открыть шприц", (20, 160, 40))
# 3.34: the videos of the cards are lessons of «База знаний» (published, «Вне клиники» as they were in 3.33)
check("3.34: the cards' videos became lessons open outside the clinic", api._kb.migrate() >= 0
      and A.one("SELECT COUNT(*) AS n FROM kb_lessons WHERE id IN (?, ?) AND outside=1 AND status='published'",
                ("KL-M" + dv, "KL-M" + dm))["n"] == 2)
# an «Инструкция» of the older kind — a photo of a page: it stays on the computers (the cloud takes MP4 and PDF)
from PIL import Image  # noqa: E402
import io  # noqa: E402
buf = io.BytesIO()
Image.new("RGB", (64, 48), (240, 240, 240)).save(buf, "JPEG")
fimg = api._files.add_stock_file("скан.jpg", buf.getvalue(), WHO)["id"]
api._stock.equipment_doc_add("demo_i2", "manual", "Скан инструкции", fimg, WHO)

h = ca._http()
n1 = ca._media(h)
check("pass 1: two files a sync (MEDIA_BATCH)", n1 == 2 and len(FAKE.objects) == 2 and FAKE.count("/v1/media_have") == 1,
      (n1, list(FAKE.objects)))
n2 = ca._media(h)
check("pass 2: the third", n2 == 1 and {f"t1/{fv}.mp4", f"t1/{fp}.pdf", f"t1/{fm}.mp4"} == set(FAKE.objects), list(FAKE.objects))
check("the photo of a page and the demo's documents without a file stay here", len(FAKE.objects) == 3
      and not any(fimg in p or "demo_f" in p for p in FAKE.objects))
vid = FAKE.objects.get(f"t1/{fv}.mp4") or {}
check("a video goes as video/mp4, with upsert", vid.get("type") == "video/mp4" and vid.get("upsert") == "true", vid.get("type"))
low = tmp / "low-check.mp4"
low.write_bytes(vid.get("data") or b"")
try:
    info = media.probe(low)
except ValueError as e:
    info = {"error": str(e)}
check("… made small by media.compress (a playable MP4, 480 px at most, the same 2 s)",
      info.get("w") and min(info["w"], info["h"]) <= 480 and abs(float(info.get("dur") or 0) - 2.0) < 0.6
      and vid.get("data", b"")[4:8] == b"ftyp", info)
pdf = FAKE.objects.get(f"t1/{fp}.pdf") or {}
check("a PDF goes as it is", pdf.get("data") == pdf_bytes and pdf.get("type") == "application/pdf", pdf.get("type"))
before = len(FAKE.calls)
check("a quiet sync asks the cloud nothing", ca._media(h) == 0 and len(FAKE.calls) == before, FAKE.calls[before:])

# a document deleted in the program, its lesson no longer «Вне клиники» (3.34): its copy goes
from knowledge import Me  # noqa: E402
api._stock.material_doc_delete(dm)
api._kb.outside_set(Me("boss", "Директор"), "KL-M" + dm, False)
check("«Вне клиники» off (and the document deleted): the copy is removed from the cloud", ca._media(h) == 0 and f"t1/{fm}.mp4" not in FAKE.objects
      and FAKE.count("/v1/media_forget") == 1, list(FAKE.objects))
before = len(FAKE.calls)
check("… once", ca._media(h) == 0 and len(FAKE.calls) == before, FAKE.calls[before:])

# the storage refuses a PUT: tried again later, not every minute
d4, f4, _ = pdf_doc("demo_i3", "Инструкция 4", b"%four")
FAKE.put_status = 500
check("a failed upload does not stop anything", ca._media(h) == 0 and f"t1/{f4}.pdf" not in FAKE.objects)
memo = json.loads(A.one("SELECT v FROM sync_state WHERE k='scloud_media'")["v"])
check("… it waits (MEDIA_RETRY)", f4 in memo["fail"] and memo["fail"][f4][1] == 1 and memo["fail"][f4][0] > time.time() + 500, memo["fail"])
FAKE.put_status = 200
before = len(FAKE.calls)
check("… not tried (nor asked about) again at once", ca._media(h) == 0 and len(FAKE.calls) == before, FAKE.calls[before:])
memo["fail"][f4][0] = 0
with A.tx() as c:
    c.execute("UPDATE sync_state SET v=? WHERE k='scloud_media'", (json.dumps(memo),))
check("… and goes when its time comes", ca._media(h) == 1 and f"t1/{f4}.pdf" in FAKE.objects
      and f4 not in json.loads(A.one("SELECT v FROM sync_state WHERE k='scloud_media'")["v"])["fail"])

# a file the cloud never takes: not tried again
d5, f5, _ = pdf_doc("demo_i3", "Инструкция 5", b"%five")
old_max = stock_cloud.MEDIA_MAX
stock_cloud.MEDIA_MAX = 10
ups = FAKE.count("/v1/media_up")
check("a file too big for the cloud stays here, quietly", ca._media(h) == 0 and FAKE.count("/v1/media_up") == ups
      and f5 in json.loads(A.one("SELECT v FROM sync_state WHERE k='scloud_media'")["v"])["skip"])
stock_cloud.MEDIA_MAX = old_max
before = len(FAKE.calls)
check("… and is not asked about again", ca._media(h) == 0 and len(FAKE.calls) == before, FAKE.calls[before:])

# a cloud before 3.33 (or without the bucket): half an hour later, not every minute; the sync is fine
d6, f6, _ = pdf_doc("demo_i4", "Инструкция 6", b"%six")
FAKE.refuse = stock_cloud.StockCloudError("Не найдено", 404)
r = ca.sync()
check("a cloud without the media paths: the sync is ok", r["ok"] and ca._media_pause > time.time() + 600, r)
before = FAKE.count("/v1/media_have")
check("… and it is not asked again at once", ca._media(h) == 0 and FAKE.count("/v1/media_have") == before)
FAKE.refuse = stock_cloud.StockCloudError("Нет связи с облаком склада", -1)
ca._media_pause = 0.0
check("no network: nothing, no pause (the next sync tries)", ca._media(h) == 0 and ca._media_pause == 0.0)
FAKE.refuse = None
r = ca.sync()
check("the sync sends what waits", r["ok"] and f"t1/{f6}.pdf" in FAKE.objects, (r, list(FAKE.objects)))

# a copy the cloud lost is sent again after the day's check
FAKE.objects.pop(f"t1/{fp}.pdf")
memo = json.loads(A.one("SELECT v FROM sync_state WHERE k='scloud_media'")["v"])
memo["checked"] = 0
with A.tx() as c:
    c.execute("UPDATE sync_state SET v=? WHERE k='scloud_media'", (json.dumps(memo),))
check("a lost copy goes again after the day's check", ca._media(h) == 1 and f"t1/{fp}.pdf" in FAKE.objects)
check("the memo is a «scloud_» key: another clinic's cloud starts without it (_connected)", "scloud_media" in [
    r["k"] for r in A.q("SELECT k FROM sync_state WHERE k LIKE 'scloud_%'")])

# ===================================================================== the edge function under Node (types stripped) --
NODE = shutil.which("node")


def run_edge(calls, objects=None):
    """Runs index.ts with a database of FAKE's rows and a storage of `objects` (path → size); the answers of `calls`."""
    src = TS.replace('import postgres from "npm:postgres@3.4.5";', "const postgres = (globalThis as any).__fakePostgres;")
    src = src.replace("constructor(msg: string, public code = 400) { super(msg); }",
                      "code: number; constructor(msg: string, code = 400) { super(msg); this.code = code; }")
    assert "__fakePostgres" in src and "this.code = code" in src, "index.ts changed: the harness cannot load it"
    work = Path(tempfile.mkdtemp())
    (work / "edge.mts").write_text(src, encoding="utf-8")
    (work / "run.mjs").write_text(HARNESS, encoding="utf-8")
    state = {"rows": [{"tbl": t, "k": k, "ver": r["ver"], "data": r["row"]} for (t, k), r in FAKE.rows.items() if r["row"] is not None],
             "objects": objects or {}, "calls": calls}
    (work / "state.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    p = subprocess.run([NODE, "--no-warnings", str(work / "run.mjs"), str(work / "state.json"), str(work / "edge.mts")],
                       capture_output=True, timeout=120, cwd=str(work))
    out = p.stdout.decode("utf-8", "replace")
    if p.returncode != 0 or not out.strip():
        raise RuntimeError(p.stderr.decode("utf-8", "replace")[-2000:])
    return json.loads(out.strip().splitlines()[-1])


HARNESS = r"""
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
const st = JSON.parse(readFileSync(process.argv[2], "utf8"));
const SB = "https://sb.test";
const env = { SUPABASE_URL: SB, SUPABASE_DB_URL: "postgres://fake", SUPABASE_SECRET_KEYS: JSON.stringify({ default: "sb_secret_test" }) };
let handler = null;
globalThis.Deno = { env: { get: (k) => env[k] }, serve: (h) => { handler = h; } };
const rows = new Map(st.rows.map((r) => [r.tbl + "\u0000" + r.k, r]));
const objects = new Map(Object.entries(st.objects));
const tenant = { id: "t1", name: "Тестовая", status: "active", tz_offset: 180, demo: false, seq: 0 };
let seq = 1, cur = null;
const ok = (x) => Promise.resolve(x);
function q(strings, ...v) {
  const s = strings.join("$");
  if (s.includes("from dd.origins")) return ok([]);
  if (s.includes("set last_seen")) return ok([]);
  if (s.includes("from dd.sessions s join dd.staff")) return ok([{ token_hash: "h", via: "pin", login: "ira",
    staff: { login: "ira", name: "Ирина Смирнова", role_title: "Медсестра", active: true, pin_hash: "pbkdf2$1$00$00", perms: cur.perms },
    tenant, device: { id: "ph1", login: null, pin_hash: null, revoked: false } }]);
  if (s.includes("from dd.devices d join dd.tenants t") && s.includes("'laptop'")) return ok([{ id: "d1", tenant }]);
  if (s.includes("insert into dd.ops")) return ok([{ id: v[1] }]);
  if (s.includes("dd.ops")) return ok([]);
  if (s.includes("select k, ver, data from dd.rows") && s.includes("k = any(")) {
    const t = v[1], keys = v[2];
    return ok(keys.map((k) => rows.get(t + "\u0000" + k)).filter((r) => r && r.data).map((r) => ({ k: r.k, ver: r.ver, data: r.data })));
  }
  if (s.includes("tbl = 'instrument_moves'"))
    return ok([...rows.values()].filter((r) => r.tbl === "instrument_moves" && r.data && r.data.equipment_id === v[1]).map((r) => ({ data: r.data })));
  if (s.includes("dd.write(")) {
    const items = v[3];
    for (const it of items) {
      const c = rows.get(it.t + "\u0000" + it.k);
      if ("expect" in it && (c ? c.ver : null) !== it.expect) return Promise.reject(new Error(`changed:${it.t}:${it.k}`));
    }
    for (const it of items) rows.set(it.t + "\u0000" + it.k, { tbl: it.t, k: it.k, ver: `w${seq++}`, data: it.row });
    cur.writes.push(...JSON.parse(JSON.stringify(items)));
    return ok([{ r: { written: [], seq } }]);
  }
  if (s.includes("dd.pull(")) return ok([{ r: { rows: [...rows.values()].map((r, i) => ({ t: r.tbl, k: r.k, row: r.data, seq: i + 1 })), seq: rows.size } }]);
  return Promise.reject(new Error("unexpected sql: " + s.replace(/\s+/g, " ").slice(0, 160)));
}
q.array = (x) => x;
q.json = (x) => x;
globalThis.__fakePostgres = () => q;
let calls = [];
globalThis.fetch = async (url, init = {}) => {
  const u = new URL(String(url)), m = String(init.method || "GET").toUpperCase(), body = typeof init.body === "string" ? init.body : "";
  calls.push({ m, path: u.pathname, headers: init.headers || {}, body });
  const j = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json" } });
  const p = u.pathname.replace(/^\/storage\/v1\//, "");
  if (u.origin !== SB) return j({ error: "wrong host" }, 500);
  if (m === "POST" && p === "object/list/dd-media") {
    const b = JSON.parse(body);
    const list = [...objects].filter(([k]) => k.startsWith(b.prefix)).map(([k, size]) => ({ name: k.slice(b.prefix.length), id: "o-" + k, metadata: { size } }));
    return j(list.slice(b.offset, b.offset + b.limit));
  }
  if (m === "POST" && p.startsWith("object/upload/sign/dd-media/"))
    return j({ url: `/object/upload/sign/dd-media/${p.slice(28)}?token=up-tok` });
  if (m === "POST" && p.startsWith("object/sign/dd-media/")) {
    const path = p.slice(21);
    return objects.has(path) ? j({ signedURL: `/object/sign/dd-media/${path}?token=get-tok` })
      : j({ statusCode: "404", error: "not_found", message: "Object not found" }, 400);
  }
  if (m === "DELETE" && p === "object/dd-media") {
    const gone = JSON.parse(body).prefixes.filter((x) => objects.delete(x));
    return j(gone.map((name) => ({ name })));
  }
  return j({ error: `unexpected ${m} ${p}` }, 500);
};
await import(pathToFileURL(process.argv[3]).href);
const out = [];
for (const c of st.calls) {
  if (c.seed) { for (const [k, v] of Object.entries(c.seed)) objects.set(k, v); out.push({}); continue; }
  cur = { perms: c.perms || [], writes: [] };
  calls = [];
  const lap = c.path.startsWith("/v1/");
  const res = await handler(new Request(SB + "/functions/v1/stock" + c.path, { method: "POST",
    headers: { "content-type": "application/json", ...(lap ? { "x-dd-token": "tok" } : { "x-dd-session": "ses" }) },
    body: JSON.stringify(c.body || {}) }));
  out.push({ status: res.status, body: await res.json(), writes: cur.writes, storage: calls });
}
console.log(JSON.stringify({ out, objects: Object.fromEntries(objects) }));
"""

if not NODE:
    print("stock cloud media 3.33: Node is not here — the edge function is checked as text only")
else:
    ca.sync()  # the cloud has A's rows: the instruments, the sets, their moves and the documents of the cards
    EQ, SR, SV = ["equipment"], ["sterilization"], ["stock_view"]
    op_n = [0]

    def op(kind, perms, **f):
        op_n[0] += 1
        return {"path": "/p/op", "perms": perms, "body": {"op": f"ins333op{op_n[0]:04d}", "kind": kind, **f}}

    objects = {p: len(o["data"]) for p, o in FAKE.objects.items()}
    bal = api._ins.balances()
    top_i1 = max(bal["demo_i1"], key=bal["demo_i1"].get)  # the place that has most of them (12 of 24)
    at_i7 = max(bal["demo_i7"], key=bal["demo_i7"].get)
    have_i5 = sum(bal["demo_i5"].values())
    calls = [
        op("instrument_writeoff", EQ, id="demo_i1", qty=1, reason="Затупился"),                       # 0
        op("set_mark", SV + SR, id="demo_n1", state="processing", note="после   приёма"),             # 1
        op("set_missing", SR, id="demo_n2", note="нет зонда"),                                         # 2
        op("instrument_writeoff", EQ, id="demo_i7", qty=2, **{"from": at_i7}, reason="Сломан"),       # 3
        op("instrument_writeoff", SV + ["stock_ops"] + SR, id="demo_i1", qty=1),                       # 4: no «Оборудование»
        op("set_mark", SV, id="demo_n1", state="in_use"),                                              # 5: no right
        op("set_mark", SR, id="demo_n4", state="sterile"),                                             # 6: not by hand
        op("instrument_writeoff", EQ, id="demo_i5", qty=999),                                          # 7: more than there is
        op("instrument_writeoff", EQ, id="demo_n1", qty=1),                                            # 8: a set
        op("set_mark", EQ, id="demo_i1", state="processing"),                                          # 9: an instrument
        op("set_missing", EQ, id="demo_n2", note="   "),                                               # 10: say what
        op("instrument_writeoff", EQ, id="demo_i6", qty=1, **{"from": "nowhere"}),                     # 11
        {"path": "/p/me", "perms": SR},                                                                # 12
        {"path": "/p/me", "perms": SV},                                                                # 13
        {"path": "/p/pull", "perms": SV, "body": {"since": 0}},                                        # 14
        {"path": "/p/pull", "perms": ["tasks_assign"], "body": {"since": 0}},                          # 15
        {"path": "/p/media", "perms": SV, "body": {"owner": "equipment", "doc": dv}},                  # 16
        {"path": "/p/media", "perms": ["stock_request"], "body": {"owner": "equipment", "doc": dp}},   # 17
        {"path": "/p/media", "perms": SV, "body": {"owner": "equipment", "doc": "demo_ed0"}},          # 18: not sent
        {"path": "/p/media", "perms": ["tasks_assign"], "body": {"owner": "equipment", "doc": dv}},    # 19
        {"path": "/p/media", "perms": SV, "body": {"owner": "material", "doc": dm}},                   # 20: deleted
        {"path": "/p/media_begin", "perms": EQ, "body": {"owner": "equipment", "oid": "demo_i1", "name": "a.mp4", "size": 9}},  # 21
        {"path": "/p/media_pdf", "perms": EQ, "body": {}},                                             # 22
        {"path": "/v1/media_have", "body": {"ids": [fv, fp, "F-none", "../x"]}},                       # 23
        {"path": "/v1/media_up", "body": {"file_id": "F-new1", "ext": "mp4", "size": 5_000_000}},      # 24
        {"path": "/v1/media_up", "body": {"file_id": "F-new1", "ext": "mp4", "size": 25 * 1024 * 1024}},  # 25
        {"path": "/v1/media_up", "body": {"file_id": "F-new1", "ext": "mov", "size": 1000}},           # 26
        {"path": "/v1/media_up", "body": {"file_id": "../etc", "ext": "pdf", "size": 1000}},           # 27
        {"path": "/v1/media_forget", "body": {"ids": [fv]}},                                           # 28
        {"seed": {"t1/F-big.mp4": 999_000_000}},                                                       # 29
        {"path": "/v1/media_up", "body": {"file_id": "F-new2", "ext": "pdf", "size": 2_000_000}},      # 30: no room
        {"path": "/p/media", "perms": SV, "body": {"owner": "equipment", "doc": dv}},                  # 31: forgotten
    ]
    try:
        res = run_edge(calls, objects)
        o = res["out"]
    except Exception as e:  # noqa: BLE001
        o = None
        check("the edge function runs under Node", False, e)
    if o:
        st = lambda i: (o[i]["status"], o[i]["body"].get("error") or o[i]["body"].get("message"))  # noqa: E731
        check("«Сломан или затупился»: written off", o[0]["status"] == 200 and o[0]["body"]["message"] == "Списано 1 шт", st(0))
        check("«Отправить на стерилизацию»", o[1]["status"] == 200 and o[1]["body"]["state"] == "processing"
              and o[1]["body"]["message"] == "Набор отправлен на стерилизацию", st(1))
        check("«Не хватает инструмента» — the sterilization's right is enough", o[2]["status"] == 200, st(2))
        check("a write-off from a place said", o[3]["status"] == 200 and o[3]["body"]["total"] == sum(bal["demo_i7"].values()) - 2, st(3))
        check("a write-off without «Оборудование» is refused", o[4]["status"] == 403, st(4))
        check("a set without «Оборудование» or the sterilization's right is refused", o[5]["status"] == 403, st(5))
        check("«стерилен» is not set by hand", st(6) == (400, "Неизвестное состояние набора"), st(6))
        check("more than there is", st(7) == (400, f"Там только {have_i5} шт"), st(7))
        check("a set is not an instrument", st(8) == (404, "Инструмент не найден"), st(8))
        check("an instrument is not a set", st(9) == (404, "Набор не найден"), st(9))
        check("«Не хватает инструмента» says what", st(10) == (400, "Напишите, какого инструмента не хватает"), st(10))
        check("a place that is not there", st(11) == (400, "Такого места нет в «Местах хранения»"), st(11))
        check("refusals write nothing", not any(o[i]["writes"] for i in range(4, 12)))
        check("me(): `sets` with the sterilization's right", o[12]["body"]["user"]["can"]["sets"] is True
              and o[13]["body"]["user"]["can"]["sets"] is False, (o[12]["body"], o[13]["body"]))
        pulled = lambda i: {x["t"] for x in o[i]["body"].get("rows") or []}  # noqa: E731
        check("/p/pull: instrument_moves to whoever sees the equipment, not to others",
              "instrument_moves" in pulled(14) and "instrument_moves" not in pulled(15), (pulled(14), pulled(15)))
        b16 = o[16]["body"]
        check("/p/media: a video by a signed URL of an hour", o[16]["status"] == 200 and b16["video"] is True and b16["mime"] == "video/mp4"
              and b16["url"] == f"https://sb.test/storage/v1/object/sign/dd-media/t1/{fv}.mp4?token=get-tok" and b16["title"] == "Обработка зеркала"
              and b16["dur"] == 2 and b16["id"] == dv and any('"expiresIn":3600' in s["body"] for s in o[16]["storage"]), (b16, o[16]["storage"]))
        b17 = o[17]["body"]
        check("/p/media: an instruction (the doctor's right is enough)", o[17]["status"] == 200 and b17["video"] is False
              and b17["mime"] == "application/pdf" and b17["pages"] == 2 and b17["url"].endswith(f"/t1/{fp}.pdf?token=get-tok"), b17)
        check("/p/media: not sent yet — 409 and the words", st(18) == (409, "Видео ещё не загружено в облако — откройте его в Wi-Fi клиники"), st(18))
        check("/p/media: no right", o[19]["status"] == 403, st(19))
        check("/p/media: a deleted document", o[20]["status"] == 404, st(20))
        check("uploads of a phone: the clinic's Wi-Fi only", st(21) == (400, "Видео загружают в Wi-Fi клиники")
              and st(22) == (400, "Видео загружают в Wi-Fi клиники"), (st(21), st(22)))
        check("/v1/media_have: which are there", o[23]["status"] == 200 and sorted(o[23]["body"]["have"]) == sorted([fv, fp]), o[23]["body"])
        b24, s24 = o[24]["body"], o[24]["storage"]
        check("/v1/media_up: a signed upload URL (upsert)", o[24]["status"] == 200
              and b24["url"] == "https://sb.test/storage/v1/object/upload/sign/dd-media/t1/F-new1.mp4?token=up-tok" and b24["token"] == "up-tok"
              and b24["mime"] == "video/mp4" and any(s["path"].endswith("/object/upload/sign/dd-media/t1/F-new1.mp4")
                                                    and s["headers"].get("x-upsert") == "true" for s in s24), (b24, s24))
        check("/v1/media_up: more than 20 MB", o[25]["status"] == 413, st(25))
        check("/v1/media_up: MP4 or PDF only", o[26]["status"] == 400, st(26))
        check("/v1/media_up: a file id only", st(27) == (400, "Неверный файл"), st(27))
        check("/v1/media_forget", o[28]["status"] == 200 and o[28]["body"]["done"] == 1 and f"t1/{fv}.mp4" not in res["objects"], o[28]["body"])
        check("/v1/media_up: the clinic's room (1 GB, 3.34)", o[30]["status"] == 507, st(30))
        check("/p/media: forgotten — 409", o[31]["status"] == 409, st(31))

        # the rows the cloud wrote come down to A; B does the same in the program: the same result
        for i in (0, 1, 2, 3):
            FAKE.phone_write("pph1", o[i]["writes"])
        r = ca.sync()
        check("A takes the phone's rows", r["ok"] and r["pulled"] >= 7, r)
        ins_b = api_b._ins
        ins_b.writeoff({"id": "demo_i1", "qty": 1, "reason": "Затупился"}, "Ирина Смирнова")
        ins_b.set_mark("demo_n1", "processing", "Ирина Смирнова", "после приёма")
        ins_b.set_note_missing("demo_n2", "нет зонда", "Ирина Смирнова")
        ins_b.writeoff({"id": "demo_i7", "qty": 2, "from": at_i7, "reason": "Сломан"}, "Ирина Смирнова")
        ins_a = api._ins
        check("the balances by place are the program's", ins_a.balances() == ins_b.balances(), (ins_a.balances().get("demo_i1"), ins_b.balances().get("demo_i1")))
        q = "SELECT id, qty, set_state, sterile_until FROM equipment WHERE id IN ('demo_i1','demo_i7','demo_n1','demo_n2') ORDER BY id"
        check("the totals and the set's state are the program's", A.q(q) == B.q(q), (A.q(q), B.q(q)))
        ev = "SELECT kind, text, user_name, cost FROM equipment_events WHERE equipment_id=? AND user_name='Ирина Смирнова'"
        for eid in ("demo_i1", "demo_i7", "demo_n1", "demo_n2"):
            check(f"the line of the history of {eid} is the program's", A.q(ev, (eid,)) == B.q(ev, (eid,)) and len(A.q(ev, (eid,))) == 1,
                  (A.q(ev, (eid,)), B.q(ev, (eid,))))
        mv = A.one("SELECT * FROM instrument_moves WHERE equipment_id='demo_i1' AND kind='writeoff' AND user_name='Ирина Смирнова'")
        check("the move: from the place that has most, today, the phone's person",
              mv and mv["from_loc"] == top_i1 and mv["qty"] == 1 and mv["reason"] == "Затупился" and mv["id"].startswith("IM-")
              and len(mv["at"]) == 10, mv)
        check("the card of the instrument shows it", next(p["qty"] for p in ins_a.card("demo_i1")["places"] if p["id"] == top_i1)
              == bal["demo_i1"][top_i1] - 1)

print(f"stock cloud media 3.33: {OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
SRV.shutdown()
sys.exit(1 if FAIL else 0)
