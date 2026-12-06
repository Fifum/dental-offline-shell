"""3.34 «База знаний» — «скачивать по запросу»: a lesson's video that is not on this computer plays from another computer.

A computer short of disk is set (Хранение → «Скачивать по запросу», sync_state `kb_mode='demand'`, this computer only) not to
pull the lessons' videos ahead (p2p._fetch_files skips them). When someone plays one, `/media/<file>` asks the computers of the
clinic for the parts it needs — the same p2p «blob» {sha, part} that brings a big file in parts (cloud.PART, 16 MB) — writes each
into a cache file of the full size at its place and sends the range at once, so the player starts after the first part and
seeks anywhere. The next part is fetched ahead while one plays. When every part is here and the checksum matches, the file
moves into the program's files: watched once, it plays here from then on (and goes to other computers as any file).

The cache of half-watched videos keeps CACHE_MAX at most; the oldest go first.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import threading
import time
from pathlib import Path

import config
from cloud import PART, parts

log = logging.getLogger("kb_stream")

CACHE_MAX = 2 * 1024 ** 3   # the half-watched videos of this computer
FETCH_TIMEOUT = 120         # one part from another computer
_locks: dict = {}
_glock = threading.Lock()
_ahead: set = set()


def cache_dir() -> Path:
    p = config.data_dir() / "kb_cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def demand(db) -> bool:
    """This computer streams the lessons' videos instead of keeping them all."""
    try:
        return ((db.one("SELECT v FROM sync_state WHERE k='kb_mode'") or {}).get("v") or "") == "demand"
    except Exception:  # noqa: BLE001
        return False


def lesson_videos(db) -> set:
    """The file ids of every lesson's videos (any version)."""
    try:
        return {r["video_file_id"] for r in db.q("SELECT video_file_id FROM kb_versions WHERE COALESCE(video_file_id,'')<>''")}
    except Exception:  # noqa: BLE001 — a database before 3.34
        return set()


def _row(db, fid):
    import files
    r = db.one("SELECT * FROM patient_files WHERE id=? AND COALESCE(deleted,0)=0", (str(fid or ""),))
    if not r or r["patient_id"] != files.STOCK_OWNER or not r.get("sha256") or not int(r.get("size") or 0):
        return None
    return r


def _lock(fid) -> threading.Lock:
    with _glock:
        return _locks.setdefault(fid, threading.Lock())


def _paths(fid) -> tuple:
    d = cache_dir()
    return d / f"{fid}.bin", d / f"{fid}.json"


def _meta(fid) -> dict:
    try:
        m = json.loads(_paths(fid)[1].read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _meta_save(fid, m):
    p = _paths(fid)[1]
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(m), encoding="utf-8")
    os.replace(tmp, p)


def peers() -> list:
    """The addresses of the computers of the clinic seen now."""
    try:
        import p2p
        node = p2p.NODE
        return [f"http://{p['ip']}:{p['port']}" for p in (node.live_list() if node else []) if p.get("ip") and p.get("port")]
    except Exception:  # noqa: BLE001
        return []


def available(db, fid) -> bool:
    """Can this video play here now: a part of it is cached, or another computer of the clinic is seen."""
    r = _row(db, fid)
    if not r:
        return False
    m = _meta(r["id"])
    return bool(m.get("have")) and m.get("sha") == r["sha256"] or bool(peers())


def _fetch(r, i, urls) -> bytes:
    """Part `i` of the file from the first computer that has it."""
    import p2p
    last = None
    for url in urls:
        try:
            got = p2p.call(url, "blob", {"sha": r["sha256"], "part": i}, timeout=FETCH_TIMEOUT)
        except p2p.P2PError as e:
            last = e
            continue
        except Exception as e:  # noqa: BLE001 — that computer went away: the next one
            last = e
            continue
        data = base64.b64decode(got.get("data") or "")
        if "part" not in got:  # a computer before 3.33 sent the whole file
            return data[i * PART:(i + 1) * PART]
        return data
    raise LookupError(f"Ни один компьютер клиники не отдал видео ({last})" if last else
                      "Нет других компьютеров клиники в сети — видео не на этом компьютере")


def ensure(db, fid, start, end) -> bool:
    """Make bytes start…end of the video present in the cache (fetching the missing parts). False — it moved into the
    program's files meanwhile (read it there). LookupError — no computer gave it."""
    r = _row(db, fid)
    if not r:
        raise LookupError("Файл не найден")
    size = int(r["size"])
    first, last = max(0, start) // PART, min(size - 1, max(start, end)) // PART
    data_p, _ = _paths(r["id"])
    with _lock(r["id"]):
        m = _meta(r["id"])
        if m.get("sha") != r["sha256"] or m.get("size") != size or not data_p.exists():
            m = {"sha": r["sha256"], "size": size, "have": [], "at": time.time()}
            with open(data_p, "wb") as f:
                f.truncate(size)
        have = set(m.get("have") or [])
        need = [i for i in range(first, last + 1) if i not in have]
        if need:
            urls = peers()
            for i in need:
                data = _fetch(r, i, urls)
                want = min(PART, size - i * PART)
                if len(data) != want:
                    raise LookupError("Другой компьютер отдал неполную часть видео")
                with open(data_p, "r+b") as f:
                    f.seek(i * PART)
                    f.write(data)
                have.add(i)
            m["have"] = sorted(have)
        m["at"] = time.time()
        _meta_save(r["id"], m)
        whole = len(have) >= parts(size)
    if whole:
        threading.Thread(target=_complete, args=(db, r["id"]), name="kb-stream-done", daemon=True).start()
    return True


