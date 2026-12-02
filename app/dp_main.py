"""3.7.2: one computer of the clinic talks to Dentist Plus, the others take the data from it.

Dentist Plus gives a clinic one API login, and a new token (POST /auth) makes the token of the other computer invalid:
several computers that sync on their own keep logging each other out («Авторизация не успешна»). So in the clinic
network only one computer — «the main one» — connects to Dentist Plus: it loads the data every 5 minutes and, in the
automatic mode, sends what was done on any computer of the clinic (the rows come to it over the clinic network).
The other computers take a copy of the Dentist Plus mirror from it every minute (p2p method `dp_mirror`, sealed with
the clinic key like every exchange) and never call the API themselves.

Which computer it is, is a clinic setting (`dp_settings` k='dp_main', replicated): {"node", "name", "at"}. The first
computer of the clinic network with an API login takes the role by itself; the director moves it in Settings
(«Обмен с Dentist Plus ведёт этот компьютер»). A computer outside the clinic network works on its own as before.

3.21.1: the role moves by itself when the main computer is gone for long (see «the role moves by itself» below), one
computer takes it, the old main computer becomes a follower when it comes back, and a main computer that Dentist Plus
logs out right after its own login (another login with the same account) stops logging in for a while instead of
fighting back.
"""
from __future__ import annotations

import base64
import json
import logging
import socket
import sqlite3
import threading
import time
import zlib
from datetime import date, timedelta

import config

log = logging.getLogger("dp_main")

KEY = "dp_main"
# the Dentist Plus mirror: tables a computer loads from the API and nobody edits (services and the clinic's own
# patients already travel with the clinic network, replica.py)
TABLES = ("branches", "doctors", "visits", "patient_extras", "dp_payments", "dp_schedule")
META = ("dp_chairs", "dp_record_statuses")


class DpMainError(Exception):
    pass


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _row(db, k) -> dict:
    try:
        r = db.one("SELECT v FROM dp_settings WHERE k=?", (k,))
        v = json.loads(r["v"]) if r and r["v"] else {}
        return v if isinstance(v, dict) else {}
    except Exception:  # noqa: BLE001 — no table yet or a broken value
        return {}


def _put(c, k, v):
    c.execute("INSERT INTO dp_settings(k, v, updated_at) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v, "
              "updated_at=excluded.updated_at", (k, json.dumps(v, ensure_ascii=False), _now()))


def info(db) -> dict:
    return _row(db, KEY)


def _in_network() -> bool:
    try:
        import p2p
        return p2p.configured()
    except Exception:  # noqa: BLE001
        return False


def _in_cloud() -> bool:
    try:
        import cloud
        return cloud.configured()
    except Exception:  # noqa: BLE001
        return False


def role(db) -> str:
    """"main" — this computer talks to Dentist Plus for the clinic; "follower" — another one does;
    "solo" — not in a clinic network or nobody took the role yet: talks to Dentist Plus itself.
    Review 2026-11 (В3): a computer joined to the clinic only through the cloud also gets the clinic's choice
    (dp_settings travels with the cloud too) — it never logs in while another computer of the clinic is the main one."""
    if not _in_network() and not _in_cloud():
        return "solo"
    node = info(db).get("node")
    if not node:
        return "solo"
    if node == config.node_id():
        return "main" if _in_network() else "solo"
    return "follower"


# Review 2026-11 (В17): the main computer sends to Dentist Plus only after it took the clinic's latest rows from a
# computer of the clinic network since its start and within FRESH_S — a role moved while it was off, or rows another
# main computer already sent, reach it first. A computer that never had peers is not held back.
# 3.21.1: the old main computer of a handover (dp_handover below) does not count: the rows it may have sent wait for it
# one by one (hold_border), the rest goes.
FRESH_S = 15 * 60
_STARTED = time.strftime("%Y-%m-%d %H:%M:%S")
_STARTED_T = time.time()


def _wake_network():
    try:
        import p2p
        if p2p.NODE:
            p2p.NODE.wake(full=True)
    except Exception:  # noqa: BLE001
        pass


