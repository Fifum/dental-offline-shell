"""README screenshots on demo data: python tools/screenshots.py -> docs/screenshots/*.png

The program runs from a copy of app/ and phone/ without brand.json — the neutral «Dental Desk», never a clinic's name or
mark — against a throw-away data folder in demo mode (an invented clinic, no real patient). Playwright drives it in
Microsoft Edge (the engine of WebView2): the screens of the computer at 1440×900 ×2, and the stock app of a phone as the
computer gives it on the clinic's Wi-Fi (/s/) at 390×844 ×3, three phone screens put side by side in one picture.
The test director's password and the test phone's PIN are random and live only in the throw-away folder.
Needs playwright and pillow in the project's venv and Microsoft Edge (the `msedge` channel).
"""
import hashlib
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
TMP = Path(tempfile.mkdtemp(prefix="dd-shots-"))
DATA = TMP / "data"
PASS = "Shots-" + secrets.token_hex(8)
PHONE = {"id": "shots-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32),
         "pin": "".join(secrets.choice("23456789") for _ in range(6))}
DIRECTOR = "Белова Ирина Андреевна"

# --------------------------------------------------------------- the neutral copy of the program and its server
shutil.copytree(ROOT / "app", TMP / "app", ignore=shutil.ignore_patterns("brand.json", "brand.ico", "__pycache__"))
shutil.copytree(ROOT / "phone", TMP / "phone", ignore=shutil.ignore_patterns(".vercel", "node_modules"))
assert not list((TMP / "app").rglob("brand.json")), "the copy must not carry a clinic's brand"
DATA.mkdir()
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
URL = f"http://127.0.0.1:{PORT}/"
env = dict(os.environ, DEV_DATA=str(DATA), PORT=str(PORT))
env.pop("DD_UPDATE_PUBKEY", None)
srv = subprocess.Popen([str(PY), str(TMP / "app" / "devserver.py")], env=env, cwd=str(TMP),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

PREP = """async (o) => {
  ['schedule.320', 'patients', 'cash', 'settings', 'patient'].forEach(k => localStorage.setItem('dd.hint.' + k, '1'));
  await api.save_settings({clinic: {name: 'ООО «Улыбка Плюс»', address: 'г. Примерск, ул. Садовая, 1', inn: '9300000000',
    ogrn: '1229300000000', license: '№ Л041-00000 от 01.02.2023', director: 'главного врача Беловой И. А.', phone: '+7 900 000-00-00'}});
  const today = S.day, ago = n => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);
  // the patient of the first visit of the day with an allergy (the demo clinic is invented)
  const day = await api.day(today, null);
  const first = (day.visits || []).filter(v => !v.local).sort((a, b) => a.start.localeCompare(b.start));
  let pid = null, visit = null;
  for (const v of first) { const p = await api.patient(v.patient_id); const al = String((p && p.data && p.data.allergies) || '').trim(); if (al && !/^(нет|no|none|-|—|не выявлено|отрицает)$/i.test(al)) { pid = p.id; visit = v; break; } }
  if (!pid) { visit = first[0]; pid = visit.patient_id; }
  const doc = String(visit.doctor_id || '11');
  await api.save_record({patient_id: pid, visit_id: visit.id, doctor_id: doc, date: today,
    complaints: 'Боль от холодного и сладкого в зубе 3.6, проходит после устранения раздражителя.',
    anamnesis: 'Зуб ранее не лечен.',
    objective: 'На жевательной поверхности 3.6 кариозная полость в пределах дентина, зондирование болезненно по эмалево-дентинной границе, перкуссия безболезненна.',
    diagnoses: [{code: 'K02.1', title: 'Кариес дентина', tooth: '36'}],
    teeth: {'36': 'Пломба', '26': 'Коронка', '46': 'Кариес', '18': 'Отсутствует', '28': 'Отсутствует', '47': 'Имплант', '15': 'Пломба'},
    treatment: 'Инфильтрационная анестезия: артикаин 4% 1,7 мл. Препарирование, медикаментозная обработка. Пломба из светоотверждаемого композита. Окклюзия проверена.',
    recommendations: 'Не принимать пищу 2 часа. Чистка зубов 2 раза в день, ирригатор. Контрольный осмотр через 6 месяцев.'});
  const iid = await api.save_invoice({patient_id: pid, visit_id: visit.id, doctor_id: doc, items: [
    {title: 'Лечение кариеса (пломба, светоотверждаемый композит)', code: 'A16.07.002.001', price: 5500, qty: 1, tooth: '36'},
    {title: 'Анестезия инфильтрационная', code: 'B01.003.004.002', price: 500, qty: 1},
    {title: 'Профессиональная гигиена полости рта', code: 'A16.07.051', price: 4500, qty: 1}]});
  await api.add_payment({invoice_id: iid, amount: 6000, method: 'Карта'});
  try { await api.cash_shift_open({open_cash: 5000}); } catch (e) {}
  // two more deliveries of one material from two suppliers: the card's history of suppliers and the best price
  const sup = await api.suppliers();
  const comp = (await api.materials('', false, false, null)).find(m => /Композит/i.test(m.name));
  const s1 = await api.save_supplier({name: 'ООО «МедТорг»', phone: '+7 900 000-55-10', inn: '9300000011'});
  const ds = sup.find(x => /Дентал Снаб/.test(x.name)) || sup[0];
  if (ds) await api.stock_receive({supplier_id: ds.id, number: '0977', date: ago(150), lines: [{material_id: comp.id, qty: 16, price: 325, lot: 'B1705', expires: ago(-390)}]});
  await api.stock_receive({supplier_id: typeof s1 === 'object' ? s1.id : s1, number: 'МТ-2210', date: ago(80), lines: [{material_id: comp.id, qty: 24, price: 295, lot: 'C2409', expires: ago(-480)}]});
  await api.equipment_list('', false);
  return {pid, mid: comp.id};
}"""

SCROLL_TAB = """(y) => {
  let el = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Формула' && b.offsetParent);
  while (el && !(el.scrollHeight > el.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(el).overflowY))) el = el.parentElement;
  (el || document.scrollingElement).scrollTop = y;
}"""
SCROLL_TO = """(text) => {
  const el = [...document.querySelectorAll('h2, h3, h4, div, span')].find(b => b.childElementCount < 4 && b.textContent.trim() === text && b.offsetParent);
  if (el) el.scrollIntoView({block: 'start'});
}"""


def prep_db():
    """Straight from the throw-away database: a useful life for the demo equipment (so the cards show depreciation)
    and one phone of the test director for the stock app on /s/ (the cloud of the stock is never asked)."""
    os.environ["LOCALAPPDATA"] = str(DATA)
    sys.path.insert(0, str(TMP / "app"))
    import auth
    import phone_lan
    c = sqlite3.connect(DATA / "DentalDesk" / "clinic.db", timeout=30)
    c.executescript(phone_lan.SCHEMA)
    life = {"Установки": 120, "Стерилизация": 84, "Диагностика": 84, "Инженерное": 96, "Гигиена": 60, "Эндодонтия": 60, "Наконечники": 36}
    for cat, n in life.items():
        c.execute("UPDATE equipment SET useful_months=? WHERE category=? AND COALESCE(useful_months,0)=0", (n, cat))
    c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
              "VALUES(?,?,?,?,?,0,datetime('now'),datetime('now'))",
              (PHONE["id"], "Телефон", "director", auth.hash_password(PHONE["pin"]), hashlib.sha256(PHONE["token"].encode()).hexdigest()))
    c.commit()
    c.close()


