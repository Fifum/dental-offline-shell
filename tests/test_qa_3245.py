"""3.24.5: what the QA pass of 3.24.4 found.

1. One id on two elements (3.24.0 gave the blocks of «Настройки» ids that were taken): «Помощник» and Ctrl+J toggled the
   block «Голос и ИИ» of «Настройки» instead of the assistant's panel (the block came out empty after one click and after
   every sign-out), and after «Касса» had been opened the links to «Касса (ККТ)» led into «Касса». The assistant's panel is
   #aiAssist now, the receipts of «Касса» are #cashFiscal; no id made by a script is an id of index.html (static check), no id
   occurs twice in the live document after every view and every section of «Настройки» (Edge), and tools/visual_qa_checks.js
   reports a duplicate id as a bug on every screen.
2. «Нормы списания» for a nurse, an assistant, a storekeeper and a stock manager: 403 «Недостаточно прав» (the tab read the
   price list `services`) — it reads `norm_services` (code and title, the right of the stock), `services` stays closed.
3. Five wrong PINs of one employee blocked the PIN of every employee at that computer for 60 s: counted per employee now, the
   computer only after PIN_IP_MAX_FAILS; a locked PIN greys the pad and leaves «Войти по паролю».
4. An expense of the day of 99 999 999 999 ₽ was written down: at most DAY_EXPENSE_MAX, a big sum and cash «из кассы» without an
   open shift are asked about.
5. Small ones: the phone greets by the first name, not the surname; the clinic build's name instead of «Dental Desk»; Ctrl+J in
   F1 and «Помощник» in Ctrl+K; the whole text of the sync pill in its tooltip; a number and its unit held together on the
   printed sheets; the yellow «Касса не подключена» line has its button."""
import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "app" / "ui"
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import daily  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
from main import Api  # noqa: E402
from server import ClinicServer  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:600]}")


def ui(n):
    return (UI / n).read_text(encoding="utf-8")


# ============================================================ 1. static: ids made by scripts
html = ui("index.html")
markup = lambda h: re.sub(r"<script\b.*?</script>", "", h, flags=re.S)  # noqa: E731 — the page itself, not its scripts' templates
static = re.findall(r'\bid="([A-Za-z][\w-]*)"', markup(html))
check("index.html has no id twice", len(static) == len(set(static)), sorted({i for i in static if static.count(i) > 1}))
clash = {}
for f in sorted(UI.glob("*.js")):
    s = f.read_text(encoding="utf-8")
    made = set(re.findall(r'\bid=\\?"([A-Za-z][\w-]*)\\?"', s)) | set(re.findall(r'\.id\s*=\s*["\']([A-Za-z][\w-]*)["\']', s))
    hit = made & set(static)
    if hit:
        clash[f.name] = sorted(hit)
check("no script makes an element with an id of index.html", not clash, clash)
for page in ("offline.html", "setup.html", "tablet.html"):
    ids = re.findall(r'\bid="([A-Za-z][\w-]*)"', markup(ui(page)))
    check(f"{page} has no id twice", len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1}))
ai, fis, bil = ui("ai.js"), ui("fiscal.js"), ui("billing.js")
check("the assistant's panel is #aiAssist", 'pn.id = "aiAssist"' in ai and '$("#aiAssist")' in ai and '"#aiPanel"' not in ai)
check("the receipts of «Касса» are #cashFiscal", '<div id="cashFiscal"></div>' in bil and 'id="fiscalPanel"' not in bil
      and '$("#cashFiscal")' in fis and '("#fiscalPanel' not in fis and fis.count('("#cashFiscal ') == 3)
check("…the blocks of «Настройки» keep their ids", 'id="aiPanel" class="panel" data-sec="ai"' in html
      and 'id="fiscalPanel" class="panel" data-sec="money"' in html)