def push_wait(db) -> str:
    """"" when this computer may send to Dentist Plus now, else why it waits."""
    if role(db) != "main":
        return ""
    old = handover(db).get("from") or ""
    try:
        r = db.one("SELECT COUNT(*) AS n, MAX(last_sync) AS last FROM p2p_peers WHERE last_sync IS NOT NULL AND node<>? "
                   "AND node<>?", (config.node_id(), old))
    except Exception:  # noqa: BLE001 — no clinic network table: nothing to wait for
        return ""
    if not r or not r["n"]:
        return ""
    border = max(_STARTED, time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - FRESH_S)))
    if (r["last"] or "") >= border:
        return ""
    _wake_network()
    return ("Отправка в Dentist Plus ждёт обмена с другими компьютерами клиники: нужно сначала получить их последние "
            "изменения, чтобы ничего не отправить дважды")


def claim(db) -> dict:
    """This computer becomes the one that talks to Dentist Plus (the row goes to the others with the clinic network).
    3.21.1: the main computer it takes the role from, when it is out of reach now, may have sent rows whose marks have
    not come here yet — those wait for it (dp_handover)."""
    m = info(db)
    if m.get("node") and m["node"] != config.node_id() and not _peer(m["node"]):
        _set_handover(db, m["node"], m.get("name") or "", _last_heard(db, m["node"], _heard(db, time.time())))
    v = {"node": config.node_id(), "name": socket.gethostname(), "at": _now()}
    with db.tx() as c:
        _put(c, KEY, v)
    _local_set(db, "dp_kick", {})
    return v


def status(db) -> dict:
    m = info(db)
    r = role(db)
    online = None
    if r == "follower":
        online = _peer(m.get("node")) is not None
    out = {"role": r, "node": m.get("node") or "", "name": m.get("name") or "", "online": online,
           "in_network": _in_network(), "me": config.node_id(), "computer": socket.gethostname(),
           "failover": failover(db), "login": _has_login()}
    auto = m.get("auto")
    if isinstance(auto, dict) and r != "solo" and 0 <= time.time() - _ep(m.get("at")) < NOTE_HOURS * 3600:
        out["auto"] = {"from_name": str(auto.get("from_name") or ""), "minutes": auto.get("minutes"), "at": m.get("at"),
                       "away": str(auto.get("away") or "")}
    if r == "follower" and not online and _NOTE.get("node") == m.get("node") and _NOTE.get("text"):
        out["note"] = {"kind": _NOTE["kind"], "text": _NOTE["text"]}
    k = kick_note(db) if r != "follower" else {}
    if k:
        out["kicked"] = {"text": k.get("text") or "", "until": _ts(float(k["until"]))}
    h = handover(db) if r == "main" else {}
    if h:
        out["handover"] = {"name": h.get("name") or "", "held": held_count(db)}
    return out


def main_visible(db) -> bool:
    """The main computer answers over the clinic network right now (a follower takes its data at once then)."""
    return _peer(info(db).get("node")) is not None


def blocked_reason(db) -> str:
    """Why this computer must not call the Dentist Plus API now ("" when it may)."""
    if role(db) == "follower":
        name = info(db).get("name") or "другой компьютер"
        return (f"С Dentist Plus обменивается компьютер «{name}». С этого компьютера запросы к API не отправляются: "
                f"новый вход с тем же логином отключил бы тот компьютер. Проверьте подключение там или перенесите обмен "
                f"на этот компьютер в Настройках." if _in_network() else
                f"С Dentist Plus обменивается компьютер клиники «{name}». Этот компьютер связан с клиникой только через "
                f"облако и в Dentist Plus не входит: новый вход с тем же логином отключил бы тот компьютер.")
    return ""


def unavailable_text(name: str, tail: str = "") -> str:
    """Review 2026-11 (В17): what a follower says while the main computer cannot be reached.
    3.21.1: `tail` says what happens next when the role may move by itself."""
    if not _in_network():
        return (f"Данные Dentist Plus не обновляются: их получает компьютер клиники «{name}», а этот компьютер связан "
                f"с клиникой только через облако. Записи и карты, сделанные здесь, уйдут через «{name}».")
    return (f"Основной компьютер «{name}», который обменивается с Dentist Plus, недоступен (выключен или не в сети "
            f"клиники). Данные Dentist Plus на этом компьютере не обновляются, отправка в Dentist Plus ждёт его. " +
            (f"{tail} Передать обмен этому компьютеру сразу может директор: Настройки → «Dentist Plus» → "
             f"«Обмен с Dentist Plus ведёт этот компьютер»." if tail else
             f"Если он выключен надолго, директор может передать обмен этому компьютеру: Настройки → "
             f"«Dentist Plus» → «Обмен с Dentist Plus ведёт этот компьютер»."))


