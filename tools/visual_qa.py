"""Visual QA of Dental Desk before a release: python tools/visual_qa.py [--out DIR] [--only TEXT] [--fast]

Opens every main screen of the program in Microsoft Edge (the engine of WebView2) as three people — the director, a nurse
who signs in with a PIN on the tiles «Кто работает?», an administrator who signs in with a login and a password — at
1366×768 and 1920×1080, in the light and the dark theme; the sign-in screens, the update dialog with a long «Что нового»,
the menus («⋮», «Ещё», drop-downs), the printed sticker and labels, and the phone app (/s/) at 390×844. On every screen
tools/visual_qa_checks.js looks for what reached releases before and was seen only by the clinic: text cut by a box that
hides its overflow, text out of its own box, words and names broken in the middle, outlines and focus rings cut by a
scrolling box, dialogs and menus past the window's edge, a page that scrolls sideways, a menu that opens invisible.

The program runs from a copy of app/ and phone/ without brand.json (the neutral «Dental Desk», never a clinic's name)
against a throw-away data folder in demo mode, with a few long names added on purpose (the clinic's real ones are long).
The report (report.html, issues.json, a screenshot of every screen and a cut-out of every issue) goes to --out, by
default %TEMP%\\dd-visual-qa — never into the repository. Exit code 1 when an issue of severity «bug» is found (not in
tools/visual_qa_allow.txt), 0 when the report is clean. Needs playwright and pillow in the venv and Microsoft Edge.
"""
import argparse
import asyncio
import base64
import datetime
import hashlib
import html
import json
import os
import re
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

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (ROOT / "tools" / "visual_qa_checks.js").read_text(encoding="utf-8")
ALLOW = ROOT / "tools" / "visual_qa_allow.txt"
DESK = [(1366, 768), (1920, 1080)]
PHONE = (390, 844)
THEMES = ("light", "dark")

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--out", default=str(Path(tempfile.gettempdir()) / "dd-visual-qa"))
ap.add_argument("--only", default="", help="only the screens whose name contains this text")
ap.add_argument("--fast", action="store_true", help="1366×768 only (the narrow laptop), for a quick look")
ap.add_argument("--keep", action="store_true", help="keep the throw-away copy of the program and its data")
ap.add_argument("--eval", default="", help="debugging: a JS function run on each screen of the computer, its result printed")
ARGS = ap.parse_args()
OUT = Path(ARGS.out)
if ARGS.fast:
    DESK = DESK[:1]

TMP = Path(tempfile.mkdtemp(prefix="dd-vqa-"))
DATA = TMP / "data"
PASS = {"director": "Vqa-" + secrets.token_hex(8), "nurse": "Vqa-" + secrets.token_hex(8), "admin": "Vqa-" + secrets.token_hex(8)}
PIN = {"director": "".join(secrets.choice("23456789") for _ in range(6)), "nurse": "".join(secrets.choice("23456789") for _ in range(4))}
while len(set(PIN["nurse"])) < 3:
    PIN["nurse"] = "".join(secrets.choice("23456789") for _ in range(4))
NAMES = {"director": "Белова Ирина Андреевна",
         # the longest names the clinic may have: the tiles «Кто работает?» and the staff lists must not break them
         "nurse": "Новосельцева-Константинопольская Анастасия Владимировна",
         "admin": "Христорождественский Александр Вячеславович"}
PH = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32), "pin": "".join(secrets.choice("23456789") for _ in range(6))}
# 3.26: the nurse's phone (the home of big tiles «Д», the shift, «Записать расход»), at 390×844 and the narrowest 320 px
PHN = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32), "pin": "".join(secrets.choice("23456789") for _ in range(6))}
NURSE_SIZES = [(390, 844), (320, 640)]
# 3.28: the stock manager's phone («Плитки и решения»: the write-off waiting, the tiles, «Заявки медсестёр»), 390×844 and 320 px
PHM = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32), "pin": "".join(secrets.choice("23456789") for _ in range(6))}
MGR = {"login": "vqa_manager", "name": "Коваленко-Остроградская Ольга Святославовна"}
# 3.30: the управляющий's phone and a second phone of the director («Плитки и решения», «Сводка и плитки»): the purchases, a
# shortage, the month's figures; 390×844 and 320 px
PHC = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32), "pin": "".join(secrets.choice("23456789") for _ in range(6))}
PHD = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32), "pin": "".join(secrets.choice("23456789") for _ in range(6))}
CHIEF = {"login": "vqa_chief", "name": "Ростиславский-Добровольский Вячеслав Константинович"}
# 3.31: the doctor's phone («Крупные плитки»): his hours on the card of the shift, the nurse of his cabinet, «Заказать
# материалы», «Мои заявки» (three of his), the norms without money; 390×844 (the home on one screen) and 320 px
PHDOC = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32), "pin": "".join(secrets.choice("23456789") for _ in range(6))}
DOC = {"login": "vqa_doctor", "name": "Христорождественский Андрей Вячеславович"}
LONG_SVC = "Лечение кариеса, пломба из светоотверждаемого композита Estelite Sigma Quick, II класс по Блэку"
CAB = {"id": "LOC-vqa-cab1", "name": "Кабинет терапии № 1", "chair": "Кресло 1"}
CAB2 = {"id": "LOC-vqa-cab2", "name": "Кабинет хирургии", "chair": "Кресло 2"}
# 3.25: a phone connected by the clinic code (no one's own) for «Вход по паролю», and an employee whose position has nothing
# on the phone yet (no right of the stock or the equipment): «Ваше рабочее место в телефоне скоро появится»
PH_FREE = {"id": "vqa-" + secrets.token_hex(6), "token": secrets.token_urlsafe(32)}
SOON = {"login": "vqa_soon", "name": "Преображенская-Голенищева Евфросиния Константиновна", "pass": "Vqa-" + secrets.token_hex(8)}
LONG_EQ = "Ультразвуковой пьезоэлектрический скалер для снятия зубных отложений Woodpecker UDS-L LED с подсветкой"
LONG_MAT = "Композитный светоотверждаемый пломбировочный материал Estelite Sigma Quick, оттенок A3.5, шприц 3,8 г"
NOTES = sorted((ROOT / "docs").glob("Что нового в версии *.txt"), key=lambda p: [int(x) for x in re.findall(r"\d+", p.stem)])[-1].read_text(encoding="utf-8-sig")

