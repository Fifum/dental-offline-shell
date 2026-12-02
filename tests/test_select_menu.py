"""3.25: our own list for every <select> of the program (select-menu.js, styles-select.css).

The list a <select> opened was the one of Windows (WebView2): black in the dark theme, a light grey bar on the chosen item,
long items cut. Now every select opens the theme's list (the clinic chose the calm variant «Б» of three mock-ups): the card's
color, the corners and the shadow of the menus, the item under the mouse grey, the chosen one grey and semibold with a red
check on the right, long items wrapped, opened upwards without room below, scrolled when long; the keys ↑ ↓ Home End PgUp
PgDn, Enter, Space, Esc and the first letters. The value and `change` stay the select's own.
Static checks of the pages and the sheet, then the helper driven in Microsoft Edge (the engine of WebView2) by Playwright
on a page with the program's own sheets: the mouse, the keys, a dialog under the list, the window's edges, both themes."""
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import config  # noqa: E402

UI = ROOT / "app" / "ui"
FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:600]}")


ui = lambda n: (UI / n).read_text(encoding="utf-8")  # noqa: E731
html, js, css, off = ui("index.html"), ui("select-menu.js"), ui("styles-select.css"), ui("offline.html")
v = config.VERSION

# ------------------------------------------------------------------ on the pages
sheets = re.findall(r'<link rel="stylesheet" href="([\w-]+\.css)\?v=', html)
scripts = re.findall(r'<script src="([\w-]+\.js)\?v=', html)
check("the sheet on the page with the version tag", f'<link rel="stylesheet" href="styles-select.css?v={v}">' in html)
check("…before the tokens and the skin (the skin stays last)", "styles-select.css" in sheets
      and sheets.index("styles-select.css") < sheets.index("styles-type.css") < sheets.index("styles-skin.css") == len(sheets) - 1, sheets[-4:])
check("the helper on the page with the version tag", f'<script src="select-menu.js?v={v}"></script>' in html)
check("…before the screens, so it serves every select from the start", "select-menu.js" in scripts
      and scripts.index("select-menu.js") < min(scripts.index(s) for s in ("daily.js", "finance.js", "stock.js", "lab.js", "cash-desk.js")))
check("the saved copy (offline.html) has it too, its sheet before the tokens", f'href="styles-select.css?v={v}"' in off
      and f'<script src="select-menu.js?v={v}"></script>' in off and off.index("styles-select.css") < off.index("styles-type.css"))
selects = sum(len(re.findall(r"<select\b", ui(f.name))) for f in UI.glob("*.js")) + html.count("<select")
check("the program's selects are many (all of them are served: one listener on the page)", selects > 150, selects)
check("no screen keeps the list of Windows", not any("data-native" in ui(f.name) for f in UI.glob("*.js") if f.name != "select-menu.js")
      and "data-native" not in html)

# ------------------------------------------------------------------ the helper and the sheet
check("one listener on the page for every select (the ones drawn later too)", 'addEventListener("mousedown"' in js
      and "querySelectorAll" not in js)
check("the value and the events are the select's own", "sel.selectedIndex = it.i" in js
      and 'new Event("input", {bubbles: true})' in js and 'new Event("change", {bubbles: true})' in js)
check("not for a list of lines, a select under data-native, a finger", "s.multiple" in js and "s.size > 1" in js
      and '[data-native]' in js and "(hover: none) and (pointer: coarse)" in js)
check("above the dialogs: the top layer", 'setAttribute("popover", "manual")' in js and "showPopover" in js)
check("the sheet: the theme's tokens only, no colors of its own", "#" not in re.sub(r"/\*.*?\*/", "", css, flags=re.S)
      and all(t in css for t in ("var(--panel)", "var(--line)", "var(--ink)", "var(--accent)", "var(--shadow-pop", "var(--r,")))
check("the sheet: long items wrap, never cut", "white-space:normal" in css and "overflow-wrap:anywhere" in css
      and "ellipsis" not in css and "nowrap" not in css)
check("the sheet: variant «Б» — the chosen item grey and semibold, the check on the right",
      re.search(r'\.sel-opt\[aria-selected="true"\]\{background:var\(--sel-on\);font-weight:600\}', css)
      and ".sel-opt>svg{order:2" in css and "--sel-on:var(--gray-soft)" in css)
check("the sheet: no mock-up variants left", "data-selv" not in css and "data-selv" not in js)
check("the sheet: calm with reduced motion", "prefers-reduced-motion:reduce" in css)