def ahead(db, fid, pos):
    """Fetch the part after the one being played, in the background (the player does not stop at the border of a part)."""
    r = _row(db, fid)
    if not r:
        return
    i = pos // PART + 1
    if i >= parts(r["size"]) or i in set(_meta(r["id"]).get("have") or []):
        return
    key = (r["id"], i)
    with _glock:
        if key in _ahead:
            return
        _ahead.add(key)

    def run():
        try:
            ensure(db, r["id"], i * PART, i * PART)
        except Exception as e:  # noqa: BLE001 — the player asks for it again when it gets there
            log.info("ahead %s/%s: %s", r["id"], i, e)
        finally:
            with _glock:
                _ahead.discard(key)
    threading.Thread(target=run, name="kb-stream-ahead", daemon=True).start()


def _complete(db, fid):
    """Every part is here: checked, the file takes its place among the program's files (then the cache entry goes)."""
    import hashlib

    import files
    from p2p import _file_path
    r = _row(db, fid)
    if not r:
        return
    data_p, meta_p = _paths(fid)
    with _lock(fid):
        if not data_p.exists():
            return
        h = hashlib.sha256()
        with open(data_p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != r["sha256"]:
            log.warning("kb video %s: checksum mismatch, the cache starts again", fid)
            data_p.unlink(missing_ok=True)
            meta_p.unlink(missing_ok=True)
            return
        dst = _file_path(r)
        dst.parent.mkdir(parents=True, exist_ok=True)
    # The player's request that fetched the last part still reads the cache file (media.serve keeps it open and asks
    # ensure() — this lock — for each part): on Windows it cannot be moved until that request ends. Try again for a minute,
    # taking the lock only for each try, so the playback is never held up; after that it moves at the next play.
    err = None
    for _ in range(120):
        with _lock(fid):
            if not data_p.exists() or _meta(fid).get("sha") != r["sha256"]:
                return  # moved by another thread, or the cache started again
            try:
                os.replace(data_p, dst)
                meta_p.unlink(missing_ok=True)
                err = None
                break
            except OSError as e:
                err = e
        time.sleep(0.5)
    if err is not None:
        log.info("kb video %s stays in the cache for now: %s", fid, err)
        return
    try:
        files.make_previews(dst, r.get("ext") or "")
    except Exception as e:  # noqa: BLE001
        log.info("previews for %s: %s", fid, e)
    log.info("kb video %s is on this computer now", fid)


def resolve(db, fid):
    """For media.serve: (cache path, mime, ensure(start, end), ahead(pos)) of a lesson's video not on this computer; None —
    not a lesson's video or no way to get it."""
    r = _row(db, fid)
    if not r or r["id"] not in lesson_videos(db):
        return None
    data_p, _ = _paths(r["id"])
    if not data_p.exists() or _meta(r["id"]).get("sha") != r["sha256"]:
        if not peers():
            return None
        ensure(db, r["id"], 0, 0)  # creates the file of the full size with the first part (the player reads its head first)
    import files
    mime = r.get("mime") or files.MIME.get(r.get("ext") or "", "video/mp4")
    return (str(data_p), mime, lambda a, b: ensure(db, r["id"], a, b), lambda pos: ahead(db, r["id"], pos))


def usage() -> dict:
    """The cache of half-watched videos: files and bytes."""
    n = size = 0
    try:
        for p in cache_dir().glob("*.bin"):
            n += 1
            size += p.stat().st_size
    except OSError:
        pass
    return {"files": n, "bytes": size, "max": CACHE_MAX}


def trim(keep=CACHE_MAX):
    """The oldest half-watched videos go while the cache is bigger than `keep`."""
    items = []
    for p in cache_dir().glob("*.bin"):
        fid = p.stem
        try:
            items.append((float(_meta(fid).get("at") or 0), p.stat().st_size, fid))
        except OSError:
            continue
    total = sum(s for _, s, _ in items)
    for _at, s, fid in sorted(items):
        if total <= keep:
            break
        lk = _lock(fid)
        if not lk.acquire(blocking=False):
            continue
        try:
            data_p, meta_p = _paths(fid)
            data_p.unlink(missing_ok=True)
            meta_p.unlink(missing_ok=True)
            total -= s
        except OSError:
            pass
        finally:
            lk.release()
