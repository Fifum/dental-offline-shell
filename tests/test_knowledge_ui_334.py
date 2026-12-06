"""3.34.0 «База знаний» on the computer: the section is loaded and in the menu after «Инвентаризация», it lives on the stock's
screen with its four tabs and the rights of each, every call of its screens is a method of the Api with its rights, the cards
of equipment and materials have the tab «Обучение» (the instrument and the set — the same block) instead of the 3.33 block
«Как обрабатывать», the player keeps where one stopped and shows the subtitles, the upload goes in pieces the server takes,
only the director approves, the colours are the theme's and the visual QA visits the new screens."""
import ast
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "ui"
sys.path.insert(0, str(ROOT / "app"))
FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:300]}")


def read(p):
    return (UI / p).read_text(encoding="utf-8")


def fn(src, name):
    """the body of a function of a script: from «function name(» to the next function at the start of a line"""
    i = src.find(f"function {name}(")
    if i < 0:
        return ""
    ends = [x for x in (src.find("\nfunction ", i + 10), src.find("\nasync function ", i + 10), src.find("\nconst ", i + 10),
                        src.find("\n/* ", i + 10)) if x > 0]
    return src[i:min(ends) if ends else None]


html, appjs, stock = read("index.html"), read("app.js"), read("stock.js")
kb, css = read("knowledge.js"), read("styles-knowledge.css")
eqcard, matcard, ins = read("stock-eqcard.js"), read("stock-matcard.js"), read("instruments.js")

# ---- 1. loaded after the cards and the instruments (it uses openInstrument, eqDocView, howShortName), linked styles
order = [html.find(x) for x in ('src="stock-eqcard.js', 'src="stock-matcard.js', 'src="media-how.js', 'src="instruments.js', 'src="knowledge.js', 'src="stock-phone.js')]
check("knowledge.js loads after the cards and the instruments", -1 not in order and order == sorted(order), order)
check("styles-knowledge.css is linked with the cache tag", re.search(r'href="styles-knowledge\.css\?v=[\d.]+"', html))
check("knowledge.js has the cache tag", re.search(r'src="knowledge\.js\?v=[\d.]+"', html))
inv_btn, kb_btn, jr_btn = html.find('data-view="inventory"'), html.find('data-view="knowledge"'), html.find('data-view="journal"')
check("the rail has «База знаний» right after «Инвентаризация»", 0 < inv_btn < kb_btn < jr_btn and html.count("data-view=", inv_btn + 1, kb_btn) == 0, (inv_btn, kb_btn))
m = re.search(r'data-view="knowledge" data-perm-any="([^"]+)"', html)
check("the rail button has the four rights of the section", m and set(m.group(1).split(",")) == {"kb_view", "kb_propose", "kb_edit", "kb_manage"}, m and m.group(1))
check("… and a book drawn in the rail's style", m and "<span>База знаний</span>" in html[kb_btn:kb_btn + 900] and '<svg viewBox="0 0 24 24">' in html[kb_btn:kb_btn + 900])

# ---- 2. the section of the stock's screen: rights, host, first view, tabs
check("VIEW_PERM of «База знаний»", re.search(r'knowledge:\s*\["kb_view", "kb_propose", "kb_edit", "kb_manage"\]', appjs))
check("«База знаний» lives in the stock host", re.search(r'VIEW_HOST = \{[^}]*knowledge: "stock"', appjs))
fv = appjs[appjs.find("function firstView"):appjs.find("function firstView") + 500]
check("«База знаний» can be the first screen (a nurse without the stock)", '"knowledge"' in fv)
sh = fn(appjs, "show")
check("the menu item again closes the lesson and saves where one stopped", "kbStop()" in sh and "KB.open = null" in sh and 'typeof KB !== "undefined"' in sh)
check("the section opens on «Уроки»", 'knowledge: "kb_les"' in stock)
area = stock[stock.find("  knowledge: {"):]
area = area[:area.find("\n  inventory:")]
tabs = re.findall(r'\["(kb_[a-z]+)"', area)
check("four tabs in the chosen order", tabs == ["kb_les", "kb_appr", "kb_log", "kb_store"], tabs)
check("«Ждут утверждения» carries its count", 'id="kbApprN"' in area and "function kbApprN(" in kb)
check("each tab has its icon", all(re.search(rf"{k}: KBI\.\w+", kb) for k in tabs), tabs)
vis = fn(stock, "stockTabsByRights")
for k in tabs:
    check(f"the rights decide the tab {k}", re.search(rf"\b{k}: ", vis), k)