def shot(page, name, wait=1200):
    page.wait_for_timeout(wait)
    page.evaluate("() => { document.querySelectorAll('.hint-bar').forEach(h => h.remove()); try { toastHide(); } catch (e) {} }")
    page.wait_for_timeout(500)
    page.screenshot(path=str(TMP / f"{name}.png"))
    print("shot", name)


def computer(play):
    b = play.chromium.launch(channel="msedge")
    page = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=2, color_scheme="light").new_page()
    page.goto(URL)
    page.wait_for_function("typeof authApi !== 'undefined'")
    page.wait_for_timeout(800)
    page.evaluate("""async ([name, pw]) => {
      const r = await authApi.bootstrap({name, login: 'director', position: 'Директор', password: pw});
      sessionStorage.setItem(SESSION_KEY, r.token); }""", [DIRECTOR, PASS])
    page.reload()
    page.wait_for_function("typeof S !== 'undefined' && S.day")
    page.wait_for_timeout(2500)
    ids = page.evaluate(PREP)
    page.reload()
    page.wait_for_timeout(3000)
    page.evaluate("() => show('director')")
    shot(page, "02-director", 2500)  # before the useful life of the equipment: the demo month is young, its profit small
    prep_db()
    page.reload()
    page.wait_for_timeout(3000)
    pid = ids["pid"]

    page.evaluate("async () => { show('schedule'); await loadDay(); }")
    page.wait_for_timeout(1500)
    page.evaluate("() => { const w = document.querySelector('.sched-wrap'); if (w) w.scrollTop = 40 * PX; }")
    shot(page, "01-schedule")
    page.evaluate("async (id) => { await openPatient(id, 'schedule', 'visits'); }", pid)
    shot(page, "03-patient-card")
    page.evaluate("async (id) => { await openPatient(id, 'schedule', 'formula'); }", pid)
    page.wait_for_timeout(800)
    page.evaluate(SCROLL_TAB, 64)
    shot(page, "04-dental-formula")
    page.evaluate("async (id) => { const r = (await api.patient(id)).records[0]; await openRecord({patient_id: id, id: r.id}); }", pid)
    shot(page, "05-medical-record")
    page.evaluate("() => closeModal()")
    page.evaluate("async (id) => { await openDocFill({patient_id: id, template_id: 'doc_contract', doctor_id: '11'}); "
                  "const i = document.querySelector('.df-in'); if (i) { i.value = '125/12'; i.dispatchEvent(new Event('input')); } }", pid)
    shot(page, "06-document")
    page.evaluate("() => closeModal()")
    page.evaluate("async (id) => { const i = (await api.patient(id)).invoices.filter(x => x.kind !== 'plan')[0]; "
                  "await openInvoice({patient_id: id, id: i.id}); }", pid)
    shot(page, "07-invoice")
    page.evaluate("() => closeModal()")
    page.evaluate("() => show('cash')")
    shot(page, "08-cash-desk", 2000)
    page.evaluate("() => stockGo('stock', 'home')")
    shot(page, "09-stock", 2000)
    page.evaluate("async (id) => { await openMaterial(id); }", ids["mid"])
    page.wait_for_timeout(2000)
    page.evaluate("() => mtTab('buy')")
    shot(page, "10-material-card", 1500)
    page.evaluate("() => { S.eqOpen = null; stockGo('equipment', 'eq_overview'); }")
    shot(page, "11-equipment", 2000)
    eid = page.evaluate("async () => (await api.equipment_list('', false)).find(e => /установк/i.test(e.name))?.id")
    page.evaluate("async (id) => { await openEquipment(id); }", eid)
    page.wait_for_timeout(1500)
    page.evaluate("() => document.querySelectorAll('*').forEach(e => { if (e.scrollTop) e.scrollTop = 0; })")
    shot(page, "12-equipment-card")
    page.evaluate(SCROLL_TO, "Инвентарная этикетка")
    shot(page, "13-equipment-qr-label")
    b.close()


