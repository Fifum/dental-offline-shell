"""3.33.0 «Инструменты» on the computer: the section is loaded and reachable, every call of its screens is a method of the
Api, the equipment and material cards show «Как обрабатывать», the instrument and the set are opened in their own section
from anywhere, the sterilization form sends the sets of the load, uploads go in pieces the server takes, the colours are
the theme's (no turquoise) and the visual QA visits the new screens."""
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


html, appjs, stock = read("index.html"), read("app.js"), read("stock.js")
ins, how, css = read("instruments.js"), read("media-how.js"), read("styles-instruments.css")
eqcard, matcard, steril = read("stock-eqcard.js"), read("stock-matcard.js"), read("steril.js")

# ---- 1. loaded, in the menu after «Оборудование», with the rights of the section
order = [html.find(x) for x in ('src="stock-matcard.js', 'src="media-how.js', 'src="instruments.js')]
check("media-how.js and instruments.js load after the material card, the block before the section", -1 not in order and order == sorted(order), order)
check("styles-instruments.css is linked", 'href="styles-instruments.css?v=' in html)
eq_btn, ins_btn = html.find('data-view="equipment"'), html.find('data-view="instruments"')
check("the rail has «Инструменты» right after «Оборудование»", 0 < eq_btn < ins_btn and html.count('data-view=', eq_btn + 1, ins_btn) == 0, (eq_btn, ins_btn))
m = re.search(r'data-view="instruments" data-perm-any="([^"]+)"', html)
check("the rail button has the rights of the section", m and set(m.group(1).split(",")) == {"equipment", "stock_view", "stock_ops", "sterilization"}, m and m.group(1))
check("VIEW_PERM of «Инструменты»", re.search(r'instruments:\s*\["equipment", "stock_view", "stock_ops", "sterilization"\]', appjs))
check("«Инструменты» lives in the stock host", re.search(r'VIEW_HOST = \{[^}]*instruments: "stock"', appjs))
check("«Инструменты» can be the first screen", '"instruments"' in appjs[appjs.find("function firstView"):appjs.find("function firstView") + 400])
area = stock[stock.find("  instruments: {"):]
area = area[:area.find("\n  },") if "\n  }," in area else 2000]
tabs = re.findall(r'\["(ins_list|ins_sets|steril|ins_media|ins_off)"', area)
check("five tabs in the chosen order", tabs == ["ins_list", "ins_sets", "steril", "ins_media", "ins_off"], tabs)
check("the area opens on «Инструменты»", 'instruments: "ins_list"' in stock)
for k, fn in (("ins_list", "insList"), ("ins_sets", "insSets"), ("ins_media", "insMedia"), ("ins_off", "insOff")):
    check(f"loadStock draws {k}", re.search(rf'{k}\W[^\n]*{fn}', stock), k)
    check(f"{fn} is defined", f"function {fn}(" in ins or f"async function {fn}(" in ins, fn)

# ---- 2. every call of the new screens is a method of the Api (a typo would be «Неизвестное действие» in the clinic)
import main  # noqa: E402
calls = sorted(set(re.findall(r"\bapi\.([a-z_0-9]+)\s*\(", ins + how)))
missing = [c for c in calls if not callable(getattr(main.Api, c, None))]
check("the screens call only methods of the Api", calls and not missing, missing)
check("the upload uses the whole chain", {"media_upload_begin", "media_upload_chunk", "media_upload_end", "media_job", "media_upload_cancel"} <= set(calls), calls)

# ---- 3. the pieces of an upload fit the server
import media  # noqa: E402
m = re.search(r"Math\.min\(b\.chunk \|\| (\d+), (\d+)\)", how)
check("a piece is at most 4 MB and never above CHUNK_MAX", m and int(m.group(2)) <= 4 * 1024 * 1024 <= media.CHUNK_MAX, m and m.groups())
check("the server's body limit takes a piece in base64", media.CHUNK_MAX * 4 / 3 + 4096 < 25 * 1024 * 1024)
check("the file picker takes videos of the phone and PDFs", all(x in how for x in ("video/*", ".mov", ".mp4", "pdf")))
check("a title is asked before the upload", "askInput" in how[how.find("function howUpload"):how.find("function howUpload") + 1500] or
      "askInput" in how[how.find("async function howUpload"):how.find("async function howUpload") + 1500])
