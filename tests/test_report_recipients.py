"""3.21.3: the recipients of the reports are the clinic's (a clinic asked why the reports reached only the person who set the
bot up: the bot and its one recipient lived in settings.json of one computer). The settings move once from settings.json to
the replicated `report_settings`; the token and the password are sealed with the clinic key (another clinic cannot read them);
a recipient joins by a link t.me/<bot>?start=<code> (only that code, only once, a day); a retry goes only to the recipients
who did not get the report (day and period); one computer of the clinic sends by itself; saving the window does not drop a
person who joined meanwhile; closing the shift sends the report with Telegram alone."""
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import config  # noqa: E402
import daily  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import demo_sandbox  # noqa: E402
import dp_main  # noqa: E402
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
TG = {"calls": [], "updates": [], "fail": set()}


class FakeResp:
    def __init__(self, code, j):
        self.status_code, self._j = code, j

    def json(self):
        return self._j


def fake_post(url, data=None, files=None, timeout=None):
    token, method = url.split("/bot", 1)[1].split("/", 1)
    TG["calls"].append((method, dict(data or {}), bool(files)))
    if token != TOKEN:
        return FakeResp(401, {"ok": False, "description": "Unauthorized"})
    if method in ("sendMessage", "sendDocument") and int((data or {}).get("chat_id") or 0) in TG["fail"]:
        return FakeResp(403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})
    if method == "getMe":
        return FakeResp(200, {"ok": True, "result": {"username": "clinic_reports_bot", "first_name": "Отчёты"}})
    if method == "getUpdates":
        return FakeResp(200, {"ok": True, "result": list(TG["updates"])})
    if method == "sendMessage":
        return FakeResp(200, {"ok": True, "result": {"chat": {"id": data["chat_id"], "first_name": "X"}}})
    return FakeResp(200, {"ok": True, "result": {}})


requests.post = fake_post


def sent_to(method="sendMessage"):
    return [int(c[1]["chat_id"]) for c in TG["calls"] if c[0] == method]


def start(chat_id, text, first="Ольга", username=""):
    return {"message": {"chat": {"id": chat_id, "type": "private", "first_name": first, **({"username": username} if username else {})},
                        "text": text}}


# ------------------------------------------------------------------ the settings of one computer move to the clinic's table
config.save_settings({"day_report": {**daily.DEFAULTS, "tg_on": True, "tg_token_enc": config.protect(TOKEN), "tg_bot": "clinic_reports_bot",
                                     "tg_chats": [{"id": 501, "name": "Разработчик (@dev)"}], "time": "20:30"}})
d = dbm.DB(); demo.ensure_demo(d, force=True)
from main import Api  # noqa: E402


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


a = Api(d, W())
D = a._daily
T = date.today().isoformat()
rows = {r["k"]: r["v"] for r in d.q("SELECT k, v FROM report_settings")}
s = daily.settings()
check("moved: the conf, the token, the recipient", set(rows) >= {"conf", "tg_token", "chat:501"} and s["time"] == "20:30" and s["tg_on"], rows.keys())
check("moved: the token still reads, never in plain text", daily.secret(s, "tg_token_enc") == TOKEN and TOKEN not in json.dumps(rows, ensure_ascii=False))
check("moved: the recipient keeps its name", [(c["id"], c["name"], c["how"]) for c in s["tg_chats"]] == [(501, "Разработчик (@dev)", "moved")], s["tg_chats"])
check("moved once (settings.json remembers it)", config.load_settings().get("day_report_moved") is True)
with d.tx() as c:
    c.execute("DELETE FROM report_settings WHERE k='conf'")
daily._move_local(d)
check("not moved again over the clinic's settings", not d.one("SELECT 1 AS x FROM report_settings WHERE k='conf'"))
daily.save_settings({"time": "20:30"})

# ------------------------------------------------------------------ the clinic key: every computer of the clinic reads the token
check("replicated, caught up on the computers of 3.21.2, kept in the demo", "report_settings" in replica.BY_NAME
      and tuple(int(x) for x in replica.CATCHUP.split(".")) >= (3, 21, 3)
      and "report_settings" in demo_sandbox.KEEP)