def phone(play):
    b = play.chromium.launch(channel="msedge")
    page = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3, is_mobile=True, has_touch=True).new_page()
    page.goto(URL + "s/")
    page.evaluate("""([d, name]) => localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token, login: 'director',
        name, role_title: 'Директор'}))""", [PHONE, DIRECTOR])
    page.goto(URL + "s/#/pin")
    page.reload()
    page.wait_for_timeout(2500)
    for ch in PHONE["pin"]:
        page.get_by_role("button", name=ch, exact=True).first.click()
        page.wait_for_timeout(120)
    page.wait_for_timeout(4000)
    shots = []
    for name, h in (("phone-home", "#/"), ("phone-stock", "#/stock"), ("phone-equipment", "#/inv/00001")):
        page.evaluate("(h) => { location.hash = h; }", h)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(TMP / f"{name}.png"))
        shots.append(TMP / f"{name}.png")
        print("shot", name)
    b.close()
    return shots


def phones_side_by_side(files, out):
    """Three phone screens on a light background, with rounded corners and a soft shadow."""
    h = 1500
    ims = [Image.open(f).convert("RGB") for f in files]
    ims = [im.resize((round(im.width * h / im.height), h), Image.LANCZOS) for im in ims]
    w, gap, pad = ims[0].width, 110, 120
    canvas = Image.new("RGB", (pad * 2 + w * len(ims) + gap * (len(ims) - 1), h + pad * 2), (241, 243, 246))
    r = 64
    for i, im in enumerate(ims):
        x, y = pad + i * (w + gap), pad
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width - 1, im.height - 1), r, fill=255)
        shadow = Image.new("L", canvas.size, 0)
        ImageDraw.Draw(shadow).rounded_rectangle((x, y + 18, x + w, y + h + 18), r, fill=70)
        shadow = shadow.filter(ImageFilter.GaussianBlur(28))
        canvas = Image.composite(Image.new("RGB", canvas.size, (186, 192, 202)), canvas, shadow)
        canvas.paste(im, (x, y), mask)
        ImageDraw.Draw(canvas).rounded_rectangle((x, y, x + w - 1, y + h - 1), r, outline=(214, 218, 225), width=3)
    canvas.save(out, optimize=True)


try:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL, timeout=2)
            break
        except OSError:
            time.sleep(1)
    with sync_playwright() as play:
        computer(play)
        phone_files = phone(play)
    OUT.mkdir(parents=True, exist_ok=True)
    for f in sorted(TMP.glob("[0-9][0-9]-*.png")):
        Image.open(f).save(OUT / f.name, optimize=True)
        print("saved", f.name)
    phones_side_by_side(phone_files, OUT / "14-phone-app.png")
    print("saved 14-phone-app.png")
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except subprocess.TimeoutExpired:
        srv.kill()
    for _ in range(5):  # the server's database may stay locked for a moment after it stops
        shutil.rmtree(TMP, ignore_errors=True)
        if not TMP.exists():
            break
        time.sleep(1)
