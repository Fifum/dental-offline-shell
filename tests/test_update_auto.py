"""3.21: «Устанавливать обновления сами» — a doctor's computer in a cabinet updates without the director signing in on it.

The clinic's setting (on by default, replicated to every computer): a new version downloads by itself and installs the same
way as «Обновить» — right after the program opened, or when nobody has used the computer for the chosen minutes — after a
minute's warning with «Не сейчас»; someone at the computer, or an edited dialog of the program's window, stops it."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(tempfile.mkdtemp())
os.environ["LOCALAPPDATA"] = str(BASE / "data")
sys.path.insert(0, str(ROOT / "app"))
import auth as authm  # noqa: E402
import config  # noqa: E402
import db as dbm  # noqa: E402
import demo_sandbox  # noqa: E402
import replica  # noqa: E402
import updates  # noqa: E402
from main import Api  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


def raises(name, fn, text=""):
    try:
        fn()
        FAIL.append(f"{name}: expected a refusal")
    except (ValueError, OSError) as e:
        check(name, not text or text in str(e), e)


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


config.VERSION = "3.21.0"
d = dbm.DB()
authm.Auth(d)
api = Api(d, W())

# ======================================================================= the clinic's setting
check("the setting's table exists", d.one("SELECT name FROM sqlite_master WHERE name='update_settings'") is not None)
check("on by default, 15 minutes", updates.auto_conf(d) == {"auto": True, "idle_min": 15}, updates.auto_conf(d))
check("no database — the defaults", updates.auto_conf(None) == {"auto": True, "idle_min": 15})
check("saved: off, 30 minutes", updates.save_auto_conf(d, {"auto": False, "idle_min": 30}) == {"auto": False, "idle_min": 30})
check("only the given key changes", updates.save_auto_conf(d, {"auto": True}) == {"auto": True, "idle_min": 30})
raises("minutes outside the choice refused", lambda: updates.save_auto_conf(d, {"idle_min": 7}), "10, 15, 30 или 60")
raises("minutes that are not a number refused", lambda: updates.save_auto_conf(d, {"idle_min": "x"}), "минут")
with d.tx() as c:
    c.execute("UPDATE update_settings SET v='\"broken\"' WHERE k='idle_min'")
check("a broken value from another computer — the default minutes", updates.auto_conf(d)["idle_min"] == 15)
updates.save_auto_conf(d, {"auto": True, "idle_min": 15})
t = replica.BY_NAME.get("update_settings")
check("replicated to every computer of the clinic", t is not None and t.key == ("k",))
check("catch-up for computers that were on 3.20", tuple(map(int, replica.CATCHUP.split("."))) >= (3, 21), replica.CATCHUP)
check("leaving the demo keeps the setting", "update_settings" in demo_sandbox.KEEP and "update_settings" not in demo_sandbox.SANDBOX)
replica.install(d)
with d.tx() as c:
    c.execute("DELETE FROM sync_dirty")
updates.save_auto_conf(d, {"idle_min": 30})
check("a change goes to the other computers", d.one("SELECT COUNT(*) AS n FROM sync_dirty WHERE tbl='update_settings'")["n"] == 1)
updates.save_auto_conf(d, {"idle_min": 15})

# ======================================================================= rights
P = authm.METHOD_PERMS
check("the warning's buttons and the edited dialog: anyone at the computer", P.get("update_auto") == authm.ANY_USER)
check("the setting: «Настройки»", P.get("update_auto_save") == "settings")
check("installing now stays «Настройки» (М20)", P.get("update_install") == "settings")
check("the setting goes to the journal", "update_auto_save" in authm.AUDITED)
updates.UPDATER.db = d  # as start_platform does
st = api.update_auto_save({"auto": True, "idle_min": 10})
check("Api: saved and the status says it", st["auto"]["on"] is True and st["auto"]["idle_min"] == 10, st.get("auto"))
api.update_auto_save({"idle_min": 15})
check("Api: an edited dialog reported", api.update_auto("dirty") is True and updates.UPDATER.dirty())
api.update_auto("clean")
check("Api: …and closed", not updates.UPDATER.dirty())
raises("Api: an unknown action", lambda: api.update_auto("boom"), "Неизвестное")
raises("Api: «Обновить сейчас» without a warning on the screen", lambda: api.update_auto("now"), "не устанавливается")
s = api.status()
check("status carries what the update does by itself", "auto" in (s.get("update") or {}) and "installing" in s["update"], s.get("update"))

# ======================================================================= the engine
clock = [1_000_000.0]
idle = [0.0]
real = {k: getattr(updates, k) for k in ("can_install", "idle_seconds", "_relaunch_args")}
updates.can_install = lambda: True
updates.idle_seconds = lambda: idle[0]
updates._relaunch_args = lambda: ["--minimized"]
real_time = updates.time.time
updates.time.time = lambda: clock[0]


def fresh(started_ago=0.0, ready=True):
    updates._tries_file().unlink(missing_ok=True)
    u = updates.Updater()
    u.db = d
    u.started = clock[0] - started_ago
    u.calls = {"download": 0, "install": []}

    def dl():
        u.calls["download"] += 1
        u.state["downloading"] = True

    def inst(args=None):
        u.calls["install"].append(list(args or []))
        u.state["installing"] = True
        u._installing_at = clock[0]
        return True

    u.start_download = dl
    u.install = inst
    u.state.update(available=True, latest="3.22.0", ready=str(READY) if ready else "")
    return u


def tick(u, sec=0.0):
    clock[0] += sec
    return u.auto_tick()


READY = BASE / "ready.exe"
READY.write_bytes(b"MZ")
try:
    # ---- the download goes by itself, once — not every few seconds
    u = fresh(ready=False)
    a = tick(u)
    check("download: starts by itself", u.calls["download"] == 1 and a["phase"] == "download", a)
    tick(u, 2)
    check("download: once while it runs", u.calls["download"] == 1)
    u.state["downloading"] = False
    u.state["error"] = "Нет связи с сервером обновлений"
    tick(u, 60)
    check("download: a failed one is not retried at once", u.calls["download"] == 1)
    tick(u, updates.AUTO_DL_RETRY_S)
    check("download: …but after a while", u.calls["download"] == 2)

    # ---- right after the program opened: the warning, then the install, the program opens as it was
    u = fresh(started_ago=40)
    a = tick(u)
    check("start: a minute's warning", a["phase"] == "countdown" and a["reason"] == "start" and a["left"] == int(updates.COUNTDOWN_S), a)
    a = tick(u, 30)
    check("start: the seconds go down", a["phase"] == "countdown" and a["left"] == int(updates.COUNTDOWN_S) - 30, a)
    idle[0] = 0.0  # someone signs in right after the start: the program has only just opened — it goes on
    a = tick(u, updates.COUNTDOWN_S - 30)
    check("start: installs after the minute", u.calls["install"] == [["--minimized"]] and a["phase"] == "installing", (u.calls, a))
    check("start: the attempt is counted on the disk", updates.auto_tries("3.22.0") == 1)
    a = tick(u, 5)
    check("start: no second install while installing", len(u.calls["install"]) == 1 and a["phase"] == "installing", a)

    # ---- the update came during the working day: it waits for a quiet spell
    u = fresh(started_ago=3 * 3600)
    idle[0] = 60
    a = tick(u)
    check("day: waits while the computer is used", a["phase"] == "wait" and not u.calls["install"], a)
    idle[0] = 14 * 60
    check("day: 14 quiet minutes are not 15", tick(u, 2)["phase"] == "wait")
    idle[0] = 15 * 60
    a = tick(u, 2)
    check("day: 15 quiet minutes — the warning", a["phase"] == "countdown" and a["reason"] == "idle", a)
    idle[0] += 10
    a = tick(u, 10)
    check("day: nobody came — still counting", a["phase"] == "countdown", a)
    idle[0] = 1  # the doctor moved the mouse
    a = tick(u, 2)
    check("day: someone came back — not now", a["phase"] == "wait" and not u.calls["install"], a)
    idle[0] = 16 * 60
    check("day: not again at once after the return", tick(u, 2)["phase"] == "wait")
    a = tick(u, 15 * 60)
    check("day: the next quiet spell — the warning again", a["phase"] == "countdown", a)
    idle[0] += updates.COUNTDOWN_S
    a = tick(u, updates.COUNTDOWN_S)
    check("day: installs when nobody came", u.calls["install"] == [["--minimized"]] and a["phase"] == "installing", (u.calls, a))

    # ---- an edited dialog of the program's window: never over it
    u = fresh(started_ago=40)
    u.window(True)
    a = tick(u)
    check("dialog: no warning over an edited dialog, even at the start", a["phase"] == "wait", a)
    u.window(False)
    a = tick(u, 2)
    check("dialog: closed — the start's warning comes", a["phase"] == "countdown" and a["reason"] == "start", a)
    u.window(True)
    a = tick(u, 2)
    check("dialog: opened during the warning — not now", a["phase"] == "wait" and not u.calls["install"], a)
    u.window(False)
    u2 = fresh(started_ago=3600)
    u2.window(True)
    clock[0] += updates.DIRTY_S + 1
    check("dialog: a report not repeated for minutes is forgotten (the window may be gone)", not u2.dirty())

    # ---- «Не сейчас» / «Обновить сейчас»
    u = fresh(started_ago=40)
    tick(u)
    u.auto_action("later")
    a = tick(u, 2)
    check("later: the warning is gone", a["phase"] == "wait" and not u.calls["install"], a)
    idle[0] = 20 * 60
    check("later: not in a moment, even with the computer quiet", tick(u, 60)["phase"] == "wait")
    check("later: the next quiet spell", tick(u, 15 * 60)["phase"] == "countdown")
    idle[0] = 0  # the click on «Обновить сейчас» is a use of the computer — it still installs
    u.auto_action("now")
    check("now: installs at once", u.calls["install"] == [["--minimized"]], u.calls)

    # ---- the setting off: as before 3.21
    updates.save_auto_conf(d, {"auto": False})
    u = fresh(started_ago=40, ready=False)
    a = tick(u)
    check("off: nothing by itself", a["phase"] == "" and a["on"] is False and not u.calls["download"], a)
    u.state["ready"] = str(READY)
    check("off: a downloaded update waits for «Обновить»", tick(u, 120)["phase"] == "" and not u.calls["install"])
    updates.save_auto_conf(d, {"auto": True})
    u.conf(fresh=True)
    check("on again (another computer turned it on): within seconds", tick(u, 2)["on"] is True)

    # ---- it did not take three times: «Обновить» by the director
    u = fresh(started_ago=40)
    updates._auto_tried("3.21.0")  # left from before this version was installed
    for _ in range(updates.AUTO_TRIES):
        updates._auto_tried("3.23.0")
    u.state["latest"] = "3.23.0"
    a = tick(u)
    check("failed: no fourth install by itself", a["phase"] == "failed" and not u.calls["install"], a)
    check("tries of versions already installed are forgotten",
          json.loads(updates._tries_file().read_text(encoding="utf-8")) == {"3.23.0": updates.AUTO_TRIES})

    # ---- a run from the sources never installs, nor downloads by itself
    updates.can_install = lambda: False
    u = fresh(started_ago=40, ready=False)
    a = tick(u)
    check("sources: nothing", a["phase"] == "" and a["can"] is False and not u.calls["download"], a)
    updates.can_install = lambda: True

    # ---- no new version
    u = fresh(started_ago=40)
    u.state["available"] = False
    check("no update: nothing", tick(u)["phase"] == "")
finally:
    updates.time.time = real_time
    for k, v in real.items():
        setattr(updates, k, v)

# ======================================================================= the install passes how the program opens again
started = []
real_popen = updates.subprocess.Popen
updates.subprocess.Popen = lambda args, **kw: started.append(args)
os.environ["DD_UPDATE_RUN"] = "1"
try:
    u = updates.Updater()
    exe = updates.updates_dir() / "DentalDesk-3.22.0.exe"
    exe.write_bytes(b"MZ installer")
    u._doc = {"version": "3.22.0", "sha256": updates._sha256(exe)}
    u.state.update(ready=str(exe), mode="full")
    u.install(["--minimized"])
    check("installer: started with «--minimized»", started == [[str(exe), "--minimized"]], started)
    started.clear()
    u.state["installing"] = False
    u.install()
    check("installer: «Обновить» — no arguments, as before", started == [[str(exe)]], started)
finally:
    updates.subprocess.Popen = real_popen
    os.environ.pop("DD_UPDATE_RUN", None)
check("can_install: a run from the sources cannot replace itself", updates.can_install() is bool(getattr(sys, "frozen", False)))
check("idle time can be told on Windows", os.name != "nt" or isinstance(updates.idle_seconds(), float), updates.idle_seconds())
check("a window that is not there: the program opens as usual", updates._relaunch_args() in ([], ["--minimized"]))

# ======================================================================= the worker ticks between the checks
src = (ROOT / "app" / "updates.py").read_text(encoding="utf-8")
w = src[src.index("class UpdateWorker"):]
check("worker: auto_tick every few seconds, the check once a minute", "UPDATER.auto_tick()" in w and "next_check" in w
      and "time.sleep(min(TICK_S" in w)
check("helper and installer get the arguments", '"args": list(args)' in src and "[path, *args]" in src)
m = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
check("start_platform gives the updater the database", "updates.UPDATER.db = db" in m)

# ======================================================================= the window
UI = ROOT / "app" / "ui"
js = (UI / "platform.js").read_text(encoding="utf-8")
check("ui: the setting in «Обновления программы»", 'id="upAuto"' in js and "Устанавливать обновления сами" in js
      and 'id="upIdle"' in js and "api.update_auto_save(" in js)
check("ui: only «Настройки» change it, others are told who can", 'setOk = can("settings")' in js and "Изменить может директор." in js)
check("ui: a doctor reads when it updates by itself",
      "установится сама, когда компьютером ${a.idle_min} минут никто не пользуется, или при следующем запуске программы" in js)
check("ui: the warning with «Обновить сейчас» and «Не сейчас»", 'id="updNow"' in js and 'id="updLater"' in js
      and 'api.update_auto("now")' in js and 'api.update_auto("later")' in js and "Через <b id=\"updLeft\">" in js)
check("ui: the warning only in this computer's window", 'cd = auto && a.phase === "countdown" && updLocal()' in js)
check("ui: an edited dialog is reported", 'api.update_auto(d ? "dirty" : "clean")' in js and "b._dirty" in js)
check("ui: without the setting the 3.20.2 text stays",
      "обновить может директор: меню с именем → «Сменить сотрудника», вход директора, «Обновить»" in js)
check("ui: «failed» falls back to «Обновить»", 'u.auto.phase !== "failed"' in js and "не установилась сама" in js)
css = (UI / "styles-platform.css").read_text(encoding="utf-8")
check("ui: styles of the setting", ".upd-auto{" in css and ".upd-idle{" in css)

print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("FAIL:", f)
sys.exit(1 if FAIL else 0)
