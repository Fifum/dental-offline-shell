"""2.14: the administrators' expenses of the day and the day report by e-mail.

An administrator writes down every expense of the day — with a document (receipt, invoice) or without one — and
sees only today's own entries: next morning the list is empty again. The history is seen only by those with the
«Бухгалтерия» right (the director). At the set time (or when the cash shift is closed, or by the button) the
report of the day — expenses, cash by payment methods, the cash shift — goes to the owner's e-mail with an Excel
file. Without internet the report waits and goes as soon as the connection is back.

Mail goes through an ordinary mailbox of the clinic (Yandex, Mail.ru, Gmail…) with an application password,
which is stored encrypted (DPAPI). Settings are kept on the computer that sends (usually the front desk).
`day_reports` (which day was sent) syncs between laptops, so a second computer does not send the same day.

2.14.1: the report can also go to Telegram through the clinic's own bot (Bot API over HTTPS, no server of ours):
the owner makes a bot at @BotFather, presses «Старт» in it, and the program finds that chat. Mail and Telegram
are separate channels: if one of them failed, only that one is sent again.

3.21.3: the settings of the report are the clinic's, not one computer's (a clinic asked why the reports reach only the
person who set the bot up: the bot lived on one computer with one recipient). They are kept in `report_settings`
(replicated): the bot's token and the mailbox's password sealed with the clinic key, every recipient its own row
(two computers adding two people never lose one). One computer sends — the one that talks to Dentist Plus for the
clinic (dp_main), any computer outside a clinic network. A recipient adds themselves: «Добавить получателя» shows a
link t.me/<bot>?start=<code> and its QR, the person presses «Старт» and the program finds that chat by the code.
Every recipient gets a report once: a retry goes only to those who did not get it.

3.24: a computer in the demo sends nothing (a clinic's owner got the month report of the demo's numbers — «712 приёмов» and no
cleaner in the salaries — from a computer someone was showing the demo on); every sent report keeps the computer it went from
(`sender`, replicated) and says it at its foot; `delivery()` says whether the reports really go, so the warning «не настроен»
shows only when nothing goes, and «отправляет компьютер «X», последний — …» when another computer sends them."""
from __future__ import annotations

import json
import logging
import secrets
import smtplib
import socket
import ssl
import threading
import time
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import config

TG_API = "https://api.telegram.org"
TG_LIMIT = 3900  # one Telegram message holds 4096 characters
INVITE_H = 24    # a «start» link works for a day (Telegram keeps what was written to a bot for a day as well)
RECENT_D = 8     # 3.24: a report sent within 8 days (the week's goes on Mondays) means the reports go
DEMO_OFF = ("Демо-режим: отчёты владельцу не отправляются — в них были бы демо-данные, а не данные клиники. "
            "Отправка начнётся сама, когда программа выйдет из демо-режима.")

log = logging.getLogger("daily")

SCHEMA = """
CREATE TABLE IF NOT EXISTS day_reports(
    day TEXT PRIMARY KEY, status TEXT, sent_at TEXT, sent_to TEXT, by TEXT, error TEXT, totals TEXT, updated_at TEXT,
    channels TEXT, sender TEXT);
CREATE TABLE IF NOT EXISTS report_settings(k TEXT PRIMARY KEY, v TEXT, updated_at TEXT);
"""
_DB = None  # 3.21.3: the clinic's database (Daily binds it) — where the settings of the report live
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
METHODS = ["Наличные из кассы", "Карта клиники", "Перевод", "Свои деньги сотрудника"]
# what the front desk usually pays for during a day — first in the list
DAY_CATEGORIES = ["Хозяйственные расходы", "Транспорт и доставка", "Материалы и закупки", "Ремонт и обслуживание", "Прочее"]
# 3.24.5: one expense of the day is at most this much (a mistyped sum of 99 999 999 999 ₽ was written down without a word);
# bigger payments are written in «Бухгалтерия» → «Расходы»
DAY_EXPENSE_MAX = 1_000_000
DEFAULTS = {"enabled": False, "to": "", "host": "smtp.yandex.ru", "port": 465, "security": "ssl", "login": "", "pass_enc": "",
            "time": "21:00", "on_close": True, "tg_on": False, "tg_token_enc": "", "tg_bot": "", "tg_chats": [],
            "week_on": True, "month_on": True}  # 3.4: the report for the last week (Mondays) and month (the 1st) by the same channels
PROVIDERS = {"yandex": ("smtp.yandex.ru", 465, "ssl"), "mail": ("smtp.mail.ru", 465, "ssl"), "gmail": ("smtp.gmail.com", 465, "ssl")}


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _rub(v):
    return f"{round(v or 0):,}".replace(",", " ") + " ₽"


def _fmt(d):
    return f"{d[8:10]}.{d[5:7]}.{d[:4]}"


def _plural(n, one, few, many):
    n = abs(int(n))
    return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


SECRETS = {"pass_enc": "mail_pass", "tg_token_enc": "tg_token"}  # field of the settings → row of report_settings
CONF_KEYS = [k for k in DEFAULTS if k not in SECRETS and k != "tg_chats"]


def _rows():
    """{k: value} of report_settings; None without a bound database (the settings of this computer, as before 3.21.3)."""
    if _DB is None:
        return None
    try:
        rs = _DB.q("SELECT k, v FROM report_settings")
    except Exception:  # noqa: BLE001 — a bare database
        return None
    out = {}
    for r in rs:
        try:
            out[r["k"]] = json.loads(r["v"]) if r["v"] else None
        except ValueError:
            pass
    return out


def settings() -> dict:
    rows = _rows()
    if rows is None:
        return {**DEFAULTS, **(config.load_settings().get("day_report") or {})}
    conf = rows.get("conf") if isinstance(rows.get("conf"), dict) else {}
    s = {**DEFAULTS, **{k: v for k, v in conf.items() if k in CONF_KEYS}}
    for field, k in SECRETS.items():
        s[field] = rows.get(k) if isinstance(rows.get(k), str) else ""
    s["tg_chats"] = sorted((v for k, v in rows.items() if k.startswith("chat:") and isinstance(v, dict) and v.get("id") is not None),
                           key=lambda c: (c.get("at") or "", str(c["id"])))
    return s


def _ckey():
    try:
        import cloud  # noqa: PLC0415
        return cloud.clinic_key()
    except Exception:  # noqa: BLE001
        return None


def _seal(field, plain) -> str:
    """A secret every computer of the clinic can read (the clinic key); outside a clinic network — this computer's DPAPI."""
    if not plain:
        return ""
    key = _ckey()
    if key:
        from cloud import Keys  # noqa: PLC0415
        return "ck:" + Keys(key).seal_row(plain, "report_settings:" + SECRETS[field])
    return config.protect(plain)


def secret(s, field) -> str:
    """The mailbox's password (`pass_enc`) or the bot's token (`tg_token_enc`) in plain text; '' when this computer cannot read it."""
    v = str((s or {}).get(field) or "")
    if not v:
        return ""
    try:
        if v.startswith("ck:"):
            key = _ckey()
            if not key:
                return ""
            from cloud import Keys  # noqa: PLC0415
            return str(Keys(key).open_row(v[3:], "report_settings:" + SECRETS[field]))
        return config.unprotect(v) or ""
    except Exception:  # noqa: BLE001 — sealed by another clinic or by another computer's DPAPI
        return ""


def _put(c, k, v):
    c.execute("INSERT INTO report_settings(k, v, updated_at) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v, "
              "updated_at=excluded.updated_at", (k, json.dumps(v, ensure_ascii=False), _now()))


