"""3.22: «Передача денежных средств» — an administrator hands cash from the drawer to a named person, the act prints in two copies,
the recipient confirms the receipt under their own account (a client's spec, «Обязательные требования программисту»).

Checked through the server, with real logins: the rights of the positions; a specific recipient (an employee with the right to
receive, never oneself; a collector by name); not more than the drawer; the drawer and «в процессе передачи» count the money once;
only the recipient confirms, under their own login (a collector's transfer — the director, with the receipt attached); a refusal
keeps the money «в процессе» until it is returned to the drawer; partial and repeated transfers in a day; a finished transfer is
never changed or deleted (the server refuses, the database refuses); the act's number is unique per computer; the recipient's
notice and the director's count; the report per recipient for any period; the journal of financial control and the journal of
actions; a transfer is not an expense (expenses, the day's expenses, the cash flow); the day report and the Telegram reminder;
replication (the rule «a confirmation wins», CATCHUP) and leaving the demo. The JS parts are checked statically."""
import json
import os
import re
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import cash_transfer  # noqa: E402
import config  # noqa: E402
import daily  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import demo_sandbox  # noqa: E402
import finance  # noqa: E402
import finreport  # noqa: E402
import replica  # noqa: E402
import requests  # noqa: E402
from main import Api  # noqa: E402
from server import ClinicServer  # noqa: E402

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
T = date.today().isoformat()

# ------------------------------------------------------------------ rights
P = auth.PERM_KEYS
check("three new rights, in «Деньги»", {"cash_transfer", "cash_receive", "cash_control"} <= set(P)
      and {"cash_transfer", "cash_receive", "cash_control"} <= set(dict(auth.PERM_GROUPS)["Деньги"]))
check("an administrator hands over and receives; the director has all; a doctor nothing",
      {"cash_transfer", "cash_receive"} <= set(auth.ROLES["admin"]["perms"]) and "cash_control" not in auth.ROLES["admin"]["perms"]
      and not {"cash_transfer", "cash_receive", "cash_control"} & set(auth.ROLES["doctor"]["perms"]))
for m in ("cash_transfer_form", "cash_transfer_make", "cash_transfers", "cash_transfer_info", "cash_transfer_confirm", "cash_transfer_reject",
          "cash_transfer_return", "cash_transfer_printed", "cash_transfer_file_add", "cash_transfer_file_open", "cash_transfer_report",
          "cash_transfer_journal"):
    check(f"{m}: a right is set", m in auth.METHOD_PERMS and callable(getattr(a, m, None)))
    check(f"{m}: writes its own journal line (no id-only line)", m not in auth.AUDITED)
check("only the recipient's right confirms", auth.METHOD_PERMS["cash_transfer_confirm"] == ("cash_receive", "cash_control")
      and auth.METHOD_PERMS["cash_transfer_make"] == "cash_transfer")

s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
ClinicServer(a, d, port=PORT, host="127.0.0.1").start()


def call(kind, name, *args, token=""):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/{kind}/{name}", data=json.dumps(list(args)).encode(),
                                 headers={"Content-Type": "application/json", "X-Session": token}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def ok(name, *args, token):
    code, r = call("api", name, *args, token=token)
    if code != 200:
        FAIL.append(f"{name}: {code} {r}")
    return r


def refused(title, name, *args, token, text=""):
    code, r = call("api", name, *args, token=token)
    check(title, code >= 400 and text in (r.get("error") or ""), (code, r))


TD = call("auth", "bootstrap", {"name": "Петров Сергей Иванович", "login": "dir", "password": "secret1"})[1]["token"]
role = call("auth", "role_save", {"title": "Менеджер", "base": "stock_manager", "perms": ["stock_view", "cash_receive"]}, token=TD)[1]
boss = call("auth", "role_save", {"title": "Учредитель", "base": "assistant", "perms": ["reports", "accounting"]}, token=TD)[1]
TOK = {}
for login, name, r in (("adm", "Иванова Анна Петровна", "admin"), ("adm2", "Кузнецова Мария", "admin"),
                       ("mgr", "Смирнов Олег Викторович", role["key"]), ("doc", "Орлов Дмитрий", "doctor")):
    call("auth", "register", {"name": name, "login": login, "password": "secret1"})
    u = next(x for x in call("auth", "staff_list", token=TD)[1]["staff"] if x["login"] == login)
    call("auth", "staff_save", {"id": u["id"], "role": r, "status": "active"}, token=TD)
    TOK[login] = call("auth", "login", login, "secret1")[1]["token"]
