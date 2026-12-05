"""3.32.2 the phone remembers its person (phone/app.js viewPair, joinScan, keepStorage; the routes /p/pair_info, /p/pair {keep},
/p/login, /p/pin and phone() of cloud/stock/functions/stock/index.ts; app/phone_lan.py for the clinic's Wi-Fi).

Before: the personal QR always asked to make up a new PIN and repeat it, even on a phone already theirs; a session ended
after 12 hours; the app on an iPhone's home screen (data apart from Safari, where the camera opens a link) could not be bound
by the personal QR at all. Now:
- on one's own phone the session lasts 30 days since the last use (the cloud and the computer move it on); a phone of the
  clinic code keeps 12 hours; a dismissal and a revoked phone still close it at once;
- the personal QR of someone who has a PIN asks only for it (a wrong one counts towards the pause of 5), on a phone of theirs
  signed in it just opens, on a phone of theirs signed out the same device stays; «Не помню ПИН» makes a new one, and a new
  PIN reaches every phone of theirs; the PIN of a revoked phone (a reset by the director) is never taken again;
- «Сканировать QR-код» on the connect screen reads the QR in the app itself; the storage asks to be kept.

The fake cloud below follows the routes of index.ts. With DD_STOCK_CLOUD_LIVE=1 the same way is walked against the real cloud
(Supabase) with a demo clinic made and dropped."""
import asyncio
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ.pop("DD_STOCK_CLOUD_DEMO", None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth as authm  # noqa: E402
import config  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import phone_lan  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:500]}")


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


sha = lambda s: hashlib.sha256(s.encode()).hexdigest()  # noqa: E731
TS = (ROOT / "cloud/stock/functions/stock/index.ts").read_text(encoding="utf-8")
JS = (ROOT / "phone/app.js").read_text(encoding="utf-8")

# ------------------------------------------------------------------------------------------------ the clinic's Wi-Fi --
d = dbm.DB(); demo.ensure_demo(d, force=True)
api = Api(d, W())
AU = authm.Auth(d)  # the users table
with d.tx() as c:
    for login, name, role in (("manager", "Пётр Менеджер", "stock_manager"), ("nurse", "Ольга Медсестра", "nurse")):
        c.execute("INSERT INTO users(login, name, position, role, pass_hash, status, created_at, approved_at) VALUES(?,?,?,?,?,?,?,?)",
                  (login, name, "", role, authm.hash_password("secret1"), "active", "2026-11-28 10:00:00", "2026-11-28 10:00:00"))
    c.execute("UPDATE users SET phone_pin_hash=?, phone_pin_at=? WHERE login='nurse'", (authm.hash_password("135792"), "2026-11-28 10:00:00"))
TOK = {"man": "tok-manager-phone-000001", "free": "tok-unbound-phone-000003"}
phone_lan.store_devices(d, [
    {"id": "dev-man", "name": "iPhone", "login": "manager", "pin_hash": authm.hash_password("482915"), "token_hash": sha(TOK["man"]), "revoked": False},
    {"id": "dev-free", "name": "Android", "login": "", "pin_hash": "", "token_hash": sha(TOK["free"]), "revoked": False},
])
lan = phone_lan.PhoneLan(api, d, AU)


def L(name, body=None, dev="", sess=""):
    h = {}
    if dev:
        h["X-DD-Device"] = dev
    if sess:
        h["X-DD-Session"] = sess
    try:
        return 200, lan.handle(name, body or {}, h)
    except phone_lan.PhoneError as e:
        return e.code, {"error": str(e)}


def exp_of(tok):
    return d.one("SELECT expires_at FROM phone_local_sessions WHERE token_hash=?", (sha(tok),))["expires_at"]


DAY = 86400
check("Wi-Fi: 30 days on one's own phone, 12 hours on a phone of the clinic's QR", phone_lan.OWN_DAYS == 30 and phone_lan.SESSION_H == 12)
code, r = L("login", {"pin": "482915"}, dev=TOK["man"])
man = r.get("session", "")
check("Wi-Fi: one's own phone signs in for 30 days", code == 200 and r.get("hours") == 720
      and abs(exp_of(man) - (time.time() + 30 * DAY)) < 60, (code, r))
with d.tx() as c:  # 29 days later, still signed in
    c.execute("UPDATE phone_local_sessions SET expires_at=? WHERE token_hash=?", (time.time() + DAY, sha(man)))
