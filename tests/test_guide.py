"""3.19.1: «Руководство» in the program — the guide describes this version of the program, its page in the program (app/
guide.py) has every chapter, link and screenshot, the clinic's name replaces «Dental Desk», the PDF goes into «Загрузки»,
the server gives the screenshots and the PDF and nothing else of the folder."""
import os
import re
import socket
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
DL = Path(tempfile.mkdtemp()) / "Загрузки"
os.environ["DD_DOWNLOADS"] = str(DL)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import config  # noqa: E402
import db as dbm  # noqa: E402
import guide  # noqa: E402
from main import Api  # noqa: E402
from server import ClinicServer  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


# --- every big update comes with its guide: «Версия программы X.Y» under the title is the program's major.minor
md = (ROOT / "docs" / guide.MD_NAME).read_text(encoding="utf-8")
gver, prog = guide.version(md), ".".join(config.VERSION.split(".")[:2])
check("the guide describes this version of the program", gver == prog,
      f"— docs/{guide.MD_NAME} описывает {gver}, программа — {config.VERSION}: обновите руководство (текст, снимки "
      f"docs/guide/img, «Версия программы {prog}»), соберите PDF: python tools/build_guide.py и --brand")
check("no older version named in the guide", not re.search(r"\b3\.1[0-8]\.\d", md))

# --- the page of the section «Руководство»
p = guide.page()
check("page ok", p["ok"] and p["title"] == config.BRAND["name"] and p["version"] == gver, p.get("message"))
toc_md = re.findall(r"^\d+\. \[[^\]]+\]\(#([\w-]+)\)", md.split("## Оглавление", 1)[1].split("\n## ", 1)[0], flags=re.M)
check("every chapter of the table of contents in the menu of the page", [c["id"] for c in p["toc"]] == ["g-" + i for i in toc_md],
      f"{len(p['toc'])} vs {len(toc_md)}")
check("chapters numbered as in the PDF", p["toc"][0]["title"].startswith("1. ") and len(p["toc"]) >= 29)
h = p["html"]
check("no title, version line or table of contents of the Markdown", "<h1" not in h and 'id="g-toc"' not in h
      and "Версия программы" not in h)
ids = set(re.findall(r'\sid="([^"]+)"', h))
check("every id of the guide starts with g-", ids and all(i.startswith("g-") for i in ids), [i for i in ids if not i.startswith("g-")][:5])
links = set(re.findall(r'href="#([^"]+)"', h))
check("every link of the guide leads to its chapter", links and links <= ids, sorted(links - ids)[:5])
imgs = re.findall(r'<img src="/guide/img/([^"]+)"', h)
check("screenshots shown from /guide/img/", len(imgs) >= 45 and all(guide.image(n) for n in imgs), [n for n in imgs if not guide.image(n)][:5])
files = {f.name for f in (ROOT / "docs" / "guide" / "img").iterdir()}
check("every screenshot of the folder is in the guide", files == set(imgs), sorted(files ^ set(imgs))[:5])
check("screenshots as figures with captions and a width", h.count("<figure>") == len(imgs)
      and len(re.findall(r' width="\d+" height="\d+" style="width:\d+%;height:auto"', h)) == len(imgs))
check("the roles table styled", h.count('class="roles"') == 1)
check("the section «Руководство» described in the guide", "«Руководство»" in md and "«Скачать PDF»" in md and "«Открыть в PDF»" in md)
check("3.19 phone on the clinic's Wi-Fi described", "«Склад через Wi-Fi клиники»" in md and "«Со сканером»" in md
      and "«Без интернета — через Wi-Fi клиники»" in md and "«Сфотографировать»" in md)
check("page cached", guide.page() is p)

# --- the clinic's build: its name everywhere instead of «Dental Desk»
old = dict(config.BRAND)
config.BRAND["name"] = "Клиника Тест"
guide._cache.clear()
b = guide.page()
check("brand name in the page", b["title"] == "Клиника Тест" and "Клиника Тест" in b["html"] and guide.NEUTRAL not in b["html"])
check("brand name in the PDF file name", b["pdf_name"] == f"Руководство Клиника Тест {gver}.pdf")
config.BRAND.clear()
config.BRAND.update(old)
guide._cache.clear()