# ------------------------------------------------------------------ in Edge
CATS = ["Хозяйственные расходы", "Транспорт и доставка", "Материалы и закупки", "Ремонт и обслуживание", "Прочее", "Аренда",
        "Зарплата", "Зуботехническая лаборатория", "Коммунальные услуги", "Связь и интернет", "Реклама", "Налоги и взносы",
        "Банк и эквайринг", "Покупка оборудования"]
LONG = ("Приём: 02.12.2026, 10:30 · Константинопольская Анастасия Владимировна, стоматолог-ортопед · подтверждён "
        "администратором по телефону")
SHEETS = ["styles.css", "styles-v2.css", "styles-brand.css", "styles-motion.css", "styles-theme.css", "styles-select.css",
          "styles-type.css", "styles-skin.css"]


def opts(xs, sel=0):
    return "".join(f'<option value="{i}"{" selected" if i == sel else ""}>{x}</option>' for i, x in enumerate(xs))


PAGE = f"""<!DOCTYPE html><html lang="ru" data-theme="light"><head><meta charset="utf-8">
{''.join(f'<link rel="stylesheet" href="{(UI / s).as_uri()}">' for s in SHEETS)}
<style>body{{margin:0;padding:24px;height:1400px}}</style></head><body>
<form id="f"><select class="input" id="cat" style="width:170px">{opts(CATS)}</select>
<select class="input" id="grp" style="width:200px"><option value="">Все</option>
  <optgroup label="Терапия"><option value="t1">Пломба</option><option value="t2" disabled>Снято с продажи</option><option value="t3">Пульпит</option></optgroup>
  <optgroup label="Хирургия"><option value="h1">Удаление</option><option value="h2" hidden>Скрытая</option><option value="h3">Имплантация</option></optgroup></select>
<select class="input" id="long" style="width:180px"><option value="a">Без записи на приём</option><option value="b">{LONG}</option></select>
<select class="input" id="nat" data-native><option>1</option><option>2</option></select>
<select class="input" id="mul" multiple><option>1</option><option>2</option></select>
<select class="input" id="dis" disabled><option>1</option></select><fieldset disabled style="display:inline;border:0">
<select class="input" id="fsd"><option>1</option><option>2</option></select></fieldset></form>
<div class="modal-wrap" id="modal" style="z-index:40"><div class="modal" style="padding:20px">
  <select class="input" id="inm">{opts(["Наличные", "Карта", "СБП", "Перевод"])}</select></div></div>
<select class="input" id="bot" style="position:fixed;left:30px;bottom:12px;width:150px">{opts([f"Пункт {i}" for i in range(40)], 35)}</select>
<script>
window.LOG = [];
for (const id of ["cat", "grp", "long", "inm", "bot"]) {{
  const s = document.getElementById(id);
  s.addEventListener("change", () => LOG.push("change:" + id + ":" + s.value));
  s.addEventListener("input", () => LOG.push("input:" + id));
}}
document.addEventListener("keydown", e => {{ if (e.key === "Escape") LOG.push("page-esc"); if (e.key === "Enter") LOG.push("page-enter"); }});
document.addEventListener("click", e => {{ if (!document.getElementById("modal").contains(e.target)) LOG.push("click-outside"); }});
document.addEventListener("mousedown", e => {{ if (e.target.tagName === "SELECT") LOG.push("md:" + e.target.id + ":" + e.defaultPrevented); }});
document.getElementById("f").addEventListener("submit", e => {{ e.preventDefault(); LOG.push("submit"); }});
</script>
<script src="{(UI / 'select-menu.js').as_uri()}"></script></body></html>"""

try:
    from playwright.sync_api import sync_playwright
except ImportError as e:  # the developer's laptop has it (tools/screenshots.py)
    sync_playwright = None
    FAIL.append(f"playwright: {e}")

