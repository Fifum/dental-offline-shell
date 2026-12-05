"""3.19.3: the demo is a sandbox — what was made in it goes when the program leaves it, and what the clinic had before comes
back.

Before 3.19.3 leaving the demo (Настройки → «Демо-режим» off, or joining a clinic network) removed only the demo's own rows
(ids `demo_…`). A request for materials, a write-off, a receipt, equipment or anything else made by hand in the demo stayed in
the real program; and the stock and the equipment are never wiped (they cannot come back from Dentist Plus).

Now:
 * `begin` — when the program goes into the demo (and at a start in the demo without a copy: a program just installed, or
   updated while in the demo) the rows of the clinic's own tables (SANDBOX: the stock, the equipment, CRM, money, lab orders… —
   every replicated table except accounts and positions, templates, the price list, settings and the journal) are copied into
   `<db>-before-demo.db` next to the database;
 * `end` — when it leaves the demo, each of those tables becomes again what the copy holds: rows made in the demo are deleted,
   rows changed or deleted in the demo come back. These are ordinary changes of this computer (replicated), so the cloud of the
   stock and the other computers get them too. Then `leftovers` removes what still points at the demo (`demo_…` materials and
   equipment): rows of a copy made in the middle of a demo;
 * `once` — a computer that left the demo with an older version loses those leftovers once: requests, write-offs waiting for
   approval, orders and visit write-offs whose every line is a demo material, and their documents; lots, moves and documents of
   demo materials; documents of receipts, write-offs and transfers left without a single move (only on a computer that had the
   demo stock, only documents made on it); the requests, moves, plans and documents of demo equipment; their photos that
   nothing real shows. Equipment made by hand never goes by itself: nothing tells it from real equipment.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import time
from pathlib import Path

import config
import replica

log = logging.getLogger("demo")

# replicated tables whose rows made in the demo stay: accounts and positions, document templates, the price list (the demo's own
# services go by their source in DB.wipe), settings, the journal of actions
KEEP = {"users", "staff_roles", "templates", "services", "audit", "stock_settings", "crm_settings", "plan_settings",
        "staff_settings", "dp_settings", "update_settings", "report_settings"}
# emptied by DB.wipe() on the way in and out anyway: the copy of Dentist Plus and what was already sent there
WIPED = {"patients", "patient_edits", "local_visits", "records", "documents", "invoices", "payments", "notes"}
SANDBOX = [t.name for t in replica.TABLES if t.name not in KEEP | WIPED]
FLAG = "demo_keep"        # db_flags: when the copy was made (the copy says the same, so a stray file is never used)
ONCE = "demo_leftovers"   # db_flags: the leftovers of an older version are gone
ONCE_VER = "3.19.3"
SCHEMA = "demo_keep"
STOCK_OWNER = "_stock"    # files.STOCK_OWNER: the «patient» of the photos of materials and equipment
DOC_KINDS = ("receipt", "writeoff", "transfer")  # documents that always have moves (a count without differences has none)


def keep_path(db) -> Path | None:
    p = str(getattr(db, "path", "") or "")
    if not p or p == ":memory:" or p.startswith("file:"):
        return None
    p = Path(p)
    return p.with_name(p.stem + "-before-demo.db")


def _flag(db, k=FLAG) -> str:
    with db._lock:
        r = db.conn.execute("SELECT v FROM db_flags WHERE k=?", (k,)).fetchone()
        return r[0] if r else ""


def _set_flag(db, k, v):
    with db.tx() as c:
        if v:
            c.execute("INSERT OR REPLACE INTO db_flags(k, v) VALUES(?, ?)", (k, v))
        else:
            c.execute("DELETE FROM db_flags WHERE k=?", (k,))


def _tables(conn, schema="main") -> set:
    return {r[0] for r in conn.execute(f"SELECT name FROM {schema}.sqlite_master WHERE type='table'")}


def _cols(conn, t, schema="main") -> list:
    return [r[1] for r in conn.execute(f'PRAGMA {schema}.table_info("{t}")')]


def _pk(conn, t, schema="main") -> list:
    info = [r for r in conn.execute(f'PRAGMA {schema}.table_info("{t}")') if r[5]]
    return [r[1] for r in sorted(info, key=lambda r: r[5])]


def _q(c):
    return '"' + c.replace('"', '""') + '"'


def _drop_file(path: Path):
    for p in (path, path.with_name(path.name + "-journal"), path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        try:
            p.unlink(missing_ok=True)
        except OSError as e:
            log.warning("cannot delete %s: %s", p, e)


def _commit_open(db):
    if db.conn.in_transaction:  # ATTACH is refused inside a transaction
        db.conn.commit()


def active(db) -> bool:
    path = keep_path(db)
    return bool(path and _flag(db) and path.exists())


# ------------------------------------------------------------------ the copy --
def begin(db, late=False) -> bool:
    """The copy of the clinic's own tables before the demo. `late` — made at a start in the demo (the demo began before this
    version, or the program was just installed and starts in the demo)."""
    path = keep_path(db)
    if path is None:
        return False
    at = time.strftime("%Y-%m-%d %H:%M:%S") + f".{int(time.time() * 1000) % 1000:03d}"
    with db._lock:
        _commit_open(db)
        _drop_file(path)
        db.conn.execute(f"ATTACH DATABASE ? AS {SCHEMA}", (str(path),))
        try:
            have = _tables(db.conn)
            saved = [t for t in SANDBOX if t in have]
            db.conn.execute("BEGIN")
            try:
                for t in saved:
                    db.conn.execute(f"CREATE TABLE {SCHEMA}.{_q(t)} AS SELECT * FROM main.{_q(t)}")
                    pk = _pk(db.conn, t)
                    if pk:
                        db.conn.execute(f"CREATE INDEX {SCHEMA}.{_q('ix_' + t)} ON {_q(t)}({', '.join(_q(c) for c in pk)})")
                db.conn.execute(f"CREATE TABLE {SCHEMA}.info(k TEXT PRIMARY KEY, v TEXT)")
                db.conn.executemany(f"INSERT INTO {SCHEMA}.info(k, v) VALUES(?, ?)", [
                    ("at", at), ("tables", json.dumps(saved)), ("all", json.dumps(sorted(have))), ("late", "1" if late else ""),
                    ("version", config.VERSION)])
                db.conn.execute("INSERT OR REPLACE INTO main.db_flags(k, v) VALUES(?, ?)", (FLAG, at))
                db.conn.execute("COMMIT")
            except Exception:
                db.conn.execute("ROLLBACK")
                raise
        finally:
            db.conn.execute(f"DETACH DATABASE {SCHEMA}")
    log.info("demo: the clinic's tables are kept (%s, %s)", path.name, "late" if late else "on the way in")
    return True


def forget(db):
    """A copy that is of no use any more (the program is not in the demo): never applied later over real work."""
    path = keep_path(db)
    if _flag(db):
        _set_flag(db, FLAG, "")
        log.info("demo: the copy made before the demo is forgotten")
    if path and path.exists():
        _drop_file(path)


def _restore(conn, t) -> tuple:
    """Table `t` as the copy holds it. Rows that are the same stay untouched (no new versions for them)."""
    have = set(_cols(conn, t, SCHEMA))
    cols = [c for c in _cols(conn, t) if c in have]
    if not cols:
        return 0, 0, [], []
    pk = [c for c in _pk(conn, t) if c in cols] or cols
    same_key = " AND ".join(f"k.{_q(c)} IS m.{_q(c)}" for c in pk)
    same_row = " AND ".join(f"k.{_q(c)} IS m.{_q(c)}" for c in pk + [c for c in cols if c not in pk])
    gone, back = [], []
    if t == "patient_files" and {"id", "patient_id"} <= set(cols):
        gone = [tuple(r) for r in conn.execute(f"""SELECT m.id, m.patient_id FROM main.{_q(t)} m
                                                   WHERE NOT EXISTS (SELECT 1 FROM {SCHEMA}.{_q(t)} k WHERE {same_key})""")]
        live = " AND COALESCE(k.deleted, 0)=0" if "deleted" in cols else ""
        back = [tuple(r) for r in conn.execute(f"""SELECT k.id, k.patient_id FROM {SCHEMA}.{_q(t)} k
                                                   WHERE NOT EXISTS (SELECT 1 FROM main.{_q(t)} m WHERE {same_row}){live}""")]
    deleted = conn.execute(f"""DELETE FROM main.{_q(t)} WHERE rowid IN (SELECT m.rowid FROM main.{_q(t)} m
                               WHERE NOT EXISTS (SELECT 1 FROM {SCHEMA}.{_q(t)} k WHERE {same_key}))""").rowcount
    names = ", ".join(_q(c) for c in cols)
    restored = conn.execute(f"""INSERT OR REPLACE INTO main.{_q(t)}({names}) SELECT {', '.join('k.' + _q(c) for c in cols)}
                                FROM {SCHEMA}.{_q(t)} k WHERE NOT EXISTS (SELECT 1 FROM main.{_q(t)} m WHERE {same_row})""").rowcount
    return deleted, restored, gone, back


def _apply_copy(db, path, flag) -> dict:
    out = {"deleted": 0, "restored": 0, "gone": [], "back": []}
    with db._lock:
        _commit_open(db)
        db.conn.execute(f"ATTACH DATABASE ? AS {SCHEMA}", (str(path),))
        try:
            info = {k: v for k, v in db.conn.execute(f"SELECT k, v FROM {SCHEMA}.info")}
            if info.get("at") != flag:
                log.warning("demo: %s is not the copy of this database (%s, %s): not used", path.name, info.get("at"), flag)
                return out
            saved, before = set(json.loads(info.get("tables") or "[]")), set(json.loads(info.get("all") or "[]"))
            kept, have = _tables(db.conn, SCHEMA), _tables(db.conn)
            db.conn.execute("BEGIN")
            try:
                # 3.22: the transfers of cash refuse a change or a deletion (cash_transfer.GUARDS) — but what was made in the demo goes
                db.conn.execute("INSERT OR REPLACE INTO main.db_flags(k, v) VALUES('ct_unguard', '1')")
                for t in SANDBOX:
                    if t not in have:
                        continue
                    if t in saved and t in kept:
                        d, r, gone, back = _restore(db.conn, t)
                        out["deleted"] += d
                        out["restored"] += r
                        out["gone"] += gone
                        out["back"] += back
                    elif t not in before:  # its module started in the demo: every row of it is the demo's
                        if t == "patient_files":
                            out["gone"] += [tuple(r) for r in db.conn.execute("SELECT id, patient_id FROM patient_files")]
                        out["deleted"] += db.conn.execute(f"DELETE FROM main.{_q(t)}").rowcount
                    # else: a table the version that made the copy did not keep — left as it is
                db.conn.execute("DELETE FROM main.db_flags WHERE k='ct_unguard'")
                db.conn.execute("COMMIT")
            except Exception:
                db.conn.execute("ROLLBACK")
                raise
        finally:
            db.conn.execute(f"DETACH DATABASE {SCHEMA}")
    return out


def end(db) -> dict:
    """Leaving the demo: the clinic's own tables as they were before it, then what still points at the demo. Call it after
    DB.wipe(). Never stops the switch: a broken copy only leaves the demo's own rows to `leftovers`."""
    path, flag = keep_path(db), _flag(db)
    out = {"deleted": 0, "restored": 0, "gone": [], "back": []}
    if path and flag and path.exists():
        try:
            out = _apply_copy(db, path, flag)
        except Exception:  # noqa: BLE001 — the switch goes on; the demo's own rows still go below
            log.exception("demo: the copy %s cannot be used", path.name)
    try:
        out["leftovers"] = leftovers(db)
    except Exception:  # noqa: BLE001
        log.exception("demo: leftovers")
        out["leftovers"] = {}
    forget(db)
    _move_files(out["gone"])
    _move_files(out["back"], back=True)
    log.info("demo left: %s rows of the demo deleted, %s rows of the clinic back, leftovers %s",
             out["deleted"], out["restored"], out["leftovers"])
    return {k: v for k, v in out.items() if k not in ("gone", "back")}


