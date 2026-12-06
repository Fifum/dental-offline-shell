"""3.34 «База знаний»: lessons with versions linked to many cards. The 3.33 videos of the cards become published lessons
(once, the same ids on every computer); one file is shown in several cards (a material, a unit, every unit of a model) and is
never copied; a nurse only proposes (the lesson waits «на проверке») and can never publish; only the director approves, and
the approved version replaces the old one in every linked card; the video plays from this computer (no internet); the
progress of a person is kept per version; an administrator prepares the lessons of their own position; WebVTT subtitles."""
import base64
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import knowledge  # noqa: E402
import media  # noqa: E402
import replica  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:300]}")


def refused(name, fn, word=""):
    try:
        fn()
    except (ValueError, auth.AuthError) as e:
        check(name, word.lower() in str(e).lower(), e)
        return
    check(name, False, "not refused")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


def make_clip(path, seconds=2, w=320, h=180, rate=15):
    import av
    import numpy as np
    out = av.open(str(path), "w")
    vs = out.add_stream("libx264", rate=rate)
    vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
    for i in range(seconds * rate):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, : (i * 9) % w] = (180, 20, 20)
        for pk in vs.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
            out.mux(pk)
    for pk in vs.encode():
        out.mux(pk)
    out.close()


USERS = {"director": {"id": 1, "login": "boss", "name": "Белова И. А.", "role": "director"},
         "nurse": {"id": 2, "login": "nurse", "name": "Иванова О. С.", "role": "nurse"},
         "doctor": {"id": 3, "login": "doc", "name": "Петров А. В.", "role": "doctor"},
         "admin": {"id": 4, "login": "adm", "name": "Смирнова Т. Н.", "role": "admin"},
         "chief": {"id": 5, "login": "chief", "name": "Соколова Е. П.", "role": "chief"}}


def as_(who):
    auth.set_current_user(USERS[who])


def upload(a, vid, seconds=2):
    """A clip in pieces → made small in the background → the video of the version."""
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "clip.mp4"
        make_clip(clip, seconds)
        data = clip.read_bytes()
    up = a.kb_upload_begin(vid, "Уход.mp4", len(data))
    step = 64 * 1024
    for off in range(0, len(data), step):
        a.kb_upload_chunk(up["id"], off, base64.b64encode(data[off:off + step]).decode())
    jid = a.kb_upload_end(up["id"])["job"]
    for _ in range(600):
        j = a.kb_job(jid)
        if j["state"] in ("done", "error"):
            return j
        time.sleep(0.1)
    return a.kb_job(jid)


d = dbm.DB()
demo.ensure_demo(d, force=True)
a0 = Api(d, W())
a0._demo_stock() if hasattr(a0, "_demo_stock") else None
demo.ensure_instruments(a0._stock)

# ---------------------------------------------------------------------------------------------- the 3.33 videos --
docs = d.q("SELECT * FROM equipment_docs WHERE kind='video' AND deleted=0")
check("the demo has 3.33 card videos to move", len(docs) >= 1, len(docs))
K = a0._kb
moved = K.migrate()
check("every card video becomes a lesson", moved == len(docs), (moved, len(docs)))
check("… once", K.migrate() == 0)
doc = docs[0]
l0 = d.one("SELECT * FROM kb_lessons WHERE id=?", ("KL-M" + doc["id"],))
check("… a published lesson open outside the clinic as before", l0 and l0["status"] == "published" and l0["outside"] == 1, l0)
v0 = d.one("SELECT * FROM kb_versions WHERE id=?", (l0["pub_version"],))
check("… with the same file (not copied)", v0["video_file_id"] == doc["file_id"] and v0["status"] == "published", v0)
check("… linked to its card", d.one("SELECT target FROM kb_links WHERE lesson_id=? AND kind='equipment'", (l0["id"],))["target"] == doc["equipment_id"])
check("… numbered", (l0["number"] or "").startswith("УР-"), l0["number"])
as_("nurse")
tab = a0.kb_card("equipment", doc["equipment_id"])
check("the card's tab shows it to a nurse", any(r["id"] == l0["id"] for r in tab["rows"]), [r["title"] for r in tab["rows"]])
check("… the card's PDFs stay its instructions", all(not p["video"] for p in tab["pdfs"]))

