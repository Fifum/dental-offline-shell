"""3.25: the phone signs in every employee with their account of the program and every right of their position.

- The laptop (stock_cloud._staff_list / _send_staff): everyone active goes to the cloud with every right of the position
  (auth.PERM_KEYS through Auth.effective_perms, positions the director changed included), «active», the hashes of the phone
  PIN and of the password; the others as not active, with no hashes; the list is `v` 3. A role changed, a dismissal, a
  password changed go at the next sync; the server wakes the worker for a password and for the rights of a position.
- The cloud (cloud/stock/functions/stock/index.ts with dd.set_staff of schema.sql), followed line by line by the fake below
  and walked for real with DD_STOCK_CLOUD_LIVE=1 (a demo clinic made and dropped): a doctor and a nurse sign in by the PIN and
  by the login and password; me().perms are the computer's; ppull still gives the rows of the stock only to the rights of
  the stock (a position without them gets none of the stock — 3.27: only its own marks and tasks — and «скоро появится»); a dismissed employee cannot sign in and
  their bound phone is disconnected; wrong passwords lock like wrong PINs (per phone and per person, shared counters); an
  older laptop's list (v 2) no longer changes a person a 3.25 laptop sent; no hash is in any answer to a phone.
- The clinic's Wi-Fi (phone_lan.py, for real): the same rules against this computer's own staff.
- Static checks of index.ts, schema.sql and the phone app."""
import copy
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
os.environ.pop("DD_STOCK_CLOUD_DEMO", None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import config  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import phone_lan  # noqa: E402
import replica  # noqa: E402
import server  # noqa: E402
import stock_cloud  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:500]}")


class W:
    def __init__(self): self.n = 0
    def status(self): return {"running": False}
    def trigger(self): self.n += 1


E = stock_cloud.StockCloudError
sha = lambda s: hashlib.sha256(s.encode()).hexdigest()  # noqa: E731
A32 = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
STOCK = {"stock_view", "stock_ops", "stock_edit", "stock_approve"}
STOCK_T = {"materials", "suppliers", "stock_locations", "stock_docs", "stock_moves", "stock_lots", "stock_settings",
           "stock_requests", "stock_approvals", "material_docs"}
EQUIP_T = {"equipment", "equipment_events", "equipment_docs", "stock_locations", "stock_settings"}
HASH = re.compile(r"pbkdf2\$\d+\$[0-9a-f]+\$[0-9a-f]+")
SEEN = []   # every answer a phone got: no hash in any


def no_hash(where, obj):
    s = json.dumps(obj, ensure_ascii=False)
    SEEN.append(where)
    check(f"no hash in the answer: {where}", not HASH.search(s) and "pass_hash" not in s and "pin_hash" not in s, s[:300])


def me(u):
    """me() of index.ts and phone_lan.me: every right in `perms`, `can` keyed on the rights of the stock."""
    p = set(u["perms"])
    return {"login": u["login"], "name": u["name"], "role_title": u["role_title"], "perms": sorted(p),
            "can": {"stock": bool(p & STOCK), "equipment": bool(p & {"equipment", "stock_view"}), "money": "accounting" in p,
                    "use": bool(p & {"stock_edit", "stock_ops"}), "approve": "stock_approve" in p}}