# --------------------------------------------------------------- the leftovers --
def _demo(v) -> bool:
    return str(v or "").startswith("demo_")


def _all_demo(lines) -> bool:
    """Every line names a demo material (and there is at least one line). `lines` — JSON: a list, or a form with «lines»."""
    try:
        items = json.loads(lines) if isinstance(lines, str) else lines
    except ValueError:
        return False
    if isinstance(items, dict):
        items = items.get("lines")
    return isinstance(items, list) and bool(items) and all(isinstance(x, dict) and _demo(x.get("material_id")) for x in items)


def _had_demo_stock(c, have) -> bool:
    """The demo stock was on this computer: its lots, materials or the marks of their rows are still here."""
    qs = [f"SELECT 1 FROM {t} WHERE substr({col},1,5)='demo_'" for t, col in
          (("stock_lots", "material_id"), ("stock_moves", "material_id"), ("materials", "id"), ("stock_docs", "id")) if t in have]
    qs += [f"""SELECT 1 FROM {t} WHERE tbl IN ('materials', 'stock_docs', 'suppliers', 'equipment')
               AND substr(k,1,7)='["demo_'""" for t in ("sync_rows", "sync_dirty") if t in have]
    return any(c.execute(q + " LIMIT 1").fetchone() for q in qs)


