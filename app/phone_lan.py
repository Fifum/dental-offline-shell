"""3.19: the stock app of a phone through the clinic's Wi-Fi — without the internet, straight to this computer.

The program's server gives the files of the phone app (the folder `phone/`, the same as on Vercel) under /s/ and their API
under /s/api/p/... — the routes of the cloud of the stock (/p/login, /p/pull, /p/op, ...), answered here:

- a phone is connected once through the cloud (the personal QR, the person's own PIN — 3.18.3); the cloud app then hands it
  over to this address with the device's token in the link's fragment. This computer knows the phones from the cloud's list
  (/v1/phones, taken with every sync of the stock: the token's and the PIN's hashes) and keeps the last copy for the time
  without the internet (`phone_local_devices`, not replicated);
- the PIN is checked against that copy (a bound phone) or against users.phone_pin_hash of this computer (the old way: the
  clinic's QR, «Кто вы?»); the rights always come from this computer's own staff, so a dismissal works at once;
- 3.25: every active employee signs in, with every right of their position (`me().perms`; the rows of the stock still go only
  to the rights of the stock), by the PIN or by the login and password of the program (users.pass_hash of this computer; on a
  bound phone only as its person); a wrong password counts with the wrong PINs, per phone and per person;
- an operation runs through the program's own methods (Api) as the phone's employee — the same rules as at the computer, the
  same journal; 3.27: «Задачи» — every employee pulls their own tasks (a position without the stock gets only its own
  rows), marks them done (`task_done`) and, with «tasks_assign», sets one (`task_add`, the list of /p/people); a repeat after
  a lost answer is done once (`phone_local_ops`, by the phone's id of the operation). The rows it
  makes go to the cloud and to the other computers by the ordinary sync. The queues of the cloud app and of this one are
  separate (separate origins): what one queued goes only to its own address, so nothing is done twice;
- 3.32.2: one's own phone (bound to its person) stays signed in OWN_DAYS since its last use, as in the cloud; a phone of the
  clinic's QR keeps SESSION_H. A dismissal or the rights taken away still end it at once (every request checks them);
- 3.29 «Моя смена»: «Перерыв» / «Закончить перерыв» (`shift` break / back) and the ticks of the shift's checklist (`shift`
  check); a phone pulls its own `shift_days` (worked out here first, so the day is fresh without the internet) and ticks.
- 3.33 «Инструменты» and «Как обрабатывать»: `instrument_moves` go to whoever sees the equipment (how many instruments and where);
  /p/media gives a video or an instruction of a card by a short-lived signed address of this computer (/s/media/…, ranges, so a
  player seeks without loading the whole clip); a phone on the Wi-Fi uploads a clip in pieces (/p/media_begin → media_chunk … →
  media_end → media_job: it is made small here in the background) or a PDF (/p/media_pdf); the ops «Сломан или затупился»
  (instrument_writeoff), «Отправить на стерилизацию» (set_mark) and «Не хватает инструмента» (set_missing).
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import threading
import time

import config
import replica

log = logging.getLogger("phone_lan")

SESSION_H = 12   # a session of a phone of the clinic's QR (anyone's)
OWN_DAYS = 30    # 3.32.2: a session on one's own phone, since its last use (as the cloud)
PIN_FAILS = 5
LOCK_MIN = 15
PULL_LIMIT = 1000
OP_WAIT = 120  # an operation that has not finished this long (the program was closed meanwhile) is not waited for
RECOG_KEEP = 24 * 3600  # 3.32: a photo of a package no card was made of
RECOG_MAX = 3_000_000
MEDIA_KINDS = ("video", "manual")  # 3.33: «Как обрабатывать» — a clip (MP4) and an instruction (PDF) of a card
# /p/<name> of the videos and instructions → the Api method whose METHOD_PERMS apply (the same rights as at the computer)
MEDIA_API = {"media": "media_open", "media_begin": "media_upload_begin", "media_chunk": "media_upload_chunk",
             "media_end": "media_upload_end", "media_job": "media_job", "media_cancel": "media_upload_cancel",
             "media_pdf": "media_pdf_add"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS phone_local_devices(id TEXT PRIMARY KEY, name TEXT, login TEXT, pin_hash TEXT, token_hash TEXT,
    revoked INTEGER DEFAULT 0, bound_at TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_phone_local_devices_token ON phone_local_devices(token_hash);
CREATE TABLE IF NOT EXISTS phone_local_sessions(token_hash TEXT PRIMARY KEY, device_id TEXT, login TEXT, expires_at REAL,
    last_seen REAL, via TEXT DEFAULT 'pin', cred TEXT);
CREATE TABLE IF NOT EXISTS phone_local_ops(op TEXT PRIMARY KEY, login TEXT, kind TEXT, result TEXT, at REAL);
CREATE TABLE IF NOT EXISTS phone_local_fails(k TEXT PRIMARY KEY, n INTEGER DEFAULT 0, until REAL DEFAULT 0);
"""

STOCK_T = {"materials", "suppliers", "stock_locations", "stock_docs", "stock_moves", "stock_lots", "stock_settings",
           "stock_requests", "stock_approvals", "material_docs"}
EQUIP_T = {"equipment", "equipment_events", "equipment_docs", "stock_locations", "stock_settings",
           "instrument_moves"}  # 3.33: «Инструменты» — how many and where (a scan shows «4 шт» and the place)
SHIFT_T = "shift_marks"  # 3.26: «Я на месте» / «Ухожу» — each phone sees its own person's
TASK_T = "staff_tasks"   # 3.27: «Задачи» — given to the person or set by them; every task with «tasks_assign»
OWN_T = {"shift_days", "shift_checks"}  # 3.29: «Моя смена» — each phone sees its own person's
EQ_MONEY = ("price", "salvage", "market_value", "replace_cost", "reserve_monthly", "disposal_amount", "residual")
SR = "stock_request"  # 3.31: the doctor's right — requests and consumption of his cabinet
KB_T = {"kb_lessons", "kb_versions", "kb_links"}  # 3.34 «База знаний»: whoever may watch the lessons (the phone shows the published)
KB_P = "kb_progress"                             # and one's own progress only
KB_ANY = {"kb_view", "kb_propose", "kb_edit", "kb_manage"}

NOT_HERE = "Подключите телефон, когда есть интернет: на компьютере клиники «Подключить мой телефон»."
LOCKED = "Слишком много неудачных попыток входа. Подождите {} мин."

# where this computer answers the phones (set by the server when it starts)
SERVER = {"port": 0, "https_port": 0}


class PhoneError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def _sha(s: str) -> str:
    return hashlib.sha256(str(s or "").encode("utf-8")).hexdigest()


def _cred(h: str) -> str:
    """A fingerprint of a password's hash for a session opened by the password (never the hash itself)."""
    return _sha("dd-pass|" + str(h or ""))[:24]