check("«Ждут утверждения» is seen by those who prepare and by the director", re.search(r'kb_appr: canAny\("kb_edit", "kb_manage"\) \|\| \(ME && ME\.role === "director"\)', vis))
ls = fn(stock, "loadStock")
check("loadStock draws the section without the stock's figures", 'if (area === "knowledge") return kbLoad();' in ls
      and ls.find('area === "knowledge"') < ls.find("api.stock_summary"))
check("… and leaving the section closes the lesson", re.search(r'area !== "knowledge"[^\n]*kbStop\(\)', ls))
check("a tab of the head opens its list, not the lesson left open", "kbStop(); KB.open = null;" in fn(stock, "stockHead"))
kl = fn(kb, "kbLoad")
check("kbLoad: the lesson or the tab", "if (KB.open) return kbLessonPage();" in kl and all(x in kl for x in ("kb_les:", "kb_appr:", "kb_log: kbJournal", "kb_store: kbStorage")))

# ---- 3. every call of the screens is a method of the Api, with its rights (a typo is «Неизвестное действие» in the clinic)
import auth  # noqa: E402
import main  # noqa: E402
calls = sorted(set(re.findall(r"\bapi\.([a-z_0-9]+)\s*\(", kb)))
missing = [c for c in calls if not callable(getattr(main.Api, c, None))]
check("the screens call only methods of the Api", calls and not missing, missing)
check("… each with its rights", all(c in auth.METHOD_PERMS for c in calls), [c for c in calls if c not in auth.METHOD_PERMS])
need = {"kb_library", "kb_lesson", "kb_card", "kb_play", "kb_progress", "kb_subs", "kb_create", "kb_save", "kb_upload_begin",
        "kb_upload_chunk", "kb_upload_end", "kb_upload_cancel", "kb_job", "kb_pdf_add", "kb_send", "kb_approve", "kb_return",
        "kb_link_add", "kb_link_remove", "kb_targets", "kb_outside", "kb_journal", "kb_storage", "kb_storage_save"}
check("the screens use the whole workflow", need <= set(calls), need - set(calls))
mp = auth.METHOD_PERMS
check("«Журнал» is seen by those who may read it", re.search(r'kb_log: canAny\("kb_edit", "kb_manage"\)', vis) and set(mp["kb_journal"]) == {"kb_edit", "kb_manage"})
check("«Хранение»: everyone who learns sees it, «Настройки» changes it", set(mp["kb_storage"]) == set(auth.KB_ANY) and mp["kb_storage_save"] == "settings"
      and 'may = can("settings")' in fn(kb, "kbStorage"))
check("«Вне клиники» only by the manager (the method checks the same)", mp["kb_outside"] == "kb_manage" and "l.can_manage" in fn(kb, "kbOutHtml"))

# ---- 4. only the director approves; a nurse proposes
ah = fn(kb, "kbApprHtml")
appr = [ah[max(0, m.start() - 80):m.start()] for m in re.finditer(r'data-ka="approve"', ah)]
check("«Утвердить и опубликовать» only when the lesson says can_approve", len(appr) == 2 and all("l.can_approve ? `<button" in x for x in appr), appr)
check("… and the rule is written beside it", "Утверждает только директор" in ah)
src = (ROOT / "app" / "knowledge.py").read_text(encoding="utf-8")
check("the server decides can_approve by the role of the director", re.search(r'\["can_approve"\] = me\.director and', src))
ad = fn(kb, "kbAdd")
check("«Предложить видео» for one who only proposes, «Новый урок» for the others", "Предложить видео" in ad and "Новый урок" in ad and "propose_only" in ad)
check("a lesson from a card is linked to it, for every unit of its model if asked", all(x in ad for x in ("owner: o.owner", "oid: o.oid", "by_model", "Для всех «")))

# ---- 5. the upload: pieces the server takes, «было → станет», cancel
import media  # noqa: E402
up = fn(kb, "kbUpVideo")
m = re.search(r"Math\.min\(b\.chunk \|\| (\d+), (\d+)\)", up)
check("a piece is at most 4 MB and never above CHUNK_MAX", m and int(m.group(2)) <= 4 * 1024 * 1024 <= media.CHUNK_MAX, m and m.groups())
check("… begin → chunks → end → the job, cancel on an error", all(x in up for x in ("api.kb_upload_begin(", "api.kb_upload_chunk(", "api.kb_upload_end(", "api.kb_job(", "api.kb_upload_cancel(")))
check("the compression shows «было → станет»", "было" in up and "станет около" in up)
check("the picker takes a phone's video and a PDF", '"video/*,.mp4,.mov' in kb and '"application/pdf,.pdf"' in kb)
check("a PDF above 15 MB is refused before the upload", "15 * 1048576" in fn(kb, "kbUpPdf"))