code, r = L("me", {}, sess=man)
check("Wi-Fi: each use moves the session on to 30 days from now", code == 200 and exp_of(man) > time.time() + 29.9 * DAY, (code, exp_of(man)))
code, r = L("login", {"login": "manager", "password": "secret1"}, dev=TOK["man"])
check("Wi-Fi: the password on one's own phone — the same 30 days", code == 200 and r.get("hours") == 720, (code, r))
code, r = L("login", {"login": "nurse", "pin": "135792"}, dev=TOK["free"])
nur = r.get("session", "")
check("Wi-Fi: a phone of the clinic's QR — 12 hours", code == 200 and r.get("hours") == 12
      and abs(exp_of(nur) - (time.time() + 12 * 3600)) < 60, (code, r))
before = exp_of(nur)
L("me", {}, sess=nur)
check("Wi-Fi: …and not moved on", exp_of(nur) == before, (before, exp_of(nur)))
with d.tx() as c:
    c.execute("UPDATE phone_local_sessions SET expires_at=? WHERE token_hash=?", (time.time() - 1, sha(man)))
check("Wi-Fi: a session run out asks the PIN", L("me", {}, sess=man)[0] == 401)
code, r = L("login", {"pin": "482915"}, dev=TOK["man"])
man = r.get("session", "")
with d.tx() as c:
    c.execute("UPDATE users SET status='blocked' WHERE login='manager'")
check("Wi-Fi: a dismissal closes even a 30-day session at once", L("me", {}, sess=man)[0] == 401)
with d.tx() as c:
    c.execute("UPDATE users SET status='active' WHERE login='manager'")
code, r = L("login", {"pin": "482915"}, dev=TOK["man"])
man = r.get("session", "")
phone_lan.store_devices(d, [{"id": "dev-man", "name": "iPhone", "login": "manager", "pin_hash": "", "token_hash": "", "revoked": True},
                            {"id": "dev-free", "name": "Android", "login": "", "pin_hash": "", "token_hash": sha(TOK["free"]), "revoked": False}])
check("Wi-Fi: a phone revoked in the cloud is closed at once", L("me", {}, sess=man)[0] == 401)
for i in range(5):
    L("login", {"login": "nurse", "pin": "000001"}, dev=TOK["free"])
check("Wi-Fi: 5 wrong PINs still pause", L("login", {"login": "nurse", "pin": "135792"}, dev=TOK["free"])[0] == 429)


# ------------------------------------------------------------------------------------------------ the cloud (fake) --
class E(Exception):
    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.code = code


