"""Build the user guide PDF from «docs/Руководство Dental Desk.md» (Markdown → HTML → Edge print to PDF).

usage (from the repository):
  python tools/build_guide.py
      → docs/Руководство Dental Desk.pdf — the neutral guide that lives in the repository
  python tools/build_guide.py --brand [--brand-file app/brand.json] [--out-dir release]
      → release/Руководство <name> <version>.pdf — the clinic's own copy: «Dental Desk» in the text becomes the name from the
        git-ignored brand.json, so the clinic's name never enters the repository
  python tools/build_guide.py --app build/guide [--brand-file app/brand.json]
      → the guide for the exe (build.ps1, 3.19.1): the Markdown, its screenshots and guide.pdf (with the clinic's name when
        brand.json is there), read in the program's section «Руководство» (app/guide.py). The PDF is kept in
        build/guide-<hash>/ and made again only when the text, the screenshots or this script change — the same bytes in
        every build, so an update «только изменения» does not carry it again.

The version on the cover is the one the guide describes — «Версия программы 3.19» under its title; tests/test_guide.py
holds it to the program's major.minor, so every big update comes with its guide.
Needs `markdown`, `pillow` and `playwright` in the project's venv and Microsoft Edge (the `msedge` channel).
Screenshots are in docs/guide/img (taken in the demo mode without brand.json).
"""
import argparse
import datetime
import hashlib
import html
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import guide  # noqa: E402 — the HTML of the guide is the same in the program and in the PDF

DOCS = ROOT / "docs"
SRC = DOCS / guide.MD_NAME
IMG = DOCS / "guide" / "img"
FONTS = ROOT / "app" / "ui" / "fonts"
NEUTRAL = guide.NEUTRAL
MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]


def fonts_css():
    faces = []
    for w in (400, 500, 600, 700):
        for sub in ("cyrillic", "latin"):
            f = FONTS / f"inter-{sub}-{w}-normal.woff2"
            if f.exists():
                faces.append(f"@font-face{{font-family:Inter;font-weight:{w};src:url('{f.as_uri()}') format('woff2')}}")
    return "\n".join(faces)


CSS = """
@page { size: A4; margin: 16mm 15mm 17mm 15mm; }
:root { --red: #d7261e; --ink: #1d2433; --muted: #667085; --line: #e4e7ec; --soft: #f6f7f9; }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: Inter, "Segoe UI", Arial, sans-serif; font-size: 10.2pt; line-height: 1.5; color: var(--ink); margin: 0; }
a { color: var(--red); text-decoration: none; }
strong { font-weight: 600; }
p { margin: 0 0 7pt; }
ul, ol { margin: 0 0 8pt; padding-left: 17pt; }
li { margin: 0 0 3pt; }
li > ul, li > ol { margin-top: 3pt; }
h2 { break-before: page; font-size: 19pt; line-height: 1.2; font-weight: 700; margin: 0 0 12pt; padding-bottom: 8pt;
     border-bottom: 2.5pt solid var(--red); }
h3 { font-size: 12.5pt; font-weight: 700; margin: 14pt 0 6pt; break-after: avoid; }
h2 + p, h3 + p { break-before: avoid; }
code { font-family: Consolas, monospace; font-size: 9pt; background: var(--soft); padding: 0 3pt; border-radius: 3pt; }
figure { margin: 8pt 0 12pt; break-inside: avoid; text-align: center; }
figure img { max-width: 100%; border: 0.75pt solid var(--line); border-radius: 5pt;
             box-shadow: 0 1pt 4pt rgba(16, 24, 40, .08); }
figcaption { font-size: 8.6pt; color: var(--muted); margin-top: 4pt; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 12pt; font-size: 9pt; break-inside: avoid; }
th, td { border: 0.75pt solid var(--line); padding: 4pt 5pt; vertical-align: top; }
th { background: var(--soft); font-weight: 600; text-align: left; }
td[style*="center"], th[style*="center"] { text-align: center; }
.roles td:not(:first-child) { color: var(--red); font-weight: 700; }
.cover { height: 258mm; display: flex; flex-direction: column; justify-content: center; position: relative; }
.cover .band { position: absolute; top: 0; left: 0; width: 44mm; height: 6pt; background: var(--red); border-radius: 3pt; }
.cover .mark { font-size: 12pt; font-weight: 600; color: var(--red); letter-spacing: .08em; text-transform: uppercase; margin-bottom: 10pt; }
.cover h1 { font-size: 34pt; line-height: 1.1; font-weight: 700; margin: 0 0 14pt; }
.cover .sub { font-size: 13pt; color: var(--muted); margin-bottom: 26pt; }
.cover .lead p { font-size: 10.8pt; max-width: 150mm; }
.cover .date { position: absolute; bottom: 0; left: 0; font-size: 10pt; color: var(--muted); }
.toc h2 { break-before: page; }
.toc ol { columns: 2; column-gap: 12mm; padding-left: 0; list-style: none; counter-reset: c; font-size: 10.6pt; }
.toc li { counter-increment: c; margin: 0 0 5pt; break-inside: avoid; }
.toc li::before { content: counter(c) "."; display: inline-block; width: 18pt; color: var(--muted); }
.toc a { color: var(--ink); }
"""