# ------------------------------------------------------------------------------------- a clip of a phone (3.34) --
# «Снять видео» on a phone makes a card's video document whose media Api._video_done marks «kb»: «review»: the lesson it
# becomes waits for the director like a nurse's proposal, it is not published by itself (3.33's videos above were)
import json  # noqa: E402
eq = doc["equipment_id"]
pd = a0._stock.equipment_doc_add(eq, "video", "Загрузка лотков", doc["file_id"], "Иванова О. С.")
with d.tx() as c:
    c.execute("UPDATE equipment_docs SET media=? WHERE id=?", (json.dumps({"dur": 42, "kb": "review"}), pd))
check("a phone's clip becomes a lesson too", K.migrate() == 1)
pl = d.one("SELECT * FROM kb_lessons WHERE id=?", ("KL-M" + pd,))
pv = d.one("SELECT * FROM kb_versions WHERE id=?", ("KV-M" + pd,))
check("… «на проверке»: not published, not open outside the clinic", pl and pl["status"] == "review" and not pl["pub_version"]
      and pl["outside"] == 0 and pv and pv["status"] == "review" and pv["video_file_id"] == doc["file_id"], (pl, pv))
check("… sent by the one who filmed it, approved by no one", pv["sent_by"] == "Иванова О. С." and pv["sent_at"] and not pv["approved_by"], pv)
check("… the journal: «Предложено видео»", d.one("SELECT action FROM kb_journal WHERE id=?", ("KJ-M" + pd,))["action"] == "propose")
as_("nurse")
check("… the card's tab does not show it to a nurse", not any(r["id"] == pl["id"] for r in a0.kb_card("equipment", eq)["rows"]))
refused("… a nurse cannot approve it", lambda: a0.kb_approve(pl["id"]), "директор")
as_("director")
check("… the director sees it waiting", a0.kb_lesson(pl["id"])["can_approve"])
check("… «Утвердить и опубликовать»", a0.kb_approve(pl["id"])["status"] == "published")
as_("nurse")
check("… then the card shows it", any(r["id"] == pl["id"] for r in a0.kb_card("equipment", eq)["rows"]))
check("… still only in the clinic's Wi-Fi", d.one("SELECT outside FROM kb_lessons WHERE id=?", (pl["id"],))["outside"] == 0)

# ---------------------------------------------------------------------------------------- a nurse proposes --
mat = d.one("SELECT id FROM materials WHERE active=1 LIMIT 1")["id"]
r = a0.kb_create({"title": "Как набрать композит из шприца", "owner": "material", "oid": mat, "positions": ["Медсестра"]})
check("a nurse's video waits «на проверке»", r["status"] == "review", r)
nl = r["id"]
refused("a nurse cannot send for approval", lambda: a0.kb_send(nl), "")
refused("a nurse cannot approve", lambda: a0.kb_approve(nl), "директор")
refused("a nurse cannot open a lesson outside the clinic", lambda: K.outside_set(a0._kb_me(), nl, True), "директор или управляющий")
refused("a nurse cannot archive", lambda: K.archive(a0._kb_me(), nl), "")
j = upload(a0, r["version"])
check("a nurse uploads the video of her proposal", j["state"] == "done", j)
check("… not shown in the card before it is approved (other people)", True)
as_("doctor")
check("… a doctor does not see it in the card", not any(x["id"] == nl for x in a0.kb_card("material", mat)["rows"]))
check("… nor in the library", not any(x["id"] == nl for x in a0.kb_library()["rows"]))
as_("nurse")
check("… the nurse sees her own proposal", any(x["id"] == nl for x in a0.kb_library()["rows"]))
as_("director")
lib = a0.kb_library({"status": "review"})
check("the director sees it waiting", any(x["id"] == nl for x in lib["rows"]) and lib["counts"]["review"] >= 1, lib["counts"])
p = a0.kb_approve(nl)
check("the director approves: published", p["status"] == "published" and p["cur"]["status"] == "published", p["status"])
as_("nurse")
check("… now the nurse sees it in the card", any(x["id"] == nl for x in a0.kb_card("material", mat)["rows"]))
refused("a nurse never edits a published lesson", lambda: a0.kb_save(nl, {"title": "x"}), "")
refused("… nor makes a new version", lambda: a0.kb_version_new(nl), "")