KEY, OTHER = b"k" * 32, b"o" * 32
daily._ckey = lambda: KEY  # this computer joins a clinic network
daily._move_local(d)
v = d.one("SELECT v FROM report_settings WHERE k='tg_token'")["v"]
check("a token of this computer's DPAPI is sealed with the clinic key", json.loads(v).startswith("ck:") and daily.secret(daily.settings(), "tg_token_enc") == TOKEN)
daily._ckey = lambda: OTHER
check("another clinic's key cannot read it", daily.secret(daily.settings(), "tg_token_enc") == "" and daily.public_settings()["token_here"] is False)
refuses("in plain words when the token is unreadable here", lambda: a.day_report_tg_chats(), "вставьте его заново")
daily._ckey = lambda: KEY
ps = daily.save_settings({"enabled": True, "to": "boss@mail.ru", "login": "clinic@yandex.ru", "password": "app-pass"})
v = d.one("SELECT v FROM report_settings WHERE k='mail_pass'")["v"]
check("the mailbox's password is sealed with the clinic key too", json.loads(v).startswith("ck:") and daily.secret(daily.settings(), "pass_enc") == "app-pass"
      and ps["has_pass"] and ps["pass_here"])
daily.save_settings({"enabled": False})

# ------------------------------------------------------------------ a recipient joins by a link of the clinic
daily.save_settings({"tg_on": False})
inv = a.day_report_tg_invite()
code = inv["code"]
check("the link and its QR", inv["link"] == f"https://t.me/clinic_reports_bot?start={code}" and len(code) == 12
      and inv["qr"].startswith("data:image/png") and daily.invites_open() and daily.public_settings()["invites"] == 1, inv)
TG["updates"] = [start(900, "/start", "Чужой"), start(901, "/start WRONGCODE1", "Угадыватель"), start(902, f"привет {code}", "Хитрый"),
                 start(777, f"/start {code}", "Ольга", "olga")]
TG["calls"].clear()
w = a.day_report_tg_wait(code)
s = daily.settings()
check("only the chat with the code joins", [x["id"] for x in w["added"]] == [777] and [c["id"] for c in s["tg_chats"]] == [501, 777]
      and w["added"][0]["name"] == "Ольга (@olga)" and w["added"][0]["how"] == "link", w)
check("the link is used up", not w["waiting"] and not daily.invites_open())
check("Telegram goes on with the new recipient", s["tg_on"])
m = [c for c in TG["calls"] if c[0] == "sendMessage"]
check("the person reads that the reports will come", len(m) == 1 and int(m[0][1]["chat_id"]) == 777 and "Готово" in m[0][1]["text"], m)
TG["updates"].append(start(778, f"/start {code}", "Опоздавший"))
check("a used link adds nobody else", a.day_report_tg_wait(code)["added"] == [] and 778 not in [c["id"] for c in daily.settings()["tg_chats"]])
with d.tx() as c:
    daily._put(c, "invite:OLDOLDOLDOLD", {"code": "OLDOLDOLDOLD", "at": "2020-01-01 00:00:00", "until": "2020-01-02 00:00:00", "by": ""})
TG["calls"].clear()
check("an expired link goes without asking Telegram", daily.tg_poll() == [] and not d.one("SELECT 1 AS x FROM report_settings WHERE k LIKE 'invite:%'")
      and not any(c[0] == "getUpdates" for c in TG["calls"]))
code2 = a.day_report_tg_invite()["code"]
TG["updates"] = [start(778, f"/start {code2}", "Администратор", "admin")]
D._last_tick = 0
D.tick(lambda day: {})
for _ in range(60):
    if d.one("SELECT 1 AS x FROM report_settings WHERE k='chat:778'"):
        break
    time.sleep(0.1)
check("with the window closed the program adds the person by itself", d.one("SELECT 1 AS x FROM report_settings WHERE k='chat:778'"))
refuses("a link needs a bot", lambda: (daily.save_settings({"tg_token": "999:OTHER", "tg_on": False}), a.day_report_tg_invite()), "токен бота")
check("another bot forgets the recipients and its links", daily.settings()["tg_chats"] == [])
daily.save_settings({"tg_token": TOKEN, "tg_on": True, "tg_bot": "clinic_reports_bot",
                     "tg_chats": [{"id": 501, "name": "Разработчик"}, {"id": 777, "name": "Ольга (@olga)"}, {"id": 778, "name": "Администратор"}]})

# ------------------------------------------------------------------ saving the window keeps a person who joined meanwhile
ps = daily.save_settings({"tg_on": True, "tg_chats": [{"id": 501, "name": "Разработчик"}, {"id": 777, "name": "Ольга"}],
                          "tg_known": [501, 777]}, "Директор")
check("a recipient the window did not know stays", [c["id"] for c in ps["tg_chats"]] == [501, 777, 778], ps["tg_chats"])
ps = daily.save_settings({"tg_on": True, "tg_chats": [{"id": 501, "name": "Разработчик"}, {"id": 777, "name": "Ольга"}],
                          "tg_known": [501, 777, 778]})