# ---- 6. the player: one file by a signed address, subtitles from the text, where one stopped
pm = fn(kb, "kbPlayerMount")
check("<video controls playsinline preload=metadata>", '<video controls playsinline preload="metadata"' in pm)
check("the subtitles: WebVTT text → a Blob → <track kind=subtitles> shown", all(x in pm for x in ('tr.kind = "subtitles"', 'type: "text/vtt"', "URL.createObjectURL", 'mode = "showing"')))
check("«Продолжить с 1:14» and «С начала»", "Продолжить с" in pm and "С начала" in pm and "p.progress.pos" in pm)
check("the position is saved every 10 s, on a pause and at the end", all(x in pm for x in ("10000", '"pause"', '"ended"', "api.kb_progress(")))
check("a calm word when the video is not here yet", "Видео ещё не пришло на этот компьютер" in pm and "p.wait" in pm)
ks = fn(kb, "kbStop")
check("kbStop saves where one stopped and pauses", "p.save(false)" in ks and "pause()" in ks)

# ---- 7. the tab «Обучение» of the cards; the 3.33 block is gone from them
ec = fn(eqcard, "eqCard")
check("the equipment card: the tab «Обучение» for whoever learns, with its badge", re.search(r'kbCan\(\) \? \[\["learn", KBI\.book, \'Обучение<em class="kb-cnt" id="eqKbN" hidden></em>\'', ec))
check("… «Обучение и инструкции» in its title", "Обучение и инструкции: уроки и инструкции производителя" in ec)
check("… a tab one may not see falls back to «Основное»", 'if (!tabs.some(t => t[0] === EQ.tab)) EQ.tab = "main";' in ec)
check("… the badge counts the published lessons", 'kbCardCount("equipment", e.id, "#eqKbN")' in ec)
ep = fn(eqcard, "eqPane")
check("… its pane mounts the lessons of the unit and of its model", 'kbCardMount("eqKb", "equipment", e.id, {name: e.name, model: e.model})' in ep and "kbStop();" in ep)
mc, mpn = fn(matcard, "mtCard"), fn(matcard, "mtPane")
check("the material card: the tab with its badge", 'id="mtKbN"' in mc and 'kbCardCount("material", m.id, "#mtKbN")' in mc)
check("… its pane mounts the lessons of the material", 'kbCardMount("mtKb", "material", m.id, {name: m.name})' in mpn and "kbStop();" in mpn)
check("the instrument card: the block of lessons", 'kbCardHtml("insKb")' in fn(ins, "insCard") and 'kbCardMount("insKb", "equipment", e.id' in fn(ins, "insCard"))
check("the set card: the block of lessons", 'kbCardHtml("isKb")' in fn(ins, "insSetCard") and 'kbCardMount("isKb", "equipment", s.id' in fn(ins, "insSetCard"))
check("the cards no longer draw «Как обрабатывать»", not any(x in y for x in ("howHtml(", "howMount(") for y in (eqcard, matcard, fn(ins, "insCard"), fn(ins, "insSetCard"))))
check("openEquipment / openMaterial open a tab («Назад» from a lesson returns to «Обучение»)",
      "async function openEquipment(id, tab)" in eqcard and "async function openMaterial(id, tab)" in matcard and 'openEquipment(b.eq, "learn")' in kb and 'openMaterial(b.mat, "learn")' in kb)
cm = fn(kb, "kbCardMount")
check("the tab: the player on the left, the lessons with one's progress and the manufacturer's PDFs on the right",
      all(x in cm for x in ("kb-tab1", "kb-list", "Инструкции производителя", "Остановились на", "Изучено", "Не начато")))
check("… the note says the model's lessons are shared by every unit", "Уроки модели «" in cm and "каждая единица этой модели" in cm)
check("… «Добавить урок» or «Предложить видео» from the card", "Добавить урок" in cm and "Предложить видео" in cm and "d.can_add" in cm)
check("… an unpublished lesson opens its page, a published one plays here", 'r.status !== "published") return kbOpen(r.id, kbHere())' in fn(kb, "kbCardWire"))
check("the lesson's page goes back to where it was opened", "kbBackTo(b)" in fn(kb, "kbLessonPage") and "kbHere()" in kb)

# ---- 8. the lesson's page: the register's columns, the files, the versions, «Вне клиники»
rh = fn(kb, "kbRegHtml")
check("the register: Урок · Категория · Где показывается · Для кого · Версия · Статус",
      re.search(r"<th>Урок</th><th>Категория</th><th>Где показывается</th><th>Для кого</th><th>Версия</th><th>Статус</th>", rh))