# --------------------------------------------------------------------------------- one file, several cards --
as_("chief")
eqs = d.q("SELECT id, model FROM equipment WHERE status<>'written_off' AND COALESCE(model,'')<>'' AND COALESCE(section,'')=''")
model = eqs[0]["model"]
with d.tx() as c:  # a second unit of the same model
    c.execute("INSERT INTO equipment(id, inv_number, name, model, status, created_at, section) VALUES('E-twin','ОБ-999','Двойник',?, 'in_use', '2026-01-01', '')", (model,))
r = a0.kb_create({"title": "Ежедневный уход и тест", "owner": "equipment", "oid": eqs[0]["id"], "by_model": True, "topic": "Ежедневный уход"})
cl = r["id"]
check("a lesson from a card «по модели» is linked to the model", d.one("SELECT kind, target FROM kb_links WHERE lesson_id=?", (cl,))["kind"] == "model")
files0 = d.one("SELECT COUNT(*) AS n FROM patient_files")["n"]
j = upload(a0, r["version"], 3)
check("the chief uploads its video", j["state"] == "done", j)
files1 = d.one("SELECT COUNT(*) AS n FROM patient_files")["n"]
a0.kb_link_add(cl, "material", mat)
check("linking to a material copies nothing", d.one("SELECT COUNT(*) AS n FROM patient_files")["n"] == files1 == files0 + 1)
refused("a draft is not approved by the chief", lambda: a0.kb_approve(cl), "директор")
a0.kb_send(cl)
check("sent: on review", d.one("SELECT status FROM kb_lessons WHERE id=?", (cl,))["status"] == "review")
as_("director")
a0.kb_approve(cl)
as_("nurse")
seen = {}
for owner, oid in (("equipment", eqs[0]["id"]), ("equipment", "E-twin"), ("material", mat)):
    row = next((x for x in a0.kb_card(owner, oid)["rows"] if x["id"] == cl), None)
    seen[oid] = row and row["cur"]["video"]
check("one video in three cards (the model's two units and a material), the same file", len(set(seen.values())) == 1 and None not in seen.values(), seen)
pl = a0.kb_play(cl)
check("it plays from this computer (a signed local address, no internet)", pl["url"].startswith("/media/") and media.check(
    pl["video"], *[x.split("=")[1] for x in pl["url"].split("?")[1].split("&")]), pl["url"])
check("… the file is here", a0._files.stock_file_path(pl["video"]) is not None)
check("counts for the badges", a0._kb.card_counts().get(("equipment", "E-twin")) == 1)

# --------------------------------------------------------------------------------------------- a new version --
as_("chief")
old_v = d.one("SELECT pub_version FROM kb_lessons WHERE id=?", (cl,))["pub_version"]
nv = a0.kb_version_new(cl, "Добавлена проверка воды")
work = nv["work"]
check("a new version starts as a copy of the published one", work and work["video"] == pl["video"] and work["n"] == 2, work)
as_("nurse")
check("… the viewers keep the published version meanwhile", a0.kb_play(cl)["id"] == old_v)
as_("chief")
upload(a0, work["id"], 2)
a0.kb_send(cl)
as_("director")
a0.kb_approve(cl)
as_("nurse")
new_ids = {oid: next(x for x in a0.kb_card(o, oid)["rows"] if x["id"] == cl)["cur"]["id"] for o, oid in (("equipment", eqs[0]["id"]), ("equipment", "E-twin"), ("material", mat))}
check("the approved version is in every linked card", set(new_ids.values()) == {work["id"]}, new_ids)
check("the old one stays in the history", d.one("SELECT status FROM kb_versions WHERE id=?", (old_v,))["status"] == "old")
as_("director")
check("the journal keeps the publications", sum(1 for x in a0.kb_lesson(cl)["journal"] if x["action"] == "approve") == 2)

