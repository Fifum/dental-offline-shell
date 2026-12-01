"""3.23.1: one look for the action tiles of «Склад → Главная», «Касса» and «Оборудование → Обзор».

The screens had drifted apart (tinted tiles with a gradient in «Склад», flat ones with a red icon and a red-filled «Оплата
лечения» in «Касса», pink buttons in «Оборудование»). The clinic chose variant «Б» of three mock-ups: a calm card, the color
only in the square under the icon, by what the action does — tone-in comes in (green), tone-out goes out (red), tone-move
moves or is checked (blue), tone-doc a request or the shift (amber); none is filled. One helper (tiles.js: actTile, actTiles)
and one sheet (styles-tiles.css, the theme's tokens only). Static checks plus actTile run in node."""
import json
import re
import subprocess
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
        FAIL.append(f"{name} {info}")


ui = lambda n: (UI / n).read_text(encoding="utf-8")  # noqa: E731
html, js, css = ui("index.html"), ui("tiles.js"), ui("styles-tiles.css")
nurse, desk, eqs = ui("stock-nurse.js"), ui("cash-desk.js"), ui("stock-eqsection.js")

# ------------------------------------------------------------------ on the page
v = config.VERSION
sheets = re.findall(r'<link rel="stylesheet" href="([\w-]+\.css)\?v=', html)
scripts = re.findall(r'<script src="([\w-]+\.js)\?v=', html)
check("the sheet on the page with the version tag", f'<link rel="stylesheet" href="styles-tiles.css?v={v}">' in html)
check("…before the tokens and the skin (the skin stays last)", "styles-tiles.css" in sheets
      and sheets.index("styles-tiles.css") < sheets.index("styles-type.css") < sheets.index("styles-skin.css") == len(sheets) - 1, sheets[-4:])
check("…after the sheets of the screens it replaces", all(sheets.index("styles-tiles.css") > sheets.index(s)
      for s in ("styles-stocknurse.css", "styles-eqsection.css", "styles-cashdesk.css")))
check("the helper on the page with the version tag", f'<script src="tiles.js?v={v}"></script>' in html)
check("…after app.js (esc), before the screens that use it", "tiles.js" in scripts and scripts.index("app.js") < scripts.index("tiles.js")
      < min(scripts.index(s) for s in ("cash-desk.js", "stock-nurse.js", "stock-eqsection.js")))

# ------------------------------------------------------------------ the three screens use it
check("«Склад»: the four tiles are action tiles", "actTiles([snTile(" in nurse and "actTile({icon: SN_ICON[key]" in nurse
      and '"Действия склада"' in nurse)
check("«Склад»: the tones by meaning", 'SN_TONE = {receive: "in", issue: "move", use: "out", request: "doc"}' in nurse)
check("«Склад»: no right — the tile is disabled with the hint", "disabled: !ok" in nurse and "Нет прав — обратитесь к директору" in js)
check("«Склад»: the tiles still open their screens", 'data: {tile: key}' in nurse and '$$("[data-tile]", body)' in nurse
      and all(f in nurse for f in ("openReceiveScreen", "openIssueScreen", "openUseScreen", "openRequestScreen")))
check("«Касса»: the tiles are action tiles", "actTile({icon: ic, title, sub, tone: CD_TONE[k], data: {cd: k}})" in desk
      and 'actTiles(t, "Действия кассы")' in desk)
tone = re.search(r"CD_TONE = (\{[^}]*\})", desk)
tones = dict(re.findall(r'(\w+): "(\w+)"', tone.group(1))) if tone else {}
check("«Касса»: money in green, out red, handed over blue, the shift amber", tones == {
    "pay": "in", "adv": "in", "in": "in", "back": "out", "exp": "out", "out": "out", "give": "move", "close": "doc", "open": "doc"}, tones)
check("«Касса»: no tile is filled — «Оплата лечения» like the others", '"Принять оплату от пациента")' in desk
      and "main" not in re.search(r"const cdTile = [^\n]*", desk).group(0) and ".main" not in css)
check("«Касса»: the tiles keep their actions", '$$("[data-cd]", host)' in desk and all(
    w in desk for w in ("cdPay({})", "cdRefund()", "ctForm()", 'cashMove("in"', 'cashMove("out"', "closeShift(sh)", "cash_shift_open")))