def install(db):
    with db._lock:
        db.conn.executescript(SCHEMA)
        # 3.25: how a session was opened — «pin» (the PIN made at the computer), «own» (a bound phone's PIN), «password»
        # (`cred`: a fingerprint of the password's hash — a password changed at the computer ends those sessions)
        have = {r[1] for r in db.conn.execute("PRAGMA table_info(phone_local_sessions)")}
        for col in ("via TEXT DEFAULT 'pin'", "cred TEXT"):
            if col.split()[0] not in have:
                db.conn.execute(f"ALTER TABLE phone_local_sessions ADD COLUMN {col}")
        db.conn.commit()


def store_devices(db, phones: list) -> int:
    """The cloud's list of the phones of the clinic (/v1/phones) → this computer's copy. A phone the cloud no longer has is
    kept as disconnected (its sessions here end), never forgotten silently while it may still be signed in."""
    install(db)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    seen = set()
    with db.tx() as c:
        for p in phones or []:
            pid = str(p.get("id") or "")[:40]
            if not pid:
                continue
            seen.add(pid)
            revoked = 1 if p.get("revoked") or not p.get("token_hash") else 0
            c.execute("INSERT OR REPLACE INTO phone_local_devices(id, name, login, pin_hash, token_hash, revoked, bound_at, updated_at) "
                      "VALUES(?,?,?,?,?,?,?,?)", (pid, str(p.get("name") or "")[:80], str(p.get("login") or "").lower()[:60],
                                                  str(p.get("pin_hash") or "")[:200], str(p.get("token_hash") or "")[:80], revoked,
                                                  str(p.get("bound_at") or "")[:40], now))
        gone = [r[0] for r in c.execute("SELECT id FROM phone_local_devices WHERE revoked=0").fetchall() if r[0] not in seen]
        for pid in gone:
            c.execute("UPDATE phone_local_devices SET revoked=1, updated_at=? WHERE id=?", (now, pid))
        c.execute("DELETE FROM phone_local_sessions WHERE device_id IN (SELECT id FROM phone_local_devices WHERE revoked=1) "
                  "OR expires_at<?", (time.time(),))
        c.execute("DELETE FROM phone_local_ops WHERE at<?", (time.time() - 30 * 86400,))
    return len(seen)


def lan_info() -> dict:
    """The addresses of this computer for the phones on the clinic's Wi-Fi: {name, ip, http, https}."""
    import socket
    from server import local_addresses
    ips = local_addresses()
    ip = ips[0] if ips else ""
    port, sport = SERVER.get("port") or 0, SERVER.get("https_port") or 0
    return {"name": socket.gethostname(), "ip": ip, "ips": ips,
            "http": f"http://{ip}:{port}/s/" if ip and port else "",
            "https": f"https://{ip}:{sport}/s/" if ip and sport else ""}


def me(user: dict, perms: set, clinic: str) -> dict:
    """The same as me() of the cloud of the stock (cloud/stock/functions/stock/index.ts): 3.25 — `perms` every right of the
    position, `can` keyed on the rights of the stock as before."""
    p = perms
    return {"login": user["login"], "name": user["name"], "role_title": user["role_title"], "perms": sorted(p), "clinic": clinic,
            "local": True,
            "can": {"stock": bool(p & {"stock_view", "stock_ops", "stock_edit", "stock_approve", "stock_control",
                                       "stock_control_all", "stock_request"}),
                    "equipment": bool(p & {"equipment", "stock_view"}), "equipment_edit": "equipment" in p,
                    "money": "accounting" in p, "receive": bool(p & {"stock_edit", "stock_ops"}),
                    "use": bool(p & {"stock_edit", "stock_ops", SR}), "direct": bool(p & {"stock_edit", "stock_approve"}),
                    "approve": "stock_approve" in p, "request": bool(p & {"stock_edit", "stock_ops", SR}),  # 3.31: SR the doctor
                    "handle_requests": bool(p & {"stock_edit", "stock_approve"}), "transfer": bool(p & {"stock_edit", "stock_ops"}),
                    "barcode": "stock_edit" in p, "photo": "equipment" in p, "photo_mat": bool(p & {"stock_edit", "stock_ops"}),
                    "newmat": "stock_edit" in p,  # 3.32 «Новый материал по фото»
                    # 3.33: a set of instruments — «Отправить на стерилизацию», «Не хватает инструмента»
                    "sets": bool(p & {"equipment", "sterilization"}),
                    "kb": bool(p & KB_ANY),  # 3.34 «Смотреть обучение»
                    # 3.30: purchases and shortages — the управляющий up to the limit, the director above it
                    "control": bool(p & {"stock_control", "stock_control_all"}), "control_all": "stock_control_all" in p}}


def setting_key(k) -> str:
    try:
        return str(json.loads(k)[0])
    except (ValueError, TypeError, IndexError, KeyError):
        return str(k)


def boss_sees(perms, k) -> bool:
    """3.30: the settings «boss:*» (stock_cloud._publish_boss) — the month's money (`boss:month`) for the director only, the norms
    for the управляющий too (3.31: and for the doctor, without the money — norms_no_money); every other setting of the stock for
    everyone of the stock — the same as the cloud's bossSees."""
    key = setting_key(k)
    if not key.startswith("boss:"):
        return True
    if key == "boss:month":
        return "stock_control_all" in perms
    return bool(perms & ({"stock_control", "stock_control_all", SR} if key == "boss:norms" else {"stock_control", "stock_control_all"}))


def norms_no_money(row: dict) -> dict:
    """3.31: «boss:norms» for someone without «accounting» (the doctor): the services without their cost (the cloud's normsNoMoney)."""
    try:
        v = json.loads(row.get("v") or "{}")
        for s in v.get("services") or [] if isinstance(v, dict) else []:
            if isinstance(s, dict):
                s.pop("cost", None)
        return {**row, "v": json.dumps(v, ensure_ascii=False)}
    except (ValueError, TypeError, AttributeError):
        return {**row, "v": "{}"}