TA, TA2, TM, TDOC = TOK["adm"], TOK["adm2"], TOK["mgr"], TOK["doc"]
check("a position saved now knows the new rights: the director decides", "cash_control" not in auth.roles(d)[boss["key"]]["perms"])
with d.tx() as c:  # the same position saved before 3.22
    c.execute("UPDATE staff_roles SET known=? WHERE key=?", (json.dumps(auth.PERM_KEYS[:auth.PERM_KEYS.index("cash_transfer")]), boss["key"]))
check("a founder's own position with «Бухгалтерия» saved before 3.22 sees the transfers",
      {"cash_control", "cash_receive"} <= set(auth.roles(d)[boss["key"]]["perms"]), auth.roles(d)[boss["key"]]["perms"])
refused("a doctor cannot hand money over", "cash_transfer_form", token=TDOC)

# ------------------------------------------------------------------ the form; no shift — no transfer
f = ok("cash_transfer_form", token=TA)
check("no shift: the form says so", f["shift"] is False and f["users"] is True)
refused("no shift: refused", "cash_transfer_make", {"amount": 100, "to_kind": "director", "to_login": "dir", "dest": "director_safe"}, token=TA,
        text="откройте кассовую смену")
ok("cash_shift_open", {"open_cash": 185000}, token=TA)
f = ok("cash_transfer_form", token=TA)
who = {p["login"]: p["kinds"] for p in f["people"]}
check("the drawer by the count of the shift", f["available"] == 185000, f["available"])
check("who may receive: the director, another administrator, the manager — not oneself, not a doctor",
      who == {"dir": ["director", "other"], "adm2": ["admin", "other"], "mgr": ["manager", "other"]}, who)
check("five «Кому» and five «Куда» of the spec", [k["title"] for k in f["kinds"]] == ["Директору", "Менеджеру", "Другому администратору",
      "Инкассатору", "Другому уполномоченному сотруднику"] and [x["title"] for x in f["dests"]] == ["Основная касса клиники", "Сейф директора",
      "Для внесения на расчётный счёт", "Другая операционная касса", "Под отчёт сотруднику"])

# ------------------------------------------------------------------ a specific recipient, not more than the drawer
base = {"amount": 150000, "to_kind": "director", "to_login": "dir", "dest": "director_safe", "comment": "Выручка в сейф директора"}
refused("a sum", "cash_transfer_make", {**base, "amount": 0}, token=TA, text="больше нуля")
refused("a wrong sum", "cash_transfer_make", {**base, "amount": "сто"}, token=TA, text="неверно")
refused("not more than the drawer", "cash_transfer_make", {**base, "amount": 185000.01}, token=TA, text="В кассе по расчёту 185 000 ₽")
refused("«Кому»", "cash_transfer_make", {**base, "to_kind": ""}, token=TA, text="кому")
refused("«Куда»", "cash_transfer_make", {**base, "dest": "pocket"}, token=TA, text="куда")
refused("a specific recipient", "cash_transfer_make", {**base, "to_login": ""}, token=TA, text="Выберите получателя")
refused("never to oneself", "cash_transfer_make", {**base, "to_kind": "admin", "to_login": "adm"}, token=TA, text="самому себе")
refused("not to someone without the right to receive", "cash_transfer_make", {**base, "to_kind": "other", "to_login": "doc"}, token=TA,
        text="Выберите получателя")
refused("the recipient fits «Кому»", "cash_transfer_make", {**base, "to_kind": "director", "to_login": "adm2"}, token=TA, text="не «директору»")
refused("a collector by name", "cash_transfer_make", {**base, "to_kind": "collector", "to_login": "", "to_name": "П"}, token=TA,
        text="инкассатора")
check("nothing made by the refusals", not d.one("SELECT 1 AS x FROM cash_transfers"))

# ------------------------------------------------------------------ the transfer
rid = "rq-" + str(time.time())
t1 = ok("cash_transfer_make", {**base, "request_id": rid}, token=TA)
again = ok("cash_transfer_make", {**base, "request_id": rid}, token=TA)
check("a double click makes one transfer", again["id"] == t1["id"] and d.one("SELECT COUNT(*) AS n FROM cash_transfers")["n"] == 1)
series = config.load_settings()["ct_series"]
check("the act's number: this computer's series and six digits", re.fullmatch(r"[0-9A-Z]{4,}-000001", t1["number"]) and t1["number"].startswith(series)
      and config.node_id().upper().startswith(series), (t1["number"], series))