# ------------------------------------------------------ 3.21.1: the role moves by itself --
# Every computer of the clinic network renews its own mark — dp_settings "alive:<node>", replicated, so it travels
# over the clinic network, through the other computers and through the cloud — every ALIVE_EVERY minutes. Each
# computer notes (locally, by its own clock) when a new mark of every other computer came, and when it last met it
# over the clinic network. A follower with an API login takes the role when the main computer has not been heard of
# in either way for the clinic's threshold (dp_settings "dp_failover", 30 minutes unless changed). Only one takes it:
# the computers that may take it queue up by node id and the n-th waits n·GRACE minutes more; a new row of the role
# restarts everyone's count. A main computer heard of only through the cloud or other computers is a network problem,
# not a reason to move: the follower says so and waits. A computer that uses the cloud takes the role only while its
# own cloud link works (otherwise it cannot know that the main computer is gone from the cloud too).
MIN_S = 60                      # seconds in a minute of the rules below (the tests make it short)
FAILOVER_KEY = "dp_failover"    # {"on": bool, "minutes": int}
FAILOVER_MINUTES = (15, 30, 60, 120)
DEFAULT_MINUTES = 30
ALIVE = "alive:"
ALIVE_EVERY = 5                 # a computer renews its mark this often
PEER_FRESH = 15                 # a computer whose mark came within this takes part in the queue
GRACE = 10                      # the next computer of the queue takes the role this much later
CLOCK_SLACK = 10                # an old mark that comes late is dated by its own clock (p2p.CLOCK_WARN)
START_WAIT = 5                  # after a start the main computer first takes the clinic's rows, at most this long
KICK_HOLD = 30                  # no logins this long after Dentist Plus logged this computer out; doubles, at most KICK_MAX
KICK_MAX = 240
KICK_RESET = 24 * 60            # a kick this long after the previous one starts from KICK_HOLD again
HANDOVER_MARGIN = 15            # rows made this long after the old main was last heard of may still have reached it
NOTE_HOURS = 12                 # «обмен перешёл сам» stays in the sync status this many hours
AUTO_JOURNAL = "Обмен с Dentist Plus перешёл на этот компьютер"
_NOTE: dict = {"kind": "", "text": "", "node": ""}   # what a follower says about the main computer (tick)