if sync_playwright:
    with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
        page_file = Path(d) / "page.html"
        page_file.write_text(PAGE, encoding="utf-8")
        b = p.chromium.launch(channel="msedge", headless=True)
        pg = b.new_page(viewport={"width": 1000, "height": 700})
        pg.goto(page_file.as_uri())
        J = pg.evaluate
        log = lambda: J("() => LOG.splice(0)")  # noqa: E731
        is_open = lambda: J("() => selMenu.isOpen()")  # noqa: E731
        pop = lambda: J("""() => { const p = document.getElementById('selPop'); if (!p) return null; const r = p.getBoundingClientRect();
          const cs = getComputedStyle(p); return {l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height, sh: p.scrollHeight,
          ch: p.clientHeight, sw: p.scrollWidth, cw: p.clientWidth, top: p.scrollTop, up: p.classList.contains('up'), bg: cs.backgroundColor,
          radius: cs.borderTopLeftRadius, shadow: cs.boxShadow, open: p.matches(':popover-open'), hidden: p.hidden,
          items: [...p.querySelectorAll('.sel-opt')].map(x => ({t: x.textContent, on: x.getAttribute('aria-selected') === 'true',
            act: x.classList.contains('act'), off: x.classList.contains('off'), h: x.getBoundingClientRect().height,
            ck: getComputedStyle(x.querySelector('svg')).visibility, fw: getComputedStyle(x).fontWeight, bg: getComputedStyle(x).backgroundColor,
            ckx: x.querySelector('svg').getBoundingClientRect().left - x.querySelector('span').getBoundingClientRect().left})),
          groups: [...p.querySelectorAll('.sel-grp')].map(x => x.textContent)}; }""")
        rect = lambda sel: J(f"() => document.querySelector('{sel}').getBoundingClientRect().toJSON()")  # noqa: E731
        J("() => document.getElementById('modal').hidden = true")

        # --- the mouse: the list opens instead of the one of Windows, by the field, with the chosen item checked
        pg.click("#cat")
        pg.wait_for_timeout(200)
        P, a = pop(), rect("#cat")
        check("a click opens our list (the press is taken from Windows' list)", is_open() and P and not P["hidden"] and P["open"], P and P["hidden"])
        check("…the press on the field is the list's (default prevented)", "md:cat:true" in log())
        check("…every item, in order", [x["t"] for x in P["items"]] == CATS, [x["t"] for x in P["items"]])
        check("…the chosen item checked, semibold and grey; the others not", P["items"][0]["on"] and P["items"][0]["ck"] == "visible"
              and int(P["items"][0]["fw"]) >= 600 and P["items"][0]["bg"] != "rgba(0, 0, 0, 0)"
              and not any(x["on"] or x["ck"] == "visible" for x in P["items"][1:]), P["items"][:2])
        check("…the check on the right of the text (variant «Б»)", P["items"][0]["ckx"] > 0, P["items"][0]["ckx"])
        check("…under the field, as wide as it at least, all fourteen without a scroll", abs(P["t"] - a["bottom"] - 4) <= 1
              and P["w"] >= a["width"] - 1 and P["sh"] <= P["ch"] + 1 and not P["up"], (P["t"], a["bottom"], P["w"], P["sh"], P["ch"]))
        check("…the theme's card: white, rounded, with a shadow", P["bg"] == "rgb(255, 255, 255)" and P["radius"] == "12px"
              and P["shadow"] != "none", (P["bg"], P["radius"]))
        pg.hover(".sel-opt >> nth=3")
        pg.mouse.move(*(lambda r: (r["x"] + 30, r["y"] + 8))(J("() => document.querySelectorAll('.sel-opt')[3].getBoundingClientRect().toJSON()")))
        P = pop()
        check("the item under the mouse softly grey", P["items"][3]["act"] and P["items"][3]["bg"] not in ("rgba(0, 0, 0, 0)", P["bg"]),
              P["items"][3])
        pg.click(".sel-opt >> nth=3")
        pg.wait_for_timeout(50)
        L = log()
        check("a click on an item chooses it: the select's value, input and change once, the list closed", not is_open()
              and J("() => document.getElementById('cat').value") == "3" and L.count("change:cat:3") == 1 and L.count("input:cat") == 1, L)
        check("…the focus back on the field, no click «outside» seen by the page",
              J("() => document.activeElement.id") == "cat" and "click-outside" not in L, L)
        pg.click("#cat")
        pg.click("#cat")
        check("a second press on the field closes the list", not is_open())
        pg.click("#cat")
        pg.click(".sel-opt >> nth=3")
        check("choosing the item already chosen: no change", "change:cat:3" not in log() and not is_open())
        frames = J("""async () => {
          let calls = 0; const raf = window.requestAnimationFrame;
          window.requestAnimationFrame = f => { calls++; return raf.call(window, f); };
          for (let i = 0; i < 6; i++) selMenu.open(document.getElementById(i % 2 ? "grp" : "cat"));  // one list after another, in one go
          await new Promise(r => setTimeout(r, 300)); calls = 0;
          let fr = 0, on = true; const tick = () => { fr++; if (on) raf.call(window, tick); }; raf.call(window, tick);  // the frames
          await new Promise(r => setTimeout(r, 500)); on = false;
          const n = calls; selMenu.close(); window.requestAnimationFrame = raf; return [n, fr]; }""")
        check("one list after another: one loop follows the open field (a call a frame), not one per list opened",
              0 < frames[0] <= frames[1] * 1.3 + 2, frames)

        # --- the keys
        pg.focus("#cat")
        pg.keyboard.press(" ")
        check("Space on the field opens the list", is_open())
        P = pop()
        check("…the chosen item is the active one", P["items"][3]["act"], [x["act"] for x in P["items"]])
        pg.keyboard.press("ArrowDown"); pg.keyboard.press("ArrowDown")
        pg.keyboard.press("Enter")
        L = log()
        check("↓ ↓ Enter chooses two items further; Enter does not reach the page (no submit)", J("() => document.getElementById('cat').value") == "5"
              and "change:cat:5" in L and "page-enter" not in L and "submit" not in L and not is_open(), L)
        pg.keyboard.press("Alt+ArrowDown")
        pg.keyboard.press("Home"); pg.keyboard.press("ArrowUp")
        check("Alt+↓ opens; Home goes to the first item and ↑ stays there", is_open() and pop()["items"][0]["act"])
        pg.keyboard.press("End")
        check("End goes to the last", pop()["items"][-1]["act"])
        pg.keyboard.press("Escape")
        L = log()
        check("Esc closes without a change and does not reach the page (a dialog under it stays)", not is_open()
              and J("() => document.getElementById('cat').value") == "5" and "page-esc" not in L and not any(x.startswith("change") for x in L), L)
        act = lambda: next((x["t"] for x in pop()["items"] if x["act"]), None)  # noqa: E731

        def type_ru(text):  # Russian letters as WebView2 gives them (Playwright presses only the keys of a US keyboard)
            for ch in text:
                J("""ch => { const t = document.activeElement || document.body;
                  for (const type of ['keydown', 'keyup']) t.dispatchEvent(new KeyboardEvent(type, {key: ch, bubbles: true, cancelable: true})); }""", ch)
        pg.keyboard.press("F4")
        type_ru("з")
        first = act()
        type_ru("з")
        second = act()
        check("a letter finds the next item beginning with it, the same letter again the one after", first == "Зарплата"
              and second == "Зуботехническая лаборатория", (first, second))
        pg.wait_for_timeout(1000)
        type_ru("ре")
        check("letters typed together find the next item beginning with them (from «Зуботехническая…»)", act() == "Реклама", act())
        pg.wait_for_timeout(1000)
        type_ru("свя")
        type_ru(" ")
        check("…Space while typing is a letter, not a choice", is_open() and act() == "Связь и интернет", act())
        pg.wait_for_timeout(1000)
        pg.keyboard.press(" ")
        check("Space after a pause chooses", not is_open() and J("() => document.getElementById('cat').value") == "9")
        pg.keyboard.press("ArrowDown")
        check("↓ on a closed field changes it as it always did (no list)", not is_open() and J("() => document.getElementById('cat').value") == "10")
        log()
        pg.keyboard.press("Space")
        pg.keyboard.press("Tab")
        check("Tab closes the list and goes on", not is_open() and J("() => document.activeElement.id") == "grp")

        # --- groups, disabled and hidden items, a long item
        pg.click("#grp")
        P = pop()
        check("the groups as headings, the hidden item left out", P["groups"] == ["Терапия", "Хирургия"]
              and [x["t"] for x in P["items"]] == ["Все", "Пломба", "Снято с продажи", "Пульпит", "Удаление", "Имплантация"], P)
        check("…the disabled item greyed", P["items"][2]["off"] and not P["items"][1]["off"])
        pg.keyboard.press("ArrowDown"); pg.keyboard.press("ArrowDown")
        check("↓ steps over the disabled item", act() == "Пульпит", act())
        pg.click(".sel-opt >> nth=2", force=True)
        check("a click on the disabled item chooses nothing", is_open() and J("() => document.getElementById('grp').value") == "")
        pg.keyboard.press("Enter")
        check("…Enter on «Пульпит»", J("() => document.getElementById('grp').value") == "t3")
        pg.click("#long")
        P = pop()
        check("a long item is whole: wrapped in the list, never cut, no sideways scroll", P["items"][1]["t"] == LONG
              and P["items"][1]["h"] > P["items"][0]["h"] * 1.6 and P["sw"] <= P["cw"] and P["r"] <= 1000 - 8, (P["items"][1]["h"], P["sw"], P["cw"]))
        check("…the list wider than its narrow field, up to 460 px", 180 < P["w"] <= 461, P["w"])
        pg.keyboard.press("Escape")

        # --- the window's edges: no room below — upwards; a long list scrolls to the chosen item
        pg.click("#bot")
        pg.wait_for_timeout(250)  # the list's own 150 ms of appearing
        P, a = pop(), rect("#bot")
        check("no room below: the list opens upwards, over its field, inside the window", P["up"] and abs(P["b"] - (a["top"] - 4)) <= 1
              and P["t"] >= 8 - 0.5, (P["t"], P["b"], a["top"]))
        check("…forty items scroll, the list no taller than 500 px", P["sh"] > P["ch"] and P["h"] <= 500.5, (P["sh"], P["ch"], P["h"]))
        it = J("() => { const p = document.getElementById('selPop'), x = p.querySelectorAll('.sel-opt')[35]; return [x.offsetTop, x.offsetHeight, p.scrollTop, p.clientHeight]; }")
        check("…the chosen item (35) in sight", it[2] <= it[0] and it[0] + it[1] <= it[2] + it[3], it)
        pg.keyboard.press("PageDown")
        check("PgDn goes a page further", (act() or "") > "Пункт 36", act())
        pg.keyboard.press("Escape")
        J("() => { const s = document.getElementById('bot'); s.style.left = ''; s.style.right = '6px'; }")
        pg.click("#bot")
        P = pop()
        check("by the right edge: the list stays inside the window", P["r"] <= 1000 - 8 + 0.5 and P["l"] >= 8, (P["l"], P["r"]))
        pg.mouse.wheel(0, 200)
        pg.wait_for_timeout(50)
        check("a wheel outside the list closes it", not is_open())
        J("() => scrollTo(0, 0)")

        # --- a dialog: the list is over it, and a click in the list is not a click on the dialog's backdrop
        J("() => document.getElementById('modal').hidden = false")
        pg.click("#inm")
        P = pop()
        hit = J("""() => { const p = document.getElementById('selPop'), r = p.getBoundingClientRect();
          return p.contains(document.elementFromPoint(r.left + r.width / 2, r.top + 10)); }""")
        check("in a dialog: the list in the top layer, over the dialog", P["open"] and hit)
        pg.click(".sel-opt >> nth=2")
        check("…chosen, the dialog still open", J("() => document.getElementById('inm').value") == "2"
              and J("() => !document.getElementById('modal').hidden"))
        pg.click("#inm")
        J("() => document.getElementById('inm').remove()")
        pg.wait_for_timeout(100)
        check("the field is gone (the dialog redrawn): the list closes", not is_open())
        J("() => document.getElementById('modal').hidden = true")

        # --- pressed on the field, let go over an item (as with the list of Windows)
        a = rect("#cat")
        pg.mouse.move(a["x"] + 20, a["y"] + 10)
        pg.mouse.down()
        pg.wait_for_timeout(300)
        r6 = J("() => document.querySelectorAll('.sel-opt')[6].getBoundingClientRect().toJSON()")
        pg.mouse.move(r6["x"] + 30, r6["y"] + 8, steps=4)
        pg.mouse.up()
        check("press, drag to «Зарплата», let go: chosen", J("() => document.getElementById('cat').value") == "6" and not is_open())

        # --- not ours
        log()
        pg.click("#nat")
        pg.keyboard.press("Escape")
        check("a select under data-native keeps the list of Windows", not is_open() and "md:nat:false" in log())
        pg.click("#mul >> option >> nth=1")
        check("a list of lines (multiple) is left alone", not is_open())
        pg.click("#dis", force=True); pg.click("#fsd", force=True)
        check("a disabled select, a select in a disabled fieldset: nothing opens", not is_open())

        # --- the dark theme
        J("() => document.documentElement.dataset.theme = 'dark'")
        pg.click("#cat")
        P = pop()
        panel = J("() => getComputedStyle(document.body).getPropertyValue('--panel').trim()")
        check("dark: the list is graphite (the card's --panel), not black or white", P["bg"] == "rgb(25, 28, 32)" and panel.upper() == "#191C20",
              (P["bg"], panel))
        on, other = P["items"][6], P["items"][7]
        check("dark: the chosen item lighter than the card, its check seen", on["on"] and on["bg"] not in (P["bg"], "rgba(0, 0, 0, 0)")
              and on["ck"] == "visible" and other["bg"] == "rgba(0, 0, 0, 0)", (on, other))
        pg.keyboard.press("Escape")
        b.close()

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