check("the compression shows «было → станет»", "было" in how and "станет" in how)

# ---- 4. «Как обрабатывать» in the three cards, instruments and sets opened in their own section
# 3.34: «Как обрабатывать» became the lessons of «База знаний» (tests/test_knowledge_ui_334.py checks them in detail)
check("the instrument card has the block of lessons", 'kbCardHtml("insKb")' in ins and 'kbCardMount("insKb", "equipment", e.id' in ins)
check("the set card has the block of lessons", 'kbCardHtml("isKb")' in ins and 'kbCardMount("isKb", "equipment", s.id' in ins)
check("the equipment card has the tab «Обучение», only for whoever learns", 'kbCardMount("eqKb", "equipment", e.id' in eqcard and re.search(r'kbCan\(\) \? \[\["learn"', eqcard))
check("the material card has the tab «Обучение», only for whoever learns", 'kbCardMount("mtKb", "material", m.id' in matcard and re.search(r'kbCan\(\) \? \[\["learn"', matcard))
check("an instrument or a set opened as equipment goes to its section", re.search(r'section === "instrument" \|\| [^\n]*section === "set"[^\n]*insOpenAny', eqcard) or
      re.search(r'insOpenAny\([^)]*\)', eqcard), "")
check("the equipment card can move an item to the instruments", "Перенести в инструменты" in eqcard and "eqToInstruments(" in eqcard)
check("the instrument card can move it back", "Вернуть в оборудование" in ins and "api.instrument_to_equipment(" in ins)

# ---- 5. the sterilization form sends the sets of the load
check("the form draws «Наборы в закладке»", "Наборы в закладке" in steril and "sterilSetsDraw(" in steril)
check("the form sends f.sets", re.search(r"f\.sets\s*=", steril))
import instruments  # noqa: E402
src = (ROOT / "app" / "instruments.py").read_text(encoding="utf-8")
fn = src[src.find("def steril_sets"):]
fn = fn[:fn.find("\n    def ", 10)]
check("steril_sets gives «Стерилен до»", '"sterile_until"' in fn, fn[:300])

# ---- 6. the theme: red and white, Inter, no turquoise, balanced braces; Cyrillic never broken mid-word
check("the CSS braces are balanced", css.count("{") == css.count("}"), (css.count("{"), css.count("}")))
turq = re.findall(r"#(?:0[0-9a-f]{2}[89a-f][0-9a-f]{2}|1[0-9a-f]{2}[a-f][0-9a-f]{2}|2[0-9a-f]a[0-9a-f]{3})\b", css.lower())
check("no turquoise or teal literals", not re.search(r"#(?:14b8a6|0d9488|0f766e|2dd4bf|5eead4|99f6e4|ccfbf1|0e7490|06b6d4)", css.lower()), turq)
check("accents come from the theme", "var(--accent" in css)
check("no word-break:break-all", "break-all" not in css and "break-all" not in ins and "break-all" not in how)
check("a select in a form never pushes its column (focus ring cut, 3.33 visual QA)", "minmax(0,1fr)" in css)

# ---- 7. the visual QA visits the new screens
vqa = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("the harness has the view", re.search(r'VIEWS = \[[^\]]*"instruments"', vqa, re.S))
for s in ("instruments/card", "instruments/card-play", "instruments/set-card", "instruments/upload-progress", "instruments/writeoff", "instruments/steril-form"):
    check(f"the harness opens {s}", f'"{s}"' in vqa, s)
check("the harness uploads a real clip and survives an older build", "UPLOAD_CLIP" in vqa and "typeof howMount" in vqa)

# ---- 8. the scripts parse (node --check), when node is here
node = shutil.which("node")
if node:
    for f in ("instruments.js", "media-how.js", "steril.js", "stock-eqcard.js", "stock-matcard.js", "stock.js"):
        r = subprocess.run([node, "--check", str(UI / f)], capture_output=True, text=True, encoding="utf-8")
        check(f"{f} parses", r.returncode == 0, r.stderr[-400:])
ast.parse((ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8"))

print(f"{OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