# ------------------------------------------------------------------------------------------------ the fake cloud --
class Fake:
    """The laptop routes and the phone routes of index.ts with dd.set_staff of schema.sql (3.25), in memory."""

    def __init__(self):
        self.tenants, self.devices, self.keys, self.bodies = {}, {}, {}, []
        self.pairs, self.sessions, self.phones = {}, {}, {}

    def handle(self, path, f, token="", device="", session=""):
        self.bodies.append((path, copy.deepcopy(f)))
        if path.startswith("/p/"):
            return self.phone(path, f, device, session)
        if path == "/v1/register":
            hs = [sha("DDK" + k) for k in f.get("keys") or []]
            t = next((self.keys[h] for h in hs if h in self.keys), None)
            if not t:
                if not f.get("create"):
                    return {"tenant": None}
                t = f"t{len(self.tenants) + 1}"
                self.tenants[t] = {"name": f.get("clinic") or "", "demo": False, "staff": {}, "rows": {}, "seq": 0}
            for h in hs:
                self.keys[h] = t
            tok = "tok-" + secrets.token_hex(4)
            self.devices[tok] = {"id": "d" + tok[4:], "t": t, "revoked": False}
            return {"device": "d" + tok[4:], "token": tok, "tenant": t, "name": self.tenants[t]["name"], "demo": False,
                    "phone_code": "ABCD-EFGH", "api": 1, "created": True}
        d = self.devices.get(token)
        if not d or d["revoked"]:
            raise E("Этот компьютер отключён от облака склада", 401)
        t, x = d["t"], self.tenants[d["t"]]
        if path == "/v1/status":
            return {"tenant": t, "name": x["name"], "seq": x["seq"], "phone_code": "ABCD-EFGH", "device": d["id"],
                    "devices": [{"id": "d1", "kind": "laptop"}], "demo": False, "photos": 0}
        if path == "/v1/push":
            for c in f["changes"]:
                x["seq"] += 1
                x["rows"][(c["t"], c["k"])] = {"row": c["row"], "seq": x["seq"]}
            return {"accepted": [[c["t"], c["k"]] for c in f["changes"]], "rejected": [], "seq": x["seq"], "skipped": []}
        if path == "/v1/pull":
            return {"rows": [], "seq": x["seq"], "more": False}
        if path in ("/v1/photos", "/v1/phones"):
            return {"photos": [], "waiting": 0, "phones": []}
        if path == "/v1/staff":
            v = max(0, min(int(f.get("v") or 0), 9))
            lst = []
            for u in (f.get("staff") or [])[:500]:
                lst.append({"login": str(u.get("login") or "").strip().lower()[:60], "name": u.get("name") or "",
                            "role_title": u.get("role_title") or "",
                            "perms": [p for p in dict.fromkeys(map(str, u.get("perms") or []))
                                      if (re.fullmatch(r"[a-z][a-z0-9_]{1,39}", p) if v >= 3 else p in stock_cloud.PHONE_PERMS)],
                            "pin_hash": u.get("pin_hash") if HASH.fullmatch(str(u.get("pin_hash") or "")) else None,
                            "pin_at": u.get("pin_at") or None,
                            "active": u.get("active") is True if v >= 3 else None,
                            "pass_hash": u.get("pass_hash") if v >= 3 and u.get("active") is True
                            and HASH.fullmatch(str(u.get("pass_hash") or "")) else None})
            return {"ok": True, "staff": self.set_staff(t, [u for u in lst if u["login"]], v >= 2, v)}
        if path == "/v1/pair":
            u = x["staff"].get(str(f.get("login") or "").lower())
            if not u or not u["active"]:
                raise E("Учётная запись сотрудника не активна — телефон не подключить", 403)
            raw = "".join(secrets.choice(A32) for _ in range(20))
            self.pairs[sha("DDP" + raw)] = {"t": t, "login": u["login"], "used": False}
            return {"token": raw, "minutes": 15, "name": u["name"]}
        raise E("Не найдено", 404)

    def bound(self, t, login):
        return [p for p in self.phones.values() if p["t"] == t and p["login"] == login and not p["revoked"]]

    # dd.set_staff (3.25) line by line
    def set_staff(self, t, lst, full, v):
        st, n, v3 = self.tenants[t]["staff"], 0, v >= 3
        for u in lst:
            lg, cur = u["login"], st.get(u["login"])
            had = cur is not None
            if had and not v3 and cur["src"] >= 3:
                continue
            closed = not u["active"] if v3 else not u["perms"]
            if closed and not full and self.bound(t, lg):
                continue
            pw = u["pass_hash"] if v3 and not closed else None
            reset = u["pin_hash"] is None and bool(u["pin_at"]) and u["pin_at"] > ((cur or {}).get("reset_at") or "")
            if had and cur["pin_hash"] != u["pin_hash"]:
                for k in [k for k, s in self.sessions.items() if s["t"] == t and s["login"] == lg and s["via"] == "pin"
                          and not (self.phones[s["dev"]]["login"] == lg and not self.phones[s["dev"]]["revoked"])]:
                    del self.sessions[k]
            if had and v3 and cur["pass_hash"] != pw:
                for k in [k for k, s in self.sessions.items() if s["t"] == t and s["login"] == lg and s["via"] == "password"]:
                    del self.sessions[k]
            if (closed and (not had or cur["active"])) or (reset and had):
                for k in [k for k, s in self.sessions.items() if s["t"] == t and s["login"] == lg]:
                    del self.sessions[k]
                for p in self.bound(t, lg):
                    p["revoked"] = True
            changed = had and (cur["pin_hash"] != u["pin_hash"] or cur["pass_hash"] != pw)
            st[lg] = {"login": lg, "name": u["name"], "role_title": u["role_title"], "perms": list(u["perms"]), "active": not closed,
                      "pin_hash": u["pin_hash"], "pin_at": u["pin_at"], "pass_hash": pw, "src": max((cur or {}).get("src") or 0, v or 2),
                      "reset_at": u["pin_at"] if reset else (cur or {}).get("reset_at"),
                      "fails": 0 if (not had or changed) else cur["fails"], "locked": 0 if (not had or changed) else cur["locked"]}
            n += 1
        for k in [k for k, s in self.sessions.items() if s["t"] == t]:
            s, u = self.sessions[k], st.get(self.sessions[k]["login"])
            p = self.phones[s["dev"]]
            way = (u and u["pass_hash"]) if s["via"] == "password" else (u and (u["pin_hash"] or (p["login"] == s["login"] and not p["revoked"])))
            if not u or not u["active"] or not way:
                del self.sessions[k]
        return n

    # the phone routes of index.ts
    def fail(self, d, u):
        for x in [d] + ([u] if u else []):
            x["fails"] += 1
            if x["fails"] >= 5:
                x["fails"], x["locked"] = 0, time.time() + 15 * 60

    def session_of(self, session):
        s = self.sessions.get(session)
        if not s:
            raise E("Войдите заново", 401)
        u, p = self.tenants[s["t"]]["staff"].get(s["login"]), self.phones[s["dev"]]
        bound = p["login"] == s["login"] and bool(p["pin"])
        way = bool(u and (u["pass_hash"] if s["via"] == "password" else (u["pin_hash"] or bound)))
        if not u or not u["active"] or not way or p["revoked"]:
            raise E("Войдите заново", 401)
        return s, u

    def phone(self, path, f, device, session):
        if path == "/p/hello":
            t = next(iter(self.tenants))
            dev = "dev-" + secrets.token_hex(4)
            self.phones[dev] = {"id": "p" + dev[4:], "t": t, "login": "", "pin": "", "revoked": False, "fails": 0, "locked": 0}
            return {"device": "p" + dev[4:], "token": dev, "clinic": self.tenants[t]["name"],
                    "staff": [{"login": u["login"], "name": u["name"], "role_title": u["role_title"]}
                              for u in self.tenants[t]["staff"].values() if u["pin_hash"] and u["active"]]}
        if path == "/p/pair":
            raw = re.sub(r"[^A-Z0-9]", "", str(f.get("token") or "").upper())
            p = self.pairs.get(sha("DDP" + raw))
            if not p or p["used"]:
                raise E("QR-код не подходит", 403)
            u = self.tenants[p["t"]]["staff"].get(p["login"])
            if not u or not u["active"]:
                raise E("Ваша учётная запись отключена. Обратитесь к директору.", 403)
            p["used"] = True
            dev, ses = "dev-" + secrets.token_hex(4), "ses-" + secrets.token_hex(4)
            self.phones[dev] = {"id": "p" + dev[4:], "t": p["t"], "login": u["login"], "pin": str(f.get("pin")), "revoked": False,
                                "fails": 0, "locked": 0}
            self.sessions[ses] = {"t": p["t"], "dev": dev, "login": u["login"], "via": "own"}
            return {"device": "p" + dev[4:], "token": dev, "session": ses, "login": u["login"], "user": me(u)}
        if path == "/p/login":
            d = self.phones.get(device)
            if not d or d["revoked"]:
                raise E("Телефон отключён от клиники.", 401)
            by_pass = f.get("password") is not None
            pw = str(f.get("password") or "")[:256]
            if by_pass and not pw:
                raise E("Введите пароль", 400)
            if d["locked"] > time.time():
                raise E("Слишком много неудачных попыток входа. Подождите 15 мин.", 429)
            own = bool(d["login"] and d["pin"])
            u = self.tenants[d["t"]]["staff"].get(d["login"] if own else str(f.get("login") or "").strip().lower())
            if u and u["locked"] > time.time():
                raise E("Слишком много неудачных попыток входа. Подождите 15 мин.", 429)
            if u and not u["active"] and not by_pass:
                raise E("Ваша учётная запись отключена. Обратитесь к директору.", 403)
            if by_pass:
                ok = bool(u and u["active"] and u["pass_hash"]) and auth.check_password(pw, u["pass_hash"])
            else:
                pin = str(f.get("pin") or "")
                ok = bool(u) and bool(re.fullmatch(r"\d{6}", pin)) and (pin == d["pin"] if own else auth.check_password(pin, u["pin_hash"] or ""))
            if not ok:
                self.fail(d, u)
                raise E("Неверный логин или пароль" if by_pass else "Неверный ПИН-код", 403)
            d["fails"] = u["fails"] = 0
            d["locked"] = u["locked"] = 0
            ses = "ses-" + secrets.token_hex(4)
            self.sessions[ses] = {"t": d["t"], "dev": device, "login": u["login"], "via": "password" if by_pass else "own" if own else "pin"}
            return {"session": ses, "hours": 12, "user": me(u)}
        s, u = self.session_of(session)
        if path == "/p/me":
            return {"user": me(u)}
        if path == "/p/pull":
            m = me(u)
            rows = []  # 3.27: no 403 without the stock — the person's own marks and tasks only (none in this model)
            for (t, k), r in sorted(self.tenants[s["t"]]["rows"].items(), key=lambda kv: kv[1]["seq"]):
                if (m["can"]["stock"] and t in STOCK_T) or (m["can"]["equipment"] and t in EQUIP_T):
                    rows.append({"t": t, "k": k, "row": r["row"], "seq": r["seq"]})
            return {"rows": rows, "next": rows[-1]["seq"] if rows else 0, "more": False, "user": m}
        if path == "/p/logout":
            self.sessions.pop(session, None)
            return {"ok": True}
        raise E("Не найдено", 404)