check("pending, the parties, the snapshot of names and positions",
      t1["status"] == "pending" and t1["created_by"] == "Иванова Анна Петровна" and t1["created_pos"] == "Администратор"
      and t1["to_name"] == "Петров Сергей Иванович" and t1["to_pos"] == "Директор" and t1["dest_title"] == "Сейф директора", t1)
check("the act takes the program's name from config.BRAND", t1["clinic"]["brand"] == config.BRAND["name"])
sh = ok("cash_shift", token=TA)
check("the money left the drawer at once", sh["shift"]["expected_cash"] == 35000 and sh["shift"]["transfers_out"] == 150000, sh["shift"])
check("…and is counted «в процессе передачи», separately", sh["in_transit"] == {"sum": 150000, "n": 1, "rejected": 0}, sh["in_transit"])
check("the shift's moves show the transfer", any(m.get("transfer") == t1["number"] and m["kind"] == "out" for m in sh["shift"]["moves"]))
check("a transfer is not an expense", not d.one("SELECT 1 AS x FROM expenses WHERE amount=150000")
      and ok("day_expenses", token=TA)["total"] == 0)
check("the step is in the log", [x["action"] for x in t1["log"]] == ["Оформлена передача"])
check("…and in the journal of actions", d.one("SELECT detail FROM audit WHERE action='Передача денег из кассы'")["detail"].startswith(f"№ {t1['number']}: 150 000 ₽"))

# the act is printed twice at once; again later — the log says so
p = ok("cash_transfer_printed", t1["id"], 2, token=TA)
p = ok("cash_transfer_printed", t1["id"], 2, token=TA)
check("printing is in the log, the second time as «повторно»", [x["action"] for x in p["log"]][1:] == ["Акт напечатан", "Акт напечатан повторно"]
      and p["log"][1]["detail"] == "2 экз.", p["log"])

# ------------------------------------------------------------------ the notice and who sees what
st_d, st_a, st_a2 = ok("status", token=TD), ok("status", token=TA), ok("status", token=TA2)
check("the recipient's notice", st_d["ct_wait"] == 1 and st_d["ct_mine"][0]["number"] == t1["number"] and st_d["ct_mine"][0]["amount"] == 150000
      and st_d["ct_mine"][0]["created_by"] == "Иванова Анна Петровна", st_d.get("ct_mine"))
check("the director counts every unconfirmed transfer", st_d["ct_open"] == 1 and st_d["ct_open_sum"] == 150000)
check("the administrator has nothing to confirm, no director's count", st_a["ct_wait"] == 0 and "ct_open" not in st_a)
check("another administrator does not see it", [x["id"] for x in ok("cash_transfers", {}, token=TA2)["items"]] == [] and "ct_open" not in st_a2)
refused("…nor opens it", "cash_transfer_info", t1["id"], token=TA2, text="другого сотрудника")
check("the maker sees it", [x["id"] for x in ok("cash_transfers", {}, token=TA)["items"]] == [t1["id"]])

# ------------------------------------------------------------------ only the recipient confirms, under their own account
refused("the maker cannot confirm", "cash_transfer_confirm", t1["id"], token=TA, text="только получатель — Петров Сергей Иванович")
refused("nor another administrator", "cash_transfer_confirm", t1["id"], token=TA2)
refused("a doctor cannot even try", "cash_transfer_confirm", t1["id"], token=TDOC)
c1 = ok("cash_transfer_confirm", t1["id"], "", token=TD)
check("confirmed: the transfer is finished", c1["status"] == "confirmed" and c1["confirmed_by"] == "Петров Сергей Иванович" and not c1["open"])
sh = ok("cash_shift", token=TA)
check("the money is counted once: still out of the drawer, no longer «в процессе»", sh["shift"]["expected_cash"] == 35000
      and sh["in_transit"]["n"] == 0, (sh["shift"]["expected_cash"], sh["in_transit"]))
check("the notice is gone", ok("status", token=TD)["ct_wait"] == 0 and ok("status", token=TD)["ct_open"] == 0)