def bind(db):
    """The clinic's database holds the settings of the report; the settings of this computer (before 3.21.3) move there once."""
    global _DB
    with db._lock:
        db.conn.executescript(SCHEMA)
        db.conn.commit()
    _DB = db
    try:
        _move_local(db)
    except Exception:  # noqa: BLE001 — never stops the start: the old settings stay in settings.json
        log.exception("day report settings not moved")


def _move_local(db):
    loc = config.load_settings()
    d = loc.get("day_report") or {}
    rows = _rows() or {}
    if not loc.get("day_report_moved") and d:
        if d.get("tg_token_enc") or d.get("pass_enc") or d.get("tg_chats") or d.get("enabled") or d.get("tg_on"):
            with db.tx() as c:
                if "conf" not in rows:
                    _put(c, "conf", {k: d[k] for k in CONF_KEYS if k in d})
                for field, k in SECRETS.items():
                    plain = secret(d, field)
                    if plain and k not in rows:
                        _put(c, k, _seal(field, plain))
                for ch in d.get("tg_chats") or []:
                    if isinstance(ch, dict) and str(ch.get("id") or "").lstrip("-").isdigit() and f"chat:{ch['id']}" not in rows:
                        _put(c, f"chat:{ch['id']}", {"id": int(ch["id"]), "name": str(ch.get("name") or "")[:80], "at": _now(),
                                                     "by": "", "how": "moved"})
        config.save_settings({"day_report_moved": True})
        rows = _rows() or {}
    if _ckey():  # joined a clinic network later: a secret sealed with this computer's DPAPI becomes readable for the others
        with db.tx() as c:
            for field, k in SECRETS.items():
                v = rows.get(k)
                if isinstance(v, str) and v and not v.startswith("ck:"):
                    plain = secret({field: v}, field)
                    if plain:
                        _put(c, k, _seal(field, plain))


def is_demo() -> bool:
    """3.24: the program shows the demo's data: no report and no note of the bot leaves this computer."""
    try:
        return bool(config.load_settings().get("demo"))
    except Exception:  # noqa: BLE001
        return False


def computer() -> str:
    """The name of this computer, as the clinic sees it (the same as in «Сеть клиники» and dp_main)."""
    try:
        return socket.gethostname()
    except OSError:
        return ""


def sends_here(db=None) -> bool:
    """One computer of the clinic sends the reports by itself: the one that talks to Dentist Plus for the clinic (its role moves
    when it is gone for long, dp_main), any computer outside a clinic network. «Отправить сейчас» works everywhere."""
    db = db or _DB
    if db is None:
        return True
    try:
        import dp_main  # noqa: PLC0415
        return dp_main.role(db) != "follower"
    except Exception:  # noqa: BLE001
        return True


def sender_name(db=None) -> str:
    db = db or _DB
    try:
        import dp_main  # noqa: PLC0415
        if db is not None and dp_main.role(db) == "follower":
            return dp_main.info(db).get("name") or "основной компьютер клиники"
    except Exception:  # noqa: BLE001
        pass
    return ""


def public_settings() -> dict:
    s = settings()
    rows = _rows() or {}
    now = _now()
    return {k: s[k] for k in ("enabled", "to", "host", "port", "security", "login", "time", "on_close", "tg_on", "tg_bot", "tg_chats",
                              "week_on", "month_on")} | {
        "has_pass": bool(s["pass_enc"]), "has_tg_token": bool(s["tg_token_enc"]), "methods": METHODS,
        "pass_here": bool(secret(s, "pass_enc")) if s["pass_enc"] else True,
        "token_here": bool(secret(s, "tg_token_enc")) if s["tg_token_enc"] else True,
        "shared": _DB is not None, "sender": sender_name(), "sends_here": sends_here(), "demo": is_demo(), "delivery": delivery(),
        "invites": sum(1 for k, v in rows.items() if k.startswith("invite:") and isinstance(v, dict) and (v.get("until") or "") > now)}


def channels(s=None) -> list[str]:
    """Where the report goes: 'mail', 'tg'."""
    s = s or settings()
    return [c for c, on in (("mail", s["enabled"]), ("tg", s["tg_on"])) if on]


def _stamp(at) -> str:
    return f"{_fmt(at[:10])} в {at[11:16]}" if at and len(at) >= 16 else ""


def delivery(db=None, now=None) -> dict:
    """3.24: do the owner's reports really go? From the clinic's settings and the replicated marks of the sent reports (day and
    period: when, from which computer). `warn` only when nothing goes: not set up and nothing sent lately, or the last one
    failed. A director read «Отправка отчёта не настроена» while reports came to him — from a computer outside the clinic."""
    db = db if db is not None else _DB
    s = settings()
    chans = channels(s)
    now = now or datetime.now()
    rows = []
    if db is not None:
        for sql in ("SELECT 'day' AS kind, status, sent_at, sender, error, updated_at FROM day_reports",
                    "SELECT kind, status, sent_at, sender, error, updated_at FROM period_reports"):
            try:
                rows += db.q(sql)
            except Exception:  # noqa: BLE001 — a table or a column of a newer version not here yet
                try:
                    rows += db.q(sql.replace("sender,", "'' AS sender,"))
                except Exception:  # noqa: BLE001
                    pass
    sent = [r for r in rows if r["status"] == "sent" and r["sent_at"]]
    last = max(sent, key=lambda r: r["sent_at"]) if sent else None
    errs = [r for r in rows if r["status"] == "error"]
    fail = max(errs, key=lambda r: r["updated_at"] or "") if errs else None
    if fail and last and (fail["updated_at"] or "") <= last["sent_at"]:
        fail = None  # sent again after the failure
    recent = bool(last and last["sent_at"] >= (now - timedelta(days=RECENT_D)).strftime("%Y-%m-%d %H:%M:%S"))
    here = sends_here(db)
    who = "этот компьютер" if here else f"компьютер «{sender_name(db)}»"
    lt = ""
    if last:
        lt = f"последний — {_stamp(last['sent_at'])}" + (f" с компьютера «{last['sender']}»" if last.get("sender") else "")
    out = {"channels": chans, "here": here, "demo": is_demo(), "error": "",
           "last": {"at": last["sent_at"], "sender": last.get("sender") or "", "kind": last["kind"]} if last else None}
    if out["demo"]:
        return {**out, "state": "demo", "warn": False, "text": DEMO_OFF}
    if chans and fail:
        why = str(fail.get("error") or "ошибка отправки").strip().rstrip(".")
        return {**out, "state": "error", "warn": True, "error": why,
                "text": f"Отчёт не ушёл {_stamp(fail['updated_at'])}: {why}. Программа повторит отправку сама."}
    if chans:
        where = " и ".join({"mail": "на почту", "tg": "в Telegram"}[c] for c in chans)
        return {**out, "state": "ok", "warn": False,
                "text": f"Отчёт уходит {where}. Отправляет {who}; " + (lt or f"первый уйдёт в {s['time']}") + "."}
    if recent and (last.get("sender") or "") != computer():  # not this one: it was switched off here since
        pc = f"компьютер «{last['sender']}»" if last.get("sender") else "другой компьютер клиники"
        return {**out, "state": "elsewhere", "warn": False, "text": f"Отчёт отправляет {pc}; {lt}."}
    return {**out, "state": "off", "warn": True,
            "text": "Отчёт владельцу не настроен: Telegram и почта выключены — отчёт никуда не уходит."}


def _parse_chats(items) -> list[dict]:
    out = []
    for c in items or []:
        if isinstance(c, dict) and str(c.get("id") or "").lstrip("-").isdigit():
            out.append({"id": int(c["id"]), "name": str(c.get("name") or "")[:80]})
    return out


