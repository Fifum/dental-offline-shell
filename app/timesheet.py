"""3.4: time tracking — the actual arrival and leaving of every employee (the timesheet) against the work schedule.

An employee presses «Я пришёл» / «Я ушёл» under his own account (the menu of the user in the top bar); the director or
whoever makes the schedules («Графики работы: составление») can correct a mark, and the correction is flagged.
One row per person per day in `time_marks`, synced between the clinic's computers like the schedules: two computers
that marked the arrival and the leaving of the same day merge field by field.

People are the same as in the schedules (shifts.people): a doctor from Dentist Plus («d:<id>») or a staff account.
A staff account is stored under its login («login:<login>»), not under the local integer id, because integer ids of
accounts differ between computers; the screens get the usual «u:<id>» keys. Since 3.6.1 the work schedules are stored
the same way (staffref.py).

3.26: «Я на месте» / «Ухожу» on the phone of the employee (phone/, the nurse's home). The phone does not write the timesheet:
it leaves a row in `shift_marks` (the cloud of the stock or this computer on the clinic's Wi-Fi), the rows travel like every
replicated table, and every computer puts each row into its own timesheet once (`apply_phone_marks`; what it has applied is
its own `shift_marks_done`, never replicated: laptops that meet only through the cloud of the stock each apply every mark).
A mark is applied the same whatever the order and however many times (`apply_mark`): the earliest arrival and the latest
leaving of the day are kept, an arrival after the leaving opens the day again, a day corrected by hand only gets an empty
time filled — so two computers write the same day and the merge of time_marks keeps it. A mark made at the computer leaves
a row too (applied here already), so the phone shows the same day and the other computers put it into their timesheets.

3.29 «Моя смена» on the nurse's phone («Начать смену» / «Перерыв» / «Завершить смену»):
* a break is two more kinds of `shift_marks`, «break» and «back»; `sync_breaks` sums the breaks of a day from all its marks
  (the same on every computer, whatever the order) into `time_marks.break_min`, and the timesheet takes it off the hours.
  A day corrected by hand keeps its break unless it has none. «Обычно 30 мин» is the setting `break_usual`;
* the phone has no timesheet: every computer with the cloud of the stock writes `shift_days` — one row per employee and day
  (the plan of «Графики работы», the arrival and the leaving, the break, the hours, the status against the plan, the shift's
  checklist) for the previous and this month (`publish_days`). The rows are worked out from replicated tables, so two computers
  write the same thing; a row whose content did not change is not written again, and the table is «quiet» in the replica
  (two versions of a derived row are not a conflict to show). A phone gets only its own person's rows;
* «Задачи на смену»: a daily checklist per position the director keeps in the program (`staff_settings` «shift_list:<role>»,
  [{id, title}]). Today's and later rows of `shift_days` carry the list of the person's position, a past day keeps the one it
  had. The ticks are rows of `shift_checks` (login, date, item), made by the phone (`check_item`).

«Перерыв» / «Закончить перерыв» on the computer too (the menu of the user and the tab «Табель»), for whoever has no phone — the
administrator at the desk: the same rows of `shift_marks` (break / back) as the phone's, so the phone and every computer count the
same break, and the phone shows a break begun at the computer (and the other way round).
"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta

import staffref
from shifts import _hm, _month, people

SCHEMA = """
CREATE TABLE IF NOT EXISTS time_marks(
    id TEXT PRIMARY KEY, person TEXT, date TEXT, came TEXT, "left" TEXT, note TEXT, by TEXT, edited INTEGER DEFAULT 0,
    updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_time_marks_date ON time_marks(date);
CREATE TABLE IF NOT EXISTS staff_settings(k TEXT PRIMARY KEY, v TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS shift_marks(
    id TEXT PRIMARY KEY, login TEXT, kind TEXT, at TEXT, date TEXT, location_id TEXT, source TEXT, applied_at TEXT, result TEXT,
    created_at TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_shift_marks_login ON shift_marks(login, date);
CREATE TABLE IF NOT EXISTS shift_marks_done(id TEXT PRIMARY KEY, result TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS shift_days(
    id TEXT PRIMARY KEY, login TEXT, date TEXT, plan_start TEXT, plan_end TEXT, came TEXT, "left" TEXT, break_min INTEGER,
    fact_min INTEGER, late_min INTEGER, early_min INTEGER, status TEXT, edited INTEGER DEFAULT 0, checklist TEXT,
    break_usual INTEGER, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_shift_days_login ON shift_days(login, date);
CREATE TABLE IF NOT EXISTS shift_checks(
    id TEXT PRIMARY KEY, login TEXT, date TEXT, item TEXT, title TEXT, done INTEGER DEFAULT 0, at TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_shift_checks_login ON shift_checks(login, date);
"""
MARK_KEEP_DAYS = 3   # a phone's mark whose employee this computer does not know yet waits this long, then is given up
KINDS = ("in", "out", "break", "back")  # 3.29: «Перерыв» / «Закончить перерыв»
DEFAULTS = {"late_grace": 5, "early_grace": 5, "break_usual": 30}
LABELS = {"late_grace": "Допуск опоздания", "early_grace": "Допуск раннего ухода", "break_usual": "Обычный перерыв"}
LIST_MAX, ITEM_MAX = 30, 120  # the shift's checklist: items of a position, letters of an item
STATUS = {"ok": "по графику", "late": "опоздание", "early": "ушёл раньше", "absent": "нет отметки", "extra": "вне графика",
          "noleave": "нет ухода", "wait": "ещё не отмечен", "future": "", "untracked": "не отмечается в табеле"}


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _min(hm):
    return int(hm[:2]) * 60 + int(hm[3:5]) if hm else None


# ------------------------------------------------------------------ people: stable keys --
def stable(db, key, idx=None) -> str:
    """«u:<id>» → «login:<login>» (the same on every computer); a doctor «d:<id>» stays as it is (see staffref)."""
    return staffref.to_store(db, key, idx)


def local(db, skey, idx=None) -> str:
    """«login:<login>» → «u:<id>» of this computer; a reference nobody here has → «x:…» (unknown); a doctor stays."""
    return staffref.to_screen(db, skey, idx)


def user_person(u) -> str | None:
    """The person of a signed-in account: its doctor, or the account itself."""
    if not u:
        return None
    if u.get("doctor_id"):
        return f"d:{u['doctor_id']}"
    return "login:" + str(u.get("login") or "").lower() if u.get("login") else None


def settings(db) -> dict:
    out = dict(DEFAULTS)
    try:
        for r in db.q("SELECT k, v FROM staff_settings"):
            if r["k"] in DEFAULTS:
                try:
                    out[r["k"]] = max(0, min(120, int(float(r["v"]))))
                except (TypeError, ValueError):
                    pass
    except sqlite3.OperationalError:
        pass
    return out


def save_settings(db, f) -> dict:
    f = f or {}
    with db.tx() as c:
        for k in DEFAULTS:
            if k in f:
                try:
                    v = int(float(str(f[k]).replace(",", ".")))
                except (TypeError, ValueError):
                    raise ValueError(f"{LABELS[k]} — число минут") from None
                if not 0 <= v <= 120:
                    raise ValueError(f"{LABELS[k]}: от 0 до 120 минут")
                c.execute("""INSERT INTO staff_settings(k, v, updated_at) VALUES(?,?,?)
                             ON CONFLICT(k) DO UPDATE SET v=excluded.v, updated_at=excluded.updated_at""", (k, str(v), _now()))
    return settings(db)


class Timesheet:
    def __init__(self, db):
        self.db = db
        with db._lock:
            db.conn.executescript(SCHEMA)
            if "break_min" not in {r[1] for r in db.conn.execute("PRAGMA table_info(time_marks)")}:  # 3.29: the break
                db.conn.execute("ALTER TABLE time_marks ADD COLUMN break_min INTEGER")
            db.conn.commit()

    # ------------------------------------------------------------ marks --
    def mark(self, skey, day) -> dict | None:
        return self.db.one("SELECT * FROM time_marks WHERE id=?", (f"{skey}|{day}",))

    def clock(self, u, kind, now=None, source="pc") -> dict:
        """«Я пришёл» / «Я ушёл» of the signed-in employee. Coming back after leaving reopens the day.
        «Перерыв» / «Закончить перерыв» (break / back): a row of shift_marks like the phone's, summed into the day's break."""
        skey = user_person(u)
        if not skey:
            raise ValueError("Отметить приход можно только под своей учётной записью")
        if kind not in KINDS:
            raise ValueError("Неизвестная отметка")
        now = now or datetime.now()
        day, hm = now.date().isoformat(), now.strftime("%H:%M")
        cur = self.mark(skey, day)
        if kind in ("break", "back"):
            return self._pause(u, kind, now, cur)
        with self.db.tx() as c:
            if kind == "in":
                if not cur:
                    c.execute("""INSERT INTO time_marks(id, person, date, came, "left", note, by, edited, updated_at)
                                 VALUES(?,?,?,?,?,?,?,?,?)""", (f"{skey}|{day}", skey, day, hm, None, "", u.get("name") or "", 0, _now()))
                elif cur["left"]:
                    c.execute('UPDATE time_marks SET "left"=NULL, updated_at=? WHERE id=?', (_now(), cur["id"]))
                elif not cur["came"]:
                    c.execute("UPDATE time_marks SET came=?, updated_at=? WHERE id=?", (hm, _now(), cur["id"]))
            else:
                if not cur or not cur["came"]:
                    raise ValueError("Сначала отметьте приход")
                if hm < cur["came"]:
                    hm = cur["came"]
                c.execute('UPDATE time_marks SET "left"=?, updated_at=? WHERE id=?', (hm, _now(), cur["id"]))
            if source == "pc" and u.get("login"):  # 3.26: the phone of the employee shows the same day
                at, rid = now.strftime("%Y-%m-%d %H:%M:%S"), f"SMC-{secrets.token_hex(6)}"
                c.execute("""INSERT OR IGNORE INTO shift_marks(id, login, kind, at, date, location_id, source, applied_at, result,
                             created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                          (rid, str(u["login"]).lower(), kind, at, day, "", "pc", _now(), "ok", _now(), _now()))
                c.execute("INSERT OR IGNORE INTO shift_marks_done(id, result, at) VALUES(?, 'ok', ?)", (rid, _now()))
        if source == "pc":
            sync_breaks(self.db, now.date())  # «Я ушёл» on a break ends it: the break of the day is counted here at once
        return self.me(u, now)

    def _day_marks(self, login, day) -> list:
        """[(kind, at)] of one person's marks of a day in time order — the phone's, the Wi-Fi's and this computer's."""
        try:
            return [(r["kind"], r["at"]) for r in self.db.q("SELECT kind, at FROM shift_marks WHERE lower(login)=? AND date=? "
                                                            "ORDER BY at, id", (login, day))]
        except sqlite3.OperationalError:
            return []

    def _pause(self, u, kind, now, cur) -> dict:
        """«Перерыв» / «Закончить перерыв» at the computer: the rules of the phone, a row of shift_marks, the break into the day."""
        login = str(u.get("login") or "").lower()
        if not login:
            raise ValueError("Перерыв отмечается только под своей учётной записью")
        if not cur or not cur["came"]:
            raise ValueError("Сначала отметьте приход")
        if cur["left"]:
            raise ValueError("Вы уже отметили уход")
        day = now.date().isoformat()
        going = open_break(self._day_marks(login, day))
        if kind == "break" and going:
            raise ValueError(f"Перерыв уже идёт (с {going.strftime('%H:%M')})")
        if kind == "back" and not going:
            raise ValueError("Перерыв не начат")
        at, rid = now.strftime("%Y-%m-%d %H:%M:%S"), f"SMC-{secrets.token_hex(6)}"
        with self.db.tx() as c:
            c.execute("""INSERT OR IGNORE INTO shift_marks(id, login, kind, at, date, location_id, source, applied_at, result,
                         created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                      (rid, login, kind, at, day, "", "pc", _now(), "ok", _now(), _now()))
            c.execute("INSERT OR IGNORE INTO shift_marks_done(id, result, at) VALUES(?, 'ok', ?)", (rid, _now()))
        sync_breaks(self.db, now.date())
        return self.me(u, now)

    def me(self, u, now=None) -> dict:
        skey = user_person(u)
        now = now or datetime.now()
        day = now.date().isoformat()
        if not skey:
            return {"person": None, "can": False, "day": day}
        m = self.mark(skey, day)
        key = local(self.db, skey)
        sh = self.db.one('SELECT start, "end" FROM work_shifts WHERE person=? AND date=?', (skey, day))  # 3.6.1: by login
        state = "out" if not m or not m["came"] else ("in" if not m["left"] else "left")
        login = str(u.get("login") or "").lower()
        going = open_break(self._day_marks(login, day)) if login and state == "in" else None
        return {"person": key, "can": True, "day": day, "came": (m or {}).get("came"), "left": (m or {}).get("left"),
                "state": state, "shift": sh, "can_break": bool(login),  # the break is a row of shift_marks under the login
                "break_since": going.strftime("%H:%M") if going else None, "break_min": int((m or {}).get("break_min") or 0)}

    def save(self, f, who="") -> dict | None:
        """A correction by the director / the schedule maker. Empty arrival and leaving remove the mark."""
        f = f or {}
        key = str(f.get("person") or "")
        if not any(p["key"] == key for p in people(self.db)):
            raise ValueError("Сотрудник не найден")
        day = str(f.get("date") or "")[:10]
        try:
            d = date.fromisoformat(day)
        except ValueError:
            raise ValueError("Неверная дата") from None
        if d > date.today():
            raise ValueError("Отметку за будущий день поставить нельзя")
        skey = stable(self.db, key)
        came = _hm(f["came"], "Приход") if str(f.get("came") or "").strip() else None
        left = _hm(f["left"], "Уход") if str(f.get("left") or "").strip() else None
        note = str(f.get("note") or "").strip()[:200]
        brk = None  # 3.29: the break of the day, minutes (not given: the one written stays)
        if str(f.get("break_min") if f.get("break_min") is not None else "").strip():
            try:
                brk = int(float(str(f["break_min"]).replace(",", ".")))
            except (TypeError, ValueError):
                raise ValueError("Перерыв — число минут") from None
            if not 0 <= brk <= 600:
                raise ValueError("Перерыв: от 0 до 600 минут")
        rid = f"{skey}|{day}"
        with self.db.tx() as c:
            if not came and not left:
                c.execute("DELETE FROM time_marks WHERE id=?", (rid,))
                return None
            if not came:
                raise ValueError("Укажите время прихода")
            if left and left < came:
                raise ValueError("Уход должен быть позже прихода")
            if left and brk and brk > _min(left) - _min(came):
                raise ValueError("Перерыв длиннее рабочего дня")
            c.execute("""INSERT INTO time_marks(id, person, date, came, "left", note, by, edited, updated_at, break_min)
                         VALUES(?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(id) DO UPDATE SET came=excluded.came, "left"=excluded."left", note=excluded.note,
                         by=excluded.by, edited=1, updated_at=excluded.updated_at,
                         break_min=COALESCE(excluded.break_min, time_marks.break_min)""",
                      (rid, skey, day, came, left, note, who or "", 1, _now(), brk))
        return self.mark(skey, day)

    # ------------------------------------------------------- timesheet --
    def period(self, a, b, only=None) -> dict:
        """Days [a, b] (dates, inclusive): plan (work schedule) against fact (marks) for every person who has either.
        `only` — a set of person keys («u:…», «d:…») to show."""
        a, b = (x if isinstance(x, date) else date.fromisoformat(str(x)[:10]) for x in (a, b))
        days = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
        st = settings(self.db)
        today = date.today().isoformat()
        plan, fact = {}, {}
        idx = staffref.Index(self.db)
        for r in self.db.q('SELECT person, date, start, "end" FROM work_shifts WHERE date BETWEEN ? AND ?', (days[0], days[-1])):
            plan.setdefault(local(self.db, r["person"], idx), {})[r["date"]] = (r["start"], r["end"])
        for r in self.db.q('SELECT * FROM time_marks WHERE date BETWEEN ? AND ?', (days[0], days[-1])):
            fact.setdefault(local(self.db, r["person"], idx), {})[r["date"]] = r
        ppl = [p for p in people(self.db) if (p["key"] in plan or p["key"] in fact) and (only is None or p["key"] in only)]
        rows = []
        for p in ppl:
            # who never marks in the period (e.g. a doctor who does not use the timesheet) is not «absent» every day
            tracked = bool(fact.get(p["key"]))
            cells, t = {}, {"plan_min": 0, "fact_min": 0, "late_n": 0, "late_min": 0, "early_n": 0, "early_min": 0, "absent_n": 0,
                            "extra_n": 0, "noleave_n": 0, "days": 0, "edited_n": 0}
            for d in days:
                pl, m = plan.get(p["key"], {}).get(d), fact.get(p["key"], {}).get(d)
                if not pl and not m:
                    continue
                c = self._cell(d, pl, m, st, today)
                if not tracked:
                    c["status"] = "untracked"
                cells[d] = c
                t["plan_min"] += c["plan_min"]
                t["fact_min"] += c["fact_min"]
                t["days"] += 1 if m and m["came"] else 0
                t["edited_n"] += 1 if m and m["edited"] else 0
                if c["late"]:
                    t["late_n"] += 1
                    t["late_min"] += c["late"]
                if c["early"]:
                    t["early_n"] += 1
                    t["early_min"] += c["early"]
                t["absent_n"] += c["status"] == "absent"
                t["extra_n"] += c["status"] == "extra"
                t["noleave_n"] += c["status"] == "noleave"
            t["plan_h"], t["fact_h"] = round(t["plan_min"] / 60, 2), round(t["fact_min"] / 60, 2)
            t["diff_h"] = round((t["fact_min"] - t["plan_min"]) / 60, 2)
            rows.append({**p, "cells": cells, "totals": t, "tracked": tracked})
        rows.sort(key=lambda r: not r["tracked"])  # those who mark first
        return {"from": days[0], "to": days[-1], "days": days, "rows": rows, "settings": st, "statuses": STATUS}

    @staticmethod
    def _cell(d, pl, m, st, today) -> dict:
        came, left = (m or {}).get("came"), (m or {}).get("left")
        brk = int((m or {}).get("break_min") or 0)  # 3.29: the break is not worked time
        c = {"plan": list(pl) if pl else None, "came": came, "left": left, "note": (m or {}).get("note") or "",
             "edited": bool((m or {}).get("edited")), "late": 0, "early": 0, "plan_min": 0, "fact_min": 0, "break": brk}
        if pl:
            c["plan_min"] = max(0, _min(pl[1]) - _min(pl[0]))
        if came and left:
            c["fact_min"] = max(0, _min(left) - _min(came) - brk)
        if pl and not came:
            c["status"] = "absent" if d < today else "wait" if d == today else "future"
            return c
        if not pl:
            c["status"] = "noleave" if not left and d < today else "extra"
            return c
        late = _min(came) - _min(pl[0])
        c["late"] = late if late > st["late_grace"] else 0
        if left:
            early = _min(pl[1]) - _min(left)
            c["early"] = early if early > st["early_grace"] else 0
        if not left and d < today:
            c["status"] = "noleave"
        elif c["late"]:
            c["status"] = "late"
        elif c["early"]:
            c["status"] = "early"
        else:
            c["status"] = "ok"
        return c

    def month(self, month=None, only=None) -> dict:
        y, m, n = _month(month)
        out = self.period(date(y, m, 1), date(y, m, n), only)
        out["month"] = f"{y:04d}-{m:02d}"
        return out

    def summary(self, a, b) -> list[dict]:
        """Short lines for the weekly and monthly report: who was late, who has no mark."""
        r = self.period(a, b)
        out = []
        for p in r["rows"]:
            t = p["totals"]
            if not p["tracked"] or not (t["plan_min"] or t["fact_min"]):
                continue
            out.append({"name": p["name"], "plan_h": t["plan_h"], "fact_h": t["fact_h"], "late_n": t["late_n"], "late_min": t["late_min"],
                        "early_n": t["early_n"], "absent_n": t["absent_n"], "noleave_n": t["noleave_n"], "extra_n": t["extra_n"]})
        return out


# ------------------------------------------------------------------ 3.26: the marks of the phones --
def apply_mark(db, u, kind, at) -> str:
    """One «Я на месте» / «Ухожу» (of a phone, or of another computer) put into this computer's timesheet — the same whatever
    the order the marks come in and however many times one comes: an arrival earlier than the one written moves it, a leaving
    later than the one written moves it, an arrival after the leaving opens the day again (she came back); a day corrected by
    hand only gets an empty time filled. → "ok", or why nothing was written."""
    skey = user_person(u)
    if not skey:
        return "нет сотрудника"
    if kind in ("break", "back"):
        return "ok"                        # 3.29: the breaks of a day are summed from all its marks (sync_breaks)
    if kind not in ("in", "out"):
        return "неизвестная отметка"
    day, hm = at.date().isoformat(), at.strftime("%H:%M")
    rid = f"{skey}|{day}"
    with db.tx() as c:
        r = c.execute("SELECT * FROM time_marks WHERE id=?", (rid,)).fetchone()
        cur = dict(r) if r else {}
        came, left, edited = cur.get("came") or "", cur.get("left") or "", int(cur.get("edited") or 0)
        sets = {}
        if kind == "in":
            if not cur:
                c.execute("""INSERT INTO time_marks(id, person, date, came, "left", note, by, edited, updated_at)
                             VALUES(?,?,?,?,?,?,?,?,?)""", (rid, skey, day, hm, None, "", u.get("name") or "", 0, _now()))
            elif not came:
                sets["came"] = hm
            elif edited:
                pass                       # corrected by hand: its times stay
            elif hm < came:
                sets["came"] = hm          # the earliest arrival of the day
            elif left and hm > left:
                sets["left"] = None        # came back after leaving
        else:
            if not came:
                return "Сначала отметьте приход"
            hm = max(hm, came)
            if not left or (not edited and hm > left):
                sets["left"] = hm          # the latest leaving of the day
        if sets:
            c.execute(f"""UPDATE time_marks SET {", ".join(f'"{k}"=?' for k in sets)}, updated_at=? WHERE id=?""",
                      (*sets.values(), _now(), rid))
    return "ok"


def apply_phone_marks(db, today=None) -> int:
    """Put the marks of shift_marks this computer has not applied yet into its timesheet, oldest first, at the time they were
    pressed. → how many were applied. A mark of an employee this computer does not know (the staff have not come here yet)
    waits MARK_KEEP_DAYS, then is given up."""
    Timesheet(db)
    rows = db.q("SELECT * FROM shift_marks WHERE id NOT IN (SELECT id FROM shift_marks_done) ORDER BY at, id")
    if not rows:
        return 0
    today = today or date.today()
    done = 0
    for r in rows:
        try:
            at = datetime.strptime(str(r["at"] or "")[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            at = None
        u = db.one("SELECT * FROM users WHERE lower(login)=? AND status='active'", (str(r["login"] or "").lower(),))
        if not at:
            result = "неверное время отметки"
        elif not u:
            if (today - at.date()).days <= MARK_KEEP_DAYS:
                continue
            result = "сотрудник не найден на этом компьютере"
        else:
            result = apply_mark(db, dict(u), r["kind"], at)
        with db.tx() as c:
            c.execute("INSERT OR IGNORE INTO shift_marks_done(id, result, at) VALUES(?,?,?)", (r["id"], result[:200], _now()))
        done += 1
    sync_breaks(db, today)
    return done


def mark_rule(kind, last) -> str:
    """What may follow the last mark of the day (None: none yet) — the same rules as the cloud's opShift. → "" or why not."""
    if kind == "out" and last not in ("in", "back", "break"):
        return "Сначала начните смену"
    if kind == "break" and last not in ("in", "back"):
        return "Перерыв уже идёт" if last == "break" else "Сначала начните смену"
    if kind == "back" and last != "break":
        return "Перерыв не начат"
    return ""


def phone_mark(db, login, kind, at, location_id="", op="") -> dict:
    """A phone's mark on this computer (the clinic's Wi-Fi): the row the cloud would make, applied at once."""
    if kind not in KINDS:
        raise ValueError("Неизвестная отметка")
    Timesheet(db)
    day = at[:10]
    rid = "SM-" + (op or secrets.token_hex(8))
    had = db.one("SELECT kind, at FROM shift_marks WHERE id=?", (rid,)) if op else None
    if had:  # 3.29: the same op again (its answer was lost): the mark it made, not a refusal by the rules
        return {"id": rid, "kind": had["kind"], "at": had["at"]}
    if kind != "in":
        last = db.one("SELECT kind FROM shift_marks WHERE login=? AND date=? ORDER BY at DESC, id DESC LIMIT 1", (login, day))
        why = mark_rule(kind, last and last["kind"])
        if why:
            raise ValueError(why)
    with db.tx() as c:
        c.execute("""INSERT OR IGNORE INTO shift_marks(id, login, kind, at, date, location_id, source, applied_at, result, created_at,
                     updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (rid, login, kind, at, day, location_id or "", "phone", None, None,
                                                                    _now(), _now()))
    apply_phone_marks(db)
    return {"id": rid, "kind": kind, "at": at}


# ------------------------------------------------------------------ 3.29: «Моя смена» — the break --
def day_break(marks) -> int:
    """Minutes of the breaks of one day from its marks [(kind, "YYYY-MM-DD HH:MM:SS")] in time order: a break lasts until the
    next mark of any other kind (the end of the break, the leaving, coming back); one still open is not counted yet."""
    total, start = 0, None
    for kind, at in marks:
        try:
            t = datetime.strptime(str(at or "")[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if kind == "break":
            start = start or t
        elif start is not None:
            total += max(0, int((t - start).total_seconds()))
            start = None
    return total // 60


def open_break(marks):
    """When the break still going on in one day's marks [(kind, at)] in time order began (the first «Перерыв» of it, as
    day_break counts), or None."""
    start = None
    for kind, at in marks:
        try:
            t = datetime.strptime(str(at or "")[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        start = (start or t) if kind == "break" else None
    return start


def sync_breaks(db, today=None, days=62) -> int:
    """The breaks of the days with a «Перерыв» of the phone → time_marks.break_min of this computer, worked out from all the
    marks of the day (whatever the order they came in; the same on every computer). A day corrected by hand keeps its break
    unless it has none. → how many days were written."""
    since = ((today or date.today()) - timedelta(days=days)).isoformat()
    try:
        rows = db.q("""SELECT login, date, kind, at FROM shift_marks WHERE date>=? AND (login, date) IN
                       (SELECT login, date FROM shift_marks WHERE date>=? AND kind IN ('break', 'back'))
                       ORDER BY login, date, at, id""", (since, since))
    except sqlite3.OperationalError:
        return 0
    days_ = {}
    for r in rows:
        days_.setdefault((str(r["login"] or "").lower(), r["date"]), []).append((r["kind"], r["at"]))
    n = 0
    for (login, day), marks in days_.items():
        u = db.one("SELECT * FROM users WHERE lower(login)=?", (login,))
        skey = user_person(dict(u)) if u else None
        if not skey:
            continue
        brk = day_break(marks)
        with db.tx() as c:
            cur = c.execute("SELECT break_min, edited FROM time_marks WHERE id=?", (f"{skey}|{day}",)).fetchone()
            if not cur or (cur["edited"] and cur["break_min"] is not None) or cur["break_min"] == brk:
                continue
            c.execute("UPDATE time_marks SET break_min=?, updated_at=? WHERE id=?", (brk, _now(), f"{skey}|{day}"))
            n += 1
    return n


# ------------------------------------------------------------------ 3.29: the shift's checklist of a position --
def checklists(db) -> dict:
    """{role key: [{id, title}]} — «Задачи на смену» the director set for each position."""
    out = {}
    try:
        rows = db.q("SELECT k, v FROM staff_settings WHERE k LIKE 'shift\\_list:%' ESCAPE '\\'")
    except sqlite3.OperationalError:
        return out
    for r in rows:
        try:
            items = json.loads(r["v"] or "[]")
        except ValueError:
            continue
        items = [{"id": str(x.get("id") or ""), "title": str(x.get("title") or "")} for x in items if isinstance(x, dict)]
        out[r["k"][len("shift_list:"):]] = [x for x in items if x["id"] and x["title"]]
    return out


def save_checklist(db, role, items) -> list:
    """The list of one position: [{id?, title}] in order; an item keeps its id (the ticks of today stay with it), a new one
    gets one. An empty list removes it."""
    import auth
    role = str(role or "")
    if role not in auth.roles(db):
        raise ValueError("Должность не найдена")
    out, seen = [], set()
    for x in items or []:
        x = x if isinstance(x, dict) else {"title": x}
        title = " ".join(str(x.get("title") or "").split())[:ITEM_MAX]
        if not title:
            continue
        iid = str(x.get("id") or "")
        if not re.fullmatch(r"[a-z0-9]{4,16}", iid) or iid in seen:
            iid = secrets.token_hex(4)
        seen.add(iid)
        out.append({"id": iid, "title": title})
    if len(out) > LIST_MAX:
        raise ValueError(f"В чек-листе не больше {LIST_MAX} пунктов")
    with db.tx() as c:
        if out:
            c.execute("""INSERT INTO staff_settings(k, v, updated_at) VALUES(?,?,?)
                         ON CONFLICT(k) DO UPDATE SET v=excluded.v, updated_at=excluded.updated_at""",
                      ("shift_list:" + role, json.dumps(out, ensure_ascii=False), _now()))
        else:
            c.execute("DELETE FROM staff_settings WHERE k=?", ("shift_list:" + role,))
    return out


def check_item(db, login, item, done, at, day=None) -> dict:
    """A tick of the shift's checklist (the phone through this computer on the clinic's Wi-Fi; the cloud's opShift «check»
    writes the same row): only an item of the person's list of that day."""
    login = str(login or "").lower()
    day = day or at[:10]
    r = db.one("SELECT checklist FROM shift_days WHERE id=?", (f"{login}|{day}",))
    try:
        items = json.loads((r or {}).get("checklist") or "[]")
    except ValueError:
        items = []
    it = next((x for x in items if isinstance(x, dict) and x.get("id") == item), None)
    if not it:
        raise ValueError("Такого пункта нет в чек-листе смены")
    rid = f"{login}|{day}|{item}"
    with db.tx() as c:
        c.execute("""INSERT INTO shift_checks(id, login, date, item, title, done, at, updated_at) VALUES(?,?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET done=excluded.done, title=excluded.title, at=excluded.at,
                     updated_at=excluded.updated_at""", (rid, login, day, item, str(it.get("title") or ""), 1 if done else 0, at, at))
    return {"id": rid, "item": item, "done": bool(done), "at": at}


# ------------------------------------------------------------------ 3.29: the phone's own days --
DAY_COLS = ("plan_start", "plan_end", "came", "left", "break_min", "fact_min", "late_min", "early_min", "status", "edited",
            "checklist", "break_usual")


def days_window(today=None):
    """The days the phone gets: from the first of the previous month to tomorrow (the history of two months and the plan)."""
    t = today or date.today()
    a = (t.replace(day=1) - timedelta(days=1)).replace(day=1)
    return a, t + timedelta(days=1)


def publish_days(db, today=None, logins=None) -> int:
    """`shift_days` of every active employee with a login (or only `logins`) for the window: written only where the content
    changed, so the same rows worked out on two computers make no new versions; rows of the days before the window and of
    the dismissed are removed. → how many rows were written or removed."""
    today = today or date.today()
    ts = Timesheet(db)
    a, b = days_window(today)
    st = settings(db)
    lists = checklists(db)
    want = None if logins is None else {str(x).lower() for x in logins}
    users = [dict(u) for u in db.q("SELECT * FROM users WHERE status='active' AND COALESCE(login,'')<>''")]
    users = [u for u in users if want is None or u["login"].lower() in want]
    idx = staffref.Index(db)
    keys = {}
    for u in users:
        sk = user_person(u)
        if sk:
            keys[local(db, sk, idx)] = u
    per = {p["key"]: p for p in ts.period(a, b, only=set(keys))["rows"]} if keys else {}
    t0 = today.isoformat()
    old = {}
    for r in db.q("SELECT * FROM shift_days WHERE date BETWEEN ? AND ?", (a.isoformat(), b.isoformat())):
        if want is None or str(r["login"]).lower() in want:
            old[r["id"]] = dict(r)
    new = {}
    for key, u in keys.items():
        login = u["login"].lower()
        cells = (per.get(key) or {}).get("cells") or {}
        role_list = lists.get(u.get("role") or "") or []
        for d in sorted(set(cells) | ({t0} if role_list else set())):
            c = cells.get(d) or {}
            rid = f"{login}|{d}"
            pl = c.get("plan") or [None, None]
            if d >= t0:
                cl = role_list
            else:
                try:
                    cl = json.loads((old.get(rid) or {}).get("checklist") or "[]")
                except ValueError:
                    cl = []
            new[rid] = {"login": login, "date": d, "plan_start": pl[0], "plan_end": pl[1], "came": c.get("came"),
                        "left": c.get("left"), "break_min": int(c.get("break") or 0), "fact_min": int(c.get("fact_min") or 0),
                        "late_min": int(c.get("late") or 0), "early_min": int(c.get("early") or 0),
                        "status": "" if c.get("status") in (None, "untracked") else c["status"], "edited": 1 if c.get("edited") else 0,
                        "checklist": json.dumps(cl, ensure_ascii=False, separators=(",", ":")), "break_usual": st["break_usual"]}
    same = lambda x, y: all(str(x.get(k) if x.get(k) is not None else "") == str(y.get(k) if y.get(k) is not None else "")  # noqa: E731
                            for k in DAY_COLS)
    n = 0
    with db.tx() as c:
        for rid, v in new.items():
            if rid in old and same(old[rid], v):
                continue
            c.execute(f"""INSERT INTO shift_days(id, login, date, {", ".join(f'"{k}"' for k in DAY_COLS)}, updated_at)
                          VALUES(?,?,?,{",".join("?" * len(DAY_COLS))},?)
                          ON CONFLICT(id) DO UPDATE SET {", ".join(f'"{k}"=excluded."{k}"' for k in DAY_COLS)},
                          updated_at=excluded.updated_at""", (rid, v["login"], v["date"], *[v[k] for k in DAY_COLS], _now()))
            n += 1
        gone = [rid for rid in old if rid not in new]
        for rid in gone:
            c.execute("DELETE FROM shift_days WHERE id=?", (rid,))
        n += len(gone)
        if want is None:  # the days before the window, and whoever is not active any more
            active = {u["login"].lower() for u in users}
            stale = [r["id"] for r in c.execute("SELECT id, login, date FROM shift_days").fetchall()
                     if r["date"] < a.isoformat() or str(r["login"]).lower() not in active]
            for rid in stale:
                c.execute("DELETE FROM shift_days WHERE id=?", (rid,))
            n += len(stale)
            c.execute("DELETE FROM shift_checks WHERE date<?", (a.isoformat(),))
    return n
