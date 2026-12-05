"""The assistant's «как…» and tasks to employees. «Как дать задание медсестре?» used to go to the model, which picked
«задача CRM» and filled it with a patient, a doctor and a day of its own («Напомнить Пациенту … к доктору Смирнову,
2026-12-05, в 14:00») — a task for the one who asked, due today. Now:
- «как… / где…» about the program is answered from the guide (its section, a button that opens it); the staff tasks
  get their own answer with the button of the window «Задачи»; a «как…» question never proposes a change;
- what the model puts into its fields is kept only when the question says it (_ground);
- «Поставь задачу медсестре: проверить стерилизатор завтра до 12:00» proposes a staff task (3.27, task_add), for those
  with «Задачи сотрудникам: ставить»; a patient's task of the CRM («напомни перезвонить Иванову») stays as it was."""
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import ai  # noqa: E402
import assistant as A  # noqa: E402
import auth  # noqa: E402
import config  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import guide  # noqa: E402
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


d = dbm.DB(); demo.ensure_demo(d, force=True)
a = Api(d, W())
auth.Auth(d)
T = date.today()
PEOPLE = (("boss", "Кравцова Ольга Петровна", "Директор", "director"), ("ira", "Смирнова Ирина", "Медсестра", "nurse"),
          ("lena", "Орлова Елена", "Администратор", "admin"))
with d.tx() as c:
    for lg, nm, pos, role in PEOPLE:
        c.execute("INSERT OR REPLACE INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,?,?)",
                  (lg, nm, pos, role, "active", "2025-01-01"))
pz = a.create_patient({"lname": "Зарецкая", "fname": "Анна"})["id"]
pzm = a.create_patient({"lname": "Зарецкий", "fname": "Иван"})["id"]


def user(login):
    return dict(d.one("SELECT * FROM users WHERE login=?", (login,)))


def as_(login, fn):
    auth.set_current_user(user(login) if login else None)
    try:
        return fn()
    finally:
        auth.set_current_user(None)


def ask(q, login="boss"):
    return as_(login, lambda: a.assistant_ask(q, {}))


check("the director may set tasks, the administrator may not (as shipped)",
      "tasks_assign" in auth.Auth.effective_perms(user("boss")) and "tasks_assign" not in auth.Auth.effective_perms(user("lena")))

# ------------------------------------------------------------------ the guide cut into sections
secs = guide.sections()
chap = {s["chapter"] for s in secs}
check("the guide in sections", len(secs) > 60 and {"tasks", "phone", "schedule", "shifts"} <= chap, len(secs))
check("a chapter's lead is a section too", any(s["chapter"] == "tasks" and s["title"] == "" and s["lines"] for s in secs))
check("plain text: no «**», pictures, tables or anchors",
      not any("**" in x or "![" in x or x.startswith("|") or "{#" in x for s in secs for x in s["lines"] + [s["title"], s["chapter_title"]]))
check("no table of contents", "toc" not in chap and "top" not in chap)

# ------------------------------------------------------------------ «как…» from the guide, without the AI
r = ask("как дать задание медсестре?")
check("the question of the screenshot: an answer, not a task", r["tool"] == "howto" and "action" not in r and "Задачи" in r["text"], r)
check("…with the button of the window «Задачи» and the chapter", [x["go"] for x in r["rows"]] == [{"tasks": 1}, {"guide": "tasks"}], r["rows"])
check("…and how to say it to the assistant", any("Поставь задачу медсестре" in x for x in r["lines"]), r["lines"])
check("…nothing invented", not re.search(r"Смирнов|консультац|2026", r["text"] + " ".join(r["lines"])), r)
for q, ch, part in (("Как подключить телефон?", "phone", "Подключить"), ("Как записать пациента?", "schedule", "Записать пациента"),
                    ("где поменять ПИН-код?", "login", "ПИН"), ("где посмотреть табель", "shifts", ""),
                    ("как распечатать счёт", "billing", "Счёт"), ("Как поставить задачу сотруднику?", "tasks", "")):
    r = ask(q)
    go = [x["go"] for x in r.get("rows", [])]
    check(f"«{q}» → the guide «{ch}»", r["tool"] == "howto" and "action" not in r and ({"guide": ch} in go)
          and part in r["text"], r)
r = ask("Как подключить телефон?")
check("the points of the section, short", 1 <= len(r["lines"]) <= 3 and all(len(x) <= 241 for x in r["lines"]), r["lines"])
r = ask("как запишу Зарецкую на четверг к Гусевой?")
check("a «как…» with a patient's name proposes nothing", r["tool"] == "howto" and "action" not in r, r)
check("the clinic's surnames never decide the place", ask("как погода у Гусевой")["tool"] != "howto")
ast = A.Assistant(a)
check("no answer in the guide → no «как…»", ast.route("как погода") is None)
check("«как прошла неделя» is still the summary", ast.route("как прошла неделя")["tool"] == "week")
check("a dental «как…» is not about the program", (ast.route("как объяснить пациенту, что такое пульпит") or {}).get("tool") != "howto")
ast._howto_find = lambda text: None   # a «как…» the guide does not know: still no change proposed
r = as_("boss", lambda: ast.ask("как запишу Зарецкую на четверг к Гусевой"))
check("«как…» routed to a booking → the guide's answer, no booking", r["tool"] == "howto" and "action" not in r
      and r["rows"][0]["go"] == {"guide": ""}, r)