# ------------------------------------------------------------------ a finished transfer is never changed
refused("not confirmed twice", "cash_transfer_confirm", t1["id"], token=TD, text="уже завершена")
refused("not refused after", "cash_transfer_reject", t1["id"], "нет", token=TD, text="уже завершена")
refused("not returned to the drawer after", "cash_transfer_return", t1["id"], "ошибка", token=TA, text="уже завершена")
check("no call deletes or edits a transfer", not [m for m in dir(a) if m.startswith("cash_transfer") and any(w in m for w in ("delete", "edit", "save", "update"))])
for sql, args in (("UPDATE cash_transfers SET amount=1 WHERE id=?", (t1["id"],)), ("DELETE FROM cash_transfers WHERE id=?", (t1["id"],)),
                  ("UPDATE cash_transfer_log SET detail='x' WHERE transfer_id=?", (t1["id"],)),
                  ("DELETE FROM cash_transfer_log WHERE transfer_id=?", (t1["id"],))):
    try:
        with d.tx() as c:
            c.execute(sql, args)
        FAIL.append(f"the database let through: {sql}")
    except Exception as e:  # noqa: BLE001
        check(f"the database refuses: {sql[:30]}", "нельзя" in str(e) or "не изменяется" in str(e), e)
check("the transfer is intact", d.one("SELECT amount FROM cash_transfers WHERE id=?", (t1["id"],))["amount"] == 150000)
try:
    with d.tx() as c:
        c.execute("DELETE FROM cash_transfers WHERE confirmed_at IS NULL")
    check("a pending transfer is not deleted either", True)
except Exception:  # noqa: BLE001
    FAIL.append("a delete of no rows was refused")

# ------------------------------------------------------------------ partial and repeated transfers; a refusal; back to the drawer
t2 = ok("cash_transfer_make", {"amount": 20000, "to_kind": "manager", "to_login": "mgr", "dest": "main_cash", "comment": "в основную кассу"}, token=TA)
t3 = ok("cash_transfer_make", {"amount": 10000, "to_kind": "manager", "to_login": "mgr", "dest": "main_cash"}, token=TA)
check("numbers follow on this computer", [t2["number"][-6:], t3["number"][-6:]] == ["000002", "000003"])
f = ok("cash_transfer_form", token=TA)
check("the form tells what was handed over today", f["today"] == {"n": 3, "sum": 180000} and f["available"] == 5000, f["today"])
refused("the drawer is the limit again", "cash_transfer_make", {**base, "amount": 5000.01}, token=TA, text="В кассе по расчёту 5 000 ₽")
check("the manager has two to confirm", ok("status", token=TM)["ct_wait"] == 2)
refused("a refusal needs a reason", "cash_transfer_reject", t2["id"], "", token=TM, text="что не так")
r2 = ok("cash_transfer_reject", t2["id"], "пересчитал — 19 000 ₽", token=TM)
check("refused: still «в процессе», the drawer unchanged", r2["status"] == "rejected" and r2["open"]
      and ok("cash_shift", token=TA)["shift"]["expected_cash"] == 5000 and ok("cash_shift", token=TA)["in_transit"]["rejected"] == 1)
check("the maker is told", ok("status", token=TA)["ct_back"] == 1)
refused("only the maker or the director returns money to the drawer", "cash_transfer_return", t2["id"], "вернул", token=TA2)
refused("a return needs a reason", "cash_transfer_return", t2["id"], "", token=TA, text="почему")
b2 = ok("cash_transfer_return", t2["id"], "получатель вернул, пересчитали вместе", token=TA)
sh = ok("cash_shift", token=TA)["shift"]
check("returned: back in the drawer, once", b2["status"] == "returned" and sh["expected_cash"] == 25000 and sh["transfers_back"] == 20000, sh["expected_cash"])
refused("the recipient cannot confirm a returned transfer", "cash_transfer_confirm", t2["id"], token=TM, text="возвращена в кассу")
ok("cash_transfer_confirm", t3["id"], "", token=TM)
c_pend = ok("cash_transfer_make", {"amount": 1000, "to_kind": "admin", "to_login": "adm2", "dest": "other_cash"}, token=TA)
ok("cash_transfer_return", c_pend["id"], "ошибка в сумме, деньги не передавались", token=TA)
check("a pending transfer is cancelled by its maker", ok("cash_transfer_info", c_pend["id"], token=TA)["status"] == "returned"
      and ok("cash_shift", token=TA)["shift"]["expected_cash"] == 25000)

