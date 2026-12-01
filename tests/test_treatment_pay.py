"""3.23: «Касса» → «Оплата лечения» — a clinic's request: the doctor is busy, says the sum and enters the services later; the
administrator takes the money at once, it is tied to the patient's card (the day of the treatment, the doctor, a short comment) and
waits for the check, where it is linked to the invoice the doctor made.

Checked through the server, with real logins: the rights; the payment is money of the day and of the cash shift, not the advance;
one press — one payment; what is refused; the window's context (visits, open invoices, the balance); the invoice shows the payment
and the one of the same visit comes first; linking moves the whole payment onto the invoice (an overpayment stays a pocket);
unlinking, and when it is refused; «в аванс»; deleting; the receipt is a full payment for a service, not an advance; the day report
and its workbook; replication (the new columns, CATCHUP). The tiles of «Касса» and the method tiles are checked statically."""
import json
import os
import re
import socket
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import demo  # noqa: E402
import finance  # noqa: E402
import replica  # noqa: E402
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
NEW = ("pay_context", "treatment_pay", "treatment_link", "treatment_unlink", "treatment_to_advance", "treatment_pending")
for m in NEW:
    check(f"{m}: a right is set and the method exists", m in auth.METHOD_PERMS and callable(getattr(a, m, None)))
check("taking and checking the money is «Оплаты»", all(auth.METHOD_PERMS[m] == "payments" for m in NEW[:5]))
check("the money changes go to the journal of actions", {"treatment_pay", "treatment_link", "treatment_unlink", "treatment_to_advance"}
      <= set(auth.AUDITED))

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
TOK = {}
for login, name, r in (("adm", "Иванова Анна Петровна", "admin"), ("doc", "Орлов Дмитрий", "doctor")):
    call("auth", "register", {"name": name, "login": login, "password": "secret1"})
    u = next(x for x in call("auth", "staff_list", token=TD)[1]["staff"] if x["login"] == login)
    call("auth", "staff_save", {"id": u["id"], "role": r, "status": "active"}, token=TD)
    TOK[login] = call("auth", "login", login, "secret1")[1]["token"]
TA, TDOC = TOK["adm"], TOK["doc"]

# a patient with no money yet, a doctor, a visit of today
pat = d.one("""SELECT p.id, p.name FROM patients p WHERE NOT EXISTS (SELECT 1 FROM payments x WHERE x.patient_id=p.id)
               AND NOT EXISTS (SELECT 1 FROM invoices i WHERE i.patient_id=p.id) LIMIT 1""")
PID = pat["id"]
doc = d.one("SELECT id, name FROM doctors ORDER BY name LIMIT 1")
DOC = doc["id"]
with d.tx() as c:
    c.execute("""INSERT INTO local_visits(id, patient_id, doctor_id, start, "end", status, title, action, updated_at)
                 VALUES('lv-tp-1', ?, ?, ?, ?, 'Пришёл', 'Лечение', 'create', ?)""",
              (PID, DOC, T + " 09:30:00", T + " 10:30:00", T + " 09:00:00"))

refused("a doctor cannot take money", "treatment_pay", {"patient_id": PID, "amount": 100}, token=TDOC)
refused("a doctor cannot open the window", "pay_context", PID, token=TDOC)

# ------------------------------------------------------------------ the window's context
ctx = ok("pay_context", PID, token=TA)
check("the context: the patient, today's visit with its doctor", ctx["patient"]["id"] == PID
      and any(v["id"] == "lv-tp-1" and v["doctor_id"] == DOC for v in ctx["visits"]), ctx["visits"])
check("the context: no invoices, no advance, nothing waiting", ctx["invoices"] == [] and ctx["deposit"] == 0 and ctx["pending"] == [])
check("the context: the doctors to choose", any(x["id"] == DOC for x in ctx["doctors"]))

# ------------------------------------------------------------------ taking the money
ok("cash_shift_open", {"open_cash": 5000}, token=TA)
sh0 = ok("cash_shift", token=TA)["shift"]
r = ok("treatment_pay", {"patient_id": PID, "amount": "15 000", "method": "Наличные", "doctor_id": DOC, "visit_id": "lv-tp-1",
                         "treated_on": T, "comment": "  лечение   кариеса 36, врач внесёт   ", "request_id": "rq-tp-1"}, token=TA)
