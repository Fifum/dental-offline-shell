"""3.24.3: the update dialog with a long «Что нового» on a laptop's screen.

The clinic's laptop runs a program up to 3.10: its dialog «Обновить программу до версии …?» puts «Что нового» (the first
900 letters) into its text, has no height limit and no scrolling, and stands in the middle of the window. The notes of
3.24 are written in short lines (about 28 letters since 3.18.3), so they took twice as many lines in its column of 330 px:
the dialog grew to about 1100 px, its title and its buttons went past the top and the bottom of the screen, and the wheel
moved nothing («не прокручивается скролом вниз сообщение»).

- The feed gets only the newest part of «Что нового» (publish-update.ps1 -NewestOnly → update_sign.py --notes-newest):
  the dialog of 3.10 (a copy of its rules below) with the notes of 3.24.3 fits a 1366×768 laptop, with the whole file not.
- The program's own dialog (3.11+): the notes read as paragraphs and list items (short lines joined), the block of the
  notes shrinks first in a low window, the wheel anywhere over the dialog and the keys ↑ ↓ PgUp PgDn Home End scroll it.
Checked in Microsoft Edge (the engine of WebView2) by Playwright, light and dark."""
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "tools"))
import update_sign  # noqa: E402

UI = ROOT / "app" / "ui"
FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:600]}")


def body(src, start):
    """The text of the block that starts at `start` (up to its matching closing brace)."""
    i = src.index(start)
    j = src.index("{", i)
    depth = 0
    for k in range(j, len(src)):
        depth += {"{": 1, "}": -1}.get(src[k], 0)
        if depth == 0:
            return src[i:k + 1]
    raise ValueError(start)


ui = lambda n: (UI / n).read_text(encoding="utf-8")  # noqa: E731
app, motion = ui("app.js"), ui("styles-motion.css")
# the notes as the feed had them at 3.24.3: the parts of later releases on top (3.24.4 …) do not change what is checked here
ALL_NOTES = (ROOT / "docs" / "Что нового в версии 3.24.txt").read_text(encoding="utf-8-sig")
NOTES = ALL_NOTES[ALL_NOTES.index("Dental Desk 3.24.3 — "):]

# ------------------------------------------------------------------ the feed: only the newest part
newest = update_sign.newest_notes(NOTES)
check("newest part: 3.24.3 only", newest.startswith("Dental Desk 3.24.3 — ") and "3.24.2" not in newest, newest[:200])
now = update_sign.newest_notes(ALL_NOTES)
check("the newest part of the file today: one release, short", now.startswith("Dental Desk 3.24") and now.count("Dental Desk 3.") == 1
      and len(now) <= 400, now[:200])
check("newest part: short (the dialog of 3.10 cuts at 900 and cannot scroll)", len(newest) <= 400, len(newest))
check("newest part: no unbroken run longer than 20 letters", max(len(w) for w in newest.split()) <= 20, max(newest.split(), key=len))
check("newest part: whole file of 3.12 → its first part, the closing rule dropped",
      update_sign.newest_notes((ROOT / "docs" / "Что нового в версии 3.12.txt").read_text(encoding="utf-8-sig")).endswith("другого врача."))
check("newest part: a file of one part stays whole", update_sign.newest_notes("A 1.2.3 — x\n\n• a\n• b\n━━━━") == "A 1.2.3 — x\n\n• a\n• b")
pub = (ROOT / "publish-update.ps1").read_text(encoding="utf-8-sig")
check("publish-update.ps1 -NewestOnly → --notes-newest", "[switch]$NewestOnly" in pub and '"--notes-newest"' in pub)
check("update_sign.py takes --notes-newest", '"--notes-newest"' in (ROOT / "tools" / "update_sign.py").read_text(encoding="utf-8"))

# ------------------------------------------------------------------ the program's dialog: the code
al = app[app.index("function askLayer("):app.index("/** await ask(")]
check("wheel anywhere over the dialog scrolls the notes", 'el.addEventListener("wheel"' in al and "{passive: false}" in al)
check("keys scroll the notes", all(k in al for k in ("ArrowDown", "PageDown", "Home", "End")))
check("the notes' block shrinks first in a low window", ".ask.has-notes .ask-c{display:flex;flex-direction:column}" in motion
      and ".ask.has-notes .ask-c>.ask-notes{flex:0 1 auto;min-height:96px" in motion)
check("the dialog is never taller than the window (3.11)", "max-height:calc(100vh - 32px)" in motion)

# ------------------------------------------------------------------ in Edge
SHEETS = ["styles.css", "styles-v2.css", "styles-brand.css", "styles-motion.css", "styles-theme.css", "styles-type.css", "styles-skin.css"]
links = "".join(f'<link rel="stylesheet" href="{(UI / s).as_uri()}">' for s in SHEETS)
js = "\n".join([app[app.index("const $ = "):app.index("\n", app.index("const esc = "))],
                body(app, "const ASK_ICONS = ") + ";", body(app, "function notesHtml("), al,
                "const ask = (title, opts = {}) => askLayer({title, ...opts});"])
