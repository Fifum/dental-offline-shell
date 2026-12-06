"""3.13: the cloud of the stock — the stock and the equipment of the clinic for the phones of the staff.

A laptop connected with the clinic's code (Склад → «Телефон и облако склада») sends the rows of its stock and equipment
tables to the cloud of the stock (Supabase, edge function «stock», see cloud/stock) with the same versions as between the
computers of the clinic (replica.py) and takes what the phones and the other laptops changed there. Patients never go
there: `patient_id` of stock moves and write-offs is left out (replica.HIDDEN) and put back from this computer's copy when
a row comes back. Unlike the main cloud (cloud.py) the rows are not encrypted end to end: the cloud checks the rights of a
phone and does stock operations itself, so it has to read them. What it keeps: materials, suppliers, places, documents,
moves, lots, equipment and its documents, requests and write-offs waiting for approval — no patients, no money of
patients. `sync_rows.sver` = the version the cloud of the stock has, so it gets only what it does not have yet.

The staff who may sign in on a phone: active employees with a personal PIN of the stock app (users.phone_pin_hash, only its
hash goes) and a right of the stock; the cloud checks every operation against their rights.

3.16: photos of equipment taken on a phone wait in the cloud (a private bucket) until a laptop syncs: it takes each one into
the gallery of its card (the first photo of a card becomes the main one), with who took it and when in the card's history,
sends the new gallery rows up and then tells the cloud to forget the photo.

3.18.2: no code to type. A laptop connects by a secret of its clinic made from the key of the clinic network (every computer
of one clinic has that key, cloud.clinic_key; the secret is an HMAC of it, the key itself never leaves): the cloud finds the
clinic another computer made, or — when the director opens «Телефон» — makes a new one. So the tab shows the QR for the phones
at once, and the other computers of the clinic join the same clinic by themselves (the worker asks every few hours). A computer
that is not in the clinic's network joins by a code a connected one makes («Код для другого компьютера», a day). A demo
program has a demo clinic of its own (a random secret of this computer): the test stock never meets the real one, and the
demo connection ends when the program leaves the demo. The provider's DDS-… codes keep working.

3.18.3: «Подключить мой телефон». The employee signed in at the computer gets a one-time QR of their own (15 minutes, `pair`):
the camera of the phone opens it, the person makes up a PIN of their own there, and the phone is bound to them — later it opens
by that PIN alone. So everyone active with a right of the stock goes to the cloud with their rights, with or without a PIN made
at the computer (the old way: the clinic's QR, «Кто вы?», that PIN). A PIN reset by the director (users.phone_pin_at = the time
of the reset), a dismissal or the rights taken away disconnect the bound phones in the cloud. The staff go up right after a
change (the server wakes the worker), not only with the minute's sync.

3.25: the phone is the workplace of every employee, not only of the stock. Everyone active goes to the cloud with every right
of their position (auth.PERM_KEYS through Auth.effective_perms, positions the director changed included) and the hash of the
password of the program (the same PBKDF2 as the PINs), so a phone signs in by the PIN or by the login and password of the
computer; the cloud gives the rows of the stock only to the rights of the stock, as before. The list is `v` 3: «active» says
who may sign in (a dismissal or a block closes the person and disconnects their phones); an older laptop's list (`v` 2, the
stock's rights only) no longer changes a person a laptop 3.25 has sent. A password changed or reset at the computer and the
rights of a position changed go up at once (the server wakes the worker).

3.19: the phones on the clinic's Wi-Fi without the internet (phone_lan.py). With every sync this computer takes the list of the
phones of the clinic (/v1/phones: the hashes of their tokens and of their own PINs) for its own copy, and says where it answers
the phones on the Wi-Fi (the replicated setting of the stock `lan:<node>`: the cloud app shows «Склад через Wi-Fi клиники»).
Photos of materials from the phones come into the photos of the card (material_docs «MDP-<id>»), as those of equipment do.

3.26: the nurse's phone. «Я на месте» / «Ухожу» come down as rows of `shift_marks`, and every computer puts them into its
timesheet (timesheet.apply_phone_marks). The computer that talks to Dentist Plus (dp_main «main» or «solo») puts the doctors'
hours of today and tomorrow by chair into the replicated setting of the stock `doc_hours` — the chair, the doctor, the hours,
nothing of the patients — so the phone shows «Сейчас врач» of the nurse's cabinet (stock_locations.chair).

3.27: «Задачи». The rows of `staff_tasks` travel here too: the phone of every employee pulls the tasks given to them or set by
them (with the right «Задачи сотрудникам: ставить» — every task of the clinic), marks its own done (`task_done`) and, with that
right, sets one (`task_add`); the computers get those rows back by the ordinary pull.

3.29: «Моя смена». After every sync this computer writes `shift_days` (timesheet.publish_days: each employee's plan, arrival,
leaving, break and status by day, and the shift's checklist of their position) — only the rows that changed; a phone pulls its
own. «Перерыв» comes as `shift_marks` «break» / «back», the ticks of the checklist as `shift_checks`.

3.30: the управляющий's and the director's phones. The computer that talks to Dentist Plus (as for `doc_hours`) puts into the
replicated settings of the stock `staff_now` (today: how many are in the clinic of how many the timesheet has — two numbers),
`boss:month` (the materials by doctor and the cost of the services made this month) and `boss:norms` (what each service
takes); the cloud and the clinic's Wi-Fi give the settings `boss:*` to the people with the rights of control only. Purchases
approved on a phone come down as rows of `stock_orders`, which the cloud writes itself.

3.33: «Инструменты». `instrument_moves` travel too (how many instruments are where). A phone writes an instrument off
(«Сломан или затупился»), sends a set to the sterilization or says an instrument of a set is missing: the cloud writes the rows
the program writes (the move, the card's total, the set's state, the line of the history) and they come down with the pull, as
every other operation of a phone. The videos and instructions of the cards («Как обрабатывать») are files of this computer:
`_media` puts a 480 px copy of each video (media.compress LOW) and each PDF into the private bucket of the cloud by a signed
upload URL, a couple of them a sync, so a phone outside the clinic can open them; the copy of a deleted document is removed.
What the cloud has is remembered here (sync_state «scloud_media»), so a quiet sync asks nothing.

3.34 «База знаний»: the videos are lessons now. The cloud keeps only what a phone outside the clinic may open — the published
video of a lesson marked «Вне клиники» (480 px), the PDFs of the published lessons and the cards' own instructions; every other
copy is removed (the 3.33 videos of the cards too: they became lessons, open outside as they were). The clinic's room is
measured by the cloud (`kb_usage`: /v1/media_usage — the videos, PDFs and photos waiting, against the limit) and asked before
every upload. The kb tables travel (KB_TABLES) so the phones list the lessons; progress of a phone comes back as a row of
kb_progress (op «kb_progress»). The outside storage is this bucket now; Google Drive takes its place in the next release.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import logging
import os
import secrets
import socket
import threading
import time

import config
import replica

log = logging.getLogger("stock_cloud")

DEFAULT_URL = "https://jdqlcvmcfqtvzuymxhgg.supabase.co/functions/v1/stock"
PHONE_URL = config.PHONE_URL
TABLES = ("materials", "suppliers", "stock_locations", "stock_docs", "stock_moves", "stock_lots", "stock_settings",
          "equipment", "equipment_events", "equipment_docs", "stock_requests", "stock_approvals", "material_docs",
          "shift_marks",  # 3.26: «Я на месте» / «Ухожу» of the phones
          "staff_tasks",  # 3.27: «Задачи» — a phone sees its own and the ones its person set (every one with tasks_assign)
          "shift_days", "shift_checks",  # 3.29: «Моя смена» — each phone sees only its own person's days and ticks
          "stock_orders",  # 3.30: the order of a purchase approved on a phone is written by the cloud (no phone pulls them)
          "instrument_moves",  # 3.33: «Инструменты» — where the instruments are; a phone writes one off («Сломан или затупился»)
          "kb_lessons", "kb_versions", "kb_links", "kb_progress")  # 3.34 «База знаний»: the lessons for the phones
KB_TABLES = ("kb_lessons", "kb_versions", "kb_links")  # 3.34: who may see the lessons pulls them (kb_progress: one's own)
PHONE_PERMS = ("stock_view", "stock_ops", "stock_edit", "stock_approve", "equipment", "accounting")  # what the phone's `can` reads
STOCK_RIGHTS = {"stock_view", "stock_ops", "stock_edit", "stock_approve", "equipment"}
STAFF_V = 3            # 3.25: the list of the staff — everyone active, every right, the password's hash
INTERVAL = 60          # seconds between syncs
STATUS_EVERY = 600     # the clinic's status (phone code, devices) and the staff at least this often
PUSH_LIMIT = 400
TIMEOUT = 25
PHOTO_BATCH = 10       # photos of equipment taken from the cloud in one sync
RECOG_POLL = 4         # 3.32: while a phone has «Новый материал» open, a photo of a package is looked for this often
RECOG_MAX = 15 * 60    # … and at most this long after the cloud last said a phone has it open
RECOG_LATE = 10        # seconds a laptop without the AI leaves a photo to one with it
AUTO_EVERY = 6 * 3600  # 3.18.2: a computer not connected yet asks this often whether its clinic has a cloud of the stock
MEDIA_BATCH = 2               # 3.33: videos and instructions sent to the cloud in one sync (a video is made small first)
MEDIA_MAX = 20 * 1024 * 1024  # the bucket «dd-media» takes a file this big at most
MEDIA_CHECK = 24 * 3600       # what the cloud has is asked again this often (a copy the cloud lost is sent again)
MEDIA_PAUSE = 30 * 60         # a cloud that refused to answer (before 3.33, or without the bucket yet) is asked again this later
MEDIA_RETRY = 10 * 60         # a file that failed waits this long, twice as long after each failure …
MEDIA_RETRY_MAX = 24 * 3600   # … a day at most
MEDIA_TIMEOUT = 120           # seconds of silence while a file goes up
MEDIA_MIME = {"video/mp4": "mp4", "application/pdf": "pdf"}
USAGE_TTL = 60                # 3.34: what the clinic's files take in the cloud is asked again this often
SECRET_INFO = b"dd-stock-cloud-v1"


def photo_note(p: dict) -> str:
    """The line of the card's history for a photo from a phone: who took it (and the position) and when."""
    who = (p.get("taken_name") or p.get("taken_by") or "сотрудник").strip()
    role = (p.get("taken_role") or "").strip()
    at = str(p.get("taken_at") or "")
    when = f"{at[8:10]}.{at[5:7]}.{at[:4]} {at[11:16]}".strip() if len(at) >= 10 and at[4] == "-" else ""
    return f"Фото с телефона: снял(а) {who}" + (f" ({role})" if role else "") + (f", {when}" if when else "")