# ------------------------------------------------------------------ a collector: the director confirms with the receipt attached
t4 = ok("cash_transfer_make", {"amount": 5000, "to_kind": "collector", "to_name": "Белов К. Н.", "to_note": "сумка № 4417", "dest": "bank"}, token=TA)
check("the collector is named on the act", t4["to_name"] == "Белов К. Н." and t4["to_pos"] == "Инкассатор" and t4["external"])
refused("the maker cannot confirm a collection", "cash_transfer_confirm", t4["id"], token=TA, text="директор")
refused("the director needs the receipt", "cash_transfer_confirm", t4["id"], token=TD, text="Приложите квитанцию")
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
refused("a stranger cannot attach", "cash_transfer_file_add", t4["id"], "k.png", PNG, "Квитанция", token=TA2, text="другого сотрудника")
fa = ok("cash_transfer_file_add", t4["id"], "kvit.png", PNG, "Квитанция инкассатора", token=TA)
fid = fa["files"][0]["file_id"]
check("attached, under the cash owner (never a patient's card)", len(fa["files"]) == 1
      and d.one("SELECT patient_id FROM patient_files WHERE id=?", (fid,))["patient_id"] == "_cash")
check("the file opens for the parties", ok("cash_transfer_file_open", t4["id"], fid, token=TD)["url"].startswith("data:image/"))
refused("…not for a stranger", "cash_transfer_file_open", t4["id"], fid, token=TA2)
check("the same file twice is one file", len(ok("cash_transfer_file_add", t4["id"], "kvit.png", PNG, "x", token=TA)["files"]) == 1)
c4 = ok("cash_transfer_confirm", t4["id"], "", token=TD)
check("confirmed by the director", c4["status"] == "confirmed" and c4["confirmed_by"] == "Петров Сергей Иванович")
c4 = ok("cash_transfer_file_add", t4["id"], "act.pdf", "data:application/pdf;base64,JVBERi0xLjQKJSVFT0YK", "Подписанный акт", token=TD)
check("a signed act is attached to a finished transfer too", len(c4["files"]) == 2 and c4["status"] == "confirmed")
try:
    with d.tx() as c:
        c.execute("DELETE FROM cash_transfer_files WHERE transfer_id=?", (t4["id"],))
    FAIL.append("an attached document was removed")
except Exception as e:  # noqa: BLE001
    check("an attached document is never removed", "нельзя убрать" in str(e), e)

# ------------------------------------------------------------------ the report per recipient, the journal
rep = ok("cash_transfer_report", T, T, token=TD)
by = {r["name"]: r for r in rep["rows"]}
check("per recipient", set(by) == {"Петров Сергей Иванович", "Смирнов Олег Викторович", "Белов К. Н.", "Кузнецова Мария"}, set(by))
check("the director's money", by["Петров Сергей Иванович"]["confirmed"] == 150000 and by["Петров Сергей Иванович"]["n"] == 1)
check("the manager's money: confirmed, returned", by["Смирнов Олег Викторович"]["confirmed"] == 10000
      and by["Смирнов Олег Викторович"]["returned"] == 20000 and by["Смирнов Олег Викторович"]["n"] == 2, by["Смирнов Олег Викторович"])
check("the totals", rep["totals"]["total"] == 186000 and rep["totals"]["confirmed"] == 165000 and rep["totals"]["returned"] == 21000
      and rep["totals"]["pending"] == 0 and rep["all"], rep["totals"])
mine = ok("cash_transfer_report", T, T, token=TM)
check("the manager's report holds only their own", [r["name"] for r in mine["rows"]] == ["Смирнов Олег Викторович"] and not mine["all"])
check("any period", ok("cash_transfer_report", "2020-01-01", "2020-12-31", token=TD)["rows"] == [])
refused("a period in order", "cash_transfer_report", T, "2020-01-01", token=TD, text="позже")
jr = ok("cash_transfer_journal", T, T, token=TD)
acts = [x["action"] for x in jr]
for a_ in ("Оформлена передача", "Акт напечатан", "Акт напечатан повторно", "Получение подтверждено", "Получатель не подтвердил",
           "Деньги возвращены в кассу", "Приложен документ"):
    check(f"the journal: {a_}", a_ in acts, acts)