P1 = r.get("id")
check("taken", r.get("ok") and r.get("amount") == 15000, r)
again = ok("treatment_pay", {"patient_id": PID, "amount": 15000, "method": "Наличные", "request_id": "rq-tp-1"}, token=TA)
check("one press — one payment (the request id)", again.get("id") == P1
      and d.one("SELECT COUNT(*) AS n FROM payments WHERE patient_id=?", (PID,))["n"] == 1)
row = d.one("SELECT * FROM payments WHERE id=?", (P1,))
check("the row: no invoice, kind «treatment», the doctor, the visit, the day, the comment tidied",
      row["invoice_id"] is None and row["kind"] == "treatment" and row["doctor_id"] == DOC and row["visit_id"] == "lv-tp-1"
      and row["treated_on"] == T and row["comment"] == "лечение кариеса 36, врач внесёт", dict(row))

refused("a sum of nothing", "treatment_pay", {"patient_id": PID, "amount": 0}, token=TA, text="больше нуля")
refused("not money: a certificate", "treatment_pay", {"patient_id": PID, "amount": 100, "method": "Сертификат"}, token=TA, text="деньгами")
refused("not from the advance", "treatment_pay", {"patient_id": PID, "amount": 100, "method": "Из аванса"}, token=TA, text="деньгами")
refused("a day in the future", "treatment_pay", {"patient_id": PID, "amount": 100, "treated_on": (date.today() + timedelta(days=1)).isoformat()},
        token=TA, text="позже сегодняшней")
refused("a doctor who is not there", "treatment_pay", {"patient_id": PID, "amount": 100, "doctor_id": "nobody"}, token=TA, text="Врач не найден")
refused("a patient who is not there", "treatment_pay", {"patient_id": "nobody", "amount": 100}, token=TA, text="Пациент не найден")
check("nothing of the refused ones was written", d.one("SELECT COUNT(*) AS n FROM payments WHERE patient_id=?", (PID,))["n"] == 1)

# ------------------------------------------------------------------ the money: the day, the shift — not the advance
m = ok("money_patient", PID, token=TA)
check("not the advance: the advance stays 0, the payment waits", m["deposit"] == 0 and [x["id"] for x in m["pending"]] == [P1], m)
check("the patient's balance counts it (paid, nothing billed)", a._local.balance(PID) == 15000)
sh1 = ok("cash_shift", token=TA)["shift"]
check("the drawer by the count of the shift grows", round(sh1["expected_cash"] - sh0["expected_cash"], 2) == 15000,
      (sh0["expected_cash"], sh1["expected_cash"]))
check("counted among the shift's payments", sh1["payments"] == sh0["payments"] + 1)
cd = ok("cash_day", T, token=TA)
check("money of the day by its method", cd["by_method"].get("Наличные", 0) >= 15000 and any(p["id"] == P1 for p in cd["payments"]))
check("the day knows how many wait for the check", cd["unbilled"]["day_n"] == 1 and cd["unbilled"]["day_wait_sum"] == 15000
      and cd["unbilled"]["n"] >= 1, cd["unbilled"])
rep = a._daily.report(T, cd)
txt = a._daily.text(rep)
check("the day report says it", "Оплаты лечения без услуг: 1 на 15 000 ₽, ждут сверки 1 на 15 000 ₽" in txt
      and "Всего ждут сверки (врач ещё не внёс услуги)" in txt, txt[:600])
x = a._daily.xlsx(rep)
check("the day's workbook says it", b"\xd0" in x and len(x) > 1000)
import zipfile, io  # noqa: E401,E402
with zipfile.ZipFile(io.BytesIO(x)) as z:
    shared = z.read("xl/sharedStrings.xml").decode("utf-8") if "xl/sharedStrings.xml" in z.namelist() else \
        "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("xl/worksheets/"))
check("«Сводка» has the line", "Ждут сверки (врач ещё не внёс услуги)" in shared and "Оплаты лечения без услуг за день" in shared)

# the receipt: a full payment for a service, not an advance
try:
    body = a._fiscal.build_for_payment(P1)
    it = body["items"][0]
    check("the receipt is a service paid in full", it["paymentMethod"] == "fullPayment" and it["paymentObject"] == "service"
          and "лечение от" in it["name"] and it["amount"] == 15000, it)
except Exception as e:  # noqa: BLE001
    FAIL.append(f"receipt: {e}")

