"""3.21.1: «Сделать этот компьютер основным» right in the banner at the top while the main computer is out of reach.

Checked: the banner of a follower whose main computer is out of reach has the button for the director (the same question
and the same right «settings» as «Обмен с Dentist Plus ведёт этот компьютер» in Settings), the others read the text only;
a main computer seen only through the cloud keeps the button with what it costs — the second login throws that
computer out of Dentist Plus; the banner goes when the main computer is back or the role moved; the follower takes the
data right away when the main computer is back (not a minute later), and a main computer in sight does not make it sync
every few seconds."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import auth  # noqa: E402
import db as dbm  # noqa: E402
import dp_main  # noqa: E402
import sync  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {str(info)[:400]}")


js = (ROOT / "app" / "ui" / "app.js").read_text(encoding="utf-8")

# ------------------------------------------------------------------ the wiring
rs = js[js.index("async function refreshStatus("):js.index("$(\"#syncBtn\").disabled", js.index("async function refreshStatus("))]
check("the banner shows while the main computer is out of reach, even before the first error",
      "} else if (st.last_error || dpMainOff(st)) {" in rs)
check("the banner of a follower has the button (or the text) only while its main computer is out of reach",
      "+ (mainOff ? dpClaimBanner(st.dp_main, netOnly) : \"\")" in rs)
check("the button works however often the status redraws the banner",
      '$("#banner").addEventListener("click", e => {' in js and 'e.target.closest("#dpBannerClaim")' in js
      and "dpClaim(S.status.dp_main)" in js)
lm = js[js.index("async function loadDpMain("):js.index("$$('input[name=\"tmode\"]')")]
check("the button in Settings asks the same question", 'b.onclick = () => dpClaim(m);' in lm)
dc = js[js.index("async function dpClaim("):js.index("$(\"#banner\").addEventListener")]
check("one question for both: «Перенести обмен с Dentist Plus на этот компьютер?», then dp_main_claim",
      'ask("Перенести обмен с Dentist Plus на этот компьютер?"' in dc and "await api.dp_main_claim()" in dc)
check("the question names the cost when the main computer is seen through the cloud",
      "Второй вход тем же логином выкинет «${m.name}» из Dentist Plus" in dc)
check("the server keeps the right: «settings» and the director", auth.METHOD_PERMS.get("dp_main_claim") == "settings"
      and "self._director(" in (ROOT / "app" / "main.py").read_text(encoding="utf-8").split("def dp_main_claim(")[1][:300])

# ------------------------------------------------------------------ the banner itself, in node
node = shutil.which("node")
fns = js[js.index("function dpMainOff("):js.index("async function dpClaim(")]
if node:
    probe = Path(tempfile.mkdtemp()) / "probe.js"
    probe.write_text("""
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"})[c]);
var ME = null;
const can = p => !!(ME && ME.perms.includes(p));
%s
const off = {role: "follower", name: "Administrator", online: false};
const out = {};
ME = {role: "director", perms: ["settings", "schedule_view"]};
out.dir = dpClaimBanner(off, false); out.dirNet = dpClaimBanner(off, true);
ME = {role: "doctor", perms: ["schedule_view"]};
out.doc = dpClaimBanner(off, false); out.docNet = dpClaimBanner(off, true);
ME = {role: "admin", perms: ["settings"]};
out.admin = dpClaimBanner(off, false);
out.offline = dpMainOff({dp_main: off});
out.back = dpMainOff({dp_main: {...off, online: true}});
out.moved = dpMainOff({dp_main: {...off, role: "main", online: null}});
out.solo = dpMainOff({dp_main: {role: "solo"}}) || dpMainOff({});
console.log(JSON.stringify(out));
""" % fns, encoding="utf-8")
    r = subprocess.run([node, str(probe)], capture_output=True, text=True, encoding="utf-8")
    try:
        o = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        o = {}
        FAIL.append(f"node probe failed: {r.stderr[-400:]}")
    if o:
        btn = 'id="dpBannerClaim"'
        check("the director gets «Сделать этот компьютер основным»", btn in o["dir"]
              and ">Сделать этот компьютер основным</button>" in o["dir"] and "выкинет" not in o["dir"], o["dir"])
        check("…and, when the main computer is seen through the cloud, what the second login does", btn in o["dirNet"]
              and "второй вход выкинет «Administrator» из Dentist Plus" in o["dirNet"], o["dirNet"])
        check("someone without the right reads the text only", btn not in o["doc"] and btn not in o["docNet"]
              and "может директор" in o["doc"] and "выкинет" in o["docNet"], o)
        check("«settings» without being the director: text only (the server says the same)", btn not in o["admin"], o["admin"])
        check("the banner is there while the main computer is out of reach", o["offline"] is True)
        check("…and goes when it is back, when the role moved here or with no clinic network",
              o["back"] is False and o["moved"] is False and o["solo"] is False, o)
else:
    print("node not found — the banner probe skipped")

# ------------------------------------------------------------------ the main computer is back: its data right away
db = dbm.DB()
calls = []
seen = {"v": False}


class Worker(sync.SyncWorker):
    def sync_once(self, s=None):
        calls.append(time.time())
        self.follower = True
        self._set(last_error="" if seen["v"] else "Основной компьютер «Administrator» недоступен")
        return True


real = dp_main.main_visible
dp_main.main_visible = lambda d: seen["v"]
w = Worker(db)
w.start()
t0 = time.time()
while not calls and time.time() - t0 < 10:
    time.sleep(0.1)
check("the follower synced (the main computer out of reach)", len(calls) == 1, calls)
time.sleep(1)
seen["v"] = True  # the main computer is in the clinic network again
while len(calls) < 2 and time.time() - t0 < 20:
    time.sleep(0.1)
check("the main computer is back: the follower takes its data within seconds, not a minute",
      len(calls) == 2 and calls[1] - calls[0] < 8, [round(c - t0, 1) for c in calls])
time.sleep(7)
check("a main computer in sight does not make the follower sync every few seconds", len(calls) == 2,
      [round(c - t0, 1) for c in calls])
w.stop_flag = True
w.wake.set()
dp_main.main_visible = real

print(f"OK: {OK[0]}, FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