def save_settings(f: dict, who="") -> dict:
    """The clinic's settings of the report. `tg_chats` — the recipients ticked in the window; with `tg_known` (the ids the
    window showed) only those of them that were unticked go, so a person who joined by the link meanwhile stays."""
    f = f if isinstance(f, dict) else {}
    cur = settings()
    new = {**cur}
    put, drop, forget = {}, set(), False
    for k in ("to", "host", "login", "time", "security"):
        if k in f:
            new[k] = " ".join(str(f[k] or "").split())[:200]
    if "port" in f:
        try:
            new["port"] = int(f["port"])
        except (TypeError, ValueError):
            raise ValueError("Порт — число, обычно 465") from None
    for k in ("enabled", "on_close", "tg_on", "week_on", "month_on"):
        if k in f:
            new[k] = bool(f[k])
    if f.get("password"):
        new["pass_enc"] = put["pass_enc"] = _seal("pass_enc", str(f["password"]).strip())
    if f.get("tg_token"):
        token = "".join(str(f["tg_token"]).split())
        if ":" not in token:
            raise ValueError("Токен бота выглядит так: 1234567890:AA… — скопируйте его из сообщения @BotFather целиком")
        if secret(cur, "tg_token_enc") != token:
            new.update(tg_token_enc=_seal("tg_token_enc", token), tg_bot="", tg_chats=[])  # another bot: its chats are other
            put["tg_token_enc"], forget = new["tg_token_enc"], True
    if isinstance(f.get("tg_chats"), list) and not forget:
        want = {c["id"]: c for c in _parse_chats(f["tg_chats"])}
        have = {c["id"]: c for c in cur["tg_chats"]}
        known = {int(x) for x in f.get("tg_known") or [] if str(x).lstrip("-").isdigit()} if isinstance(f.get("tg_known"), list) else set(have)
        drop = {i for i in known & set(have) if i not in want}
        chats = [c for i, c in have.items() if i not in drop] + [{**c, "at": _now(), "by": who, "how": "found"}
                                                                   for i, c in want.items() if i not in have]
        if len(chats) > 10:
            raise ValueError("Получателей отчёта — не больше 10")
        new["tg_chats"] = chats
    elif isinstance(f.get("tg_chats"), list) and forget:
        new["tg_chats"] = [{**c, "at": _now(), "by": who, "how": "found"} for c in _parse_chats(f["tg_chats"])][:10]
    if "tg_bot" in f:
        new["tg_bot"] = str(f["tg_bot"] or "")[:64]
    if new["security"] not in ("ssl", "starttls", "none"):
        new["security"] = "ssl"
    try:
        datetime.strptime(new["time"], "%H:%M")
    except ValueError:
        raise ValueError("Время отправки — в виде 21:00") from None
    if new["enabled"]:
        to = _emails(new["to"])
        if not to:
            raise ValueError("Укажите почту, куда отправлять отчёт")
        if not new["host"] or not new["login"] or not new["pass_enc"]:
            raise ValueError("Укажите почтовый сервер, ящик-отправитель и его пароль приложения")
    if new["tg_on"]:
        if not new["tg_token_enc"]:
            raise ValueError("Вставьте токен бота от @BotFather")
        if not new["tg_chats"]:
            raise ValueError("Выберите, кому бот отправляет отчёт: «Добавить получателя» — получатель открывает ссылку "
                             "и нажимает «Старт» (или пишет боту, затем «Найти, кто написал боту»)")
    _store(new, put, forget)
    return public_settings()


def _store(new, put, forget=False):
    if _DB is None:  # no clinic database (a bare call): this computer's settings, as before 3.21.3
        config.save_settings({"day_report": {**new, "tg_chats": [{"id": c["id"], "name": c.get("name") or ""} for c in new["tg_chats"]]}})
        return
    rows = _rows() or {}
    want = {f"chat:{c['id']}": c for c in new["tg_chats"]}
    with _DB.tx() as c:
        conf = {k: new[k] for k in CONF_KEYS}
        if rows.get("conf") != conf:
            _put(c, "conf", conf)
        for field, v in put.items():
            _put(c, SECRETS[field], v)
        for k in rows:
            if (k.startswith("chat:") and k not in want) or (forget and k.startswith("invite:")):
                c.execute("DELETE FROM report_settings WHERE k=?", (k,))
        for k, ch in want.items():
            if k not in rows:
                _put(c, k, ch)


def _emails(text):
    out = []
    for x in str(text or "").replace(";", ",").split(","):
        x = x.strip()
        if x and "@" in x and "." in x.split("@")[-1] and " " not in x:
            out.append(x)
    return out


