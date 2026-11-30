"""3.20.3: the exchange with Dentist Plus moves to another computer of the clinic by itself when the main one is gone.

Three real computers in miniature (separate processes, tests/p2p_node.py) and a fake Dentist Plus that counts every
login and every new patient. Minutes are made half a second long (dp_main.MIN_S) and the clinic's threshold is
15 «minutes». Checked:
  * a patient made on C reaches A and B; A, cut off from the others, still sends it to Dentist Plus and is switched off;
  * nobody takes the role before the threshold; then exactly one of the two followers takes it (the first by node id),
    says so in the journal and in the status, and only it logs in;
  * the new main computer does not send the patient that A may have sent (its marks have not come), but sends a
    patient made after the handover;
  * A comes back: before it has the clinic's rows it does not log in, then it is a follower and never takes the role
    back; its rows come, the hold ends and the patient is not sent twice;
  * a main computer that a follower sees only through the cloud is a network problem: the follower says so and never
    takes the role;
  * with the cloud gone too the follower takes it (a split network): the old main computer, logged out by Dentist Plus
    right after its own login, stops logging in and says why instead of fighting;
  * the network is whole again: the later choice wins everywhere, the old main computer is a follower and stays one.
No real Dentist Plus is called."""
import json
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
import p2p_harness as H  # noqa: E402

T = date.today()
DP = {"auth": 0, "token": "", "patients": [], "steal": False, "pid": 900, "deny": False}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b)

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        p = urlparse(self.path).path.replace("/partner/", "")
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if p == "auth":
            if b != {"login": "u", "pass": "p"}:
                return self.send(401, {"error": "Авторизация не успешна"})
            DP["auth"] += 1
            DP["token"] = f"T{DP['auth']}"  # like Dentist Plus: the new token makes the previous one invalid
            exp = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            return self.send(200, {"token": DP["token"], "expires_at": exp})
        if self.headers.get("Authorization") != f"Bearer {DP['token']}":
            return self.send(401, {"error": "Авторизация не успешна"})
        if p == "patients":
            DP["pid"] += 1
            DP["patients"].append(b.get("lname"))
            return self.send(200, {"id": DP["pid"], **b})
        self.send(404, {"error": "Запись не найдена"})

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        p = u.path.replace("/partner/", "")
        if DP["steal"] and p == "branches":  # another computer logs in with the same login right now
            DP["steal"] = False
            DP["token"] = "OTHER"
        if self.headers.get("Authorization") != f"Bearer {DP['token']}" or (DP["deny"] and p == "payments"):
            return self.send(401, {"error": "Авторизация не успешна"})  # deny: a 401 about one list only, the token lives
        page = {"meta": {"current_page": 1, "last_page": 1, "per_page": int(q.get("per_page", 20)), "total": 1}}
        if p == "branches":
            return self.send(200, {**page, "data": [{"id": 1, "title": "Филиал №1"}]})
        if p == "doctors":
            return self.send(200, {**page, "data": [{"id": 7, "fname": "Иван", "lname": "Врачев", "branches": [{"id": 1}]}]})
        if p == "record_statuses":
            return self.send(200, [{"id": 2, "title": "Подтверждена"}])
        if p == "schedule":
            return self.send(200, [])
        if p in ("visits", "patients", "payments", "services", "chairs"):
            return self.send(200, {**page, "data": []})
        self.send(404, {"error": "Запись не найдена"})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/partner"
check, wait, FAIL, OK = H.check, H.wait, H.FAIL, H.OK

MIN_S = 0.5
THR = 15 * MIN_S        # the clinic's threshold: 15 «minutes»
GRACE = 10 * MIN_S
SETUP = f"""
config.save_settings({{'login': 'u', 'pass_enc': config.protect('p'), 'base_url': {BASE!r}, 'demo': False,
                       'days_back': 7, 'days_forward': 7, 'chunk_days': 31, 'transfer_mode': 'auto'}})
import sync, dp_main, cloud, time
dp_main.MIN_S = {MIN_S}
w = sync.SyncWorker(db)
r = True
"""
SYNC = "ok = w.sync_once()\nr = {'ok': ok, 'role': dp_main.role(db), 'phase': w.state['phase'], 'err': w.state['last_error']}"
TICK = "r = dp_main.tick(db)"
ROLE = "r = [dp_main.role(db), dp_main.info(db).get('node')]"
PATIENTS = "r = len(db.q(\"SELECT 1 FROM patients WHERE local=1\"))"


