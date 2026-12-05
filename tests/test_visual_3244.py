"""3.24.4: the visual QA before a release (tools/visual_qa.py) and what it found.

The clinic kept finding what the tests did not: text out of its box, a name broken in the middle on the sign-in screen, a red
outline cut by a scrolling box, the update dialog taller than a laptop, a menu that opened invisible, an ugly sticker.
tools/visual_qa.py opens every screen in Edge as three people, at 1366×768 and 1920×1080, light and dark, the phone app at
390×844, the menus, the update dialog and the printed sticker, and tools/visual_qa_checks.js looks for those defects. Here:
1. the checker itself on a page with each defect next to its good twin (Edge, a few seconds): every defect is found, no twin;
2. the fixes of what the first run found:
   - the focus ring inside the controls of a box that clips or scrolls (the menu, the bars of tabs, «Настройки», the tiles
     «Кто работает?», a visit's «⋮», «Что нового»);
   - a person's name never ends in «…» inside a word: «Фамилия И. О.», smaller, then two lines (fitNames, responsive.js);
   - «₽», a unit and «%» held to their number by a no-break space (money, qtyFmt, the equipment's percents);
   - «Быстрая статистика» of the stock in whole rubles (the sums ran out of their tiles);
   - the fields of the equipment's forms inside their card at 1366; «Сертификаты» on one line;
   - the sticker 40 × 30 mm: the name under the QR across the whole width, words never broken (eqStickerFit)."""
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "ui"
FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:600]}")


ui = lambda n: (UI / n).read_text(encoding="utf-8")  # noqa: E731
CHECKS = (ROOT / "tools" / "visual_qa_checks.js").read_text(encoding="utf-8")
HARNESS = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")

# ------------------------------------------------------------------ the harness
check("the harness: three people, two sizes, two themes, the phone", all(s in HARNESS for s in (
    "login_director", "login_pin", "login_password", "(1366, 768)", "(1920, 1080)", '("light", "dark")', "PHONE = (390, 844)")))
check("…the sign-in screens, the update dialog, the menus, the print", all(s in HARNESS for s in (
    "renderPinLogin", "update-dialog", "async def menus", "emulate_media(media=\"print\")", "eqPrintLabel", "mtPrintLabel")))
check("…the neutral copy of the program: no brand.json", 'ignore_patterns("brand.json"' in HARNESS and "assert not list((TMP / \"app\").rglob(\"brand.json\"))" in HARNESS)
check("…the report outside the repository by default", 'tempfile.gettempdir()) / "dd-visual-qa"' in HARNESS)
check("…fails the run on a bug", "sys.exit(1 if bugs else 0)" in HARNESS)
check("the checker looks for each kind", all(f'"{k}"' in CHECKS for k in (
    "clipped", "spill", "truncated", "word-break", "name-break", "unit-break", "ring", "offscreen", "hscroll", "cut-window")))

# ------------------------------------------------------------------ the checker on a page of known defects
SHEETS = ["styles.css", "styles-v2.css", "styles-brand.css", "styles-motion.css", "styles-theme.css", "styles-type.css", "styles-skin.css"]
PAGE = f"""<!DOCTYPE html><html lang="ru" data-theme="light"><head><meta charset="utf-8">
{''.join(f'<link rel="stylesheet" href="{(UI / s).as_uri()}">' for s in SHEETS)}
<style>body{{margin:0;padding:20px;font:14px/1.3 Inter,sans-serif}} .t{{margin:0 0 14px}}
.box{{width:120px;height:20px;overflow:hidden;white-space:nowrap}} .tile{{width:60px;background:#eee;white-space:nowrap}}
.narrow{{width:60px;overflow-wrap:anywhere}} .scr{{width:200px;height:60px;overflow:auto;padding:0}}
.scr button{{display:block;width:100%;outline:2px solid red}} .ring-in{{outline-offset:-2px}}
.menu{{position:fixed;top:740px;left:10px;width:200px;height:120px;background:#fff}}</style></head><body>
<div class="t box" id="clip">Очень длинный текст, обрезанный краем</div>
<div class="t box" style="text-overflow:ellipsis" id="ell">Константинопольская Анастасия Владимировна</div>
<div class="t tile" id="spill">1 310 937,50</div>
<div class="t narrow" id="brk">Константинопольская Анастасия</div>
<div class="t narrow" id="ok-brk">Ли Ян</div>
<div class="t" style="width:52px" id="unit">41&nbsp;490 ₽</div>
<div class="t" style="width:52px" id="ok-unit">41&nbsp;490<br>шт.</div>
<div class="t scr"><button id="ring">Кнопка</button></div>
<div class="t scr"><button class="ring-in" id="ok-ring">Кнопка</button></div>
<div class="menu" role="menu" id="off">Меню</div>
<div class="t box" style="height:auto;white-space:normal" id="ok-clip">Короткий</div>
</body></html>"""

try:
    from playwright.sync_api import sync_playwright
except ImportError as e:  # the developer's laptop has it (tools/screenshots.py)
    sync_playwright = None
    FAIL.append(f"playwright: {e}")