# --------------------------------------------------------------- the neutral copy of the program and its server
shutil.copytree(ROOT / "app", TMP / "app", ignore=shutil.ignore_patterns("brand.json", "brand.ico", "__pycache__"))
shutil.copytree(ROOT / "phone", TMP / "phone", ignore=shutil.ignore_patterns(".vercel", "node_modules"))
assert not list((TMP / "app").rglob("brand.json")), "the copy must not carry a clinic's brand"
DATA.mkdir()
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
URL = f"http://127.0.0.1:{PORT}/"
env = dict(os.environ, DEV_DATA=str(DATA), PORT=str(PORT), PYTHONIOENCODING="utf-8")
env.pop("DD_UPDATE_PUBKEY", None)
SRV = subprocess.Popen([sys.executable, str(TMP / "app" / "devserver.py")], env=env, cwd=str(TMP),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

FETCHES = """(() => { let n = 0; const f = window.fetch;
  window.fetch = function (...a) { n++; return f.apply(this, a).finally(() => { n--; }); };
  Object.defineProperty(window, "__vqaPending", {get: () => n}); })();"""

# the one-time hints of lounge.js (a bar over the screen) stay closed: they are not the screens under test
HINTS_OFF = """try { ['schedule.320', 'patients', 'cash', 'settings', 'patient'].forEach(k => localStorage.setItem('dd.hint.' + k, '1'));
  } catch (e) {}"""

PREP = """async (o) => {
  await api.save_settings({clinic: {name: 'ООО «Улыбка Плюс»', address: 'г. Примерск, ул. Садовая, 1', inn: '9300000000',
    ogrn: '1229300000000', license: '№ Л041-00000 от 01.02.2023', director: 'главного врача Беловой И. А.', phone: '+7 900 000-00-00'}});
  try { await api.cash_shift_open({open_cash: 5000}); } catch (e) {}
  const out = {};
  for (const who of ['nurse', 'admin']) {
    await authApi.register({name: o.names[who], login: 'vqa_' + who, role: who, position: who === 'nurse' ? 'Медсестра' : 'Администратор', password: o.pass[who]});
  }
  const staff = await authApi.staff_list();
  for (const who of ['nurse', 'admin']) {
    const u = (staff.staff || staff).find(x => x.login === 'vqa_' + who);
    await authApi.staff_save({id: u.id, role: who, status: 'active', position: u.position});
    out[who] = u.id;
  }
  await authApi.set_pin(o.pass.director, o.pin.director);
  const mine = TOKEN;
  const r = await authApi.login('vqa_nurse', o.pass.nurse);
  TOKEN = r.token; await authApi.set_pin(o.pass.nurse, o.pin.nurse); TOKEN = mine;
  out.director = ME.id;
  await api.equipment_list('', false);
  return out;
}"""


def prep_db():
    """Straight in the throw-away database: a useful life for the demo equipment (the cards show depreciation), two long
    names (a piece of equipment, a material: the stickers, the cards and the lists must not cut or break them) and the
    phone of the director for the stock app on /s/."""
    os.environ["LOCALAPPDATA"] = str(DATA)
    sys.path.insert(0, str(TMP / "app"))
    import auth
    import phone_lan
    c = sqlite3.connect(DATA / "DentalDesk" / "clinic.db", timeout=30)
    c.executescript(phone_lan.SCHEMA)
    for cat, n in {"Установки": 120, "Стерилизация": 84, "Диагностика": 84, "Инженерное": 96, "Гигиена": 60}.items():
        c.execute("UPDATE equipment SET useful_months=? WHERE category=? AND COALESCE(useful_months,0)=0", (n, cat))
    eq = c.execute("SELECT id, inv_number FROM equipment ORDER BY inv_number LIMIT 1 OFFSET 1").fetchone()
    c.execute("UPDATE equipment SET name=? WHERE id=?", (LONG_EQ, eq[0]))
    mat = c.execute("SELECT id, number FROM materials WHERE active=1 ORDER BY name LIMIT 1").fetchone()
    c.execute("UPDATE materials SET name=? WHERE id=?", (LONG_MAT, mat[0]))
    c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
              "VALUES(?,?,?,?,?,0,datetime('now'),datetime('now'))",
              (PH["id"], "Телефон", "director", auth.hash_password(PH["pin"]), hashlib.sha256(PH["token"].encode()).hexdigest()))
    # 3.26: the nurse's phone — two cabinets with a chair, materials in the first (some used there lately: «Часто берёте»),
    # the doctors' hours of her chair today (the longest names: the green strip and «Сегодня: …» must not break them)
    c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
              "VALUES(?,?,?,?,?,0,datetime('now'),datetime('now'))",
              (PHN["id"], "Телефон", "vqa_nurse", auth.hash_password(PHN["pin"]), hashlib.sha256(PHN["token"].encode()).hexdigest()))
    for n, p in enumerate((CAB, CAB2), 1):
        c.execute("INSERT OR REPLACE INTO stock_locations(id, name, kind, branch_id, chair, active, sort, comment, created_at, updated_at) "
                  "VALUES(?,?,'cabinet','',?,1,?,'',datetime('now'),datetime('now'))", (p["id"], p["name"], p["chair"], n))
    mats = [r[0] for r in c.execute("SELECT id FROM materials WHERE active=1 AND id<>? ORDER BY name LIMIT 7", (mat[0],))]
    day = time.strftime("%Y-%m-%d")
    for k, mid in enumerate([mat[0], *mats]):
        q = 6 + k * 3
        for loc, sign in (("", -1), (CAB["id"], 1)):
            c.execute("INSERT INTO stock_moves(material_id, qty, price, kind, reason, user_name, at, location_id) VALUES(?,?,0,'transfer','',?,?,?)",
                      (mid, sign * q, "Белова И. А.", f"{day} 08:{10 + k:02d}:00", loc))
        if k < 4:  # used in the cabinet in the last weeks
            for d in range(3 - k):
                c.execute("INSERT INTO stock_moves(material_id, qty, price, kind, reason, user_name, at, location_id) VALUES(?,?,0,'service','',?,?,?)",
                          (mid, -1, "Белова И. А.", f"{day} 0{8 + d}:40:00", CAB["id"]))
    h = int(time.strftime("%H"))
    first = {"chair": CAB["chair"], "doctor": "Христорождественский А. В.", "from": f"{max(0, h - 1):02d}:00",
             "to": f"{h + 1:02d}:00" if h < 23 else "23:59", "login": DOC["login"]}  # 3.31: the doctor's own hours by his login
    hours = [first] + ([{"chair": CAB["chair"], "doctor": "Новосельцева-Константинопольская А. В.", "from": first["to"],
                         "to": f"{min(23, h + 5):02d}:59"}] if h < 23 else [])
    hours.append({"chair": CAB2["chair"], "doctor": "Белова И. А.", "from": "09:00", "to": "15:00"})
    c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES('doc_hours', ?, datetime('now'))",
              (json.dumps({"days": {day: hours}, "at": day + " 07:00:00"}, ensure_ascii=False),))
    c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
              "VALUES(?,?,'','',?,0,datetime('now'),datetime('now'))", (PH_FREE["id"], "Телефон клиники", hashlib.sha256(PH_FREE["token"].encode()).hexdigest()))
    c.execute("INSERT INTO users(login, name, role, position, status, created_at, pass_hash, perms) VALUES(?,?,'assistant','Техник','active',"
              "datetime('now'),?,?)", (SOON["login"], SOON["name"], auth.hash_password(SOON["pass"]),
                                     json.dumps({"perms": ["schedule_view", "lab"], "known": auth.PERM_KEYS})))
    # 3.28: the stock manager — a phone of her own; two write-offs of the nurse waiting (the first in full on the home, «Ещё 1
    # списание»), the nurse's requests from both cabinets (the second asks more than the main stock has: «Выдать 1 из 2»), and
    # one issued today («Выданы сегодня»)
    c.execute("INSERT INTO users(login, name, role, position, status, created_at, pass_hash, perms) VALUES(?,?,'stock_manager',"
              "'Менеджер склада','active',datetime('now'),?,NULL)", (MGR["login"], MGR["name"], auth.hash_password(secrets.token_hex(8))))
    c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
              "VALUES(?,?,?,?,?,0,datetime('now'),datetime('now'))",
              (PHM["id"], "Телефон", MGR["login"], auth.hash_password(PHM["pin"]), hashlib.sha256(PHM["token"].encode()).hexdigest()))
    main = {r[0]: r[1] for r in c.execute("SELECT material_id, SUM(qty) FROM stock_moves WHERE COALESCE(location_id,'')='' GROUP BY material_id")}
    have = [m for m in [mat[0], *mats] if (main.get(m) or 0) >= 4]
    if len(have) >= 4:
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        ago = lambda n: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - n * 60))  # noqa: E731
        for aid, lines, reason, comment, at in (
                ("AP-vqa-1", [{"material_id": have[1], "qty": 2}], "Брак", "Упаковка вскрыта при доставке, стерильность нарушена", ago(50)),
                ("AP-vqa-2", [{"material_id": have[2], "qty": 1}, {"material_id": have[3], "qty": 1}], "Истёк срок годности", "", ago(20))):
            form = {"kind": "writeoff", "date": now[:10], "time": now[11:16], "location_id": CAB["id"], "patient_id": "", "patient_name": "",
                    "service_id": "", "service_title": "", "reason": reason, "comment": comment, "lines": lines}
            c.execute("INSERT OR REPLACE INTO stock_approvals(id, kind, status, payload, total, location_id, patient_id, summary, created_by, "
                      "created_name, created_at, sent_at, updated_at) VALUES(?,?,?,?,0,?,'','',?,?,?,?,?)",
                      (aid, "writeoff", "pending", json.dumps(form, ensure_ascii=False), CAB["id"], "vqa_nurse", NAMES["nurse"], at, at, at))
        short = max(have, key=lambda m: -(main.get(m) or 0))  # the one with the least on the main stock: asked twice as much
        for rid, num, loc, pr, lines, status, issued, at in (
                ("RQ-vqa-1", "1", CAB["id"], "urgent", [{"material_id": have[0], "qty": 2}, {"material_id": have[1], "qty": 1}], "new", {}, ago(35)),
                ("RQ-vqa-2", "2", CAB["id"], "normal", [{"material_id": have[2], "qty": 1}], "new", {}, ago(15)),
                ("RQ-vqa-3", "3", CAB2["id"], "normal", [{"material_id": have[3], "qty": 1},
                                                           {"material_id": short, "qty": round((main.get(short) or 0) * 2 + 1)}], "new", {}, ago(25)),
                ("RQ-vqa-4", "4", CAB2["id"], "normal", [{"material_id": have[1], "qty": 1}], "done", {have[1]: 1}, ago(120))):
            c.execute("INSERT OR REPLACE INTO stock_requests(id, number, location_id, need_date, priority, comment, lines, issued, status, "
                      "created_by, created_name, created_at, sent_at, updated_at) VALUES(?,?,?,'',?,'',?,?,?,?,?,?,?,?)",
                      (rid, num, loc, pr, json.dumps(lines), json.dumps(issued), status, "vqa_nurse", NAMES["nurse"], at, at,
                       now if status == "done" else at))
    # 3.30: the управляющий (a phone of his own) and the director's second phone. Four purchases of the manager: under the limit,
    # over it, over it and passed on to the director, approved this month (the budget: the one over it waits «сверх бюджета»);
    # a shortage of the second cabinet; the limit and the budget; and what the clinic's computer publishes for them (the
    # headcount, the month by doctor and by service, the norms: there is no cloud of the stock in the demo)
    c.execute("INSERT INTO users(login, name, role, position, status, created_at, pass_hash, perms) VALUES(?,?,'chief',"
              "'Управляющий','active',datetime('now'),?,NULL)", (CHIEF["login"], CHIEF["name"], auth.hash_password(secrets.token_hex(8))))
    for d, login in ((PHC, CHIEF["login"]), (PHD, "director")):
        c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
                  "VALUES(?,?,?,?,?,0,datetime('now'),datetime('now'))",
                  (d["id"], "Телефон", login, auth.hash_password(d["pin"]), hashlib.sha256(d["token"].encode()).hexdigest()))
    pm, now = [mat[0], *mats], time.strftime("%Y-%m-%d %H:%M:%S")
    names = {r[0]: r[1] for r in c.execute("SELECT id, name FROM materials")}
    sups = c.execute("SELECT id, name FROM suppliers WHERE active=1 ORDER BY id").fetchall() or [(None, "")]
    ago = lambda n: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - n * 60))  # noqa: E731

    def lines(total, ids, qty=(10, 6, 4, 3)):
        out = [{"material_id": m, "qty": q, "price": round(total / len(ids) / q, 2)} for m, q in zip(ids, qty)]
        return out, round(sum(x["qty"] * x["price"] for x in out), 2)
    for aid, total, ids, sup, status, passed, at in (
            ("AP-vqa-p1", 18450, pm[0:3], sups[0], "pending", None, ago(40)),
            ("AP-vqa-p2", 64200, pm[2:6], sups[-1], "pending", None, ago(90)),
            ("AP-vqa-p3", 41800, pm[1:3], sups[0], "pending", {"by": CHIEF["login"], "name": CHIEF["name"], "at": ago(30)}, ago(200)),
            ("AP-vqa-p4", 22000, pm[3:5], sups[-1], "approved", None, ago(60 * 24))):
        ls, tot = lines(total, ids)
        form = {"supplier_id": sup[0], "supplier_name": sup[1], "date": at[:10], "expected": "", "lines": ls, "total": tot,
                "comment": "", "number": "З-" + aid[-2:], "order_id": "PO-" + aid[3:]}
        if passed:
            form["passed"] = passed
        dec = status == "approved"
        c.execute("""INSERT OR REPLACE INTO stock_approvals(id, kind, status, payload, total, location_id, patient_id, summary, created_by,
                     created_name, created_at, sent_at, updated_at, decided_by, decided_name, decided_at, answer, doc_id)
                     VALUES(?,'purchase',?,?,?,'','',?,?,?,?,?,?,?,?,?,NULL,?)""",
                  (aid, status, json.dumps(form, ensure_ascii=False), tot, ", ".join(names.get(m) or "?" for m in ids), MGR["login"],
                   MGR["name"], at, at, now if dec else at, "director" if dec else None, NAMES["director"] if dec else None,
                   now if dec else None, form["order_id"] if dec else ""))
    ls = [{"material_id": pm[0], "qty": 2, "price": 1850.0}, {"material_id": pm[4], "qty": 1, "price": 640.0}]
    form = {"location_id": CAB2["id"], "doc_id": "INV-vqa-1", "date": day, "lines": ls, "comment": ""}
    c.execute("""INSERT OR REPLACE INTO stock_approvals(id, kind, status, payload, total, location_id, patient_id, summary, created_by,
                 created_name, created_at, sent_at, updated_at, doc_id) VALUES(?,'shortage','pending',?,?,?,'',?,?,?,?,?,?,'')""",
              ("AP-vqa-s1", json.dumps(form, ensure_ascii=False), 4340.0, CAB2["id"],
               "; ".join(f"{names.get(x['material_id']) or '?'} — {x['qty']:g}" for x in ls), MGR["login"], MGR["name"], ago(75), ago(75), ago(75)))
    norms = {"without": 3, "at": now, "services": [
        {"title": LONG_SVC, "made": 42, "cost": 860, "lines": [{"name": LONG_MAT, "qty": 0.3, "unit": "г"},
                                                              {"name": "Адгезив однокомпонентный", "qty": 0.05, "unit": "мл"},
                                                              {"name": "Анестетик Ультракаин Д-С форте 1:100 000", "qty": 1, "unit": "карп."}]},
        {"title": "Профессиональная гигиена полости рта", "made": 35, "cost": 410, "lines": [{"name": "Паста полировочная", "qty": 2, "unit": "г"}]},
        {"title": "Удаление зуба сложное с разъединением корней", "made": 12, "cost": 1240, "lines": [{"name": "Шовный материал", "qty": 1, "unit": "шт"}]}]}
    month = {"month": day[:7], "at": now, "revenue": 1284500, "cost_total": 512300, "margin": 772200, "margin_pct": 60.1,
             "by_doctor": [{"name": "Христорождественский А. В.", "sum": 48250.5, "visits": 31},
                           {"name": "Новосельцева-Константинопольская А. В.", "sum": 36120, "visits": 27},
                           {"name": "Белова И. А.", "sum": 12480, "visits": 9}, {"name": "Без врача", "sum": 2150, "visits": 3}],
             "cost": [{"title": LONG_SVC, "made": 42, "price": 6500, "cost": 2140, "margin_pct": 67.1},
                      {"title": "Профессиональная гигиена полости рта", "made": 35, "price": 5200, "cost": 980, "margin_pct": 81.2},
                      {"title": "Удаление зуба сложное с разъединением корней", "made": 12, "price": 4800, "cost": 4100, "margin_pct": 14.6}]}
    for k, v in (("purchase_limit", "30000"), ("purchase_budget", "80000"), ("boss:norms", json.dumps(norms, ensure_ascii=False)),
                 ("boss:month", json.dumps(month, ensure_ascii=False)),
                 ("staff_now", json.dumps({"date": day, "in": 9, "of": 11, "at": now})),
                 # 3.31: the nurse in the doctor's cabinet now («Медсестра: Анастасия Н.» on his card)
                 ("cab_now", json.dumps({"date": day, "at": now, "locs": {CAB["id"]: [{"login": "vqa_nurse", "name": NAMES["nurse"],
                                                                                        "title": "Медсестра"}]}}, ensure_ascii=False))):
        c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES(?,?,datetime('now'))", (k, v))
    # 3.31: the doctor — a phone of his own, his shift started 1.5 hours ago (no cabinet on the mark, as on his phone), three
    # requests of his: waiting, given in full two days ago, refused with the stock's answer
    c.execute("INSERT INTO users(login, name, role, position, status, created_at, pass_hash, perms) VALUES(?,?,'doctor',"
              "'Врач','active',datetime('now'),?,NULL)", (DOC["login"], DOC["name"], auth.hash_password(secrets.token_hex(8))))
    c.execute("INSERT INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
              "VALUES(?,?,?,?,?,0,datetime('now'),datetime('now'))",
              (PHDOC["id"], "Телефон", DOC["login"], auth.hash_password(PHDOC["pin"]), hashlib.sha256(PHDOC["token"].encode()).hexdigest()))
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='shift_marks'").fetchone():
        c.execute("INSERT OR REPLACE INTO shift_marks(id, login, kind, at, date, location_id, source, created_at) VALUES(?,?,'in',?,?,'','phone',?)",
                  ("SM-vqa-doc", DOC["login"], ago(90), day, ago(90)))
    for rid, num, lines_, status, issued, answer, at in (
            ("RQ-vqa-d1", "5", [{"material_id": pm[0], "qty": 2}, {"material_id": pm[2], "qty": 3}], "new", {}, None, ago(20)),
            ("RQ-vqa-d2", "6", [{"material_id": pm[1], "qty": 1}, {"material_id": pm[3], "qty": 2}, {"material_id": pm[4], "qty": 1}], "done",
             {pm[1]: 1, pm[3]: 2, pm[4]: 1}, None, ago(60 * 50)),
            ("RQ-vqa-d3", "7", [{"material_id": pm[5], "qty": 4}], "rejected", {}, "Нет на складе — придёт с поставкой в пятницу", ago(60 * 120))):
        c.execute("INSERT OR REPLACE INTO stock_requests(id, number, location_id, need_date, priority, comment, lines, issued, status, "
                  "created_by, created_name, created_at, sent_at, updated_at, answer) VALUES(?,?,?,'','normal','',?,?,?,?,?,?,?,?,?)",
                  (rid, num, CAB["id"], json.dumps(lines_), json.dumps(issued), status, DOC["login"], DOC["name"], at, at, at, answer))
    # 3.27 «Задачи», set by the director: three for the nurse (late, today by a time, tomorrow — the card «Д», the tab, the bell),
    # one for the administrator and one for «Техник» (the screen «скоро появится»); one done and one cancelled (the pills of
    # «Поставленные мной»); the longest title must wrap whole on the card of 320 px
    dd = lambda n: time.strftime("%Y-%m-%d", time.localtime(time.time() + n * 86400))  # noqa: E731
    at, hh = time.strftime("%Y-%m-%d %H:%M:%S"), f"{min(23, int(time.strftime('%H')) + 2):02d}:00"
    has_tasks = c.execute("SELECT 1 FROM sqlite_master WHERE name='staff_tasks'").fetchone()  # a baseline before 3.27 has none
    for tid, who, name, title, details, due, status in (TASKS(dd, hh) if has_tasks else []):
        c.execute("INSERT OR REPLACE INTO staff_tasks(id, created_by, created_name, created_pos, assignee, assignee_name, title, details, due, "
                  "status, done_at, done_by, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (tid, "director", NAMES["director"], "Директор", who, name, title, details, due, status,
                   at if status == "done" else None, who if status == "done" else None, at, at))
    # 3.29 «Моя смена»: the nurse's work schedule 09:00–18:00 on the weekdays of this month and the one before, her timesheet of
    # the past days (one late, one left early, one with no leaving, the break of 30 min) and the checklist of the position
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='shift_days'").fetchone():  # a baseline before 3.29 has none
        t0 = datetime.date.today()
        a = (t0.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
        d, n = a, 0
        while d <= t0 + datetime.timedelta(days=1):
            if d.weekday() < 5:
                c.execute('INSERT OR REPLACE INTO work_shifts(person, date, start, "end", note, user_name, updated_at) '
                          "VALUES('login:vqa_nurse',?,'09:00','18:00','','Белова И. А.',datetime('now'))", (d.isoformat(),))
                if d < t0:
                    came, left = [("08:52", "18:04"), ("09:14", "18:02"), ("08:47", "17:31"), ("08:55", "18:10"), ("08:58", None)][n % 5]
                    c.execute('INSERT OR REPLACE INTO time_marks(id, person, date, came, "left", note, by, edited, updated_at, break_min) '
                              "VALUES(?, 'login:vqa_nurse', ?, ?, ?, '', ?, 0, datetime('now'), ?)",
                              (f"login:vqa_nurse|{d.isoformat()}", d.isoformat(), came, left, NAMES["nurse"], 30 if left else None))
                    n += 1
            d += datetime.timedelta(days=1)
        c.execute("INSERT OR REPLACE INTO staff_settings(k, v, updated_at) VALUES('shift_list:nurse', ?, datetime('now'))",
                  (json.dumps([{"id": f"vqa{k}", "title": x} for k, x in enumerate(SHIFT_LIST)], ensure_ascii=False),))
    # 3.32: a card like the made-up package of «Новый материал по фото» (package_jpg): «Похоже, уже есть в справочнике»
    c.execute("INSERT INTO materials(id, code, name, unit, category, min_qty, price, barcode, comment, active, created_at, number, "
              "manufacturer) VALUES('M-vqa-flow', '', 'Флоурест A3, композит текучий светоотверждаемый', 'шт', 'Пломбировочные', 0, 0, "
              "'', '', 1, datetime('now'), 'МТ-0900', 'Дентакс')")
    c.commit()
    c.close()
    return {"eq": eq[0], "inv": eq[1], "mat": mat[0], "matnum": mat[1]}


def package_jpg() -> Path:
    """3.32: a photo of a made-up package (a fictional product, no real brand) on a table, for «Новый материал по фото»: the
    name, the maker in capitals, the shade, the pack, «годен до», the lot and a barcode with its digits."""
    out = TMP / "package.jpg"
    if out.exists():
        return out
    import random

    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    rnd = random.Random(7)
    img = Image.new("RGB", (1200, 900), (188, 176, 160))
    d = ImageDraw.Draw(img)
    for y in range(900):
        v = 170 + int(18 * ((y * 7 % 97) / 97))
        d.line([(0, y), (1200, y)], fill=(v, v - 14, v - 32))
    box = Image.new("RGBA", (820, 520), (0, 0, 0, 0))
    b = ImageDraw.Draw(box)
    b.rounded_rectangle([0, 0, 819, 519], 18, fill=(250, 250, 247))
    b.rectangle([0, 0, 819, 120], fill=(24, 92, 160))
    b.rectangle([0, 470, 819, 519], fill=(24, 92, 160))
    bold, reg = "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"
    b.text((34, 22), "ДЕНТАКС", font=ImageFont.truetype(bold, 60), fill=(255, 255, 255))
    b.text((34, 150), "Флоурест", font=ImageFont.truetype(bold, 84), fill=(20, 40, 70))
    b.text((34, 250), "Композит текучий светоотверждаемый", font=ImageFont.truetype(reg, 30), fill=(40, 50, 60))
    b.rounded_rectangle([34, 305, 160, 375], 12, fill=(232, 214, 170))
    b.text((58, 312), "A2", font=ImageFont.truetype(bold, 46), fill=(60, 40, 10))
    b.text((186, 322), "2 шприца по 2 г", font=ImageFont.truetype(bold, 40), fill=(20, 40, 70))
    b.text((34, 400), "Годен до 2028-06   Серия 240611", font=ImageFont.truetype(reg, 22), fill=(60, 60, 60))
    x = 590
    while x < 800:
        w = rnd.choice((2, 2, 3, 4))
        b.rectangle([x, 300, x + w, 420], fill=(10, 10, 10))
        x += w + rnd.choice((2, 3, 4))
    b.text((600, 425), "4 607123 456781", font=ImageFont.truetype(reg, 22), fill=(10, 10, 10))
    box = box.rotate(-6, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", box.size, (0, 0, 0, 0))
    shadow.paste((40, 30, 20, 120), mask=box.split()[3])
    img.paste(shadow.filter(ImageFilter.GaussianBlur(14)), (200, 230), shadow.filter(ImageFilter.GaussianBlur(14)))
    img.paste(box, (180, 200), box)
    img.save(out, quality=86)
    return out


SHIFT_LIST = ["Подготовить кабинет к приёму: включить установку, проверить наконечники и слюноотсос",
              "Проверить стерилизатор и записать цикл в журнал", "Пополнить расходники на стойке",
              "Обработать поверхности после каждого приёма", "Сдать инструменты на стерилизацию", "Закрыть кабинет: выключить свет и воду"]


def TASKS(dd, hh):  # noqa: N802 — 3.27: the tasks of prep_db
    return [("ST-vqa-1", "vqa_nurse", NAMES["nurse"], "Проверить сроки годности анестетиков в кабинете терапии и убрать на отдельную полку",
             "Всё, что истекает до конца месяца, — на отдельную полку и сказать менеджеру склада.", f"{dd(0)} {hh}", "open"),
            ("ST-vqa-2", "vqa_nurse", NAMES["nurse"], "Сдать журнал стерилизации за ноябрь", "", dd(-2), "open"),
            ("ST-vqa-3", "vqa_nurse", NAMES["nurse"], "Заказать перчатки M на следующую неделю", "", dd(1), "open"),
            ("ST-vqa-4", "vqa_admin", NAMES["admin"], "Обзвонить поставщиков по цене на композит", "", dd(5), "open"),
            ("ST-vqa-5", SOON["login"], SOON["name"], "Подписать заказ-наряды за неделю", "", "", "open"),
            ("ST-vqa-6", "vqa_admin", NAMES["admin"], "Пересчитать остатки в кабинете № 2", "", dd(-1), "done"),
            ("ST-vqa-7", "vqa_admin", NAMES["admin"], "Обновить прайс на гигиену", "", dd(-3), "cancelled"),
            ("ST-vqa-8", CHIEF["login"], CHIEF["name"], "Согласовать с менеджером склада заказ перчаток и масок на январь", "",
             f"{dd(0)} {hh}", "open"),  # 3.30: the управляющий's card «Д»
            ("ST-vqa-9", DOC["login"], DOC["name"], "Посмотреть новые нормы на пломбу из композита и сказать управляющему, что поменять",
             "", f"{dd(0)} {hh}", "open")]  # 3.31: the doctor's card «Д» (his home still on one screen)


# --------------------------------------------------------------- results
ISSUES = []      # every finding of every screen, with where it was seen
SHOTS = []       # every capture: track, screen, size, theme, file
TIMES = {}
ALLOWED = []
if ALLOW.exists():
    for line in ALLOW.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if line:
            kind, _, rest = line.partition("|")
            sel_, _, text = rest.partition("|")
            ALLOWED.append((kind.strip(), sel_.strip(), text.strip()))


def allowed(i):
    return any(k == i["kind"] and s in i["sel"] and t in i["text"] for k, s, t in ALLOWED)


def slug(s):
    return re.sub(r"[^\w.-]+", "_", s, flags=re.A).strip("_")[:60] or "x"


class Track:
    def __init__(self, name, ctx, page):
        self.name, self.ctx, self.page = name, ctx, page
        self.probed = set()

    async def settle(self, ms=250):
        p = self.page
        for _ in range(2):
            try:
                await p.wait_for_function("window.__vqaPending === 0", timeout=6000, polling=50)
            except Exception:
                pass
            await p.wait_for_timeout(ms)
        await p.evaluate("() => document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))")

    async def clean(self):
        await self.page.evaluate("""() => { document.querySelectorAll('.hint-bar,[data-vqa-box]').forEach(h => h.remove());
          try { toastHide(); } catch (e) {} document.querySelectorAll('.toast').forEach(t => t.hidden = true); }""")

    async def check(self, screen, size, theme, root=None, focus=False, label=None):
        p = self.page
        if focus:
            await p.keyboard.press("Shift")  # the keyboard's modality: a focused control shows its :focus-visible ring
        res = await p.evaluate(CHECKS, {"root": root, "focus": focus})
        if focus:
            await p.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
        found = []
        for i in res["issues"]:
            i.update(track=self.name, screen=label or screen, size=f"{size[0]}×{size[1]}", theme=theme)
            i["allowed"] = allowed(i)
            ISSUES.append(i)
            found.append(i)
        return found

    async def capture(self, screen, size, theme, full=False):
        d = OUT / "screens" / slug(self.name)
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{slug(screen)}-{size[0]}x{size[1]}-{theme}.jpg"
        await self.page.screenshot(path=str(f), type="jpeg", quality=72, full_page=full)
        SHOTS.append({"track": self.name, "screen": screen, "size": f"{size[0]}×{size[1]}", "theme": theme, "file": str(f.relative_to(OUT))})

    async def crops(self, issues, size, theme):
        """A cut-out of the window around each issue, the place framed (once per issue, size and theme)."""
        p = self.page
        d = OUT / "issues"
        d.mkdir(parents=True, exist_ok=True)
        for i in issues[:12]:
            if i.get("crop"):
                continue
            r = i["rect"]
            vw, vh = size
            if r["x"] + r["w"] < 0 or r["y"] + r["h"] < 0 or r["x"] > vw or r["y"] > vh:
                continue
            if i.get("focus") is not None:  # show the cut ring itself: the control focused from the keyboard
                await p.keyboard.press("Shift")
                await p.evaluate("(n) => { const e = document.querySelector(`[data-vqa-f='${n}']`); if (e) e.focus({preventScroll: true}); }", i["focus"])
            await p.evaluate("""([r, ring]) => { const b = document.createElement('div'); b.dataset.vqaBox = 1; const g = ring ? 7 : 3;
              b.style.cssText = `position:fixed;left:${r.x - g}px;top:${r.y - g}px;width:${r.w + 2 * g}px;height:${r.h + 2 * g}px;` +
                (ring ? 'outline:1px dashed #ff00c8;' : 'outline:2px solid #ff00c8;box-shadow:0 0 0 4px rgba(255,0,200,.25);') +
                'z-index:2147483647;pointer-events:none;border-radius:3px';
              document.body.appendChild(b); }""", [r, i["kind"] == "ring"])
            x0, y0 = max(0, r["x"] - 110), max(0, r["y"] - 70)
            x1, y1 = min(vw, r["x"] + r["w"] + 110), min(vh, r["y"] + r["h"] + 70)
            if x1 - x0 < 320:
                x0, x1 = max(0, min(x0, vw - 320)), min(vw, max(x1, 320))
            f = d / f"{len(list(d.iterdir())):04d}-{slug(i['kind'])}-{slug(self.name)}-{slug(i['screen'])}-{vw}-{theme}.png"
            try:
                await p.screenshot(path=str(f), clip={"x": x0, "y": y0, "width": max(10, x1 - x0), "height": max(10, y1 - y0)})
                i["crop"] = str(f.relative_to(OUT))
            except Exception as e:
                i["crop_err"] = str(e)[:200]
            await p.evaluate("() => { document.querySelectorAll('[data-vqa-box]').forEach(b => b.remove()); if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur(); }")

    async def menus(self, screen, size, theme):
        """Opens the menus of the screen («⋮», «Ещё», «Печать», drop-downs, the first select) one by one: each must show
        a visible menu inside the window."""
        p = self.page
        MARK = ("""() => {
          const T = '.dd-btn,.tabs-mb,#eqMoreBtn,#ucBtn,#eqMore,#mtCodes,[data-more],.ev-k,[aria-haspopup=menu],[aria-haspopup=true],select.input';
          const shown = el => el.checkVisibility({opacityProperty: true, visibilityProperty: true});
          const out = [];
          document.querySelectorAll('[data-vqa-t]').forEach(b => b.removeAttribute('data-vqa-t'));
          const top = [...document.querySelectorAll('.modal-wrap:not([hidden])')].pop();  // an open window covers the screen
          for (const b of document.querySelectorAll('button,select')) {
            if (!shown(b) || b.disabled || b.closest('.modal-wrap[hidden],#authScreen[hidden]')) continue;
            if (top && !top.contains(b)) continue;
            if (!(b.matches(T) || /^[⋮⋯…]$/.test(b.textContent.trim()))) continue;
            const sig = b.id || (b.tagName + '.' + [...b.classList].join('.') + ':' + b.textContent.trim().slice(0, 12));
            if (out.some(x => x.sig === sig)) continue;
            b.setAttribute('data-vqa-t', out.length);
            out.push({sig, text: b.textContent.trim().slice(0, 30) || b.title || b.getAttribute('aria-label') || ''});
          }
          return out; }""")
        trig = await p.evaluate(MARK)
        for k, t in enumerate(trig):
            sig = t["sig"] if not t["sig"].startswith("SELECT") else "SELECT"
            if sig in self.probed or len([x for x in trig[:k] if x["sig"] not in self.probed]) >= 4:
                continue
            self.probed.add(sig)
            await p.evaluate("""() => { document.querySelectorAll('[data-vqa-pre]').forEach(e => e.removeAttribute('data-vqa-pre'));
              for (const e of document.querySelectorAll('*')) { const s = getComputedStyle(e);
                if ((s.position === 'absolute' || s.position === 'fixed' || e.matches(':popover-open')) && e.checkVisibility({opacityProperty: true, visibilityProperty: true})) e.dataset.vqaPre = 1; } }""")
            ti = k
            loc = p.locator(f'[data-vqa-t="{k}"]')
            if not await loc.count():  # the screen drew itself again (a card after its data): the same control, found anew
                k2 = next((j for j, x in enumerate(await p.evaluate(MARK)) if x["sig"] == t["sig"]), None)
                if k2 is None:
                    continue
                ti = k2
                loc = p.locator(f'[data-vqa-t="{k2}"]')
            try:
                await loc.click(timeout=2500)
            except Exception as e:
                ISSUES.append({"kind": "menu-click", "sev": "warn", "sel": t["sig"], "text": t["text"], "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                               "info": "could not click: " + " | ".join(dict.fromkeys(x.strip(" -") for x in str(e).splitlines()[1:] if x.strip()))[-300:],
                               "track": self.name, "screen": screen,
                               "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})
                continue
            await p.wait_for_timeout(350)
            pop = await p.evaluate("""() => {
              const shown = e => e.checkVisibility({opacityProperty: true, visibilityProperty: true});
              document.querySelectorAll('[data-vqa-pop]').forEach(e => e.removeAttribute('data-vqa-pop'));
              let best = null;
              for (const e of document.querySelectorAll('*')) {
                if (e.dataset.vqaPre || e.closest('[data-vqa-pop]')) continue;
                const s = getComputedStyle(e);
                if (!(s.position === 'absolute' || s.position === 'fixed' || e.matches(':popover-open')) || !shown(e)) continue;
                const r = e.getBoundingClientRect();
                if (r.width < 24 || r.height < 16) continue;
                if (!best || r.width * r.height > best.r.width * best.r.height) best = {e, r};
              }
              if (!best) return null;
              best.e.setAttribute('data-vqa-pop', 1);
              return {cls: best.e.className.toString().slice(0, 60), w: Math.round(best.r.width), h: Math.round(best.r.height)}; }""")
            label = f"{screen} · menu «{t['text'] or t['sig']}»"
            if not pop:
                ISSUES.append({"kind": "menu-invisible", "sev": "bug", "sel": t["sig"], "text": t["text"], "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                               "info": "a click opened no visible menu", "track": self.name, "screen": label,
                               "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})
            else:
                found = await self.check(screen, size, theme, root="[data-vqa-pop]", label=label)
                if found:
                    await self.crops(found, size, theme)
            # closed by its own button again (every menu here toggles): a click elsewhere closes a card that slid in, and
            # Escape the card or the dialog under the menu
            await p.evaluate("""(ti) => { const pop = () => { const m = document.querySelector('[data-vqa-pop]'); return !!m && m.isConnected && m.checkVisibility({opacityProperty: true, visibilityProperty: true}); };
              const b = document.querySelector(`[data-vqa-t="${ti}"]`);
              if (pop() && b && b.tagName !== 'SELECT') b.click();
              document.querySelectorAll('.dd.open').forEach(x => x.classList.remove('open'));
              document.querySelectorAll('.eqc-menu,.sn-menu').forEach(x => x.remove()); }""", ti)
            await p.wait_for_timeout(250)  # a menu that fades out is still drawn for a moment
            still = await p.evaluate("() => { const m = document.querySelector('[data-vqa-pop]'); return !!m && m.isConnected && m.checkVisibility({opacityProperty: true, visibilityProperty: true}); }")
            if still:
                await p.keyboard.press("Escape")
            await p.wait_for_timeout(120)


# --------------------------------------------------------------- the screens of the computer
VIEWS = ["schedule", "patients", "cash", "marketing", "lab", "director", "reports", "accounting", "shifts", "staff", "refs",
         "journal", "settings", "guide", "instruments", "knowledge"]


# screens that are an open menu themselves: checked in both themes as it stands, never probed (a click on its trigger would close it;
# the trigger is probed on the other screens)
OPEN_MENU = ("menu/user-break",)
ASK_SCREENS = ("update-dialog", "stock/stickers-ask")  # a question over the screen: checked alone, closed with Escape


def clip_mp4(w=360, h=640, sec=3) -> bytes:
    """A short vertical clip (as a phone films it) for the players of the lessons (3.34; 3.33 «Как обрабатывать»): the demo's
    videos are rows only."""
    import io
    import av  # noqa: PLC0415 — PyAV, bundled with the program (faster-whisper)
    import numpy as np  # noqa: PLC0415
    buf = io.BytesIO()
    c = av.open(buf, "w", format="mp4")
    st = c.add_stream("libx264", rate=25)
    st.width, st.height, st.pix_fmt = w, h, "yuv420p"
    for i in range(sec * 25):
        a = np.full((h, w, 3), 236, dtype=np.uint8)
        a[h // 3: h // 3 + 120, 40 + i * 3: 160 + i * 3] = (109, 1, 0)
        for pk in st.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
            c.mux(pk)
    for pk in st.encode():
        c.mux(pk)
    c.close()
    return buf.getvalue()


def tiny_pdf() -> bytes:
    """3.34: a PDF of one page for the lessons' «PDF» rows (media.pdf_pages counts the «/Type /Page» objects)."""
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


# 3.34 «База знаний»: the director prepares the lessons the screens show, as the lesson's page does it — the clip goes up in
# pieces and is made small, the subtitles and a PDF are added, the director approves. A: published, in the card of the
# instrument demo_i1, of a piece of equipment and of a material, watched to 40 %; B: waiting for approval (the director's
# aside), for every unit of the equipment's model; C: a draft of demo_i5 (an upload in progress is drawn over it); D: PDF only,
# of the material. A build of 3.33 uploads the clip as a video of the card («Как обрабатывать»), an older one nothing.
UPLOAD_CLIP = """async ([b64, pdf, ids]) => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const n = Math.floor(b64.length * 3 / 4) - (b64.endsWith('==') ? 2 : b64.endsWith('=') ? 1 : 0);
  if (typeof kbCardMount !== 'function') {  // the baseline of an older version
    if (typeof howMount !== 'function') return 'skipped: a build before 3.33 has no videos';
    const b = await api.media_upload_begin('equipment', 'demo_i1', 'IMG_0042.MOV', n, 'Предстерилизационная очистка: замочить, щётка, промыть');
    await api.media_upload_chunk(b.id, 0, b64);
    const {job} = await api.media_upload_end(b.id);
    for (let i = 0; i < 120; i++) { const j = await api.media_job(job); if (j.state === 'done' || j.state === 'error') return [j.state, j.error || '', (j.result || {}).doc || ''].join('|'); await sleep(500); }
    return 'timeout';
  }
  const video = async vid => {
    const b = await api.kb_upload_begin(vid, 'IMG_0042.MOV', n);
    await api.kb_upload_chunk(b.id, 0, b64);
    const {job} = await api.kb_upload_end(b.id);
    for (let i = 0; i < 120; i++) { const j = await api.kb_job(job); if (j.state === 'error') throw new Error(j.error || 'not compressed'); if (j.state === 'done') return; await sleep(500); }
    throw new Error('compression timeout');
  };
  const quiet = async lid => {  // the subtitles made from the speech in the background are over (the clip has no speech)
    for (let i = 0; i < 80; i++) { const l = await api.kb_lesson(lid); const st = (l.work || {}).subs_state; if (i > 2 && st !== 'work') return; await sleep(400); }
  };
  const vtt = 'WEBVTT\\n\\n1\\n00:00:00.000 --> 00:00:01.500\\nЗамочите инструменты в растворе на 15 минут\\n\\n2\\n00:00:01.500 --> 00:00:03.000\\nОчистите щёткой и промойте под проточной водой\\n';
  const a = await api.kb_create({title: 'Предстерилизационная очистка: замочить, щётка, промыть', topic: 'Стерилизация', positions: ['Медсестра', 'Ассистент'],
    description: 'Как очистить инструменты после приёма до стерилизации: раствор, время замачивания, щётка и промывание.', owner: 'equipment', oid: 'demo_i1'});
  await video(a.version); await quiet(a.id);
  await api.kb_subs_save(a.version, vtt);
  await api.kb_pdf_add(a.version, 'Памятка.pdf', pdf, 'Памятка: концентрация раствора и время');
  await api.kb_link_add(a.id, 'equipment', ids.eq);
  await api.kb_link_add(a.id, 'material', ids.mat);
  const ap = await api.kb_approve(a.id);
  await api.kb_progress(ap.cur.id, 1.2, 3, false);
  const b = await api.kb_create({title: 'Ежедневный уход и тест Bowie-Dick', topic: 'Ежедневный уход', owner: 'equipment', oid: ids.eq, by_model: true,
    description: 'Что делать каждое утро перед первой загрузкой: осмотр уплотнителя, вода, пустой цикл и тест.'});
  await video(b.version); await quiet(b.id);
  await api.kb_send(b.id);
  await api.kb_create({title: 'Обработка щипцов после удаления', owner: 'equipment', oid: 'demo_i5'});
  const d = await api.kb_create({title: 'Хранение и дозирование геля', topic: 'Хранение', owner: 'material', oid: ids.mat,
    description: 'При какой температуре хранить и сколько геля нужно на одну процедуру.'});
  await api.kb_pdf_add(d.version, 'Инструкция.pdf', pdf, 'Инструкция производителя: хранение и дозировка');
  await api.kb_approve(d.id);
  return ['lessons', '', a.id].join('|'); }"""


async def screen_list(t, ids):
    """What this person may open: the views of the menu, the tabs of the three sections of the stock, the cards."""
    p = t.page
    views = await p.evaluate("(vs) => vs.filter(v => canView(v))", VIEWS)
    out = [(v, f"async () => {{ closeModal(); show('{v}'); }}", None) for v in views if v != "settings"]
    if "settings" in views:  # 3.24.5: every section of «Настройки» (the block «Голос и ИИ» came out empty and nobody saw it)
        secs = await p.evaluate("() => SET_SECS.map(s => s[0])")
        out += [(f"settings/{s}", f"async () => {{ closeModal(); if (S.view !== 'settings') show('settings'); settingsGo('{s}', {{flash: false}}); }}", None)
                for s in secs]
    tabs = await p.evaluate("""() => Object.entries(STOCK_AREAS).filter(([a]) => canView(a)).flatMap(([a, x]) => [...x.tabs, ...(x.more || [])]
      .filter(t => t[0] !== 'inv').map(t => [a, t[0], t[1].replace(/<[^>]+>/g, '')]))""")
    for area, key, title in tabs:
        out.append((f"{area}/{key}", f"async () => {{ closeModal(); S.eqOpen = null; S.matOpen = null; stockGo('{area}', '{key}'); }}", title))
    if await p.evaluate("() => canAny('stock_view', 'stock_edit')"):
        out.append(("stock/material-card", f"async () => {{ closeModal(); await openMaterial({json.dumps(ids['mat'])}); }}", "#mtTabs"))
    if await p.evaluate("() => canAny('equipment', 'stock_view')"):
        out.append(("equipment/card", f"async () => {{ closeModal(); await openEquipment({json.dumps(ids['eq'])}); }}", "#eqTabs"))
    if await p.evaluate("() => canView('instruments')"):  # 3.33 «Инструменты»: the cards, the player with a real clip, an upload
        # 3.34: the block of lessons «Обучение и инструкции» (#insKb, #isKb); a build of 3.33 has «Как обрабатывать» (#insHow, #isHow)
        wait = ("for (let i = 0; i < 40 && !document.querySelector('#insKb .kb-ph, #isKb .kb-ph, #insHow:not([hidden]), #isHow:not([hidden])'); i++)"
                " await new Promise(r => setTimeout(r, 100));")
        if await p.evaluate("() => canAny('equipment', 'stock_view', 'stock_ops')"):
            out.append(("instruments/card", f"async () => {{ closeModal(); await openInstrument('demo_i1'); {wait} }}", None))
            out.append(("instruments/card-play", f"""async () => {{ closeModal(); await openInstrument('demo_i1'); {wait}
              if (typeof howPlay === 'function' && document.getElementById('insHow')) {{ await howPlay('insHow'); await new Promise(r => setTimeout(r, 900)); return; }}
              let v = null; for (let i = 0; i < 40 && !(v = document.querySelector('#insKbP video')); i++) await new Promise(r => setTimeout(r, 100));
              if (!v) return; for (let i = 0; i < 40 && v.readyState < 2; i++) await new Promise(r => setTimeout(r, 100));
              v.muted = true; await v.play().catch(() => {{}}); await new Promise(r => setTimeout(r, 900)); v.pause(); }}""", None))
            out.append(("instruments/card-no-media", f"async () => {{ closeModal(); await openInstrument('demo_i4'); {wait} }}", None))
            out.append(("instruments/set-card", f"async () => {{ closeModal(); await openInstrumentSet('demo_n1'); {wait} }}", None))
        if await p.evaluate("() => can('equipment')"):
            # the upload of a lesson's video in progress, «было → станет», on the page of the draft C (3.33: the card's block)
            out.append(("instruments/upload-progress", f"""async () => {{ closeModal();
              if (typeof kbOpen === 'function') {{ const r = await api.kb_library({{q: 'Обработка щипцов'}}); const x = r.rows[0];
                if (!x) throw new Error('no draft lesson «Обработка щипцов»'); const l = await api.kb_lesson(x.id);
                KB.up[l.work.id] = {{stage: 'Сжимаем видео', pct: 46, text: '46\u00a0% · было 214\u00a0МБ → станет около 20\u00a0МБ'}};
                await kbOpen(x.id); return; }}
              HOW_UP['equipment:demo_i5'] = {{key: 'equipment:demo_i5',
              title: 'Обработка щипцов после удаления', stage: 'Сжимаем видео', pct: 46, text: '46 % · было 214 МБ → станет около 20 МБ'}};
              await openInstrument('demo_i5'); {wait} }}""", None))
            out.append(("instruments/edit", "async () => { closeModal(); await openInstrument('demo_i1'); insEdit(INS.card); await new Promise(r => setTimeout(r, 300)); }", None))
            out.append(("instruments/set-edit", "async () => { closeModal(); await openInstrumentSet('demo_n1'); await insSetEdit(INS.setCard, INS.setCard.items); }", None))
            out.append(("instruments/writeoff", "async () => { closeModal(); await openInstrument('demo_i5'); insWriteoff(INS.card); }", None))
        if await p.evaluate("() => canAny('sterilization', 'equipment')"):
            out.append(("instruments/steril-form", """async () => { closeModal(); stockGo('instruments', 'steril'); await new Promise(r => setTimeout(r, 600));
              sterilForm(); for (let i = 0; i < 30 && document.getElementById('sfSetsW').hidden; i++) await new Promise(r => setTimeout(r, 100)); }""", None))
    if await p.evaluate("() => canView('knowledge') && typeof kbOpen === 'function'"):  # 3.34 «База знаний»: the lesson's page and its dialogs
        find = "const r = await api.kb_library({{q: {q!r}}}); const x = r.rows[0]; if (!x) throw new Error('no lesson ' + {q!r});"
        out.append(("knowledge/lesson", "async () => { closeModal(); " + find.format(q="Предстерилизационная") + """ await kbOpen(x.id);
          let v = null; for (let i = 0; i < 40 && !(v = document.querySelector('#kbPl video')); i++) await new Promise(r => setTimeout(r, 100));
          for (let i = 0; v && i < 40 && v.readyState < 2; i++) await new Promise(r => setTimeout(r, 100)); }""", None))
        if await p.evaluate("() => can('kb_manage')"):  # a lesson waiting for approval: the director's aside (an administrator
            # prepares only the lessons of their position and does not see this one)
            out.append(("knowledge/lesson-review", "async () => { closeModal(); " + find.format(q="Bowie-Dick") + " await kbOpen(x.id); }", None))
        if await p.evaluate("() => canAny('kb_edit', 'kb_manage')"):
            out.append(("knowledge/link-pick", "async () => { closeModal(); " + find.format(q="Предстерилизационная") + """ await kbOpen(x.id);
              kbLinkPick(x.id); for (let i = 0; i < 40 && !document.querySelector('#kbPL .kb-pick-i'); i++) await new Promise(r => setTimeout(r, 100)); }""", None))
            out.append(("knowledge/subs", "async () => { closeModal(); " + find.format(q="Предстерилизационная") + """ await kbOpen(x.id);
              await kbSubsEdit(KB.l.cur.id); }""", None))
        if await p.evaluate("() => canAny('kb_propose', 'kb_edit', 'kb_manage')"):
            out.append(("knowledge/add", """async () => { closeModal(); stockGo('knowledge', 'kb_les'); await new Promise(r => setTimeout(r, 400));
              kbAdd({owner: 'equipment', oid: 'demo_i1', name: 'Зеркало стоматологическое № 5', model: ''}); }""", None))
    if await p.evaluate("() => can('patients_view')"):
        out.append(("patients/card", """async () => { closeModal(); const d = await api.day(S.day, null);
          const v = (d.visits || []).find(x => !x.local); if (v) await openPatient(v.patient_id, 'patients'); }""", None))
    if await p.evaluate("() => can('stock_edit')"):
        out.append(("stock/receipt-dialog", "async () => { closeModal(); stockGo('stock', 'docs'); await new Promise(r => setTimeout(r, 400)); openStockDoc('receipt'); }", None))
    if await p.evaluate("() => canAny('stock_view', 'stock_edit', 'stock_ops')"):  # 3.32.1 «Печать наклеек» asks first
        out.append(("stock/stickers-ask", """async () => { closeModal(); document.querySelectorAll('.ask-wrap').forEach(a => a.remove());
          S.matOpen = null; stockGo('stock', 'balance'); let b = null;
          for (let i = 0; i < 50 && !(b = document.querySelector('#stLabels')); i++) await new Promise(r => setTimeout(r, 100));
          if (!b) throw new Error('no «Печать наклеек» on «Остатки»'); b.click(); }""", ".ask-wrap"))
    if await p.evaluate("() => can('settings')"):
        out.append(("update-dialog", "async (notes) => { closeModal(); document.querySelectorAll('.ask-wrap').forEach(a => a.remove()); "
                    "ask('Обновить программу до версии 9.9.9?', {ok: 'Обновить', notes, text: 'Программа скачает обновление (около 120 МБ), "
                    "проверит подпись разработчика, закроется, сохранит резервную копию и откроется уже новой версией. Это займёт несколько минут.'}); }", ".ask-wrap"))
    # 3.24.5: «Помощник» open over the schedule (last: it stays open), then «Голос и ИИ» behind it must still be whole
    if await p.evaluate("() => !!document.querySelector('#aiFab:not([hidden])')"):
        out.append(("assistant", "async () => { closeModal(); document.querySelectorAll('.ask-wrap').forEach(a => a.remove()); show('schedule'); aiToggle(true); }", None))
        # the answer «как…» from the guide (points and buttons) and a proposed task to an employee, at the bottom of the log
        ask_ = ("async () => {{ closeModal(); AI.msgs = []; aiToggle(false); show('schedule'); aiToggle(true); "
                "while (AI.busy) await new Promise(r => setTimeout(r, 50)); await aiAsk({q!r}); }}")
        out.append(("assistant/howto", ask_.format(q="Как дать задание медсестре?"), None))
        out.append(("assistant/howto-guide", ask_.format(q="Как подключить телефон?"), None))
        if await p.evaluate("() => can('tasks_assign')"):
            out.append(("assistant/staff-task", ask_.format(q="Поставь задачу медсестре: проверить стерилизатор завтра до 12:00"), None))
        if "settings" in views:
            out.append(("assistant/settings-ai", "async () => { closeModal(); show('settings'); settingsGo('ai', {flash: false}); }", None))
    out.append(("tasks", "async () => { closeModal(); await openTasks(); }", None))  # 3.27: the bell's window «Задачи»
    # «Подключить мой телефон» in the user's menu: the personal QR at once. The pairing is stubbed: the harness never calls the cloud.
    out.append(("menu/my-phone", """async () => { closeModal(); if (!window.__vqaPost) { window.__vqaPost = post;
          post = (k, n, a) => n === 'stock_cloud_pair' ? Promise.resolve({minutes: 15, name: (ME || {}).name,
            qr: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 29 29'><rect width='29' height='29' fill='white'/><rect x='2' y='2' width='7' height='7'/><rect x='20' y='2' width='7' height='7'/><rect x='2' y='20' width='7' height='7'/></svg>"})
            : window.__vqaPost(k, n, a); }
          document.getElementById('ucPhone').click(); await new Promise(r => setTimeout(r, 300)); }""", None))
    if await p.evaluate("() => can('staff')"):  # 3.28: the employee's card with «Может утверждать списания» (the stock manager)
        out.append(("staff/employee-card", """async () => { closeModal(); show('staff'); const r = await authApi.staff_list();
          editStaff((r.staff || r).find(x => x.login === 'vqa_manager')); }""", None))
    if "shifts" in views:  # 3.29: «Табель» (the correction of a day with the break, the settings), «Чек-лист смены» and its window
        out.append(("shifts/fact", "async () => { closeModal(); S.shTab = 'fact'; show('shifts'); await loadTimesheet(); }", None))
        if await p.evaluate("() => can('shifts_edit')"):
            out.append(("shifts/mark-edit", """async () => { closeModal(); S.shTab = 'fact'; show('shifts'); await loadTimesheet();
              const p = S.tsData.rows.find(r => Object.values(r.cells).some(c => c.came)) || S.tsData.rows[0];
              if (p) editMark(p.key, Object.keys(p.cells).find(d => p.cells[d].came) || S.tsData.days[0]); }""", None))
            out.append(("shifts/ts-settings", "async () => { closeModal(); S.shTab = 'fact'; show('shifts'); await loadTimesheet(); tsSettings(S.tsData.settings); }", None))
        if await p.evaluate("() => canAny('shifts_edit', 'staff')"):
            out.append(("shifts/list", "async () => { closeModal(); S.shTab = 'list'; show('shifts'); await loadShiftLists(); }", None))
            out.append(("shifts/list-edit", "async () => { closeModal(); S.shTab = 'list'; show('shifts'); await loadShiftLists(); editShiftList('nurse'); }", None))
    # «Перерыв» at the computer: the signed-in employee comes and begins a break (in the demo copy), then the menu of the user
    # («Закончить перерыв (с …)») and the bar of «Табель» (the break in the line, «Закончить перерыв» next to «Я ушёл»)
    if await p.evaluate("async () => { const m = await api.time_me().catch(() => null); return !!(m && m.can_break); }"):
        brk = """const me = await api.time_me().catch(() => null);
          if (me && me.state !== 'in') await api.time_clock('in').catch(() => null);
          if (!((await api.time_me().catch(() => ({}))).break_since)) await api.time_clock('break').catch(() => null);
          await refreshClock();"""
        out.append(("menu/user-break", f"""async () => {{ closeModal(); {brk}
          if (document.getElementById('ucMenu').hidden) document.getElementById('ucBtn').click(); await new Promise(r => setTimeout(r, 300)); }}""", None))
        if "shifts" in views:
            out.append(("shifts/fact-break", f"async () => {{ closeModal(); {brk} S.shTab = 'fact'; show('shifts'); await loadTimesheet(); }}", None))
    if ARGS.only:
        out = [x for x in out if ARGS.only in x[0]]
    return out


async def run_screen(t, name, opener, extra, size, ids):
    p = t.page
    t0 = time.time()
    try:
        await p.evaluate(opener, NOTES if name == "update-dialog" else None)
    except Exception as e:
        ISSUES.append({"kind": "error", "sev": "warn", "sel": "", "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0}, "info": str(e).split("\n")[0][:200],
                       "track": t.name, "screen": name, "size": f"{size[0]}×{size[1]}", "theme": "", "allowed": False})
        return
    await t.settle(300)
    await t.clean()
    if ARGS.eval:
        print(f"eval {t.name} {name}:", await p.evaluate(ARGS.eval), flush=True)
    subs = [(name, None)]
    if extra in ("#mtTabs", "#eqTabs"):  # the tabs of a card: each one is a screen
        keys = await p.evaluate(f"() => [...document.querySelectorAll('{extra} button[data-t]')].filter(b => !b.hidden).map(b => [b.dataset.t, b.textContent.trim()])")
        fn = "mtTab" if extra == "#mtTabs" else "eqTab"
        subs = [(f"{name}/{k}", f"() => {{ {fn}('{k}'); document.querySelectorAll('*').forEach(e => {{ if (e.scrollTop) e.scrollTop = 0; }}); }}") for k, _ in keys] or subs
    root = extra if name in ASK_SCREENS else None
    for sub, open_sub in subs:
        if open_sub:
            await p.evaluate(open_sub)
            await t.settle(150)
            await t.clean()
        for theme in THEMES:
            await p.evaluate("(th) => DDTheme.set(th, ME && ME.login)", theme)
            await p.wait_for_timeout(120)
            found = await t.check(sub, size, theme, root=root, focus=theme == "light")
            await t.capture(sub, size, theme)
            if found:
                await t.crops(found, size, theme)
                await p.evaluate("() => document.querySelectorAll('*').forEach(e => { if (e.scrollTop && !e.matches('.ask-notes')) {} })")
            if theme == "light" and name not in (*ASK_SCREENS, *OPEN_MENU):
                await t.menus(sub, size, theme)
    if name in ASK_SCREENS:
        await p.keyboard.press("Escape")
    if name in OPEN_MENU:  # closed again, or it would cover the next screen
        await p.evaluate("() => { const m = document.getElementById('ucMenu'); if (m) m.hidden = true; }")
    TIMES[f"{t.name}:{name}:{size[0]}"] = round(time.time() - t0, 1)


async def desk_track(browser, label, size, who, ids, login):
    ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce", locale="ru-RU")
    await ctx.add_init_script(FETCHES)
    await ctx.add_init_script(HINTS_OFF)
    page = await ctx.new_page()
    t = Track(label, ctx, page)
    await page.goto(URL)
    await page.wait_for_function("typeof authApi !== 'undefined'")
    await login(t)
    await page.wait_for_function("typeof S !== 'undefined' && S.day && typeof ME !== 'undefined' && ME", timeout=30000)
    await t.settle(400)
    for name, opener, extra in await screen_list(t, ids):
        await run_screen(t, name, opener, extra, size, ids)
    await ctx.close()


async def login_director(t):
    await t.page.evaluate("(tok) => sessionStorage.setItem(SESSION_KEY, tok)", TOKEN["director"])
    await t.page.reload()


async def login_pin(t):
    """The nurse signs in as at the clinic: the tile with her name on «Кто работает?», then the PIN on the pad."""
    p = t.page
    await p.evaluate("(id) => localStorage.setItem('dd.lastUser', String(id))", USERS["nurse"])
    await p.reload()
    await p.wait_for_selector(".pin-tile, #toPin", timeout=20000)
    if not await p.locator(".pin-tile").count():
        await p.locator("#toPin").click()
    await p.locator(f'.pin-tile[data-u="{USERS["nurse"]}"]').click()
    for ch in PIN["nurse"]:
        await p.locator(f'.pin-pad button[data-d="{ch}"]').click()
    await p.locator('.pin-pad button[data-a="ok"]').click()


async def login_password(t):
    p = t.page
    await p.evaluate("() => localStorage.removeItem('dd.lastUser')")
    await p.reload()
    await p.locator("#aLogin").fill("vqa_admin")
    await p.locator("#aPass").fill(PASS["admin"])
    await p.locator("#af .btn").click()


async def auth_track(browser, size):
    """The sign-in screens: the tiles «Кто работает?» with long names, the PIN pad, the password, the request, the first start."""
    ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, reduced_motion="reduce", locale="ru-RU")
    await ctx.add_init_script(FETCHES)
    page = await ctx.new_page()
    t = Track(f"sign-in {size[0]}", ctx, page)
    await page.goto(URL)
    await page.wait_for_function("typeof authApi !== 'undefined'")
    await page.evaluate("(id) => localStorage.setItem('dd.lastUser', String(id))", USERS["nurse"])
    await page.reload()
    # as login_pin: the start falls back to the password with «Вход по ПИН-коду» when its first list of PINs did not come
    # (seen under the load of every track at once: the track waited 30 s for tiles that never came)
    await page.wait_for_selector(".pin-tile, #toPin", timeout=20000)
    if not await page.locator(".pin-tile").count():
        await page.locator("#toPin").click()
    await page.wait_for_selector(".pin-tile")
    users = await page.evaluate("() => authApi.pin_users()")
    nurse = next(u for u in users if u["id"] == USERS["nurse"])
    for name, js in (("sign-in/tiles", "() => renderPinLogin()"), ("sign-in/pin-pad", f"() => renderPinPad({json.dumps(nurse)})"),
                     ("sign-in/password", "() => renderAuth('login')"), ("sign-in/request", "() => renderAuth('register')"),
                     ("sign-in/first-start", "() => renderAuth('bootstrap')")):
        if ARGS.only and ARGS.only not in name:
            continue
        await page.evaluate(js)
        await t.settle(200)
        for theme in THEMES:
            await page.evaluate("(th) => DDTheme.set(th)", theme)
            await page.wait_for_timeout(120)
            found = await t.check(name, size, theme, focus=theme == "light")
            await t.capture(name, size, theme)
            if found:
                await t.crops(found, size, theme)
    await ctx.close()


async def print_track(browser, ids):
    """The printed sticker 40 × 30 mm of the equipment (a long name and a short one), of a material, the whole lists of
    «Остатки» and of the equipment register («Печать наклеек», 3.32.1) and two A4 sheets, as the printer gets them (the
    print media, the page's own size)."""
    ctx = await browser.new_context(viewport={"width": 1366, "height": 768}, device_scale_factor=3, reduced_motion="reduce", locale="ru-RU")
    await ctx.add_init_script(FETCHES)
    page = await ctx.new_page()
    t = Track("print", ctx, page)
    await page.goto(URL)
    await page.wait_for_function("typeof authApi !== 'undefined'")
    await login_director(t)
    await page.wait_for_function("typeof S !== 'undefined' && S.day && ME", timeout=30000)
    await t.settle(300)
    await page.evaluate("() => { window.print = () => { window.__printed = (window.__printed || 0) + 1; }; }")
    # the list's button of a screen, «Напечатать N наклеек?» answered «Печать» in the dialog itself (ask is a const of
    # app.js: a stand-in put on window never reaches it), until window.print() is called
    await page.evaluate("""() => { window.LIST_STICKERS = async (area, tab, btn) => {
      const wait = ms => new Promise(r => setTimeout(r, ms));
      document.querySelectorAll('.ask-wrap').forEach(a => a.remove()); S.eqOpen = null; S.eqView = 'list'; stockGo(area, tab);
      let b = null; for (let i = 0; i < 100 && !(b = document.querySelector(btn)); i++) await wait(100);
      if (!b) throw new Error('no button ' + btn);
      const n0 = window.__printed || 0; b.click();
      let y = null; for (let i = 0; i < 50 && !(y = document.querySelector('.ask-wrap [data-a="yes"]')); i++) await wait(100);
      if (y) y.click();
      for (let i = 0; i < 300 && (window.__printed || 0) === n0; i++) await wait(100);
      if ((window.__printed || 0) === n0) throw new Error('nothing printed by ' + btn);
    }; }""")
    short_eq = await page.evaluate("async (id) => (await api.equipment_list('', false)).find(e => e.id !== id && e.name.length < 30).id", ids["eq"])
    jobs = [("print/sticker-long-name", f"() => eqPrintLabel({{id: {json.dumps(ids['eq'])}}})", (151, 113)),
            ("print/sticker", f"() => eqPrintLabel({{id: {json.dumps(short_eq)}}})", (151, 113)),
            ("print/material-sticker", f"() => mtPrintLabel({{id: {json.dumps(ids['mat'])}}})", (151, 113)),
            # 3.32.1 «Печать наклеек» by the screens' own buttons: the whole list of «Остатки» and of the equipment register
            ("print/material-list-stickers", f"async () => {{ await LIST_STICKERS('stock', 'balance', '#stLabels'); }}", (151, 113)),
            ("print/equipment-list-stickers", f"async () => {{ await LIST_STICKERS('equipment', 'equipment', '#eqStickers'); }}", (151, 113)),
            ("print/stock-balance-A4", "async () => { stockGo('stock', 'balance'); await new Promise(r => setTimeout(r, 1200)); await printBalance(false); }", (688, 1000)),
            ("print/equipment-inventory-A4", "async () => printEquipmentSheet(await api.equipment_list('', false), '')", (688, 1000))]
    for name, js, size in jobs:
        if ARGS.only and ARGS.only not in name:
            continue
        await page.emulate_media(media="screen")
        await page.set_viewport_size({"width": 1366, "height": 768})
        await page.evaluate(js)
        await t.settle(300)
        await page.evaluate("() => Promise.all([...document.querySelectorAll('#printArea img')].map(i => i.decode().catch(() => null)))")
        await page.emulate_media(media="print")
        await page.set_viewport_size({"width": size[0], "height": size[1]})
        await page.wait_for_timeout(150)
        found = await t.check(name, size, "print", root="#printArea")
        await t.capture(name, size, "print", full=size[0] > 300 or "list" in name)
        if found:
            await t.crops(found, size, "print")
    await page.emulate_media(media="screen")
    await ctx.close()


async def phone_track(browser, ids):
    """The stock app on a phone (/s/, as the computer gives it on the clinic's Wi-Fi), at 390×844, light and dark."""
    out = []
    for theme in THEMES:
        ctx = await browser.new_context(viewport={"width": PHONE[0], "height": PHONE[1]}, device_scale_factor=2, is_mobile=True, has_touch=True,
                                        color_scheme=theme, reduced_motion="reduce", locale="ru-RU")
        await ctx.add_init_script(FETCHES)
        page = await ctx.new_page()
        t = Track("phone", ctx, page)
        await page.goto(URL + "s/")
        await t.settle(300)
        if not ARGS.only or ARGS.only in "phone/connect":
            found = await t.check("phone/connect", PHONE, theme)
            await t.capture("phone/connect", PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
        await page.evaluate("""([d, name]) => localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token, login: 'director',
            name, role_title: 'Директор'}))""", [PH, NAMES["director"]])
        await page.goto(URL + "s/#/pin")
        await page.reload()
        await t.settle(400)
        for name in ("phone/pin",):
            found = await t.check(name, PHONE, theme)
            await t.capture(name, PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
        if not ARGS.only or ARGS.only in "phone/password":
            # 3.25 «Войти по паролю» on one's own phone: the person's card instead of the login
            await page.get_by_role("link", name="Войти по паролю").click()
            await t.settle(350)
            found = await t.check("phone/password", PHONE, theme)
            await t.capture("phone/password", PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
            await page.evaluate("() => { location.hash = '#/pin'; }")
            await t.settle(350)
        for ch in PH["pin"]:
            await page.get_by_role("button", name=ch, exact=True).first.click()
            await page.wait_for_timeout(60)
        await page.wait_for_timeout(1500)
        await t.settle(400)
        routes = [("phone/home", "#/"), ("phone/stock", "#/stock"), ("phone/material", f"#/mat/{ids['matnum']}"),
                  ("phone/equipment", f"#/inv/{ids['inv']}"), ("phone/equipment-list", "#/eq"), ("phone/service", "#/svc"),
                  ("phone/expiring", "#/exp"), ("phone/approvals", "#/aps"), ("phone/requests", "#/reqs"), ("phone/me", "#/me"),
                  ("phone/receive", "#/do/receive"), ("phone/use", "#/do/use"), ("phone/transfer", "#/do/transfer"),
                  ("phone/writeoff", "#/do/writeoff"), ("phone/request", "#/do/request"),
                  ("phone/tasks", "#/tasks"), ("phone/tasks-add", "#/tasks/add"),  # 3.27
                  # 3.33 «Инструменты»: «Что сделать?» of an instrument (its video first) and of a set, the player of a real clip
                  ("phone/instrument-what", "#/w/e/demo_i1"), ("phone/set-what", "#/w/e/demo_n1")]
        if ids.get("clip"):
            routes.append(("phone/media-player", f"#/media/e/{ids['clip']}"))
        if ids.get("lesson"):  # 3.34 «Смотреть обучение»: the lessons of an instrument (playing), of a piece of equipment, of a material
            routes += [("phone/learn", "#/learn/e/demo_i1"), ("phone/learn-eq", f"#/learn/e/{ids['eq']}"), ("phone/learn-mat", f"#/learn/m/{ids['mat']}"),
                       ("phone/what-learn", f"#/w/e/{ids['eq']}")]
        for name, h in routes:
            if ARGS.only and ARGS.only not in name:
                continue
            await page.evaluate("(h) => { location.hash = h; }", h)
            await t.settle(350)
            if name == "phone/tasks-add":  # 3.27: a person chosen (the red frame), the date and the time open
                await page.wait_for_selector(".tk-p", timeout=10000)
                await page.locator(".tk-p").first.click()
                await page.locator('[data-w="date"]').click()
                await t.settle(150)
            await page.evaluate("() => window.scrollTo(0, 0)")
            found = await t.check(name, PHONE, theme)
            await t.capture(name, PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
        # 3.27: «Задачи» and «Поставить задачу» on a narrow phone too; 3.34: «Обучение» and «Что сделать?» with its row
        narrow = [("phone/tasks", "#/tasks"), ("phone/tasks-add", "#/tasks/add")]
        if ids.get("lesson"):
            narrow += [("phone/learn", "#/learn/e/demo_i1"), ("phone/instrument-what", "#/w/e/demo_i1")]
        if not ARGS.only or any(ARGS.only in n or n.startswith(ARGS.only) for n, _ in narrow):
            await page.set_viewport_size({"width": 320, "height": 640})
            for name, h in narrow:
                if ARGS.only and ARGS.only not in name:
                    continue
                await page.evaluate("(h) => { location.hash = h; }", h)
                await t.settle(350)
                await page.evaluate("() => window.scrollTo(0, 0)")
                found = await t.check(name, (320, 640), theme)
                await t.capture(name, (320, 640), theme)
                if found:
                    await t.crops(found, (320, 640), theme)
            await page.set_viewport_size({"width": PHONE[0], "height": PHONE[1]})
        if not ARGS.only or ARGS.only in "phone/password-login" or ARGS.only in "phone/soon":
            # 3.25: a phone connected by the clinic code — «Вход по паролю» with the login, then an employee whose position
            # has nothing on the phone yet signs in by the login and the password of the program
            await page.evaluate("""(d) => { localStorage.removeItem('dd.session'); localStorage.removeItem('dd.user');
                localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token})); }""", PH_FREE)
            await page.goto(URL + "s/#/pw")
            await page.reload()
            await t.settle(400)
            found = await t.check("phone/password-login", PHONE, theme)
            await t.capture("phone/password-login", PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
            await page.fill("#lg", SOON["login"])
            await page.fill("#pw", SOON["pass"])
            await page.click("#go")
            await page.wait_for_selector(".soon", timeout=15000)
            await t.settle(400)
            found = await t.check("phone/soon", PHONE, theme)
            await t.capture("phone/soon", PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
            # 3.27: a position with no screens yet has its tasks («Мои задачи» on «скоро появится»), without the tab bar
            await page.evaluate("() => { location.hash = '#/tasks'; }")
            await t.settle(400)
            found = await t.check("phone/soon-tasks", PHONE, theme)
            await t.capture("phone/soon-tasks", PHONE, theme)
            if found:
                await t.crops(found, PHONE, theme)
        await ctx.close()
    return out


# 3.32.2: the app as the internet gives it (not /s/ of the clinic's Wi-Fi): «Подключите свой телефон» with «Сканировать QR-код»
# (the home-screen app's own scanner, the variant «А»), its sheet, and the personal QR of someone who has a PIN already —
# «Введите свой ПИН-код» once — then «Не помню ПИН — придумать новый». The copied phone/ is served at an https address of its
# own (a secure page: the camera's button is there), its API is that address too and answers pair_info alone: nothing goes out.
CLOUD_PHONE = "https://stock.vqa"


async def phone_cloud_track(browser):
    if ARGS.only and not any(ARGS.only in n or n.startswith(ARGS.only) for n in ("phone/cloud-connect", "phone/cloud-scan",
                                                                                  "phone/cloud-pair-known", "phone/cloud-pair-forgot")):
        return
    root = TMP / "phone"
    types = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml", ".png": "image/png",
             ".json": "application/json", ".webmanifest": "application/manifest+json", ".woff2": "font/woff2"}

    async def serve(route):
        path = route.request.url.split(CLOUD_PHONE, 1)[1].split("#")[0].split("?")[0]
        if path.startswith("/api/"):
            if path.endswith("/p/pair_info"):
                return await route.fulfill(status=200, content_type="application/json", body=json.dumps(
                    {"name": NAMES["nurse"], "role_title": "Медсестра", "clinic": "Улыбка Плюс", "has_pin": True, "mine": False}))
            return await route.fulfill(status=404, content_type="application/json", body='{"error": "нет"}')
        if path == "/config.js":
            return await route.fulfill(status=200, content_type="text/javascript", body=f'window.DD_API = "{CLOUD_PHONE}/api";'
                                       ' window.DD_LOCAL = false; window.DD_BASE = "/";')
        f = root / path.lstrip("/")
        if not f.is_file():
            f = root / "index.html"  # /j and the routes: the app's page, as Vercel gives it
        await route.fulfill(status=200, content_type=types.get(f.suffix, "application/octet-stream"), body=f.read_bytes())

    for size in (PHONE, (320, 640)):
        for theme in THEMES:
            ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=2, is_mobile=True,
                                            has_touch=True, color_scheme=theme, reduced_motion="reduce", locale="ru-RU",
                                            service_workers="block")
            await ctx.add_init_script(FETCHES)
            await ctx.route(CLOUD_PHONE + "/**", serve)
            await ctx.route(re.compile(r"^https://(?!stock\.vqa)"), lambda r: r.abort())  # nothing else: no CDN, no cloud
            page = await ctx.new_page()
            t = Track("phone-cloud", ctx, page)

            async def look(name):
                found = await t.check(name, size, theme)
                await t.capture(name, size, theme)
                if found:
                    await t.crops(found, size, theme)

            await page.goto(CLOUD_PHONE + "/")
            await page.wait_for_selector("#jscan", timeout=15000)
            await t.settle(300)
            await look("phone/cloud-connect")
            await page.click("#jscan")
            await page.wait_for_selector(".sheet", timeout=10000)
            await t.settle(600)
            await look("phone/cloud-scan")
            await page.goto(CLOUD_PHONE + "/j#" + "K" * 20)
            await page.wait_for_selector("#forgot", timeout=15000)
            await t.settle(400)
            await look("phone/cloud-pair-known")
            await page.click("#forgot")
            await t.settle(300)
            await look("phone/cloud-pair-forgot")
            await ctx.close()


# 3.26: the nurse presses with a thumb in gloves — every button of her screens is at least 60 px high (the tiles, the red
# «Я на месте», «Записать N шт.», the stepper, the ready numbers, the forms' buttons); the back arrow, the avatar, the name
# of the cabinet in the header and the tabs (3.28: the manager's «Ждут выдачи» / «Выданы сегодня» too) are the exceptions of the design
TARGETS = """() => {
  const out = [];
  const shown = e => e.checkVisibility({opacityProperty: true, visibilityProperty: true});
  for (const e of document.querySelectorAll('#app button, #app a.btn, #app a.tl, #app .row, .sheet button, .sheet .row')) {
    if (!shown(e) || e.closest('.tabs,.nhd,.top,.seg2') || e.matches('.back,.av,.chip,[data-del],.sc-close')) continue;
    const r = e.getBoundingClientRect();
    if (r.width < 1 || r.height >= 59.5) continue;
    const sel = e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + [...e.classList].map(c => '.' + c).join('');
    out.push({kind: 'small-target', sev: 'bug', sel, text: (e.textContent || e.getAttribute('aria-label') || '').trim().slice(0, 60),
              rect: {x: r.x, y: r.y, w: r.width, h: r.height}, info: `a nurse's button ${Math.round(r.height)} px high (at least 60)`});
  }
  return out; }"""


async def nurse_track(browser, ids):
    """3.26: the nurse's phone (/s/): the home of big tiles before and after «Начать смену» (the cabinet chosen in the sheet),
    «Записать расход» (both steps), «Получить со склада», «Материалы кабинета» and the forms with her cabinet put in;
    3.29: «Моя смена» — the screen, «Задачи на смену» (two ticked), the results, the history (this month and the one before),
    the break (the screen and the card of the home), «Завершить смену»; 390×844 and 320×640, light and dark."""
    db = DATA / "DentalDesk" / "clinic.db"
    for size in NURSE_SIZES:
        for theme in THEMES:
            if ARGS.only and "nurse" not in ARGS.only and ARGS.only not in "phone/":
                return
            # every pass starts before «Я на месте»: the marks of the pass before are taken back (the phone gets them deleted)
            with sqlite3.connect(db, timeout=30) as c:
                day = time.strftime("%Y-%m-%d")
                c.execute("DELETE FROM shift_marks WHERE login='vqa_nurse'")
                c.execute("DELETE FROM time_marks WHERE person='login:vqa_nurse' AND date>=?", (day,))
                if c.execute("SELECT 1 FROM sqlite_master WHERE name='shift_checks'").fetchone():  # 3.29
                    c.execute("DELETE FROM shift_checks WHERE login='vqa_nurse'")
            ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=2, is_mobile=True,
                                            has_touch=True, color_scheme=theme, reduced_motion="reduce", locale="ru-RU")
            await ctx.add_init_script(FETCHES)
            page = await ctx.new_page()
            page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
            t = Track("phone-nurse", ctx, page)
            await page.goto(URL + "s/")
            await page.evaluate("""([d, name]) => localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token, login: 'vqa_nurse',
                name, role_title: 'Медсестра'}))""", [PHN, NAMES["nurse"]])
            await page.goto(URL + "s/#/pin")
            await page.reload()
            await t.settle(400)
            for ch in PHN["pin"]:
                await page.get_by_role("button", name=ch, exact=True).first.click()
                await page.wait_for_timeout(60)
            await page.wait_for_timeout(1500)
            await t.settle(400)

            async def look(name, scroll=True):
                if scroll:
                    await page.evaluate("() => window.scrollTo(0, 0)")
                await page.evaluate("() => document.querySelectorAll('.toast').forEach(t => t.remove())")  # «Отмечено: …» passes by itself
                found = await t.check(name, size, theme)
                for i in await page.evaluate(TARGETS):
                    i.update(track=t.name, screen=name, size=f"{size[0]}×{size[1]}", theme=theme)
                    i["allowed"] = allowed(i)
                    ISSUES.append(i)
                    found.append(i)
                await t.capture(name, size, theme)
                if found:
                    await t.crops(found, size, theme)

            await page.evaluate("() => { location.hash = '#/'; }")
            await t.settle(350)
            await look("phone/nurse-home")
            await page.locator("#msStart").click()
            await page.wait_for_timeout(400)
            await look("phone/nurse-choose-cabinet", scroll=False)
            await page.locator(f'[data-c="{CAB["id"]}"]').click()
            await page.wait_for_timeout(1200)
            await t.settle(400)
            await look("phone/nurse-home-in")
            routes = [("phone/nurse-use", "#/use"), ("phone/nurse-use-qty", f"#/use?m={ids['mat']}"), ("phone/nurse-get", "#/get"),
                      ("phone/nurse-cabinet", "#/n/cabinet"), ("phone/nurse-request", "#/n/request"),
                      ("phone/nurse-writeoff", "#/n/writeoff"), ("phone/nurse-return", "#/n/return"), ("phone/nurse-take", "#/n/take"),
                      ("phone/nurse-me", "#/me"), ("phone/nurse-tasks", "#/tasks"),  # 3.27
                      ("phone/nurse-what", f"#/w/m/{ids['mat']}"),  # 3.31 «Что сделать?» after a scan
                      ("phone/nurse-set-what", "#/w/e/demo_n1"),  # 3.33: a set — «Отправить на стерилизацию»
                      ("phone/nurse-shift", "#/shift"), ("phone/nurse-shift-list", "#/shift/list")]  # 3.29 (the last: its items are ticked)
            if ids.get("lesson"):  # 3.34: «Смотреть обучение» of an instrument and the lessons themselves, the nurse's own progress
                routes[-2:-2] = [("phone/nurse-ins-what", "#/w/e/demo_i1"), ("phone/nurse-learn", "#/learn/e/demo_i1")]
            for name, h in routes:
                await page.evaluate("(h) => { location.hash = h; }", h)
                await t.settle(350)
                await look(name)

            def missing(sel, info, screen):
                ISSUES.append({"kind": "error", "sev": "bug", "sel": sel, "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                               "info": info, "track": t.name, "screen": screen, "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})

            async def tap(sel, screen, info):
                if not await page.locator(sel).count():
                    return missing(sel, info, screen)
                await page.locator(sel).first.click()
                await page.wait_for_timeout(1200)
                await t.settle(300)
                return True

            # 3.29: two items of «Задачи на смену» ticked, then the results and the history of the shifts
            for _ in range(2):
                await tap(".ms-ck:not(.on)", "phone/nurse-shift-list", "no item of «Задачи на смену» to tick")
            await look("phone/nurse-shift-list-ticked")
            prev = (datetime.date.today().replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m")
            for name, h in (("phone/nurse-shift-results", "#/shift/results"), ("phone/nurse-shift-history", "#/shift/history"),
                            ("phone/nurse-shift-history-prev", f"#/shift/history?m={prev}")):
                await page.evaluate("(h) => { location.hash = h; }", h)
                await t.settle(350)
                await look(name)
            # the break: the screen, the card of the home, «Закончить перерыв»
            await page.evaluate("() => { location.hash = '#/shift'; }")
            await t.settle(350)
            if await tap("#msBreak", "phone/nurse-shift", "no «Перерыв» on the screen of the shift"):
                await look("phone/nurse-shift-break")
                await page.evaluate("() => { location.hash = '#/'; }")
                await t.settle(350)
                await look("phone/nurse-home-break")
                await tap("#msBack", "phone/nurse-home-break", "no «Закончить перерыв» on the card of the home")
            # «Завершить смену» (confirmed), then the screen and the home after it
            await page.evaluate("() => { location.hash = '#/shift'; }")
            await t.settle(350)
            if await tap("#msEnd", "phone/nurse-shift", "no «Завершить смену» on the screen of the shift"):
                await look("phone/nurse-shift-left")
                await page.evaluate("() => { location.hash = '#/'; }")
                await t.settle(350)
                await look("phone/nurse-home-left")
            await ctx.close()


async def manager_track(browser, ids):
    """3.28: the stock manager's phone (/s/): the home «Плитки и решения» (the write-off to decide, the tiles), «Заявки
    медсестёр» (both tabs; one cabinet short of stock), «Списания на проверке», «Все разделы», «Журнал»; 390×844 and 320×640,
    light and dark. Nothing is decided or issued: the seeds stay for every pass."""
    for size in NURSE_SIZES:
        for theme in THEMES:
            if ARGS.only and "manager" not in ARGS.only and ARGS.only not in "phone/":
                return
            ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=2, is_mobile=True,
                                            has_touch=True, color_scheme=theme, reduced_motion="reduce", locale="ru-RU")
            await ctx.add_init_script(FETCHES)
            page = await ctx.new_page()
            t = Track("phone-manager", ctx, page)
            await page.goto(URL + "s/")
            await page.evaluate("""([d, l, name]) => localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token, login: l,
                name, role_title: 'Менеджер склада'}))""", [PHM, MGR["login"], MGR["name"]])
            await page.goto(URL + "s/#/pin")
            await page.reload()
            await t.settle(400)
            for ch in PHM["pin"]:
                await page.get_by_role("button", name=ch, exact=True).first.click()
                await page.wait_for_timeout(60)
            await page.wait_for_timeout(1500)
            await t.settle(400)

            async def look(name):
                await page.evaluate("() => window.scrollTo(0, 0)")
                await page.evaluate("() => document.querySelectorAll('.toast').forEach(t => t.remove())")
                found = await t.check(name, size, theme)
                for i in await page.evaluate(TARGETS):  # the same thumbs as the nurse's: the big buttons of the design
                    i.update(track=t.name, screen=name, size=f"{size[0]}×{size[1]}", theme=theme)
                    i["allowed"] = allowed(i)
                    ISSUES.append(i)
                    found.append(i)
                await t.capture(name, size, theme, full=True)
                if found:
                    await t.crops(found, size, theme)

            for name, h in (("phone/manager-home", "#/"), ("phone/manager-requests", "#/mreq"), ("phone/manager-approvals", "#/aps"),
                            ("phone/manager-all", "#/all"), ("phone/manager-log", "#/log"),
                            ("phone/manager-shift", "#/shift"),  # 3.29: «Моя смена» of a position without a cabinet
                            ("phone/manager-what", f"#/w/m/{ids['mat']}")):  # 3.31 «Что сделать?» after a scan
                await page.evaluate("(h) => { location.hash = h; }", h)
                await t.settle(400)
                if name == "phone/manager-home" and not await page.locator(".dec").count():
                    ISSUES.append({"kind": "error", "sev": "bug", "sel": ".dec", "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                                   "info": "no write-off to decide on the manager's home", "track": t.name, "screen": name,
                                   "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})
                await look(name)
                if name == "phone/manager-requests":
                    await page.locator('[data-t="done"]').click()
                    await t.settle(300)
                    await look("phone/manager-requests-done")
                    await page.locator('[data-t="wait"]').click()
                    await t.settle(200)
            await newmat_flow(t, page, look, size, theme)
            await ctx.close()


async def newmat_flow(t, page, look, size, theme):
    """3.32 «Новый материал по фото» on the stock manager's phone: the box to take the photo; a made-up package (package_jpg)
    while this computer reads it (its answer held back for the capture); the card filled from what Windows OCR read (the AI is
    off in the harness), with «Похоже, уже есть» (a card of the same maker). Nothing is added: the seeds stay for every pass."""
    def bug(sel, info, screen):
        ISSUES.append({"kind": "error", "sev": "bug", "sel": sel, "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0}, "info": info,
                       "track": t.name, "screen": screen, "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})

    await page.evaluate("() => { S.nm = null; location.hash = '#/newmat'; }")
    await t.settle(400)
    await look("phone/manager-newmat")
    hold = asyncio.Event()

    async def stall(route):
        await hold.wait()
        await route.continue_()

    await page.route("**/p/recog_get", stall)
    await page.locator("input[data-nmph]").first.set_input_files(str(package_jpg()))
    try:
        await page.wait_for_selector("#nmwait:not([hidden])", timeout=15000)
    except Exception:  # noqa: BLE001
        bug("#nmwait", "no «Читаю упаковку…» over the photo after it was taken", "phone/manager-newmat-reading")
    await t.settle(200)
    await look("phone/manager-newmat-reading")
    hold.set()
    await page.unroute("**/p/recog_get")
    try:
        await page.wait_for_function("() => S.nm && S.nm.st === 'form'", timeout=60000)
    except Exception:  # noqa: BLE001
        bug("#app", "the package was not read in a minute (the clinic's computer: Windows OCR)", "phone/manager-newmat-filled")
    await t.settle(300)
    got = await page.evaluate("() => S.nm ? {name: S.nm.f.name || '', bar: S.nm.f.barcode || '', got: S.nm.got.size} : {}")
    if "Флоурест" not in got.get("name", "") or got.get("bar") != "4607123456781":
        bug("[data-k=name]", f"the made-up package read wrong: {got}", "phone/manager-newmat-filled")
    if not await page.locator(".nm-sim").count():
        bug("#nmsim", "no «Похоже, уже есть в справочнике» for a card of the same name and maker", "phone/manager-newmat-filled")
    await look("phone/manager-newmat-filled")
    await page.evaluate("() => { clearTimeout(S.nm && S.nm.timer); S.nm = null; }")


async def boss_track(browser, ids):
    """3.30: the управляющий's and the director's phones (/s/): the homes («Ждут вашего решения» with the first purchase; over
    the limit «Передать директору» for the управляющий, the buttons for the director; the month's summary), «Ждут решения»
    and the tiles' screens; 390×844 and 320×640, light and dark. Nothing is decided or passed on: the seeds stay for every pass."""
    who = (("chief", PHC, CHIEF["login"], CHIEF["name"], "Управляющий",
            (("phone/chief-home", "#/"), ("phone/chief-decisions", "#/dec"), ("phone/chief-places", "#/places"),
             ("phone/chief-cabinets", "#/cabs"), ("phone/chief-inventory", "#/invs"), ("phone/chief-norms", "#/norms"),
             ("phone/chief-control", "#/ctl"), ("phone/chief-all", "#/all"),
             ("phone/chief-what", f"#/w/m/{ids['mat']}"), ("phone/chief-what-eq", f"#/w/e/{ids['eq']}"))),  # 3.31
           ("director", PHD, "director", NAMES["director"], "Директор",
            (("phone/director-home", "#/"), ("phone/director-decisions", "#/dec"), ("phone/director-finance", "#/fin"),
             ("phone/director-budget", "#/budget"), ("phone/director-by-doctor", "#/bydoc"), ("phone/director-losses", "#/losses"),
             ("phone/director-cost", "#/cost"), ("phone/director-reports", "#/reports"), ("phone/director-all", "#/all"),
             ("phone/director-what", f"#/w/m/{ids['mat']}"))))  # 3.31
    for role, dev, login, name, title, routes in who:
        for size in NURSE_SIZES:
            for theme in THEMES:
                if ARGS.only and role not in ARGS.only and ARGS.only not in "phone/":
                    break
                ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=2, is_mobile=True,
                                                has_touch=True, color_scheme=theme, reduced_motion="reduce", locale="ru-RU")
                await ctx.add_init_script(FETCHES)
                page = await ctx.new_page()
                t = Track("phone-" + role, ctx, page)
                await page.goto(URL + "s/")
                await page.evaluate("""([d, l, name, title]) => localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token,
                    login: l, name, role_title: title}))""", [dev, login, name, title])
                await page.goto(URL + "s/#/pin")
                await page.reload()
                await t.settle(400)
                for ch in dev["pin"]:
                    await page.get_by_role("button", name=ch, exact=True).first.click()
                    await page.wait_for_timeout(60)
                await page.wait_for_timeout(1500)
                await t.settle(400)
                for screen, h in routes:
                    await page.evaluate("(h) => { location.hash = h; }", h)
                    await t.settle(400)
                    if screen.endswith("-home") and not await page.locator(".dec").count():
                        ISSUES.append({"kind": "error", "sev": "bug", "sel": ".dec", "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                                       "info": f"no purchase to decide on the {role}'s home", "track": t.name, "screen": screen,
                                       "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})
                    await page.evaluate("() => window.scrollTo(0, 0)")
                    await page.evaluate("() => document.querySelectorAll('.toast').forEach(t => t.remove())")
                    found = await t.check(screen, size, theme)
                    await t.capture(screen, size, theme, full=True)
                    if found:
                        await t.crops(found, size, theme)
                await ctx.close()


async def doctor_track(browser, ids):
    """3.31: the doctor's phone (/s/): the home «Крупные плитки» (on one screen at 390×844; the card of the shift with his hours
    and the nurse of his cabinet), «Заказать материалы» (two added: the steppers and «Отправить заявку · 2 позиции»), «Мои
    заявки» (the first opened), «Нормы расхода», «Материалы кабинета», «Записать расход», «Испорчено или просрочено», «Моя
    смена», «Что сделать?» after a scan of a material (equipment: straight to its card); 390×844 and 320×640, light and dark.
    No price anywhere. Nothing is sent: the seeds stay for every pass."""
    for size in NURSE_SIZES:
        for theme in THEMES:
            if ARGS.only and "doctor" not in ARGS.only and ARGS.only not in "phone/":
                return
            ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=2, is_mobile=True,
                                            has_touch=True, color_scheme=theme, reduced_motion="reduce", locale="ru-RU")
            await ctx.add_init_script(FETCHES)
            page = await ctx.new_page()
            t = Track("phone-doctor", ctx, page)
            await page.goto(URL + "s/")
            await page.evaluate("""([d, l, name]) => localStorage.setItem('dd.device', JSON.stringify({id: d.id, token: d.token, login: l,
                name, role_title: 'Врач'}))""", [PHDOC, DOC["login"], DOC["name"]])
            await page.goto(URL + "s/#/pin")
            await page.reload()
            await t.settle(400)
            for ch in PHDOC["pin"]:
                await page.get_by_role("button", name=ch, exact=True).first.click()
                await page.wait_for_timeout(60)
            await page.wait_for_timeout(1500)
            await t.settle(400)

            def bug(sel, info, screen):
                ISSUES.append({"kind": "error", "sev": "bug", "sel": sel, "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                               "info": info, "track": t.name, "screen": screen, "size": f"{size[0]}×{size[1]}", "theme": theme, "allowed": False})

            async def look(name, scroll=True):
                if scroll:
                    await page.evaluate("() => window.scrollTo(0, 0)")
                await page.evaluate("() => document.querySelectorAll('.toast').forEach(t => t.remove())")
                if await page.evaluate("() => document.body.innerText.includes('₽')"):
                    bug("body", "a price on the doctor's screen (he sees no prices anywhere)", name)
                found = await t.check(name, size, theme)
                for i in await page.evaluate(TARGETS):  # the big buttons of the design, as the nurse's
                    i.update(track=t.name, screen=name, size=f"{size[0]}×{size[1]}", theme=theme)
                    i["allowed"] = allowed(i)
                    ISSUES.append(i)
                    found.append(i)
                await t.capture(name, size, theme, full=True)
                if found:
                    await t.crops(found, size, theme)

            async def to(h):
                await page.evaluate("(h) => { location.hash = h; }", h)
                await t.settle(400)

            await to("#/")
            if not await page.locator(".ms-card.dsh").count():
                bug(".ms-card.dsh", "no green line of the shift (his hours) on the doctor's home", "phone/doctor-home")
            elif "Медсестра" not in await page.locator(".ms-card.dsh").inner_text():
                bug(".ms-card.dsh", "no nurse of his cabinet on the card of the shift", "phone/doctor-home")
            if size == (390, 844) and await page.evaluate("""() => { const t = [...document.querySelectorAll('.tl')].pop(), n = document.querySelector('.tabs');
                    return !t || !n || t.getBoundingClientRect().bottom > n.getBoundingClientRect().top; }"""):
                bug(".tl", "the doctor's six tiles do not fit one screen above the tabs at 390×844", "phone/doctor-home")
            await look("phone/doctor-home")
            await to("#/order")
            await look("phone/doctor-order")
            for _ in range(2):
                if await page.locator(".oadd").count():
                    await page.locator(".oadd").first.click()
                    await page.wait_for_timeout(150)
            if await page.locator(".ostep [data-inc]").count():
                await page.locator(".ostep [data-inc]").first.click()
                await page.wait_for_timeout(150)
            if "2 позиции" not in (await page.locator("#osend").inner_text()).replace("\xa0", " "):
                bug("#osend", "«Отправить заявку · 2 позиции» after two materials added", "phone/doctor-order-added")
            await look("phone/doctor-order-added")
            await to("#/myreqs")
            if await page.locator(".myrq summary").count():
                await page.locator(".myrq summary").first.click()
                await page.wait_for_timeout(200)
            await look("phone/doctor-requests")
            for name, h in (("phone/doctor-norms", "#/norms"), ("phone/doctor-cabinet", "#/n/cabinet"), ("phone/doctor-use", "#/use"),
                            ("phone/doctor-writeoff", "#/n/writeoff"), ("phone/doctor-shift", "#/shift"),
                            ("phone/doctor-what", f"#/w/m/{ids['mat']}"), ("phone/doctor-tasks", "#/tasks")):
                await to(h)
                await look(name)
            await to(f"#/w/e/{ids['eq']}")
            if ids.get("lesson"):  # 3.34: this unit has a lesson — «Смотреть обучение» is something he can do
                if not await page.get_by_text("Смотреть обучение").count():
                    bug("#app", "equipment with a lesson found by a doctor: no «Смотреть обучение»", "phone/doctor-what-eq")
                else:
                    await look("phone/doctor-what-eq")
            elif not (await page.evaluate("() => location.hash")).startswith("#/e/"):
                bug("#app", "equipment found by a doctor: not its card (he can do nothing else with it)", "phone/doctor-what-eq")
            await ctx.close()


# --------------------------------------------------------------- the report
def report(elapsed):
    groups = {}
    for i in ISSUES:
        k = (i["kind"], i["sel"], i["text"])
        g = groups.setdefault(k, {**i, "where": [], "crops": [], "screens": []})
        g["where"].append(f"{i['size']} {i['theme']}")
        g["screens"].append(f"{i['track'].split(' ')[0]}: {i['screen']}")
        if i.get("crop"):
            g["crops"].append(i["crop"])
        if i["sev"] == "bug":
            g["sev"] = "bug"
    gl = sorted(groups.values(), key=lambda g: (g["allowed"], g["sev"] != "bug", g["kind"], g["screen"]))
    bugs = [g for g in gl if g["sev"] == "bug" and not g["allowed"]]
    (OUT / "issues.json").write_text(json.dumps({"bugs": len(bugs), "groups": gl, "times": TIMES, "elapsed": elapsed}, ensure_ascii=False, indent=1), encoding="utf-8")
    e = html.escape
    rows = []
    for n, g in enumerate(gl, 1):
        imgs = "".join(f'<a href="{e(c)}"><img src="{e(c)}" loading="lazy"></a>' for c in list(dict.fromkeys(g["crops"]))[:3])
        rows.append(f"""<section class="iss {e(g['sev'])}{' allowed' if g['allowed'] else ''}"><h3>{n}. <span class="k">{e(g['kind'])}</span>
          {e(g['sev'])}{' · allowed' if g['allowed'] else ''} — <b>{e(g['screen'])}</b>{f" and {len(set(g['screens'])) - 1} more screens" if len(set(g['screens'])) > 1 else ""}</h3>
          <p><code>{e(g['sel'])}</code></p><p>«{e(g['text'])}»</p><p class="info">{e(g['info'])}</p>
          <p class="where">{e(', '.join(dict.fromkeys(g['where'])))}</p><details><summary>screens</summary><p class="where">{e(' · '.join(dict.fromkeys(g['screens'])))}</p></details>
          <div class="crops">{imgs}</div></section>""")
    shots = "".join(f'<figure><a href="{e(s["file"])}"><img src="{e(s["file"])}" loading="lazy"></a><figcaption>{e(s["track"])} · {e(s["screen"])} · {e(s["size"])} {e(s["theme"])}</figcaption></figure>' for s in SHOTS)
    kinds = {}
    for g in gl:
        if not g["allowed"]:
            kinds[(g["kind"], g["sev"])] = kinds.get((g["kind"], g["sev"]), 0) + 1
    summary = "".join(f"<li><b>{e(k)}</b> ({e(s)}): {n}</li>" for (k, s), n in sorted(kinds.items()))
    (OUT / "report.html").write_text(f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Dental Desk visual QA</title>
<style>body{{font:14px/1.45 Inter,Segoe UI,sans-serif;margin:24px;color:#1d1d1f;background:#fafafa}}h1{{margin:0 0 6px}}
.iss{{background:#fff;border:1px solid #e3e3e6;border-left:4px solid #6D0100;border-radius:10px;padding:10px 14px;margin:10px 0}}
.iss.warn{{border-left-color:#c9a227}}.iss.allowed{{opacity:.55}}.iss h3{{margin:0 0 4px;font-size:15px}}.k{{font-family:Consolas,monospace}}
.iss p{{margin:2px 0}}.info{{color:#555}}.where{{color:#888;font-size:12px}}code{{font-size:12px}}
.crops img{{max-width:560px;max-height:360px;border:1px solid #ddd;border-radius:6px;margin:6px 6px 0 0}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}}figure{{margin:0}}figure img{{width:100%;border:1px solid #ddd;border-radius:6px}}
figcaption{{font-size:11px;color:#666}}</style>
<h1>Dental Desk visual QA</h1><p>{len(SHOTS)} captures, {len(gl)} findings ({len(bugs)} bugs not allowed), {elapsed:.0f} s.</p>
<ul>{summary}</ul>{''.join(rows) or '<p>Clean: no findings.</p>'}<h2>Every screen</h2><div class="grid">{shots}</div></html>""", encoding="utf-8")
    return bugs, gl


TOKEN, USERS = {}, {}


async def main():
    t0 = time.time()
    for _ in range(90):
        try:
            urllib.request.urlopen(URL, timeout=2)
            break
        except OSError:
            time.sleep(1)
    async with async_playwright() as play:
        browser = await play.chromium.launch(channel="msedge")
        ctx = await browser.new_context(viewport={"width": 1366, "height": 768}, locale="ru-RU")
        await ctx.add_init_script(FETCHES)
        page = await ctx.new_page()
        await page.goto(URL)
        await page.wait_for_function("typeof authApi !== 'undefined'")
        TOKEN["director"] = await page.evaluate("""async ([name, pw]) => {
          const r = await authApi.bootstrap({name, login: 'director', position: 'Директор', password: pw});
          sessionStorage.setItem(SESSION_KEY, r.token); return r.token; }""", [NAMES["director"], PASS["director"]])
        await page.reload()
        await page.wait_for_function("typeof S !== 'undefined' && S.day && ME", timeout=60000)
        await page.wait_for_timeout(2500)
        USERS.update(await page.evaluate(PREP, {"names": NAMES, "pass": PASS, "pin": PIN}))
        ids = prep_db()
        clip = await page.evaluate(UPLOAD_CLIP, [base64.b64encode(clip_mp4()).decode(), base64.b64encode(tiny_pdf()).decode(),
                                                 {"eq": ids["eq"], "mat": ids["mat"]}])  # the players have a real video
        print("clip:", clip, flush=True)
        await ctx.close()
        ids["clip"] = clip.split("|")[2] if clip.startswith("done|") else ""  # 3.33: the document of the clip, for the phone's player
        ids["lesson"] = clip.split("|")[2] if clip.startswith("lessons|") else ""  # 3.34: the lessons of «База знаний»
        print(f"set up in {time.time() - t0:.0f} s", flush=True)
        # 3.26: the phones first, the computer's screens after them. A screen of the computer with the phone's QR («Склад →
        # Телефон», «Настройки → Телефоны») connects the demo to a demo clinic of the stock cloud and syncs at once; the cloud's
        # list of phones has none of the phones written into the data here (PH, PHN, PH_FREE), so the sync disconnected them
        # in the middle of the phone tracks (the nurse's last pass ended on «Склад через Wi-Fi клиники»)
        res = await asyncio.gather(*[auth_track(browser, s) for s in DESK], print_track(browser, ids), phone_track(browser, ids), phone_cloud_track(browser),
                                   nurse_track(browser, ids), manager_track(browser, ids), boss_track(browser, ids), doctor_track(browser, ids),
                                   return_exceptions=True)
        jobs = [desk_track(browser, f"director {w}", (w, h), "director", ids, login_director) for w, h in DESK]
        jobs += [desk_track(browser, f"nurse-PIN {w}", (w, h), "nurse", ids, login_pin) for w, h in DESK]
        jobs += [desk_track(browser, f"admin-password {w}", (w, h), "admin", ids, login_password) for w, h in DESK]
        res += await asyncio.gather(*jobs, return_exceptions=True)
        for r in res:
            if isinstance(r, Exception):
                ISSUES.append({"kind": "error", "sev": "bug", "sel": "", "text": "", "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                               "info": f"{type(r).__name__}: {str(r)[:400]}", "track": "harness", "screen": "", "size": "", "theme": "", "allowed": False})
        await browser.close()
    return time.time() - t0


if __name__ == "__main__":
    if OUT.exists():
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        elapsed = asyncio.run(main())
    finally:
        SRV.terminate()
        try:
            SRV.wait(10)
        except subprocess.TimeoutExpired:
            SRV.kill()
        if not ARGS.keep:
            for _ in range(5):
                shutil.rmtree(TMP, ignore_errors=True)
                if not TMP.exists():
                    break
                time.sleep(1)
    bugs, groups = report(elapsed)
    by = {}
    for g in groups:
        if not g["allowed"]:
            by[g["kind"] + "/" + g["sev"]] = by.get(g["kind"] + "/" + g["sev"], 0) + 1
    print(f"{len(SHOTS)} captures in {elapsed:.0f} s; findings: {by or 'none'}")
    for g in bugs[:40]:
        print(f"  BUG {g['kind']}: {g['track']} · {g['screen']} · {g['sel']} «{g['text'][:50]}» — {g['info'][:120]}")
    print(f"report: {OUT / 'report.html'}")
    sys.exit(1 if bugs else 0)