# ------------------------------------------------------------------ the doctor enters the services — the check
iid = ok("save_invoice", {"patient_id": PID, "visit_id": "lv-tp-1", "doctor_id": DOC, "kind": "invoice", "discount": 0, "comment": "",
                          "items": [{"title": "Лечение кариеса", "price": 14000, "qty": 1, "discount": 0}]}, token=TA)
other = ok("save_invoice", {"patient_id": PID, "doctor_id": DOC, "kind": "invoice", "discount": 0, "comment": "",
                            "items": [{"title": "Консультация", "price": 1000, "qty": 1, "discount": 0}]}, token=TA)
inv = ok("invoice", iid, token=TA)
check("the invoice offers the waiting payment, the one of its visit first", [x["id"] for x in inv["pending"]] == [P1]
      and inv["pending"][0]["match"] == iid and inv["pending"][0]["invoices"][0]["id"] == iid, inv.get("pending"))
check("the advance is not offered for it («Оплатить из аванса» stays away)", inv["deposit"] == 0)

PID2 = d.one("SELECT id FROM patients WHERE id<>? LIMIT 1", (PID,))["id"]
foreign = ok("save_invoice", {"patient_id": PID2, "doctor_id": DOC, "kind": "invoice", "discount": 0, "comment": "",
                              "items": [{"title": "Консультация", "price": 900, "qty": 1, "discount": 0}]}, token=TA)
refused("not another patient's invoice", "treatment_link", P1, foreign, token=TA, text="другого пациента")
refused("a doctor cannot link", "treatment_link", P1, iid, token=TDOC)
ln = ok("treatment_link", P1, iid, token=TA)
check("linked: the invoice is paid, 1 000 ₽ over", ln["over"] == 1000 and ln["left"] == 0, ln)
inv = ok("invoice", iid, token=TA)
check("the invoice: paid, the payment on it", inv["status"] == "Оплачен" and any(p["id"] == P1 for p in inv["payments"])
      and inv["overpaid"] == 1000, (inv["status"], inv["overpaid"]))
check("nothing waits now", ok("treatment_pending", PID, token=TA) == [])
m = ok("money_patient", PID, token=TA)
check("the overpayment is the patient's money (a pocket)", m["deposit"] == 1000
      and any(p["invoice_id"] == iid and p["amount"] == 1000 for p in m["pockets"]), m["pockets"])
check("the day's money did not change", ok("cash_day", T, token=TA)["by_method"].get("Наличные") == cd["by_method"].get("Наличные"))
check("the shift did not change", ok("cash_shift", token=TA)["shift"]["expected_cash"] == sh1["expected_cash"])
refused("linked twice", "treatment_link", P1, other, token=TA, text="уже привязана")

# unlink, and when it is refused
ul = ok("treatment_unlink", P1, token=TA)
check("unlinked: waits again, the invoice unpaid", ul["invoice_id"] == iid and [x["id"] for x in ok("treatment_pending", PID, token=TA)] == [P1]
      and ok("invoice", iid, token=TA)["status"] != "Оплачен")
refused("unlinking a payment that waits", "treatment_unlink", P1, token=TA, text="ещё не привязана")
ok("treatment_link", P1, iid, token=TA)
du = ok("deposit_use", other, 1000, token=TA)
check("the overpayment paid the other invoice", du.get("amount") == 1000 and ok("invoice", other, token=TA)["status"] == "Оплачен")
refused("unlinking after the overpayment was spent", "treatment_unlink", P1, token=TA, text="уже потратили")

# ------------------------------------------------------------------ «в аванс», deleting
P2 = ok("treatment_pay", {"patient_id": PID, "amount": 3000, "method": "Карта", "doctor_id": DOC, "request_id": "rq-tp-2"}, token=TA)["id"]
P3 = ok("treatment_pay", {"patient_id": PID, "amount": 2000, "method": "СБП", "request_id": "rq-tp-3"}, token=TA)["id"]
dep0 = ok("money_patient", PID, token=TA)["deposit"]
ok("treatment_to_advance", P2, token=TA)
row2 = d.one("SELECT * FROM payments WHERE id=?", (P2,))
check("«в аванс»: the payment is the advance now", row2["kind"] == "" and row2["invoice_id"] is None and "была оплата лечения" in row2["comment"]
      and ok("money_patient", PID, token=TA)["deposit"] == dep0 + 3000)