# --- the PDF: into «Загрузки», the same file kept, any folder
check("PDF present", guide.pdf_file() is not None and guide.pdf_file().stat().st_size > 1_000_000)
check("PDF of the repository is a PDF", guide.pdf_file().read_bytes()[:5] == b"%PDF-")
f1 = guide.save_pdf()
check("saved into «Загрузки»", f1.parent == DL and f1.name == f"Руководство {config.BRAND['name']} {gver}.pdf"
      and f1.read_bytes() == guide.pdf_file().read_bytes(), str(f1))
t = f1.stat().st_mtime_ns
f2 = guide.save_pdf()
check("the same file kept", f2 == f1 and f2.stat().st_mtime_ns == t)
f1.write_bytes(b"old")
check("an old file replaced", guide.save_pdf() == f1 and f1.stat().st_size == guide.pdf_file().stat().st_size)
other = Path(tempfile.mkdtemp())
f3 = guide.save_pdf(other, "Моё руководство.pdf")
check("saved where chosen", f3 == other / "Моё руководство.pdf" and f3.exists())
os.environ.pop("DD_DOWNLOADS")
check("the Downloads folder of Windows", guide.downloads_dir().is_absolute() and guide.downloads_dir().name)
os.environ["DD_DOWNLOADS"] = str(DL)

# --- names of screenshots only
for bad in ("../guide.py", "..\\x.jpg", "a/b.jpg", "x.md", "", "guide.pdf"):
    check(f"no file for {bad!r}", guide.image(bad) is None)

# --- for every position, in the program's window and from the server
check("guide for any user", auth.METHOD_PERMS.get("guide") == auth.ANY_USER)


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


d = dbm.DB()
api = Api(d, W())
check("api.guide", api.guide()["ok"])
s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
srv = ClinicServer(api, d, port=PORT, host="127.0.0.1").start()
BASE = f"http://127.0.0.1:{PORT}"


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, "", b""


st, ct, body = get("/guide/img/" + imgs[0])
check("screenshot served", st == 200 and ct == "image/jpeg" and body[:2] == b"\xff\xd8", f"{st} {ct}")
st, ct, body = get("/guide/guide.pdf")
check("PDF served", st == 200 and ct == "application/pdf" and body[:5] == b"%PDF-", f"{st} {ct}")
for bad in ("/guide/", "/guide/" + urllib.parse.quote(guide.MD_NAME), "/guide/img/../../app/config.py", "/guide/img/%2e%2e%2fguide.py", "/guide/x"):
    check(f"nothing for {bad}", get(bad)[0] == 404, get(bad)[0])

# --- the program's page: the section, the menu item, the help panel, the files with the cache tag
html = (ROOT / "app" / "ui" / "index.html").read_text(encoding="utf-8")
check("guide.js loaded with the cache tag", f'<script src="guide.js?v={config.VERSION}"></script>' in html)
check("styles-guide.css loaded with the cache tag", f'<link rel="stylesheet" href="styles-guide.css?v={config.VERSION}">' in html)
check("the section «Руководство»", 'id="view-guide"' in html and 'id="guideDoc"' in html and 'id="guideFind"' in html)
check("«Руководство» in the menu with the name", '<button id="ucGuide">Руководство</button>' in html)
check("PDF buttons", ">Открыть в PDF</button>" in html and 'id="guideSavePdf">Скачать PDF</button>' in html)
check("Настройки → Помощь", 'id="helpGuide">Открыть руководство</button>' in html and 'id="helpGuidePdf">Скачать PDF</button>' in html)
js = (ROOT / "app" / "ui" / "app.js").read_text(encoding="utf-8")
check("show('guide') loads the guide, for everyone", 'view === "guide"' in js and "guide:" not in js.split("const VIEW_PERM", 1)[1].split("};", 1)[0])
lounge = (ROOT / "app" / "ui" / "lounge.js").read_text(encoding="utf-8")
check("Ctrl K finds the guide", "Руководство пользователя" in lounge and "openGuide()" in lounge)
build = (ROOT / "build.ps1").read_text(encoding="utf-8-sig")
check("the exe carries the guide", '--add-data "$guide;guide"' in build and "tools\\build_guide.py --app $guide" in build)

srv.stop()
print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for x in FAIL:
    print(" -", x)
sys.exit(1 if FAIL else 0)
