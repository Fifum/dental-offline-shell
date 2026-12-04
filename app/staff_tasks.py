"""3.27 «Задачи»: a task one employee sets for another — «проверить сроки годности анестетиков до 12:00» — seen in the
program (the bell at the top) and in the phone, and marked «Сделано» by the one who got it.

* Who sets them: the right «Задачи сотрудникам: ставить» (`tasks_assign`). The director has it; any position can be given it.
  Everyone with a login gets tasks and marks their own done.
* A row of `staff_tasks` is replicated (between the computers and through the cloud of the stock, so the phones see it):
  who set it (login, name, position — «От директора» on the phone without the staff list), to whom, what, details, by when,
  the status open → done | cancelled. Nothing of a patient: the forms say not to type it, the row has no field for it.
* The phone marks a task done by an operation of the cloud (`task_done`, the assignee only) or of this computer on the clinic's
  Wi-Fi (phone_lan.py), and sets one (`task_add`) with the right; both write this same row.
* Due: "" (без срока), "YYYY-MM-DD" (by the end of the day) or "YYYY-MM-DD HH:MM". The state of a due — late, today, tomorrow,
  later, none — is worked out when shown, by the clock of the computer (the phone has the same rules, phone/app.js)."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS staff_tasks(
    id TEXT PRIMARY KEY, created_by TEXT, created_name TEXT, created_pos TEXT, assignee TEXT, assignee_name TEXT,
    title TEXT, details TEXT, due TEXT, status TEXT DEFAULT 'open', done_at TEXT, done_by TEXT, created_at TEXT, updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_staff_tasks_assignee ON staff_tasks(assignee, status);
CREATE INDEX IF NOT EXISTS ix_staff_tasks_created_by ON staff_tasks(created_by);
"""
TITLE_MAX, DETAILS_MAX = 200, 1000
MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
GROUPS = (("late", "Просрочено"), ("today", "Сегодня"), ("tomorrow", "Завтра"), ("later", "Позже"), ("none", "Без срока"))
# «От директора»: the setter's position in the genitive (the phone has the same list)
FROM = {"директор": "директора", "управляющий": "управляющего", "администратор": "администратора",
        "менеджер склада": "менеджера склада", "врач": "врача", "медсестра": "медсестры", "кладовщик": "кладовщика",
        "ассистент": "ассистента", "главный врач": "главного врача"}
ID_RE = re.compile(r"^ST-[A-Za-z0-9_-]{6,90}$")


def _now(now=None) -> str:
    return (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _plural(n, a, b, c):
    m = abs(n) % 100
    k = m % 10
    return c if 10 < m < 20 else a if k == 1 else b if 1 < k < 5 else c


def clean_due(v) -> str:
    """"" | "YYYY-MM-DD" | "YYYY-MM-DD HH:MM" (also "ДД.ММ.ГГГГ" and a «T» between the date and the time); ValueError else."""
    s = str(v or "").strip().replace("T", " ")
    if not s:
        return ""
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})(.*)$", s)
    if m:
        s = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}{m.group(4)}"
    m = re.match(r"^(\d{4}-\d{2}-\d{2})(?:\s+(\d{1,2}):(\d{2})(?::\d{2})?)?$", s)
    if not m:
        raise ValueError("Срок: укажите дату, например 31.12.2026, и при желании время")
    try:
        d = date.fromisoformat(m.group(1))
    except ValueError:
        raise ValueError("Срок: такой даты нет") from None
    if m.group(2) is None:
        return d.isoformat()
    h, mi = int(m.group(2)), int(m.group(3))
    if h > 23 or mi > 59:
        raise ValueError("Срок: такого времени нет")
    return f"{d.isoformat()} {h:02d}:{mi:02d}"


def due_state(due: str, now: datetime | None = None) -> str:
    """late | today | tomorrow | later | none — by the clock of this computer."""
    if not due:
        return "none"
    now = now or datetime.now()
    d = date.fromisoformat(due[:10])
    if d < now.date() or (d == now.date() and len(due) > 10 and due[11:16] < now.strftime("%H:%M")):
        return "late"
    if d == now.date():
        return "today"
    return "tomorrow" if d == now.date() + timedelta(days=1) else "later"


def due_label(due: str, now: datetime | None = None) -> str:
    """«сегодня до 12:00», «завтра», «8 декабря», «просрочено на 2 дня», «без срока»."""
    if not due:
        return "без срока"
    now = now or datetime.now()
    d = date.fromisoformat(due[:10])
    hm = f" до {due[11:16]}" if len(due) > 10 else ""
    late = (now.date() - d).days
    if late > 0:
        return f"просрочено на {late} {_plural(late, 'день', 'дня', 'дней')}"
    if d == now.date():
        return f"сегодня{hm}"
    if d == now.date() + timedelta(days=1):
        return f"завтра{hm}"
    return f"{d.day} {MONTHS[d.month - 1]}{' ' + str(d.year) if d.year != now.year else ''}{hm}"


def from_label(pos: str, name: str) -> str:
    """«От директора» for a known position, else «Задача от: Белова И.»."""
    g = FROM.get(str(pos or "").strip().casefold())
    if g:
        return f"От {g}"
    parts = str(name or "").split()
    short = f"{parts[0]} {parts[1][0]}." if len(parts) > 1 else (parts[0] if parts else "")
    return f"Задача от: {short}" if short else "Задача"