class StockCloudError(Exception):
    def __init__(self, message, code=0):
        super().__init__(message)
        self.code = code


class Http:
    def __init__(self, url, token=""):
        import requests
        self.url, self.token, self.s = url.rstrip("/"), token, requests.Session()

    def post(self, path, body=None):
        import requests
        h = {"X-DD-Token": self.token} if self.token else {}
        try:
            r = self.s.post(self.url + path, json=body or {}, headers=h, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise StockCloudError("Нет связи с облаком склада", -1) from e
        if r.status_code >= 400:
            try:
                msg = r.json().get("error")
            except ValueError:
                msg = ""
            raise StockCloudError(msg or f"Облако склада ответило ошибкой {r.status_code}", r.status_code)
        return r.json()


class Store:
    """Where the connection is kept: the settings of the program (the token and the secrets encrypted with DPAPI).
    3.18.2: `demo` — the connection was made in the demo (a demo clinic); `off` — the director disconnected this computer, it
    does not connect by itself again; `demo_key` / `own_key` — this computer's own secret for its demo clinic / when it has no
    key of a clinic network."""

    SECRET = ("token", "demo_key", "own_key")

    def load(self) -> dict:
        s = config.load_settings()
        return {"url": s.get("stock_cloud_url") or "", "token": config.unprotect(s.get("stock_cloud_token") or ""),
                "device": s.get("stock_cloud_device") or "", "tenant": s.get("stock_cloud_tenant") or "",
                "name": s.get("stock_cloud_name") or "", "last_tenant": s.get("stock_cloud_last_tenant") or "",
                "demo": bool(s.get("stock_cloud_demo")), "off": bool(s.get("stock_cloud_off")),
                "demo_key": config.unprotect(s.get("stock_cloud_demo_key") or ""),
                "own_key": config.unprotect(s.get("stock_cloud_own_key") or "")}

    def save(self, d: dict):
        out = {}
        for k, v in d.items():
            out["stock_cloud_" + k] = config.protect(v) if k in self.SECRET and v else v
        config.save_settings(out)


def short_name(name: str) -> str:
    """«Иванов Андрей Петрович» → «Иванов А. П.» (the initials held together, so a phone never breaks them)."""
    w = str(name or "").split()
    if len(w) < 2:
        return str(name or "").strip()
    return w[0] + " " + " ".join(x[0].upper() + "." for x in w[1:3] if x)


def doctor_hours(db, today=None) -> dict:
    """{"days": {date: [{"chair", "doctor", "from", "to", "login"}]}} of today and tomorrow from dp_schedule: the chair by its
    title in Dentist Plus (meta dp_chairs — as the cabinets name it, stock_locations.chair); a shift without a chair is left
    out. 3.31: `login` — the doctor's own login in the program (users.doctor_id), so his phone finds his hours; hours only,
    never a patient."""
    import datetime as _dt
    d0 = today or _dt.date.today()
    days = [d0.isoformat(), (d0 + _dt.timedelta(days=1)).isoformat()]
    try:
        chairs = {str(x.get("id")): str(x.get("title") or x.get("name") or "").strip()
                  for x in json.loads(db.meta_get("dp_chairs") or "[]") if isinstance(x, dict)}
    except (ValueError, TypeError):
        chairs = {}
    names = {str(r["id"]): r["name"] or "" for r in db.q("SELECT id, name FROM doctors")}
    logins = {}
    try:
        for u in db.q("SELECT login, doctor_id FROM users WHERE status='active' AND doctor_id IS NOT NULL AND doctor_id<>'' "
                      "ORDER BY login"):
            logins.setdefault(str(u["doctor_id"]), str(u["login"] or "").lower())
    except Exception:  # noqa: BLE001 — no users table (old tests)
        pass
    out = {d: [] for d in days}
    for r in db.q("SELECT doctor_id, day, chair_id, time_from, time_to FROM dp_schedule WHERE day IN (?, ?) "
                  "ORDER BY day, time_from, doctor_id", days):
        chair = chairs.get(str(r["chair_id"] or ""), "")
        if not chair or not names.get(str(r["doctor_id"])):
            continue
        e = {"chair": chair, "doctor": short_name(names[str(r["doctor_id"])]),
             "from": str(r["time_from"] or "")[:5], "to": str(r["time_to"] or "")[:5]}
        if logins.get(str(r["doctor_id"])):
            e["login"] = logins[str(r["doctor_id"])]
        out[r["day"]].append(e)
    return {"days": out}


BOSS_EVERY = 600  # 3.30: the month's figures for the управляющий and the director: every 10 minutes at most


def staff_now(db, today=None) -> dict | None:
    """3.30: «В клинике 9 из 11 человек» — today: who came and has not left, of everyone the schedule has today and whoever
    came without a shift. Two numbers, no names; None when the timesheet has no tables yet."""
    import datetime as _dt
    d = (today or _dt.date.today()).isoformat()
    try:
        import staffref
        import timesheet
        idx = staffref.Index(db)
        plan = {timesheet.local(db, r["person"], idx) for r in db.q("SELECT person FROM work_shifts WHERE date=?", (d,))}
        came, inside = set(), set()
        for r in db.q('SELECT person, came, "left" FROM time_marks WHERE date=?', (d,)):
            if r["came"]:
                p = timesheet.local(db, r["person"], idx)
                came.add(p)
                if not r["left"]:
                    inside.add(p)
    except Exception as e:  # noqa: BLE001
        log.info("staff now: %s", e)
        return None
    return {"date": d, "in": len(inside), "of": len(plan | came)}


def cab_now(db, today=None) -> dict | None:
    """3.31: who works in which cabinet now — «Медсестра: Ирина С.» on the doctor's phone. From today's marks of the phones
    (shift_marks): whoever has not left, in the cabinet of the last «Начать смену» made with one. Names and positions of the
    staff only; None when there is no table of marks yet."""
    import datetime as _dt
    import auth
    d = (today or _dt.date.today()).isoformat()
    try:
        marks = db.q("SELECT login, kind, location_id FROM shift_marks WHERE date=? ORDER BY at, id", (d,))
        users = {str(u["login"] or "").lower(): u for u in db.q("SELECT login, name, role, position FROM users WHERE status='active'")}
        titles = {k: v["title"] for k, v in auth.roles(db).items()}
    except Exception as e:  # noqa: BLE001
        log.info("cabinets now: %s", e)
        return None
    last, where = {}, {}
    for m in marks:
        who = str(m["login"] or "").lower()
        last[who] = m["kind"]
        if m["kind"] == "in" and m["location_id"]:
            where[who] = m["location_id"]
    locs = {}
    for who, lid in sorted(where.items()):
        u = users.get(who)
        if not u or last.get(who) == "out":
            continue
        locs.setdefault(lid, []).append({"login": who, "name": u["name"] or who,
                                         "title": titles.get(u["role"] or "", u["position"] or "")})
    return {"date": d, "locs": locs}


def clinic_secret(key: bytes) -> str:
    """What the cloud of the stock knows a clinic by: the same on every computer with the key of the clinic network, and
    telling nothing about the key (the key also opens the clinic's main cloud, which the cloud of the stock must never see)."""
    return base64.urlsafe_b64encode(hmac.new(key, SECRET_INFO, hashlib.sha256).digest()).decode().rstrip("=")


def _tz() -> int:
    off = datetime.datetime.now().astimezone().utcoffset()
    return int(off.total_seconds() // 60) if off is not None else 180


class StockCloud:
    def __init__(self, db, store=None, node=None, transport=None, files=None, stock=None, clinic_key=None):
        self.db = db
        self.store = store or Store()
        self.node = node or config.node_id()
        self.transport = transport or Http
        self._files, self._stock = files, stock  # 3.16: the photos of equipment from the phones (the program's own objects)
        self._clinic_key = clinic_key            # 3.18.2: the key of the clinic network (tests give their own)
        replica.install(db)
        self._lock = threading.Lock()
        self.next_auto = 0.0                     # when the worker asks again whether the clinic has a cloud
        self.state = {"last_ok": None, "last_try": None, "error": "", "offline": False, "running": False,
                      "pushed": 0, "pulled": 0, "photos": 0, "photos_waiting": 0}
        self.boss = None                         # 3.30: main.py → {"boss:month": {…}, "boss:norms": {…}} (StockAuto's figures)
        self._boss_at = 0.0
        self.recog_hot = False                   # 3.32: a phone has «Новый материал» open (or a photo of a package waits)
        self._recog_thread = None
        self.recognize = None                    # tests give a stand-in for mat_recog.recognize
        self._media_pause = 0.0                  # 3.33: a cloud that cannot take the videos yet is not asked every minute
        self._usage, self._usage_at = {}, 0.0    # 3.34: the clinic's room in the cloud (kb_usage)
        self._ensure_phone_url(create=False)     # 3.32.1: the build's own address at start, with or without the cloud

    # ------------------------------------------------------------ helpers --
    def _meta(self, k, default=None):
        r = self.db.one("SELECT v FROM sync_state WHERE k=?", (k,))
        return r["v"] if r else default

    def _meta_set(self, k, v):
        with self.db.tx() as c:
            c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES(?, ?)", (k, v))

    def configured(self) -> bool:
        s = self.store.load()
        return bool(s["url"] and s["token"])

    # ---------------------------------------------- 3.18.2: the clinic's secret and the demo --
    @staticmethod
    def demo_mode() -> bool:
        """The program shows the demo stock (DD_STOCK_CLOUD_DEMO: the tests' laptops count as real ones)."""
        return bool(config.load_settings().get("demo")) and not os.environ.get("DD_STOCK_CLOUD_DEMO")

    def _own(self, name) -> str:
        k = self.store.load().get(name) or ""
        if not k:
            k = secrets.token_urlsafe(32)
            self.store.save({name: k})
        return k

    def _network_key(self):
        if self._clinic_key is not None:
            return self._clinic_key() if callable(self._clinic_key) else self._clinic_key
        try:
            import cloud
            return cloud.clinic_key()
        except Exception:  # noqa: BLE001 — no clinic network on this computer
            return None

    def secrets_for(self, demo: bool) -> list:
        """The secrets this computer knows its clinic of the cloud by: the one of the clinic network (or, without a network,
        a random one of this computer); in the demo — a random one of this computer, so a demo clinic is never a real one."""
        if demo:
            return [self._own("demo_key")]
        key = self._network_key()
        return [clinic_secret(key)] if key else [self._own("own_key")]

    @staticmethod
    def _url() -> str:
        return (os.environ.get("DD_STOCK_CLOUD_URL") or DEFAULT_URL).rstrip("/")

    def _hello(self, demo: bool, **body) -> dict:
        s = config.load_settings()
        return {"name": socket.gethostname(), "version": config.VERSION, "tz": _tz(), "demo": demo,
                "keys": self.secrets_for(demo), "clinic": s.get("clinic_name") or "", **body}

    def _mode_ok(self) -> bool:
        """The demo stock and the real one never meet: a connection made in the demo ends when the program leaves it (the
        real stock connects then by itself), and a real connection is not used while the program shows the demo."""
        s = self.store.load()
        if not s["token"] or bool(s.get("demo")) == self.demo_mode():
            return True
        log.info("stock cloud: the %s connection ends — the program is %s the demo now",
                 "demo" if s.get("demo") else "real", "out of" if s.get("demo") else "in")
        self.leave(user=False)
        return False

    def _http(self):
        s = self.store.load()
        return self.transport(s["url"], s["token"])

    def pending(self) -> int:
        try:
            q = ",".join("?" * len(TABLES))
            return self.db.one(f"SELECT COUNT(*) AS n FROM sync_rows WHERE ver IS NOT NULL AND (sver IS NULL OR sver<>ver) "
                               f"AND tbl IN ({q})", TABLES)["n"] + self.db.one(
                f"SELECT COUNT(*) AS n FROM sync_dirty WHERE tbl IN ({q})", TABLES)["n"]
        except Exception:  # noqa: BLE001
            return 0

    def phone_url(self) -> str:
        try:
            r = self.db.one("SELECT v FROM stock_settings WHERE k='phone_url'")
        except Exception:  # noqa: BLE001 — no stock tables yet
            r = None
        return ((r or {}).get("v") or PHONE_URL).rstrip("/")

    def _ensure_phone_url(self, create=True):
        """The address of the phone app, once for the clinic (a replicated setting of the stock). 3.24.7: a build with its own
        domain moves the clinic off the neutral address once — the QR codes, the stickers printed from now on and the links
        then lead there; the old address keeps working for the phones and stickers made before. 3.32.1: that move is made at
        start too (`create=False`), with or without the cloud; a clinic that never connected the cloud and has no address
        keeps its stickers without a link (the text of the item)."""
        try:
            r = self.db.one("SELECT v FROM stock_settings WHERE k='phone_url'")
            if (not r and create) or (r and PHONE_URL != config.DEFAULT_PHONE_URL
                         and str(r.get("v") or "").rstrip("/") == config.DEFAULT_PHONE_URL):
                with self.db.tx() as c:
                    c.execute("INSERT INTO stock_settings(k, v, updated_at) VALUES('phone_url', ?, ?) "
                              "ON CONFLICT(k) DO UPDATE SET v=excluded.v, updated_at=excluded.updated_at",
                              (PHONE_URL, time.strftime("%Y-%m-%d %H:%M:%S")))
        except Exception as e:  # noqa: BLE001
            log.info("phone_url: %s", e)

    # ------------------------------------------------------------ status --
    def status(self):
        self._mode_ok()
        s = self.store.load()
        st = json.loads(self._meta("scloud_status") or "{}")
        devs = st.get("devices") or []
        on = self.configured()
        return {**self.state, "configured": on, "device": s["device"], "tenant": s["tenant"],
                "name": st.get("name") or s["name"], "phone_code": st.get("phone_code") or "", "phone_url": self.phone_url(),
                "laptops": sum(1 for d in devs if d.get("kind") == "laptop"),
                "phones": sum(1 for d in devs if d.get("kind") == "phone"),
                "staff": len(self._staff_list()), "pending": self.pending() if on else 0,
                "demo": bool(s.get("demo")) if on else self.demo_mode(), "off": bool(s.get("off")) and not on,
                "computer": socket.gethostname()}

    def refresh_status(self, h=None):
        h = h or self._http()
        r = h.post("/v1/status", {"version": config.VERSION, "tz": _tz(),
                                  "clinic": config.load_settings().get("clinic_name") or "",
                                  "keys": self.secrets_for(bool(self.store.load().get("demo")))})
        self._meta_set("scloud_status", json.dumps(r, ensure_ascii=False))
        self._meta_set("scloud_status_at", str(int(time.time())))
        return r

    def phone(self):
        """The clinic code for phones and a QR that opens the phone app with it: an https link, so the ordinary camera of a
        phone opens the stock of the clinic, where the employee enters the personal PIN."""
        if not self._mode_ok() or not self.configured():
            raise StockCloudError("Сначала подключите облако склада")
        st = json.loads(self._meta("scloud_status") or "{}")
        if not st.get("phone_code"):
            st = self.refresh_status()
        code = st.get("phone_code") or ""
        url = f"{self.phone_url()}/j#{code}"
        import crm
        return {"code": code, "url": url, "app": self.phone_url(), "qr": crm.qr_data_uri(url), "name": st.get("name") or ""}

    # ----------------------------------------------------------- connect --
    def _connected(self, r: dict, url: str, demo: bool):
        prev = self.store.load()["last_tenant"]
        if prev != r["tenant"]:  # another clinic's cloud (or the first one): it has nothing of ours yet
            with self.db.tx() as c:
                c.execute("UPDATE sync_rows SET sver=NULL")
                c.execute("DELETE FROM sync_state WHERE k LIKE 'scloud_%'")
        self.store.save({"url": url, "token": r["token"], "device": r["device"], "tenant": r["tenant"],
                         "name": r.get("name") or "", "last_tenant": r["tenant"], "demo": bool(demo), "off": False})
        if r.get("phone_code"):  # the QR at once, before the first sync
            st = json.loads(self._meta("scloud_status") or "{}")
            st.update(name=r.get("name") or "", phone_code=r["phone_code"], demo=bool(demo))
            self._meta_set("scloud_status", json.dumps(st, ensure_ascii=False))
        self._meta_set("scloud_status_at", "0")
        self.state.update(error="", offline=False)

    def connect(self, create=True):
        """3.18.2: connects without a code, by the secret of the clinic: to the clinic of the cloud another computer of the
        clinic made, or — `create` — to a new one. {"ok": False, "none": True}: the clinic has no cloud yet."""
        if self.configured() and self._mode_ok():
            return {"ok": True, "already": True}
        demo, url = self.demo_mode(), self._url()
        r = self.transport(url, "").post("/v1/register", self._hello(demo, create=bool(create)))
        if not r.get("tenant"):
            return {"ok": False, "none": True}
        self._connected(r, url, demo)
        log.info("stock cloud: %s %s clinic %s as %s", "made" if r.get("created") else "joined", "demo" if demo else "the",
                 r["tenant"], r["device"])
        return {"ok": True, "created": bool(r.get("created")), "name": r.get("name") or "", "demo": demo}

    def auto(self):
        """The worker: a computer whose clinic another computer has connected joins it by itself. Never makes a clinic,
        never in the demo, never after the director disconnected this computer."""
        if self.configured() or self.demo_mode() or self.store.load().get("off") or replica.HOLD:
            return None
        try:
            r = self.connect(create=False)
        except StockCloudError as e:
            log.info("stock cloud auto: %s", e)
            return None
        return r if r.get("ok") else None

    def invite(self):
        """A code for another computer of the clinic that is not in its network (typed there in «Телефон», works a day)."""
        if not self._mode_ok() or not self.configured():
            raise StockCloudError("Сначала подключите облако склада")
        if self.store.load().get("demo"):
            raise StockCloudError("В демо-режиме другие компьютеры не подключаются: у каждого свой демо-склад.")
        return self._http().post("/v1/invite")

    def join(self, code, name="", switch=False):
        """By a code: the provider's DDS-… or one a connected computer of the clinic made. `switch` — this computer is
        connected already (a cloud it made itself before it knew of the clinic's): it goes over to the clinic of the code."""
        if self.demo_mode():
            raise StockCloudError("Сначала выключите демо-режим: иначе тестовый склад попадёт в облако и на телефоны.")
        if self.configured() and not switch:
            raise StockCloudError("Этот компьютер уже подключён к облаку склада. Сначала отключите его.")
        code = "".join(str(code or "").split()).upper()
        if not code:
            raise StockCloudError("Введите код подключения склада (DDS-…)")
        url = self._url()
        r = self.transport(url, "").post("/v1/join", self._hello(False, code=code, name=name or socket.gethostname()))
        old = self.store.load()
        if old["token"]:  # the old connection of this computer ends only now, when the code has worked
            try:
                self.transport(old["url"] or url, old["token"]).post("/v1/leave")
            except StockCloudError as e:
                log.info("switch, leave: %s", e)
        self._connected(r, url, False)
        log.info("joined the stock cloud %s as %s", r["tenant"], r["device"])
        return {"ok": True, "name": r.get("name") or ""}

    def leave(self, user=True):
        """`user` — the director disconnected this computer: it does not connect by itself again (until «Подключить»)."""
        s = self.store.load()
        if s["token"]:
            try:
                self._http().post("/v1/leave")
            except StockCloudError as e:
                log.info("leave: %s", e)
        self.store.save({"url": "", "token": "", "device": "", "tenant": "", "name": "", "demo": False, "off": bool(user)})
        self.state.update(error="", last_ok=None)
        if not user:
            self.next_auto = 0.0
        return True

    # -------------------------------------------------------------- sync --
    def sync(self, force_status=False):
        if not self._mode_ok() or not self.configured():
            return {"ok": False, "message": "Облако склада не подключено"}
        if replica.HOLD:
            return {"ok": False, "message": replica.HOLD}
        if not self._lock.acquire(blocking=False):
            return {"ok": True, "message": "Синхронизация уже идёт"}
        self.state.update(running=True, last_try=time.strftime("%Y-%m-%d %H:%M:%S"))
        try:
            h = self._http()
            self._ensure_phone_url()
            pulled = pushed = 0
            for _ in range(6):
                pulled += self._pull(h)
                n, rejected, full = self._push(h)
                pushed += n
                if not rejected and not full:
                    break
            self._apply_marks()
            self._publish_hours()
            self._publish_boss()  # 3.30: before the days — their push carries the управляющий's and the director's figures too
            if self._publish_days():  # 3.29: the phones see their day at once, not a sync later
                pushed += self._push(h)[0]
            photos = self._photos(h)
            self._phones(h)
            self._publish_lan()
            due = force_status or time.time() - int(self._meta("scloud_status_at", "0") or 0) > STATUS_EVERY
            self._send_staff(h, force=due)
            if due:
                self.refresh_status(h)
            self._media(h)  # 3.33: last — a video is made small first; never stops the sync
            self.state.update(last_ok=time.strftime("%Y-%m-%d %H:%M:%S"), error="", offline=False, pushed=pushed, pulled=pulled)
            if photos:
                self.state["photos"] = int(self.state.get("photos") or 0) + photos
            return {"ok": True, "pushed": pushed, "pulled": pulled, "photos": photos}
        except StockCloudError as e:
            self.state.update(error=str(e), offline=e.code == -1)
            return {"ok": False, "message": str(e)}
        except Exception as e:  # noqa: BLE001
            log.exception("stock cloud sync failed")
            self.state.update(error=f"Ошибка синхронизации склада: {e}", offline=False)
            return {"ok": False, "message": str(e)}
        finally:
            self.state["running"] = False
            self._lock.release()

    def _local_row(self, t, key):
        with self.db._lock:
            try:
                return replica.read_row(self.db.conn, t, key)
            except Exception:  # noqa: BLE001 — a table of a newer version
                return None

    def _pull(self, h):
        total = 0
        while True:
            since = int(self._meta("scloud_seq", "0") or 0)
            r = h.post("/v1/pull", {"since": since, "limit": 500})
            rows = r.get("rows") or []
            items = []
            for x in rows:
                t = replica.BY_NAME.get(x.get("t"))
                if t is None or t.name not in TABLES:
                    continue
                try:
                    key = json.loads(x["k"])
                except (ValueError, TypeError, KeyError):
                    continue
                row, pbase = x.get("row"), x.get("pbase")
                if t.name in replica.HIDDEN:  # the patient of this computer's copy stays
                    local = self._local_row(t, key)
                    row, pbase = replica.unhide(t.name, row, local), replica.unhide(t.name, pbase, local)
                items.append({"t": t.name, "k": key, "row": row, "ver": x["ver"], "seq": x.get("seq") or 0,
                              "vv": x.get("vv") or replica.vv_of_ver(x["ver"]), "pbase": pbase, "pvv": x.get("pvv"),
                              "origin": x.get("origin") or ""})
            if items:
                replica.apply_versions(self.db, items, self.node, mark="sver")
                total += len(items)
            if rows:
                self._meta_set("scloud_seq", str(rows[-1]["seq"]))
            if not r.get("more") or not rows:
                return total

    def _push(self, h):
        replica.stamp(self.db, self.node)
        q = ",".join("?" * len(TABLES))
        rows = self.db.q(f"SELECT * FROM sync_rows WHERE ver IS NOT NULL AND (sver IS NULL OR sver<>ver) AND tbl IN ({q}) "
                         f"ORDER BY seq LIMIT ?", (*TABLES, PUSH_LIMIT))
        if not rows:
            return 0, False, False
        changes, quiet = [], []
        for r in rows:
            base = json.loads(r["base"]) if r["base"] else None
            if base is None and not r["sver"]:  # deleted here before the cloud ever had it
                quiet.append(r)
                continue
            changes.append({"t": r["tbl"], "k": r["k"], "ver": r["ver"], "base": r["sver"],
                            "vv": json.loads(r["vv"]) if r["vv"] else replica.vv_of_ver(r["ver"]),
                            "row": replica.hide(r["tbl"], base),
                            "pbase": replica.hide(r["tbl"], json.loads(r["pbase"]) if r["pbase"] else None),
                            "pvv": json.loads(r["pvv"]) if r["pvv"] else None, "origin": r["origin"] or ""})
        changes.sort(key=lambda c: replica.ORDER.get(c["t"], 999))
        acc, rejected = set(), False
        if changes:
            res = h.post("/v1/push", {"changes": changes})
            acc = {(t, k) for t, k in res.get("accepted") or []}
            rejected = bool(res.get("rejected"))
        with self.db.tx() as c:
            for ch in changes:
                if (ch["t"], ch["k"]) in acc:
                    c.execute("UPDATE sync_rows SET sver=? WHERE tbl=? AND k=? AND ver=?", (ch["ver"], ch["t"], ch["k"], ch["ver"]))
            for r in quiet:
                c.execute("UPDATE sync_rows SET sver=ver WHERE tbl=? AND k=? AND ver=?", (r["tbl"], r["k"], r["ver"]))
        return len(acc), rejected, len(rows) >= PUSH_LIMIT

    # ------------------------------------------------------------ photos --
    def _photo_tools(self):
        if self._files is None:
            from files import Files
            self._files = Files(self.db)
        if self._stock is None:
            from stock import Stock
            self._stock = Stock(self.db)
        return self._files, self._stock

    def _photos(self, h) -> int:
        """3.16: the photos of equipment the phones sent: into the galleries of the cards, then the cloud forgets them. The rows
        of the gallery go up before the cloud is told, so a laptop syncing next sees the photo is in the card already."""
        try:
            # 3.19: of materials too; 3.32: this laptop reads photos of packages («recog»): the answer says one waits («hot»)
            r = h.post("/v1/photos", {"limit": PHOTO_BATCH, "materials": True, "recog": True})
        except StockCloudError as e:
            if e.code == -1:
                raise
            log.info("photos: %s", e)  # a cloud without photos yet: the stock itself is synced all the same
            return 0
        self.recog_hot = bool(r.get("hot")) or int(r.get("recog") or 0) > 0
        done, got = [], 0
        for p in r.get("photos") or []:
            try:
                n = self._take_photo(h, p)
            except StockCloudError as e:
                if e.code == -1:
                    raise
                log.info("photo %s: %s", p.get("id"), e)
                continue
            except Exception:  # noqa: BLE001 — one bad photo does not stop the others
                log.exception("photo %s", p.get("id"))
                continue
            if n is not None:
                done.append(p["id"])
                got += n
        if done:
            if got:
                self._push(h)
            h.post("/v1/photo_done", {"ids": done})
        self.state["photos_waiting"] = max(0, int(r.get("waiting") or 0) - len(done))
        return got

    def _take_photo(self, h, p):
        """1 — the photo is now in the card; 0 — nothing to add (in the card already, or the piece was disposed of, or the
        file is not a picture), the cloud may forget it; None — the piece is not on this computer yet: later."""
        files, stock = self._photo_tools()
        if p.get("material_id"):
            return self._take_material_photo(h, p, files, stock)
        did = "EDP-" + str(p.get("id") or "")[:80]  # the same photo is the same row of the gallery on every laptop
        if self.db.one("SELECT 1 AS x FROM equipment_docs WHERE id=?", (did,)):
            return 0
        e = self.db.one("SELECT id, status, inv_number FROM equipment WHERE id=?", (str(p.get("equipment_id") or ""),))
        if not e:
            return None
        if e["status"] == "written_off":
            log.info("photo %s of a disposed piece %s is dropped", p.get("id"), e["id"])
            return 0
        data = base64.b64decode(h.post("/v1/photo", {"id": p["id"]}).get("data") or "")
        who = (p.get("taken_name") or p.get("taken_by") or "").strip()
        try:
            ph = files.add_stock_photo(f"Фото с телефона {e['inv_number'] or ''}".strip() + ".jpg", data, who)
        except ValueError as er:
            log.warning("photo %s is not a picture: %s", p.get("id"), er)
            return 0
        stock.equipment_photo_add(e["id"], ph["id"], "Фото с телефона", who, doc_id=did, note=photo_note(p))
        return 1

    def _take_material_photo(self, h, p, files, stock):
        """3.19: a photo of a material → the photos of its card (the first one becomes the main photo)."""
        did = "MDP-" + str(p.get("id") or "")[:80]
        if self.db.one("SELECT 1 AS x FROM material_docs WHERE id=?", (did,)):
            return 0
        m = self.db.one("SELECT id, active, number, code FROM materials WHERE id=?", (str(p.get("material_id") or ""),))
        if not m:
            return None
        if not int(m["active"] if m["active"] is not None else 1):
            log.info("photo %s of a material removed from the list %s is dropped", p.get("id"), m["id"])
            return 0
        data = base64.b64decode(h.post("/v1/photo", {"id": p["id"]}).get("data") or "")
        who = (p.get("taken_name") or p.get("taken_by") or "").strip()
        try:
            ph = files.add_stock_photo(f"Фото с телефона {m['number'] or m['code'] or ''}".strip() + ".jpg", data, who)
        except ValueError as er:
            log.warning("photo %s is not a picture: %s", p.get("id"), er)
            return 0
        stock.material_doc_add(m["id"], "photo", photo_note(p), ph["id"], who, doc_id=did)
        return 1

    # ------------------------------------------- 3.33: the videos and instructions of the cards --
    def _media_memo(self) -> dict:
        """What this computer knows of the cloud's copies: `up` — there, `gone` — removed (or never there) after the document
        was deleted, `fail` — {file id: [next try, failures]}, `skip` — {file id: why it never goes} (too big), `checked` — when
        the cloud was last asked about every file."""
        try:
            m = json.loads(self._meta("scloud_media") or "{}")
        except (ValueError, TypeError):
            m = {}
        m = m if isinstance(m, dict) else {}
        return {"up": set(m.get("up") or []), "gone": set(m.get("gone") or []), "fail": dict(m.get("fail") or {}),
                "skip": dict(m.get("skip") or {}), "checked": float(m.get("checked") or 0)}

    def _media_keep(self, m):
        v = json.dumps({"up": sorted(m["up"]), "gone": sorted(m["gone"]), "fail": m["fail"], "skip": m["skip"],
                        "checked": m["checked"]}, ensure_ascii=False, sort_keys=True)
        if v != self._meta("scloud_media"):
            self._meta_set("scloud_media", v)

    def _media_docs(self) -> tuple:
        """({file id: kind} the cloud keeps, {file ids it does not}). 3.34: kept — the cards' own instructions (PDF) and what
        «База знаний» opens outside the clinic (knowledge.outside_files); not kept — the files of deleted documents, the 3.33
        videos of the cards (lessons now) and every other file of a lesson. An equipment instruction put in the archive is
        neither: it is not shown, nothing is sent or removed."""
        import knowledge
        live, dead = {}, set()
        for q in ("SELECT kind, file_id, deleted, COALESCE(archived, 0) AS archived FROM equipment_docs",
                  "SELECT kind, file_id, deleted, 0 AS archived FROM material_docs"):
            try:
                rows = self.db.q(q + " WHERE kind IN ('video', 'manual') AND COALESCE(file_id, '')<>''")
            except Exception:  # noqa: BLE001 — no table (or column) yet
                continue
            for r in rows:
                fid = str(r["file_id"])
                if int(r["deleted"] or 0) or r["kind"] == "video":
                    dead.add(fid)
                elif not int(r["archived"] or 0):
                    live.setdefault(fid, r["kind"])
        for fid, kind in knowledge.outside_files(self.db).items():
            live.setdefault(fid, kind)
        dead |= knowledge.lesson_files(self.db)
        return live, dead - set(live)

    def kb_usage(self, fresh=False) -> dict:
        """3.34: what the clinic's files take in the cloud — {used, limit, media, photos} in bytes (the cloud measures its own
        buckets: /v1/media_usage); {} — no cloud, or one before 3.34. Asked again after USAGE_TTL."""
        if not self.configured():
            return {}
        now = time.time()
        if not fresh and self._usage_at and now - self._usage_at < USAGE_TTL:
            return dict(self._usage)
        try:
            r = self._http().post("/v1/media_usage", {})
        except StockCloudError as e:
            log.info("media usage: %s", e)
            self._usage_at = now
            return dict(self._usage)
        self._usage = {k: int(r.get(k) or 0) for k in ("used", "limit", "media", "photos")}
        self._usage_at = now
        return dict(self._usage)

    def _media(self, h) -> int:
        """3.33: the videos and instructions of the cards for the phones outside the clinic — a 480 px copy of each video and
        each PDF whose file is here go into the cloud's bucket (MEDIA_BATCH a sync: a video is made small first); the copy of a
        deleted document is removed. How many went up. Never stops the sync: a file that failed is tried again later, less and
        less often; a cloud that cannot take them yet is asked again in half an hour."""
        if time.time() < self._media_pause:
            return 0
        try:
            return self._media_step(h)
        except StockCloudError as e:
            if e.code != -1:  # a cloud before 3.33, or no bucket yet — not every minute
                self._media_pause = time.time() + MEDIA_PAUSE
            log.info("media: %s", e)
        except Exception:  # noqa: BLE001 — the videos are not worth the sync
            self._media_pause = time.time() + MEDIA_PAUSE
            log.exception("media")
        return 0

    def _media_step(self, h) -> int:
        live, dead = self._media_docs()
        m = self._media_memo()
        m["gone"] -= set(live)
        if not live and not dead - m["gone"]:
            self._media_keep(m)
            return 0
        if self._files is None:
            from files import Files
            self._files = Files(self.db)
        now, want = time.time(), {}
        for fid, kind in live.items():
            found = None if fid in m["skip"] else self._files.stock_file_path(fid)
            ext = MEDIA_MIME.get(found[1]) if found else None
            if ext and (ext == "mp4") == (kind == "video"):  # (an old «Инструкция» that is a photo of a page stays here)
                want[fid] = (found[0], ext)
        recheck = now - m["checked"] > MEDIA_CHECK
        waiting = {f for f in want if now < float((m["fail"].get(f) or [0])[0] or 0)}  # failed a while ago: not even asked
        ask = ([f for f in sorted(want) if recheck or (f not in m["up"] and f not in waiting)] + sorted(dead - m["gone"]))[:500]
        asked = set(ask)
        if ask:
            have = set(h.post("/v1/media_have", {"ids": ask}).get("have") or [])
            m["up"] = (m["up"] - asked) | (have & asked & set(want))
            if recheck:
                m["checked"] = now
            drop = sorted(asked & dead & have)
            if drop:
                h.post("/v1/media_forget", {"ids": drop})
                log.info("media: %d copies of deleted documents removed from the cloud", len(drop))
            m["gone"] |= asked & dead
        sent = tried = 0
        todo = sorted(f for f in want if f not in m["up"] and f in asked and f not in waiting)
        room = self.kb_usage(fresh=True) if todo else {}  # 3.34: the clinic's room, asked before the uploads
        for fid in todo:
            if tried >= MEDIA_BATCH:
                break
            if room.get("limit") and room.get("used", 0) >= room["limit"]:
                log.info("media: the clinic's room in the cloud is full (%d of %d bytes)", room["used"], room["limit"])
                break
            tried += 1
            n = int((m["fail"].get(fid) or [0, 0])[1] or 0)
            try:
                size = self._media_send(h, fid, *want[fid], room=room)
            except ValueError as e:  # it never fits (too long or too big for the cloud): not tried again
                m["skip"][fid] = str(e)[:200]
                log.warning("media %s stays on the computers of the clinic: %s", fid, e)
            except Exception as e:  # noqa: BLE001 — later, less and less often
                n += 1
                m["fail"][fid] = [now + min(MEDIA_RETRY * 2 ** (n - 1), MEDIA_RETRY_MAX), n]
                (log.warning if n == 1 else log.info)("media %s: %s (failure %d)", fid, e, n)
            else:
                m["up"].add(fid)
                m["fail"].pop(fid, None)
                sent += 1
                if room:
                    room["used"] = int(room.get("used") or 0) + size
                    self._usage = dict(room)
                log.info("media %s: %d KB in the cloud", fid, size // 1024)
        m["fail"] = {k: v for k, v in m["fail"].items() if k in live}
        m["skip"] = {k: v for k, v in m["skip"].items() if k in live}
        self._media_keep(m)
        return sent

    def _media_send(self, h, fid, path, ext, room=None) -> int:
        """One file into the cloud: a video made small (480 px) in a folder of its own, a PDF as it is. Its size in bytes;
        ValueError — it never fits; StockCloudError 507 — not now (3.34: the clinic's room is full: `room` {used, limit})."""
        import tempfile
        with tempfile.TemporaryDirectory(prefix="dd-media-") as tmp:
            src = path
            if ext == "mp4":
                import media
                src = os.path.join(tmp, "low.mp4")
                media.compress(path, src, media.LOW)
            size = os.path.getsize(src)
            if size > MEDIA_MAX:
                raise ValueError(f"{size / 1024 / 1024:.1f} МБ — облако склада берёт файл до {MEDIA_MAX // 1024 // 1024} МБ")
            if room and room.get("limit") and int(room.get("used") or 0) + size > room["limit"]:
                raise StockCloudError("В облаке клиники нет места для этого файла", 507)
            try:
                up = h.post("/v1/media_up", {"file_id": fid, "ext": ext, "size": size})
            except StockCloudError as e:
                if e.code == 413:
                    raise ValueError(str(e)) from e
                raise
            self._media_put(up.get("url") or "", src, "video/mp4" if ext == "mp4" else "application/pdf")
        return size

    @staticmethod
    def _media_put(url, path, mime):
        """The file to the signed upload URL of the bucket: the URL itself is the permission (two hours), no token goes."""
        import requests
        if not str(url).startswith(("https://", "http://")):
            raise StockCloudError("Облако склада не дало адрес для файла")
        with open(path, "rb") as f:
            data = f.read()
        try:
            r = requests.put(url, data=data, timeout=MEDIA_TIMEOUT,
                             headers={"Content-Type": mime, "x-upsert": "true", "Cache-Control": "max-age=3600"})
        except requests.RequestException as e:
            raise StockCloudError("Нет связи с хранилищем облака склада", -1) from e
        if r.status_code >= 400:
            raise StockCloudError(f"Хранилище облака склада не приняло файл: {r.status_code} {r.text[:200]}", r.status_code)

    # ------------------------------------------- 3.32: the photo of a package from a phone --
    def recog_step(self, h=None) -> tuple:
        """Takes the oldest photo of a package waiting in the cloud and reads it here (Windows OCR, then the program's AI):
        the reading of the text goes up in a second, the full answer after. (worked, hot) — whether a photo was read and
        whether a phone still has «Новый материал» open."""
        import ai
        import mat_recog
        h = h or self._http()
        r = h.post("/v1/recog", {"min_age": 0 if ai.enabled() else RECOG_LATE})
        self.recog_hot = bool(r.get("hot")) or int(r.get("recog") or 0) > 0
        it = r.get("item")
        if not it:
            return False, self.recog_hot
        try:
            data = base64.b64decode(it.get("data") or "")
        except ValueError:
            data = b""
        if not data:
            h.post("/v1/recog_done", {"id": it["id"], "result": {"fields": {}, "engine": "none", "error": "Пустое фото"}})
            return True, self.recog_hot

        def first(draft):
            h.post("/v1/recog_done", {"id": it["id"], "result": draft, "partial": True})

        res = (self.recognize or mat_recog.recognize)(data, it.get("barcode") or "", first=first, **mat_recog.context(self.db))
        h.post("/v1/recog_done", {"id": it["id"], "result": res})
        log.info("recognition %s: %s in %ss", it["id"], res.get("engine"), res.get("seconds"))
        return True, self.recog_hot

    def recog_start(self):
        """While a phone has «Новый материал» open: a photo is looked for every few seconds, not once a minute."""
        t = self._recog_thread
        if t is not None and t.is_alive():
            return False
        self._recog_thread = threading.Thread(target=self._recog_loop, name="stock-recog", daemon=True)
        self._recog_thread.start()
        return True

    def _recog_loop(self):
        until = time.time() + RECOG_MAX
        while time.time() < until and self.configured():
            try:
                worked, hot = self.recog_step()
            except StockCloudError as e:
                log.info("recognition: %s", e)  # no network, or a cloud before 3.32: the minute's sync tries again
                break
            except Exception:  # noqa: BLE001 — the loop ends; the next sync starts it again if a phone still waits
                log.exception("recognition")
                break
            if hot:
                until = time.time() + RECOG_MAX
            elif not worked:
                break
            if not worked:
                time.sleep(RECOG_POLL)
        self.recog_hot = False

    # ---------------------------------------- 3.19: the phones on the clinic's Wi-Fi --
    def _phones(self, h):
        """The phones of the clinic for this computer's own copy (a phone on the Wi-Fi signs in here without the internet)."""
        try:
            r = h.post("/v1/phones")
        except StockCloudError as e:
            if e.code == -1:
                raise
            log.info("phones: %s", e)  # a cloud before 3.19
            return 0
        import phone_lan
        return phone_lan.store_devices(self.db, r.get("phones") or [])

    def _publish_lan(self):
        """Where this computer answers the phones on the Wi-Fi: the replicated setting `lan:<node>` (changed only when the
        address or the mode changes, so it does not make a new version every minute)."""
        try:
            import phone_lan
            info = phone_lan.lan_info()
        except Exception as e:  # noqa: BLE001
            log.info("lan info: %s", e)
            return False
        if not info.get("http"):
            return False
        key = "lan:" + self.node
        v = {"name": info["name"], "http": info["http"], "https": info["https"]}
        try:
            old = self.db.one("SELECT v FROM stock_settings WHERE k=?", (key,))
            try:
                same = old and {k: (json.loads(old["v"]) or {}).get(k) for k in v} == v
            except (ValueError, TypeError, AttributeError):
                same = False
            if same:
                return False
            with self.db.tx() as c:
                c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES(?, ?, ?)",
                          (key, json.dumps({**v, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False),
                           time.strftime("%Y-%m-%d %H:%M:%S")))
            return True
        except Exception as e:  # noqa: BLE001 — no stock tables yet
            log.info("lan setting: %s", e)
            return False

    # ------------------------------------------------- 3.26: the nurse's phone --
    def _apply_marks(self) -> int:
        try:
            import timesheet
            return timesheet.apply_phone_marks(self.db)
        except Exception as e:  # noqa: BLE001 — a mark is not worth the sync
            log.warning("phone marks: %s", e)
            return 0

    def _publish_days(self, today=None) -> int:
        """3.29: the phones' own days (the plan, the fact, the break, the checklist) — sent with the next sync."""
        try:
            import timesheet
            return timesheet.publish_days(self.db, today)
        except Exception as e:  # noqa: BLE001 — the days are not worth the sync
            log.warning("shift days: %s", e)
            return 0

    def _publish_hours(self, today=None) -> bool:
        """The doctors' hours of today and tomorrow by chair → the setting `doc_hours` (only when they changed, and only on
        the computer that talks to Dentist Plus: the others have a copy of its schedule, two writers would clash)."""
        try:
            import dp_main
            if dp_main.role(self.db) not in ("main", "solo") or not dp_main._has_login():
                return False  # (a computer without the login of Dentist Plus has no schedule of its own to tell)
            v = doctor_hours(self.db, today)
            old = self.db.one("SELECT v FROM stock_settings WHERE k='doc_hours'")
            try:
                same = old and (json.loads(old["v"]) or {}).get("days") == v["days"]
            except (ValueError, TypeError, AttributeError):
                same = False
            if same:
                return False
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            with self.db.tx() as c:
                c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES('doc_hours', ?, ?)",
                          (json.dumps({**v, "at": now}, ensure_ascii=False), now))
            return True
        except Exception as e:  # noqa: BLE001 — no schedule tables yet
            log.info("doctor hours: %s", e)
            return False

    def _publish_boss(self, today=None, force=False) -> bool:
        """3.30: what the управляющий's and the director's phones take from this computer: `staff_now` with every sync, and
        `boss:month` and `boss:norms` (from `self.boss`) every BOSS_EVERY seconds — each only when changed, and only on the
        computer that talks to Dentist Plus or works alone (two writers of one setting would clash)."""
        try:
            import dp_main
            if dp_main.role(self.db) not in ("main", "solo"):
                return False
        except Exception as e:  # noqa: BLE001
            log.info("boss settings: %s", e)
            return False
        sn = staff_now(self.db, today)
        vals = {"staff_now": sn if sn and sn["of"] else None}  # nobody planned or come today: nothing to say (the phone shows today's only)
        # 3.31: the doctor's «Медсестра: …» (for everyone of the stock: staff names only) — written when someone is in a cabinet,
        # or to clear what was said before; nobody anywhere and nothing said yet: nothing to send
        cn = cab_now(self.db, today)
        if cn and not cn["locs"]:
            try:
                said = self.db.one("SELECT v FROM stock_settings WHERE k='cab_now'")
                cn = cn if said and (json.loads(said["v"]) or {}).get("locs") else None
            except Exception:  # noqa: BLE001 — no stock tables yet, or a broken value: say nothing
                cn = None
        vals["cab_now"] = cn
        if self.boss and (force or time.time() - self._boss_at > BOSS_EVERY):
            self._boss_at = time.time()
            try:
                vals.update(self.boss() or {})
            except Exception as e:  # noqa: BLE001 — the figures are not worth the sync
                log.warning("boss figures: %s", e)
        changed = False
        for k, v in vals.items():
            if v is None:
                continue
            try:
                old = self.db.one("SELECT v FROM stock_settings WHERE k=?", (k,))
                try:
                    same = bool(old) and {x: y for x, y in (json.loads(old["v"]) or {}).items() if x != "at"} == v
                except (ValueError, TypeError, AttributeError):
                    same = False
                if same:
                    continue
                now = time.strftime("%Y-%m-%d %H:%M:%S")
                with self.db.tx() as c:
                    c.execute("INSERT OR REPLACE INTO stock_settings(k, v, updated_at) VALUES(?, ?, ?)",
                              (k, json.dumps({**v, "at": now}, ensure_ascii=False), now))
                changed = True
            except Exception as e:  # noqa: BLE001 — no stock tables yet
                log.info("boss setting %s: %s", k, e)
        return changed

    # ------------------------------------------------- 3.18.3: my phone --
    def pair(self, login):
        """«Подключить мой телефон»: a one-time QR of this employee (an https link the ordinary camera opens; 15 minutes, a new
        one replaces it). The staff go up first, so the cloud knows the person's rights right now."""
        if not self._mode_ok() or not self.configured():
            raise StockCloudError("Сначала подключите облако склада")
        login = str(login or "").lower()
        me = next((x for x in self._staff_list() if x["login"] == login), None)
        if not me:
            raise StockCloudError("Учётная запись не активна — телефон не подключить. Обратитесь к директору.")
        h = self._http()
        self._send_staff(h, force=True)
        r = h.post("/v1/pair", {"login": login})
        url = f"{self.phone_url()}/j#{r['token']}"
        import crm
        return {"url": url, "qr": crm.qr_data_uri(url), "minutes": int(r.get("minutes") or 15), "name": me["name"],
                "app": self.phone_url(), "demo": bool(self.store.load().get("demo"))}

    def phones_of(self, login) -> int:
        """How many phones are bound to this employee (from the last status of the cloud)."""
        st = json.loads(self._meta("scloud_status") or "{}")
        return sum(1 for d in st.get("devices") or [] if d.get("kind") == "phone" and (d.get("login") or "") == str(login or "").lower())

    # ------------------------------------------------------------- staff --
    def _staff_list(self, closed=False):
        """Who may sign in on a phone: 3.25 — every active employee, with every right of their position (the cloud keeps the
        rows of the stock for the rights of the stock) and the hashes of the phone PIN and of the password. `closed`: also
        everyone else of the clinic (dismissed, blocked, waiting for approval) as «not active», with no hashes — the cloud
        never deletes anybody for missing from a list (a new laptop may not know everyone yet), so a dismissal is said."""
        import auth
        try:
            users = self.db.q("SELECT * FROM users ORDER BY login")
            titles = {k: v["title"] for k, v in auth.roles(self.db).items()}
        except Exception:  # noqa: BLE001 — no users table yet
            return []
        out = []
        for u in users:
            if not u.get("login"):
                continue
            if u.get("status") != "active":
                if closed:
                    out.append({"login": u["login"].lower(), "name": "", "role": "", "role_title": "", "perms": [], "active": False,
                                "pin_hash": None, "pin_at": "", "pass_hash": None})
                continue
            perms = [p for p in auth.Auth.effective_perms(u) if p in auth.PERM_KEYS]
            out.append({"login": u["login"].lower(), "name": u.get("name") or u["login"], "role": u.get("role") or "",
                        "role_title": titles.get(u.get("role") or "", u.get("position") or ""), "perms": sorted(perms),
                        "active": True, "pin_hash": u.get("phone_pin_hash") or None, "pin_at": u.get("phone_pin_at") or "",
                        "pass_hash": u.get("pass_hash") or None})
        return out

    def _send_staff(self, h, force=False):
        staff = self._staff_list(closed=True)
        sig = hashlib.sha256(json.dumps(staff, sort_keys=True).encode()).hexdigest()
        if not force and sig == self._meta("scloud_staff"):
            return False
        h.post("/v1/staff", {"staff": staff, "v": STAFF_V})  # 3.25: everyone, every right, the password's hash
        self._meta_set("scloud_staff", sig)
        return True


class StockCloudWorker(threading.Thread):
    """Syncs the cloud of the stock every minute while it is connected; `trigger()` asks for a sync right now."""

    def __init__(self, db, files=None, stock=None):
        super().__init__(name="stock-cloud", daemon=True)
        self.cloud = StockCloud(db, files=files, stock=stock)
        self._wake = threading.Event()
        self.stop_flag = False

    def trigger(self):
        self._wake.set()

    def step(self):
        """One turn: sync; a computer not connected yet asks now and then whether its clinic has a cloud (3.18.2)."""
        c = self.cloud
        if not c.configured() and time.time() >= c.next_auto:
            c.next_auto = time.time() + AUTO_EVERY
            c.auto()
        if c.configured():
            c.sync()
            if c.recog_hot:  # 3.32: a phone has «Новый материал» open — look for its photo every few seconds
                c.recog_start()

    def run(self):
        time.sleep(float(os.environ.get("DD_STOCK_CLOUD_DELAY", "25")))  # let the window open first
        while not self.stop_flag:
            try:
                self.step()
            except Exception:  # noqa: BLE001 — the worker never stops
                log.exception("stock cloud worker")
            self._wake.wait(INTERVAL)
            self._wake.clear()
