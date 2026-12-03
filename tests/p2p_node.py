"""One clinic computer for tests/test_p2p.py: its own data folder, its own server and clinic-network node.

    python tests/p2p_node.py <data dir> <port>

Reads Python snippets (one JSON line each: {"code": "..."}) from stdin, runs them with `db`, `api`, `auth`, `p2p`,
`node` at hand and answers one JSON line: {"ok": true, "r": <value of `r`>} or {"ok": false, "error": "..."}."""
import json
import os
import sys
import traceback
from pathlib import Path

data, port = sys.argv[1], int(sys.argv[2])
os.environ["LOCALAPPDATA"] = data
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import auth as authm  # noqa: E402
import config  # noqa: E402
import p2p  # noqa: E402
import replica  # noqa: E402
import server  # noqa: E402
from db import DB  # noqa: E402
from main import Api  # noqa: E402
from server import ClinicServer  # noqa: E402

# The computers of a test live in a Wi-Fi of their own: «who is there?» goes only to the UDP ports of this test's
# computers (DD_DISCOVERY_PORTS), never to the standard 8766, where the program installed on this laptop (or on
# another computer of the network) answers with its real clinic. Without this, test_p2p's «nobody found yet» failed
# whenever that program was running, and the clinic it found could come first in B's list.
_TEST_NET = sorted({int(x) for x in os.environ.get("DD_DISCOVERY_PORTS", "").split(",") if x.strip().isdigit()})
if _TEST_NET:
    server.discovery_ports = lambda own: sorted({own + 1, *_TEST_NET})

config.save_settings({"port": port})


class W:
    def status(self): return {"running": False}
    def trigger(self): pass


db = DB()
api = Api(db, W())
srv = ClinicServer(api, db, port=port).start()
auth = srv.auth
node = p2p.Node(db, port)
node.full_rounds = 0  # finished full rounds: a test waits for the next one instead of sleeping INTERVAL
_round = node.round


def _counted(full):
    _round(full)
    if full:
        node.full_rounds += 1


node.round = _counted
node.start()
ns = {"db": db, "api": api, "auth": auth, "p2p": p2p, "node": node, "config": config, "replica": replica, "authm": authm,
      "srv": srv}
print(json.dumps({"ready": True, "node": config.node_id()}), flush=True)
for line in sys.stdin:
    try:
        ns["r"] = None
        exec(json.loads(line)["code"], ns)  # noqa: S102 — test harness
        print(json.dumps({"ok": True, "r": ns.get("r")}, ensure_ascii=False, default=str), flush=True)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}", "tb": traceback.format_exc()[-1500:]},
                         ensure_ascii=False), flush=True)