TEXT = ("Программа скачает обновление (15 МБ), проверит подпись разработчика, закроется, сохранит резервную копию и откроется "
        "уже новой версией. Это займёт несколько минут. Предупредите коллег, если они работают с этим компьютером.")
PAGE = f"""<!doctype html><html lang="ru" data-theme="light"><head><meta charset="utf-8">{links}
<style>.ask-wrap,.ask,.ask-ic{{animation:none!important}}</style></head><body><main style="height:2000px">screen</main>
<script>{js}
window.NOTES = {json.dumps(NOTES, ensure_ascii=False)};
window.show = () => {{ document.querySelectorAll(".ask-wrap").forEach(e => e.remove()); window.RES = undefined;
  ask("Обновить программу до версии 3.24.3?", {{ok: "Обновить", notes: NOTES, text: {json.dumps(TEXT, ensure_ascii=False)}}}).then(v => window.RES = v); }};
</script></body></html>"""

# the dialog of a program up to 3.10 (3.10.2's rules and markup): «Что нового» inside the text, no height limit
OLD_CSS = """.ask-wrap{position:fixed;inset:0;z-index:70;display:flex;align-items:center;justify-content:center;padding:24px;background:var(--scrim)}
.ask{width:min(440px,100%);background:var(--panel);border-radius:12px;padding:24px 24px 18px;display:grid;grid-template-columns:44px 1fr;gap:4px 16px}
.ask-ic{width:44px;height:44px;border-radius:50%}
.ask-c h3{margin:2px 0 6px;font-family:var(--font-d);font-weight:500;font-size:19px;letter-spacing:.02em;line-height:1.25}
.ask-c p{margin:0;color:var(--ink2);font-size:13.5px;line-height:1.55}
.ask-b{grid-column:1/-1;display:flex;justify-content:flex-end;gap:8px;margin-top:18px}.ask-b .btn{min-width:96px;justify-content:center;height:38px}"""
OLD_SHEETS = "".join(f'<link rel="stylesheet" href="{(UI / s).as_uri()}">' for s in SHEETS if s != "styles-motion.css")
OLD = f"""<!doctype html><html lang="ru" data-theme="light"><head><meta charset="utf-8">{OLD_SHEETS}<style>{OLD_CSS}</style></head><body>
<script>
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({{"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}}[c]));
window.old = notes => {{ document.querySelectorAll(".ask-wrap").forEach(e => e.remove());
  const text = {json.dumps(TEXT, ensure_ascii=False)} + "\\n\\nЧто нового:\\n" + notes.slice(0, 900) + (notes.length > 900 ? "…" : "");
  const el = document.createElement("div"); el.className = "ask-wrap";
  el.innerHTML = `<div class="ask"><div class="ask-ic"></div><div class="ask-c"><h3>Обновить программу до версии 3.24.3?</h3><p>${{esc(text).replace(/\\n/g, "<br>")}}</p></div>
    <div class="ask-b"><button class="btn ghost">Отмена</button><button class="btn">Обновить</button></div></div>`;
  document.body.appendChild(el);
  const r = el.firstElementChild.getBoundingClientRect(); return {{top: r.top, bottom: r.bottom, h: r.height, vh: innerHeight}}; }};
</script></body></html>"""

try:
    from playwright.sync_api import sync_playwright
except ImportError as e:  # the developer's laptop has it (tools/screenshots.py)
    sync_playwright = None
    FAIL.append(f"playwright: {e}")