def build_html(md_text, title, ver, date):
    body = guide.body_html(md_text, DOCS)
    # cover: everything before the table of contents; the table of contents: up to the first chapter
    head, _, rest = body.partition('<h2 id="toc">')
    toc, _, chapters = rest.partition("</ol>")
    lead = re.sub(r"<h1[^>]*>.*?</h1>", "", head, flags=re.S)
    lead = re.sub(r"<p><strong>Версия программы[^<]*</strong></p>", "", lead)
    cover = (f'<section class="cover"><div class="band"></div><div class="mark">{html.escape(title)}</div>'
             f'<h1>Руководство пользователя</h1><div class="sub">Версия программы {ver} · для директора и всех сотрудников клиники</div>'
             f'<div class="lead">{lead}</div><div class="date">{date}</div></section>')
    toc_html = f'<section class="toc"><h2 id="toc">{toc}</ol></section>'
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>Руководство {html.escape(title)} {ver}</title>
<base href="{DOCS.as_uri()}/"><style>{fonts_css()}{CSS}</style></head><body>{cover}{toc_html}{chapters}</body></html>"""


def brand_title(brand_file):
    bf = Path(brand_file)
    return str(json.loads(bf.read_text(encoding="utf-8"))["name"]) if bf.exists() else NEUTRAL


def make_pdf(title, out):
    """The guide with `title` in place of «Dental Desk», printed by Edge into `out`."""
    md_text = SRC.read_text(encoding="utf-8")
    ver = guide.version(md_text)
    if title != NEUTRAL:
        md_text = md_text.replace(NEUTRAL, title)
    now = datetime.date.today()
    page_html = build_html(md_text, title, ver, f"{MONTHS[now.month - 1].capitalize()} {now.year}")
    foot = (f'<div style="font-family:Segoe UI,Arial,sans-serif;font-size:7.5pt;color:#98a2b3;width:100%;padding:0 15mm;'
            f'display:flex;justify-content:space-between"><span>Руководство {html.escape(title)} · версия {ver}</span>'
            f'<span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>')
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "guide.html"
        f.write_text(page_html, encoding="utf-8")
        with sync_playwright() as p:
            b = p.chromium.launch(channel="msedge")
            page = b.new_page()
            page.goto(f.as_uri(), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            out.parent.mkdir(parents=True, exist_ok=True)
            page.pdf(path=str(out), format="A4", print_background=True, display_header_footer=True,
                     header_template="<span></span>", footer_template=foot, prefer_css_page_size=True,
                     outline=True, tagged=True)
            b.close()
    return out


def app_copy(out_dir, title):
    """The guide for the exe: the Markdown, its screenshots and guide.pdf, laid out as in docs/ (app/guide.py)."""
    h = hashlib.sha256(title.encode("utf-8"))
    for f in [SRC, Path(__file__), ROOT / "app" / "guide.py", *sorted(IMG.iterdir())]:
        h.update(f.name.encode("utf-8") + f.read_bytes())
    cache = ROOT / "build" / f"guide-{h.hexdigest()[:16]}" / "guide.pdf"
    if not cache.exists():
        tmp = cache.with_suffix(".tmp.pdf")
        make_pdf(title, tmp)
        tmp.replace(cache)
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "guide").mkdir(parents=True)
    shutil.copyfile(SRC, out / guide.MD_NAME)
    shutil.copytree(IMG, out / "guide" / "img")
    shutil.copyfile(cache, out / "guide.pdf")
    return out / "guide.pdf"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brand", action="store_true", help="the clinic's copy: the name from brand.json instead of «Dental Desk»")
    ap.add_argument("--brand-file", default=str(ROOT / "app" / "brand.json"))
    ap.add_argument("--out-dir", default=str(ROOT / "release"))
    ap.add_argument("--app", metavar="DIR", help="the guide for the exe (build.ps1): Markdown, screenshots, guide.pdf")
    a = ap.parse_args()
    ver = guide.version(SRC.read_text(encoding="utf-8"))
    if a.app:
        out = app_copy(a.app, brand_title(a.brand_file))
    elif a.brand:
        if not Path(a.brand_file).exists():
            sys.exit(f"нет файла {a.brand_file}: клиентская версия собирается только там, где есть brand.json")
        title = brand_title(a.brand_file)
        out = make_pdf(title, Path(a.out_dir) / f"Руководство {title} {ver}.pdf")  # release\ keeps every version
    else:
        out = make_pdf(NEUTRAL, DOCS / f"Руководство {NEUTRAL}.pdf")
    print(out, round(out.stat().st_size / 1e6, 2), "МБ")


if __name__ == "__main__":
    main()