check("the journal is newest first", jr[0]["at"] >= jr[-1]["at"])
check("the manager's journal holds only their transfers", {x["number"] for x in ok("cash_transfer_journal", T, T, token=TM)} == {t2["number"], t3["number"]})
aud = {r["action"] for r in d.q("SELECT action FROM audit")}
check("the journal of actions: every step", {"Передача денег из кассы", "Получение денег подтверждено", "Получатель не подтвердил передачу денег",
                                              "Переданные деньги возвращены в кассу", "Акт приёма-передачи денег напечатан", "Документ к передаче денег"} <= aud)

# ------------------------------------------------------------------ not an expense: the cash flow; the old «Изъять» routes here
cf = finreport.cashflow(d, T, T, fin=a._fin)
check("the cash flow: moves of the cash account, not expenses", cf["moves"].get("Изъято: Передача денег: Сейф директора") == 150000
      and cf["moves"].get("Внесено: Возврат передачи денег") == 21000 and "Передача денег" not in json.dumps(cf["out_by_category"], ensure_ascii=False), cf["moves"])
refused("«Инкассация» is a transfer now", "cash_move", {"kind": "out", "amount": 10, "reason": "Инкассация"}, token=TA, text="Передача денег")
check("the reasons of «Изъять»", finance.MOVE_OUT == ["Расход из кассы", "Размен"])

# ------------------------------------------------------------------ the day report; the shift closes right
t5 = ok("cash_transfer_make", {"amount": 3000, "to_kind": "other", "to_login": "mgr", "dest": "accountable", "comment": "на воду"}, token=TA)
rep = a._daily.report(T, {})
txt = a._daily.text(rep)
check("the day report lists the transfers", f"№ {t1['number']} — 150 000 ₽: Иванова Анна Петровна → Петров Сергей Иванович" in txt
      and "Передачи денег из кассы за день: 6 на 189 000 ₽ (не расход" in txt, txt[-900:])
check("…and what waits for a confirmation", "ВНИМАНИЕ: не подтверждена получателем 1 передача на 3 000 ₽" in txt and t5["number"] in txt)
x = a._daily.xlsx(rep)
check("plural forms", cash_transfer._plural(2, "a", "b", "c") == "b" and cash_transfer._plural(11, "a", "b", "c") == "c"
      and cash_transfer._plural(21, "a", "b", "c") == "a")
check("…and in its Excel", isinstance(x, (bytes, bytearray)) and len(x) > 1000)
sh = ok("cash_shift", token=TA)["shift"]
cl = ok("cash_shift_close", {"id": sh["id"], "counted_cash": sh["expected_cash"]}, token=TA)
check("the shift closes without a difference: 185 000 − 189 000 + 21 000", cl["diff_cash"] == 0 and cl["expected_cash"] == 17000, cl["expected_cash"])
check("the closed shift's report holds the transfers", cl["transfers_out"] == 189000 and cl["transfers_back"] == 21000)
refused("a return needs an open shift", "cash_transfer_return", t5["id"], "вернули", token=TA, text="Откройте кассовую смену")

# ------------------------------------------------------------------ the director hears in Telegram of what is not confirmed
TOKEN = "123456:ABCdef"
SENT = []


class FakeResp:
    def __init__(self, j): self.status_code, self._j = 200, j
    def json(self): return self._j


def fake_post(url, data=None, files=None, timeout=None):
    SENT.append((url.rsplit("/", 1)[-1], dict(data or {})))
    return FakeResp({"ok": True, "result": {"chat": {"id": (data or {}).get("chat_id"), "first_name": "Директор"}}})