r = ask("как дать задание медсестре?", "lena")
check("without the right: where it is and who gives the right", r["tool"] == "howto" and any("Должности и права" in x for x in r["lines"])
      and not any("Поставь задачу" in x for x in r["lines"]), r["lines"])
check("a nurse asks too", ask("как дать задание медсестре?", "ira")["tool"] == "howto")

# ------------------------------------------------------------------ a task to an employee
tmr = T + timedelta(days=1)
r = ask("Поставь задачу медсестре: проверить стерилизатор завтра до 12:00")
f = (r.get("action") or {}).get("args", [{}])[0]
check("staff task proposed", r["tool"] == "staff_task" and r["action"]["method"] == "task_add" and f.get("assignee") == "ira"
      and f.get("title") == "Проверить стерилизатор" and f.get("due") == f"{tmr} 12:00", r)
check("…whom and when, in words", "Кому: Смирнова Ирина — медсестра" in r["lines"] and "Срок: завтра до 12:00" in r["lines"], r["lines"])
check("nothing set before «Поставить задачу»", d.one("SELECT COUNT(*) AS n FROM staff_tasks")["n"] == 0)
t1 = as_("boss", lambda: a.task_add(f))
t2 = as_("boss", lambda: a.task_add(f))
check("the button sets it once", t1["id"] == t2["id"] and d.one("SELECT COUNT(*) AS n FROM staff_tasks")["n"] == 1, (t1, t2))
mine = as_("ira", lambda: a.tasks())["mine"]
check("the nurse has it", [x["title"] for x in mine] == ["Проверить стерилизатор"] and mine[0]["due"] == f"{tmr} 12:00", mine)
r = ask("поручи Орловой обзвонить поставщиков до 15")
f = r["action"]["args"][0]
check("by surname, «до 15» is today's 15:00", f["assignee"] == "lena" and f["title"] == "Обзвонить поставщиков" and f["due"] == f"{T} 15:00", r)
smir = [p for p in d.q("SELECT name FROM patients") if str(p["name"]).startswith("Смирнова ")]
r = ask("задание Смирновой: сдать журнал стерилизации к пятнице")
f = (r.get("action") or {}).get("args", [{}])[0]
check("«задание Смирновой» is the nurse's even with patients Смирнова", r["tool"] == "staff_task" and f.get("assignee") == "ira"
      and f.get("title") == "Сдать журнал стерилизации" and f.get("due") == A.parse_day("к пятнице").isoformat(), (len(smir), r))
r = ask("Задача Смирновой: пригласить на гигиену через месяц")
check("an invitation of a patient stays a CRM task", r["tool"] == "task", r)
r = ask("Напомни перезвонить Зарецкому через неделю")
check("the CRM task as before", r["action"]["method"] == "crm_task_save" and r["action"]["args"][0]["patient_id"] == pzm, r)
r = ask("Напомни медсестре заказать перчатки")
check("«напомни медсестре» → her task, without a due", r["tool"] == "staff_task" and r["action"]["args"][0]["due"] == ""
      and r["action"]["args"][0]["title"] == "Заказать перчатки", r)
r = ask("поставь задачу сотруднику")
check("asks whom", r["tool"] == "staff_task" and "action" not in r and "Кому" in r["text"], r)
r = ask("Поставь задачу медсестре на вчера: сдать журнал")
check("no due in the past", "прошёл" in r["text"] and "action" not in r, r)
r = ask("Поставь задачу врачу Гусевой проверить снимки")
check("a doctor without a login cannot get a task", "action" not in r and "учётной записью" in r["text"], r)
r = ask("Поставь задачу медсестре: проверить стерилизатор", "lena")
check("without the right: refused, with who gives it", r.get("denied") and "Должности и права" in r["text"], r)
r = ask("Поставь задачу медсестре: проверить стерилизатор", None)
check("the desktop window without a login: sign in first", "action" not in r and "учётной записью" in r["text"], r)
with d.tx() as c:
    c.execute("INSERT OR REPLACE INTO users(login, name, position, role, status, created_at) VALUES(?,?,?,?,?,?)",
              ("anna", "Белова Анна", "Медсестра", "nurse", "active", "2025-01-01"))