def _made_here(c, have, tbl, rid, node) -> bool:
    """Not a row another computer sent (it may still wait for its moves): no version, or a version of this computer."""
    if "sync_rows" not in have:
        return True
    r = c.execute("SELECT ver FROM sync_rows WHERE tbl=? AND k=?", (tbl, replica.ks([rid]))).fetchone()
    return r is None or not r[0] or replica.ver_device(r[0]) == node


def _in(ids) -> tuple:
    ids = list(ids)
    return ",".join("?" * len(ids)), ids


def leftovers(db, orphans=False) -> dict:
    """Rows that point at the demo's materials and equipment (never real ones: `demo_…` ids exist only in the demo).
    `orphans` — also documents of receipts / write-offs / transfers without a single move (see the module's text). Ordinary
    changes of this computer: the cloud of the stock and the other computers delete them too. Returns {table: rows}."""
    out = {}
    node = config.node_id() if orphans else ""
    photos, gone_files = set(), []
    with db.tx() as c:
        have = _tables(c)

        def run(t, where, args=()):
            if t not in have:
                return
            try:
                n = c.execute(f"DELETE FROM {t} WHERE {where}", args).rowcount
            except sqlite3.OperationalError as e:  # a column of a newer version is not there yet
                log.info("demo leftovers %s: %s", t, e)
                return
            if n:
                out[t] = out.get(t, 0) + n

        def col(sql, t):
            if t not in have:
                return []
            try:
                return [r[0] for r in c.execute(sql)]
            except sqlite3.OperationalError as e:
                log.info("demo leftovers %s: %s", t, e)
                return []

        def by_id(t, ids):
            ids = [i for i in dict.fromkeys(ids) if i]
            for i in range(0, len(ids), 500):
                marks, chunk = _in(ids[i:i + 500])
                run(t, f"id IN ({marks})", chunk)

        had_demo = orphans and _had_demo_stock(c, have)
        photos |= set(col("SELECT photo_id FROM materials WHERE substr(id,1,5)='demo_'", "materials"))
        photos |= set(col("SELECT file_id FROM material_docs WHERE substr(material_id,1,5)='demo_'", "material_docs"))
        photos |= set(col("SELECT photo_id FROM equipment WHERE substr(id,1,5)='demo_'", "equipment"))
        photos |= set(col("SELECT file_id FROM equipment_docs WHERE substr(equipment_id,1,5)='demo_'", "equipment_docs"))
        # documents whose every move is of a demo material (a receipt or a write-off of the demo stock made by hand)
        docs = col("""SELECT doc_id FROM stock_moves WHERE COALESCE(doc_id,'')<>'' GROUP BY doc_id
                      HAVING SUM(substr(COALESCE(material_id,''),1,5)<>'demo_')=0""", "stock_moves")
        # requests of the cabinets, write-offs waiting for approval, orders to suppliers, write-offs by visits; their documents
        # (an approved write-off «A-AP-…», what was issued for a request) go with them unless a real material moved by them
        linked = []
        for t, field, doc in (("stock_requests", "lines", "doc_ids"), ("stock_approvals", "payload", "doc_id"),
                              ("stock_orders", "lines", "doc_ids"), ("stock_visit_use", "lines", "doc_id")):
            if t not in have:
                continue
            cols = set(_cols(c, t))
            rows = c.execute(f"SELECT id, {field}, {doc if doc in cols else 'NULL'} FROM {t}").fetchall()
            gone = [r for r in rows if _all_demo(r[1])]
            by_id(t, [r[0] for r in gone])
            for r in gone:
                try:
                    v = json.loads(r[2]) if doc == "doc_ids" and r[2] else r[2]
                except ValueError:
                    v = None
                linked += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x]
        if "stock_moves" in have:
            docs += [x for x in linked if not c.execute("""SELECT 1 FROM stock_moves WHERE doc_id=?
                                                           AND substr(COALESCE(material_id,''),1,5)<>'demo_' LIMIT 1""", (x,)).fetchone()]
        if had_demo and "stock_docs" in have and "stock_moves" in have:
            marks, kinds = _in(DOC_KINDS)
            for (rid,) in c.execute(f"""SELECT id FROM stock_docs d WHERE kind IN ({marks})
                                        AND NOT EXISTS (SELECT 1 FROM stock_moves m WHERE m.doc_id=d.id)""", kinds).fetchall():
                if _made_here(c, have, "stock_docs", rid, node):
                    docs.append(rid)
        run("stock_lots", "substr(material_id,1,5)='demo_'")
        run("stock_moves", "substr(material_id,1,5)='demo_'")
        by_id("stock_docs", docs)
        run("stock_docs", "substr(id,1,5)='demo_'")
        run("service_materials", "substr(service_id,1,5)='demo_' OR substr(material_id,1,5)='demo_'")
        run("service_costs", "substr(service_id,1,5)='demo_'")
        run("material_docs", "substr(material_id,1,5)='demo_'")
        run("material_analogs", "substr(a,1,5)='demo_' OR substr(b,1,5)='demo_'")
        run("materials", "substr(id,1,5)='demo_'")
        run("suppliers", "substr(id,1,5)='demo_'")
        for t in ("equipment_events", "equipment_docs", "equipment_moves", "equipment_requests", "equipment_plans",
                  "instrument_moves"):  # 3.33
            run(t, "substr(equipment_id,1,5)='demo_'")
        run("steril_cycles", "substr(id,1,5)='demo_'")  # 3.33: the demo's cycle of the sets
        run("stock_locations", "substr(id,1,5)='demo_' AND id NOT IN (SELECT COALESCE(location_id,'') FROM equipment "
                               "WHERE substr(id,1,5)<>'demo_') AND id NOT IN (SELECT COALESCE(location_id,'') FROM stock_moves "
                               "WHERE substr(COALESCE(material_id,''),1,5)<>'demo_')")
        run("equipment_purchases", "substr(COALESCE(replace_id,''),1,5)='demo_'")
        run("equipment", "substr(id,1,5)='demo_'")
        # the demo's money, shifts, plans and CRM (as DB.wipe has them)
        run("expenses", "substr(id,1,5)='demo_'")
        run("work_shifts", "user_name='Демо'")
        run("salary_schemes", "person IN ('d:11','d:12','d:13','d:14','d:15')")
        run("kpi_targets", "user_name='Демо'")
        run("crm_leads", "created_by='Демо'")
        run("crm_tasks", "created_by='Демо'")
        photos.discard(None)
        photos.discard("")
        for t, field in (("materials", "photo_id"), ("equipment", "photo_id"), ("material_docs", "file_id"),
                         ("equipment_docs", "file_id")):  # a photo something real still shows stays
            photos -= set(col(f"SELECT {field} FROM {t} WHERE {field} IS NOT NULL", t))
        if photos and "patient_files" in have:
            ids = list(photos)
            for i in range(0, len(ids), 500):
                marks, chunk = _in(ids[i:i + 500])
                gone_files += [tuple(r) for r in c.execute(
                    f"SELECT id, patient_id FROM patient_files WHERE patient_id=? AND id IN ({marks})", [STOCK_OWNER, *chunk])]
                run("patient_files", f"patient_id=? AND id IN ({marks})", [STOCK_OWNER, *chunk])
    _move_files(gone_files)
    return out