FAKE = Fake()


class FakeHttp:
    def __init__(self, url, token=""):
        self.token = token

    def post(self, path, body=None):
        return json.loads(json.dumps(FAKE.handle(path, json.loads(json.dumps(body or {})), self.token)))


def ph(path, f=None, device="", session=""):
    """A call of the phone: the answer (checked for hashes), or the error with its code."""
    try:
        r = json.loads(json.dumps(FAKE.handle(path, f or {}, device=device, session=session)))
        no_hash(path, r)
        return r
    except E as e:
        return {"error": str(e), "code": e.code}


class Mem:
    def __init__(self): self.d = {}
    def load(self):
        return {"url": "", "token": "", "device": "", "tenant": "", "name": "", "last_tenant": "", "demo": False, "off": False,
                "demo_key": "", "own_key": "", **self.d}
    def save(self, x): self.d.update(x)


def laptop(name, key, transport=FakeHttp, with_demo=True):
    d = dbm.DB(Path(tempfile.mkdtemp()) / f"{name}.db")
    was = config.load_settings().get("demo")
    if with_demo:
        config.save_settings({"demo": True})
        demo.ensure_demo(d, force=True)
    api = Api(d, W())
    config.save_settings({"demo": was})
    auth.Auth(d)
    replica.install(d)
    sc = stock_cloud.StockCloud(d, store=Mem(), node=f"n{name}", transport=transport, clinic_key=key)
    api._stock_cloud = sc
    return d, sc, api


PASS = {"doc": "Doc-pass-2026", "nurse": "Nurse-pass-2026", "tech": "Tech-pass-2026", "gone": "Gone-pass-2026"}


def people(d, rows):
    with d.tx() as c:
        for login, name, role in rows:
            c.execute("INSERT INTO users(login, name, role, status, created_at, pass_hash) VALUES(?,?,?,'active','2026-12-01',?)",
                      (login, name, role, auth.hash_password(PASS.get(login, "pass-" + login))))


def user(d, login):
    return d.one("SELECT * FROM users WHERE login=?", (login,))


config.save_settings({"demo": False, "clinic_name": "Тестовая клиника"})
A, ca, api = laptop("A", secrets.token_bytes(32))
a = auth.Auth(A)
director = {"id": 0, "login": "dir", "name": "Директор", "role": "director"}
# a position of the director's own without any right of the stock: the phone has no screens for it yet
tech_role = a.role_save(director, {"title": "Техник", "base": "assistant", "perms": ["schedule_view", "lab"]})["key"]
people(A, [("doc", "Мария Иванова", "doctor"), ("nurse", "Ольга Петрова", "nurse"), ("tech", "Игорь Сидоров", tech_role),
           ("gone", "Павел Уволенный", "nurse")])
with A.tx() as c:
    c.execute("UPDATE users SET status='blocked' WHERE login='gone'")
r = ca.connect(create=True)
check("A connects", r["ok"] and ca.configured(), r)

# ------------------------------------------------------------------------- the laptop's list (v 3) --
ca.sync(True)
sent = [b for p, b in FAKE.bodies if p == "/v1/staff"][-1]
by = {s["login"]: s for s in sent["staff"]}
check("v 3: the list of 3.25", sent.get("v") == 3 == stock_cloud.STAFF_V, sent.get("v"))
for lg in ("doc", "nurse", "tech"):
    u = user(A, lg)
    check(f"{lg}: active with every right of the position (as the computer has them)",
          by[lg]["active"] is True and by[lg]["perms"] == sorted(auth.Auth.effective_perms(u)), (by[lg]["perms"], auth.Auth.effective_perms(u)))
    check(f"{lg}: the password's hash goes like the PIN's", by[lg]["pass_hash"] == u["pass_hash"] and by[lg]["pass_hash"].startswith("pbkdf2$"))