check("an unticked recipient goes", [c["id"] for c in ps["tg_chats"]] == [501, 777])
refuses("ten recipients at most", lambda: daily.save_settings({"tg_chats": [{"id": i, "name": str(i)} for i in range(1, 12)]}), "не больше 10")
ps = daily.save_settings({"tg_chats": [{"id": 501, "name": "Разработчик"}, {"id": 777, "name": "Ольга"}, {"id": 779, "name": "Бухгалтер"}]}, "Директор")
c779 = next(c for c in ps["tg_chats"] if c["id"] == 779)
check("a recipient found in the window: who and when", c779["by"] == "Директор" and c779["how"] == "found" and c779["at"][:10] == T, c779)
daily.save_settings({"tg_chats": [{"id": 501, "name": "Разработчик"}, {"id": 777, "name": "Ольга"}]})

# ------------------------------------------------------------------ every recipient gets a report once
config.save_settings({"demo": False})  # 3.24: a computer in the demo sends no report; these stand for a clinic's real ones
TG["fail"] = {777}
TG["calls"].clear()
refuses("one recipient failed: the report waits for them", lambda: a.day_report_send(T, True), "Ольга")
st = D.report_state(T)
ch = json.loads(st["channels"])
check("who got it is kept", ch["tg"] == "error" and ch["tg_ok"] == [501] and st["status"] == "error" and "Разработчик" in st["where"], st)
check("the others were tried after the failure", set(sent_to()) == {501, 777})
TG["fail"] = set()
TG["calls"].clear()
st = D.send(T, {}, "Программа")
check("the retry goes only to the one who did not get it", set(sent_to()) == {777} and set(sent_to("sendDocument")) == {777}
      and st["status"] == "sent" and "Ольга" in st["where"] and "Разработчик" in st["where"], (sent_to(), st))
TG["calls"].clear()
D.send(T, {}, "Директор", force=True)
check("«Отправить ещё раз» goes to everyone", sorted(sent_to()) == [501, 777])
TG["fail"] = {777}
TG["calls"].clear()
refuses("the week report: one recipient failed", lambda: a.period_report_send("week", None, True), "Ольга")
TG["fail"] = set()
TG["calls"].clear()
st = a.period_report_send("week", None, False)
check("the week report's retry goes only to them", set(sent_to()) == {777} and st["status"] == "sent", (sent_to(), st))

# ------------------------------------------------------------------ one computer of the clinic sends by itself
role, info = dp_main.role, dp_main.info
dp_main.role = lambda db: "follower"
dp_main.info = lambda db: {"node": "x", "name": "Администратор"}
ps = daily.public_settings()
check("a follower does not send; Settings name the computer that does", not daily.sends_here(d) and not ps["sends_here"] and ps["sender"] == "Администратор")
daily.save_settings({"time": "00:00"})
with d.tx() as c:
    c.execute("DELETE FROM day_reports WHERE day=?", (T,))
TG["calls"].clear()
D._last_tick = 0
D.tick(lambda day: {})
time.sleep(0.5)
check("a follower's tick sends nothing", not sent_to() and not D.report_state(T))
a._prep._last_tick = 0
a._prep.tick()
time.sleep(0.3)
check("nor the week report", not sent_to())
dp_main.role = lambda db: "main"
D._last_tick = 0
D.tick(lambda day: {})
for _ in range(60):
    if (D.report_state(T) or {}).get("status") == "sent":
        break
    time.sleep(0.1)
check("the main computer sends", (D.report_state(T) or {}).get("status") == "sent" and set(sent_to()) == {501, 777})
dp_main.role, dp_main.info = role, info
daily.save_settings({"time": "21:00"})

# ------------------------------------------------------------------ closing the shift sends with Telegram alone
with d.tx() as c:
    c.execute("DELETE FROM day_reports WHERE day=?", (T,))
daily.save_settings({"enabled": False, "tg_on": True, "on_close": True})
if not a.cash_shift()["shift"]:
    a.cash_shift_open({"open_cash": 0})
TG["calls"].clear()
out = a.cash_shift_close({"counted_cash": a.cash_shift()["shift"]["expected_cash"]})
for _ in range(60):
    if (D.report_state(T) or {}).get("status") == "sent":
        break
    time.sleep(0.1)
check("closing the shift sends the report to Telegram", out.get("report_sending") and (D.report_state(T) or {}).get("status") == "sent"
      and set(sent_to()) == {501, 777})

# ------------------------------------------------------------------ the API
import auth  # noqa: E402
new = ["day_report_tg_invite", "day_report_tg_wait"]
check("the new methods have a right and a journal line", all(auth.METHOD_PERMS.get(m) == "settings" for m in new) and all(hasattr(a, m) for m in new)
      and "day_report_tg_invite" in auth.AUDITED)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print(" -", f)
sys.exit(1 if FAIL else 0)