class StaffTasks:
    def __init__(self, db):
        self.db = db
        with db._lock:
            db.conn.executescript(SCHEMA)
            db.conn.commit()

    # ------------------------------------------------------------------ reading --
    def view(self, r, now=None) -> dict:
        x = dict(r)
        x["state"] = "done" if x["status"] == "done" else "cancelled" if x["status"] == "cancelled" else due_state(x["due"] or "", now)
        x["due_label"] = due_label(x["due"] or "", now)
        x["from"] = from_label(x.get("created_pos"), x.get("created_name"))
        return x

    def mine(self, login, now=None) -> list:
        """Open tasks of this person: the late first, then by the due; without a due last."""
        rows = self.db.q("SELECT * FROM staff_tasks WHERE assignee=? AND status='open'", (str(login or "").lower(),))
        out = [self.view(r, now) for r in rows]
        order = {k: i for i, (k, _) in enumerate(GROUPS)}
        out.sort(key=lambda x: (order[x["state"]], x["due"] or "9999", x["created_at"] or ""))
        return out

    def open_count(self, login) -> int:
        return self.db.one("SELECT COUNT(*) AS n FROM staff_tasks WHERE assignee=? AND status='open'",
                           (str(login or "").lower(),))["n"]

    def set_by(self, login, now=None, days=30) -> list:
        """What this person set: every open one and what was done or cancelled in the last `days` days, the newest first."""
        since = _now((now or datetime.now()) - timedelta(days=days))
        rows = self.db.q("SELECT * FROM staff_tasks WHERE created_by=? AND (status='open' OR COALESCE(updated_at, created_at)>=?) "
                         "ORDER BY created_at DESC LIMIT 200", (str(login or "").lower(), since))
        return [self.view(r, now) for r in rows]

    def people(self) -> list:
        """Whom a task can be given: every active employee with a login."""
        import auth
        titles = {k: v["title"] for k, v in auth.roles(self.db).items()}
        return [{"login": u["login"].lower(), "name": u["name"] or u["login"],
                 "role_title": titles.get(u["role"] or "", u["position"] or "")}
                for u in self.db.q("SELECT login, name, role, position FROM users WHERE status='active' AND COALESCE(login,'')<>'' "
                                   "ORDER BY name")]

    # ------------------------------------------------------------------ changes --
    def add(self, actor: dict, f: dict, now=None) -> dict:
        """A new task from `actor` (the right is checked by the caller). `f`: assignee, title, details, due; `id` from a phone's
        operation («ST-<op>»): the same operation again returns the task it made."""
        f = f if isinstance(f, dict) else {}
        tid = str(f.get("id") or "").strip()
        if tid:
            if not ID_RE.match(tid):
                raise ValueError("Неверный номер задачи")
            old = self.db.one("SELECT * FROM staff_tasks WHERE id=?", (tid,))
            if old:
                return self.view(old, now)
        title = " ".join(str(f.get("title") or "").split())[:TITLE_MAX]
        if not title:
            raise ValueError("Напишите, что сделать")
        details = str(f.get("details") or "").strip()[:DETAILS_MAX]
        due = clean_due(f.get("due"))
        login = str(f.get("assignee") or "").strip().lower()
        who = next((p for p in self.people() if p["login"] == login), None)
        if not who:
            raise ValueError("Выберите сотрудника, которому ставите задачу")
        import auth
        pos = auth.roles(self.db).get((actor or {}).get("role") or "", {}).get("title") or (actor or {}).get("position") or ""
        at = _now(now)
        row = {"id": tid or "ST-" + uuid.uuid4().hex[:16], "created_by": str((actor or {}).get("login") or "").lower(),
               "created_name": (actor or {}).get("name") or (actor or {}).get("login") or "", "created_pos": pos,
               "assignee": login, "assignee_name": who["name"], "title": title, "details": details, "due": due, "status": "open",
               "done_at": None, "done_by": None, "created_at": at, "updated_at": at}
        with self.db.tx() as c:
            c.execute(f"INSERT INTO staff_tasks({', '.join(row)}) VALUES({', '.join('?' * len(row))})", list(row.values()))
        return self.view(row, now)

    def done(self, actor: dict, tid, now=None) -> dict:
        """«Сделано» — only the one who got the task."""
        t = self.db.one("SELECT * FROM staff_tasks WHERE id=?", (str(tid or ""),))
        if not t:
            raise ValueError("Задача не найдена")
        if t["assignee"] != str((actor or {}).get("login") or "").lower():
            raise ValueError("Отметить задачу сделанной может только тот, кому её поставили")
        if t["status"] == "cancelled":
            raise ValueError("Эту задачу отменили — отмечать её не нужно")
        if t["status"] == "done":
            return self.view(t, now)
        at = _now(now)
        with self.db.tx() as c:
            c.execute("UPDATE staff_tasks SET status='done', done_at=?, done_by=?, updated_at=? WHERE id=? AND status='open'",
                      (at, t["assignee"], at, t["id"]))
        return self.view(self.db.one("SELECT * FROM staff_tasks WHERE id=?", (t["id"],)), now)

    def cancel(self, actor: dict, tid, now=None) -> dict:
        """«Отменить» — the one who set it (or the director), while it is open."""
        t = self.db.one("SELECT * FROM staff_tasks WHERE id=?", (str(tid or ""),))
        if not t:
            raise ValueError("Задача не найдена")
        a = actor or {}
        if t["created_by"] != str(a.get("login") or "").lower() and a.get("role") != "director":
            raise ValueError("Отменить задачу может только тот, кто её поставил")
        if t["status"] == "done":
            raise ValueError("Задачу уже сделали — отменять нечего")
        if t["status"] == "open":
            at = _now(now)
            with self.db.tx() as c:
                c.execute("UPDATE staff_tasks SET status='cancelled', updated_at=? WHERE id=? AND status='open'", (at, t["id"]))
        return self.view(self.db.one("SELECT * FROM staff_tasks WHERE id=?", (t["id"],)), now)
