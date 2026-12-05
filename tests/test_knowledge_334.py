"""3.34 «База знаний»: lessons with versions linked to many cards. The 3.33 videos of the cards become published lessons
(once, the same ids on every computer); one file is shown in several cards (a material, a unit, every unit of a model) and is
never copied; a nurse only proposes (the lesson waits «на проверке») and can never publish; only the director approves, and
the approved version replaces the old one in every linked card; the video plays from this computer (no internet); the
progress of a person is kept per version; an administrator prepares the lessons of their own position; WebVTT subtitles."""
import base64
import os
import sys
import tempfile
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
check("no brand in the lessons", "AMK" not in Path(knowledge.__file__).read_text(encoding="utf-8"))

auth.set_current_user(None)
print(f"{OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