class Daily:
    def __init__(self, db, acc, fin):
        self.db, self.acc, self.fin = db, acc, fin
        with db._lock:
            db.conn.executescript(SCHEMA)
            have = {r[1] for r in db.conn.execute("PRAGMA table_info(expenses)")}
            for col in ("doc INTEGER", "login TEXT"):  # 2.14: with or without a document, who wrote it down
                if col.split()[0] not in have:
                    db.conn.execute(f"ALTER TABLE expenses ADD COLUMN {col}")
            have = {r[1] for r in db.conn.execute("PRAGMA table_info(day_reports)")}
            for col in ("channels", "sender"):  # 2.14.1: mail and Telegram; 3.24: the computer it went from
                if col not in have:
                    db.conn.execute(f"ALTER TABLE day_reports ADD COLUMN {col} TEXT")
            db.conn.commit()
        bind(db)  # 3.21.3: the settings of the report are the clinic's
        self._last_tick = 0.0
        self._sending = threading.Lock()

    # ------------------------------------------------------------ the day --
    def rows(self, day=None, login=None):
        day = day or date.today().isoformat()
        sql, args = "SELECT * FROM expenses WHERE date=?", [day]
        if login is not None:
            sql += " AND lower(COALESCE(login,''))=lower(?)"
            args.append(login)
        rows = self.db.q(sql + " ORDER BY created_at", args)
        for r in rows:
            r["doc"] = bool(r["doc"]) if r["doc"] is not None else True
        return rows

    def today(self, login="", see_all=False) -> dict:
        rows = self.rows(None, None if see_all else login)
        cats = self.acc.categories()
        first = list(DAY_CATEGORIES)
        return {"day": date.today().isoformat(), "rows": rows, "total": round(sum(r["amount"] for r in rows), 2),
                "nodoc": round(sum(r["amount"] for r in rows if not r["doc"]), 2), "categories": first + [c for c in cats if c not in first],
                "methods": METHODS, "all": see_all, "report": self.report_state(date.today().isoformat()),
                "mail": settings()["enabled"], "shift_open": self._shift_open(), "max": DAY_EXPENSE_MAX}

    def _shift_open(self):
        """3.24.5: is a cash shift open — «Наличные из кассы» without one does not change the drawer (the screen warns)."""
        try:
            return bool(self.fin.shift_current()["shift"])
        except Exception:  # noqa: BLE001 — no money tables in a bare database
            return False

    def _check_own(self, eid, login, see_all):
        r = self.db.one("SELECT * FROM expenses WHERE id=?", (str(eid),))
        if not r:
            raise ValueError("Расход не найден")
        if not see_all and (r["date"] != date.today().isoformat() or (r["login"] or "").lower() != (login or "").lower()):
            raise ValueError("Можно менять только свои сегодняшние расходы")
        return r

    def save(self, f, who="", login="", see_all=False) -> str:
        """An expense of today. The cash taken from the drawer goes into the open cash shift as «Расход из кассы»."""
        f = dict(f or {})
        old = self._check_own(f["id"], login, see_all) if f.get("id") else None
        if not see_all:
            f["date"] = date.today().isoformat()
        method = f.get("method") if f.get("method") in METHODS else METHODS[0]
        try:
            amount = float(str(f.get("amount") or 0).replace(",", ".").replace(" ", "").replace(" ", ""))
        except ValueError:
            amount = 0.0  # save_expense refuses it with its own message
        if amount > DAY_EXPENSE_MAX:
            raise ValueError(f"Расход за день — не больше {_rub(DAY_EXPENSE_MAX)}. Проверьте сумму; крупные платежи "
                             "записывайте в «Бухгалтерия» → «Расходы»")
        doc = bool(f.get("doc", True))
        f.update(method=method, comment=str(f.get("comment") or "").strip())
        if old:
            f.setdefault("date", old["date"])
        if method == METHODS[0]:
            self._check_drawer(f, old)
        eid = self.acc.save_expense(f, who)
        with self.db.tx() as c:
            c.execute("UPDATE expenses SET doc=?, login=COALESCE(login, ?) WHERE id=?", (1 if doc else 0, login or None, eid))
        self._cash_move(eid, method, who)
        return eid

    def _check_drawer(self, f, old):
        """М4: cash cannot leave the drawer if the program thinks it is not there — the shift would show a false shortage."""
        try:
            cur = self.fin.shift_current()["shift"]
        except Exception:  # noqa: BLE001 — no money tables in a bare database
            return
        if not cur:
            return  # no open shift: the expense is written down without the drawer
        try:
            amount = round(float(str(f.get("amount") or 0).replace(",", ".").replace(" ", "")), 2)
        except ValueError:
            return  # save_expense refuses it with its own message
        before = 0.0
        if old:
            mv = self.db.one("SELECT m.amount, s.status FROM cash_moves m JOIN cash_shifts s ON s.id=m.shift_id WHERE m.expense_id=?",
                             (old["id"],))
            if mv and mv["status"] != "open":
                return  # the closed shift keeps its count
            before = (mv or {}).get("amount") or 0.0
        if amount - before > cur["expected_cash"] + 0.009:
            raise ValueError(f"В кассе по расчёту {_rub(cur['expected_cash'])} — расход наличными больше. Если деньги в кассе есть, "
                             "сначала запишите их внесение («Касса» → «Внести»), или выберите другой способ оплаты расхода")

    def _cash_move(self, eid, method, who):
        """Keep the drawer right: one «Расход из кассы» per cash expense while the shift is open."""
        e = self.db.one("SELECT * FROM expenses WHERE id=?", (eid,))
        mv = self.db.one("SELECT m.* FROM cash_moves m JOIN cash_shifts s ON s.id=m.shift_id WHERE m.expense_id=? AND s.status='open'", (eid,))
        if method != METHODS[0]:
            if mv:
                with self.db.tx() as c:
                    c.execute("DELETE FROM cash_moves WHERE id=?", (mv["id"],))
            return
        if mv:
            with self.db.tx() as c:
                c.execute("UPDATE cash_moves SET amount=?, comment=? WHERE id=?", (e["amount"], f"{e['category']}: {e['comment'] or ''}".strip(": "), mv["id"]))
            return
        if self.db.one("SELECT 1 AS x FROM cash_moves WHERE expense_id=?", (eid,)):
            return  # the shift is already closed: its count must not change
        if not self.fin.shift_current()["shift"]:
            return  # no open shift — the expense is still written down
        # М4: not swallowed — _check_drawer() refused a sum larger than the drawer before the expense was saved
        self.fin.shift_move({"kind": "out", "amount": e["amount"], "reason": "Расход из кассы",
                             "comment": f"{e['category']}: {e['comment'] or ''}".strip(": ")}, who, eid)

    def delete(self, eid, login="", see_all=False):
        self._check_own(eid, login, see_all)
        with self.db.tx() as c:
            c.execute("""DELETE FROM cash_moves WHERE expense_id=? AND shift_id IN (SELECT id FROM cash_shifts WHERE status='open')""", (eid,))
        self.acc.delete_expense(eid)
        return True

    # ------------------------------------------------------------ the report --
    def report(self, day, cash=None, login=None, shifts=True) -> dict:
        """The day: all expenses (or one employee's: `login`), the cash by methods, the cash shifts."""
        rows = self.rows(day, login)
        doc = round(sum(r["amount"] for r in rows if r["doc"]), 2)
        nodoc = round(sum(r["amount"] for r in rows if not r["doc"]), 2)
        by_cat, by_user = {}, {}
        for r in rows:
            by_cat[r["category"]] = round(by_cat.get(r["category"], 0) + r["amount"], 2)
            by_user[r["user_name"] or "—"] = round(by_user.get(r["user_name"] or "—", 0) + r["amount"], 2)
        day_shifts = []
        if shifts:
            try:
                for s in self.db.q("SELECT id FROM cash_shifts WHERE substr(opened_at,1,10)=? OR substr(COALESCE(closed_at,''),1,10)=? "
                                   "ORDER BY opened_at", (day, day)):
                    day_shifts.append(self.fin.shift(s["id"]))
            except Exception:  # noqa: BLE001 — no money tables in a bare database
                day_shifts = []
        stock = None
        if shifts:  # 2.14.1: receipts and write-offs of the day, with and without documents (the owner's full report)
            try:
                from stock import Stock  # noqa: PLC0415
                stock = Stock(self.db).day_docs(day)
            except Exception:  # noqa: BLE001 — a bare database without the stock
                stock = None
        dp = None
        if shifts:  # 3.3: medical records of the day not transferred to Dentist Plus
            try:
                import dp_transfer  # noqa: PLC0415
                dp = dp_transfer.day_summary(self.db, day)
            except Exception:  # noqa: BLE001 — a bare database without records
                dp = None
        eq = None
        if shifts:  # 3.16: the equipment's service dates («Контроль сроков ТО», «ТО в отчёте за день»)
            try:
                from stock import Stock  # noqa: PLC0415
                eq = Stock(self.db).eq_due()
                eq = eq if eq["on"] and eq.get("to_report") and eq["items"] else None
            except Exception:  # noqa: BLE001 — a bare database without the equipment
                eq = None
        ct = None
        if shifts:  # 3.22: the cash handed over that day, and every transfer the recipient has not confirmed yet
            try:
                import cash_transfer  # noqa: PLC0415
                ct = cash_transfer.day_summary(self.db, day)
            except Exception:  # noqa: BLE001 — a bare database without the money tables
                ct = None
        return {"day": day, "rows": rows, "total": round(doc + nodoc, 2), "doc": doc, "nodoc": nodoc,
                "by_category": dict(sorted(by_cat.items(), key=lambda x: -x[1])), "by_user": by_user, "cash": cash or {}, "shifts": day_shifts,
                "stock": stock, "dp": dp, "eq": eq, "transfers": ct}

    def text(self, rep) -> str:
        c = rep["cash"] or {}
        lines = [f"Отчёт за {_fmt(rep['day'])}", ""]
        if c:
            lines.append(f"Поступило денег: {_rub(c.get('money_total', c.get('total', 0)))}")
            for m, v in (c.get("by_method") or {}).items():
                if v:
                    lines.append(f"  {m}: {_rub(v)}")
            if c.get("refunds"):
                lines.append(f"  Возвраты: {_rub(c['refunds'])}")
            ub = c.get("unbilled") or {}
            if ub.get("day_n"):  # 3.23: оплата лечения без услуг
                lines.append(f"  Оплаты лечения без услуг: {ub['day_n']} на {_rub(ub['day_sum'])}"
                             + (f", ждут сверки {ub['day_wait_n']} на {_rub(ub['day_wait_sum'])}" if ub.get("day_wait_n") else ", все сверены"))
            if ub.get("n"):
                lines.append(f"  Всего ждут сверки (врач ещё не внёс услуги): {ub['n']} на {_rub(ub['sum'])}")
            lines.append("")
        lines.append(f"Расходы за день: {_rub(rep['total'])} (с документами {_rub(rep['doc'])}, без документов {_rub(rep['nodoc'])})")
        for r in rep["rows"]:
            lines.append(f"  {r['created_at'][11:16]} {r['category']} — {_rub(r['amount'])}, {r['method']}"
                         + ("" if r["doc"] else ", без документа") + (f" — {r['comment']}" if r["comment"] else "")
                         + (f" ({r['user_name']})" if r["user_name"] else ""))
        if not rep["rows"]:
            lines.append("  расходов нет")
        for s in rep["shifts"]:
            lines += ["", f"Кассовая смена: открыта {s['opened_at'][11:16]} ({s.get('opened_by') or '—'})"
                      + (f", закрыта {s['closed_at'][11:16]} ({s.get('closed_by') or '—'})" if s.get("closed_at") else ", не закрыта"),
                      f"  Наличных по расчёту: {_rub(s.get('expected_cash'))}"
                      + (f", пересчитано: {_rub(s['counted_cash'])}, разница: {_rub(s.get('diff_cash'))}" if s.get("counted_cash") is not None else "")]
            if s.get("late_warning"):  # М5
                lines.append(f"  ВНИМАНИЕ: {s['late_warning']}")
        st = rep.get("stock")
        if st and (st["rows"] or st["service"]):
            lines += ["", f"Склад: приход {_rub(st['receipt'])}" + (f" (без документов {_rub(st['receipt_nodoc'])})" if st["receipt_nodoc"] else "")
                      + f", списание {_rub(st['writeoff'])}" + (f" (без документов {_rub(st['writeoff_nodoc'])})" if st["writeoff_nodoc"] else "")
                      + (f", по услугам {_rub(st['service'])}" if st["service"] else "")]
            for r in st["rows"]:
                lines.append(f"  {'Приход' if r['kind'] == 'receipt' else 'Списание'}{' № ' + r['number'] if r['number'] else ''} — {_rub(r['total'])}"
                             + (", без документа" if r["nodoc"] else "")
                             + (f" — {r['supplier_name']}" if r["supplier_name"] else f" — {r['reason']}" if r["reason"] else "")
                             + (f" ({r['user_name']})" if r["user_name"] else ""))
        eq = rep.get("eq")
        if eq:
            lines += ["", f"Оборудование: просрочено ТО и работ — {eq['overdue']}, в ближайшие {eq['days']} дн. — {eq['soon']}"]
            for x in eq["items"][:10]:
                lines.append(f"  {_fmt(x['date'])} {x['title']} — {x['name']}" + (f" ({x['inv_number']})" if x["inv_number"] else "")
                             + (", просрочено" if x["overdue"] else ""))
            if len(eq["items"]) > 10:
                lines.append(f"  и ещё {len(eq['items']) - 10}")
        if rep.get("transfers"):  # 3.22
            import cash_transfer  # noqa: PLC0415
            tl = cash_transfer.report_lines(rep["transfers"])
            if tl:
                lines += ["", *tl]
        if rep.get("dp"):
            import dp_transfer  # noqa: PLC0415
            dl = dp_transfer.report_lines(rep["dp"])
            if dl:
                lines += ["", *dl]
        lines += ["", f"{foot()} Файл Excel — во вложении."]
        return "\n".join(lines)

    def xlsx(self, rep) -> bytes:
        """3.22.1: the report as a workbook to read and print — «Сводка» (the main figures, money by methods, the cash shifts, the
        stock, the records, the equipment) and a sheet for every list: «Расходы», «Передачи», «Склад», «Оборудование»."""
        import xlsx  # noqa: PLC0415
        b = xlsx.Book()
        day, c, ct, st, eq, dp = rep["day"], rep["cash"] or {}, rep.get("transfers"), rep.get("stock"), rep.get("eq"), rep.get("dp")
        brand = config.BRAND.get("name") or "Клиника"
        sub = f"{brand} · {WEEKDAYS[date.fromisoformat(day).weekday()]} · сформирован {datetime.now():%d.%m.%Y %H:%M}"
        when = lambda at: at[11:16] if at[:10] == day else f"{_fmt(at)} {at[11:16]}"  # noqa: E731
        sheets = []

        s = b.sheet("Сводка", [46, 17, 17, 17, 17, 17])
        s.title(f"Отчёт за {_fmt(day)}", sub)
        main = []
        if c:
            main.append(("Поступило денег", c.get("money_total", c.get("total", 0)), "money", "good"))
        main.append(("Расходы за день", rep["total"], "money", ""))
        if rep["nodoc"]:
            main.append(("из них без документов", rep["nodoc"], "money", "bad"))
        if rep["shifts"]:
            last = rep["shifts"][-1]
            if last.get("closed_at") and last.get("counted_cash") is not None:
                main.append(("Наличных в кассе (пересчитано при закрытии)", last["counted_cash"], "money", ""))
            else:
                main.append(("Наличных в кассе по расчёту смены", last.get("expected_cash") or 0, "money", ""))
        if ct and ct["made"]:
            main.append(("Передано из кассы по актам (не расход)", ct["made_sum"], "money", ""))
        if ct and ct["open"]:
            main.append(("Не подтверждено получателями", ct["open_sum"], "money", "bad"))
        ub = c.get("unbilled") or {}
        if ub.get("day_n"):  # 3.23: оплата лечения без услуг
            main.append(("Оплаты лечения без услуг за день", ub["day_sum"], "money", ""))
        if ub.get("n"):
            main.append(("Ждут сверки (врач ещё не внёс услуги)", ub["sum"], "money", "bad"))
        s.section("Главное")
        s.pairs(main, big=True)

        if c:
            import loyalty  # noqa: PLC0415
            total = c.get("money_total", c.get("total", 0)) or 0
            rows = []
            for m, v in (c.get("by_method") or {}).items():
                if not v:
                    continue
                if m in (loyalty.CERT, loyalty.BONUS):
                    rows.append([(f"{m} (оплата не деньгами)", "muted"), (v, "muted"), ""])
                else:
                    rows.append([m, v, v / total if total else ""])
            if c.get("cert_sold"):
                rows.append(["Продано сертификатов", c["cert_sold"], c["cert_sold"] / total if total else ""])
            if c.get("refunds"):
                rows.append([("Возвраты пациентам", "bad"), (-c["refunds"], "bad"), ""])
            s.section("Поступления по способам оплаты")
            if rows:
                s.table(["Способ оплаты", "Сумма", "Доля"], ["text", "money", "pct"], rows, total=["Поступило денег", total, 1 if total else ""])
            else:
                s.note("За день оплат не было.")

        if rep["shifts"]:
            s.section("Кассовые смены")
            rows = []
            for sh in rep["shifts"]:
                diff = sh.get("diff_cash")
                rows.append([f"{when(sh['opened_at'])} — {when(sh['closed_at']) if sh.get('closed_at') else 'открыта'}",
                             sh.get("opened_by") or "—", sh.get("closed_by") or "—", sh.get("expected_cash") or 0,
                             sh.get("counted_cash") if sh.get("counted_cash") is not None else "",
                             "" if diff is None else (diff, "bad" if abs(diff) >= 0.01 else "good")])
            s.table(["Смена", "Открыл(а)", "Закрыл(а)", "По расчёту", "Пересчитано", "Разница"],
                    ["text", "text", "text", "money", "money", "money"], rows)
            for sh in rep["shifts"]:
                if sh.get("late_warning"):
                    s.note("Внимание: " + sh["late_warning"])

        if st and (st["rows"] or st["service"]):
            s.section("Склад")
            s.pairs([("Приход", st["receipt"], "money", "", f"без документов {_rub(st['receipt_nodoc'])}" if st["receipt_nodoc"] else ""),
                     ("Списание", st["writeoff"], "money", "", f"без документов {_rub(st['writeoff_nodoc'])}" if st["writeoff_nodoc"] else ""),
                     ("Списано по услугам", st["service"], "money", "")])
        if dp and (dp["total"] or dp["window"]):
            s.section("Медкарта и Dentist Plus")
            s.pairs([("Записей в медкарте за день", dp["total"], "int", ""),
                     ("Не перенесено в Dentist Plus", dp["pending"], "int", "bad" if dp["pending"] else "good")]
                    + [(x["doctor_name"], x["n"], "int", "indent") for x in dp["by_doctor"]]
                    + ([(f"Не перенесено за {dp['days']} дн. всего", dp["window"], "int", "bad")] if dp["window"] > dp["pending"] else []))
        if eq:
            s.section("Оборудование: сроки ТО и работ")
            s.pairs([("Просрочено", eq["overdue"], "int", "bad" if eq["overdue"] else "good"),
                     (f"В ближайшие {eq['days']} дн.", eq["soon"], "int", "")])

        # --- the lists
        e = b.sheet("Расходы")
        sheets.append("Расходы")
        e.title(f"Расходы за {_fmt(day)}", sub)
        rows = [[r["created_at"][11:16], r["category"], r["amount"], r["method"], "есть" if r["doc"] else ("нет", "bad"),
                 r["comment"] or "", r["user_name"] or ""] for r in rep["rows"]]
        if rows:
            e.table(["Время", "Статья", "Сумма", "Как оплачено", "Документ", "На что", "Кто внёс"],
                    ["center", "text", "money", "text", "center", "text", "text"], rows,
                    total=["Итого", f"{len(rows)} {_plural(len(rows), 'расход', 'расхода', 'расходов')}", rep["total"]], filter=True, freeze=True)
            e.section("По статьям")
            e.table(["Статья", "Сумма", "Доля"], ["text", "money", "pct"],
                    [[k, v, v / rep["total"] if rep["total"] else ""] for k, v in rep["by_category"].items()],
                    total=["Итого", rep["total"], 1 if rep["total"] else ""])
            e.pairs([("С документами", rep["doc"], "money", ""), ("Без документов", rep["nodoc"], "money", "bad" if rep["nodoc"] else "")])
        else:
            e.note("Расходов за день нет.")

        if ct:
            import cash_transfer  # noqa: PLC0415
            t = b.sheet("Передачи")
            sheets.append("Передачи")
            t.title(f"Передачи денег из кассы за {_fmt(day)}", "Передача — не расход клиники: деньги меняют место хранения")
            heads = ["№ акта", "Когда", "Сумма", "Передал(а)", "Получил(а)", "Куда", "Состояние", "Основание"]
            kinds = ["text", "center", "money", "text", "text", "text", "text", "text"]
            mark = {"confirmed": "good", "returned": "muted", "rejected": "bad", "pending": "bad"}

            def row(x):
                return [x["number"], when(x["created_at"]), x["amount"], x["created_by"] or "—", x["to_name"] or "—",
                        cash_transfer.DESTS.get(x["dest"], ""), (x["status_title"], mark.get(x["status"], "")),
                        x.get("reject_reason") if x["status"] == "rejected" else (x["comment"] or "")]
            if ct["made"]:
                t.section("За день")
                t.table(heads, kinds, [row(x) for x in ct["made"]], total=["Итого", "", ct["made_sum"]], freeze=False)
            if ct["open"]:
                t.section("Не подтверждены получателем (за все дни)")
                t.table(heads, kinds, [row(x) for x in ct["open"]], total=["Итого", "", ct["open_sum"]])

        if st and st["rows"]:
            k = b.sheet("Склад")
            sheets.append("Склад")
            k.title(f"Склад за {_fmt(day)}: приход и списание", sub)
            k.table(["Документ", "Сумма", "Документ есть", "Поставщик или причина", "Кто"], ["text", "money", "center", "text", "text"],
                    [[("Приход" if r["kind"] == "receipt" else "Списание") + (f" № {r['number']}" if r["number"] else ""), r["total"] or 0,
                      ("нет", "bad") if r["nodoc"] else "есть", r["supplier_name"] or r["reason"] or "", r["user_name"] or ""] for r in st["rows"]],
                    filter=True, freeze=True)

        if eq:
            q = b.sheet("Оборудование")
            sheets.append("Оборудование")
            q.title("Оборудование: сроки ТО и работ", f"на {_fmt(day)} · просрочено {eq['overdue']}, в ближайшие {eq['days']} дн. — {eq['soon']}")
            q.table(["Срок", "Работа", "Оборудование", "Инв. №", "Состояние"], ["center", "text", "text", "center", "text"],
                    [[_fmt(x["date"]), x["title"], x["name"], x["inv_number"] or "", ("просрочено", "bad") if x["overdue"] else "скоро"]
                     for x in eq["items"]], filter=True, freeze=True)

        s.blank(10)
        s.note("Подробно — на листах: " + ", ".join(f"«{n}»" for n in sheets) + ". " + foot())
        return b.bytes()

    # ------------------------------------------------------------ sending --
    def send(self, day, cash=None, who="", force=False) -> dict:
        """Send the report of the day to every channel that is on (mail, Telegram). A channel that already got this day
        is skipped unless `force`. Raises ValueError with a plain reason when a channel failed (it is tried again later)."""
        import json  # noqa: PLC0415
        if is_demo():  # 3.24: the demo's numbers never reach the owner
            raise ValueError(DEMO_OFF)
        s = settings()
        chans = channels(s)
        if not chans:
            raise ValueError("Отправка отчёта не настроена: Настройки → «Отчёты владельцу» → «Отчёт за день»")
        st = self.report_state(day)
        done = json.loads(st["channels"] or "{}") if st and st.get("channels") else ({"mail": "sent"} if st and st["status"] == "sent" else {})
        todo = chans if force else [c for c in chans if done.get(c) != "sent"]
        if not todo:
            return st
        if not self._sending.acquire(timeout=1):
            raise ValueError("Отчёт уже отправляется")
        try:
            rep = self.report(day, cash)
            text, data, fname = self.text(rep), self.xlsx(rep), f"Отчёт {_fmt(day)}.xlsx"
            errs, where = [], dict(json.loads(st["sent_to"]) if st and str(st.get("sent_to") or "").startswith("{") else {})
            for ch in todo:
                try:
                    if ch == "mail":
                        to = _emails(s["to"])
                        if not to or not s["login"] or not s["pass_enc"]:
                            raise ValueError("почта не настроена")
                        self._mail(s, rep, text, data, fname, to)
                        where["mail"] = ", ".join(to)
                    else:
                        err = deliver_tg(s, f"{_title(rep)}\n\n{text}", data, fname, done, where, force)
                        if err:
                            raise TgError(err)
                    done[ch] = "sent"
                except (OSError, smtplib.SMTPException, TgError, ValueError) as e:
                    done[ch] = "error"
                    errs.append(("почта: " if ch == "mail" else "Telegram: ") + (_why(e) if ch == "mail" else str(e)))
            ok = all(done.get(c) == "sent" for c in chans)
            st = self._mark(day, "sent" if ok else "error", where, who, "; ".join(errs) or None, rep, done)
            if errs:
                part = [c for c in todo if done.get(c) == "sent"]
                head = f"Отчёт ушёл {'на почту' if part == ['mail'] else 'в Telegram'}, но не везде" if part else "Отчёт не отправлен"
                raise ValueError(f"{head}: {'; '.join(errs)}. Программа повторит отправку сама.")
            return st
        finally:
            self._sending.release()

    def _mail(self, s, rep, text, data, fname, to):
        msg = EmailMessage()
        clinic = config.BRAND.get("name") or "Клиника"
        msg["Subject"] = _title(rep)
        msg["From"] = formataddr((clinic, s["login"]))
        msg["To"] = ", ".join(to)
        msg["Message-ID"] = make_msgid()
        msg.set_content(text)
        msg.add_attachment(data, maintype="application", subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=fname)
        self._smtp(s, msg)

    @staticmethod
    def _smtp(s, msg):
        ctx = ssl.create_default_context()
        try:
            import certifi  # noqa: PLC0415
            ctx.load_verify_locations(certifi.where())
        except Exception:  # noqa: BLE001
            pass
        port = int(s["port"] or 465)
        if s["security"] == "ssl":
            srv = smtplib.SMTP_SSL(s["host"], port, timeout=30, context=ctx)
        else:
            srv = smtplib.SMTP(s["host"], port, timeout=30)
            if s["security"] == "starttls":
                srv.starttls(context=ctx)
        try:
            pw = secret(s, "pass_enc")
            if not pw:
                raise ValueError("пароль почты сохранён на другом компьютере и здесь не читается — введите его в настройках заново")
            srv.login(s["login"], pw)
            srv.send_message(msg)
        finally:
            try:
                srv.quit()
            except Exception:  # noqa: BLE001
                pass

    def _mark(self, day, status, where, who, err, rep, done):
        import json  # noqa: PLC0415
        with self.db.tx() as c:
            c.execute("""INSERT INTO day_reports(day, status, sent_at, sent_to, by, error, totals, updated_at, channels, sender)
                         VALUES(?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(day) DO UPDATE SET status=excluded.status, sent_at=excluded.sent_at, sent_to=excluded.sent_to,
                         by=excluded.by, error=excluded.error, totals=excluded.totals, updated_at=excluded.updated_at, channels=excluded.channels,
                         sender=excluded.sender""",
                      (day, status, _now() if status == "sent" else None, json.dumps(where, ensure_ascii=False), who or "", err,
                       json.dumps({"total": rep["total"], "nodoc": rep["nodoc"]}), _now(), json.dumps(done), computer()))
        return self.report_state(day)

    def report_state(self, day):
        import json  # noqa: PLC0415
        r = self.db.one("SELECT * FROM day_reports WHERE day=?", (day,))
        if r:
            try:
                w = json.loads(r["sent_to"]) if str(r["sent_to"] or "").startswith("{") else {"mail": r["sent_to"]}
            except ValueError:
                w = {}
            r["where"] = " · ".join(f"{'почта' if k == 'mail' else 'Telegram'}: {v}" for k, v in w.items() if v)
        return r

    def due(self, now=None) -> list[str]:
        """Days whose report should go now: today after the set time, and up to 3 earlier days that did not go. None in the demo."""
        s = settings()
        if not channels(s) or is_demo():
            return []
        now = now or datetime.now()
        out = []
        for back in range(3, 0, -1):
            d = (now.date() - timedelta(days=back)).isoformat()
            st = self.report_state(d)
            if st and st["status"] == "error":
                out.append(d)
        today = now.date().isoformat()
        st = self.report_state(today)
        if now.strftime("%H:%M") >= s["time"] and not (st and st["status"] == "sent"):
            out.append(today)
        return out

    def tick(self, cash_for, who="Программа"):
        """Called often (the status of the program): at most every 5 minutes sends what is due (on the computer that sends,
        sends_here), in the background; a recipient who opened a «start» link of the clinic is added (on any computer)."""
        if time.time() - self._last_tick < 300:
            return
        self._last_tick = time.time()
        days = self.due() if sends_here(self.db) else []
        poll = invites_open()
        if not days and not poll:
            return

        def run():
            if poll:
                try:
                    tg_poll()
                except Exception:  # noqa: BLE001
                    log.exception("telegram invites")
            for d in days:
                try:
                    self.send(d, cash_for(d), who)
                except ValueError as e:
                    log.info("day report %s: %s", d, e)
        threading.Thread(target=run, name="day-report", daemon=True).start()