if sync_playwright:
    with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
        f = Path(d) / "page.html"
        f.write_text(PAGE, encoding="utf-8")
        b = p.chromium.launch(channel="msedge")
        page = b.new_page(viewport={"width": 1000, "height": 800})
        page.goto(f.as_uri())
        page.wait_for_timeout(300)
        res = page.evaluate(CHECKS, {})
        got = {(i["kind"], i["sel"].split("#")[-1].split(" ")[0]) for i in res["issues"]}
        kinds = lambda el: {k for k, s in got if s == el}  # noqa: E731
        check("clipped text is found", "clipped" in kinds("clip"), got)
        check("a name cut by «…» is found", "truncated" in kinds("ell"), got)
        check("text out of its tile is found", "spill" in kinds("spill"), got)
        check("a name broken in the middle is found", "name-break" in kinds("brk"), got)
        check("«₽» left alone on its line is found", "unit-break" in kinds("unit"), got)
        check("a ring cut by the box that scrolls is found", "ring" in kinds("ring"), got)
        check("a menu past the window's bottom is found", "offscreen" in kinds("off"), got)
        check("…and none of the good twins", not any(s.startswith("ok-") for _, s in got), got)
        b.close()

# ------------------------------------------------------------------ the fixes
lounge, resp, rcss = ui("styles-lounge.css"), ui("responsive.js"), ui("styles-responsive.css")
check("the focus ring inside the controls of the boxes that clip", re.search(
    r"\.rail \.nav:focus-visible,\.seg>button:focus-visible,\.set-nav button:focus-visible,\.pin-tile:focus-visible,#grid \.ev \.ev-k:focus-visible,\s*"
    r"#grid \.gh-band:focus-visible,\.ask-notes:focus-visible,\.eqc-crumbs \.linkbtn:focus-visible\{outline-offset:-2px\}", lounge))
check("fitNames: the chip, the visits, the doctors over the columns, the work schedule",
      'const FIT_NAMES = "#ucName,#grid .ev>b,#grid .gh-nm,.sh-tbl th.sh-p>b";' in resp)
check("…«Фамилия И. О.», then smaller (80 %), then two lines", "fioShort(full)" in resp and "base * 0.8" in resp
      and 'el.classList.add("fit-2l")' in resp and ".fit-2l{white-space:normal!important;overflow-wrap:normal;word-break:normal" in rcss)
check("the fitters measure at once, also with «reduce motion» (a transition of 120 ms on everything)",
      resp.count('el.style.transitionProperty = "none";') == 2)
check("…measured again on a resize, a new name and the fonts", "MutationObserver" in resp and 'addEventListener("resize"' in resp
      and "document.fonts.ready.then(all)" in resp)
check("the chip takes the whole name, the tooltip too", '$("#ucName").textContent = ME.name; $("#ucBtn").title = ME.name;' in ui("app.js"))
check("«₽» held to its number", '"\\u00a0₽"' in ui("app.js") and 'u ? "\\u00a0" + esc(u)' in ui("stock.js"))
check("the equipment's percents held to their numbers (the exports as they were)", "\\u00a0%" in ui("stock-eqsection.js")
      and "`${e.amort.percent} %`" in ui("stock-eqsection.js") and "12&nbsp;мес." in ui("stock-eqcard.js"))
check("«Быстрая статистика» in whole rubles, the exact sum in the tooltip", "const snSum = n =>" in ui("stock-nurse.js")
      and "${snSum(h.stats.income)}" in ui("stock-nurse.js") and 'title="${esc(money(n))}"' in ui("stock-nurse.js"))
eqs = ui("styles-eqsection.css")
check("the forms of the equipment fit their card", ".eqs-form2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));" in eqs
      and ".eqs-form2 .fl,.eqs-form2 .input{min-width:0;max-width:100%}" in eqs)
check("«Сертификаты» on one line: the column of the categories 212 px", ".eqs-dgrid{display:grid;grid-template-columns:212px" in eqs)
eqc, card = ui("styles-eqcard.css"), ui("stock-eqcard.js")
check("the sticker: the QR with the number and the clinic, the name under them", ".eq-sticker .eqs-nm{grid-column:1/-1;" in eqc
      and '<div class="eqs-id"><b>' in card and '<span class="eqs-nm">' in card)
check("…no word broken on it", "overflow-wrap:anywhere;hyphens:auto" not in eqc and "word-break:break-all" not in eqc)
check("…long names smaller, then cut after a whole word", "async function eqStickerFit" in card and "shrink(nm, nm, 4.5)" in card
      and 'words.pop(); nm.textContent = words.join(" ")' in card)
check("…measured with the letters of Inter", "document.fonts.load(`400 8px ${ff}`" in card)
check("…and with no animation of its letter", ".eq-sticker,.eq-sticker *{transition:none!important;animation:none!important}" in eqc)
check("…the material's label is the same sticker (3.32.1)", ".mt-sticker" not in eqc and "function stickerHtml(s)" in card)
check("the card's preview of the sticker: the name across the card", '<span class="eqc-label-nm">' in card
      and ".eqc-label-in>.eqc-label-nm{grid-column:1/-1;" in eqc)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