check("the doctor goes too, not only those with a right of the stock", "medcard_edit" in by["doc"]["perms"] and "schedule_view" in by["doc"]["perms"])
check("a position without any right of the stock goes too", set(by["tech"]["perms"]) == {"schedule_view", "lab"} and by["tech"]["active"])
check("a blocked employee: not active, no hashes, no rights", by["gone"]["active"] is False and by["gone"]["perms"] == []
      and by["gone"]["pass_hash"] is None and by["gone"]["pin_hash"] is None and by["gone"]["name"] == "", by["gone"])
check("the director's whole list", set(by["dir"]["perms"]) == set(auth.PERM_KEYS) if "dir" in by else True)
cloud = FAKE.tenants[ca.store.load()["tenant"]]["staff"]
check("the cloud keeps them active (the closed one not)", cloud["doc"]["active"] and cloud["nurse"]["active"] and cloud["tech"]["active"]
      and not cloud["gone"]["active"] and cloud["doc"]["src"] == 3)

# ------------------------------------------------------------------------- a doctor and a nurse sign in --
qd, qn = ca.pair("doc"), ca.pair("NURSE")
check("«Подключить мой телефон» for a doctor too", qd["name"] == "Мария Иванова" and re.search(r"/j#[A-Z0-9]{20}$", qd["url"]), qd)
pd = ph("/p/pair", {"token": qd["url"].rsplit("#", 1)[1], "pin": "582014"})
pn = ph("/p/pair", {"token": qn["url"].rsplit("#", 1)[1], "pin": "730581"})
dev_d, dev_n = pd.get("token", ""), pn.get("token", "")
check("the doctor's phone is bound and signed in", pd.get("login") == "doc" and pd.get("session"), pd)
check("the nurse's phone too", pn.get("login") == "nurse" and pn.get("session"), pn)
ld = ph("/p/login", {"pin": "582014"}, device=dev_d)
ln = ph("/p/login", {"pin": "730581"}, device=dev_n)
check("the doctor signs in by her PIN", ld.get("session") and ld["user"]["login"] == "doc", ld)
check("the nurse signs in by her PIN", ln.get("session") and ln["user"]["login"] == "nurse", ln)
check("me(): the doctor's every right, the computer's", ld["user"]["perms"] == sorted(auth.Auth.effective_perms(user(A, "doc"))), ld["user"])
check("me(): the nurse's every right", ln["user"]["perms"] == sorted(auth.Auth.effective_perms(user(A, "nurse"))), ln["user"])
lpd = ph("/p/login", {"login": "nurse", "password": PASS["doc"]}, device=dev_d)
check("by the password on her own phone: as her, whatever login is sent", lpd.get("session") and lpd["user"]["login"] == "doc", lpd)
free = ph("/p/hello", {"code": "ABCD-EFGH"})["token"]
lpn = ph("/p/login", {"login": " Nurse ", "password": PASS["nurse"]}, device=free)
check("the nurse by her login and password on a phone connected by the clinic code", lpn.get("session") and lpn["user"]["login"] == "nurse", lpn)
lpt = ph("/p/login", {"login": "tech", "password": PASS["tech"]}, device=free)
check("a technician without any right of the stock signs in too", lpt.get("session") and lpt["user"]["perms"] == ["lab", "schedule_view"], lpt)
check("…the password is not the PIN: a wrong one", ph("/p/login", {"login": "tech", "password": "582014"}, device=free).get("code") == 403)
check("…an empty password is asked again (no attempt spent)", ph("/p/login", {"login": "tech", "password": ""}, device=free).get("code") == 400)

# ------------------------------------------------------------------------- the stock only to the rights of the stock --
rn = ph("/p/pull", {"since": 0}, session=ln["session"])
check("ppull: the nurse gets the stock", rn.get("rows") and {x["t"] for x in rn["rows"]} <= STOCK_T | EQUIP_T, rn.get("error"))
check("ppull: never a table of patients or users", not {x["t"] for x in rn.get("rows", [])} - set(stock_cloud.TABLES))
rt = ph("/p/pull", {"since": 0}, session=lpt["session"])
check("ppull: a position without rights of the stock — no rows of the stock (3.27: no 403)", rt.get("rows") == [], rt)
mt = ph("/p/me", {}, session=lpt["session"])
check("…its /p/me works: who they are for «скоро появится»", mt["user"]["login"] == "tech" and not mt["user"]["can"]["stock"]
      and not mt["user"]["can"]["equipment"], mt)

# ------------------------------------------------------------------------- the rights follow the computer --
a.role_save(director, {"key": "doctor", "title": "Врач", "perms": ["schedule_view", "patients_view", "medcard_view", "medcard_edit"]})
W0 = W()
ca.sync(True)
md = ph("/p/me", {}, session=ld["session"])
check("a position changed at the computer: the phone's rights are the computer's after the sync",
      md["user"]["perms"] == sorted(auth.Auth.effective_perms(user(A, "doc"))) == ["medcard_edit", "medcard_view", "patients_view", "schedule_view"], md)
check("…she stays signed in, and ppull now gives no stock", ph("/p/pull", {"since": 0}, session=ld["session"]).get("rows") == [])
a.role_reset(director, "doctor")
ca.sync(True)
check("the position back as in the program: the stock again", ph("/p/pull", {"since": 0}, session=ld["session"]).get("rows"))
with A.tx() as c:
    c.execute("UPDATE users SET perms=? WHERE login='nurse'", (json.dumps({"perms": ["stock_view", "stock_ops", "equipment"], "known": auth.PERM_KEYS}),))
ca.sync(True)
check("rights of one employee only (not as the position): the same in the phone",
      ph("/p/me", {}, session=ln["session"])["user"]["perms"] == ["equipment", "stock_ops", "stock_view"])

# ------------------------------------------------------------------------- wrong passwords lock like wrong PINs --
check("a right password clears the phone's count (the technician's wrong one before)",
      ph("/p/login", {"login": "tech", "password": PASS["tech"]}, device=free).get("session"))
for i in range(4):
    ph("/p/login", {"login": "nurse", "password": f"bad-{i}"}, device=free)
