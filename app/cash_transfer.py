"""3.22: «Передача денежных средств» — an administrator hands cash from the drawer to a named person, the program prints an act
of transfer in two copies, and the recipient confirms the receipt under their own account.

A clinic asked for it (5 screens of a spec, «Обязательные требования программисту»):
* every sum that leaves the drawer has a specific recipient and a confirmation. The recipient is an employee with the right
  «Касса: получение переданных денег» and confirms under their own login; a cash collector («Инкассатору») has no login —
  the director confirms such a transfer, with the collector's receipt or the signed act attached;
* not more than the drawer holds by the count of the open cash shift; partial and repeated transfers during a day;
* a transfer to the director is not an expense of the clinic, it is a move of money between places of storage: it never
  goes to `expenses`, the profit and loss or the day's expenses;
* from the moment of the transfer the money is out of the drawer, and until the recipient confirms it is counted
  separately, «в процессе передачи»: never in the drawer and with the recipient at once;
* a finished transfer (confirmed, or returned to the drawer) is never changed or deleted: the program has no such call, and
  triggers of the database refuse it (replication, which must converge, and leaving the demo are let through);
* the director is told of unconfirmed transfers: in the program, in the day report and by the clinic's Telegram bot;
* every step is a row of `cash_transfer_log` (append-only, «журнал финансового контроля») and a line of the action journal.

Offline and replication. Every computer works alone and the rows meet later, merged field by field. The state of a transfer is
therefore not a stored field: it follows from its timestamps by one rule, the same on every computer — a confirmation wins
(the recipient counted the money), then a return to the drawer, then a refusal; nothing — pending. A return made on one
computer while the recipient confirmed on another is not counted (the drawer gets nothing back) and is shown as a conflict.
The drawer's figures are computed from the transfers themselves (Finance._shift_numbers → shift_effect), so no extra rows of
`cash_moves` can ever count the same money twice.

The number of the act is «<series>-<six digits>». The series is this computer's: the first hex digits of its node id, longer when
another computer of the clinic is known to start with the same digits; the digits count this computer's acts. Two computers
working without the network never give the same number."""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import date, datetime, timedelta

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS cash_transfers(
    id TEXT PRIMARY KEY, number TEXT, series TEXT, seq INTEGER, node TEXT,
    created_at TEXT, created_by TEXT, created_login TEXT, created_pos TEXT, shift_id TEXT, amount REAL,
    to_kind TEXT, to_login TEXT, to_name TEXT, to_pos TEXT, to_note TEXT, dest TEXT, comment TEXT,
    confirmed_at TEXT, confirmed_by TEXT, confirmed_login TEXT, confirm_note TEXT,
    rejected_at TEXT, rejected_by TEXT, rejected_login TEXT, reject_reason TEXT,
    returned_at TEXT, returned_by TEXT, returned_login TEXT, return_reason TEXT, return_shift_id TEXT,
    remind_at TEXT, reject_note_at TEXT);