class Fake:
    """dd.devices, dd.sessions, dd.pairs and dd.staff of one clinic, following index.ts (3.32.2). `clock` — hours added."""
    OWN_H, SHARED_H = 30 * 24, 12

    def __init__(self):
        self.devices, self.sessions, self.pairs, self.clock = {}, {}, {}, 0.0
        self.staff = {"belova": {"login": "belova", "name": "Белова Ирина Андреевна", "role_title": "Менеджер склада", "active": True,
                                 "perms": ["stock_view", "stock_ops", "stock_edit", "stock_approve", "equipment"], "fails": 0, "locked": 0,
                                 "pin": None}}

    def now(self): return time.time() + self.clock * 3600

    def qr(self, login="belova"):
        raw = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(20))
        self.pairs[raw] = {"login": login, "used": False, "exp": self.now() + 15 * 60}
        return raw

    def me(self, u):
        return {"login": u["login"], "name": u["name"], "role_title": u["role_title"], "perms": u["perms"], "clinic": "Клиника",
                "can": {"stock": True, "equipment": True, "equipment_edit": True, "money": False, "receive": True, "use": True,
                        "direct": True, "approve": True, "request": True, "handle_requests": True, "transfer": True, "barcode": True,
                        "photo": True, "photo_mat": True, "newmat": False, "control": False, "control_all": False}}

    def person_pin(self, login):  # personPin: the newest phone still connected
        ds = [x for x in self.devices.values() if x["login"] == login and x["pin"] and not x["revoked"]]
        return max(ds, key=lambda x: x["bound"]) if ds else None

    def new_session(self, login, dev):
        tok = "ses-" + secrets.token_hex(8)
        own = dev["login"] == login and bool(dev["pin"])
        h = self.OWN_H if own else self.SHARED_H
        self.sessions[tok] = {"login": login, "dev": dev["id"], "exp": self.now() + h * 3600}
        return tok, h

    def fail(self, u, dev=None):
        for x in [u] + ([dev] if dev else []):
            x["fails"] += 1
            if x["fails"] >= 5:
                x["fails"], x["locked"] = 0, self.now() + 15 * 60

    def handle(self, path, f, h):
        dtok, stok = h.get("x-dd-device", ""), h.get("x-dd-session", "")
        dev = next((x for x in self.devices.values() if x["token"] == dtok and not x["revoked"]), None) if dtok else None
        if path in ("/p/pair_info", "/p/pair"):
            p = self.pairs.get(f.get("token"))
            if not p:
                raise E("QR-код не подходит.", 403)
            if p["used"]:
                raise E("Этот QR-код уже использован.", 410)
            u = self.staff[p["login"]]
            if not u["active"]:
                raise E("Ваша учётная запись отключена. Обратитесь к директору.", 403)
            mine = dev if dev and dev["login"] == u["login"] and dev["pin"] else None
            if path == "/p/pair_info":
                return {"clinic": "Клиника", "demo": False, "name": u["name"], "role_title": u["role_title"], "minutes": 15,
                        "has_pin": bool(mine or self.person_pin(u["login"])), "mine": bool(mine)}
            pin = str(f.get("pin") or "")
            if f.get("keep"):
                if max(u["locked"], (mine or {}).get("locked", 0)) > self.now():
                    raise E("Слишком много неудачных попыток входа. Подождите 15 мин.", 429)
                cur = mine or self.person_pin(u["login"])
                if not cur:
                    raise E("У вас ещё нет ПИН-кода — придумайте его", 409)
                if pin != cur["pin"]:
                    self.fail(u, mine)
                    raise E("Неверный ПИН-код", 403)
                value = cur["pin"]
            else:
                if not re.fullmatch(r"\d{6}", pin):
                    raise E("ПИН-код — 6 цифр")
                value = pin
            p["used"] = True
            if f.get("keep"):
                u["fails"] = 0
            if mine:
                x, tok = mine, ""
            else:
                x = {"id": secrets.token_hex(8), "token": secrets.token_hex(16), "login": u["login"], "pin": value, "revoked": False,
                     "bound": self.now(), "fails": 0, "locked": 0}
                self.devices[x["id"]] = x
                tok = x["token"]
            if not f.get("keep"):
                for y in self.devices.values():
                    if y["login"] == u["login"] and not y["revoked"] and y["pin"]:
                        y["pin"] = value
            ses, hours = self.new_session(u["login"], x)
            return {"device": x["id"], "token": tok, "same": bool(mine), "clinic": "Клиника", "demo": False, "login": u["login"],
                    "session": ses, "hours": hours, "user": self.me(u)}
        if path == "/p/login":
            if not dev:
                raise E("Телефон отключён от клиники. Подключите его заново: на компьютере «Подключить мой телефон».", 401)
            u = self.staff[dev["login"]]
            if max(u["locked"], dev["locked"]) > self.now():
                raise E("Слишком много неудачных попыток входа. Подождите 15 мин.", 429)
            if str(f.get("pin") or "") != dev["pin"]:
                self.fail(u, dev)
                raise E("Неверный ПИН-код", 403)
            ses, hours = self.new_session(u["login"], dev)
            return {"session": ses, "hours": hours, "user": self.me(u)}
        if path == "/p/staff":
            if not dev:
                raise E("Телефон отключён от клиники.", 401)
            return {"clinic": "Клиника", "staff": [], "bound": dev["login"]}
        if path == "/p/leave":
            if dev:
                dev["revoked"] = True
            return {"ok": True}
        if path == "/p/logout":
            self.sessions.pop(stok, None)
            return {"ok": True}
        s = self.sessions.get(stok)
        x = self.devices.get((s or {}).get("dev"))
        u = self.staff.get((s or {}).get("login"))
        if not s or s["exp"] < self.now() or not u or not u["active"] or x["revoked"]:
            raise E("Войдите заново", 401)
        if x["login"] == s["login"] and x["pin"]:  # phone(): on one's own phone the session goes on
            s["exp"] = max(s["exp"], self.now() + self.OWN_H * 3600)
        if path == "/p/pin":
            if str(f.get("old") or "") != x["pin"]:
                raise E("Текущий ПИН-код указан неверно", 403)
            for y in self.devices.values():
                if y["login"] == x["login"] and not y["revoked"] and y["pin"]:
                    y["pin"] = str(f["pin"])
            return {"ok": True}
        if path == "/p/me":
            return {"user": self.me(u)}
        if path == "/p/pull":
            return {"rows": [], "next": 1, "more": False, "user": self.me(u)}
        return {"ok": True}

    def reset(self, login):  # dd.set_staff: a PIN reset by the director revokes the person's phones, ends the sessions
        for x in self.devices.values():
            if x["login"] == login:
                x["revoked"] = True
        self.sessions = {k: s for k, s in self.sessions.items() if s["login"] != login}


def ph(F, path, f=None, device="", session=""):
    try:
        return 200, F.handle(path, f or {}, {"x-dd-device": device, "x-dd-session": session})
    except E as e:
        return e.code, {"error": str(e)}