r5 = ph("/p/login", {"login": "nurse", "password": "bad-4"}, device=free)
check("the fifth wrong password", r5.get("code") == 403 and r5["error"] == "Неверный логин или пароль", r5)
check("…then even the right password waits (this phone)", ph("/p/login", {"login": "nurse", "password": PASS["nurse"]}, device=free).get("code") == 429)
check("…and her PIN on her own phone waits too: one count for the person", ph("/p/login", {"pin": "730581"}, device=dev_n).get("code") == 429)
check("…another person on another phone is not stopped", ph("/p/login", {"pin": "582014"}, device=dev_d).get("session"))
for x in [FAKE.phones[free], cloud["nurse"]]:
    x["locked"] = 0
for i in range(5):
    ph("/p/login", {"pin": "000001"}, device=dev_n)
check("five wrong PINs lock the password too", ph("/p/login", {"login": "nurse", "password": PASS["nurse"]}, device=free).get("code") == 429)
for x in [FAKE.phones[free], FAKE.phones[dev_n], cloud["nurse"]]:
    x["locked"] = 0
lpn = ph("/p/login", {"login": "nurse", "password": PASS["nurse"]}, device=free)
check("after the pause: in", lpn.get("session"))

# ------------------------------------------------------------------------- a password changed at the computer --
s_pw, s_pin = lpn["session"], ph("/p/login", {"pin": "730581"}, device=dev_n)["session"]
a.change_password(user(A, "nurse"), PASS["nurse"], "Nurse-new-2026")
ca.sync(True)
check("a new password: the sessions it opened end", ph("/p/me", {}, session=s_pw).get("code") == 401)
check("…those of her PIN stay", ph("/p/me", {}, session=s_pin).get("user"))
check("…the old password no longer opens, the new one does", ph("/p/login", {"login": "nurse", "password": PASS["nurse"]}, device=free).get("code") == 403
      and ph("/p/login", {"login": "nurse", "password": "Nurse-new-2026"}, device=free).get("session"))

# ------------------------------------------------------------------------- an older laptop does not undo 3.25 --
FAKE.handle("/v1/staff", {"staff": [{"login": "doc", "name": "", "perms": [], "pin_hash": None, "pin_at": ""},
                                    {"login": "tech", "name": "", "perms": [], "pin_hash": None, "pin_at": ""}], "v": 2},
            token=ca.store.load()["token"])
check("a laptop 3.24 sends the doctor and the technician as closed (no rights of the stock): nothing happens",
      cloud["doc"]["active"] and cloud["tech"]["active"] and ph("/p/login", {"pin": "582014"}, device=dev_d).get("session")
      and cloud["doc"]["perms"] and cloud["doc"]["pass_hash"])

# ------------------------------------------------------------------------- a dismissal --
s_doc = ph("/p/login", {"login": "doc", "password": PASS["doc"]}, device=dev_d)["session"]
with A.tx() as c:
    c.execute("UPDATE users SET status='blocked' WHERE login='doc'")
ca.sync(True)
check("a dismissed doctor: her sessions end", ph("/p/me", {}, session=s_doc).get("code") == 401)
check("…her bound phone is disconnected", ph("/p/login", {"pin": "582014"}, device=dev_d).get("code") == 401)
check("…her password opens nothing", ph("/p/login", {"login": "doc", "password": PASS["doc"]}, device=free).get("code") == 403)
check("…no hash of hers stays in the cloud", cloud["doc"]["pass_hash"] is None and not cloud["doc"]["active"])
try:
    ca.pair("doc")
    check("…and no QR for her", False)
except E:
    check("…and no QR for her", True)
check("a blocked one from the start never signs in", ph("/p/login", {"login": "gone", "password": PASS["gone"]}, device=free).get("code") == 403)

# ------------------------------------------------------------------------- the server wakes the worker --
srv = server.ClinicServer.__new__(server.ClinicServer)
W1 = W()
srv.api, srv.db, srv.auth = type("Api", (), {"_stock_cloud_worker": W1})(), A, auth.Auth(A)
with A.tx() as c:
    c.execute("UPDATE users SET role='director', perms=NULL, status='active', pass_hash=? WHERE login='tech'", (auth.hash_password("Dir-pass-1"),))
t_d = srv.call_auth("login", ["tech", "Dir-pass-1"], "", "127.0.0.1", "test", True)["token"]
srv.call_auth("change_password", ["Dir-pass-1", "Dir-pass-2"], t_d, "127.0.0.1", "test", True)
check("a password changed at the computer wakes the worker", W1.n == 1, W1.n)
srv.call_auth("staff_reset_password", [user(A, "nurse")["id"], "Reset-pass-1"], t_d, "127.0.0.1", "test", True)
check("a password reset by the director wakes it", W1.n == 2, W1.n)
k = srv.call_auth("role_save", [{"title": "Санитар", "base": "assistant", "perms": ["sterilization"]}], t_d, "127.0.0.1", "test", True)["key"]
check("the rights of a position changed wake it", W1.n == 3, W1.n)
srv.call_auth("role_reset", ["assistant"], t_d, "127.0.0.1", "test", True)
srv.call_auth("role_delete", [k], t_d, "127.0.0.1", "test", True)
check("…a position reset or deleted too", W1.n == 5, W1.n)
check("«Подключить мой телефон» for every employee", auth.METHOD_PERMS.get("stock_cloud_pair") == auth.ANY_USER)
auth.set_current_user(user(A, "tech"))
W2 = W()
api._stock_cloud_worker = W2
with A.tx() as c:
    c.execute("UPDATE users SET role=? WHERE login='tech'", (tech_role,))
rq = api.stock_cloud_pair()
auth.set_current_user(None)
check("…the Api gives the QR to one without a right of the stock", "/j#" in rq["url"] and rq["name"] == "Игорь Сидоров", rq)


