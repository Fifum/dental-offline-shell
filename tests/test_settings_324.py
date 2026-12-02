"""3.24: the owner's reports, the settings that are quick to find, a red message that leads to its setting.

* A clinic's owner got the month report of the demo's numbers («712 приёмов», no cleaner in the salaries) from a computer someone
  was showing the demo on: a computer in the demo sends nothing — no day, week or month report, no note of the bot, not when the
  shift is closed — and says why.
* The same owner read «Отправка отчёта не настроена» in his program while reports came to him: `daily.delivery()` says whether the
  reports really go (the clinic's settings and the replicated marks of the sent reports, with the computer they went from), so the
  warning shows only when nothing goes and «отправляет компьютер «X», последний — …» when another computer sends them.
* Every sent report keeps and says the computer it went from (day_reports.sender, period_reports.sender; replica.CATCHUP 3.24).
* «Настройки»: «Обзор» first (settings_overview), the sections named by what is inside, every block with an id and synonyms, the
  search finds words not letters inside words; a red message that speaks of a setting gets a button to that very block."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import config  # noqa: E402
import daily  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import replica  # noqa: E402
import requests  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


def refuses(name, fn, text=""):
    try:
        fn()
        FAIL.append(f"{name}: expected a refusal")
    except ValueError as e:
        check(name, not text or text in str(e), e)


TOKEN = "123456:ABCdef"
CALLS = []


class FakeResp:
    def __init__(self, code, j):
        self.status_code, self._j = code, j

    def json(self):
        return self._j


def fake_post(url, data=None, files=None, timeout=None):
    method = url.rsplit("/", 1)[1]
    CALLS.append((method, dict(data or {})))
    if method == "getMe":
        return FakeResp(200, {"ok": True, "result": {"username": "clinic_reports_bot"}})
    return FakeResp(200, {"ok": True, "result": {"chat": {"id": (data or {}).get("chat_id")}}})


requests.post = fake_post
d = dbm.DB(); demo.ensure_demo(d, force=True)
from main import Api  # noqa: E402


class W:
    def status(self): return {"running": False, "last_ok": "2026-12-02 16:40:00"}
    def trigger(self): pass


a = Api(d, W())
D, P = a._daily, a._prep
T = date.today().isoformat()
HOST = daily.computer()

# ------------------------------------------------------------------ the marks keep the computer, replicated and caught up
for tbl in ("day_reports", "period_reports"):
    check(f"{tbl}.sender exists", "sender" in {r[1] for r in d.conn.execute(f"PRAGMA table_info({tbl})")})
    check(f"{tbl}.sender is caught up on the computers of 3.23", "sender" in replica.CATCHUP_COLS.get(tbl, []))
check("replica.CATCHUP 3.24", tuple(int(x) for x in replica.CATCHUP.split(".")) >= (3, 24), replica.CATCHUP)

# ------------------------------------------------------------------ nothing set up: the warning
config.save_settings({"demo": False})
dv = daily.delivery()
check("not set up, nothing sent: warn", dv["state"] == "off" and dv["warn"] and "не настроен" in dv["text"], dv)

# another computer of the clinic sent the reports (an older version kept its own settings): no warning, who and when
yday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d 21:00:05")
with d.tx() as c:
    c.execute("INSERT INTO day_reports(day, status, sent_at, sent_to, by, channels, updated_at, sender) VALUES(?,?,?,?,?,?,?,?)",
              (yday[:10], "sent", yday, "{}", "Программа", '{"tg": "sent"}', yday, "RECEPTION-PC"))
dv = daily.delivery()
check("sent by another computer lately: no warning, its name and the time", dv["state"] == "elsewhere" and not dv["warn"]
      and "«RECEPTION-PC»" in dv["text"] and yday[11:16] in dv["text"] and dv["last"]["sender"] == "RECEPTION-PC", dv)
old = (datetime.now() - timedelta(days=20)).strftime("%Y-%m-%d 21:00:05")
with d.tx() as c:
    c.execute("UPDATE day_reports SET sent_at=?, updated_at=? WHERE day=?", (old, old, yday[:10]))
dv = daily.delivery()
check("sent three weeks ago only: the warning again", dv["state"] == "off" and dv["warn"], dv)
with d.tx() as c:
    c.execute("DELETE FROM day_reports")
a2 = a.day_report()
check("the day report window gets the state", a2.get("delivery", {}).get("state") == "off", a2.get("delivery"))
refuses("«Отправить владельцу» with nothing set up: plain words and the place", lambda: a.day_report_send(T, True), "«Отчёты владельцу»")

# ------------------------------------------------------------------ set up: «уходит», who sends, the first one at the set time
daily.save_settings({"tg_token": TOKEN, "tg_on": True, "tg_bot": "clinic_reports_bot", "tg_chats": [{"id": 501, "name": "Владелец"}]})
dv = daily.delivery()
check("set up, nothing sent yet: no warning, the first at the set time", dv["state"] == "ok" and not dv["warn"] and "в Telegram" in dv["text"]
      and "первый уйдёт в 21:00" in dv["text"] and "этот компьютер" in dv["text"], dv)

# ------------------------------------------------------------------ the demo sends nothing
config.save_settings({"demo": True})
CALLS.clear()
refuses("demo: the day report is not sent", lambda: D.send(T, {}, "Директор", force=True), "Демо-режим")
refuses("demo: the week report is not sent", lambda: P.send("week", None, "Директор", True), "Демо-режим")
refuses("demo: «Отправить владельцу» says why", lambda: a.day_report_send(T, True), "демо-данные")
check("demo: nothing due by itself", D.due(datetime.now().replace(hour=23, minute=30)) == [] and P.due(datetime(2026, 12, 1, 23, 0)) == [])
check("demo: no note of the bot", daily.tg_notify("Передача денег не подтверждена") is False)
D._last_tick = 0
D.tick(lambda day: {})
P._last_tick = 0
P.tick()
time.sleep(1.0)
check("demo: Telegram was never asked to send", not [c for c in CALLS if c[0] in ("sendMessage", "sendDocument")], CALLS)
check("demo: nothing marked as sent or failed", not d.one("SELECT 1 AS x FROM day_reports") and not d.one("SELECT 1 AS x FROM period_reports"))
dv = daily.delivery()
check("demo: the state says so, no red warning", dv["state"] == "demo" and not dv["warn"] and "Демо-режим" in dv["text"], dv)
ps = daily.public_settings()
check("demo: the settings window knows it", ps["demo"] is True and ps["delivery"]["state"] == "demo")
close0 = a._fin.shift_close
a._fin.shift_close = lambda f, who: {"closed": True}  # the shift itself is test_shifts'; here only what goes after it
out = a.cash_shift_close({})
check("demo: closing the shift sends nothing", not out.get("report_sending"), out)

# ------------------------------------------------------------------ real data: sent, with the computer it went from
config.save_settings({"demo": False})
CALLS.clear()
st = D.send(T, {}, "Директор", force=True)
check("real data: the day report goes", st["status"] == "sent" and [c for c in CALLS if c[0] == "sendMessage"], st)
check("real data: the mark keeps the computer", st.get("sender") == HOST, st.get("sender"))
txt = [c[1].get("text") or c[1].get("caption") or "" for c in CALLS if c[0] in ("sendMessage", "sendDocument")]
check("the report says which computer sent it", any(f"с компьютера «{HOST}»" in x for x in txt), txt[:1])
st = P.send("week", None, "Директор", True)
check("real data: the week report goes with its computer", st["status"] == "sent" and st.get("sender") == HOST, st)
out = a.cash_shift_close({})
check("real data: closing the shift sends the report", out.get("report_sending") is True, out)
a._fin.shift_close = close0
time.sleep(1.0)
dv = daily.delivery()
check("sent: no warning, the last one with its computer", dv["state"] == "ok" and not dv["warn"] and f"«{HOST}»" in dv["text"]
      and "последний" in dv["text"], dv)

# a failure after the last success: the warning with the reason; sent again: no warning
later = (datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
with d.tx() as c:
    c.execute("INSERT INTO day_reports(day, status, error, updated_at, channels, sender) VALUES(?,?,?,?,?,?)",
              ("2099-01-01", "error", "Telegram: нет связи с Telegram", later, '{"tg": "error"}', HOST))
dv = daily.delivery()
check("the last one failed: warn with the reason", dv["state"] == "error" and dv["warn"] and "нет связи с Telegram" in dv["text"], dv)
with d.tx() as c:
    c.execute("UPDATE day_reports SET status='sent', sent_at=?, error=NULL WHERE day='2099-01-01'", (later,))
check("sent again: no warning", not daily.delivery()["warn"])
with d.tx() as c:
    c.execute("DELETE FROM day_reports WHERE day='2099-01-01'")

# a follower computer: the main one sends
import dp_main  # noqa: E402
role0 = dp_main.role
dp_main.role = lambda db: "follower"
info0 = dp_main.info
dp_main.info = lambda db: {"name": "MAIN-PC"}
dv = daily.delivery()
check("on a follower: the main computer sends", "компьютер «MAIN-PC»" in dv["text"] and not dv["here"], dv)
dp_main.role, dp_main.info = role0, info0

# ------------------------------------------------------------------ «Настройки → Обзор»
ov = a.settings_overview()["items"]
keys = {x["key"]: x for x in ov}
check("the overview: the main things", {"dp", "reports", "backup", "fiscal", "update", "tablet"} <= set(keys), list(keys))
check("every card has a state and a line", all(x["state"] in ("ok", "warn", "off", "info") and x["text"] and x["panel"] for x in ov), ov)
check("the report's card: works", keys["reports"]["state"] == "ok", keys["reports"])
daily.save_settings({"tg_on": False})
check("switched off here right after a report: the warning, not «another computer sends»", daily.delivery()["state"] == "off")
check("the report's card: not set up is red", {x["key"]: x for x in a.settings_overview()["items"]}["reports"]["state"] == "warn")
config.save_settings({"demo": True})
ov = {x["key"]: x for x in a.settings_overview()["items"]}
check("demo: the Dentist Plus card says it", ov["dp"]["state"] == "warn" and "Демо" in ov["dp"]["text"], ov["dp"])
config.save_settings({"demo": False})
import auth  # noqa: E402
check("the overview needs the right «Настройки»", auth.METHOD_PERMS.get("settings_overview") == "settings")

# ------------------------------------------------------------------ the page: sections, blocks, synonyms
html = (ROOT / "app/ui/index.html").read_text(encoding="utf-8")
nav = (ROOT / "app/ui/settings-nav.js").read_text(encoding="utf-8")
secs = re.findall(r'\["(\w+)", "([^"]+)", "([^"]+)"\]', nav.split("const SET_ICON")[0])
sec_keys = [k for k, _, _ in secs]
check("«Обзор» first, the owner's reports a section of their own", sec_keys[:1] == ["overview"] and "reports" in sec_keys and "net" in sec_keys, sec_keys)
set_html = html[html.index('id="view-settings"'):html.index("<!-- visit drawer -->")]
panels = re.findall(r'<(?:div|details) ([^>]*class="panel[^"]*"[^>]*)>', set_html)
check("there are blocks", len(panels) >= 20, len(panels))
ids, titles = set(), {}
for attrs in panels:
    pid = re.search(r'id="(\w+)"', attrs)
    sec = re.search(r'data-sec="(\w+)"', attrs)
    keys_ = re.search(r'data-keys="([^"]+)"', attrs)
    check("a block has an id, a known section and synonyms", pid and sec and sec.group(1) in sec_keys and keys_ and len(keys_.group(1)) > 8, attrs[:90])
    if pid:
        ids.add(pid.group(1))
for pid in ids:
    m = re.search(rf'id="{pid}"[^>]*>\s*<(?:h3|summary)>([^<]+)<', set_html)
    if m:
        titles[m.group(1).strip()] = pid
check("every section has a block", all(f'data-sec="{k}"' in set_html for k in sec_keys), sec_keys)
for go in re.findall(r'\[/[^\n]*?/i, "(\w+)", "', nav) + re.findall(r'\["(\w+Panel)", "', nav):
    check(f"the block {go} named in settings-nav.js exists", go in ids)
for x in a.settings_overview()["items"]:
    check(f"the overview's card leads to a block: {x['panel']}", x["panel"] in ids)
check("the search: words, not letters inside words", "startsWith(w)" in nav and "setLayout" in nav)
check("the toast is read out", 'id="toast" role="status" aria-live="polite"' in html)
css = (ROOT / "app/ui/styles-settings.css").read_text(encoding="utf-8")
check("3.24.1: the block lights up inside its edge (an outline outside was cut by the scrolling box)",
      ".settings>.panel::before" in css and "isolation:isolate" in css and "outline-offset:2px;animation" not in css)

# every «Настройки → «X»» in the program names a section or a block that exists
names = {t for _, t, _ in secs} | set(titles)
for f in list((ROOT / "app").glob("*.py")) + list((ROOT / "app/ui").glob("*.js")):
    for m in re.finditer(r"Настройк\w*\s*→\s*«([^»]+)»", f.read_text(encoding="utf-8")):
        if f.name in ("demo_sandbox.py", "phone_cert_page.py"):
            continue
        check(f"{f.name}: «{m.group(1)}» is a section or a block of «Настройки»", m.group(1) in names, sorted(names)[:5])

# ------------------------------------------------------------------ a red message → its block (run in node, as the page does)
node = shutil.which("node")
if node:
    head = nav[nav.index("const SET_LINKS"):nav.index("let setSec")]
    fn = nav[nav.index("function settingsLinkFor"):nav.index("/** A button to a block")]
    words = nav[nav.index("const setNorm"):nav.index("function setPanels")]
    cases = {
        "Отправка отчёта не настроена: Настройки → «Отчёты владельцу» → «Отчёт за день»": "dayRepPanel",
        "Отчёт не отправлен: Telegram: Telegram не принял токен бота — скопируйте его из @BotFather заново.": "dayRepPanel",
        "Планшет не подключён — Настройки → «Планшет для пациентов»": "tabletPanel",
        "Загрузите QR-код СБП: Настройки → «Бонусы, сертификаты и СБП»": "loyalPanel",
        "Модель распознавания речи не скачана. Настройки → «Голос и ИИ» → «Скачать модель».": "aiPanel",
        "Перевод делает ИИ — включите его: Настройки → «Голос и ИИ»": "aiPanel",
        "Сначала впишите логин и пароль API Dentist Plus (Настройки → «Подключение к Dentist Plus»)": "dpConnPanel",
        "Этот раздел выключен в настройках переноса": "dpSetPanel",
        "Укажите документ-основание: в настройках оборудования включён запрет списания без документа": None,
        "Откройте настройки в программе на компьютере-сервере": None,
        "Пациент не найден": None,
        "Нет связи с сервером": None,
    }
    js = (head + fn + words + "const out = {};\n" + f"for (const t of {json.dumps(list(cases), ensure_ascii=False)}) "
          "{ const l = settingsLinkFor(t); out[t] = l ? l.go : null; }\n"
          "out.__words = [setWords('54-ФЗ Ёлка'), setLayout(',jn')];\nconsole.log(JSON.stringify(out));")
    tmp = Path(tempfile.mkdtemp()) / "links.js"
    tmp.write_text(js, encoding="utf-8")
    r = subprocess.run([node, str(tmp)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    try:
        got = json.loads(r.stdout)
    except ValueError:
        got = {}
        FAIL.append(f"node: {r.stderr[:300]}")
    for t, want in cases.items():
        check(f"«{t[:50]}» → {want}", got.get(t) == want, got.get(t))
    check("the words of a query", got.get("__words") == [["54", "фз", "елка"], "бот"], got.get("__words"))
else:
    print("node not found: the links of the red messages are not checked here")

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print(" -", f)
sys.exit(1 if FAIL else 0)