def _why(e) -> str:
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return "почтовый сервер не принял логин или пароль (нужен пароль приложения, а не обычный пароль ящика)"
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return "почтовый сервер не принял адрес получателя"
    if isinstance(e, (TimeoutError, ConnectionError, OSError)) and not isinstance(e, smtplib.SMTPException):
        return "нет связи с почтовым сервером"
    return f"ошибка почты ({e.__class__.__name__})"


def foot() -> str:
    """3.24: the foot of a report says which program and which computer sent it (a report the owner did not trust was found to
    come from a computer outside the clinic)."""
    pc = computer()
    return f"Отчёт отправлен программой {config.BRAND.get('name') or ''}".rstrip() + (f" с компьютера «{pc}»" if pc else "") + "."


def _title(rep) -> str:
    return f"{config.BRAND.get('name') or 'Клиника'}: отчёт за {_fmt(rep['day'])} — расходы {_rub(rep['total'])}"


# ---------------------------------------------------------------- Telegram --
class TgError(Exception):
    pass


def _tg(token, method, data=None, files=None, timeout=30):
    """One Bot API call → its «result». Errors in plain words."""
    import requests  # noqa: PLC0415
    if not token:
        raise TgError("не указан токен бота")
    try:
        r = requests.post(f"{TG_API}/bot{token}/{method}", data=data, files=files, timeout=timeout)
    except requests.RequestException as e:
        raise TgError("нет связи с Telegram") from e
    try:
        j = r.json()
    except ValueError:
        j = {}
    if r.status_code == 401 or r.status_code == 404:
        raise TgError("Telegram не принял токен бота — скопируйте его из @BotFather заново")
    if r.status_code == 403:
        raise TgError("бот не может написать получателю: получатель должен открыть бота и нажать «Старт» (или бот заблокирован)")
    if not j.get("ok"):
        raise TgError(f"Telegram ответил ошибкой: {str(j.get('description') or r.status_code)[:120]}")
    return j.get("result")