# ------------------------------------------------------------------------- the clinic's Wi-Fi (phone_lan, for real) --
def lan_case():
    d = dbm.DB(Path(tempfile.mkdtemp()) / "lan.db")
    config.save_settings({"demo": True})
    demo.ensure_demo(d, force=True)
    lapi = Api(d, W())
    config.save_settings({"demo": False})
    la = auth.Auth(d)
    tech = la.role_save(director, {"title": "Техник", "base": "assistant", "perms": ["schedule_view", "lab"]})["key"]
    people(d, [("doc", "Мария Иванова", "doctor"), ("nurse", "Ольга Петрова", "nurse"), ("tech", "Игорь Сидоров", tech)])
    with d.tx() as c:
        c.execute("UPDATE users SET phone_pin_hash=? WHERE login='nurse'", (auth.hash_password("246813"),))
    tok = {"doc": "tok-doc-phone-0000000001", "free": "tok-free-phone-000000002"}
    phone_lan.store_devices(d, [
        {"id": "dev-doc", "name": "iPhone", "login": "doc", "pin_hash": auth.hash_password("582014"), "token_hash": sha(tok["doc"]), "revoked": False},
        {"id": "dev-free", "name": "Android", "login": "", "pin_hash": "", "token_hash": sha(tok["free"]), "revoked": False}])
    pl = phone_lan.PhoneLan(lapi, d, la)

    def P(name, body=None, dev="", sess=""):
        h = {"X-DD-Device": tok.get(dev, dev), "X-DD-Session": sess}
        try:
            r = json.loads(json.dumps(pl.handle(name, body or {}, h, "127.0.0.1"), default=str))
            no_hash("lan " + name, r)
            return 200, r
        except phone_lan.PhoneError as e:
            return e.code, {"error": str(e)}

    c, r = P("login", {"pin": "582014"}, dev="doc")
    check("Wi-Fi: the doctor signs in by the PIN of her phone (no right of the stock needed)", c == 200 and r["user"]["login"] == "doc", (c, r))
    check("Wi-Fi: …with every right of her position", r["user"]["perms"] == sorted(auth.Auth.effective_perms(user(d, "doc"))), r["user"])
    s_doc = r.get("session")
    c, r = P("login", {"login": "nurse", "pin": "246813"}, dev="free")
    check("Wi-Fi: the nurse by the PIN made at the computer", c == 200 and r["user"]["login"] == "nurse", (c, r))
    c, r = P("login", {"login": "NURSE", "password": PASS["nurse"]}, dev="free")
    check("Wi-Fi: the nurse by her login and password", c == 200 and r["user"]["login"] == "nurse" and r["user"]["can"]["use"], (c, r))
    s_nur = r.get("session")
    c, r = P("login", {"login": "tech", "password": PASS["tech"]}, dev="free")
    check("Wi-Fi: a technician without rights of the stock signs in", c == 200 and r["user"]["perms"] == ["lab", "schedule_view"], (c, r))
    s_tech = r.get("session")
    c, r = P("pull", {"since": 0}, sess=s_tech)
    check("Wi-Fi: …and gets no stock (3.27: only their own marks and tasks)", c == 200 and not {x["t"] for x in r["rows"]} - {"shift_marks", "staff_tasks"}, (c, str(r)[:200]))
    c, r = P("me", {}, sess=s_tech)
    check("Wi-Fi: …but /p/me", c == 200 and r["user"]["login"] == "tech" and not r["user"]["can"]["stock"], (c, r))
    c, r = P("pull", {"since": 0}, sess=s_nur)
    check("Wi-Fi: the nurse gets the stock", c == 200 and r["rows"] and not {x["t"] for x in r["rows"]} - set(stock_cloud.TABLES), (c, str(r)[:200]))
    c, r = P("login", {"login": "doc", "password": PASS["nurse"]}, dev="doc")
    check("Wi-Fi: on her bound phone only as her (another's password does not fit)", c == 403, (c, r))
    c, r = P("login", {"login": "nurse", "password": PASS["doc"]}, dev="doc")
    check("Wi-Fi: …her own password, whatever login is sent", c == 200 and r["user"]["login"] == "doc", (c, r))
    # wrong passwords: 5 — the phone and the person wait; shared with the PIN
    for i in range(5):
        c, r = P("login", {"login": "nurse", "password": f"bad-{i}"}, dev="free")
    check("Wi-Fi: the fifth wrong password", c == 403 and r["error"] == "Неверный логин или пароль", (c, r))
    c, r = P("login", {"login": "nurse", "password": PASS["nurse"]}, dev="free")
    check("Wi-Fi: …then the right one waits", c == 429 and "Подождите" in r["error"], (c, r))
    c, r = P("login", {"login": "nurse", "pin": "246813"}, dev="free")
    check("Wi-Fi: …and her PIN too", c == 429, (c, r))
    with d.tx() as cx:
        cx.execute("DELETE FROM phone_local_fails")
    for i in range(5):
        P("login", {"login": "nurse", "pin": "000001"}, dev="free")
    c, r = P("login", {"login": "nurse", "password": PASS["nurse"]}, dev="free")
    check("Wi-Fi: five wrong PINs lock the password too", c == 429, (c, r))
    with d.tx() as cx:
        cx.execute("DELETE FROM phone_local_fails")
    # a role changed: the rights at once (this computer's own staff)
    la.role_save(director, {"key": "nurse", "title": "Медсестра", "perms": ["schedule_view", "sterilization"]})
    c, r = P("me", {}, sess=s_nur)
    check("Wi-Fi: a position changed — the rights at once", c == 200 and r["user"]["perms"] == ["schedule_view", "sterilization"], (c, r))
    c, r = P("pull", {"since": 0}, sess=s_nur)
    check("Wi-Fi: …the stock no more (3.27: only her own marks and tasks)", c == 200 and not {x["t"] for x in r["rows"]} - {"shift_marks", "staff_tasks"}, (c, str(r)[:200]))
    la.role_reset(director, "nurse")
    # a password changed at the computer ends the sessions it opened
    la.change_password(user(d, "nurse"), PASS["nurse"], "Nurse-new-2026")
    c, r = P("me", {}, sess=s_nur)
    check("Wi-Fi: a new password ends the sessions of the old one", c == 401, (c, r))
    c, r = P("login", {"login": "nurse", "password": "Nurse-new-2026"}, dev="free")
    check("Wi-Fi: …the new one opens", c == 200, (c, r))
    # a dismissal
    with d.tx() as cx:
        cx.execute("UPDATE users SET status='blocked' WHERE login='doc'")
    c, r = P("me", {}, sess=s_doc)
    check("Wi-Fi: a dismissed doctor — the session ends", c == 401, (c, r))
    c, r = P("login", {"pin": "582014"}, dev="doc")
    check("Wi-Fi: …the PIN of her phone opens nothing", c == 403, (c, r))
    c, r = P("login", {"login": "doc", "password": PASS["doc"]}, dev="free")
    check("Wi-Fi: …nor her password", c == 403, (c, r))
    c, r = P("staff", {}, dev="free")
    check("Wi-Fi: the list «Кто вы?» — those with a PIN, any position", c == 200 and [x["login"] for x in r["staff"]] == ["nurse"], r)
    sess = d.one("SELECT * FROM phone_local_sessions WHERE via='password' LIMIT 1")
    check("Wi-Fi: a password's session keeps only a fingerprint", sess and sess["cred"] and "pbkdf2" not in json.dumps(dict(sess)), dict(sess or {}))