# the rules of the routes, on the fake
F = Fake()
code, r = ph(F, "/p/pair_info", {"token": F.qr()})
check("cloud: the first QR — no PIN yet, make one up", code == 200 and not r["has_pin"] and not r["mine"], r)
t = F.qr()
code, r = ph(F, "/p/pair", {"token": t, "pin": "582914", "keep": True})
check("cloud: «keep» with no PIN yet — 409, the token not spent", code == 409 and not F.pairs[t]["used"], (code, r))
code, p1 = ph(F, "/p/pair", {"token": t, "pin": "582914"})
dev1 = p1["token"]
check("cloud: the phone bound — a session of 30 days", code == 200 and p1["hours"] == 720, p1)
code, r = ph(F, "/p/pair_info", {"token": F.qr()}, device=dev1)
check("cloud: the QR on a phone of theirs — has_pin and mine", r["has_pin"] and r["mine"], r)
code, r = ph(F, "/p/pair_info", {"token": F.qr()})
check("cloud: on another phone — has_pin, not mine", r["has_pin"] and not r["mine"], r)
t = F.qr()
code, r = ph(F, "/p/pair", {"token": t, "pin": "111222", "keep": True}, device=dev1)
check("cloud: a wrong PIN at the QR — 403, the token stays for another try", code == 403 and "Неверный ПИН" in r["error"]
      and not F.pairs[t]["used"], (code, r))
n = len(F.devices)
code, r = ph(F, "/p/pair", {"token": t, "pin": "582914", "keep": True}, device=dev1)
check("cloud: their PIN on their phone — the same device, a new session", code == 200 and r["same"] and r["token"] == ""
      and len(F.devices) == n and r["device"] == p1["device"], r)
code, p2 = ph(F, "/p/pair", {"token": F.qr(), "pin": "582914", "keep": True})
dev2 = p2.get("token", "")
check("cloud: their PIN on a new phone — bound with the same PIN", code == 200 and not p2["same"] and dev2
      and ph(F, "/p/login", {"pin": "582914"}, device=dev2)[0] == 200, p2)
for i in range(5):
    t = F.qr()
    ph(F, "/p/pair", {"token": t, "pin": "000001", "keep": True})
check("cloud: 5 wrong PINs at the QR — the pause of the person", ph(F, "/p/pair", {"token": F.qr(), "pin": "582914", "keep": True})[0] == 429
      and ph(F, "/p/login", {"pin": "582914"}, device=dev1)[0] == 429)
F.staff["belova"]["locked"] = 0
code, r = ph(F, "/p/pair", {"token": F.qr(), "pin": "640917"}, device=dev2)
check("cloud: «Не помню ПИН» — a new one reaches every phone of theirs", code == 200
      and ph(F, "/p/login", {"pin": "640917"}, device=dev1)[0] == 200 and ph(F, "/p/login", {"pin": "582914"}, device=dev1)[0] == 403, r)
code, s1 = ph(F, "/p/login", {"pin": "640917"}, device=dev1)
ph(F, "/p/pin", {"old": "640917", "pin": "730158"}, session=s1["session"])
check("cloud: a PIN changed on one phone opens the others", ph(F, "/p/login", {"pin": "730158"}, device=dev2)[0] == 200)
code, s1 = ph(F, "/p/login", {"pin": "730158"}, device=dev1)
F.clock += 29 * 24
check("cloud: 29 days later still signed in", ph(F, "/p/me", session=s1["session"])[0] == 200)
F.clock += 29 * 24
check("cloud: …and 29 days after that use too (the session moves on)", ph(F, "/p/me", session=s1["session"])[0] == 200)
F.clock += 31 * 24
check("cloud: 31 days without opening — the PIN", ph(F, "/p/me", session=s1["session"])[0] == 401)
code, s1 = ph(F, "/p/login", {"pin": "730158"}, device=dev1)
F.staff["belova"]["active"] = False
check("cloud: a dismissal closes a 30-day session at once, and the QR", ph(F, "/p/me", session=s1["session"])[0] == 401
      and ph(F, "/p/pair_info", {"token": F.qr()})[0] == 403)
F.staff["belova"]["active"] = True
F.reset("belova")
code, r = ph(F, "/p/pair_info", {"token": F.qr()}, device=dev1)
check("cloud: after a reset by the director the old PIN is not taken again — make up a new one", not r["has_pin"] and not r["mine"], r)

# the source of the cloud follows the same rules
fn = lambda name: re.search(r"async function " + name + r"\(.*?\n}\n", TS, re.S).group(0)  # noqa: E731
check("index.ts: 30 days on one's own phone, 12 hours on the clinic code", re.search(r"const OWN_DAYS = 30;", TS) and re.search(r"const SESSION_H = 12;", TS))
ph_fn = fn("phone")
check("index.ts phone(): the session moves on only on one's own phone, after the dismissal and the rights are checked",
      "(bound ? sql`update dd.sessions set last_seen = now(), expires_at = greatest(expires_at, now() + ${OWN_DAYS" in ph_fn
      and ph_fn.index("!r.staff.active") < ph_fn.index("greatest(expires_at"), ph_fn[-600:])