class PhoneLan:
    def __init__(self, api, db, auth):
        self.api, self.db, self.auth = api, db, auth
        install(db)
        replica.install(db)  # /p/pull reads the replica's rows (made by p2p/stock_cloud as well; idempotent)
        self._lock = threading.Lock()
        self._recog = {}                      # 3.32: id → {"status", "result", "at"} of the photos of packages read here
        self._recog_one = threading.Lock()    # one photo at a time (the AI of the computer is one)
        self.recognize = None                 # tests give a stand-in for mat_recog.recognize
        self._ups = {}                        # 3.33: an upload / a compression begun by a phone → its person (only they go on)

    # ------------------------------------------------------------ helpers --
    def _clinic(self) -> str:
        s = config.load_settings()
        return s.get("stock_cloud_name") or s.get("clinic_name") or config.BRAND.get("name") or ""

    def _kick(self):
        w = getattr(self.api, "_stock_cloud_worker", None)
        if w is not None:
            try:
                w.trigger()
            except Exception:  # noqa: BLE001
                pass

    def _device(self, headers):
        t = headers.get("X-DD-Device", "") or ""
        if not t:
            raise PhoneError("Телефон не подключён к клинике. " + NOT_HERE, 401)
        d = self.db.one("SELECT * FROM phone_local_devices WHERE token_hash=?", (_sha(t),))
        if not d:
            self._kick()  # a phone bound a moment ago: the next sync of the stock brings it
            raise PhoneError("Компьютер клиники ещё не получил этот телефон из облака склада. Подождите минуту и попробуйте снова "
                             "(компьютеру нужен интернет хотя бы раз после подключения телефона).", 409)
        if d["revoked"]:
            raise PhoneError("Телефон отключён от клиники. " + NOT_HERE, 401)
        return d

    def _user(self, login):
        """(the employee, every right of their position) — 3.25: everyone active; (None, set()) for nobody or not active."""
        import auth
        u = self.db.one("SELECT * FROM users WHERE lower(login)=?", (str(login or "").lower(),))
        if not u or u.get("status") != "active":
            return None, set()
        perms = set(auth.Auth.effective_perms(u)) & set(auth.PERM_KEYS)
        titles = {k: v["title"] for k, v in auth.roles(self.db).items()}
        u = {**u, "login": (u["login"] or "").lower(), "name": u.get("name") or u["login"],
             "role_title": titles.get(u.get("role") or "", u.get("position") or "")}
        return u, perms

    def _wait(self, key) -> int:
        r = self.db.one("SELECT until FROM phone_local_fails WHERE k=?", (key,))
        left = (r["until"] if r else 0) - time.time()
        return int(left // 60) + 1 if left > 0 else 0

    def _fail(self, key):
        with self.db.tx() as c:
            r = c.execute("SELECT n FROM phone_local_fails WHERE k=?", (key,)).fetchone()
            n = (r[0] if r else 0) + 1
            if n >= PIN_FAILS:
                c.execute("INSERT OR REPLACE INTO phone_local_fails(k, n, until) VALUES(?, 0, ?)", (key, time.time() + LOCK_MIN * 60))
            else:
                c.execute("INSERT OR REPLACE INTO phone_local_fails(k, n, until) VALUES(?, ?, 0)", (key, n))

    def _ok(self, *keys):
        with self.db.tx() as c:
            for k in keys:
                c.execute("DELETE FROM phone_local_fails WHERE k=?", (k,))

    def _session(self, headers):
        """(user, perms, device) of a signed-in phone, the same checks as phone() of the cloud."""
        s = headers.get("X-DD-Session", "") or ""
        if not s:
            raise PhoneError("Войдите по ПИН-коду", 401)
        r = self.db.one("SELECT * FROM phone_local_sessions WHERE token_hash=? AND expires_at>?", (_sha(s), time.time()))
        d = self.db.one("SELECT * FROM phone_local_devices WHERE id=?", (r["device_id"],)) if r else None
        u, perms = self._user(r["login"]) if r else (None, set())
        bound = bool(d and d["login"] == (r or {}).get("login") and d["pin_hash"])
        # the way the session was opened still works: the password (3.25), or a bound phone / the PIN made at the computer
        way = bool(u and (u.get("pass_hash") and _cred(u["pass_hash"]) == r.get("cred") if r.get("via") == "password"
                          else (bound or u.get("phone_pin_hash"))))
        if not r or not d or d["revoked"] or not u or not way:
            raise PhoneError("Войдите заново", 401)
        now = time.time()
        with self.db.tx() as c:  # 3.32.2: on one's own phone the session goes on while it is used
            c.execute("UPDATE phone_local_sessions SET last_seen=?, expires_at=MAX(expires_at, ?) WHERE token_hash=?",
                      (now, now + OWN_DAYS * 86400 if bound else 0, r["token_hash"]))
        return u, perms, d

    # ------------------------------------------------------------ routes --
    def handle(self, name, body, headers, ip=""):
        body = body if isinstance(body, dict) else {}
        if name in ("hello", "pair_info", "pair"):
            raise PhoneError(NOT_HERE, 400)
        if name == "staff":
            return self.staff(headers)
        if name == "login":
            return self.login(headers, body)
        if name == "logout":
            s = headers.get("X-DD-Session", "") or ""
            if s:
                with self.db.tx() as c:
                    c.execute("DELETE FROM phone_local_sessions WHERE token_hash=?", (_sha(s),))
            return {"ok": True}
        if name == "leave":  # only here: the phone stays connected in the cloud (that is done in the cloud app)
            t = headers.get("X-DD-Device", "") or ""
            d = self.db.one("SELECT id FROM phone_local_devices WHERE token_hash=?", (_sha(t),)) if t else None
            if d:
                with self.db.tx() as c:
                    c.execute("DELETE FROM phone_local_sessions WHERE device_id=?", (d["id"],))
            return {"ok": True}
        if name == "pin":
            self._session(headers)
            raise PhoneError("Сменить ПИН-код можно, когда есть интернет: откройте склад через интернет.", 400)
        u, perms, d = self._session(headers)
        if name == "me":
            return {"user": me(u, perms, self._clinic())}
        if name == "pull":
            return self.pull(u, perms, body)
        if name == "people":  # 3.27: whom a task can be given
            if "tasks_assign" not in perms:
                raise PhoneError("У вашей должности нет на это права", 403)
            return {"people": self.api._tasks.people()}
        if name == "op":
            return self.op(u, perms, d, body, ip)
        if name in MEDIA_API:  # 3.33: the videos and instructions of the cards
            return self.media(name, u, perms, body, ip)
        if name == "kb_media":  # 3.34: a lesson's video or PDF
            return self.kb_media(u, perms, body, ip)
        if name in ("recog_hello", "recog", "recog_get"):  # 3.32 «Новый материал по фото»: read here, at once
            if "stock_edit" not in perms:
                raise PhoneError("У вашей должности нет на это права", 403)
            if name == "recog_hello":
                return {"ready": True}
            return self.recog(body) if name == "recog" else self.recog_get(body)
        raise PhoneError("Не найдено", 404)

    # ------------------------------------------- 3.33: videos and instructions --
    def _as(self, u, perms, method, fn, ip):
        """An Api method as the phone's employee: its METHOD_PERMS, then the method's own checks (_media_owner)."""
        from auth import METHOD_PERMS, AuthError, request_scope, set_current_user
        want = METHOD_PERMS.get(method)
        if want is not None and want != "*" and not perms & set(want if isinstance(want, tuple) else (want,)):
            raise PhoneError("У вашей должности нет на это права", 403)
        set_current_user(u)
        try:
            with request_scope(ip):
                return fn()
        except AuthError as e:
            raise PhoneError(str(e), e.code) from None
        finally:
            set_current_user(None)

    def kb_media(self, u, perms, f, ip):
        """3.34 «Смотреть обучение» on the clinic's Wi-Fi: the published version's video (or one of its PDFs) by a signed address
        here (/s/media/…, ranges; «скачивать по запросу» streams it from another computer) — every lesson, marked «Вне клиники»
        or not. The same rights as kb_play at the computer."""
        import media
        lid, fid = str(f.get("lesson") or "")[:80], str(f.get("file") or "")[:80]
        try:  # (the published version only: a phone never gets a draft)
            r = self._as(u, perms, "kb_play", lambda: self.api._kb.play(self.api._kb_me(), lid), ip)
        except ValueError as e:
            raise PhoneError(str(e), 404) from None
        pdfs = {p.get("file_id"): p for p in r.get("pdfs") or []}
        fid = fid or r.get("video") or ""
        if not fid or (fid != r.get("video") and fid not in pdfs):
            raise PhoneError("Файл урока не найден", 404)
        if fid == r.get("video"):
            if not self.api._kb_file_ready(fid):
                raise PhoneError("Видео ещё не пришло на этот компьютер — подождите обмена с другими компьютерами клиники", 409)
            return {"url": media.url(fid, phone=True), "video": True, "mime": "video/mp4", "title": r.get("title") or "",
                    "dur": r.get("dur") or 0, "version": r.get("id")}
        if not self.api._files.stock_file_path(fid):
            raise PhoneError("PDF ещё не пришёл на этот компьютер — подождите обмена с другими компьютерами клиники", 409)
        p = pdfs[fid]
        return {"url": media.url(fid, phone=True), "video": False, "mime": "application/pdf", "title": p.get("title") or "",
                "pages": int(p.get("pages") or 0)}

    def _audit(self, u, method, f, ip):
        from auth import AUDITED
        if method in AUDITED:
            from server import _brief
            self.auth.log(u, AUDITED[method] + " (телефон)", _brief([{k: v for k, v in f.items() if k != "data"}]), ip)

    def _mine(self, key, u):
        """An upload or a compression begun by this person (another phone's id is «not found», as a forgotten one)."""
        if self._ups.get(str(key or "")) != u["login"]:
            raise PhoneError("Загрузка прервалась — выберите видео ещё раз" if str(key or "").startswith("U")
                             else "Задача сжатия не найдена — возможно, программа перезапускалась", 404)

    def media(self, name, u, perms, f, ip):
        import media
        method = MEDIA_API[name]
        api = self.api
        if name == "media":  # a video or an instruction: its signed address here (/s/media/<file>?e&s, with ranges)
            owner = "material" if f.get("owner") == "material" else "equipment"
            table, col = ("material_docs", "material_id") if owner == "material" else ("equipment_docs", "equipment_id")
            d = self.db.one(f"SELECT * FROM {table} WHERE id=? AND deleted=0", (str(f.get("doc") or "")[:80],))
            if not d or d.get("kind") not in MEDIA_KINDS or (owner == "equipment" and d.get("archived")):
                raise PhoneError("Видео или инструкция не найдены — обновите данные", 404)
            self._as(u, perms, method, lambda: api._media_owner(owner, d[col]), ip)
            video = d["kind"] == "video"
            got = api._files.stock_file_path(d["file_id"]) if d.get("file_id") else None
            if not got:
                raise PhoneError("Видео ещё не пришло на этот компьютер — подождите обмена с другими компьютерами клиники" if video
                                 else "Инструкция ещё не пришла на этот компьютер — подождите обмена с другими компьютерами клиники", 404)
            try:
                m = json.loads(d.get("media") or "{}")
            except (TypeError, ValueError):
                m = {}
            m = m if isinstance(m, dict) else {}
            out = {"id": d["id"], "url": media.url(d["file_id"], phone=True), "video": video,
                   "mime": "video/mp4" if video else got[1] or "application/pdf", "title": d.get("title") or "",
                   "dur": m.get("dur") or 0, "pages": m.get("pages") or 0, "local": True}
            if video:  # the first frame while the clip loads (a small JPEG, data:)
                poster = api._files.stock_thumbs([d["file_id"]]).get(d["file_id"])
                if poster:
                    out["poster"] = poster
            return out
        if name == "media_begin":
            r = self._as(u, perms, method, lambda: api.media_upload_begin(str(f.get("owner") or ""), f.get("oid"), str(f.get("name") or "")[:200],
                                                                          f.get("size"), str(f.get("title") or "")[:200]), ip)
            self._ups[r["id"]] = u["login"]
            return r
        if name == "media_chunk":
            self._mine(f.get("id"), u)
            return self._as(u, perms, method, lambda: api.media_upload_chunk(f.get("id"), f.get("offset"), f.get("data")), ip)
        if name == "media_cancel":
            self._mine(f.get("id"), u)
            self._as(u, perms, method, lambda: api.media_upload_cancel(f.get("id")), ip)
            self._ups.pop(str(f.get("id")), None)
            return {"ok": True}
        if name == "media_end":
            self._mine(f.get("id"), u)
            r = self._as(u, perms, method, lambda: api.media_upload_end(f.get("id")), ip)
            self._ups.pop(str(f.get("id")), None)
            self._ups[r["job"]] = u["login"]
            self._audit(u, method, f, ip)
            return r
        if name == "media_job":
            self._mine(f.get("job"), u)
            j = self._as(u, perms, method, lambda: media.JOBS.get(f.get("job")), ip)
            return {k: j.get(k) for k in ("id", "state", "pct", "before_mb", "after_mb", "error", "title", "result")}
        # media_pdf: an instruction (PDF) of the card, at once
        rows = self._as(u, perms, method, lambda: api.media_pdf_add(str(f.get("owner") or ""), f.get("oid"), str(f.get("name") or "Инструкция.pdf")[:200],
                                                                  f.get("data"), str(f.get("title") or "")[:200]), ip)
        self._audit(u, method, f, ip)
        return {"id": f.get("oid"), "count": len((rows or {}).get("rows") or []), "message": "Инструкция в карточке"}

    # ------------------------------------------- 3.32: the photo of a package --
    @staticmethod
    def _recog_file(rid):
        return config.data_dir() / "recog" / f"{rid}.jpg"

    @staticmethod
    def _recog_id(v) -> str:
        rid = str(v or "")
        if not (8 <= len(rid) <= 80) or not rid.isascii() or not all(ch.isalnum() or ch in "_-" for ch in rid):
            raise PhoneError("Неверная операция")
        return rid

    def recog(self, f):
        """The photo is read on this computer (Windows OCR, then the program's AI) in its own thread; the phone asks
        recog_get. The id is the phone's own, so a repeat after a lost answer is one photo."""
        rid = self._recog_id(f.get("op"))
        with self._lock:
            had = self._recog.get(rid)
            if not had:
                data = self._photo_bytes(f)
                if len(data) > RECOG_MAX:
                    raise PhoneError("Снимок больше 3 МБ — сфотографируйте ещё раз", 413)
                if data[:2] != b"\xff\xd8":
                    raise PhoneError("Можно отправить только фото в формате JPEG")
                self._recog_clean()
                fp = self._recog_file(rid)
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)
                self._recog[rid] = {"status": "wait", "result": None, "at": time.time()}
                threading.Thread(target=self._recog_run, args=(rid, data, str(f.get("barcode") or "")[:60]),
                                 name="phone-recog", daemon=True).start()
        return {"id": rid, "status": "wait", "ready": True}

    def _recog_run(self, rid, data, barcode):
        import mat_recog
        st = self._recog[rid]
        with self._recog_one:
            st["status"] = "work"

            def first(draft):
                st["result"] = draft

            try:
                res = (self.recognize or mat_recog.recognize)(data, barcode, first=first, **mat_recog.context(self.db))
            except Exception as e:  # noqa: BLE001 — the person fills the card by hand
                log.exception("recognition")
                res = {"fields": {}, "engine": "none", "error": f"Не удалось прочитать фото: {e.__class__.__name__}"}
        st.update(status="done", result=res)

    def recog_get(self, f):
        rid = self._recog_id(f.get("id"))
        st = self._recog.get(rid)
        if not st:
            raise PhoneError("Фото уже нет на компьютере клиники — сфотографируйте ещё раз", 404)
        out = {"id": rid, "status": st["status"], "age": int(time.time() - st["at"]), "ready": True}
        if st["result"] is not None:
            out["result"] = st["result"]
        return out

    def _recog_clean(self):
        for rid, st in list(self._recog.items()):
            if time.time() - st["at"] > RECOG_KEEP:
                self._recog.pop(rid, None)
                self._recog_file(rid).unlink(missing_ok=True)

    def staff(self, headers):
        d = self._device(headers)
        out = []
        if not (d["login"] and d["pin_hash"]):
            for r in self.db.q("SELECT login FROM users WHERE status='active' AND COALESCE(phone_pin_hash,'')<>'' ORDER BY name"):
                u, perms = self._user(r["login"])
                if u:
                    out.append({"login": u["login"], "name": u["name"], "role_title": u["role_title"]})
        return {"clinic": self._clinic(), "staff": out, "bound": d["login"] if d["login"] and d["pin_hash"] else None,
                "local": True}

    def login(self, headers, body):
        import auth
        d = self._device(headers)
        # 3.25: the login and password of the program instead of the PIN
        by_pass = body.get("password") is not None
        pw = str(body.get("password") or "")[:256]
        if by_pass and not pw:
            raise PhoneError("Введите пароль")
        if by_pass and not d["login"] and not str(body.get("login") or "").strip():
            raise PhoneError("Введите логин")
        w = self._wait("d:" + d["id"])
        if w:
            raise PhoneError(LOCKED.format(w), 429)
        own = bool(d["login"] and d["pin_hash"])
        login = d["login"] if own else str(body.get("login") or "").strip().lower()[:60]
        u, perms = self._user(login)
        if u and (w := self._wait("u:" + u["login"])):
            raise PhoneError(LOCKED.format(w), 429)
        if by_pass:  # an unknown login costs the same PBKDF2 as a known one (auth._dummy_hash)
            ok = auth.check_password(pw, (u or {}).get("pass_hash") or auth._dummy_hash()) and bool(u and u.get("pass_hash"))
        else:
            pin = str(body.get("pin") or "")
            stored = d["pin_hash"] if own else (u or {}).get("phone_pin_hash") or ""
            ok = bool(u) and len(pin) == 6 and pin.isdigit() and bool(stored) and auth.check_password(pin, stored)
        if not ok:
            self._fail("d:" + d["id"])
            if u:
                self._fail("u:" + u["login"])
            raise PhoneError("Неверный логин или пароль" if by_pass else "Неверный ПИН-код", 403)
        self._ok("d:" + d["id"], "u:" + u["login"])
        tok = secrets.token_urlsafe(32)
        via = "password" if by_pass else "own" if own else "pin"
        hours = OWN_DAYS * 24 if own else SESSION_H  # 3.32.2: own phone — the password on it too (it signs in only as its person)
        with self.db.tx() as c:
            c.execute("DELETE FROM phone_local_sessions WHERE expires_at<?", (time.time(),))
            c.execute("INSERT INTO phone_local_sessions(token_hash, device_id, login, expires_at, last_seen, via, cred) "
                      "VALUES(?,?,?,?,?,?,?)", (_sha(tok), d["id"], u["login"], time.time() + hours * 3600, time.time(), via,
                                                _cred(u["pass_hash"]) if by_pass else None))
        return {"session": tok, "hours": hours, "user": me(u, perms, self._clinic())}

    def pull(self, u, perms, body):
        m = me(u, perms, self._clinic())  # 3.27: everyone pulls — without the stock only their own marks and tasks
        from stock_cloud import TABLES
        try:  # 3.29: the person's own days, worked out now (without the internet the cloud's sync does not run)
            import timesheet
            timesheet.publish_days(self.db, logins=[u["login"]])
        except Exception as e:  # noqa: BLE001 — the days are not worth the pull
            log.warning("shift days: %s", e)
        replica.stamp(self.db, config.node_id())
        try:
            since = int(body.get("since") or 0)
        except (TypeError, ValueError):
            since = 0
        q = ",".join("?" * len(TABLES))
        rows = self.db.q(f"SELECT tbl, k, seq, base FROM sync_rows WHERE seq>? AND tbl IN ({q}) ORDER BY seq LIMIT ?",
                         (since, *TABLES, PULL_LIMIT))
        all_ = bool(perms & {"stock_edit", "stock_approve", "stock_control", "stock_control_all"})  # 3.30: + control
        out = []
        for r in rows:
            t = r["tbl"]
            if t == SHIFT_T or t in OWN_T:  # 3.26: one's own marks of arrival only; 3.29: one's own days and ticks
                row = json.loads(r["base"]) if r["base"] else None
                if row is None or str(row.get("login") or "").lower() == str(u["login"]).lower():
                    out.append({"t": t, "k": r["k"], "row": row, "seq": r["seq"]})
                continue
            if t == KB_P or t in KB_T:  # 3.34: the lessons; one's own progress of them
                if not m["can"]["kb"]:
                    continue
                row = json.loads(r["base"]) if r["base"] else None
                if t == KB_P and row is not None and str(row.get("login") or "").lower() != str(u["login"]).lower():
                    continue
                out.append({"t": t, "k": r["k"], "row": row, "seq": r["seq"]})
                continue
            if t == TASK_T:  # 3.27: given to them or set by them; every task with the right to set them
                row = json.loads(r["base"]) if r["base"] else None
                mine = str(u["login"]).lower()
                if row is None or "tasks_assign" in perms or mine in (str(row.get("assignee") or "").lower(),
                                                                     str(row.get("created_by") or "").lower()):
                    out.append({"t": t, "k": r["k"], "row": row, "seq": r["seq"]})
                continue
            if not ((m["can"]["stock"] and t in STOCK_T) or (m["can"]["equipment"] and t in EQUIP_T)):
                continue
            if t == "stock_settings" and not boss_sees(perms, r["k"]):  # 3.30: the figures of the управляющий and the director
                continue
            row = replica.hide(t, json.loads(r["base"])) if r["base"] else None
            if t in ("stock_requests", "stock_approvals") and not all_ and row and row.get("created_by") != u["login"]:
                continue
            if t == "equipment" and row and not m["can"]["money"]:
                row = {k: v for k, v in row.items() if k not in EQ_MONEY}
            if t == "stock_settings" and row and not m["can"]["money"] and setting_key(r["k"]) == "boss:norms":
                row = norms_no_money(row)  # 3.31: the doctor's copy
            out.append({"t": t, "k": r["k"], "row": row, "seq": r["seq"]})
        nxt = rows[-1]["seq"] if rows else since
        return {"rows": out, "next": nxt, "more": len(rows) >= PULL_LIMIT, "user": m}

    # -------------------------------------------------------- operations --
    def op(self, u, perms, d, f, ip):
        oid = str(f.get("op") or "")
        if not (8 <= len(oid) <= 80) or not all(ch.isalnum() or ch in "_-" for ch in oid) or not oid.isascii():
            raise PhoneError("Неверная операция")
        kind = str(f.get("kind") or "")
        if kind not in OPS:
            raise PhoneError("Неизвестная операция")
        with self._lock:  # claimed first: two copies sent at once (a repeat while the first runs) run once
            with self.db.tx() as c:
                got = c.execute("INSERT OR IGNORE INTO phone_local_ops(op, login, kind, result, at) VALUES(?,?,?,NULL,?)",
                                (oid, u["login"], kind, time.time())).rowcount
        if not got:
            r = self.db.one("SELECT result, at FROM phone_local_ops WHERE op=?", (oid,))
            if r and r["result"]:
                return {**json.loads(r["result"]), "repeated": True}
            if not r or time.time() - (r["at"] or 0) < OP_WAIT:
                raise PhoneError("Операция ещё выполняется — повторю позже", 503)
            raise PhoneError("Операция не завершилась — проверьте данные и сделайте её заново", 409)
        try:
            res = self._run(u, perms, kind, f, oid, ip)
        except BaseException:
            with self.db.tx() as c:
                c.execute("DELETE FROM phone_local_ops WHERE op=? AND result IS NULL", (oid,))
            raise
        with self.db.tx() as c:
            c.execute("UPDATE phone_local_ops SET result=? WHERE op=?", (json.dumps(res, ensure_ascii=False, default=str), oid))
        return res

    def _run(self, u, perms, kind, f, oid, ip):
        from auth import AUDITED, METHOD_PERMS, Auth, AuthError, request_scope, set_current_user
        need, method, fn = OPS[kind]
        if need and not perms & set(need):  # (None: anyone signed in — «Сделано» of one's own task)
            raise PhoneError("У вашей должности нет на это права", 403)
        want = METHOD_PERMS.get(method)
        if want is not None and want != "*":
            wants = want if isinstance(want, tuple) else (want,)
            if not set(Auth.effective_perms(u)) & set(wants):
                raise PhoneError("Недостаточно прав для этого действия. Обратитесь к директору.", 403)
        set_current_user(u)
        try:
            with request_scope(ip):
                res = fn(self, f, oid, u)
        except AuthError as e:
            raise PhoneError(str(e), e.code) from None
        finally:
            set_current_user(None)
        if method in AUDITED:
            from server import _brief
            self.auth.log(u, AUDITED[method] + " (телефон)", _brief([{k: v for k, v in f.items() if k not in ("data", "op")}]), ip)
        return res

    # each: what the phone sends (the format of the cloud's opXxx) → the program's own method
    def _shift(self, f, oid, u):
        """3.26 «Я на месте» / «Ухожу»: the row the cloud would make, put into this computer's timesheet at once.
        3.29: «Перерыв» / «Закончить перерыв» (break / back) and a tick of the shift's checklist (check)."""
        import timesheet
        from datetime import datetime
        at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if f.get("what") == "check":
            timesheet.publish_days(self.db, logins=[u["login"]])  # (today's list, if the cloud's sync has not run yet)
            try:
                r = timesheet.check_item(self.db, str(u["login"]).lower(), str(f.get("item") or "")[:20], bool(f.get("done")), at)
            except ValueError as e:
                raise PhoneError(str(e)) from None
            return {**r, "message": "Отмечено" if r["done"] else "Отметка снята"}
        kind = str(f.get("what") or "") if f.get("what") in timesheet.KINDS else ""
        if not kind:
            raise PhoneError("Неизвестная отметка")
        lid = str(f.get("location_id") or "")[:60]
        if lid and not self.db.one("SELECT 1 AS x FROM stock_locations WHERE id=? AND active=1", (lid,)):
            raise PhoneError("Кабинет не найден")
        try:
            r = timesheet.phone_mark(self.db, str(u["login"]).lower(), kind, at, lid, oid)
        except ValueError as e:
            raise PhoneError(str(e)) from None
        return {"kind": r["kind"], "at": r["at"], "message": MARK_MSG.get(r["kind"], "Отмечено в ") + r["at"][11:16]}

    def _task_done(self, f, oid, u):
        """3.27 «Сделано»: the program's own rule — only the one the task was given to."""
        try:
            t = self.api.task_done(str(f.get("id") or "")[:100])
        except ValueError as e:
            raise PhoneError(str(e), 404 if "не найдена" in str(e) else 400) from None
        return {"id": t["id"], "done_at": t["done_at"], "message": "Отмечено: сделано"}

    def _kb_progress(self, f, oid, u):
        """3.34: where one stopped in a lesson (every few seconds of playing, on a pause and at the end)."""
        try:
            p = self.api.kb_progress(str(f.get("version") or "")[:80], f.get("pos"), f.get("dur") or 0, bool(f.get("ended")))
        except ValueError as e:
            raise PhoneError(str(e), 404 if "не найдена" in str(e) else 400) from None
        return {**p, "message": ""}

    def _task_add(self, f, oid, u):
        try:
            t = self.api.task_add({**{k: f.get(k) for k in ("assignee", "title", "details", "due")}, "id": "ST-" + oid})
        except ValueError as e:
            raise PhoneError(str(e)) from None
        return {"id": t["id"], "message": f"Задача поставлена: {t['assignee_name']}"}

    def _receive(self, f, oid, u):
        did = self.api.stock_receive({k: f.get(k) for k in ("lines", "date", "location_id", "supplier_id", "number", "comment",
                                                            "nodoc") if k in f})
        return {"doc_id": did, "message": "Поставка принята"}

    def _use(self, f, oid, u):
        form = {k: f.get(k) for k in ("lines", "location_id", "reason", "comment", "date", "time") if k in f}
        form["kind"] = "writeoff" if f.get("what") == "writeoff" else "consume"
        r = self.api.stock_use(form)
        done = (r or {}).get("status") == "done"
        return {"id": (r or {}).get("id"), "status": (r or {}).get("status"),
                "message": "Списано" if done else "Отправлено на согласование — со склада спишется после проверки менеджера"}

    def _decide(self, f, oid, u):
        r = self.api.stock_approval_decide(f.get("id"), f.get("action"), f.get("answer") or "")
        return {"id": (r or {}).get("id") or f.get("id"), "message": decided((r or {}).get("kind"), f.get("action"))}

    def _pass(self, f, oid, u):
        r = self.api.stock_approval_pass(f.get("id"))
        return {"id": (r or {}).get("id") or f.get("id"), "message": "Передано директору"}

    def _approval_cancel(self, f, oid, u):
        self.api.stock_approval_cancel(f.get("id"))
        return {"id": f.get("id"), "message": "Отменено"}

    def _request(self, f, oid, u):
        r = self.api.stock_request_save({**{k: f.get(k) for k in ("lines", "location_id", "need_date", "priority", "comment")
                                            if k in f}, "send": 1})
        n = (r or {}).get("number") or ""
        return {"id": (r or {}).get("id"), "number": n, "message": f"Заявка № {n} отправлена" if n else "Заявка отправлена"}

    def _request_status(self, f, oid, u):
        k = f.get("kind")
        if k == "request_accept":
            self.api.stock_request_accept(f.get("id"))
            return {"id": f.get("id"), "message": "Заявка принята"}
        if k == "request_reject":
            self.api.stock_request_reject(f.get("id"), f.get("answer") or "")
            return {"id": f.get("id"), "message": "Заявка отклонена"}
        self.api.stock_request_cancel(f.get("id"))
        return {"id": f.get("id"), "message": "Заявка отменена"}

    def _transfer(self, f, oid, u):
        did = self.api.stock_transfer({k: f.get(k) for k in ("from_id", "to_id", "lines", "date", "comment", "request_ids") if k in f})
        return {"doc_id": did, "message": "Перемещено"}

    def _equipment_set(self, f, oid, u):
        if f.get("status") == "written_off":
            raise PhoneError("Выбытие оформляется в программе на компьютере")
        self.api.equipment_set({k: f.get(k) for k in ("id", "location_id", "location", "condition", "status", "text") if k in f})
        return {"id": f.get("id"), "message": "Сохранено"}

    def _equipment_inventory(self, f, oid, u):
        self.api.equipment_inventory({k: f.get(k) for k in ("id", "found", "location_id", "location", "condition", "comment",
                                                            "date") if k in f})
        return {"id": f.get("id"), "message": "Инвентаризация записана"}

    def _equipment_event(self, f, oid, u):
        ev = f.get("event") if f.get("event") in ("service", "repair", "note") else "note"
        b = {"equipment_id": f.get("id"), "kind": ev, "text": f.get("text") or "", "cost": f.get("cost") or 0,
             "date": f.get("date") or "", "back_in_use": bool(f.get("back_in_use"))}
        if f.get("next_service") is not None:
            b["next_service"] = f.get("next_service")
        self.api.equipment_event(b)
        return {"id": f.get("id"), "message": "Записано"}

    def _barcode(self, f, oid, u):
        mid, bar = str(f.get("id") or "")[:60], str(f.get("barcode") or "").strip()[:60]
        if not bar:
            raise PhoneError("Отсканируйте штрихкод")
        if not self.db.one("SELECT 1 AS x FROM materials WHERE id=?", (mid,)):
            raise PhoneError("Материал не найден", 404)
        dup = self.db.one("SELECT name FROM materials WHERE barcode=? AND id<>? AND COALESCE(active,1)=1", (bar, mid))
        if dup:
            raise PhoneError(f"Штрихкод {bar} уже указан у материала «{dup['name']}»")
        with self.db.tx() as c:
            c.execute("UPDATE materials SET barcode=? WHERE id=?", (bar, mid))
        return {"id": mid, "message": "Штрихкод привязан"}

    def _photo_bytes(self, f) -> bytes:
        raw = "".join(str(f.get("data") or "").split())
        if raw.startswith("data:"):
            raw = raw.split(",", 1)[-1]
        if not raw:
            raise PhoneError("Нет снимка — сфотографируйте ещё раз")
        if len(raw) > 4_100_000:
            raise PhoneError("Снимок больше 3 МБ — сфотографируйте ещё раз", 413)
        try:
            return base64.b64decode(raw, validate=False)
        except ValueError:
            raise PhoneError("Снимок повреждён — сфотографируйте ещё раз") from None

    def _photo_note(self, f, u):
        from stock_cloud import photo_note
        at = str(f.get("taken_at") or "").replace("T", " ")[:19]
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        return photo_note({"taken_name": u["name"], "taken_by": u["login"], "taken_role": u["role_title"],
                           "taken_at": at if len(at) >= 16 and at <= now else now})

    def _equipment_photo(self, f, oid, u):
        e = self.db.one("SELECT id, status, inv_number FROM equipment WHERE id=?", (str(f.get("id") or ""),))
        if not e:
            raise PhoneError("Оборудование не найдено", 404)
        if e["status"] == "written_off":
            raise PhoneError("Оборудование выбыло — изменить его нельзя")
        data = self._photo_bytes(f)
        ph = self.api._files.add_stock_photo(f"Фото с телефона {e['inv_number'] or ''}".strip() + ".jpg", data, u["name"])
        self.api._stock.equipment_photo_add(e["id"], ph["id"], "Фото с телефона", u["name"], doc_id="EDP-" + oid,
                                            note=self._photo_note(f, u))
        return {"id": e["id"], "photo": oid, "message": "Фото в карточке на компьютере клиники"}

    def _material_new(self, f, oid, u):
        """3.32 «Новый материал по фото»: the card as «Новая карточка» makes it (the next number «МТ-…»); the photo read for it
        becomes its photo; `qty` — the package in hand received at once (the main stock, with its lot and «годен до»)."""
        try:
            q = float(str(f.get("qty") or 0).replace(",", ".").strip() or 0)
        except ValueError:
            raise PhoneError("Количество: введите число") from None
        if q < 0:
            raise PhoneError("Количество не может быть меньше нуля")
        if q > 0:
            from stock import _day
            _day(f.get("expires"))  # a wrong date stops it before the card is made
        rid = str(f.get("recog") or "")
        fp = self._recog_file(self._recog_id(rid)) if rid else None
        data = fp.read_bytes() if fp and fp.exists() else (self._photo_bytes(f) if f.get("data") else b"")
        form = {k: f.get(k) for k in ("name", "unit", "category", "manufacturer", "description", "form", "barcode", "shelf_life",
                                      "storage") if f.get(k) is not None}
        # the picture is stored first: one that is no picture stops it before the card is made
        ph = self.api._files.add_stock_photo("Фото с телефона.jpg", data, u["name"]) if data else None
        mid = self.api.save_material(form)
        m = self.db.one("SELECT id, number FROM materials WHERE id=?", (mid,))
        photo = ""
        if ph:
            self.api._stock.material_doc_add(mid, "photo", self._photo_note(f, u), ph["id"], u["name"], doc_id="MDP-" + oid)
            photo = oid
            if fp:
                fp.unlink(missing_ok=True)
                self._recog.pop(rid, None)
        doc = ""
        if q > 0:
            doc = self.api.stock_receive({"lines": [{"material_id": mid, "qty": q, "lot": f.get("lot"), "expires": f.get("expires")}],
                                          "comment": "Первая поставка нового материала"})
        return {"id": mid, "number": m["number"], "photo": photo, "doc_id": doc or "",
                "message": f"Материал {m['number']} добавлен" + (" и принят на склад" if doc else "")}

    # 3.33 «Инструменты»: «Сломан или затупился», «Отправить на стерилизацию», «Не хватает инструмента»
    def _ins_writeoff(self, f, oid, u):
        b = {"id": str(f.get("id") or "")[:80], "qty": f.get("qty") or 1, "reason": str(f.get("reason") or "Сломан или затупился")[:300]}
        if f.get("from") not in (None, ""):
            b["from"] = str(f.get("from"))[:80]
        e = self.api.instrument_writeoff(b)
        n = int(b["qty"]) if str(b["qty"]).isdigit() else 1
        return {"id": b["id"], "total": (e or {}).get("total"), "message": f"Списано {n} {(e or {}).get('unit') or 'шт'}"}

    def _set_mark(self, f, oid, u):
        st = str(f.get("state") or "")
        if st not in ("processing", "in_use", "defect"):
            raise PhoneError("Неизвестное состояние набора")
        self.api.instrument_set_mark(str(f.get("id") or "")[:80], st, str(f.get("note") or "")[:200])
        return {"id": f.get("id"), "state": st, "message": SET_MSG[st]}

    def _set_missing(self, f, oid, u):
        note = " ".join(str(f.get("note") or "").split())[:300]
        if not note:
            raise PhoneError("Напишите, какого инструмента не хватает")
        self.api._ins.set_note_missing(str(f.get("id") or "")[:80], note, self.api._who())
        return {"id": f.get("id"), "message": "Записано в историю набора — менеджер склада увидит"}

    def _material_photo(self, f, oid, u):
        m = self.db.one("SELECT id, number, code FROM materials WHERE id=? AND COALESCE(active,1)=1", (str(f.get("id") or ""),))
        if not m:
            raise PhoneError("Материал не найден или убран из справочника", 404)
        data = self._photo_bytes(f)
        ph = self.api._files.add_stock_photo(f"Фото с телефона {m['number'] or m['code'] or ''}".strip() + ".jpg", data, u["name"])
        self.api._stock.material_doc_add(m["id"], "photo", self._photo_note(f, u), ph["id"], u["name"], doc_id="MDP-" + oid)
        return {"id": m["id"], "photo": oid, "message": "Фото в карточке материала на компьютере клиники"}