lan_case()

# ------------------------------------------------------------------------- the code --
ts = (ROOT / "cloud/stock/functions/stock/index.ts").read_text(encoding="utf-8")
sch = (ROOT / "cloud/stock/schema.sql").read_text(encoding="utf-8")
js = (ROOT / "phone/app.js").read_text(encoding="utf-8")
css = (ROOT / "phone/styles.css").read_text(encoding="utf-8")


def fn(src, name):
    m = re.search(r"\n(?:async )?function " + name + r"\(.*?\n\}", src, re.S)
    return m.group(0) if m else ""


check("index.ts: the staff — every right (v 3), «active», the password's hash; the list version to dd.set_staff",
      "PERM_RE.test(p)" in fn(ts, "staff") and "active: v >= 3 ? u.active === true" in ts and "hashOf(u.pass_hash)" in ts
      and "${v}::int) as n" in ts)
lg = fn(ts, "login")
check("index.ts: login by the password — the same counters, the same pause, the dummy PBKDF2, «Неверный логин или пароль»",
      "byPass" in lg and "DUMMY_HASH" in lg and "u.pass_hash" in lg and '"Неверный логин или пароль"' in lg
      and "PIN_FAILS" in lg and "update dd.devices set fails" in lg and "update dd.staff set fails" in lg and "LOCKED(w)" in lg)
check("index.ts: a bound phone signs in only as its person (by the PIN or the password)", "own ? d.login" in lg)
check("index.ts: the session remembers how it was opened", "via = byPass ? \"password\" : own ? \"own\" : \"pin\"" in lg
      and "'own')" in fn(ts, "pairPhone"))
check("index.ts: a session lives while the person is active and has that way", "r.staff.active" in fn(ts, "phone")
      and 'r.via === "password" ? !!r.staff.pass_hash' in fn(ts, "phone"))
check("index.ts: no more «rights of the stock» to sign in or to bind a phone",
      "perms || []).length" not in ts and "!u.active" in fn(ts, "pair") and "!p.staff.active" in fn(ts, "pairOf")
      and "and active order by name" in fn(ts, "staffList"))
mtxt = fn(ts, "me")
check("index.ts: me() gives every right and keeps `can` on the rights of the stock", "perms: [...p]" in mtxt
      and 'stock: ["stock_view", "stock_ops", "stock_edit", "stock_approve", "stock_control", "stock_control_all", "stock_request"].some' in mtxt  # 3.30, 3.31
      and "pass" not in mtxt and "hash" not in mtxt)
pp = fn(ts, "ppull")
check("index.ts: ppull — the tables by the stock's rights (3.27: no 403 without them, only one's own marks and tasks)",
      "throw" not in pp and "(m.can.stock && STOCK_T.has(x.t)) || (m.can.equipment && EQUIP_T.has(x.t))" in pp
      and "created_by !== ctx.user.login" in pp and "EQ_MONEY" in pp)
check("index.ts: what goes to a phone has no hash",
      "pin_hash" not in fn(ts, "staffList").split("select")[1].split("from")[0] and "pass_hash" not in mtxt)
check("schema.sql: the migration of 3.25", "alter table dd.staff add column if not exists pass_hash text" in sch
      and "alter table dd.sessions add column if not exists via text not null default 'pin'" in sch
      and "p_v int default 2" in sch and "drop function if exists dd.set_staff(text, jsonb, boolean)" in sch
      and "if had and not v3 and cur.src >= 3 then" in sch and "s.via = 'password'" in sch)
check("the phone: «Войти по паролю», the form, the route", "function viewPassword" in js and 'href="#/pw"' in js
      and 'p[0] === "pw" && !S.session' in js and 'autocomplete="current-password"' in js and "password: pw.value" in js)
check("the phone: «скоро появится» instead of an error, with the profile and sign-out", "function viewSoon" in js
      and "Ваше рабочее место в телефоне скоро появится" in js and ': viewSoon();  // 3.25: no screens yet' in js
      and 'id="out"' in fn(js, "viewSoon") and "who own" in fn(js, "viewSoon"))
check("the phone: who it is follows the rights, and without the stock it forgets the stock's rows (3.27: scopeTo)",
      'call("/p/me"' in fn(js, "whoAmI") and "scopeTo(S.user)" in fn(js, "whoAmI")
      and "filter((x) => !PERSONAL.has(x.t))" in fn(js, "scopeTo"))
check("the phone: the styles of the new screens", ".pwbtn" in css and ".soon-ico" in css)

# Настройки → «Телефоны»: one's own QR and the clinic's QR, the same HTML as Склад → Телефон
html = (ROOT / "app/ui/index.html").read_text(encoding="utf-8")
nav = (ROOT / "app/ui/settings-nav.js").read_text(encoding="utf-8")
spj = (ROOT / "app/ui/stock-phone.js").read_text(encoding="utf-8")
appj = (ROOT / "app/ui/app.js").read_text(encoding="utf-8")
check("Настройки: the section «Телефоны» in the list, with its icon", '["phone", "Телефоны",' in nav and "\n  phone: '<svg" in nav)
check("Настройки: two panels of the section, found by «телефон» and «qr»",
      all(f'data-sec="phone" id="{i}"' in html for i in ("setMyPhonePanel", "setClinicQrPanel"))
      and 'id="setMyPhoneBody"' in html and 'id="setClinicQrBody"' in html
      and re.search(r'id="setMyPhonePanel" data-keys="[^"]*телефон[^"]*qr', html))