def cut(node, *others):
    """This computer stops seeing `others` over the clinic network (a router, a cable, a firewall)."""
    node.run(f"""_ign = set({[o.node for o in others]!r})
if not hasattr(node, '_seen0'):
    node._seen0 = node.seen
def _seen(n, *a, **k):
    if n in _ign:
        return None
    return node._seen0(n, *a, **k)
node.seen = _seen
with node._lock:
    for _n in _ign:
        node.live.pop(_n, None)
r = True""")


def heal(node):
    node.run("node.seen = node._seen0\nnode.wake(full=True)\nr = True")


def journal(node, text):
    return node.run(f"r = [x['action'] for x in db.q('SELECT action FROM audit ORDER BY id') if {text!r} in x['action']]")


A, B, C = H.Node("A"), H.Node("B"), H.Node("C")
try:
    # ------------------------------------------------------------ one clinic network of three computers
    A.run("r = p2p.create_clinic(db=db, fresh=True)")
    for X in (B, C):
        X.run(f"r = node.join([{{'ip': '127.0.0.1', 'port': {A.port}}}])")
        wait(f"A sees {X.name} asking to join", lambda: A.run("r = p2p.pending_pairs()"))
        A.run(f"r = p2p.accept_pair({X.node!r}, {X.run('r = node.joiner.code')!r})")
        wait(f"{X.name} joined", lambda: X.run("r = node.joiner.state == 'done' and p2p.configured()"))
    for X in (A, B, C):
        X.run(SETUP)
    A.run("r = dp_main.set_failover(db, True, 15)")
    ra = A.run(SYNC)
    check("A took the role and synced", ra and ra["ok"] and ra["role"] == "main" and not ra["err"], ra)
    for X in (B, C):
        wait(f"{X.name} is a follower of A", lambda: X.run(ROLE) == ["follower", A.node])
        wait(f"{X.name} has the clinic's threshold", lambda: X.run("r = dp_main.failover(db)['minutes']") == 15)
    for _ in range(3):  # everyone's mark goes round
        for X in (A, B, C):
            X.run(TICK)
        time.sleep(0.4)
    check("the marks of B and C say they have a login", all(
        B.run(f"r = dp_main.marks(db).get({X.node!r}, {{}}).get('login')") for X in (B, C)))

    # ------------------------------------------------------------ a patient made on C; A sends it, cut off from the rest
    pid = C.run("r = api.create_patient({'lname': 'Раннев', 'fname': 'Пётр', 'phone': '+79990002222'})['id']")
    for X in (A, B):
        wait(f"the patient made on C reached {X.name}", lambda: X.one("SELECT id FROM patients WHERE id=?", (pid,)))
    cut(A, B, C)
    cut(B, A)
    cut(C, A)
    for X in (B, C):
        X.run(TICK)  # everything A sent before the cut is noted
    heard = {X.name: X.run(f"r = dp_main._last_heard(db, {A.node!r}, dp_main._local(db, 'dp_heard'))") for X in (B, C)}
    t_cut = time.time()
    ra = A.run(SYNC)
    check("A, cut off, sends the patient to Dentist Plus", DP["patients"] == ["Раннев"] and ra["ok"], (DP["patients"], ra))
    rid_a = A.one("SELECT remote_id FROM patients WHERE id=?", (pid,))["remote_id"]
    check("…and keeps its Dentist Plus id (the others do not know it)", rid_a and not B.one(
        "SELECT remote_id FROM patients WHERE id=?", (pid,))["remote_id"], rid_a)
    A.stop()  # A is switched off

    # ------------------------------------------------------------ exactly one follower takes the role, after the threshold
    first, second = sorted([B, C], key=lambda x: x.node)
    n_auth = DP["auth"]
    took = {}
    early = False
    while time.time() - t_cut < THR + GRACE + 4:
        for X in (B, C):
            if X.run(TICK):
                took.setdefault(X.name, time.time())
        if not took and time.time() < min(heard.values()) + THR - 1:
            early = early or any(X.run(ROLE)[0] == "main" for X in (B, C))
        time.sleep(0.25)
    check("nobody takes the role before the threshold", not early)
    check("exactly one computer took the role — the first by node id", list(took) == [first.name], (took, first.name))
    check("…not before the threshold", took.get(first.name, 0) >= heard[first.name] + THR - 0.3, (took, heard))
    wait("both agree who the main computer is", lambda: first.run(ROLE) == second.run(ROLE) == ["main", first.node]
         or second.run(ROLE) == ["follower", first.node] and first.run(ROLE) == ["main", first.node])
    M, F = first, second
    act = journal(M, "Обмен с Dentist Plus перешёл на этот компьютер")
    check("the journal says it: «X» недоступен N минут", act and "недоступен" in act[0] and "минут" in act[0], act)
    st = M.run("r = dp_main.status(db)")
    check("the status says the exchange moved by itself", st.get("auto") and st["auto"]["minutes"] >= 14, st)
    check("the failover setting is shown", st.get("failover", {}).get("on") is True and st["failover"]["minutes"] == 15, st)
    check("taking the role is not a login yet", DP["auth"] == n_auth)

    # ------------------------------------------------------------ the new main computer: nothing twice
    qid = M.run("r = api.create_patient({'lname': 'Поздняков', 'fname': 'Иван', 'phone': '+79990003333'})['id']")
    rm = M.run(SYNC)
    check("the new main computer syncs with Dentist Plus", rm["ok"] and rm["role"] == "main" and DP["auth"] == n_auth + 1,
          (rm, DP["auth"]))
    check("the patient A may have sent waits; the one made after the handover goes",
          DP["patients"] == ["Раннев", "Поздняков"], DP["patients"])
    last = json.loads(M.one("SELECT counts FROM sync_log ORDER BY id DESC LIMIT 1")["counts"])
    check("the sync log counts what waits", (last.get("pushed") or {}).get("held") == 1, last)
    st = M.run("r = dp_main.status(db)")
    check("the status names the computer it waits for", (st.get("handover") or {}).get("held") == 1, st)
    DP["deny"] = True
    n = DP["auth"]
    rm = M.run(SYNC)
    DP["deny"] = False
    check("a 401 about one list with the token alive is no kick, and no new login", DP["auth"] == n + 1
          and "приостановлен" not in (rm["err"] or "") and not M.run("r = dp_main.kick_note(db)"), (rm, DP["auth"]))
    last = json.loads(M.one("SELECT counts FROM sync_log ORDER BY id DESC LIMIT 1")["counts"])
    check("…the list that answered 401 is logged as its own error", "401" in str(last.get("payments_error")), last)
    n_auth = DP["auth"]
    rf = F.run(SYNC)
    check("the other follower takes the data from the new main computer, no login",
          rf["ok"] and not rf["err"] and DP["auth"] == n_auth, (rf, DP["auth"]))

    # ------------------------------------------------------------ A comes back: no login before the clinic's rows, then a follower
    heal(B)
    heal(C)
    A.restart(env={"DD_P2P_DELAY": "4"})  # the network is fine again; A's clinic network starts a little later this time
    A.run(SETUP + "dp_main.START_WAIT = 100\n")
    check("A still thinks it is the main computer", A.run(ROLE) == ["main", A.node])
    n_auth = DP["auth"]
    ra = A.run(SYNC)
    check("A does not log in before it has the clinic's rows", DP["auth"] == n_auth and "Перед входом" in ra["phase"], ra)
    wait("A learns the role moved and becomes a follower", lambda: A.run(ROLE) == ["follower", M.node], timeout=30)
    ra = A.run(SYNC)
    check("A takes the data from the new main computer and never logs in", ra["ok"] and DP["auth"] == n_auth, (ra, DP["auth"]))
    wait("A's rows come to the new main computer: the hold ends",
         lambda: M.run("r = dp_main.tick(db) or not dp_main.handover(db)") and not M.run("r = dp_main.handover(db)"))
    check("the patient A sent carries its Dentist Plus id on the new main computer",
          M.one("SELECT remote_id FROM patients WHERE id=?", (pid,))["remote_id"] == rid_a)
    M.run(SYNC)
    check("…and is not sent twice", DP["patients"] == ["Раннев", "Поздняков"], DP["patients"])
    n_auth = DP["auth"]  # the logins of the main computer so far
    t0 = time.time()
    while time.time() - t0 < THR + GRACE + 2:
        A.run(TICK)
        M.run(TICK)
        time.sleep(0.4)
    check("A never takes the role back", A.run(ROLE) == ["follower", M.node] and M.run(ROLE) == ["main", M.node])
    check("…and has not logged in", DP["auth"] == n_auth)
    A.stop()

    # ------------------------------------------------------------ seen only through the cloud: a network problem, no move
    cut(M, F)
    cut(F, M)
    F.run("dp_main._in_cloud = lambda: True\ncloud.LAST_OK = time.time()\nr = True")
    copy = f"r = db.one(\"SELECT v FROM dp_settings WHERE k='alive:{M.node}'\")['v']"
    t0 = time.time()
    note = None
    while time.time() - t0 < THR + GRACE + 3:
        M.run(TICK)
        mark = M.run(copy)  # the cloud brings M's mark to F
        F.run(f"db.conn.execute(\"INSERT OR REPLACE INTO dp_settings(k, v, updated_at) VALUES(?,?,?)\", "
              f"('alive:{M.node}', {mark!r}, '')); db.conn.commit()\ncloud.LAST_OK = time.time()\nr = True")
        check("seen through the cloud: the follower does not take the role", not F.run(TICK))
        note = F.run("r = dp_main.status(db).get('note')")
        time.sleep(0.4)
    check("…and says the network between the two computers is the problem", note and note["kind"] == "network"
          and "по сети клиники этот компьютер его не видит" in note["text"] and "через облако" in note["text"], note)
    rf = F.run(SYNC)
    check("…in the sync status too", "не видит" in rf["err"] and DP["auth"] == n_auth, rf)
    check("the role did not move", F.run(ROLE) == ["follower", M.node])

    # ------------------------------------------------------------ a split network without the cloud: no war of logins
    t0 = time.time()
    took = False
    while time.time() - t0 < THR * 2 + 4 and not took:
        F.run("cloud.LAST_OK = time.time()\nr = True")  # the cloud of F works, M's marks do not come any more
        took = F.run(TICK)
        time.sleep(0.3)
    check("with M gone from the cloud too, F takes the role", took and F.run(ROLE) == ["main", F.node])
    rf = F.run(SYNC)
    check("F logs in to Dentist Plus", rf["ok"] and DP["auth"] == n_auth + 1, (rf, DP["auth"]))
    check("M still thinks it is the main computer (it cannot hear F)", M.run(ROLE) == ["main", M.node])
    DP["steal"] = True  # during M's sync another login (F's) takes the token
    rm = M.run(SYNC)
    check("M, logged out right after its own login, does not log in again", DP["auth"] == n_auth + 2
          and "приостановлен" in rm["err"], (rm, DP["auth"]))
    rm = M.run(SYNC)
    check("…nor on the next sync, and says why", DP["auth"] == n_auth + 2 and "приостановлен" in rm["err"]
          and "другого компьютера" in rm["err"], (rm, DP["auth"]))
    st = M.run("r = dp_main.status(db)")
    check("the status and the settings show the pause", (st.get("kicked") or {}).get("text"), st)
    check("the journal has it too", journal(M, "Вход в Dentist Plus с этого компьютера приостановлен"))

    # ------------------------------------------------------------ the network is whole again: the later choice wins, no ping-pong
    F.run("dp_main._in_cloud = lambda: False\nr = True")
    heal(M)
    heal(F)
    wait("both agree that F is the main computer now", lambda: M.run(ROLE) == ["follower", F.node]
         and F.run(ROLE) == ["main", F.node], timeout=30)
    check("the pause of M ends with the new choice", not M.run("r = dp_main.kick_note(db)"))
    t0 = time.time()
    while time.time() - t0 < THR + GRACE + 2:
        M.run(TICK)
        F.run(TICK)
        time.sleep(0.4)
    n = DP["auth"]
    rm = M.run(SYNC)
    check("M stays a follower and takes the data from F", M.run(ROLE) == ["follower", F.node] and rm["ok"]
          and not rm["err"] and DP["auth"] == n, (rm, DP["auth"]))
    check("F is still the main computer", F.run(ROLE) == ["main", F.node])
finally:
    for X in (A, B, C):
        X.stop()
    srv.shutdown()
    print(f"test_dp_failover: {OK[0]} ok, {len(FAIL)} failed")
    for f in FAIL:
        print("FAIL", f)
sys.exit(1 if FAIL else 0)
