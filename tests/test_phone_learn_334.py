"""3.34.0 the phone: «Смотреть обучение» (phone/app.js). The lessons of an item come from the pulled rows — published, linked to
the card or (equipment, an instrument, a set) to its model whatever the case and «ё»; the row of «Что сделать?» says how many and
where to continue; the screen «Обучение» (#/learn/<t>/<id>[/<lesson>]) plays a fresh address of /p/kb_media with the version's
subtitles, keeps where one stopped (every ~10 s, on a pause, at the end, on leaving — quietly, through the queue), is never
redrawn by a sync; outside the clinic only lessons marked «Вне клиники» play, the others show a lock with their description and
PDF. The logic is run in node on rows like the pull gives; the server's side (/p/kb_media, op kb_progress) is in
tests/test_knowledge_334.py."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


ph = (ROOT / "phone" / "app.js").read_text(encoding="utf-8")
css = (ROOT / "phone" / "styles.css").read_text(encoding="utf-8")
sw = (ROOT / "phone" / "sw.js").read_text(encoding="utf-8")


def fn(src, name):
    i = src.find(f"function {name}(")
    if i < 0:
        return ""
    ends = [x for x in (src.find("\nfunction ", i + 10), src.find("\nasync function ", i + 10), src.find("\nconst ", i + 10),
                        src.find("\nlet ", i + 10), src.find("\ndocument.", i + 10), src.find("\n/* ", i + 10)) if x > 0]
    return src[i:min(ends) if ends else None]


def const(src, name):
    m = re.search(rf"^const {name} = [^\n]*\n", src, re.M)
    return m.group(0) if m else ""


# ======================================================================== the pieces (static)
check("the icons lock, book and cc are drawn", all(re.search(rf"^\s*{k}: '<", ph, re.M) for k in ("lock", "book", "cc")))
icons = ph[ph.index("const ICON = {"):ph.index("const ico = ")]
keys = set(re.findall(r"(?:^|[\s,{])([a-z0-9]+):\s*'", icons))
used = set(re.findall(r'ico\("([a-z0-9]+)"\)', ph)) | set(re.findall(r'icon: "([a-z0-9]+)"', ph))
check("every icon the phone draws is there", used <= keys, used - keys)
ix = fn(ph, "index")
check("index() keeps the lessons, versions, links and one's progress", all(x in ix for x in ("kbL: new Map()", "kbV: new Map()", "kbLinks: []", "kbP: new Map()",
      't === "kb_lessons"', 't === "kb_versions"', 't === "kb_links"', 't === "kb_progress"')))
check("… deleted lessons, versions and links are skipped", ix.count("Number(row.deleted || 0)") >= 3)
check("a 3.33 card video is a lesson now: «Смотреть видео» hidden when the computer knows lessons",
      'if (row.kind === "video" && kbOn()) return;' in fn(ph, "addMedia"))
ma = fn(ph, "mediaActs")
check("«Что сделать?»: «Смотреть обучение» first, to #/learn/<t>/<id>, with the summary",
      ma.find("Смотреть обучение") < ma.find("Смотреть видео") and "#/learn/${t}/${encodeURIComponent(id)}" in ma and "kbSummary(ls)" in ma)
mb = fn(ph, "mediaBlock")
check("the card: «Обучение и инструкции» with «Смотреть обучение»", "Обучение и инструкции" in mb and "Смотреть обучение" in mb and "lessonsOf(t, obj.id)" in mb)
check("… a phone's clip becomes a lesson of the card (said on the screen)", "становится уроком «Обучения» этой карточки" in mb)
check("… once the director approves it (3.34: a phone's clip waits for approval)", "когда его утвердит директор" in mb
      and "Видео ушло директору на утверждение" in ph)
check("the route #/learn/<t>/<id>/<lesson>", re.search(r'case "learn": return viewLearn\(p\[1\] === "m" \? "m" : "e", decodeURIComponent\(p\[2\] \|\| ""\), decodeURIComponent\(p\[3\] \|\| ""\)\);', ph))
check("a sync never redraws a playing lesson", "|learn|" in fn(ph, "render"))
check("leaving a screen saves where one stopped", fn(ph, "route").lstrip().split("\n")[1].strip().startswith("kbLeave();")
      and 'document.addEventListener("visibilitychange", () => { if (document.hidden) kbLeave(); });' in ph)
dop = fn(ph, "doOp")
check("doOp quiet=2: no word and no exchange after it", "const mute = quiet === 2;" in dop and "if (!mute) sync();" in dop
      and dop.count("if (!mute) toast(") == 2 and "if (!quiet) toast(" in dop)
vl, kp = fn(ph, "viewLearn"), fn(ph, "kbPlay")
check("the screen: the player, «урок N из M», the version, the PDFs and the «Субтитры» switch",
      all(x in vl for x in ('id="pv"', "урок ${i + 1} из&nbsp;${ls.length}", "версия ${L.ver}", "data-kpdf", 'id="kbCc" aria-pressed="true"')))
check("… «Уроки этого …» with «изучено N из M», «Инструкции производителя»", all(x in vl for x in ("Уроки ${kbWhose(t, obj)}", "изучено ${done} из&nbsp;", "Инструкции производителя")))
check("… the lessons replace each other in the history (no pile in «Назад»)", "location.replace(a.getAttribute(\"href\"))" in vl)
check("… outside the clinic: the note, a lock «Видео — в Wi‑Fi клиники»", "Вы вне клиники" in vl and "Видео этого урока смотрят в&nbsp;Wi‑Fi клиники" in vl
      and "Видео — в&nbsp;Wi‑Fi клиники" in fn(ph, "kbState"))
check("… where the video comes from", "Видео идёт с&nbsp;компьютера клиники по&nbsp;Wi‑Fi." in vl and "Видео идёт из&nbsp;облака склада." in vl)
check("the player: a fresh address of /p/kb_media each time", 'call("/p/kb_media", { lesson: L.id }, "session")' in kp and "v.src = new URL(r.url, location.href).href" in kp)
check("… <video controls playsinline preload=metadata>, a calm error and «Попробовать ещё раз»",
      '<video controls playsinline preload="metadata"></video>' in kp and "v.onerror" in kp and "Попробовать ещё раз" in kp)
check("… the subtitles: the version's WebVTT → a Blob → <track kind=subtitles>, switched by «Субтитры»",
      all(x in kp for x in ('kind: "subtitles"', 'type: "text/vtt"', "URL.createObjectURL", 'tt.mode = on ? "showing" : "hidden"', "aria-pressed")))
check("… «Продолжаем с 1:14 · С начала»", "Продолжаем с&nbsp;" in kp and "С начала" in kp and "v.currentTime = p.pos" in kp)
check("… where one stopped: every ~10 s straight, on a pause and at the end through the queue (quiet=2)",
      "Math.abs(v.currentTime - last) >= 10" in kp and 'doOp(body, `Урок: ${L.title}`, 2)' in kp and '"pause"' in kp and '"ended", () => save(true, true)' in kp
      and 'kind: "kb_progress", version: ver' in kp)
check("… its row in «Уроки этого …» changes at once", "$(`[data-les=\"${CSS.escape(L.id)}\"]`)" in kp and "kbCover(l2, true)" in kp)
kl = fn(ph, "kbLeave")
check("kbLeave: saves a playing lesson and stops it when the screen changes", "save(false, true)" in kl and "v.pause()" in kl and "KBP = null" in kl)
check("a lesson's PDF opens in the phone's viewer, outside too", 'call("/p/kb_media", { lesson: lid, file: fid }, "session")' in fn(ph, "kbPdf") and 'window.open("", "_blank")' in fn(ph, "kbPdf"))
check("a number keeps its unit in a name («Автоклав 23&nbsp;л»)", "(?:л|мл|г|кг|мм|см|м|шт|%)" in const(ph, "nmb") + ph[ph.find("const nmb"):ph.find("const nmb") + 400])
check("the styles of the screen", all(x in css for x in (".pv.kbp{", ".cv{", ".cv.s{", ".cv.lock::after", ".lt{", ".lt h2{", ".row2{", ".media{", ".media .mrow.on{")))
check("… no word broken: the titles wrap whole words", "break-all" not in css and ".media .mrow b{font-size:16px;line-height:1.25;overflow-wrap:break-word}" in css)
check("… a long word of a title never breaks: on a narrow phone (320 px) the title takes the row's whole width above its cover",
      '.media .mrow.kb{display:grid;grid-template-columns:auto minmax(0,1fr) auto;grid-template-areas:"t t t" "cv s ch"' in css
      and ".media .mrow.kb .t{display:contents}" in css)
check("… the nurse's «PDF» and «Субтитры» are 60 px high (gloves)", ".nurse .row2 .btn{min-height:60px" in css)
v = re.search(r'const V = "dd-stock-(\d+)"', sw)
check("the service worker: a new cache (dd-stock-18 or later)", v and int(v.group(1)) >= 18, v and v.group(0))
check("… a clip and a range go straight to the network (never kept)", 'r.headers.has("range")' in sw)

# ======================================================================== the logic, run in node on pulled rows
node = shutil.which("node")
if node:
    parts = [const(ph, n) for n in ("esc", "plural", "can", "parse", "durTxt", "fold", "kbOn", "kbKey", "KBX", "kbNext", "kbShort", "kbCan", "kbDay")]
    parts += [fn(ph, n) for n in ("kbProg", "kbLesson", "lessonsOf", "kbSummary")]
    check("the pieces of the logic are found", all(parts), [i for i, p in enumerate(parts) if not p])
    rows = {
        "lessons": [
            {"id": "L1", "number": "УР-0001", "title": "Ежедневный уход и тест Bowie-Dick", "status": "published", "pub_version": "V1", "outside": 0},
            {"id": "L2", "number": "УР-0002", "title": "Загрузка камеры", "status": "published", "pub_version": "V2", "outside": 1},
            {"id": "L3", "number": "УР-0003", "title": "Черновик", "status": "draft", "pub_version": "", "outside": 0},
            {"id": "L4", "number": "УР-0004", "title": "Гель: как хранить", "status": "published", "pub_version": "V4", "outside": 0},
            {"id": "L5", "number": "УР-0005", "title": "В архиве", "status": "archived", "pub_version": "V5", "outside": 0},
        ],
        "versions": [
            {"id": "V1", "lesson_id": "L1", "n": 2, "video_file_id": "F1", "media": json.dumps({"dur": 154}), "pdfs": json.dumps([{"file_id": "P1", "title": "Коды", "pages": 4}]),
             "subs": "WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.000\nДобрый день\n", "approved_at": "2026-12-02T10:00:00"},
            {"id": "V2", "lesson_id": "L2", "n": 1, "video_file_id": "F2", "media": json.dumps({"dur": 40}), "pdfs": "[]", "subs": "", "approved_at": "2026-12-01T09:00:00"},
            {"id": "V4", "lesson_id": "L4", "n": 1, "video_file_id": "", "media": "{}", "pdfs": json.dumps([{"file_id": "P4", "title": "Паспорт"}]), "subs": ""},
            {"id": "V5", "lesson_id": "L5", "n": 1, "video_file_id": "F5", "media": "{}", "pdfs": "[]", "subs": ""},
        ],
        "links": [
            {"lesson_id": "L1", "kind": "model", "target": "Автоклав  ЁЛКА 23 л"},  # the model, another case, «Ё», two spaces
            {"lesson_id": "L2", "kind": "equipment", "target": "E1"},
            {"lesson_id": "L3", "kind": "equipment", "target": "E1"},             # a draft is never shown
            {"lesson_id": "L5", "kind": "equipment", "target": "E1"},             # nor an archived one
            {"lesson_id": "L4", "kind": "material", "target": "M1"},
            {"lesson_id": "L2", "kind": "material", "target": "E2"},              # a material link never reaches equipment
        ],
        "progress": [{"version_id": "V1", "pos": 74, "pct": 48, "finished_at": ""}],
        "eq": {"E1": {"id": "E1", "name": "Автоклав 23 л", "model": "автоклав ёлка 23 л"}, "E2": {"id": "E2", "name": "Другой", "model": "Автоклав ЕЛКА 23 Л"},
               "E3": {"id": "E3", "name": "Без модели", "model": ""}},
        "mats": {"M1": {"id": "M1", "name": "Гель"}},
    }
    js = "\n".join(parts) + r"""