lps = fn(spj, "loadPhoneSettings")
check("Настройки: loaded with the other settings", 'if (typeof loadPhoneSettings === "function") loadPhoneSettings();' in appj)
check("Настройки: one's own QR for anyone signed in, the clinic's QR only when the stock is in the cloud",
      "spMyPhoneHtml(\"setPairBox\")" in lps and "spBindMyPhone(my, \"setPairBox\")" in lps and "st.configured" in lps
      and "spClinicQrHtml(await api.stock_cloud_phone())" in lps and "const spMine = () => !!(ME && ME.login);" in spj)
check("Склад → Телефон and Настройки draw the clinic's QR from one function", "spClinicQrHtml(p)" in fn(spj, "spLoadQr"))
check("answers checked for hashes", len(SEEN) >= 30, len(SEEN))


# ------------------------------------------------------------------------- the real cloud --
def live():
    import requests
    url = (os.environ.get("DD_STOCK_CLOUD_URL") or stock_cloud.DEFAULT_URL).rstrip("/")
    config.save_settings({"demo": True})
    L, c, _ = laptop("L", secrets.token_bytes(32), transport=stock_cloud.Http)
    la = auth.Auth(L)
    tk = la.role_save(director, {"title": "Техник", "base": "assistant", "perms": ["schedule_view", "lab"]})["key"]
    people(L, [("live-doc", "Мария Тест", "doctor"), ("live-nurse", "Ольга Тест", "nurse"), ("live-tech", "Игорь Тест", tk)])
    with L.tx() as cx:
        for lg_ in ("live-doc", "live-nurse", "live-tech"):
            cx.execute("UPDATE users SET pass_hash=? WHERE login=?", (auth.hash_password("Live-" + lg_), lg_))
    r = c.connect(create=True)
    check("live: a demo clinic", r["ok"] and r["created"] and r["demo"], r)
    check("live: the stock and the staff go up", c.sync(True)["ok"])

    def post(path, body, **h):
        q = requests.post(url + path, json=body, headers={k.replace("_", "-"): v for k, v in h.items()}, timeout=40)
        try:
            j = q.json()
        except ValueError:
            j = {}
        if path.startswith("/p/"):
            no_hash("live " + path, j)
        return q.status_code, j

    try:
        qd = c.pair("live-doc")
        code, pd = post("/p/pair", {"token": qd["url"].rsplit("#", 1)[1], "pin": "582014", "name": "test"})
        check("live: a doctor binds her phone", code == 200 and pd.get("login") == "live-doc", (code, pd))
        dev = pd.get("token", "")
        code, ld = post("/p/login", {"pin": "582014"}, X_DD_Device=dev)
        check("live: the doctor by her PIN, every right of the computer", code == 200 and ld["user"]["perms"]
              == sorted(auth.Auth.effective_perms(user(L, "live-doc"))), (code, ld))
        code, lp = post("/p/login", {"password": "Live-live-doc"}, X_DD_Device=dev)
        check("live: the doctor by her password on her phone", code == 200 and lp["user"]["login"] == "live-doc", (code, lp))
        code, hello = post("/p/hello", {"code": c.status()["phone_code"], "name": "test-free"})
        check("live: a phone connected by the clinic code", code == 200 and hello.get("token"), (code, hello))
        free = hello.get("token", "")
        code, ln = post("/p/login", {"login": "live-nurse", "password": "Live-live-nurse"}, X_DD_Device=free)
        check("live: the nurse by her login and password", code == 200 and ln["user"]["can"]["use"]
              and ln["user"]["perms"] == sorted(auth.Auth.effective_perms(user(L, "live-nurse"))), (code, ln))
        code, rows = post("/p/pull", {"since": 0}, X_DD_Session=ln.get("session", ""))
        check("live: ppull — the nurse gets the stock", code == 200 and rows.get("rows"), (code, str(rows)[:200]))
        code, lt = post("/p/login", {"login": "live-tech", "password": "Live-live-tech"}, X_DD_Device=free)
        check("live: the technician signs in", code == 200 and lt["user"]["perms"] == ["lab", "schedule_view"], (code, lt))
        code, rt = post("/p/pull", {"since": 0}, X_DD_Session=lt.get("session", ""))
        check("live: …ppull refuses him the stock", code == 403 and "rows" not in rt, (code, rt))
        code, mt = post("/p/me", {}, X_DD_Session=lt.get("session", ""))
        check("live: …his /p/me", code == 200 and mt["user"]["login"] == "live-tech", (code, mt))
        la.role_save(director, {"key": "doctor", "title": "Врач", "perms": ["schedule_view", "medcard_view"]})
        c.sync(True)
        code, md = post("/p/me", {}, X_DD_Session=ld.get("session", ""))
        check("live: a position changed — the phone's rights are the computer's", code == 200
              and md["user"]["perms"] == ["medcard_view", "schedule_view"], (code, md))
        for i in range(5):
            code, bad = post("/p/login", {"login": "live-nurse", "password": f"bad-{i}"}, X_DD_Device=free)
        check("live: the fifth wrong password", code == 403 and bad.get("error") == "Неверный логин или пароль", (code, bad))
        code, w = post("/p/login", {"login": "live-nurse", "password": "Live-live-nurse"}, X_DD_Device=free)
        check("live: …then the right one waits", code == 429, (code, w))
        with L.tx() as cx:
            cx.execute("UPDATE users SET status='blocked' WHERE login='live-doc'")
        c.sync(True)
        code, _ = post("/p/me", {}, X_DD_Session=lp.get("session", ""))
        check("live: a dismissed doctor — her session ends", code == 401, code)
        code, _ = post("/p/login", {"pin": "582014"}, X_DD_Device=dev)
        check("live: …her bound phone is disconnected", code == 401, code)
    finally:
        c.leave()
        config.save_settings({"demo": False})


if os.environ.get("DD_STOCK_CLOUD_LIVE") == "1":
    live()

print(f"phone login 3.25: {OK[0]} ok, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL", f)
sys.exit(1 if FAIL else 0)