check("the yellow «Касса не подключена» has the button to «Касса (ККТ)»", 'setLink("fiscalPanel", "Открыть кассу (ККТ)")' in fis)
vqa_js = (ROOT / "tools" / "visual_qa_checks.js").read_text(encoding="utf-8")
vqa = (ROOT / "tools" / "visual_qa.py").read_text(encoding="utf-8")
check("the visual QA reports one id on two elements as a bug", 'add("dup-id", "bug"' in vqa_js)
check("…and opens every section of «Настройки» and «Помощник»", "SET_SECS.map(s => s[0])" in vqa and "settingsGo('{s}'" in vqa
      and "aiToggle(true)" in vqa)

# ============================================================ 5. static: the small ones
lounge = ui("lounge.js")
check("F1 lists Ctrl+J «Помощник»", '["Ctrl J", "Помощник: спросите о записях, деньгах, пациентах"]' in lounge)
check("Ctrl+K has «Помощник»", 'kb: "Ctrl J"' in lounge and "run: () => aiToggle(true)" in lounge)
check("the sync pill's tooltip is its whole text", 'sc.title = [title.textContent, sub.textContent].filter(Boolean).join(" · ")' in ui("app.js"))
check("the assistant's local model is named by the build's brand", "Модель клиники «${esc(((S.status || {}).brand || {}).name" in ai
      and "«Dental Desk»</b>" not in ai)
for f, bad in (("stock_auto.py", "склад только в Dental Desk\""), ("stock.py", "оборудования Dental Desk\")"),
               ("clinic_ca.py", 'ORGANIZATION_NAME, "Dental Desk"'), ("clinic_ca.py", '"PayloadOrganization": "Dental Desk"')):
    check(f"{f}: the brand's name, not «Dental Desk»", bad not in (ROOT / "app" / f).read_text(encoding="utf-8"), bad)
import config  # noqa: E402
import stock_auto  # noqa: E402
check("«Не связан с Dentist Plus» names the build", stock_auto.MODES["off"].endswith(config.BRAND["name"]), stock_auto.MODES["off"])
css = ui("styles-staff.css")
check("the category of an expense is not cut at 1366 (its column is wide enough)", ".dx-add{display:grid;grid-template-columns:100px 224px minmax(140px,1fr) 220px auto auto;" in css)

NODE = r"""
const src = require('fs').readFileSync(process.argv[2], 'utf8'), st = require('fs').readFileSync(process.argv[3], 'utf8');
const pick = (s, a, b) => s.slice(s.indexOf(a), s.indexOf(b, s.indexOf(a)));
const load = code => (0, eval)(code.replace(/^const /gm, 'var '));  // at the top: its names are seen below
load(pick(src, 'const greetName', '\n};') + '\n};');
load(pick(st, 'const GLUE_UNIT', '\nconst DOC_KIND'));
console.log(JSON.stringify({
  g: [greetName('Белова Ирина Андреевна'), greetName('Белова Ирина Андреевна', true), greetName('Ирина'), greetName('Белова Ирина', true), greetName('')],
  u: [glueUnits('Карпула 1,7 мл'), glueUnits('Автоклав 23 л'), glueUnits('шприц 4 г'), glueUnits('Лампа 3 года'), glueUnits('Перчатки 100 шт.'), glueUnits('Скалер 2 мллл')]}));
"""
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
    tf.write(NODE)
try:
    out = json.loads(subprocess.run(["node", tf.name, str(ROOT / "phone" / "app.js"), str(UI / "stock.js")], capture_output=True,
                                    text=True, encoding="utf-8", timeout=60).stdout or "{}")
finally:
    os.unlink(tf.name)
NB = "\u00a0"
check("the phone greets «Ирина», «Ирина Андреевна», never the surname",
      out.get("g") == ["Ирина", "Ирина Андреевна", "Ирина", "Ирина", ""], out.get("g"))
check("a printed name keeps a number with its unit", out.get("u") == [f"Карпула 1,7{NB}мл", f"Автоклав 23{NB}л", f"шприц 4{NB}г", "Лампа 3 года",
                                                                    f"Перчатки 100{NB}шт.", "Скалер 2 мллл"], out.get("u"))