SE, SO, SA, EQ = "stock_edit", "stock_ops", "stock_approve", "equipment"
MARK_MSG = {"in": "Смена начата в ", "out": "Смена завершена в ", "break": "Перерыв с ", "back": "Перерыв закончен в "}  # as the cloud
SC, SCA = "stock_control", "stock_control_all"
SET_MSG = {"processing": "Набор отправлен на стерилизацию", "in_use": "Набор в работе", "defect": "Набор отмечен: брак"}  # as the cloud


def decided(kind, action) -> str:
    """The answer of «decide» — the same words as the cloud's (cloud/stock/functions/stock/index.ts opDecide)."""
    if action == "reject":
        return "Отклонено"
    if action == "recount":
        return "Отправлено на пересчёт"
    return {"purchase": "Закупка согласована — заказ записан", "shortage": "Недостача утверждена и списана"}.get(kind, "Согласовано и списано")
OPS = {  # kind: (the rights of the cloud's need(), the Api method whose METHOD_PERMS apply too, how)
    "receive": ((SE, SO), "stock_receive", PhoneLan._receive),
    "use": ((SE, SO, SR), "stock_use", PhoneLan._use),  # 3.31: SR — the doctor's (a write-off of his waits, as the nurse's)
    "decide": ((SA, SC, SCA), "stock_approval_decide", PhoneLan._decide),  # 3.30: the kind decides who (stock_flow)
    "pass": ((SC, SCA), "stock_approval_pass", PhoneLan._pass),           # 3.30 «Передать директору»
    "approval_cancel": ((SE, SO, SA, SR), "stock_approval_cancel", PhoneLan._approval_cancel),
    "request": ((SE, SO, SR), "stock_request_save", PhoneLan._request),
    "request_accept": ((SE, SA), "stock_request_accept", PhoneLan._request_status),
    "request_reject": ((SE, SA), "stock_request_reject", PhoneLan._request_status),
    "request_cancel": ((SE, SO, SA, SR), "stock_request_cancel", PhoneLan._request_status),
    "transfer": ((SE, SO), "stock_transfer", PhoneLan._transfer),
    "equipment_set": ((EQ,), "equipment_set", PhoneLan._equipment_set),
    "equipment_inventory": ((EQ,), "equipment_inventory", PhoneLan._equipment_inventory),
    "equipment_event": ((EQ,), "equipment_event", PhoneLan._equipment_event),
    "barcode": ((SE,), "material_set", PhoneLan._barcode),
    "equipment_photo": ((EQ,), "equipment_photo_add", PhoneLan._equipment_photo),
    "material_photo": ((SE, SO), "material_doc_add", PhoneLan._material_photo),
    "material_new": ((SE,), "save_material", PhoneLan._material_new),  # 3.32 «Новый материал по фото»
    "shift": (("stock_view", SE, SO, SA, EQ), None, PhoneLan._shift),  # 3.26: anyone who signs in on a phone
    "task_done": (None, "task_done", PhoneLan._task_done),           # 3.27: anyone — their own task (checked in StaffTasks)
    "task_add": (("tasks_assign",), "task_add", PhoneLan._task_add),
    # 3.33 «Инструменты»
    "instrument_writeoff": ((EQ,), "instrument_writeoff", PhoneLan._ins_writeoff),
    "set_mark": ((EQ, "sterilization"), "instrument_set_mark", PhoneLan._set_mark),
    "set_missing": ((EQ, "sterilization"), "instrument_set_mark", PhoneLan._set_missing),
    "kb_progress": (tuple(sorted(KB_ANY)), "kb_progress", PhoneLan._kb_progress),  # 3.34 «База знаний»
}