r = ask("Поставь задачу медсестре: проверить стерилизатор")
check("two nurses → asks which", "action" not in r and "Кому именно" in r["text"] and len(r["lines"]) == 2, r)
r = ask("Поставь задачу медсестре Беловой: проверить стерилизатор")
check("…the surname decides", r["action"]["args"][0]["assignee"] == "anna" and r["action"]["args"][0]["title"] == "Проверить стерилизатор", r)
h = ask("что ты умеешь")
check("the help shows the new examples to the director", "Как подключить телефон?" in h["examples"]
      and any(e.startswith("Поставь задачу медсестре") for e in h["examples"]), h["examples"])
h = ask("что ты умеешь", "ira")
check("…and no staff task to a nurse without the right", not any(e.startswith("Поставь задачу") for e in h["examples"])
      and "Как подключить телефон?" in h["examples"], h["examples"])

# ------------------------------------------------------------------ what the model says is checked against the question
# the model's invented day is never today (a task without a day is due today: on 2026-12-05 the old fixed «2026-12-05» of
# the model was the task's own due day and the check below failed on that day alone)
INV_DAY = (date.today() + timedelta(days=400)).isoformat()
inv = {"name": "Смирнову", "doctor": "Смирнов", "date": INV_DAY, "date_to": "", "time": "14:00", "months": 0, "service": "",
       "text": f"Напомнить Пациенту о необходимости прийти на консультацию к врачу к доктору Смирнову, {INV_DAY}, в 14:00"}
g = A._ground("как дать задание медсестре?", inv)
check("an invented patient, doctor, day, time and text are dropped", not any(g[k] for k in ("name", "doctor", "date", "time", "text")), g)
g = A._ground("Запишите Смирнову Ольгу на пятницу в 11 к Петрову",
              {"name": "Смирнова Ольга", "doctor": "Петров", "date": "2026-12-11", "time": "11:00", "text": "", "months": 0})
check("what the question says is kept (any case form)", g["name"] == "Смирнова Ольга" and g["doctor"] == "Петров"
      and g["date"] == "2026-12-11" and g["time"] == "11:00", g)
check("a task's text mostly from the question is kept", A._grounded("Перезвонить Ивановой через неделю", "напомни перезвонить Ивановой через неделю", 0.75))
check("numbers must be in the question", not A._grounded("в 14:00", "перезвонить вечером") and A._grounded("в 9", "в 09 утра"))
check("the model is told not to invent and about «как…»", "ничего не придумывай" in A.ROUTE_TASK and "howto" in A.ROUTE_TASK
      and "staff_task" in A.ROUTE_TASK)

REPLY = {"r": ""}
real_chat = ai._chat
ai._chat = lambda m, s=None: REPLY["r"]
config.save_settings({"ai": {**ai.DEFAULTS, "enabled": True, "provider": "openai", "base_url": "http://127.0.0.1:9", "model": "x"}})
REPLY["r"] = '{"tool": "task", ' + ", ".join(f'"{k}": "{v}"' for k, v in inv.items() if k != "months") + "}"
r = ask("как дать задание медсестре?")
check("with the AI on, the screenshot's question is still answered from the guide", r["tool"] == "howto" and "action" not in r
      and r["engine"] == "rules", r)
r = ask("медсестра пусть проверит стерилизатор")
check("the model's invented task: none of its patient, doctor or day reaches the proposal",
      "action" in r and not re.search(r"Смирнов|консультац|14:00|" + INV_DAY, str(r["action"])) and r["action"]["args"][0].get("patient_id") is None, r)
REPLY["r"] = '{"tool": "book", "name": "Зарецкая", "doctor": "Гусева"}'
ast2 = A.Assistant(a)
ast2._howto_find = lambda text: None
r = as_("boss", lambda: ast2.ask("каким образом записывать к Гусевой"))
check("the model's change for a «как…» question is not proposed", r["tool"] == "howto" and "action" not in r, r)
REPLY["r"] = '{"tool": "howto"}'
r = ask("хочу подключить свой смартфон")
check("the model may pick «как…»", r["tool"] == "howto" and {"guide": "phone"} in [x["go"] for x in r["rows"]], r)
REPLY["r"] = '{"tool": "task", "text": "Проверить стерилизатор"}'
r = ask("медсестре Беловой поручение проверить стерилизатор")
check("a CRM task the model chose, with a nurse named → her task", r["tool"] == "staff_task"
      and r["action"]["args"][0]["assignee"] == "anna", r)
ai._chat = real_chat
config.save_settings({"ai": {**ai.DEFAULTS}})

# ------------------------------------------------------------------ the panel can do it
js = (ROOT / "app" / "ui" / "ai.js").read_text(encoding="utf-8")
check("the panel may call task_add", re.search(r"AI_DO = \{[^}]*task_add: \"task_add\"", js))
check("the panel opens «Задачи» and the guide's chapter", "openTasks()" in js and "openGuide(g.guide" in js)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for x in FAIL:
    print(" -", x)
sys.exit(1 if FAIL else 0)