CREATE INDEX IF NOT EXISTS ix_ct_created ON cash_transfers(created_at);
CREATE INDEX IF NOT EXISTS ix_ct_shift ON cash_transfers(shift_id);
CREATE TABLE IF NOT EXISTS cash_transfer_log(
    id TEXT PRIMARY KEY, transfer_id TEXT, at TEXT, action TEXT, by TEXT, login TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_ctl_transfer ON cash_transfer_log(transfer_id);
CREATE INDEX IF NOT EXISTS ix_ctl_at ON cash_transfer_log(at);
CREATE TABLE IF NOT EXISTS cash_transfer_files(
    id TEXT PRIMARY KEY, transfer_id TEXT, file_id TEXT, title TEXT, at TEXT, by TEXT, login TEXT);
CREATE INDEX IF NOT EXISTS ix_ctf_transfer ON cash_transfer_files(transfer_id);
CREATE TABLE IF NOT EXISTS sync_state(k TEXT PRIMARY KEY, v TEXT);
INSERT OR IGNORE INTO sync_state(k, v) VALUES('applying', '0');
"""
# A change made here by the program (not a row that replication applies, not the demo being left: demo_sandbox sets the flag)
LOCAL = ("COALESCE((SELECT v FROM sync_state WHERE k='applying'), '0')='0' "
         "AND NOT EXISTS (SELECT 1 FROM db_flags WHERE k='ct_unguard')")
UNGUARD = "ct_unguard"  # db_flags: demo_sandbox restores the tables as they were before the demo
GUARDS = f"""
CREATE TRIGGER IF NOT EXISTS ct_keep_u BEFORE UPDATE ON cash_transfers
    WHEN (OLD.confirmed_at IS NOT NULL OR OLD.returned_at IS NOT NULL) AND {LOCAL}
    BEGIN SELECT RAISE(ABORT, 'Передача денег завершена — её нельзя изменить'); END;
CREATE TRIGGER IF NOT EXISTS ct_keep_d BEFORE DELETE ON cash_transfers WHEN {LOCAL}
    BEGIN SELECT RAISE(ABORT, 'Передачу денег нельзя удалить'); END;
CREATE TRIGGER IF NOT EXISTS ctl_keep_u BEFORE UPDATE ON cash_transfer_log WHEN {LOCAL}
    BEGIN SELECT RAISE(ABORT, 'Журнал финансового контроля не изменяется'); END;
CREATE TRIGGER IF NOT EXISTS ctl_keep_d BEFORE DELETE ON cash_transfer_log WHEN {LOCAL}
    BEGIN SELECT RAISE(ABORT, 'Журнал финансового контроля не изменяется'); END;
CREATE TRIGGER IF NOT EXISTS ctf_keep_u BEFORE UPDATE ON cash_transfer_files WHEN {LOCAL}
    BEGIN SELECT RAISE(ABORT, 'Документ передачи денег не изменяется'); END;
CREATE TRIGGER IF NOT EXISTS ctf_keep_d BEFORE DELETE ON cash_transfer_files WHEN {LOCAL}
    BEGIN SELECT RAISE(ABORT, 'Документ передачи денег нельзя убрать'); END;
"""

KINDS = {"director": "Директору", "manager": "Менеджеру", "admin": "Другому администратору", "collector": "Инкассатору",
         "other": "Другому уполномоченному сотруднику"}
DESTS = {"main_cash": "Основная касса клиники", "director_safe": "Сейф директора", "bank": "Для внесения на расчётный счёт",
         "other_cash": "Другая операционная касса", "accountable": "Под отчёт сотруднику"}
DEST_FOR = {"director": "director_safe", "manager": "main_cash", "admin": "other_cash", "collector": "bank", "other": "accountable"}
STATUS = {"pending": "В процессе передачи", "rejected": "Получатель не подтвердил", "confirmed": "Передача завершена",
          "returned": "Возвращена в кассу"}
OPEN = ("pending", "rejected")
REMIND_H = 2      # the director hears in Telegram of a transfer not confirmed for this long
MAX_SUM = 100_000_000
MANAGERISH = ("менедж", "управл")  # a position named so is offered under «Менеджеру»
# the state of a transfer by its timestamps — the same rule on every computer (the module's text)
ST = ("CASE WHEN t.confirmed_at IS NOT NULL THEN 'confirmed' WHEN t.returned_at IS NOT NULL THEN 'returned' "
      "WHEN t.rejected_at IS NOT NULL THEN 'rejected' ELSE 'pending' END")
_LOCK = threading.Lock()  # one check of the drawer and one number at a time on this computer


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _rub(x):
    return f"{x:,.2f}".replace(",", " ").replace(".00", "") + " ₽"


def _fmt(d):
    d = str(d or "")[:10]
    return f"{d[8:10]}.{d[5:7]}.{d[:4]}" if len(d) == 10 else d


def _plural(n, one, few, many):
    n = abs(int(n))
    return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def _text(v, n=300):
    return " ".join(str(v or "").split())[:n]


def state(t) -> str:
    """The state of a transfer row (a dict) by the rule of the module."""
    if t.get("confirmed_at"):
        return "confirmed"
    if t.get("returned_at"):
        return "returned"
    if t.get("rejected_at"):
        return "rejected"
    return "pending"


def _has(db, table):
    return bool(db.one("SELECT 1 AS x FROM sqlite_master WHERE type='table' AND name=?", (table,)))


def install(db):
    with db._lock:
        db.conn.executescript(SCHEMA)
        db.conn.executescript(GUARDS)
        db.conn.commit()


# ------------------------------------------------------------------ the drawer --
def shift_effect(db, shift_id) -> dict:
    """What the transfers did to the drawer of one cash shift: the money that left it (every transfer made in the shift, whatever
    became of it later) and the money returned into it (a transfer returned in this shift and not confirmed after all)."""
    if not _has(db, "cash_transfers"):
        return {"out": 0.0, "back": 0.0, "rows": []}
    out = db.q("SELECT * FROM cash_transfers WHERE shift_id=? ORDER BY created_at", (shift_id,))
    back = db.q("SELECT * FROM cash_transfers WHERE return_shift_id=? AND returned_at IS NOT NULL AND confirmed_at IS NULL "
                "ORDER BY returned_at", (shift_id,))
    rows = [{"id": t["id"], "at": t["created_at"], "kind": "out", "amount": t["amount"], "transfer": t["number"],
             "reason": f"Передача денег № {t['number']}", "comment": f"{KINDS.get(t['to_kind'], '')} {t['to_name'] or ''}".strip(),
             "by": t["created_by"] or ""} for t in out]
    rows += [{"id": t["id"] + ":back", "at": t["returned_at"], "kind": "in", "amount": t["amount"], "transfer": t["number"],
              "reason": f"Возврат передачи № {t['number']}", "comment": t["return_reason"] or "", "by": t["returned_by"] or ""}
             for t in back]
    return {"out": round(sum(t["amount"] or 0 for t in out), 2), "back": round(sum(t["amount"] or 0 for t in back), 2),
            "rows": rows}


def in_transit(db) -> dict:
    """Money out of the drawer and not confirmed by anyone yet (pending, and refused by the recipient: not settled)."""
    if not _has(db, "cash_transfers"):
        return {"sum": 0.0, "n": 0, "rejected": 0}
    r = db.one(f"""SELECT COUNT(*) AS n, COALESCE(SUM(amount),0) AS s, SUM(CASE WHEN {ST}='rejected' THEN 1 ELSE 0 END) AS rj
                   FROM cash_transfers t WHERE {ST} IN ('pending','rejected')""")
    return {"sum": round(r["s"] or 0, 2), "n": r["n"] or 0, "rejected": r["rj"] or 0}


def cashflow_moves(db, a, b) -> list[dict]:
    """For the cash flow (finreport): the money that left the drawer by transfers and came back, as moves of the cash account."""
    if not _has(db, "cash_transfers"):
        return []
    out = [{"at": t["created_at"], "kind": "out", "amount": t["amount"], "reason": "Передача денег: " + DESTS.get(t["dest"], "—")}
           for t in db.q("SELECT * FROM cash_transfers WHERE created_at>=? AND created_at<?", (a, b))]
    out += [{"at": t["returned_at"], "kind": "in", "amount": t["amount"], "reason": "Возврат передачи денег"}
            for t in db.q("SELECT * FROM cash_transfers WHERE returned_at>=? AND returned_at<? AND confirmed_at IS NULL", (a, b))]
    return out


def day_summary(db, day) -> dict | None:
    """For the day report: the transfers made that day and every transfer still not confirmed."""
    if not _has(db, "cash_transfers"):
        return None
    made = db.q("SELECT * FROM cash_transfers WHERE substr(created_at,1,10)=? ORDER BY created_at", (day,))
    open_ = db.q(f"SELECT * FROM cash_transfers t WHERE {ST} IN ('pending','rejected') ORDER BY created_at")
    if not made and not open_:
        return None
    for t in made + open_:
        st = state(t)
        t["status"], t["status_title"] = st, STATUS[st]
    return {"made": made, "open": open_, "made_sum": round(sum(t["amount"] for t in made), 2),
            "open_sum": round(sum(t["amount"] for t in open_), 2)}


def report_lines(s) -> list[str]:
    if not s:
        return []
    lines = []
    if s["made"]:
        lines.append(f"Передачи денег из кассы за день: {len(s['made'])} на {_rub(s['made_sum'])} (не расход: деньги сменили место хранения)")
        for t in s["made"]:
            lines.append(f"  {t['created_at'][11:16]} № {t['number']} — {_rub(t['amount'])}: {t['created_by'] or '—'} → {t['to_name'] or '—'}"
                         f" ({DESTS.get(t['dest'], '').lower()}) — {t['status_title'].lower()}")
    if s["open"]:
        n = len(s["open"])
        lines.append(f"ВНИМАНИЕ: не {_plural(n, 'подтверждена', 'подтверждены', 'подтверждены')} получателем {n} "
                     f"{_plural(n, 'передача', 'передачи', 'передач')} на {_rub(s['open_sum'])} — деньги в процессе передачи")
        for t in s["open"]:
            lines.append(f"  № {t['number']} от {_fmt(t['created_at'])} {t['created_at'][11:16]} — {_rub(t['amount'])}: "
                         f"{t['created_by'] or '—'} → {t['to_name'] or '—'}"
                         + (f"; получатель: «{t['reject_reason']}»" if t["status"] == "rejected" else ""))
    return lines


class CashTransfers:
    def __init__(self, db, fin):
        self.db, self.fin = db, fin
        install(db)
        self._last_tick = 0.0

    # ------------------------------------------------------------ helpers --
    @staticmethod
    def _who(u) -> tuple[str, str, str]:
        """(name, login, position) of an employee."""
        u = u or {}
        pos = u.get("position") or ""
        if not pos:
            try:
                from auth import roles  # noqa: PLC0415
                pos = (roles().get(u.get("role") or "") or {}).get("title", "")
            except Exception:  # noqa: BLE001
                pos = ""
        return (u.get("name") or u.get("login") or ""), str(u.get("login") or "").lower(), pos

    def _log(self, c, tid, action, me, detail=""):
        name, login, _ = self._who(me)
        c.execute("INSERT INTO cash_transfer_log(id, transfer_id, at, action, by, login, detail) VALUES(?,?,?,?,?,?,?)",
                  ("CL-" + uuid.uuid4().hex[:14], tid, _now(), action, name, login, str(detail or "")[:500]))

    def _row(self, tid):
        t = self.db.one("SELECT * FROM cash_transfers WHERE id=?", (str(tid or ""),))
        if not t:
            raise ValueError("Передача не найдена — обновите экран")
        return t

    def has_users(self) -> bool:
        try:
            return bool(self.db.one("SELECT 1 AS x FROM users WHERE COALESCE(status,'')='active' LIMIT 1"))
        except Exception:  # noqa: BLE001
            return False

    def _series(self) -> str:
        """This computer's series of act numbers (kept in its settings: the series belongs to the computer)."""
        s = config.load_settings()
        if s.get("ct_series"):
            return str(s["ct_series"])
        mine = config.node_id()
        node = re.sub(r"[^0-9A-Za-z]", "", mine).upper() or "0000"
        others = set()
        for sql in ("SELECT DISTINCT origin AS n FROM sync_rows WHERE COALESCE(origin,'')<>''", "SELECT node AS n FROM p2p_peers"):
            try:
                others |= {re.sub(r"[^0-9A-Za-z]", "", str(r["n"])).upper() for r in self.db.q(sql)}
            except Exception:  # noqa: BLE001 — not in a clinic network
                pass
        others.discard(node)
        used = {r["series"] for r in self.db.q("SELECT DISTINCT series FROM cash_transfers WHERE COALESCE(node,'')<>?", (mine,))}
        cand = node
        for n in (4, 6, 8, len(node)):
            cand = node[:n]
            if cand not in used and not any(o.startswith(cand) for o in others):
                break
        config.save_settings({"ct_series": cand})
        return cand

    # ------------------------------------------------------------ recipients --
    def people(self, me_login="") -> list[dict]:
        """Employees who may receive money: active, with «Касса: получение переданных денег», not the one who hands it over.
        `kinds` — under which «Кому» each is offered."""
        from auth import Auth, role_base, roles  # noqa: PLC0415
        try:
            rows = self.db.q("SELECT * FROM users WHERE COALESCE(status,'')='active' ORDER BY name")
        except Exception:  # noqa: BLE001
            return []
        rl = roles(self.db)
        out = []
        for u in rows:
            if (u["login"] or "").lower() == (me_login or "").lower() or "cash_receive" not in Auth.effective_perms(u):
                continue
            title = (rl.get(u.get("role") or "") or {}).get("title", "")
            pos = u.get("position") or title
            base = role_base(u.get("role"))
            kinds = ["other"]
            if u.get("role") == "director":
                kinds.insert(0, "director")
            elif base == "admin" and not any(w in f"{pos} {title}".lower() for w in MANAGERISH):
                kinds.insert(0, "admin")
            else:
                kinds.insert(0, "manager")
            out.append({"login": u["login"], "name": u["name"] or u["login"], "position": pos, "kinds": kinds})
        return out

    def form(self, me_login="") -> dict:
        cur = self.fin.shift_current()["shift"]
        today = date.today().isoformat()
        t = self.db.one("SELECT COUNT(*) AS n, COALESCE(SUM(amount),0) AS s FROM cash_transfers WHERE substr(created_at,1,10)=?",
                        (today,))
        return {"shift": bool(cur), "available": round(cur["expected_cash"], 2) if cur else 0.0, "people": self.people(me_login),
                "kinds": [{"key": k, "title": v, "dest": DEST_FOR[k]} for k, v in KINDS.items()],
                "dests": [{"key": k, "title": v} for k, v in DESTS.items()], "users": self.has_users(),
                "today": {"n": t["n"], "sum": round(t["s"], 2)}, "in_transit": in_transit(self.db)}

    # ------------------------------------------------------------ a transfer --
    def make(self, f, me) -> dict:
        """The administrator hands money from the drawer of the open shift to a named person."""
        f = f or {}
        if not me or not me.get("login"):
            raise ValueError("Передача денег оформляется под учётной записью сотрудника: войдите в программу под своим именем")
        name, login, pos = self._who(me)
        try:
            amount = round(float(str(f.get("amount") if f.get("amount") is not None else "").replace(",", ".").replace(" ", "")
                                 .replace(" ", "")), 2)
        except ValueError:
            raise ValueError("Сумма указана неверно") from None
        if amount <= 0:
            raise ValueError("Укажите сумму передачи больше нуля")
        if amount > MAX_SUM:
            raise ValueError("Сумма слишком большая — проверьте её")
        kind = f.get("to_kind") if f.get("to_kind") in KINDS else None
        if not kind:
            raise ValueError("Выберите, кому переданы деньги")
        dest = f.get("dest") if f.get("dest") in DESTS else None
        if not dest:
            raise ValueError("Выберите, куда передаются деньги")
        comment = _text(f.get("comment"))
        to_login, to_name, to_pos, to_note = None, "", "", _text(f.get("to_note"), 120)
        if kind == "collector":
            to_name = _text(f.get("to_name"), 120)
            if len(to_name) < 3:
                raise ValueError("Укажите фамилию и инициалы инкассатора — они будут в акте")
            to_pos = "Инкассатор"
        else:
            who = next((p for p in self.people(login) if p["login"].lower() == str(f.get("to_login") or "").lower()), None)
            if not who:
                if str(f.get("to_login") or "").lower() == login:
                    raise ValueError("Передать деньги самому себе нельзя — выберите получателя")
                raise ValueError("Выберите получателя: сотрудника с правом «Касса: получение переданных денег»")
            if kind not in who["kinds"]:
                raise ValueError(f"{who['name']} — не «{KINDS[kind].lower()}»: выберите получателя из списка")
            to_login, to_name, to_pos = who["login"].lower(), who["name"], who["position"]
        with _LOCK:
            cur = self.fin.shift_current()["shift"]
            if not cur:
                raise ValueError("Сначала откройте кассовую смену: деньги передаются из кассы смены")
            if amount > cur["expected_cash"] + 0.009:
                raise ValueError(f"В кассе по расчёту {_rub(cur['expected_cash'])} — передать {_rub(amount)} нельзя. "
                                 "Если деньги в кассе есть, сначала запишите их внесение («Внести»)")
            series = self._series()
            seq = (self.db.one("SELECT MAX(seq) AS m FROM cash_transfers WHERE series=?", (series,))["m"] or 0) + 1
            number = f"{series}-{seq:06d}"
            while self.db.one("SELECT 1 AS x FROM cash_transfers WHERE number=?", (number,)):  # never two acts with one number
                seq += 1
                number = f"{series}-{seq:06d}"
            tid, at = "CT-" + uuid.uuid4().hex[:14], _now()
            with self.db.tx() as c:
                c.execute("""INSERT INTO cash_transfers(id, number, series, seq, node, created_at, created_by, created_login, created_pos,
                             shift_id, amount, to_kind, to_login, to_name, to_pos, to_note, dest, comment)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (tid, number, series, seq, config.node_id(), at, name, login, pos, cur["id"], amount, kind, to_login,
                           to_name, to_pos, to_note, dest, comment))
                self._log(c, tid, "Оформлена передача", me, f"{_rub(amount)} → {to_name} ({KINDS[kind].lower()}), {DESTS[dest].lower()}"
                          + (f"; основание: {comment}" if comment else ""))
        return self.get(tid)

    def get(self, tid) -> dict:
        t = self._row(tid)
        st = state(t)
        t["status"], t["status_title"] = st, STATUS[st]
        t["kind_title"], t["dest_title"] = KINDS.get(t["to_kind"], t["to_kind"] or ""), DESTS.get(t["dest"], t["dest"] or "")
        t["external"] = not t["to_login"]
        t["open"] = st in OPEN
        t["conflict"] = ("Возврат в кассу не засчитан: получатель подтвердил получение (на другом компьютере)"
                         if t["confirmed_at"] and t["returned_at"] else "")
        t["log"] = self.db.q("SELECT * FROM cash_transfer_log WHERE transfer_id=? ORDER BY at, rowid", (t["id"],))
        t["files"] = self.db.q("SELECT * FROM cash_transfer_files WHERE transfer_id=? ORDER BY at", (t["id"],))
        t["printed"] = sum(1 for x in t["log"] if x["action"].startswith("Акт напечатан"))
        cl = config.load_settings().get("clinic") or {}
        t["clinic"] = {"brand": config.BRAND.get("name") or "", "name": cl.get("name") or "", "inn": cl.get("inn") or "",
                       "address": cl.get("address") or ""}
        return t

    def can(self, t, me_login, control) -> dict:
        """What this employee may do with the transfer (the window shows only these buttons; the server checks again)."""
        st, me = state(t), (me_login or "").lower()
        mine_to = bool(t["to_login"]) and t["to_login"].lower() == me
        maker = (t["created_login"] or "").lower() == me
        party = mine_to or maker or control
        ext = not t["to_login"]
        return {"view": party, "confirm": st in OPEN and (mine_to or (ext and control and not maker)),
                "reject": st == "pending" and (mine_to or (ext and control and not maker)),
                "return": st in OPEN and (maker or control), "attach": party, "print": party}

    def _check(self, t, me, control, what):
        name, login, _ = self._who(me)
        if not login:
            raise ValueError("Войдите в программу под своим именем")
        if not self.can(t, login, control)[what]:
            st = state(t)
            if st not in OPEN and what in ("confirm", "reject", "return"):
                raise ValueError(f"Передача № {t['number']} уже завершена ({STATUS[st].lower()}) — изменить её нельзя")
            if what in ("confirm", "reject"):
                if t["to_login"]:
                    raise ValueError(f"Подтвердить получение может только получатель — {t['to_name']}, под своей учётной записью")
                raise ValueError("Передачу инкассатору подтверждает директор (не тот, кто её оформил)")
            if what == "return":
                raise ValueError("Вернуть деньги в кассу может тот, кто оформил передачу, или директор")
            raise ValueError("Это передача другого сотрудника")
        return name, login

    def confirm(self, tid, me, control=False, note="") -> dict:
        """The recipient counted the money and got it in full. Final."""
        t = self._row(tid)
        self._check(t, me, control, "confirm")
        name, login, _ = self._who(me)
        if not t["to_login"] and not self.db.one("SELECT 1 AS x FROM cash_transfer_files WHERE transfer_id=?", (t["id"],)):
            raise ValueError("Приложите квитанцию инкассатора или подписанный акт — затем подтвердите сдачу денег")
        note = _text(note, 200)
        with self.db.tx() as c:
            n = c.execute("UPDATE cash_transfers SET confirmed_at=?, confirmed_by=?, confirmed_login=?, confirm_note=? "
                          "WHERE id=? AND confirmed_at IS NULL AND returned_at IS NULL", (_now(), name, login, note, t["id"])).rowcount
            if not n:
                raise ValueError("Передача уже завершена — обновите экран")
            self._log(c, t["id"], "Получение подтверждено", me, ("Пересчитал и подтвердил получение " + _rub(t["amount"])
                                                                   if t["to_login"] else f"Сдача инкассатору подтверждена: {_rub(t['amount'])}")
                      + (f"; {note}" if note else ""))
        return self.get(t["id"])

    def reject(self, tid, me, control=False, reason="") -> dict:
        """The recipient did not get the money (or the sum differs). The money stays «в процессе передачи»: the director sees it,
        and it goes back to the drawer only by «Вернуть в кассу» — so a shortage of the drawer is never hidden."""
        t = self._row(tid)
        self._check(t, me, control, "reject")
        name, login, _ = self._who(me)
        reason = _text(reason, 300)
        if len(reason) < 3:
            raise ValueError("Напишите, что не так: например, «пересчитал — 145 000 ₽» или «деньги не получал»")
        with self.db.tx() as c:
            n = c.execute("UPDATE cash_transfers SET rejected_at=?, rejected_by=?, rejected_login=?, reject_reason=? "
                          "WHERE id=? AND confirmed_at IS NULL AND returned_at IS NULL AND rejected_at IS NULL",
                          (_now(), name, login, reason, t["id"])).rowcount
            if not n:
                raise ValueError("Передача уже изменилась — обновите экран")
            self._log(c, t["id"], "Получатель не подтвердил", me, reason)
        return self.get(t["id"])

    def give_back(self, tid, me, control=False, reason="") -> dict:
        """The money goes back into the drawer of the open shift (the transfer did not happen, or the recipient gave it back).
        Final: the act is void."""
        t = self._row(tid)
        self._check(t, me, control, "return")
        name, login, _ = self._who(me)
        reason = _text(reason, 300)
        if len(reason) < 3:
            raise ValueError("Напишите, почему деньги возвращаются в кассу")
        with _LOCK:
            cur = self.fin.shift_current()["shift"]
            if not cur:
                raise ValueError("Откройте кассовую смену: деньги возвращаются в кассу смены")
            with self.db.tx() as c:
                n = c.execute("UPDATE cash_transfers SET returned_at=?, returned_by=?, returned_login=?, return_reason=?, return_shift_id=? "
                              "WHERE id=? AND confirmed_at IS NULL AND returned_at IS NULL",
                              (_now(), name, login, reason, cur["id"], t["id"])).rowcount
                if not n:
                    raise ValueError("Передача уже завершена — обновите экран")
                self._log(c, t["id"], "Деньги возвращены в кассу", me, f"{_rub(t['amount'])}; {reason}")
        return self.get(t["id"])

    def printed(self, tid, me, control=False, copies=2) -> dict:
        t = self._row(tid)
        self._check(t, me, control, "print")
        again = self.db.one("SELECT 1 AS x FROM cash_transfer_log WHERE transfer_id=? AND action LIKE 'Акт напечатан%'", (t["id"],))
        copies = max(1, min(4, int(copies or 2)))
        with self.db.tx() as c:
            self._log(c, t["id"], "Акт напечатан повторно" if again else "Акт напечатан", me, f"{copies} экз.")
        return self.get(t["id"])

    def file_add(self, tid, me, control, file_id, title="") -> dict:
        """A signed act, the collector's receipt — attached at any time, never removed (a wrong file stays: attach the right one)."""
        t = self._row(tid)
        self._check(t, me, control, "attach")
        name, login, _ = self._who(me)
        title = _text(title, 120) or "Документ"
        if self.db.one("SELECT 1 AS x FROM cash_transfer_files WHERE transfer_id=? AND file_id=?", (t["id"], file_id)):
            return self.get(t["id"])  # the same file twice
        with self.db.tx() as c:
            c.execute("INSERT INTO cash_transfer_files(id, transfer_id, file_id, title, at, by, login) VALUES(?,?,?,?,?,?,?)",
                      ("CF-" + uuid.uuid4().hex[:14], t["id"], file_id, title, _now(), name, login))
            self._log(c, t["id"], "Приложен документ", me, title)
        return self.get(t["id"])

    def file_of(self, tid, file_id, me_login, control):
        t = self._row(tid)
        if not self.can(t, me_login, control)["view"]:
            raise ValueError("Это передача другого сотрудника")
        f = self.db.one("SELECT * FROM cash_transfer_files WHERE transfer_id=? AND file_id=?", (t["id"], str(file_id or "")))
        if not f:
            raise ValueError("Документ не найден")
        return f

    # ------------------------------------------------------------ lists and reports --
    def _period(self, a, b):
        a = str(a or "")[:10] or (date.today() - timedelta(days=30)).isoformat()
        b = str(b or "")[:10] or date.today().isoformat()
        try:
            date.fromisoformat(a), date.fromisoformat(b)
        except ValueError:
            raise ValueError("Период указан неверно") from None
        if a > b:
            raise ValueError("Начало периода позже конца")
        return a, b

    def _scope(self, me_login, control):
        """The director (and whom the director gave «Касса: контроль передач») sees every transfer; anyone else — only the
        transfers they made or got. An administrator sees only their own drawer's money."""
        if control:
            return "", []
        return " AND (lower(COALESCE(t.created_login,''))=? OR lower(COALESCE(t.to_login,''))=?)", [(me_login or "").lower()] * 2

    def _decorate(self, t, me_login, control):
        st = state(t)
        t.update(status=st, status_title=STATUS[st], kind_title=KINDS.get(t["to_kind"], ""), dest_title=DESTS.get(t["dest"], ""),
                 external=not t["to_login"], open=st in OPEN, can=self.can(t, me_login, control),
                 conflict=bool(t["confirmed_at"] and t["returned_at"]))
        return t

    def items(self, me_login="", control=False, date_from=None, date_to=None, open_only=False, limit=300) -> list[dict]:
        """Transfers of the period (by the day they were made) and every one still open, newest first."""
        a, b = self._period(date_from, date_to)
        cond, args = self._scope(me_login, control)
        rows = self.db.q(f"""SELECT t.*, (SELECT COUNT(*) FROM cash_transfer_files f WHERE f.transfer_id=t.id) AS nfiles
                             FROM cash_transfers t WHERE (({ST} IN ('pending','rejected'))
                             OR (? = 0 AND substr(t.created_at,1,10)>=? AND substr(t.created_at,1,10)<=?)){cond}
                             ORDER BY t.created_at DESC LIMIT ?""", [1 if open_only else 0, a, b, *args, int(limit)])
        return [self._decorate(t, me_login, control) for t in rows]

    def report(self, date_from, date_to, me_login="", control=False) -> dict:
        """Per recipient for any period: how much they got (confirmed), what is still in process, what came back to the drawer."""
        a, b = self._period(date_from, date_to)
        cond, args = self._scope(me_login, control)
        rows = self.db.q(f"""SELECT t.* FROM cash_transfers t WHERE substr(t.created_at,1,10)>=? AND substr(t.created_at,1,10)<=?{cond}
                             ORDER BY t.created_at""", [a, b, *args])
        by = {}
        for t in rows:
            self._decorate(t, me_login, control)
            key = (t["to_login"] or "") or ("ext:" + (t["to_name"] or "").lower())
            r = by.setdefault(key, {"key": key, "name": t["to_name"] or "—", "position": t["to_pos"] or "", "external": t["external"],
                                    "n": 0, "total": 0.0, "confirmed": 0.0, "pending": 0.0, "rejected": 0.0, "returned": 0.0,
                                    "items": []})
            r["n"] += 1
            r["total"] = round(r["total"] + t["amount"], 2)
            r[t["status"]] = round(r[t["status"]] + t["amount"], 2)
            r["items"].append({k: t[k] for k in ("id", "number", "created_at", "created_by", "amount", "status", "status_title",
                                                 "dest_title", "comment", "confirmed_at", "kind_title")})
        out = sorted(by.values(), key=lambda r: -r["total"])
        tot = {k: round(sum(r[k] for r in out), 2) for k in ("total", "confirmed", "pending", "rejected", "returned")}
        return {"from": a, "to": b, "rows": out, "totals": {**tot, "n": sum(r["n"] for r in out)}, "all": bool(control)}

    def journal(self, date_from, date_to, me_login="", control=False) -> list[dict]:
        """«Журнал финансового контроля»: every step of every transfer of the period."""
        a, b = self._period(date_from, date_to)
        cond, args = self._scope(me_login, control)
        return self.db.q(f"""SELECT l.*, t.number, t.amount, t.to_name, t.created_by FROM cash_transfer_log l
                             JOIN cash_transfers t ON t.id=l.transfer_id
                             WHERE substr(l.at,1,10)>=? AND substr(l.at,1,10)<=?{cond} ORDER BY l.at DESC, l.rowid DESC LIMIT 2000""",
                         [a, b, *args])

    # ------------------------------------------------------------ what the window shows by itself --
    def for_status(self, me_login, control) -> dict:
        """The notice for the recipient («Передача наличных … вам»), the badge of «Касса»: what waits for this employee —
        transfers to confirm, own transfers the recipient refused; the director — every transfer not confirmed yet."""
        me = (me_login or "").lower()
        mine = self.db.q(f"""SELECT t.id, t.number, t.amount, t.created_at, t.created_by, t.created_pos, t.dest FROM cash_transfers t
                             WHERE lower(COALESCE(t.to_login,''))=? AND {ST}='pending' ORDER BY t.created_at""", (me,)) if me else []
        back = self.db.one(f"SELECT COUNT(*) AS n FROM cash_transfers t WHERE lower(COALESCE(t.created_login,''))=? AND {ST}='rejected'",
                           (me,))["n"] if me else 0
        out = {"ct_mine": [{**x, "dest_title": DESTS.get(x["dest"], "")} for x in mine[:5]], "ct_wait": len(mine), "ct_back": back}
        if control:
            r = in_transit(self.db)
            ext = self.db.one(f"SELECT COUNT(*) AS n FROM cash_transfers t WHERE COALESCE(t.to_login,'')='' AND {ST}='pending'")["n"]
            out.update(ct_open=r["n"], ct_open_sum=r["sum"], ct_rejected=r["rejected"], ct_ext=ext)
        return out

    # ------------------------------------------------------------ Telegram: the director hears of what is not confirmed --
    def tick(self, now=None):
        """At most every 5 minutes, on the computer that sends the clinic's reports: a transfer not confirmed for REMIND_H hours and
        a transfer the recipient refused go to the recipients of the reports in Telegram, once each."""
        import time  # noqa: PLC0415
        if time.time() - self._last_tick < 300:
            return
        self._last_tick = time.time()
        if not _has(self.db, "cash_transfers"):
            return
        try:
            import daily  # noqa: PLC0415
            if not daily.sends_here(self.db) or not daily.tg_ready():
                return
        except Exception:  # noqa: BLE001
            return
        now = now or datetime.now()
        late = (now - timedelta(hours=REMIND_H)).strftime("%Y-%m-%d %H:%M:%S")
        due = self.db.q(f"SELECT * FROM cash_transfers t WHERE {ST}='pending' AND remind_at IS NULL AND created_at<=? ORDER BY created_at",
                        (late,))
        refused = self.db.q(f"SELECT * FROM cash_transfers t WHERE {ST}='rejected' AND reject_note_at IS NULL ORDER BY rejected_at")
        if not due and not refused:
            return

        def run():
            self.notify(due, refused)
        threading.Thread(target=run, name="cash-transfer-alerts", daemon=True).start()

    def notify(self, due, refused):
        import daily  # noqa: PLC0415
        brand = config.BRAND.get("name") or ""
        for t in due:
            h = max(REMIND_H, int((datetime.now() - datetime.strptime(t["created_at"], "%Y-%m-%d %H:%M:%S")).total_seconds() // 3600))
            text = (f"{brand}: передача наличных не подтверждена уже {h} ч\n"
                    f"№ {t['number']} от {_fmt(t['created_at'])} {t['created_at'][11:16]} — {_rub(t['amount'])}\n"
                    f"Передал: {t['created_by'] or '—'}\nПолучатель: {t['to_name'] or '—'} ({KINDS.get(t['to_kind'], '').lower()})\n"
                    f"Куда: {DESTS.get(t['dest'], '')}\nДеньги в процессе передачи — ждут подтверждения получателя.")
            if daily.tg_notify(text):
                self._mark(t["id"], "remind_at", "Директору отправлено напоминание в Telegram")
        for t in refused:
            text = (f"{brand}: получатель не подтвердил передачу наличных\n"
                    f"№ {t['number']} от {_fmt(t['created_at'])} — {_rub(t['amount'])}\n"
                    f"Передал: {t['created_by'] or '—'}\nПолучатель: {t['to_name'] or '—'}\nПричина: {t['reject_reason'] or '—'}\n"
                    "Деньги не в кассе и не у получателя, пока передача не решена.")
            if daily.tg_notify(text):
                self._mark(t["id"], "reject_note_at", "Директору отправлено сообщение в Telegram: получатель не подтвердил")

    def _mark(self, tid, col, action):
        with self.db.tx() as c:
            n = c.execute(f"UPDATE cash_transfers SET {col}=? WHERE id=? AND confirmed_at IS NULL AND returned_at IS NULL",
                          (_now(), tid)).rowcount
            if n:
                c.execute("INSERT INTO cash_transfer_log(id, transfer_id, at, action, by, login, detail) VALUES(?,?,?,?,?,?,?)",
                          ("CL-" + uuid.uuid4().hex[:14], tid, _now(), action, "Программа", "", ""))