def _ts(t) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _ep(s) -> float:
    try:
        return time.mktime(time.strptime(str(s or "")[:19], "%Y-%m-%d %H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _local(db, k) -> dict:
    """A note of this computer only (table meta: not replicated)."""
    try:
        v = json.loads(db.meta_get(k) or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _local_set(db, k, v):
    try:
        db.meta_set(k, json.dumps(v, ensure_ascii=False) if v else "")
    except Exception:  # noqa: BLE001 — a bare database
        pass


def _minutes(n) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} минуту"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} минуты"
    return f"{n} минут"


def _duration(n) -> str:
    """«34 минуты», «5 часов», «2 дня» — how long the main computer was not heard of."""
    n = max(1, int(n))
    if n < 120:
        return _minutes(n)
    h = n // 60
    if h < 48:
        return f"{h} " + ("час" if h % 10 == 1 and h % 100 != 11 else
                          "часа" if h % 10 in (2, 3, 4) and h % 100 not in (12, 13, 14) else "часов")
    d = h // 24
    return f"{d} " + ("день" if d % 10 == 1 and d % 100 != 11 else
                      "дня" if d % 10 in (2, 3, 4) and d % 100 not in (12, 13, 14) else "дней")


def _has_login(s=None) -> bool:
    s = s if s is not None else config.load_settings()
    return bool(s.get("login") and s.get("pass_enc")) and not s.get("demo")


def failover(db) -> dict:
    v = _row(db, FAILOVER_KEY)
    try:
        m = int(v.get("minutes") or DEFAULT_MINUTES)
    except (TypeError, ValueError):
        m = DEFAULT_MINUTES
    return {"on": bool(v.get("on", True)), "minutes": m if m in FAILOVER_MINUTES else DEFAULT_MINUTES,
            "choices": list(FAILOVER_MINUTES)}


def set_failover(db, on=None, minutes=None) -> dict:
    cur = failover(db)
    if on is not None:
        cur["on"] = bool(on)
    if minutes is not None:
        try:
            m = int(minutes)
        except (TypeError, ValueError):
            raise ValueError("Укажите, через сколько минут переносить обмен") from None
        if m not in FAILOVER_MINUTES:
            raise ValueError("Через сколько минут переносить обмен: " + ", ".join(str(x) for x in FAILOVER_MINUTES))
        cur["minutes"] = m
    with db.tx() as c:
        _put(c, FAILOVER_KEY, {"on": cur["on"], "minutes": cur["minutes"]})
    return failover(db)


def marks(db) -> dict:
    out = {}
    try:
        rows = db.q("SELECT k, v FROM dp_settings WHERE k LIKE 'alive:%'")
    except Exception:  # noqa: BLE001
        return out
    for r in rows:
        try:
            v = json.loads(r["v"] or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(v, dict):
            out[r["k"][len(ALIVE):]] = v
    return out


def _write_mark(db, s, r, now):
    me = config.node_id()
    login = _has_login(s)
    cur = _row(db, ALIVE + me)
    try:
        age = now - float(cur.get("t") or 0)
    except (TypeError, ValueError):
        age = -1
    if (0 <= age < ALIVE_EVERY * MIN_S * 0.9 and cur.get("login") == login and cur.get("role") == r
            and cur.get("ver") == config.VERSION):
        return
    v = {"node": me, "name": socket.gethostname(), "at": _ts(now), "t": round(now, 3), "login": login, "role": r,
         "fo": 1, "ver": config.VERSION}
    with db.tx() as c:
        _put(c, ALIVE + me, v)


def _heard(db, now) -> dict:
    """node → when (epoch, this computer's clock) a new mark of it last came here, from anywhere."""
    me = config.node_id()
    notes = _local(db, "dp_heard")
    changed = False
    for node, m in marks(db).items():
        if node == me:
            continue
        t = m.get("t") or m.get("at")
        n = notes.get(node)
        if not isinstance(n, dict) or n.get("m") != t:
            try:
                own = float(m.get("t") or _ep(m.get("at")) or now)
            except (TypeError, ValueError):
                own = now
            notes[node] = {"m": t, "at": min(now, own + CLOCK_SLACK * MIN_S), "role": m.get("role") or ""}
            changed = True
    if changed:
        _local_set(db, "dp_heard", notes)
    return notes


def _direct(db, node) -> float:
    """When this computer last met `node` over the clinic network (epoch)."""
    if _peer(node):
        return time.time()
    try:
        r = db.one("SELECT last_seen FROM p2p_peers WHERE node=?", (node,))
        return _ep(r["last_seen"]) if r and r["last_seen"] else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _last_heard(db, node, notes) -> float:
    try:
        mark = float((notes.get(node) or {}).get("at") or 0)
    except (TypeError, ValueError):
        mark = 0.0
    return max(mark, _direct(db, node))


def _role_heard(db, m, now) -> float:
    """When this value of the role row first showed here: a new main computer starts everyone's count anew."""
    key = f"{m.get('node')}|{m.get('at')}"
    n = _local(db, "dp_role_heard")
    if n.get("k") != key:
        n = {"k": key, "at": now}
        _local_set(db, "dp_role_heard", n)
    return float(n.get("at") or now)


def _cloud_ok() -> float:
    try:
        import cloud
        return float(getattr(cloud, "LAST_OK", 0) or 0)
    except Exception:  # noqa: BLE001
        return 0.0


def _queue(db, me, main, notes, now, with_me=True) -> list:
    """The computers that may take the role, in the order they take it: this one (with an API login) and the ones
    heard of lately whose mark says they have a login and know how to take it."""
    ms = marks(db)
    q = {me} if with_me else set()
    for node, mk in ms.items():
        if node in (me, main) or not mk.get("login") or not mk.get("fo"):
            continue
        try:
            heard = float((notes.get(node) or {}).get("at") or 0)
        except (TypeError, ValueError):
            heard = 0.0
        if _peer(node) or now - heard < PEER_FRESH * MIN_S:
            q.add(node)
    return sorted(q)


def _name_of(db, node) -> str:
    return str(marks(db).get(node, {}).get("name") or "другой компьютер")


def _note(kind, text="", node=""):
    _NOTE.update(kind=kind, text=text, node=node)
    return False


def tick(db, s=None) -> bool:
    """Every minute and before every sync: renew this computer's mark, let a handover end, and on a follower check
    whether the main computer is gone long enough to take the role. True — this computer took the role just now."""
    s = s if s is not None else config.load_settings()
    if s.get("demo") or not _in_network():
        _note("")
        return False
    now = time.time()
    r = role(db)
    try:
        _write_mark(db, s, r, now)
    except Exception:  # noqa: BLE001 — the mark is renewed next minute
        log.exception("dp mark")
    notes = _heard(db, now)
    m = info(db)
    since = _role_heard(db, m, now)
    _check_handover(db, notes)
    if r != "follower":
        _note("")
        return False
    return _follower_check(db, s, m, now, notes, since)


def _follower_check(db, s, m, now, notes, since) -> bool:
    me, main = config.node_id(), m.get("node") or ""
    name = m.get("name") or "другой компьютер"
    if _peer(main):
        return _note("", node=main)
    fo = failover(db)
    thr = fo["minutes"] * MIN_S
    direct = _direct(db, main)
    mark = float((notes.get(main) or {}).get("at") or 0)
    last = max(direct, mark, since, _STARTED_T)
    gone = now - last
    if mark > direct + ALIVE_EVERY * MIN_S and now - mark < PEER_FRESH * MIN_S:
        via = "через облако" if _in_cloud() else "через другие компьютеры клиники"
        return _note("network", f"Основной компьютер «{name}» работает — связь с ним есть {via}, — но по сети клиники этот "
                     f"компьютер его не видит, поэтому данные Dentist Plus здесь не обновляются. Обмен с Dentist Plus "
                     f"на этот компьютер не переносится: два компьютера с одним логином выкидывали бы друг друга из "
                     f"Dentist Plus. Проверьте сеть между этим компьютером и «{name}»: один роутер или Wi-Fi, кабель, "
                     f"брандмауэр Windows на «{name}» (программе нужен доступ к частной сети).", main)
    if not fo["on"]:
        return _note("off", unavailable_text(name), main)
    if not marks(db).get(main, {}).get("fo"):
        # a main computer on a version before 3.21.1 leaves no mark: through the cloud it cannot be heard of, and it would
        # fight a new login back — the role never moves from it by itself
        return _note("old", unavailable_text(name, f"Обмен не переходит на другой компьютер сам: на «{name}» старая версия "
                                                   f"программы — обновите её там."), main)
    queue = _queue(db, me, main, notes, now, with_me=_has_login(s))
    if not queue:
        return _note("nologin", unavailable_text(name, "Обмен не может перейти сам: ни на этом, ни на других доступных "
                                                        "компьютерах клиники не указан логин API Dentist Plus. Укажите "
                                                        "его здесь в Настройках или включите «" + name + "»."), main)
    first = queue[0]
    who = "этот компьютер" if first == me else f"компьютер «{_name_of(db, first)}»"
    if gone < thr:
        left = max(1, int(round((thr - gone) / MIN_S)))
        return _note("wait", unavailable_text(name, f"Если «{name}» не появится, примерно через {_minutes(left)} обмен "
                                                    f"с Dentist Plus перейдёт на {who} сам."), main)
    if me not in queue:
        return _note("queue", unavailable_text(name, f"Обмен с Dentist Plus переходит на {who}."), main)
    if _in_cloud() and now - _cloud_ok() > thr:
        return _note("cloud", unavailable_text(name, f"Обмен не переходит на этот компьютер сам: облако клиники сейчас "
                                                     f"недоступно, и нельзя проверить, работает ли «{name}» через "
                                                     f"него. Проверьте интернет или передайте обмен вручную."), main)
    rank = queue.index(me)
    if gone < thr + rank * GRACE * MIN_S:
        return _note("queue", unavailable_text(name, f"Обмен с Dentist Plus переходит на {who}."), main)
    if not _dp_online(s):
        return _note("offline", unavailable_text(name, "Обмен не переходит на этот компьютер сам: отсюда нет связи с "
                                                       "Dentist Plus. Проверьте интернет."), main)
    heard = max(direct, mark)
    _take(db, m, now - heard if heard else gone, heard)
    _note("")
    return True


def _dp_online(s) -> bool:
    try:
        from api_client import DentistPlusClient
        return DentistPlusClient(s.get("base_url") or "", s.get("login") or "", "").is_online()
    except Exception:  # noqa: BLE001
        return False


def _journal(db, action, detail=""):
    try:
        with db.tx() as c:
            c.execute("INSERT INTO audit(at, user_id, user_name, action, detail, ip) VALUES(?,?,?,?,?,?)",
                      (_now(), None, f"Компьютер «{socket.gethostname()}»", action[:300], detail[:500], ""))
    except Exception:  # noqa: BLE001 — no journal in a bare database
        pass


def _take(db, m, gone, last_heard):
    old, oname = m.get("node") or "", m.get("name") or "другой компьютер"
    mins = max(1, int(round(gone / MIN_S)))
    _set_handover(db, old, oname, last_heard)
    v = {"node": config.node_id(), "name": socket.gethostname(), "at": _now(),
         "auto": {"from": old, "from_name": oname, "minutes": mins, "away": _duration(mins)}}
    with db.tx() as c:
        _put(c, KEY, v)
    _local_set(db, "dp_kick", {})
    text = f"{AUTO_JOURNAL}: «{oname}» недоступен {_duration(mins)}"
    _journal(db, text, f"Последняя связь с «{oname}»: {_ts(last_heard)}" if last_heard else "")
    log.warning("%s", text)
    _wake_network()


# --------------------------------------- 3.21.1: rows the old main computer may have sent --
def _set_handover(db, old, oname, seen):
    if not old or old == config.node_id():
        return
    _local_set(db, "dp_handover", {"from": old, "name": oname, "seen": float(seen or 0), "at": time.time()})


def handover(db) -> dict:
    h = _local(db, "dp_handover")
    return h if h.get("from") else {}


def release(db):
    """The director checked Dentist Plus: send without waiting for the old main computer."""
    _local_set(db, "dp_handover", {})


def _check_handover(db, notes):
    """The old main computer's latest rows came (an exchange with it after the handover, or its mark from anywhere
    saying it is not the main one any more): the rows it may have sent carry its marks now — the hold ends."""
    h = handover(db)
    if not h:
        return
    at = float(h.get("at") or 0)
    done = False
    try:
        r = db.one("SELECT last_sync FROM p2p_peers WHERE node=?", (h["from"],))
        done = bool(r and r["last_sync"] and _ep(r["last_sync"]) > at)
    except Exception:  # noqa: BLE001
        pass
    n = notes.get(h["from"]) or {}
    if not done and float(n.get("at") or 0) > at and n.get("role") not in ("main", ""):
        done = True
    if done:
        log.info("handover from %s: its rows came", h.get("name"))
        _local_set(db, "dp_handover", {})


def hold_border(db) -> str:
    """While a handover lasts: rows made up to this time (old main last heard of + HANDOVER_MARGIN, never after the
    handover itself) may be in Dentist Plus already — they wait. "" — nothing waits."""
    h = handover(db)
    if not h or role(db) != "main":
        return ""
    at, seen = float(h.get("at") or 0), float(h.get("seen") or 0)
    return _ts(min(seen + HANDOVER_MARGIN * MIN_S, at) if seen else at)


def held(table, row, border) -> bool:
    """A row that would be created in Dentist Plus (no id there yet) and was made before `border`."""
    if not border:
        return False
    if table == "patients":
        if row.get("remote_id"):
            return False
        try:
            made = json.loads(row.get("detail") or row.get("data") or "{}").get("created_offline") or ""
        except (TypeError, ValueError):
            made = ""
    elif table == "local_visits":
        if row.get("remote_id") or row.get("origin_id"):
            return False
        made = row.get("created_at") or ""
    else:
        return False
    return not made or str(made)[:19] < border


def held_count(db) -> int:
    border = hold_border(db)
    if not border:
        return 0
    n = 0
    try:
        for r in db.q("SELECT remote_id, data, detail FROM patients WHERE local=1 AND COALESCE(transferred,0)=0 "
                      "AND remote_id IS NULL AND COALESCE(push_status,'') != 'unknown'"):
            n += held("patients", r, border)
        for r in db.q("SELECT remote_id, origin_id, created_at FROM local_visits WHERE transferred=0 "
                      "AND COALESCE(push_status,'') != 'unknown'"):
            n += held("local_visits", r, border)
    except Exception:  # noqa: BLE001
        pass
    return n


# --------------------------- 3.21.1: no war of logins, no login before the clinic's news --
def guarded() -> bool:
    """Several computers of the clinic may hold the API login: a fresh token dropped means another login."""
    return _in_network() or _in_cloud()


def kick_note(db) -> dict:
    """The pause of logins after Dentist Plus logged this computer out right after its own login ({} when none)."""
    k = _local(db, "dp_kick")
    if not k.get("until"):
        return {}
    if time.time() >= float(k["until"]) or k.get("role") != str(info(db).get("at") or ""):
        return {}  # the pause is over, or the clinic chose the main computer anew
    return k


def note_kick(db) -> str:
    now = time.time()
    k = _local(db, "dp_kick")
    n = int(k.get("n") or 0) + 1 if now - float(k.get("at") or 0) < KICK_RESET * MIN_S else 1
    hold = min(KICK_MAX, KICK_HOLD * 2 ** (n - 1))
    until = now + hold * MIN_S
    when = time.strftime("%H:%M" if time.localtime(until)[:3] == time.localtime(now)[:3] else "%d.%m %H:%M",
                         time.localtime(until))
    text = (f"Вход в Dentist Plus с этого компьютера приостановлен до {when}: тем же логином API только что вошли с "
            f"другого компьютера (или из другой программы), и Dentist Plus отключил этот. Чтобы компьютеры не "
            f"выкидывали друг друга, этот компьютер до тех пор сам не входит. Проверьте, что с Dentist Plus обменивается "
            f"один компьютер клиники и что компьютеры видят друг друга по сети (Настройки → Dentist Plus).")
    _local_set(db, "dp_kick", {"at": now, "until": until, "n": n, "role": str(info(db).get("at") or ""), "text": text})
    _journal(db, "Вход в Dentist Plus с этого компьютера приостановлен: тем же логином вошли с другого компьютера",
             f"До {_ts(until)}")
    log.warning("logged out by another login: no logins until %s", _ts(until))
    return text


def resume(db):
    k = _local(db, "dp_kick")
    if k:
        k["until"] = 0
        _local_set(db, "dp_kick", k)


def start_wait(db) -> str:
    """After a start the main computer first takes the clinic's latest rows — the role may have moved while it was
    off — at most START_WAIT minutes. A role this computer took after its start needs no waiting. "" — it may log in."""
    if role(db) != "main" or time.time() - _STARTED_T >= START_WAIT * MIN_S or (info(db).get("at") or "") >= _STARTED:
        return ""
    try:
        r = db.one("SELECT COUNT(*) AS n, MAX(last_sync) AS last FROM p2p_peers WHERE last_sync IS NOT NULL AND node<>?",
                   (config.node_id(),))
    except Exception:  # noqa: BLE001
        return ""
    if not r or not r["n"] or (r["last"] or "") >= _STARTED or _cloud_ok() >= _STARTED_T:
        return ""
    _wake_network()
    return "Перед входом в Dentist Plus программа получает последние изменения с компьютеров клиники…"


# ------------------------------------------------------------------ main side --
def _rows(cx, sql, args=()):
    cur = cx.execute(sql, args)
    return {"cols": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchall()]}


# review minor 13: the built copy, kept per stamp (followers ask every minute, the copy changes every 5 minutes),
# built by one thread at a time
_CACHE: dict = {}
_BUILD = threading.Lock()


def _read(db, full, border) -> dict:
    """Every table of the copy in one read transaction on a connection of its own (WAL: the app's writes go on);
    the shared connection under db._lock only when a second one cannot be opened."""
    def read(cx):
        tables = {t: _rows(cx, f"SELECT * FROM {t}") for t in TABLES}
        tables["patients"] = _rows(cx, "SELECT * FROM patients WHERE COALESCE(local,0)=0")
        tables["visits_archive"] = (_rows(cx, "SELECT * FROM visits_archive") if full
                                    else _rows(cx, "SELECT * FROM visits_archive WHERE start >= ?", (border,)))
        meta = dict.fromkeys(META)
        meta.update(cx.execute(f"SELECT key, value FROM meta WHERE key IN ({','.join('?' * len(META))})", META).fetchall())
        return {"tables": tables, "meta": meta}
    cx = None
    if db.path not in ("", ":memory:"):
        try:
            cx = sqlite3.connect(db.path, timeout=30)
        except sqlite3.Error:
            pass
    if cx is None:
        with db._lock:
            return read(db.conn)
    try:
        cx.execute("BEGIN")
        return read(cx)
    finally:
        cx.close()


def snapshot(db, since="", full=False) -> dict:
    """Answer of the main computer to `dp_mirror`. Nothing but the stamp when the follower already has this copy."""
    if role(db) != "main":
        raise DpMainError("Этот компьютер не обменивается с Dentist Plus")
    stamp = db.meta_get("last_ok") or ""
    error = db.meta_get("last_error") or ""
    if not stamp:
        return {"stamp": "", "error": error, "same": True}
    if since == stamp and not full:
        return {"stamp": stamp, "error": error, "same": True}
    border = (date.today() - timedelta(days=int(config.load_settings().get("days_back") or 30))).isoformat()
    key = (db.path, stamp, bool(full), "" if full else border)
    with _BUILD:
        z = _CACHE.get(key)
        if z is None:
            body = _read(db, full, border)
            body["archive_from"] = "" if full else border
            z = base64.b64encode(zlib.compress(json.dumps(body, ensure_ascii=False).encode("utf-8"), 6)).decode()
            for k in [k for k in _CACHE if k[0] == db.path and k[1] != stamp]:
                del _CACHE[k]  # an older copy is never asked again
            _CACHE[key] = z
    return {"stamp": stamp, "error": error, "same": False, "z": z, "host": socket.gethostname()}


# -------------------------------------------------------------- follower side --
def _peer(node):
    try:
        import p2p
    except Exception:  # noqa: BLE001
        return None
    if not node or not p2p.NODE:
        return None
    for p in p2p.NODE.live_list():
        if p.get("node") == node:
            return p
    return None


def _insert(c, table, block, cols_here):
    cols = [x for x in block["cols"] if x in cols_here]
    if not cols:
        return 0
    idx = [block["cols"].index(x) for x in cols]
    names = ", ".join(f'"{x}"' for x in cols)
    marks = ", ".join("?" for _ in cols)
    rows = [[r[i] for i in idx] for r in block["rows"]]
    c.executemany(f"INSERT OR REPLACE INTO {table}({names}) VALUES({marks})", rows)
    return len(rows)


def apply(db, snap: dict) -> dict:
    """Put the main computer's copy of Dentist Plus in place of ours (one transaction)."""
    body = json.loads(zlib.decompress(base64.b64decode(snap["z"])).decode("utf-8"))
    tables = body.get("tables") or {}
    counts = {}
    with db.tx() as c:
        here = {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")] for t in (*TABLES, "patients", "visits_archive")}
        for t in TABLES:
            if t in tables:
                c.execute(f"DELETE FROM {t}")
                counts[t] = _insert(c, t, tables[t], here[t])
        if "patients" in tables:
            ids = {str(r[tables["patients"]["cols"].index("id")]) for r in tables["patients"]["rows"]}
            old = [r[0] for r in c.execute("SELECT id FROM patients WHERE COALESCE(local,0)=0")]
            gone = [(i,) for i in old if i not in ids]
            c.executemany("DELETE FROM patients WHERE id=? AND COALESCE(local,0)=0", gone)
            counts["patients"] = _insert(c, "patients", tables["patients"], here["patients"])
        if "visits_archive" in tables:
            frm = body.get("archive_from") or ""
            if frm:
                c.execute("DELETE FROM visits_archive WHERE start >= ?", (frm,))
            else:
                c.execute("DELETE FROM visits_archive")
            counts["visits_archive"] = _insert(c, "visits_archive", tables["visits_archive"], here["visits_archive"])
        for k, v in (body.get("meta") or {}).items():
            if k in META and v is not None:
                c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?,?)", (k, v))
        c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('dp_mirror_stamp', ?)", (snap.get("stamp") or "",))
        if not body.get("archive_from"):
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('dp_mirror_archive', ?)", (_now(),))
    try:
        from pusher import apply_patient_edits
        apply_patient_edits(db)
    except Exception:  # noqa: BLE001 — the copy is in place; the edits show again next time
        pass
    return counts


def pull(db) -> dict:
    """Follower: take the copy from the main computer. Returns {"changed", "stamp", "error", "name", "counts"}."""
    import p2p
    m = info(db)
    name = m.get("name") or "другой компьютер"
    p = _peer(m.get("node"))
    if not p:  # 3.21.1: what tick() found out — waiting, the role moving here, or a network problem
        raise DpMainError(_NOTE["text"] if _NOTE.get("node") == m.get("node") and _NOTE.get("text") else
                          unavailable_text(name))
    full = not db.meta_get("dp_mirror_archive")
    try:
        r = p2p.call(f"http://{p['ip']}:{p['port']}", "dp_mirror",
                     {"since": db.meta_get("dp_mirror_stamp") or "", "full": full}, timeout=90)
    except p2p.P2PError as e:
        if e.code == -1:  # no connection: the computer is off or out of the network
            raise DpMainError(unavailable_text(name)) from None
        raise DpMainError(f"Компьютер «{name}» не передал данные Dentist Plus: {e}") from None
    out = {"changed": False, "stamp": r.get("stamp") or "", "error": r.get("error") or "", "name": name, "counts": {}}
    if not r.get("same") and r.get("z"):
        out["counts"] = apply(db, r)
        out["changed"] = True
    return out