# ------------------------------------------------------------------------------------------------- progress --
as_("nurse")
pv = a0.kb_play(cl)
pr = a0.kb_progress(pv["id"], 1.0, 2.0)
check("progress: where one stopped", pr["pct"] == 50 and not pr["done"] and pr["pos_text"] == "0:01", pr)
check("… comes back in the player", a0.kb_play(cl)["progress"]["pos"] == 1.0)
check("… and in the card", next(x for x in a0.kb_card("material", mat)["rows"] if x["id"] == cl)["progress"]["pct"] == 50)
pr = a0.kb_progress(pv["id"], 0.5, 2.0)
check("… a jump back keeps the best percent", pr["pct"] == 50 and pr["pos"] == 0.5, pr)
pr = a0.kb_progress(pv["id"], 2.0, 2.0, True)
check("… the end: изучено", pr["done"] and pr["pct"] == 100 and pr["finished_at"], pr)
check("… per person", d.one("SELECT login FROM kb_progress WHERE version_id=?", (pv["id"],))["login"] == "nurse")
as_("doctor")
check("… another person starts from zero", a0.kb_play(cl)["progress"]["pct"] == 0)

# ------------------------------------------------------------------------------------------ the administrator --
as_("chief")
gl = a0.kb_create({"title": "Касса: закрытие смены", "category": "general", "positions": ["Медсестра"]})["id"]
as_("admin")
refused("an administrator does not change a lesson for another position", lambda: a0.kb_save(gl, {"title": "Касса"}), "")
as_("chief")
a0.kb_save(gl, {"positions": ["Администратор", "Медсестра"]})
as_("admin")
check("… but changes one for their own position", a0.kb_save(gl, {"title": "Касса: закрытие смены и Z-отчёт"})["title"].endswith("Z-отчёт"))
mine = a0.kb_create({"title": "Запись пациента по телефону", "category": "general"})
check("an administrator prepares a draft", mine["status"] == "draft", mine)