check("the search reads the subtitles too", "слова из субтитров" in fn(kb, "kbLibrary"))
lp = fn(kb, "kbLessonPage")
check("the page: Описание, Где показывается, Видео/субтитры/PDF; the aside: утверждение, Версии, Вне клиники",
      all(x in lp for x in ("<h3>Описание</h3>", "Где показывается", "Видео, субтитры и PDF", "kbApprHtml(l)", "<h3>Версии</h3>", "<h3>Вне клиники</h3>")))
check("the subtitles are edited in a dialog and can be made again", "api.kb_subs_save(" in fn(kb, "kbSubsEdit") and "api.kb_subs_make(" in fn(kb, "kbSubsEdit"))
check("«Вне клиники» refused beyond the cloud's room says why", "Не получилось открыть урок вне клиники" in fn(kb, "kbAsideWire"))
st = fn(kb, "kbStorage")
check("«Хранение»: «Хранить все видео» / «Скачивать по запросу», the disk and the cloud",
      all(x in st for x in ("Хранить все видео", "Скачивать по запросу", "Диск", "Облако склада", 'data-mode="all"', 'data-mode="demand"')))
check("… patients' data never goes to the cloud (said on the screen)", "данные пациентов туда не попадают" in st)

# ---- 9. the theme: red and white, Inter, no turquoise, balanced braces; no word broken mid-way; neutral names
check("the CSS braces are balanced", css.count("{") == css.count("}"), (css.count("{"), css.count("}")))
check("no turquoise or teal literals", not re.search(r"#(?:14b8a6|0d9488|0f766e|2dd4bf|5eead4|99f6e4|ccfbf1|0e7490|06b6d4)", css.lower()))
check("accents come from the theme", "var(--accent" in css)
check("no word-break:break-all", "break-all" not in css and "break-all" not in kb)
BRAND = "A" + "MK"  # the clinic's word, spelled apart so that this public file never holds it
for name, s in (("knowledge.js", kb), ("styles-knowledge.css", css)):
    check(f"{name} has no brand name", BRAND not in s.upper().replace(BRAND + "CLINIC", ""), name)
check("a unit stays with its number («14 МБ», «40 %»): a no-break space", not re.search(r"\} (?:%|МБ|ГБ|КБ|шт|стр\.)", kb)
      and all(f" {u}" in kb for u in ("%", "МБ", "ГБ", "КБ")))

# ---- 10. the visual QA visits the new screens
vqa = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("the harness has the view", re.search(r'VIEWS = \[[^\]]*"knowledge"', vqa, re.S))
for s in ("knowledge/lesson", "knowledge/lesson-review", "knowledge/link-pick", "knowledge/subs", "knowledge/add",
          "instruments/card", "instruments/card-play", "instruments/set-card", "instruments/upload-progress"):
    check(f"the harness opens {s}", f'"{s}"' in vqa, s)
check("the tabs of the section come from STOCK_AREAS, the cards' tab «Обучение» from #eqTabs / #mtTabs",
      "Object.entries(STOCK_AREAS)" in vqa and 'extra in ("#mtTabs", "#eqTabs")' in vqa)
check("the harness uploads a real clip as a lesson, with subtitles and a PDF, approved by the director",
      all(x in vqa for x in ("UPLOAD_CLIP", "api.kb_upload_begin(", "api.kb_subs_save(", "api.kb_pdf_add(", "api.kb_approve(", "api.kb_send(", "tiny_pdf()")))
check("… shown in the cards of a piece of equipment and a material (their tab «Обучение» is not empty)",
      "api.kb_link_add(a.id, 'equipment', ids.eq)" in vqa and "api.kb_link_add(a.id, 'material', ids.mat)" in vqa)
check("… the upload in progress is drawn over a draft's page", "KB.up[l.work.id] = " in vqa)
check("the phone: «Обучение» of an instrument, a piece of equipment and a material, at 390 and 320 px, the nurse too",
      all(x in vqa for x in ('("phone/learn", "#/learn/e/demo_i1")', '"phone/learn-eq"', '"phone/learn-mat"', '"phone/nurse-learn"', '"phone/what-learn"'))
      and vqa.count('("phone/learn", "#/learn/e/demo_i1")') == 2)

# ---- 11. the scripts parse (node --check), when node is here
node = shutil.which("node")
if node:
    for f in ("knowledge.js", "stock-eqcard.js", "stock-matcard.js", "instruments.js", "stock.js", "app.js"):
        r = subprocess.run([node, "--check", str(UI / f)], capture_output=True, text=True, encoding="utf-8")
        check(f"{f} parses", r.returncode == 0, r.stderr[-400:])
ast.parse(vqa)

print(f"{OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