st = ui("stock.js")
check("…on «Остатки» (screen and print), the material inventory and the equipment inventory", st.count("glueUnits(esc(") >= 5 and ui("stock-nurse.js").count("glueUnits(esc(m.name))") >= 4)
check("«Нормы списания» read norm_services", "api.norm_services()" in st and 'api.services(""), api.norms()' not in st)
pf = ui("platform.js")
check("a locked PIN greys the pad and leaves «Войти по паролю»", "if (/заблокирован/i.test(msg)) lock(msg);" in pf
      and 'id="toLoginBig">Войти по паролю' in pf and "if (!locked && pin.length < 6)" in pf)


# ============================================================ server: norms, PIN, expenses
class W:
    def status(self): return {"running": False}
    def trigger(self): pass


d = dbm.DB()
demo.ensure_demo(d, force=True)
a = Api(d, W())
s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
srv = ClinicServer(a, d, port=PORT, host="127.0.0.1").start()


def call(kind, name, *args, token=""):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{kind}/{name}", data=json.dumps(list(args)).encode(),
                                 headers={"Content-Type": "application/json", "X-Session": token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


TD = call("auth", "bootstrap", {"name": "Белова Ирина Андреевна", "login": "dir", "password": "secret1"})[1]["token"]
ROLES = ("nurse", "assistant", "storekeeper", "stock_manager", "admin", "doctor")
TOK = {}
for role in ROLES:
    call("auth", "register", {"name": f"Сотрудник {role}", "login": role, "password": "secret1"})
    u = next(x for x in call("auth", "staff_list", token=TD)[1]["staff"] if x["login"] == role)
    call("auth", "staff_save", {"id": u["id"], "role": role, "status": "active"}, token=TD)
    TOK[role] = call("auth", "login", role, "secret1")[1]["token"]
svc_n = len(d.q("SELECT id FROM services WHERE active=1"))
for role in ROLES:
    code, rows = call("api", "norm_services", token=TOK[role])
    check(f"«Нормы списания»: {role} reads the services", code == 200 and len(rows) == svc_n and rows
          and set(rows[0]) == {"id", "code", "title", "category"}, (code, str(rows)[:200]))
    check(f"…and the norms ({role})", call("api", "norms", token=TOK[role])[0] == 200)
for role in ("nurse", "assistant", "storekeeper", "stock_manager"):
    check(f"…while the price list stays closed to {role}", call("api", "services", "", token=TOK[role])[0] == 403)

# --- PIN: one employee's mistakes never stop another at the same computer
call("auth", "set_pin", "secret1", "482615", token=TD)
call("auth", "set_pin", "secret1", "5937", token=TOK["nurse"])
tiles = {t["name"]: t["id"] for t in call("auth", "pin_users")[1]}
nid, did = tiles["Сотрудник nurse"], tiles["Белова Ирина Андреевна"]
msgs = [call("auth", "pin_login", nid, "0000")[1].get("error", "") for _ in range(5)]
check("the nurse's 5 wrong PINs lock her PIN", "ПИН заблокирован" in msgs[-1] and "Осталось попыток: 4" in msgs[0], msgs)
code, r = call("auth", "pin_login", did, "482615")
check("…the director signs in with the right PIN at once from the same computer", code == 200 and r.get("token"), (code, r))
code, r = call("auth", "pin_login", nid, "5937")
check("…the nurse's next try says «заблокирован», not «Подождите»", code == 403 and "заблокирован" in r.get("error", "")
      and "Подождите" not in r.get("error", ""), (code, r))
check("…and her tile says so", next(t for t in call("auth", "pin_users")[1] if t["id"] == nid)["locked"])
# the computer: guessing across many employees is stopped after PIN_IP_MAX_FAILS wrong PINs a minute
au2 = auth.Auth(d)
pins = []
for i in range(6):
    login = f"pinu{i}"
    call("auth", "register", {"name": f"Пин Сотрудник {i}", "login": login, "password": "secret1"})
    u = next(x for x in call("auth", "staff_list", token=TD)[1]["staff"] if x["login"] == login)
    call("auth", "staff_save", {"id": u["id"], "role": "assistant", "status": "active"}, token=TD)
    t = call("auth", "login", login, "secret1")[1]["token"]
    call("auth", "set_pin", "secret1", "2864", token=t)
    pins.append(u["id"])
errs = []
for n in range(getattr(auth, "PIN_IP_MAX_FAILS", 20) + 1):
    try:
        au2.pin_login(pins[n % 6], "0000", "10.1.1.1", "t")
    except auth.AuthError as e:
        errs.append((e.code, str(e)))
check("one computer: wrong PINs of many employees are stopped after PIN_IP_MAX_FAILS",
      errs[-1][0] == 429 and all(c != 429 for c, _ in errs[:-1]) and getattr(auth, "PIN_IP_MAX_FAILS", 0) == 20, errs[-3:])
try:
    ok = au2.pin_login(pins[5], "2864", "10.1.1.2", "t")
except auth.AuthError as e:
    ok = str(e)
check("…another computer is not stopped by it", isinstance(ok, dict) and ok.get("token"), ok)

# --- expenses of the day
code, r = call("api", "day_expense_save", {"amount": "99999999999", "category": "Хозяйственные расходы", "comment": "тест",
                                           "method": "Наличные из кассы"}, token=TOK["admin"])
check("an expense of 99 999 999 999 ₽ is refused", code >= 400 and "не больше" in r.get("error", ""), (code, r))
code, r = call("api", "day_expense_save", {"amount": "1 000 001", "category": "Прочее", "method": "Перевод"}, token=TOK["admin"])
check("…so is 1 000 001 ₽", code >= 400, (code, r))
code, r = call("api", "day_expense_save", {"amount": "350", "category": "Прочее", "comment": "вода", "method": "Перевод"}, token=TOK["admin"])
check("…an ordinary one is written", code == 200 and r.get("id"), (code, r))
code, r = call("api", "day_expenses", token=TOK["admin"])
check("the form knows the limit and whether a cash shift is open", code == 200 and r.get("max") == getattr(daily, "DAY_EXPENSE_MAX", -1)
      and r.get("shift_open") is False, (code, {k: r.get(k) for k in ("max", "shift_open")}))
dx = ui("daily.js")
check("the form asks about a big sum and about cash without a shift", "sum >= DX_BIG" in dx and "cash && !r.shift_open" in dx
      and "Кассовая смена не открыта" in dx)
if hasattr(srv, "stop"):
    srv.stop()


# ============================================================ live, in Edge: ids, «Помощник», «Голос и ИИ», «Касса (ККТ)»
LIVE = r"""
async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const dups = () => { const m = new Map(); document.querySelectorAll('[id]').forEach(e => { if (e.id) m.set(e.id, (m.get(e.id) || 0) + 1); });
    return [...m].filter(([, n]) => n > 1).map(([i]) => i); };
  const vis = el => !!el && !el.hidden && el.getClientRects().length > 0 && el.offsetHeight > 0;
  const out = {dups: {}};
  const views = ['schedule', 'patients', 'cash', 'marketing', 'lab', 'director', 'reports', 'accounting', 'shifts', 'staff', 'refs',
                 'journal', 'stock', 'equipment', 'inventory', 'guide'].filter(v => canView(v));
  for (const v of views) { show(v); await sleep(700); const x = dups(); if (x.length) out.dups[v] = x; }
  show('settings'); await sleep(500);
  for (const [sec] of SET_SECS) { settingsGo(sec, {flash: false}); await sleep(500); const x = dups(); if (x.length) out.dups['settings/' + sec] = x; }
  // «Помощник»: the button, Esc, Ctrl+J, ×
  show('schedule'); await sleep(300);
  $('#aiFab').click(); await sleep(600);
  out.fabOpens = vis($('#aiAssist')) && $('#aiFab').classList.contains('on') && !$('#aiPanel').hidden;
  $('#aiQ').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); await sleep(200);
  out.escCloses = !vis($('#aiAssist')) && !$('#aiFab').classList.contains('on') && !$('#aiPanel').hidden;
  document.dispatchEvent(new KeyboardEvent('keydown', {key: 'j', code: 'KeyJ', ctrlKey: true, bubbles: true})); await sleep(300);
  out.ctrlJOpens = vis($('#aiAssist'));
  $('#aiClose').click(); await sleep(200);
  out.xCloses = !vis($('#aiAssist'));
  out.dupsAfterAi = dups();
  show('settings'); settingsGo('ai', {flash: false}); await sleep(600);
  out.aiBlockAfterClick = vis($('#aiPanel')) && $('#aiPanel').offsetHeight > 60;
  // «Касса» once, then the links to «Касса (ККТ)»
  show('cash'); await sleep(1500);
  out.cashFiscal = !!$('#cashFiscal') && !!$('#cashFiscal .set-go[data-set-go="fiscalPanel"]');
  show('settings'); settingsGo('overview'); await sleep(300);
  settingsGo('fiscalPanel', {flash: false}); await sleep(400);
  out.kktGo = setSec === 'money' && vis($('#fiscalPanel'));
  show('cash'); await sleep(1500);
  const b = $('#cashFiscal .set-go'); if (b) b.click(); await sleep(900);
  out.kktYellowButton = S.view === 'settings' && setSec === 'money' && vis($('#fiscalPanel'));
  // the search: «диктовка» → «Голос и ИИ», whole
  settingsGo('overview'); await sleep(200);
  const inp = $('#setSearch'); inp.value = 'диктовка'; inp.dispatchEvent(new Event('input', {bubbles: true})); await sleep(400);
  const f = $('#setFound .sf-item'); if (f) f.click(); await sleep(600);
  out.searchAi = vis($('#aiPanel')) && $('#aiPanel').offsetHeight > 60;
  out.dupsEnd = dups();
  return out;
}"""
AFTER_RELOGIN = r"""
async () => { const sleep = ms => new Promise(r => setTimeout(r, ms));
  show('settings'); settingsGo('ai', {flash: false}); await sleep(700);
  const p = $('#aiPanel'); return {hidden: p.hidden, h: p.offsetHeight, fab: !!$('#aiFab') && !$('#aiFab').hidden,
    ids: [...document.querySelectorAll('#aiAssist')].length}; }"""
NURSE = r"""
async () => { const sleep = ms => new Promise(r => setTimeout(r, ms));
  const errs = []; const t0 = window.toast; window.toast = (m, bad) => { if (bad) errs.push(m); return t0(m, bad); };
  stockGo('stock', 'norms'); await sleep(1500);
  return {errs, table: !!document.querySelector('#stockBody table.tbl tr[data-s]'), forbidden: /Недостаточно прав/.test($('#stockBody').textContent)}; }"""


def live():
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("SKIP live part: playwright is not installed (run with .venv)")
        return
    tmp = Path(tempfile.mkdtemp(prefix="dd-qa3245-"))
    shutil.copytree(ROOT / "app", tmp / "app", ignore=shutil.ignore_patterns("brand.json", "brand.ico", "__pycache__"))
    (tmp / "data").mkdir()
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        port = so.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    env = dict(os.environ, DEV_DATA=str(tmp / "data"), PORT=str(port), PYTHONIOENCODING="utf-8")
    env.pop("DD_UPDATE_PUBKEY", None)
    proc = subprocess.Popen([sys.executable, str(tmp / "app" / "devserver.py")], env=env, cwd=str(tmp),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(90):
            try:
                urllib.request.urlopen(url, timeout=2)
                break
            except OSError:
                time.sleep(1)

        async def run():
            async with async_playwright() as play:
                br = await play.chromium.launch(channel="msedge")
                ctx = await br.new_context(viewport={"width": 1366, "height": 768}, locale="ru-RU", reduced_motion="reduce")
                await ctx.add_init_script("try { ['schedule.320','patients','cash','settings','patient'].forEach(k => localStorage.setItem('dd.hint.' + k, '1')); } catch (e) {}")
                page = await ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)[:200]))
                await page.goto(url)
                await page.wait_for_function("typeof authApi !== 'undefined'")
                await page.evaluate("""async () => { const r = await authApi.bootstrap({name: 'Белова Ирина Андреевна', login: 'director',
                  position: 'Директор', password: 'Qa-secret-1'}); sessionStorage.setItem(SESSION_KEY, r.token); }""")
                await page.reload()
                await page.wait_for_function("typeof S !== 'undefined' && S.day && ME && document.querySelector('#aiFab')", timeout=60000)
                await page.wait_for_timeout(2000)
                await page.evaluate("""async () => { await authApi.register({name: 'Новосельцева Анна Петровна', login: 'qa_nurse', role: 'nurse',
                  position: 'Медсестра', password: 'Qa-secret-2'});
                  const st = await authApi.staff_list(); const u = (st.staff || st).find(x => x.login === 'qa_nurse');
                  await authApi.staff_save({id: u.id, role: 'nurse', status: 'active', position: 'Медсестра'}); }""")
                r = await page.evaluate(LIVE)
                # sign out and back in without a restart (needLogin → aiStop hid the settings block before 3.24.5)
                await page.evaluate("() => needLogin()")
                await page.wait_for_selector("#aLogin", timeout=15000)
                await page.fill("#aLogin", "director")
                await page.fill("#aPass", "Qa-secret-1")
                await page.click("#af .btn")
                await page.wait_for_function("ME && document.querySelector('#authScreen').hidden", timeout=30000)
                await page.wait_for_timeout(1200)
                r2 = await page.evaluate(AFTER_RELOGIN)
                # the nurse: «Нормы списания»
                await page.evaluate("() => needLogin()")
                await page.wait_for_selector("#aLogin", timeout=15000)
                await page.fill("#aLogin", "qa_nurse")
                await page.fill("#aPass", "Qa-secret-2")
                await page.click("#af .btn")
                await page.wait_for_function("ME && ME.login === 'qa_nurse' && document.querySelector('#authScreen').hidden", timeout=30000)
                await page.wait_for_timeout(1200)
                r3 = await page.evaluate(NURSE)
                await br.close()
                return r, r2, r3, errors

        r, r2, r3, errors = asyncio.run(run())
        check("live: no id twice after every view and every section of «Настройки»", not r["dups"] and not r["dupsAfterAi"]
              and not r["dupsEnd"], {k: r[k] for k in ("dups", "dupsAfterAi", "dupsEnd")})
        check("live: «Помощник» opens its panel by the button, «Голос и ИИ» stays", r["fabOpens"], r)
        check("live: Esc closes it", r["escCloses"], r)
        check("live: Ctrl+J opens it, × closes it", r["ctrlJOpens"] and r["xCloses"], r)
        check("live: «Голос и ИИ» is whole after «Помощник»", r["aiBlockAfterClick"], r)
        check("live: «Касса» shows the receipts in #cashFiscal with its button", r["cashFiscal"], r)
        check("live: after «Касса» the link to «Касса (ККТ)» opens «Касса и оплаты»", r["kktGo"], r)
        check("live: the yellow line's button opens «Касса (ККТ)»", r["kktYellowButton"], r)
        check("live: the search «диктовка» shows «Голос и ИИ»", r["searchAi"], r)
        check("live: «Голос и ИИ» is whole after a sign-out and a sign-in", not r2["hidden"] and r2["h"] > 60 and r2["fab"]
              and r2["ids"] == 1, r2)
        check("live: the nurse's «Нормы списания» show the services, no «Недостаточно прав»", r3["table"] and not r3["errs"]
              and not r3["forbidden"], r3)
        check("live: no error on the page", not errors, errors[:5])
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


if "--static" not in sys.argv:
    live()

print(f"OK {OK[0]}, FAIL {len(FAIL)}")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