check("index.ts login(): 30 days only on one's own phone", "hours = own ? OWN_DAYS * 24 : SESSION_H" in fn("login"))
pp = fn("personPin")
check("index.ts personPin(): a revoked phone's PIN is never taken", "and not revoked" in pp and "pin_hash is not null" in pp, pp)
check("index.ts myPhone(): only a phone of that person, not revoked", all(x in fn("myPhone") for x in ("not revoked", "login = ${p.login}", "tenant_id = ${p.tenant_id}")))
pf = fn("pairPhone")
check("index.ts pairPhone(): keep — the pause first, the person's PIN, 5 wrong ones, 409 without a PIN, the token spent after",
      all(x in pf for x in ("LOCKED(", "personPin(p.tenant_id, p.login)", "PIN_FAILS", ", 409)", "checkPin(pin, cur.pin_hash)", "same: !!mine"))
      and pf.index("checkPin(pin, cur.pin_hash)") < pf.index("set used_at = now()"), pf[:400])
check("index.ts pairPhone(): a new PIN reaches the other phones of theirs; 30 days", "if (!f.keep) await sql`update dd.devices set pin_hash = ${hash}" in pf
      and 'OWN_DAYS + " days"' in pf)
check("index.ts pairInfo(): has_pin and mine", "has_pin: !!(mine || await personPin(" in fn("pairInfo") and "mine: !!mine" in fn("pairInfo"))
check("index.ts newPin(): every phone of the person still connected", "login = ${d.login}" in fn("newPin") and "not revoked" in fn("newPin"))
check("index.ts: no hash in an answer", not re.search(r"pin_hash:\s*(cur|mine|d|st)\.", TS) and "has_pin:" in TS)

# ------------------------------------------------------------------------------------------------ the phone app --
check("app.js: the QR with a PIN asks only for it, «Не помню ПИН» makes a new one",
      'known = !!info.has_pin' in JS and "Введите свой ПИН-код — тот, которым вы уже входите в склад." in JS
      and "Не помню ПИН — придумать новый" in JS and "keep }" in JS)
check("app.js: the device goes with pair_info and pair (not on the clinic's Wi-Fi)", JS.count('S.device && !LOCAL ? "device" : undefined') == 2)
check("app.js: a phone of theirs signed in just opens", "info.mine && S.session" in JS and "Это ваш телефон — вход сохранён" in JS)
check("app.js: the same device stays («same»), no /p/leave for it", "if (r.same)" in JS
      and JS.index("if (r.same)") < JS.index('if (S.device) await call("/p/leave", {}, "device").catch(() => {});  // the phone\'s previous'))
check("app.js: the storage is asked to be kept", "function keepStorage()" in JS and "st.persist()" in JS and JS.count("keepStorage();") >= 4)
check("app.js: «Сканировать QR-код» on the connect screen, the personal QR read in the app", 'id="jscan"' in JS
      and '$("#jscan").onclick = joinScan' in JS and "function joinCode(" in JS and "code.length === 20" in JS)
check("app.js: the app's scanner when signed in takes a personal QR too", "&& joinCode(code)) return;" in JS)
check("app.js: the profile says how long the phone remembers", "хотя бы раз в 30 дней" in JS)
CSS = (ROOT / "phone/styles.css").read_text(encoding="utf-8")
check("app.js: the scanner's two buttons one under the other on a 320 px phone (the sheet and #/scan)",
      JS.count('<div class="acts cam-acts"><label class="btn ghost">Сфотографировать') == 2
      and "@media (max-width:359px){.cam-acts{grid-template-columns:1fr}}" in CSS)
check("app.js: «Не помню ПИН» shows the new mode from its top", "draw(false); window.scrollTo(0, 0); };" in JS)
VQA = (ROOT / "tools/visual_qa.py").read_text(encoding="utf-8")
check("visual QA: the app as the internet gives it — connect, its scanner, the QR with a PIN, «Не помню ПИН»",
      "async def phone_cloud_track(browser)" in VQA and "phone_cloud_track(browser)," in VQA
      and all(f'look("phone/{n}")' in VQA for n in ("cloud-connect", "cloud-scan", "cloud-pair-known", "cloud-pair-forgot")))
SW = (ROOT / "phone/sw.js").read_text(encoding="utf-8")
check("sw.js: the phones take the new files", int(re.search(r'const V = "dd-stock-(\d+)";', SW).group(1)) >= 16)
check("sw.js: a new version clears only its old caches, never the data of the app", "localStorage" not in SW and "indexedDB" not in SW
      and "caches.delete(k)" in SW)