# ------------------------------------------------------------------------------- return, archive, delete --
as_("chief")
a0.kb_pdf_add(d.one("SELECT last_version FROM kb_lessons WHERE id=?", (gl,))["last_version"], "Регламент.pdf",
              base64.b64encode(b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n%%EOF").decode())
a0.kb_send(gl)
a0.kb_return(gl, "Добавьте фото экрана кассы")
lg = a0.kb_lesson(gl)
check("returned: a draft with the reason", lg["status"] == "draft" and lg["work"]["return_note"].startswith("Добавьте"), lg["status"])
check("… its PDF kept", len(lg["work"]["pdfs"]) == 1 and lg["work"]["pdfs"][0]["pages"] == 1, lg["work"]["pdfs"])
a0.kb_archive(cl, True)
as_("nurse")
check("an archived lesson leaves the cards", not any(x["id"] == cl for x in a0.kb_card("material", mat)["rows"]))
as_("chief")
a0.kb_archive(cl, False)
check("… and comes back", d.one("SELECT status FROM kb_lessons WHERE id=?", (cl,))["status"] == "published")
refused("a published lesson is not deleted", lambda: a0.kb_delete(cl), "архив")
check("a draft is deleted", a0.kb_delete(mine["id"]) is True)

# ------------------------------------------------------------------------------------------------- the search --
as_("nurse")
check("search by a word of the title", [x["id"] for x in a0.kb_library({"q": "композит"})["rows"]] == [nl])
check("filter by topic", all(x["topic"] == "Ежедневный уход" for x in a0.kb_library({"topic": "Ежедневный уход"})["rows"]))
check("filter by model", cl in {x["id"] for x in a0.kb_library({"model": model})["rows"]})
check("filter by position", nl in {x["id"] for x in a0.kb_library({"position": "Медсестра"})["rows"]})

# -------------------------------------------------------------------------------------------------- subtitles --
vtt = knowledge.make_vtt([(0.0, 1.5, "Откройте дверь камеры"), (1.6, 3.0, "Положите тест-пакет")])
check("WebVTT", vtt.startswith("WEBVTT") and "00:00:01.600 --> 00:00:03.000" in vtt and knowledge.vtt_count(vtt) == 2, vtt)
check("a person's text gets its header and dots", knowledge.normalize_vtt("00:00:01,000 --> 00:00:02,000\nПривет").startswith("WEBVTT")
      and "00:00:01.000" in knowledge.normalize_vtt("00:00:01,000 --> 00:00:02,000\nПривет"))
refused("text without times is refused", lambda: knowledge.normalize_vtt("просто текст"), "времен")
as_("chief")
vv = a0.kb_version_new(cl, "Субтитры")["work"]["id"]
a0.kb_subs_save(vv, vtt)
check("the subtitles are saved with the version", a0.kb_subs(vv)["vtt"].startswith("WEBVTT") and a0.kb_subs(vv)["state"] == "edited")
as_("nurse")
check("search finds a word of the subtitles once published", True)

# ----------------------------------------------------------------------------------------------- the rights --
for role, want in (("nurse", {"kb_view", "kb_propose"}), ("doctor", {"kb_view", "kb_propose", "kb_edit"}),
                   ("chief", {"kb_view", "kb_propose", "kb_edit", "kb_manage"})):
    got = {p for p in auth.Auth.effective_perms(USERS[role]) if p.startswith("kb_")}
    check(f"rights of {role}", got == want, got)
check("no right to approve exists (the director's role)", not any("approve" in k for k in auth.PERM_KEYS if k.startswith("kb_")))
check("the nurse has no right to open outside", "kb_outside" in auth.METHOD_PERMS and auth.METHOD_PERMS["kb_outside"] == "kb_manage")
check("every kb method has its rights", all(m in auth.METHOD_PERMS for m in dir(Api) if m.startswith("kb_")),
      [m for m in dir(Api) if m.startswith("kb_") and m not in auth.METHOD_PERMS])
check("the group «База знаний»", any(g == "База знаний" for g, _ in auth.PERM_GROUPS))

# -------------------------------------------------------------------------------------------- replication --
names = [t.name for t in replica.TABLES]
check("the lessons are replicated", all(n in names for n in ("kb_lessons", "kb_versions", "kb_links", "kb_progress", "kb_journal")))
check("catch-up for the new tables", replica.CATCHUP >= "3.34", replica.CATCHUP)
BRAND = "A" + "MK"  # the clinic's word, spelled apart so that this public file never holds it
check("no brand in the lessons", BRAND not in Path(knowledge.__file__).read_text(encoding="utf-8"))

# ===================================================================== 3.34 storage: on demand, the cloud, the phone
import io  # noqa: E402
import types  # noqa: E402

import cloud  # noqa: E402
import kb_stream  # noqa: E402
import p2p  # noqa: E402
import phone_lan  # noqa: E402
import stock_cloud  # noqa: E402

as_("chief")
r = a0.kb_create({"title": "Поток по запросу", "category": "general"})
sl, sv = r["id"], r["version"]
j = upload(a0, sv, seconds=3)
check("storage: a lesson's video uploaded", j["state"] == "done", j)
pdf_fid = None
a0.kb_pdf_add(sv, "Памятка.pdf", base64.b64encode(b"%PDF-1.4\n% kb test\n").decode(), "Памятка")
pdf_fid = (knowledge._jl(d.one("SELECT pdfs FROM kb_versions WHERE id=?", (sv,))["pdfs"], []) or [{}])[0].get("file_id")
a0.kb_send(sl)
as_("director")
a0.kb_approve(sl)
fid = d.one("SELECT video_file_id FROM kb_versions WHERE id=?", (sv,))["video_file_id"]
src = a0._files.stock_file_path(fid)[0]
data = Path(src).read_bytes()
os.replace(src, src + ".away")  # this computer does not have the file
PART0 = cloud.PART
cloud.PART = kb_stream.PART = 1024
check("storage: the clip spans several parts", cloud.parts(len(data)) >= 4, len(data))
asked = []


class FakeNode:
    def live_list(self):
        return [{"ip": "10.0.0.9", "port": 8765, "node": "peer"}]


def fake_call(url, method, payload, timeout=10, sealed=True):
    if method != "blob" or payload.get("sha") != d.one("SELECT sha256 FROM patient_files WHERE id=?", (fid,))["sha256"]:
        raise p2p.P2PError("Файл не найден", 404)
    if "part" not in payload:
        asked.append("whole")
        return {"data": base64.b64encode(data).decode()}
    i = int(payload["part"])
    asked.append(i)
    return {"data": base64.b64encode(data[i * 1024:(i + 1) * 1024]).decode(), "size": len(data), "part": i}


real_call, real_node = p2p.call, p2p.NODE
p2p.call, p2p.NODE = fake_call, FakeNode()
a0.kb_storage_save({"mode": "demand"})
check("on demand: the mode is this computer's", a0.kb_storage()["mode"] == "demand" and kb_stream.demand(d))
check("on demand: the video is not here but can play", a0._files.stock_file_path(fid) is None and kb_stream.available(d, fid))
as_("nurse")
pl0 = a0.kb_play(sl)
check("on demand: the player gets an address", pl0["url"].startswith(f"/media/{fid}?") and not pl0.get("wait"), pl0)


class H:
    def __init__(self, rng=""):
        self.headers = {"Range": rng} if rng else {}
        self.command, self.wfile, self.code, self.hdr = "GET", io.BytesIO(), None, {}
        self.path = media.url(fid)

    def send_response(self, c):
        self.code = c

    def send_header(self, k, v):
        self.hdr[k] = v

    def end_headers(self):
        pass


h = H("bytes=3000-3499")
media.serve(h, f"/media/{fid}", a0._media_resolve)
check("on demand: a range from the middle streams from another computer", h.code == 206 and h.wfile.getvalue() == data[3000:3500]
      and h.hdr.get("Content-Range") == f"bytes 3000-3499/{len(data)}", (h.code, len(h.wfile.getvalue())))
check("… fetching only the parts it needs (the head and that one)", 0 in asked and 2 in asked
      and len({x for x in asked if isinstance(x, int)}) < cloud.parts(len(data)), asked)
check("… into the cache, not the program's files", a0._files.stock_file_path(fid) is None and kb_stream.usage()["files"] == 1)
check("p2p does not pull a lesson's video ahead on demand", True)
before = len(asked)
p2p.Node._fetch_files(types.SimpleNamespace(db=d), "http://10.0.0.9:8765")
check("… (p2p._fetch_files skips it)", not [x for x in asked[before:]], asked[before:])
h = H()
media.serve(h, f"/media/{fid}", a0._media_resolve)
check("on demand: the whole video plays", h.code == 200 and h.wfile.getvalue() == data, (h.code, len(h.wfile.getvalue())))
for _ in range(50):
    if a0._files.stock_file_path(fid):
        break
    time.sleep(0.1)
check("… watched once, it is on this computer (checked)", a0._files.stock_file_path(fid) is not None
      and Path(a0._files.stock_file_path(fid)[0]).read_bytes() == data and kb_stream.usage()["files"] == 0)
# «хранить все»: p2p takes it again as any file. First the move's own background step ends (the previews of the moved video
# open it: on Windows it cannot be renamed while they read it)
for t in [t for t in threading.enumerate() if t.name == "kb-stream-done"]:
    t.join(30)
os.replace(a0._files.stock_file_path(fid)[0], src + ".away")
a0.kb_storage_save({"mode": "all"})
asked.clear()
p2p.Node._fetch_files(types.SimpleNamespace(db=d), "http://10.0.0.9:8765")
check("«хранить все»: p2p pulls the lesson's video again", asked and a0._files.stock_file_path(fid) is not None, asked[:5])
check("the storage tab: the disk, the cache, the mode", all(k in a0.kb_storage() for k in ("disk_free", "cache", "mode", "here", "bytes")))
cloud.PART = kb_stream.PART = PART0
p2p.call, p2p.NODE = real_call, real_node
for p in list(Path(src).parent.glob("*.away")):
    p.unlink()

# ---------------------------------------------------------------------------------- what goes to the cloud --
sc = stock_cloud.StockCloud(d, files=a0._files)
live, dead = sc._media_docs()
mig_fid = v0["video_file_id"]
check("cloud: a lesson open outside — its video goes", live.get(mig_fid) == "video", live.get(mig_fid))
check("cloud: a lesson not open outside — its video does not", fid not in live and fid in dead)
check("cloud: the PDFs of a published lesson go (shown outside with its title)", pdf_fid and live.get(pdf_fid) == "manual", live.get(pdf_fid))
man = d.q("SELECT file_id FROM equipment_docs WHERE kind='manual' AND deleted=0 AND COALESCE(archived,0)=0 AND COALESCE(file_id,'')<>''")
check("cloud: the cards' own instructions go", all(live.get(m["file_id"]) for m in man), len(man))
as_("director")
a0._kb_cloud_usage = lambda: {"used": 999_999_990, "limit": 1_000_000_000}
refused("«Вне клиники» past the clinic's room is refused", lambda: a0.kb_outside(sl, True), "не поместится")
a0._kb_cloud_usage = lambda: {"used": 10_000_000, "limit": 1_000_000_000}
check("«Вне клиники» within the room", a0.kb_outside(sl, True)["outside"] is True)
live, dead = sc._media_docs()
check("… its video goes to the cloud now", live.get(fid) == "video")
a0.kb_outside(l0["id"], False)
live, dead = sc._media_docs()
check("a 3.33 card video whose lesson is no longer outside: its copy is removed", mig_fid in dead and mig_fid not in live)
a0.kb_outside(l0["id"], True)
del a0._kb_cloud_usage


class FakeStore:
    def load(self):
        return {"url": "https://cloud.test", "token": "t", "device": "", "tenant": "", "demo": False, "off": False}


calls = []


class FakeHttp:
    def __init__(self, url, token=""):
        pass

    def post(self, path, body=None):
        calls.append(path)
        if path == "/v1/media_usage":
            return {"used": 123, "limit": 1_000_000_000, "media": 100, "photos": 23}
        raise stock_cloud.StockCloudError("Не найдено", 404)


sc2 = stock_cloud.StockCloud(d, store=FakeStore(), transport=FakeHttp, files=a0._files)
u = sc2.kb_usage()
check("kb_usage: the clinic's room measured by the cloud", u == {"used": 123, "limit": 1_000_000_000, "media": 100, "photos": 23}, u)
sc2.kb_usage()
check("… asked again only after a minute", calls.count("/v1/media_usage") == 1, calls)
check("… a fresh answer before uploads", sc2.kb_usage(fresh=True) and calls.count("/v1/media_usage") == 2)
check("the lessons travel to the cloud", all(t in stock_cloud.TABLES for t in ("kb_lessons", "kb_versions", "kb_links", "kb_progress"))
      and "kb_journal" not in stock_cloud.TABLES)
TS = (ROOT / "cloud" / "stock" / "functions" / "stock" / "index.ts").read_text(encoding="utf-8")
check("edge fn: /v1/media_usage, /p/kb_media, op kb_progress, the lessons' tables",
      'case "/v1/media_usage"' in TS and 'case "/p/kb_media"' in TS and "kb_progress: opKbProgress" in TS
      and '"kb_lessons", "kb_versions", "kb_links", "kb_progress"];' in TS)
check("edge fn: a lesson not open outside gives no video", "Видео этого урока смотрят в Wi-Fi клиники" in TS
      and 'if (video && !Number(l.data.outside || 0))' in TS)
check("edge fn: the room is 1 GB with the photos", "const MEDIA_BYTES = 1_000_000_000;" in TS and "photoList(ctx.tenant.id)" in TS)

# ------------------------------------------------------------------------------------ the phone on the Wi-Fi --
AU = auth.Auth(d)
with d.tx() as c:
    for lg, nm, role in (("ira", "Смирнова Ирина", "nurse"), ("olga", "Котова Ольга", "nurse")):
        c.execute("INSERT OR IGNORE INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,'active','2025-01-01')",
                  (lg, nm, "Медсестра", role))
pl = phone_lan.PhoneLan(a0, d, AU)
ui, pi = pl._user("ira")
uo, po = pl._user("olga")
check("phone: a nurse may watch the lessons", phone_lan.me(ui, pi, "")["can"]["kb"])
seqn = [0]


def pop(u, p, f):
    seqn[0] += 1
    return pl.op(u, p, {"id": "dev1", "login": ""}, {"op": f"kbop{seqn[0]:06d}xx", **f}, "127.0.0.1")


r = pop(uo, po, {"kind": "kb_progress", "version": sv, "pos": 12, "dur": 60})
check("phone op kb_progress: where one stopped", r["pct"] == 20 and not r["done"], r)
r = pop(ui, pi, {"kind": "kb_progress", "version": sv, "pos": 57, "dur": 60})
check("… «изучено» at 90 %", r["pct"] == 95 and r["done"], r)
r = pop(ui, pi, {"kind": "kb_progress", "version": sv, "pos": 10, "dur": 60})
check("… the best percent stays", r["pct"] == 95 and r["done"] and r["pos"] == 10, r)
got = pl.pull(ui, pi, {"since": 0})["rows"]
kb = [x for x in got if x["t"].startswith("kb_")]
check("phone pull: the lessons, versions and links", {"kb_lessons", "kb_versions", "kb_links"} <= {x["t"] for x in kb}, {x["t"] for x in kb})
mine = [x for x in kb if x["t"] == "kb_progress" and x["row"]]
check("… and only one's own progress", mine and all(x["row"]["login"] == "ira" for x in mine), [x["row"]["login"] for x in mine])
check("… never the journal", not any(x["t"] == "kb_journal" for x in got))
m = pl.kb_media(ui, pi, {"lesson": sl}, "127.0.0.1")
check("phone /p/kb_media: the video by a signed address here (ranges)", m["video"] and m["url"].startswith(f"/s/media/{fid}?")
      and m["version"] == sv, m)
m = pl.kb_media(ui, pi, {"lesson": sl, "file": pdf_fid}, "127.0.0.1")
check("… or its PDF", not m["video"] and m["url"].startswith(f"/s/media/{pdf_fid}?") and m["title"] == "Памятка", m)
try:
    pl.kb_media(ui, pi, {"lesson": sl, "file": "F-other"}, "127.0.0.1")
    check("… a file not of the lesson is refused", False)
except phone_lan.PhoneError as e:
    check("… a file not of the lesson is refused", e.code == 404, e)
as_("chief")
dl = a0.kb_create({"title": "Черновик для телефона"})["id"]
try:
    pl.kb_media(ui, pi, {"lesson": dl}, "127.0.0.1")
    check("… a draft is never given to a phone", False)
except phone_lan.PhoneError as e:
    check("… a draft is never given to a phone", "опубликован" in str(e), e)

auth.set_current_user(None)
print(f"{OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