refused("«в аванс» twice", "treatment_to_advance", P2, token=TA, text="не найдена")
refused("«в аванс» of a linked one", "treatment_to_advance", P1, token=TA, text="уже привязана")
check("deleting a waiting one (today, the shift is open)", ok("delete_payment", P3, token=TA) is True
      and not d.one("SELECT 1 AS x FROM payments WHERE id=?", (P3,)))
check("the summary after all of it", a._fin.treatment_summary(T)["day_n"] == 1 and a._fin.treatment_summary()["n"] == 0,
      a._fin.treatment_summary(T))

# a computer that has only plain advances is not affected: pockets() leaves out only the waiting payments
P4 = ok("treatment_pay", {"patient_id": PID, "amount": 500, "request_id": "rq-tp-4"}, token=TA)["id"]
check("a refund never takes the waiting money", ok("money_patient", PID, token=TA)["deposit"] == dep0 + 3000)
code, rr = call("api", "refund", {"patient_id": PID, "amount": dep0 + 3500, "method": "Наличные", "reason": "проверка"}, token=TA)
check("refund: not more than the advance", code >= 400 and "не больше" in (rr.get("error") or ""), (code, rr))

# ------------------------------------------------------------------ replication
cols = {r[1] for r in d.conn.execute("PRAGMA table_info(payments)")}
check("the new columns", {"doctor_id", "visit_id", "treated_on"} <= cols)
check("the computers of 3.22 catch up the new columns", tuple(map(int, replica.CATCHUP.split("."))) >= (3, 23)
      and {"doctor_id", "visit_id", "treated_on"} <= set(replica.CATCHUP_COLS.get("payments", [])))
check("payments are replicated", "payments" in replica.BY_NAME)
check("the constant", finance.TREAT == "treatment")

# ------------------------------------------------------------------ the UI, statically
ui = ROOT / "app" / "ui"
js = (ui / "cash-desk.js").read_text(encoding="utf-8")
html = (ui / "index.html").read_text(encoding="utf-8")
css = (ui / "styles-cashdesk.css").read_text(encoding="utf-8")
check("loaded by the page, with the cache tag", re.search(r'cash-desk\.js\?v=[\d.]+', html) and re.search(r'styles-cashdesk\.css\?v=[\d.]+', html))
for title, sub in (("Оплата лечения", "Принять оплату от пациента"), ("Внесение аванса", "Принять предоплату"),
                   ("Возврат средств", "Вернуть аванс пациенту"), ("Дневные расходы", "Записать расход за день"),
                   ("Передача денег", "Директору, инкассатору — по акту"), ("Внести в кассу", "Размен, пополнение кассы"),
                   ("Изъять из кассы", "Расход из кассы, размен"), ("Закрытие смены", "Пересчёт и остаток кассы"),
                   ("Открытие смены", "Наличные на начало дня")):
    check(f"the tile «{title}»", title in js and sub in js)
for perm in ('can("payments")', 'can("cash_transfer")', 'canAny("expenses_day", "accounting")'):
    check(f"tiles keep the right {perm}", perm in js)
check("tiles keep their actions", all(w in js for w in ("ctForm()", 'cashMove("in"', 'cashMove("out"', "closeShift(", "cash_shift_open", "openRefund(")))
check("the window of the payment", all(w in js for w in ("Назначение платежа", "Стоимость врачом ещё не внесена", "Способ оплаты",
                                                       "Принято от пациента", "api.treatment_pay", "api.pay_context", "Баланс пациента",
                                                       "История оплат пациента", "ждёт сверки")))
check("method tiles with icons", "CD_METHOD_IC" in js and "cdMethodTiles" in js and all(m in js for m in ("Наличные", "Карта", "СБП", "Перевод")))
check("the check in «Касса»", "Ждут сверки" in js and "api.treatment_pending" in js and "api.treatment_to_advance" in js)
check("tokens only, no colors of the mock-up", not re.search(r"#[0-9a-fA-F]{3,6}\b", css), re.findall(r"#[0-9a-fA-F]{3,6}\b", css)[:5])
fin = (ui / "finance.js").read_text(encoding="utf-8")
check("the invoice offers the link", "api.treatment_link" in fin and "api.treatment_unlink" in fin)
check("the shift card has no action buttons left (they are tiles)", 'id="shGive"' not in fin and 'id="shClose"' not in fin and 'id="shHist"' in fin)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f_ in FAIL:
    print("  FAIL", f_)
sys.exit(1 if FAIL else 0)