def tg_check(token) -> dict:
    """The bot behind the token: {'username', 'name', 'link'}."""
    me = _tg(token, "getMe", timeout=15)
    return {"username": me.get("username") or "", "name": me.get("first_name") or "", "link": f"https://t.me/{me.get('username') or ''}"}


def tg_chats(token) -> list[dict]:
    """Who wrote to the bot lately (pressed «Старт»): [{'id', 'name'}] — the owner picks who gets the report."""
    out = {}
    for u in _tg(token, "getUpdates", {"timeout": 0, "allowed_updates": '["message","my_chat_member"]'}, timeout=20) or []:
        m = u.get("message") or (u.get("my_chat_member") or {})
        c = m.get("chat") or {}
        if c.get("id") is None:
            continue
        out[c["id"]] = {"id": c["id"], "name": _chat_name(c)}
    return list(out.values())


def _chat_name(c) -> str:
    name = " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x) or c.get("title") or ""
    if c.get("username"):
        name = f"{name} (@{c['username']})".strip()
    return (name or str(c.get("id") or ""))[:80]


def tg_send(token, chat_ids, text, data=None, fname="Отчёт.xlsx") -> list[str]:
    """The report text (in parts of up to 3900 characters) and the Excel file to every chat. → chat names."""
    if not chat_ids:
        raise TgError("не выбрано, кому отправлять")
    parts = _parts(text)
    return [_tg_one(token, cid, parts, data, fname) for cid in chat_ids]