check("«Оборудование → Обзор»: the quick actions are small action tiles", 'actTiles(acts.map(([k, ic, t, tone]) => actTile({icon: ic, title: t, tone, data: {act: k}})), "Быстрые действия", true)' in eqs)
check("«Оборудование»: the tones", all(f'"{t}", "{tn}"]' in eqs for t, tn in (
    ("Добавить оборудование", "in"), ("Печать QR-этикеток", "move"), ("Создать заявку на ремонт", "out"),
    ("Провести инвентаризацию", "move"), ("Запланировать ТО", "doc"))))

# ------------------------------------------------------------------ 3.23.2: «Лаборатория» has them too
lab, medcss = ui("lab.js"), ui("styles-medcard.css")
check("«Лаборатория»: the tiles on top of the screen", '<div id="labTiles">${labTiles()}</div>' in lab and 'actTiles(t, "Действия лаборатории")' in lab
      and "#labTiles{margin:0 0 14px}" in medcss)
check("…after app.js and tiles.js on the page", scripts.index("tiles.js") < scripts.index("lab.js"))
for title, sub, tn, key in (("Новый заказ-наряд", "Отправить работу в лабораторию", "move", "new"),
                            ("Принять работу", "Вернулась на примерку или готова", "in", "back"),
                            ("Оплатить лаборатории", "Отметить наряды и записать расход", "out", "pay"),
                            ("Лаборатории", "Справочник: телефоны и контакты", "doc", "dir")):
    check(f"«Лаборатория»: the tile «{title}», {tn}", f'title: "{title}", sub: "{sub}", tone: "{tn}", data: {{lab: "{key}"}}' in lab)
check("«Лаборатория»: the rights — orders with «lab», paying with «accounting»", lab.count('if (can("lab")) t.push(') == 2
      and 'if (can("accounting")) t.push(actTile({icon: LAB_IC.pay' in lab)
check("«Лаборатория»: the tiles do what the buttons did", all(w in lab for w in (
    "new: () => openLabOrder({}, loadLab)", "back: labReturn", 'S.labFilter = "unpaid"; await loadLab();', "dir: openLabsDir",
    '$$("[data-lab]", body)')))
check("«Лаборатория»: the toolbar has no buttons the tiles replace", 'id="labNew"' not in lab and 'id="labDir"' not in lab)
check("«Принять работу»: the open orders, «на примерку» and «Готова» by api.lab_status", "async function labReturn()" in lab
      and 'api.lab_orders("open", null)' in lab and 'data-st="fitting"' in lab and 'data-st="ready"' in lab and "api.lab_status(" in lab)
auth = (ROOT / "app" / "auth.py").read_text(encoding="utf-8")
check("…which the right «lab» guards on the server", '"lab_status": "lab"' in auth)
check("the icons of the lab: the line style of the program", all(s in lab for s in ('order: \'<svg viewBox="0 0 24 24">', 'class="fill-bg"')))

# ------------------------------------------------------------------ the old looks are gone
old = re.compile(r"\b(sn-tiles?|cd-tiles?|eqs-acts)\b(?!2)")
for f in sorted(UI.glob("*.js")) + sorted(UI.glob("*.css")) + sorted(UI.glob("*.html")):
    src = f.read_text(encoding="utf-8")
    check(f"{f.name}: no class of the old tiles", not old.search(src), old.findall(src)[:3])
check("the screens' heads keep their colors (sn-head)", ".sn-t-receive{--t:var(--ok)" in ui("styles-stocknurse.css")
      and '<i class="sn-t-${icon}">' in nurse)

# ------------------------------------------------------------------ the sheet
check("tokens only: no colors written in the sheet", not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", css))
check("four tones from the theme", all(f".tone-{t}{{--tone:var(--{k});--tone-bg:var(--{k}-soft);--tone-line:var(--{k}-line)}}" in css
                                       for t, k in (("in", "ok"), ("out", "accent"), ("move", "blue"), ("doc", "warn"))))
check("the card: the panel, a hairline, the radius of the program", "border:1px solid var(--line);border-radius:var(--r);background:var(--panel)" in css)
check("the icon in a colored square", ".act-tile>i{" in css and "background:var(--tone-bg);color:var(--tone)" in css)
check("four in a row or two, never three and one", "minmax(clamp(25% - 10px,(720px - 100%) * 999,50% - 7px),1fr)" in css)
check("the small tiles for a card", ".act-tiles.compact .act-tile{flex-direction:row" in css)
check("a hover, a press, the keyboard focus, a disabled tile", all(s in css for s in (
    ".act-tile:hover:not(:disabled)", ".act-tile:active:not(:disabled){transform:scale(.98)}", ".act-tile:focus-visible{outline:2px solid var(--accent)",
    ".act-tile:disabled{opacity:.45")))
check("less motion when the system asks", "@media (prefers-reduced-motion:reduce)" in css)


# ------------------------------------------------------------------ light and dark: every token is there, the icon is seen
def tokens(src):
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})", src))