if sync_playwright:
    with tempfile.TemporaryDirectory() as d, sync_playwright() as p:
        page_file, old_file = Path(d) / "page.html", Path(d) / "old.html"
        page_file.write_text(PAGE, encoding="utf-8")
        old_file.write_text(OLD, encoding="utf-8")
        b = p.chromium.launch(channel="msedge", headless=True)

        # --- the dialog the clinic's laptop draws (3.10), on 1366×768 (the window 1366×690)
        pg = b.new_page(viewport={"width": 1366, "height": 690})
        pg.goto(old_file.as_uri())
        before = pg.evaluate("n => old(n)", NOTES)
        check("3.10 with the whole notes of 3.24: past the screen (the clinic's photo)", before["h"] > before["vh"], before)
        after = pg.evaluate("n => old(n)", newest)
        check("3.10 with the feed's notes of 3.24.3: the whole dialog on the screen, title and buttons",
              after["top"] >= 0 and after["bottom"] <= after["vh"], after)
        pg.set_viewport_size({"width": 1280, "height": 600})
        after = pg.evaluate("n => old(n)", newest)
        check("…and on 1280×600", after["top"] >= 0 and after["bottom"] <= after["vh"], after)
        pg.close()

        # --- the program's dialog
        pg = b.new_page(viewport={"width": 1366, "height": 690})
        pg.goto(page_file.as_uri())
        J = pg.evaluate
        geo = """() => { const R = e => e.getBoundingClientRect(); const a = document.querySelector('.ask'), n = document.querySelector('.ask-notes'),
          c = document.querySelector('.ask-c'), h = document.querySelector('#askT'), y = document.querySelector('[data-a="yes"]');
          return {vh: innerHeight, top: R(a).top, bottom: R(a).bottom, title: R(h).top, yes: R(y).bottom, nw: R(n).width,
            nsh: n.scrollHeight, nch: n.clientHeight, nst: n.scrollTop, csh: c.scrollHeight, cch: c.clientHeight,
            bg: getComputedStyle(a).backgroundColor, panel: getComputedStyle(document.body).getPropertyValue('--panel').trim()}; }"""
        for w, h in ((1366, 690), (1536, 780), (1280, 600), (1024, 480)):
            pg.set_viewport_size({"width": w, "height": h})
            J("() => show()")
            pg.wait_for_timeout(80)
            g = J(geo)
            check(f"{w}×{h}: the whole dialog on the screen, title and buttons", g["top"] >= 0 and g["title"] >= 0 and g["yes"] <= g["vh"], g)
            check(f"{w}×{h}: only the notes scroll (no second scrollbar)", g["csh"] <= g["cch"] + 1 and g["nsh"] > g["nch"] + 50, g)
        check("the notes are wide (the dialog of 600 px), not a column of 330", g["nw"] >= 440, g["nw"])

        pg.set_viewport_size({"width": 1366, "height": 690})
        J("() => show()")
        pg.wait_for_timeout(80)
        html = J("() => document.querySelector('.ask-notes .nt').innerHTML")
        check("short lines joined: a list item is whole",
              "<li>Выпадающие списки (статья расхода, врач, филиал, способ оплаты) открываются в оформлении программы — в светлой и тёмной теме.</li>" in html,
              html[:400])
        check("short lines joined: no paragraph is a scrap of a sentence", not re.search(r"<p>[a-zа-яё]", html), re.findall(r"<p>[^<]{0,40}", html)[:5])
        vers = re.findall(r'<div class="nt-ver">([^<]+)</div>', html)
        check("each version heads its part", [v.split(" — ")[0] for v in vers] == ["Dental Desk 3.24.3", "Dental Desk 3.24.2", "Dental Desk 3.24.1",
                                                                                   "Dental Desk 3.24"], vers)
        check("every «•» is a list item", html.count("<li>") == len([x for x in NOTES.splitlines() if x.strip().startswith("•")]))

        # the wheel over the title and the text, not over the notes
        t = J("() => { const r = document.querySelector('#askT').getBoundingClientRect(); return [r.left + 40, r.top + r.height / 2]; }")
        pg.mouse.move(*t)
        pg.mouse.wheel(0, 240)
        pg.wait_for_timeout(120)
        g = J(geo)
        check("the wheel over the title scrolls «Что нового»", g["nst"] > 100, g["nst"])
        page_y = J("() => scrollY")
        check("…and not the screen under the dialog", page_y == 0, page_y)
        # the keys with the focus on «Обновить»
        J("() => document.querySelector('[data-a=\"yes\"]').focus()")
        pg.keyboard.press("End")
        g = J(geo)
        check("End: to the end of the notes", abs(g["nst"] - (g["nsh"] - g["nch"])) <= 2, g)
        pg.keyboard.press("Home")
        check("Home: to the top", J(geo)["nst"] == 0)
        pg.keyboard.press("PageDown")
        st = J(geo)["nst"]
        check("PgDn: a page down", st > 0.6 * J(geo)["nch"], st)
        pg.keyboard.press("ArrowDown")
        check("↓: a bit further", J(geo)["nst"] > st)
        pg.keyboard.press("PageUp")
        pg.keyboard.press("PageUp")
        check("PgUp: back up", J(geo)["nst"] == 0)
        check("the dialog stays open while scrolling", J("() => window.RES") is None and J("() => !!document.querySelector('.ask-wrap')"))
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(60)
        check("Enter is still «Обновить»", J("() => window.RES") is True)

        # dark
        J("() => document.documentElement.dataset.theme = 'dark'")
        J("() => show()")
        pg.wait_for_timeout(80)
        g = J(geo)
        check("dark: the dialog is the card's color", g["bg"] == "rgb(25, 28, 32)" and g["panel"].upper() == "#191C20", (g["bg"], g["panel"]))
        check("dark: on the screen", g["top"] >= 0 and g["yes"] <= g["vh"], g)
        b.close()

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