def _parts(text) -> list[str]:
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > TG_LIMIT:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def _tg_one(token, cid, parts, data=None, fname="Отчёт.xlsx") -> str:
    res = None
    for p in parts:
        res = _tg(token, "sendMessage", {"chat_id": cid, "text": p, "disable_web_page_preview": "true"})
    if data:
        _tg(token, "sendDocument", {"chat_id": cid}, files={"document": (fname, data,
                                                                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, timeout=60)
    chat = (res or {}).get("chat") or {}
    return " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("title") or ""


def tg_ready(s=None) -> bool:
    """3.22: the clinic's bot is set up and this computer can read its token."""
    s = s or settings()
    return bool(s["tg_on"] and s["tg_chats"] and secret(s, "tg_token_enc"))


def tg_notify(text) -> bool:
    """3.22: a short message (not a report) to every recipient of the reports — the director hears of a transfer of cash that is not
    confirmed. → True when at least one recipient got it (then it is not sent again). Never from the demo (3.24)."""
    s = settings()
    if not tg_ready(s) or is_demo():
        return False
    token, ok = secret(s, "tg_token_enc"), False
    for c in s["tg_chats"]:
        try:
            _tg(token, "sendMessage", {"chat_id": c["id"], "text": str(text)[:TG_LIMIT], "disable_web_page_preview": "true"})
            ok = True
        except TgError as e:
            log.info("telegram note to %s: %s", c.get("id"), e)
            if str(e).startswith("нет связи"):
                break
    return ok


def deliver_tg(s, text, data, fname, done, where, force=False):
    """3.21.3: the report to every recipient that has not got it yet (`done['tg_ok']`, kept with the report's state): a retry
    after one recipient failed does not send it again to the others. `done['tg']`, `where['tg']` are updated.
    → the errors in plain words, None when everyone has it."""
    chats = s["tg_chats"]
    if not chats:
        raise TgError("не выбрано, кому отправлять")
    token = secret(s, "tg_token_enc")
    if not token:
        raise TgError("токен бота сохранён на другом компьютере и здесь не читается — вставьте его в настройках заново")
    ok = [] if force else [i for i in done.get("tg_ok") or [] if isinstance(i, int)]
    parts, errs = _parts(text), []
    for c in chats:
        if c["id"] in ok:
            continue
        try:
            _tg_one(token, c["id"], parts, data, fname)
            ok.append(c["id"])
        except TgError as e:
            errs.append(f"{c.get('name') or c['id']} — {e}")
            if str(e).startswith("нет связи"):
                break  # no internet: the others are not tried one by one
    names = {c["id"]: c.get("name") or str(c["id"]) for c in chats}
    done["tg_ok"] = ok
    done["tg"] = "error" if errs else "sent"
    where["tg"] = ", ".join(names.get(i, str(i)) for i in ok)
    return "; ".join(errs) or None


# ---------------------------------------------------- 3.21.3: a recipient adds themselves by a link --
def _invites(rows=None) -> dict:
    rows = _rows() if rows is None else rows
    return {v["code"]: v for k, v in (rows or {}).items() if k.startswith("invite:") and isinstance(v, dict) and v.get("code")}


def invites_open() -> bool:
    now = _now()
    return any((v.get("until") or "") > now for v in _invites().values())


def _qr(link) -> str:
    try:
        import segno  # noqa: PLC0415
        return segno.make(link, error="m").png_data_uri(scale=6, border=2)
    except Exception:  # noqa: BLE001 — no QR without the library: the link is shown as text
        return ""


def tg_invite(token="", who="") -> dict:
    """A link t.me/<bot>?start=<code> (and its QR) for one more recipient: the person opens it, presses «Старт», and the
    program adds that chat by the code (tg_poll). The link works for a day; anyone who has it can join — it is shown only
    in Settings. A token typed into the window (not saved yet) is saved with it."""
    if _DB is None:
        raise ValueError("Нет базы клиники")
    s = settings()
    typed = "".join(str(token or "").split())
    tok = typed or secret(s, "tg_token_enc")
    if not tok:
        raise ValueError("Вставьте токен бота от @BotFather" if not s["tg_token_enc"] else
                         "Токен бота сохранён на другом компьютере и здесь не читается — вставьте его заново")
    try:
        bot = tg_check(tok)
    except TgError as e:
        raise ValueError(str(e)[0].upper() + str(e)[1:]) from e
    if not bot["username"]:
        raise ValueError("Telegram не назвал имя бота — проверьте токен")
    if typed and typed != secret(s, "tg_token_enc"):
        if ":" not in typed:
            raise ValueError("Токен бота выглядит так: 1234567890:AA… — скопируйте его из сообщения @BotFather целиком")
        _store({**s, "tg_token_enc": _seal("tg_token_enc", typed), "tg_bot": bot["username"], "tg_chats": [], "tg_on": False},
               {"tg_token_enc": _seal("tg_token_enc", typed)}, forget=True)
    elif s["tg_bot"] != bot["username"]:
        _store({**settings(), "tg_bot": bot["username"]}, {})
    code = secrets.token_urlsafe(9)  # 12 characters of A-Z a-z 0-9 _ - : what a «start» link carries
    until = (datetime.now() + timedelta(hours=INVITE_H)).strftime("%Y-%m-%d %H:%M:%S")
    with _DB.tx() as c:
        _put(c, f"invite:{code}", {"code": code, "at": _now(), "until": until, "by": who or ""})
    link = f"https://t.me/{bot['username']}?start={code}"
    return {"code": code, "link": link, "qr": _qr(link), "until": until, "bot": bot["username"]}


_POLL = threading.Lock()  # the window with the link and the status may ask at the same moment: one «Готово» per person


def tg_poll(who="") -> list[dict]:
    """Chats that opened the bot by a link of the clinic (the message «/start <code>»): added to the recipients, the link is
    used up, Telegram goes on if it was off, the person reads that the reports will come. Expired links go. → the new ones."""
    if _DB is None:
        return []
    with _POLL:
        return _tg_poll(who)


def _tg_poll(who):
    rows = _rows() or {}
    now = _now()
    inv = _invites(rows)
    live = {c: v for c, v in inv.items() if (v.get("until") or "") > now}
    gone = [c for c in inv if c not in live]
    if gone:
        with _DB.tx() as c:
            for code in gone:
                c.execute("DELETE FROM report_settings WHERE k=?", (f"invite:{code}",))
    if not live:
        return []
    s = settings()
    tok = secret(s, "tg_token_enc")
    if not tok:
        return []
    try:
        ups = _tg(tok, "getUpdates", {"timeout": 0, "allowed_updates": '["message","my_chat_member"]'}, timeout=20) or []
    except TgError:
        return []
    have = {c["id"] for c in s["tg_chats"]}
    added, used = [], set()
    for u in ups:
        m = u.get("message") or {}
        words = str(m.get("text") or "").split()
        if len(words) != 2 or words[0] != "/start" or words[1] not in live or words[1] in used:
            continue
        ch = m.get("chat") or {}
        if ch.get("id") is None:
            continue
        used.add(words[1])
        if ch["id"] not in have and len(have) < 10:
            have.add(ch["id"])
            added.append({"id": ch["id"], "name": _chat_name(ch), "at": now, "by": live[words[1]].get("by") or who, "how": "link"})
    if not used:
        return []
    with _DB.tx() as c:
        for code in used:
            c.execute("DELETE FROM report_settings WHERE k=?", (f"invite:{code}",))
        for a in added:
            _put(c, f"chat:{a['id']}", a)
        if added and not s["tg_on"]:
            _put(c, "conf", {**{k: s[k] for k in CONF_KEYS}, "tg_on": True})
    name = config.BRAND.get("name") or ""
    for a in added:
        try:
            _tg(tok, "sendMessage", {"chat_id": a["id"], "text": "Готово: сюда будут приходить отчёты клиники" + (f" «{name}»" if name else "")
                                     + " — за день, за неделю и за месяц, с файлом Excel."})
        except TgError:
            pass
    return added