requests.post = fake_post
config.save_settings({"demo": False})  # 3.24: a computer in the demo sends no report or note; these stand for a clinic's real ones
daily.save_settings({"tg_token": TOKEN, "tg_on": True, "tg_bot": "clinic_bot", "tg_chats": [{"id": 501, "name": "Директор"}]})
check("the bot is ready", daily.tg_ready())
ct = a._ct
ct._last_tick = 0
ct.tick()
time.sleep(0.5)
check("a fresh transfer: no reminder yet", not any(m == "sendMessage" for m, _ in SENT), SENT)
with d.tx() as c:  # three hours later
    c.execute("UPDATE cash_transfers SET created_at=? WHERE id=?", ((datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"), t5["id"]))
ct._last_tick = 0
ct.tick()
for _ in range(50):
    if d.one("SELECT remind_at FROM cash_transfers WHERE id=?", (t5["id"],))["remind_at"]:
        break
    time.sleep(0.1)
msgs = [x["text"] for m, x in SENT if m == "sendMessage"]
check("the reminder goes to the recipients of the reports", len(msgs) == 1 and "не подтверждена уже 3 ч" in msgs[0] and t5["number"] in msgs[0]
      and "3 000 ₽" in msgs[0] and "Смирнов Олег Викторович" in msgs[0], msgs)
check("…once: marked on the transfer and in its log", d.one("SELECT remind_at FROM cash_transfers WHERE id=?", (t5["id"],))["remind_at"]
      and "Директору отправлено напоминание в Telegram" in [x["action"] for x in ok("cash_transfer_info", t5["id"], token=TD)["log"]])
ok("cash_transfer_reject", t5["id"], "не получал", token=TM)
ct._last_tick = 0
ct.tick()
for _ in range(50):
    if d.one("SELECT reject_note_at FROM cash_transfers WHERE id=?", (t5["id"],))["reject_note_at"]:
        break
    time.sleep(0.1)
msgs = [x["text"] for m, x in SENT if m == "sendMessage"]
check("a refusal is told at once", len(msgs) == 2 and "получатель не подтвердил" in msgs[1] and "не получал" in msgs[1], msgs)
ct._last_tick = 0
ct.tick()
time.sleep(0.5)
check("nothing is told twice", len([1 for m, _ in SENT if m == "sendMessage"]) == 2)
daily.save_settings({"tg_on": False})
config.save_settings({"demo": True})

# ------------------------------------------------------------------ replication: one rule on every computer
check("replicated, in order, caught up on the computers of 3.21", [t.name for t in replica.TABLES if t.name.startswith("cash_transfer")]
      == ["cash_transfers", "cash_transfer_log", "cash_transfer_files"] and tuple(map(int, replica.CATCHUP.split("."))) >= (3, 22)
      and replica.ORDER["cash_transfers"] > replica.ORDER["cash_shifts"])
check("in the demo sandbox (what the demo made goes)", {"cash_transfers", "cash_transfer_log", "cash_transfer_files"} <= set(demo_sandbox.SANDBOX))
# a return on one computer and a confirmation on another meet: the confirmation wins, the drawer gets nothing back
ok("cash_shift_open", {"open_cash": 17000}, token=TA)
t6 = ok("cash_transfer_make", {"amount": 4000, "to_kind": "director", "to_login": "dir", "dest": "director_safe"}, token=TA)
ok("cash_transfer_return", t6["id"], "передумали", token=TA)
check("returned here", ok("cash_shift", token=TA)["shift"]["expected_cash"] == 17000)
with d.tx() as c:  # the director's computer confirmed it without the network: its row arrives
    replica.set_applying(c, True)
    c.execute("UPDATE cash_transfers SET confirmed_at=?, confirmed_by='Петров Сергей Иванович', confirmed_login='dir' WHERE id=?", (cash_transfer._now(), t6["id"]))
    replica.set_applying(c, False)
i6 = ok("cash_transfer_info", t6["id"], token=TD)
check("a confirmation wins", i6["status"] == "confirmed" and "получатель подтвердил получение" in i6["conflict"], i6.get("conflict"))
check("the drawer does not count the money twice", ok("cash_shift", token=TA)["shift"]["expected_cash"] == 13000)
check("the list marks the conflict", next(x for x in ok("cash_transfers", {}, token=TD)["items"] if x["id"] == t6["id"])["conflict"] is True)

# the series of numbers: another computer of the clinic with the same first digits → a longer series
node = config.node_id().upper()
config.save_settings({"ct_series": ""})
replica.install(d)  # this computer joins a clinic network: it knows the other computers by their rows
with d.tx() as c:
    c.execute("INSERT INTO sync_rows(tbl, k, ver, origin) VALUES('x', 'y', '1', ?)", (node[:4].lower() + "ffffffff",))
s2 = ct._series()
check("a longer series when another computer starts with the same digits", s2 == node[:6] and len(s2) == 6, (s2, node))
t7 = ok("cash_transfer_make", {"amount": 100, "to_kind": "director", "to_login": "dir", "dest": "director_safe"}, token=TA)
check("…and its numbers start again, never the same as before", t7["number"] == f"{node[:6]}-000001"
      and d.one("SELECT COUNT(*) AS n FROM cash_transfers WHERE number=?", (t7["number"],))["n"] == 1)
with d.tx() as c:
    c.execute("DELETE FROM sync_rows WHERE tbl='x'")

# ------------------------------------------------------------------ leaving the demo removes what was made in it
dd = dbm.DB(Path(tempfile.mkdtemp()) / "demo.db"); demo.ensure_demo(dd, force=True)
ad = Api(dd, W())
replica.install(dd)
demo_sandbox.begin(dd)
with dd.tx() as c:
    c.execute("INSERT INTO cash_transfers(id, number, created_at, amount, to_kind, dest) VALUES('CT-demo', 'X-000001', ?, 100, 'director', 'bank')",
              (cash_transfer._now(),))
    c.execute("INSERT INTO cash_transfer_log(id, transfer_id, at, action) VALUES('CL-demo', 'CT-demo', ?, 'Оформлена передача')", (cash_transfer._now(),))
    c.execute("UPDATE cash_transfers SET confirmed_at=? WHERE id='CT-demo'", (cash_transfer._now(),))
demo_sandbox.end(dd)
check("a demo transfer (even a finished one) goes with the demo", not dd.one("SELECT 1 AS x FROM cash_transfers")
      and not dd.one("SELECT 1 AS x FROM cash_transfer_log"))
check("the guard is on again after the demo", not dd.one("SELECT 1 AS x FROM db_flags WHERE k='ct_unguard'"))

# ------------------------------------------------------------------ the program without logins cannot hand money over
d3 = dbm.DB(Path(tempfile.mkdtemp()) / "solo.db"); demo.ensure_demo(d3, force=True)
a3 = Api(d3, W())
a3.cash_shift_open({"open_cash": 1000})
check("no logins: the form says so", a3.cash_transfer_form()["users"] is False)
try:
    a3.cash_transfer_make({"amount": 10, "to_kind": "director", "to_login": "dir", "dest": "bank"})
    FAIL.append("a transfer without logins")
except ValueError as e:
    check("no logins: refused", "учётной записью сотрудника" in str(e), e)

# ------------------------------------------------------------------ the window (static)
UI = ROOT / "app" / "ui"
js = (UI / "cash-transfer.js").read_text(encoding="utf-8")
html = (UI / "index.html").read_text(encoding="utf-8")
fin = (UI / "finance.js").read_text(encoding="utf-8")
check("the page loads the script and its styles", re.search(r'<script src="cash-transfer\.js\?v=[\d.]+"></script>', html)
      and re.search(r'href="styles-cashtransfer\.css\?v=[\d.]+"', html))
check("«Касса» for a recipient too, with a badge", 'data-perm-any="cash_report,expenses_day,cash_transfer,cash_receive,cash_control"' in html
      and 'id="cashBadge"' in html)
desk = (UI / "cash-desk.js").read_text(encoding="utf-8")  # 3.23: the actions of «Касса» are tiles
check("«Передача денег» among the tiles of «Касса», by its right", '"give", CD_IC.give, "Передача денег"' in desk and "ctForm()" in desk
      and 'can("cash_transfer")' in desk)
check("the act of the spec", "Акт приёма-передачи денежных средств" in js and "Денежные средства пересчитаны и получены в полном объёме" in js
      and "Внутренний документ финансового контроля" in js and "ctWords(t.amount)" in js)
check("two copies at once, with a line to cut", "${ctActHtml(t, 1)}<div class=\"ct-cut\">линия отреза</div>${ctActHtml(t, 2)}" in js
      and "ctPrintAct(t);" in js and "api.cash_transfer_printed(t.id, 2)" in js)
check("the form of the spec", all(w in js for w in ("Доступно наличных в кассе", "Сумма передачи, ₽", "Кому переданы деньги",
                                                     "Куда передаются деньги", "Комментарий (основание передачи)",
                                                     "Оформить передачу и распечатать акт")))
check("the notice of the spec", "Передача наличных" in js and "Оформлена передача вам денежных средств" in js and "операция №" in js)
check("the steps of the spec", "Денежные средства в процессе передачи" in js and "Пересчитал и подтвердил получение" in js
      and "Передача завершена" in js)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f_ in FAIL:
    print("  FAIL", f_)
sys.exit(1 if FAIL else 0)