def once(db):
    """The leftovers of a demo left with an older version, once (the program is not in the demo). Never stops the start."""
    if _flag(db, ONCE) == ONCE_VER:
        return None
    try:
        out = leftovers(db, orphans=True)
    except Exception:  # noqa: BLE001
        log.exception("demo leftovers")
        return None
    _set_flag(db, ONCE, ONCE_VER)
    if out:
        log.info("demo leftovers of an older version removed: %s", out)
    return out


# -------------------------------------------------------------------- files --
def _move_files(rows, back=False):
    """Files of photos and X-rays that went with the demo go to files/_deleted (as files.Files.delete does); those of rows that
    came back come back from there."""
    if not rows:
        return
    root = config.data_dir() / "files"
    if not root.exists():
        return
    trash = root / "_deleted"
    for fid, pid in rows:
        if not fid or not re.fullmatch(r"[A-Za-z0-9_.-]+", str(fid)):
            continue
        pdir = root / re.sub(r"[^A-Za-z0-9_-]", "_", str(pid or ""))[:80]
        src, dst = (trash, pdir) if back else (pdir, trash)
        if not src.exists() or (back and pdir.exists() and any(pdir.glob(fid + "*"))):
            continue
        for p in list(src.glob(fid + "*")):
            try:
                dst.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(dst / p.name))
            except OSError as e:
                log.warning("cannot move %s: %s", p, e)