const R = %s;
let LOCAL = true;
const S = { user: { can: { kb: true } } };
const D = { kbL: new Map(R.lessons.map(r => [r.id, r])), kbV: new Map(R.versions.map(r => [r.id, r])), kbLinks: R.links,
  kbP: new Map(R.progress.map(r => [r.version_id, r])), eq: new Map(Object.entries(R.eq)), mats: new Map(Object.entries(R.mats)) };
const out = {};
const ids = (t, id) => lessonsOf(t, id).map(l => l.id);
out.e1 = ids("e", "E1"); out.e2 = ids("e", "E2"); out.e3 = ids("e", "E3"); out.m1 = ids("m", "M1");
const l1 = lessonsOf("e", "E1")[0];
out.l1 = { ver: l1.ver, dur: l1.dur, pdfs: l1.pdfs.length, subs: !!l1.subs, video: l1.video, pos: l1.p.pos, pct: l1.p.pct, done: l1.p.done };
out.sum1 = kbSummary(lessonsOf("e", "E1"));
out.sumM = kbSummary(lessonsOf("m", "M1"));
KBX.set("V1", { pos: 0, pct: 100, fin: "2026-12-06" }); KBX.set("V2", { pos: 0, pct: 95, fin: "2026-12-06" });
out.sumDone = kbSummary(lessonsOf("e", "E1"));
out.l4video = lessonsOf("m", "M1")[0].video;
LOCAL = false;
out.out = lessonsOf("e", "E1").map(l => [l.id, !!kbCan(l)]);
S.user.can = { kb: false }; out.noRight = ids("e", "E1");
S.user.can = {}; out.oldComputer = ids("e", "E1");
console.log(JSON.stringify(out));
""" % json.dumps(rows, ensure_ascii=False)
    r = subprocess.run([node, "-e", js], capture_output=True, text=True, encoding="utf-8")
    check("the logic runs in node", r.returncode == 0, r.stderr[-600:])
    if r.returncode == 0:
        o = json.loads(r.stdout.strip().splitlines()[-1])
        check("a unit sees the lessons of its card and of its model (case, «ё», spaces), sorted by number", o["e1"] == ["L1", "L2"], o["e1"])
        check("another unit of the same model sees the model's lesson only", o["e2"] == ["L1"], o["e2"])
        check("a unit without a model sees none", o["e3"] == [], o["e3"])
        check("a material sees its own lesson", o["m1"] == ["L4"], o["m1"])
        check("the lesson: its published version, length, PDFs, subtitles, where one stopped",
              o["l1"] == {"ver": 2, "dur": 154, "pdfs": 1, "subs": True, "video": True, "pos": 74, "pct": 48, "done": False}, o["l1"])
        check("the row says «2 урока · продолжить «…» с 1:14»", o["sum1"] == "2&nbsp;урока · продолжить «Ежедневный уход» с&nbsp;1:14", o["sum1"])
        check("… a lesson without a video: «1 урок»", o["sumM"] == "1&nbsp;урок", o["sumM"])
        check("… all watched: «все изучены»", o["sumDone"] == "2&nbsp;урока · все изучены", o["sumDone"])
        check("a lesson of PDFs only has no video", o["l4video"] is False)
        check("outside the clinic only a lesson marked «Вне клиники» plays", o["out"] == [["L1", False], ["L2", True]], o["out"])
        check("no right «kb» — no lessons", o["noRight"] == [])
        check("an older computer that knows no lessons — none", o["oldComputer"] == [])
    for f in ("app.js", "sw.js"):
        p = subprocess.run([node, "--check", str(ROOT / "phone" / f)], capture_output=True, text=True)
        check(f"node --check phone/{f}", p.returncode == 0, p.stderr)

print(f"OK {OK[0]}, FAIL {len(FAIL)}")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