brand, theme, typ = ui("styles-brand.css"), ui("styles-theme.css"), ui("styles-type.css")
light = {**tokens(brand[brand.index(":root{"):brand.index("}", brand.index(":root{"))]), **tokens(typ[typ.index("red and white"):typ.index("@media screen")])}
dark = {**light, **tokens(theme[theme.index(':root[data-theme="dark"]{'):theme.index("}", theme.index(':root[data-theme="dark"]{'))]),
        **tokens(typ[typ.index(':root[data-theme="dark"]{'):])}
used = set(re.findall(r"var\(--([\w-]+)", css)) - {"tone", "tone-bg", "tone-line", "ease-out", "r", "shadow-card"}


def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast(a, b):
    a, b = lum(a), lum(b)
    return (max(a, b) + .05) / (min(a, b) + .05)


for name, t in (("light", light), ("dark", dark)):
    check(f"{name}: every color of the sheet is a token of the theme", used <= set(t), used - set(t))
    for k in ("ok", "accent", "blue", "warn"):
        if k in t and f"{k}-soft" in t:
            c = contrast(t[k], t[f"{k}-soft"])
            check(f"{name}: the {k} icon is seen on its square (3:1)", c >= 3, round(c, 2))
    check(f"{name}: the title and the grey line readable on the card", contrast(t["ink"], t["panel"]) >= 7 and contrast(t["muted"], t["panel"]) >= 4.5)
check("dark: the squares are dark, not the light ones", all(lum(dark[f"{k}-soft"]) < .05 for k in ("ok", "accent", "blue", "warn")))

# ------------------------------------------------------------------ actTile in node
run = r"""
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
eval(require("fs").readFileSync(process.argv[2], "utf8") + ";globalThis.actTile = actTile; globalThis.actTiles = actTiles;");
const out = {
  big: actTile({icon: "<svg/>", title: "Оплата лечения", sub: "Принять оплату от пациента", tone: "in", data: {cd: "pay"}}),
  off: actTile({icon: "<svg/>", title: "Принять поставку", sub: "x", tone: "in", data: {tile: "receive"}, disabled: true}),
  odd: actTile({icon: "<svg/>", title: "X", tone: "pink", data: {act: 'a"b'}}),
  row: actTiles(["<b>1</b>"], "Действия кассы"),
  small: actTiles([], "Быстрые действия", true),
};
console.log(JSON.stringify(out));
"""
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "run.js").write_text(run, encoding="utf-8")
    r = subprocess.run(["node", str(Path(d) / "run.js"), str(UI / "tiles.js")], capture_output=True, text=True, encoding="utf-8")
if r.returncode:
    FAIL.append(f"node: {r.stdout[-400:]} {r.stderr[-800:]}")
else:
    o = json.loads(r.stdout)
    check("a tile: a button with the tone, the data, the icon hidden from readers, the title and the line",
          o["big"] == '<button type="button" class="act-tile tone-in" data-cd="pay"><i aria-hidden="true"><svg/></i><b>Оплата лечения</b>'
          '<small>Принять оплату от пациента</small></button>', o["big"])
    check("a tile without the right: disabled with the hint", ' disabled title="Нет прав — обратитесь к директору"' in o["off"], o["off"])
    check("an unknown tone falls to amber, the data is escaped, no line without a sub",
          'class="act-tile tone-doc"' in o["odd"] and 'data-act="a&quot;b"' in o["odd"] and "<small>" not in o["odd"], o["odd"])
    check("the row: a group with its name", o["row"] == '<div class="act-tiles" role="group" aria-label="Действия кассы"><b>1</b></div>', o["row"])
    check("the small row", o["small"].startswith('<div class="act-tiles compact" role="group"'), o["small"])

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