UI = (ROOT / "app/ui/stock-phone.js").read_text(encoding="utf-8")
check("the computer: «Введите свой ПИН-код. Нет ПИН-кода — придумайте», the home screen's scanner, 30 days",
      "Введите <b>свой ПИН-код</b>. Нет ПИН-кода — придумайте его" in UI and "«Сканировать QR-код»" in UI and "30 дней" in UI
      and "и повторите его" not in UI)
GUIDE = (ROOT / "docs/Руководство Dental Desk.md").read_text(encoding="utf-8")
check("the guide: the same", "Не помню ПИН — придумать новый" in GUIDE and "хотя бы раз в 30 дней" in GUIDE and "Сканировать QR-код" in GUIDE)


# the phone app in a browser against the fake cloud
def png():
    import io
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 40), (255, 255, 255)).save(b, "PNG")
    return {"name": "qr.png", "mimeType": "image/png", "buffer": b.getvalue()}


PNG = png()


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


async def browser():
    from playwright.async_api import async_playwright
    B = Fake()
    port = free_port()
    srv = subprocess.Popen([sys.executable, str(ROOT / "phone/dev_server.py")], env={**os.environ, "PORT": str(port)},
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://localhost:{port}"
    api_url = (ROOT / "phone/config.js").read_text(encoding="utf-8").split('DD_API = "', 1)[1].split('"', 1)[0]

    async def route(r):
        q = r.request
        if q.method == "OPTIONS":
            return await r.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"})
        path = q.url.split("/functions/v1/stock", 1)[1]
        try:
            code, body = 200, B.handle(path, json.loads(q.post_data or "{}"), {k.lower(): v for k, v in q.headers.items()})
        except E as e:
            code, body = e.code, {"error": str(e)}
        await r.fulfill(status=code, body=json.dumps(body, ensure_ascii=False), content_type="application/json",
                        headers={"Access-Control-Allow-Origin": "*"})

    # a stand-in for the scanner (no camera in a test browser): it «reads» window.__qr; the calls of storage.persist are counted
    init = """window.BarcodeDetector = class { static async getSupportedFormats() { return ["qr_code"]; }
      async detect() { return window.__qr ? [{ rawValue: window.__qr }] : []; } };
      window.__persist = 0;
      if (navigator.storage) { navigator.storage.persisted = async () => false; navigator.storage.persist = async () => { window.__persist++; return true; }; }"""
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(channel="msedge")

            async def ctx():
                c = await b.new_context(viewport={"width": 390, "height": 844},
                                        user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Version/17.5 Mobile Safari/604.1")
                await c.add_init_script(init)
                await c.route(api_url + "/**", route)
                return c

            async def text(pg):
                await pg.wait_for_timeout(700)
                return await pg.evaluate("document.querySelector('#app').innerText")

            async def inside(pg):  # the workplace, not a screen of signing in, and a session kept
                await pg.wait_for_timeout(700)
                return await pg.evaluate("!document.querySelector('.gate') && !!localStorage.getItem('dd.session')")

            async def pin(pg, digits):
                for k in digits:
                    await pg.click(f'.pad button[data-k="{k}"]')
                await pg.wait_for_timeout(350)

            c1 = await ctx()
            pg = await c1.new_page()
            await pg.goto(f"{base}/j#{B.qr()}")
            t = await text(pg)
            check("browser: the first QR — make up a PIN", "Придумайте ПИН-код" in t and "Не помню ПИН" not in t, t[:200])
            await pin(pg, "582914")
            check("browser: …repeat it", "Повторите ПИН-код" in await text(pg))
            await pin(pg, "582914")
            check("browser: signed in; the storage asked to be kept", await inside(pg) and await pg.evaluate("window.__persist") >= 1)
            n = len(B.devices)
            await pg.goto(f"{base}/j#{B.qr()}")
            check("browser: the QR again on her phone signed in — straight in, no PIN at all", await inside(pg) and len(B.devices) == n
                  and "вход сохранён" in await pg.evaluate("(document.querySelector('.toast') || {}).textContent || ''"))
            B.clock += 13
            await pg.goto(f"{base}/")
            check("browser: the next morning — straight in", await inside(pg))
            B.clock += 31 * 24
            await pg.goto(f"{base}/")
            t = await text(pg)
            check("browser: 31 days without opening — her own PIN (not a new one)", "Введите свой ПИН-код из 6 цифр" in t
                  and "Придумайте" not in t, t[:300])
            await pg.goto(f"{base}/j#{B.qr()}")
            t = await text(pg)
            check("browser: the QR when the session is over — only her PIN", "Введите свой ПИН-код — тот, которым вы уже входите" in t
                  and "Не помню ПИН — придумать новый" in t and "Повторите" not in t, t[:300])
            await pin(pg, "111222")
            t = await text(pg)
            check("browser: a wrong PIN says so and stays", "Неверный ПИН-код" in t and "Введите свой ПИН-код — тот" in t, t[:300])
            await pin(pg, "582914")
            check("browser: her PIN — in, the same device", await inside(pg) and len(B.devices) == n
                  and await pg.evaluate("JSON.parse(localStorage.getItem('dd.device')).token") in [x["token"] for x in B.devices.values()])

            # the app on the home screen: data of its own; «Сканировать QR-код», the code read by the app itself
            c2 = await ctx()
            hp = await c2.new_page()
            await hp.goto(f"{base}/")
            t = await text(hp)
            check("browser: the app on the home screen — «Подключите свой телефон» with «Сканировать QR-код»",
                  "Подключите свой телефон" in t and "Сканировать QR-код" in t and "экрана «Домой»" in t, t[:300])
            await hp.click("#jscan")
            await hp.wait_for_timeout(400)
            check("browser: the scanner sheet", await hp.query_selector(".sheet .cam") is not None)
            await hp.evaluate("window.__qr = 'https://dental-desk-stock.vercel.app/e/00017'")
            await hp.set_input_files(".sheet input[type=file]", PNG)
            await hp.wait_for_timeout(500)
            toast = await hp.evaluate("(document.querySelector('.toast') || {}).textContent || ''")
            check("browser: a sticker is not a connection — says so, the sheet stays", "этикетка" in toast
                  and await hp.query_selector(".sheet") is not None, toast)
            await hp.evaluate(f"window.__qr = 'https://stock.example/j#{B.qr()}'")
            await hp.set_input_files(".sheet input[type=file]", PNG)
            t = await text(hp)
            check("browser: her QR read in the app (another address of the app too) — only her PIN", "Введите свой ПИН-код — тот" in t
                  and await hp.query_selector(".sheet") is None, t[:300])
            await pin(hp, "582914")
            check("browser: …in", await inside(hp) and len(B.devices) == n + 1)

            # forgot: a new PIN on a third phone reaches the first
            c3 = await ctx()
            tp = await c3.new_page()
            await tp.goto(f"{base}/j#{B.qr()}")
            await text(tp)
            await tp.click("#forgot")
            check("browser: «Не помню ПИН» — make up a new one", "Придумайте ПИН-код" in await text(tp))
            await pin(tp, "640917"); await pin(tp, "640917")
            await pg.evaluate("localStorage.removeItem('dd.session')")
            await pg.goto(f"{base}/")
            await text(pg)
            await pin(pg, "640917")
            check("browser: the first phone opens by the new PIN", await inside(pg))
            # signed in, the app's own scanner takes a personal QR as well (another person's phone, a new PIN)
            await pg.goto(f"{base}/#/scan")
            await text(pg)
            await pg.evaluate(f"window.__qr = 'https://stock.example/j#{B.qr()}'")
            await pg.set_input_files("input[type=file]", PNG)
            t = await text(pg)
            check("browser: the personal QR in the signed-in scanner — her phone, straight back in", await inside(pg) and "Код не найден" not in t
                  and "#/scan" not in pg.url, (pg.url, t[:200]))
            await b.close()
    finally:
        srv.terminate()


asyncio.run(browser())


# ------------------------------------------------------------------------------------------------ the real cloud --
def live():
    import requests
    import stock_cloud
    sys.path.insert(0, str(ROOT / "tests"))

    class Mem:
        def __init__(self): self.d = {}
        def load(self):
            return {"url": "", "token": "", "device": "", "tenant": "", "name": "", "last_tenant": "", "demo": False, "off": False,
                    "demo_key": "", "own_key": "", **self.d}
        def save(self, x): self.d.update(x)

    url = (os.environ.get("DD_STOCK_CLOUD_URL") or stock_cloud.DEFAULT_URL).rstrip("/")
    config.save_settings({"demo": True})
    Ld = dbm.DB(Path(tempfile.mkdtemp()) / "live.db")
    demo.ensure_demo(Ld, force=True)
    lapi = Api(Ld, W())
    authm.Auth(Ld)
    with Ld.tx() as c:
        c.execute("INSERT INTO users(login, name, role, status, created_at, pass_hash) VALUES(?,?,?,'active','2026-12-05',?)",
                  ("live-irina", "Ирина Тест", "stock_manager", authm.hash_password("pass-live")))
    sc = stock_cloud.StockCloud(Ld, store=Mem(), node="nlive", transport=stock_cloud.Http, clinic_key=secrets.token_bytes(32))
    lapi._stock_cloud = sc
    r = sc.connect(create=True)
    check("live: a demo clinic", r["ok"] and r["created"] and r["demo"], r)

    def post(path, body, **h):
        q = requests.post(url + path, json=body, headers={k.replace("_", "-"): v for k, v in h.items()}, timeout=30)
        try:
            return q.status_code, q.json()
        except ValueError:
            return q.status_code, {}

    tok = lambda: sc.pair("live-irina")["url"].rsplit("#", 1)[1]  # noqa: E731
    try:
        code, info = post("/p/pair_info", {"token": tok()})
        check("live: the first QR — no PIN yet", code == 200 and info.get("has_pin") is False and info.get("mine") is False, info)
        code, r = post("/p/pair", {"token": tok(), "pin": "582914", "keep": True})
        check("live: keep with no PIN — 409", code == 409, (code, r))
        code, p1 = post("/p/pair", {"token": tok(), "pin": "582914", "name": "test-1"})
        dev1 = p1.get("token", "")
        check("live: bound, 30 days", code == 200 and p1.get("hours") == 720 and dev1, p1)
        code, info = post("/p/pair_info", {"token": tok()}, X_DD_Device=dev1)
        check("live: the QR on her phone — has_pin, mine", code == 200 and info.get("has_pin") and info.get("mine"), info)
        t = tok()
        code, r = post("/p/pair", {"token": t, "pin": "111222", "keep": True}, X_DD_Device=dev1)
        check("live: a wrong PIN at the QR — 403", code == 403 and "Неверный ПИН" in r.get("error", ""), (code, r))
        code, r = post("/p/pair", {"token": t, "pin": "582914", "keep": True}, X_DD_Device=dev1)
        check("live: …the same token, her PIN — the same device", code == 200 and r.get("same") is True and r.get("device") == p1.get("device")
              and not r.get("token"), r)
        code, me = post("/p/me", {}, X_DD_Session=r.get("session", ""))
        check("live: its session works", code == 200 and me["user"]["login"] == "live-irina", me)
        code, info = post("/p/pair_info", {"token": tok()})
        check("live: on a new phone — has_pin, not mine", code == 200 and info.get("has_pin") and not info.get("mine"), info)
        code, p2 = post("/p/pair", {"token": tok(), "pin": "582914", "keep": True, "name": "test-2"})
        dev2 = p2.get("token", "")
        code2, lg = post("/p/login", {"pin": "582914"}, X_DD_Device=dev2)
        check("live: a new phone with her PIN, 30 days", code == 200 and not p2.get("same") and code2 == 200 and lg.get("hours") == 720, (p2, lg))
        code, r = post("/p/pair", {"token": tok(), "pin": "640917", "name": "test-3"})
        c1, _ = post("/p/login", {"pin": "640917"}, X_DD_Device=dev1)
        c2, _ = post("/p/login", {"pin": "582914"}, X_DD_Device=dev2)
        check("live: «Не помню ПИН» — the new one opens her other phones, the old one no more", code == 200 and c1 == 200 and c2 == 403, (code, c1, c2))
        code, s2 = post("/p/login", {"pin": "640917"}, X_DD_Device=dev2)
        code, _ = post("/p/pin", {"old": "640917", "pin": "730158"}, X_DD_Session=s2.get("session", ""))
        c1, _ = post("/p/login", {"pin": "730158"}, X_DD_Device=dev1)
        check("live: a PIN changed on one phone opens the others", code == 200 and c1 == 200, (code, c1))
        authm.Auth(Ld).staff_phone_pin_reset({"id": 0, "login": "dir", "name": "Директор", "role": "director"},
                                            Ld.one("SELECT id FROM users WHERE login='live-irina'")["id"])
        sc.sync(True)
        code, info = post("/p/pair_info", {"token": tok()}, X_DD_Device=dev1)
        check("live: after the director's reset — no PIN to take, make up a new one", code == 200 and info.get("has_pin") is False
              and post("/p/login", {"pin": "730158"}, X_DD_Device=dev1)[0] == 401, info)
        code, p4 = post("/p/pair", {"token": tok(), "pin": "582014", "name": "test-4"})
        s4 = p4.get("session", "")
        with Ld.tx() as c:
            c.execute("UPDATE users SET status='blocked' WHERE login='live-irina'")
        sc.sync(True)
        check("live: a dismissal closes her 30-day session at once", post("/p/me", {}, X_DD_Session=s4)[0] == 401)
    finally:
        sc.leave()
        config.save_settings({"demo": False})


if os.environ.get("DD_STOCK_CLOUD_LIVE") == "1":
    live()

print(f"phone remember 3.32.2: {OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
