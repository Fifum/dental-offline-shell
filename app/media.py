"""3.33: videos and instructions in the cards of materials, equipment and instruments.

A clinic films how an instrument is cleaned or a device is serviced on a phone (30 s – 2 min, 100–250 MB as filmed) and puts
it into the card. The file comes to this computer in pieces (`Uploads`: from the program's window or from a phone on the
clinic's Wi-Fi), then `Jobs` makes it a small MP4 in the background — H.264 at most 720 px on the short side, AAC, the index at
the start so it plays while it loads (`compress`). The FFmpeg of PyAV is part of the program already (faster-whisper brings it).

Played by `<video>`, which cannot send the session's header: `sign` gives a short-lived address `/media/<file id>?e=…&s=…`
(phones on the Wi-Fi: `/s/media/…`) that `serve` answers with ranges, so the player seeks without loading the whole file.

A smaller copy (480 px, `LOW`) is made by the computer that sends the video to the cloud of the stock, for the phones outside
the clinic.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from pathlib import Path

import config

log = logging.getLogger("media")

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".3gp", ".webm", ".mkv", ".avi"}
MAX_RAW = 2 * 1024 ** 3       # a raw clip as filmed (4K for two minutes is about 800 MB)
MAX_SECONDS = 15 * 60         # the clinic films 30 s – 2 min; a long recording by mistake is refused
CHUNK_MAX = 6 * 1024 * 1024   # one piece of an upload (base64 in JSON: the server takes 25 MB)
UPLOAD_KEEP_H = 24            # an upload nobody finished is forgotten
URL_TTL = 3 * 3600            # a signed address of a video lives this long (a player that was paused resumes)
HIGH = {"side": 720, "crf": "26", "maxrate": "2500k", "bufsize": "5000k", "abr": 96000, "preset": "veryfast"}
LOW = {"side": 480, "crf": "29", "maxrate": "900k", "bufsize": "1800k", "abr": 64000, "preset": "veryfast"}
_SECRET = secrets.token_bytes(32)  # the signed addresses of this run of the program


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ------------------------------------------------------------------------------------------------- probe & convert --
def _theta(stream, frame=None) -> int:
    """How far the picture must turn clockwise to stand as it was filmed (0, 90, 180, 270): a phone held upright writes a
    landscape picture with a display matrix (older files: the «rotate» tag)."""
    rot = None
    if frame is not None:
        try:
            rot = frame.rotation  # PyAV ≥ 13: the display matrix, degrees counterclockwise
        except AttributeError:
            rot = None
    if not rot:
        try:
            tag = (stream.metadata or {}).get("rotate")
            if tag not in (None, ""):
                return int(float(tag)) % 360 // 90 * 90
        except (TypeError, ValueError):
            pass
    if not rot:
        return 0
    return int(round(-float(rot) / 90.0)) % 4 * 90


def _fit(w, h, side):
    """The size at most `side` px on the short side, never larger than filmed, even numbers (H.264 4:2:0 needs them)."""
    k = min(1.0, side / max(1, min(w, h)))
    return max(2, int(w * k) // 2 * 2), max(2, int(h * k) // 2 * 2)


def probe(path) -> dict:
    """Duration (s), the picture's size as shown (turned), whether there is sound. ValueError — not a video."""
    import av  # noqa: PLC0415
    try:
        inp = av.open(str(path))
    except Exception as e:  # noqa: BLE001
        raise ValueError("Файл не похож на видео — снимите ролик камерой телефона (MP4 или MOV)") from e
    try:
        if not inp.streams.video:
            raise ValueError("В файле нет видео")
        vs = inp.streams.video[0]
        dur = float(inp.duration) / 1_000_000 if inp.duration else (float(vs.duration * vs.time_base) if vs.duration else 0.0)
        w, h = vs.codec_context.width, vs.codec_context.height
        theta = _theta(vs)
        if theta == 0:  # the display matrix is on the frames
            for fr in inp.decode(vs):
                theta = _theta(vs, fr)
                break
        if theta in (90, 270):
            w, h = h, w
        return {"dur": round(dur, 2), "w": w, "h": h, "audio": bool(inp.streams.audio), "theta": theta}
    finally:
        inp.close()


def compress(src, dst, preset=None, progress=None) -> dict:
    """A clip as filmed → a small MP4 (H.264 + AAC, the index at the start). The timestamps of the clip are kept (a phone films
    at a changing frame rate). `progress(0..1)`. Returns probe() of the result."""
    import av  # noqa: PLC0415
    p = preset or HIGH
    info = probe(src)
    if info["dur"] > MAX_SECONDS:
        raise ValueError(f"Видео длиннее {MAX_SECONDS // 60} минут — снимите короткий ролик (до 2 минут)")
    dst = Path(dst)
    tmp = dst.with_name(dst.name + ".tmp")
    inp = av.open(str(src))
    out = None
    try:
        vs = inp.streams.video[0]
        vs.thread_type = "AUTO"
        a_s = inp.streams.audio[0] if inp.streams.audio else None
        theta = info["theta"]
        W, H = _fit(info["w"], info["h"], p["side"])
        out = av.open(str(tmp), "w", format="mp4", options={"movflags": "+faststart"})
        rate = vs.average_rate or vs.guessed_rate or 30
        try:
            ov = out.add_stream("libx264", rate=rate)
            ov.options = {"crf": p["crf"], "preset": p["preset"], "maxrate": p["maxrate"], "bufsize": p["bufsize"],
                          "profile": "high"}
        except Exception:  # noqa: BLE001 — a build without x264: the encoder of Windows
            ov = out.add_stream("h264_mf", rate=rate)
            ov.bit_rate = int(p["maxrate"].rstrip("k")) * 800
        ov.width, ov.height, ov.pix_fmt = W, H, "yuv420p"
        ov.codec_context.time_base = vs.time_base
        try:
            ov.codec_context.gop_size = max(12, int(float(rate) * 2))  # a key frame every 2 s: seeking is quick
        except (TypeError, ValueError):
            pass
        oa = res = None
        if a_s is not None:
            oa = out.add_stream("aac", rate=44100)
            oa.bit_rate = p["abr"]
            try:
                oa.layout = "stereo"
            except Exception:  # noqa: BLE001
                pass
            res = av.AudioResampler(format="fltp", layout="stereo", rate=44100)
        graph = None
        last, dur = None, max(0.1, info["dur"])
        streams = [vs] + ([a_s] if a_s is not None else [])
        for fr in inp.decode(*streams):
            if isinstance(fr, av.VideoFrame):
                if graph is None:
                    graph = av.filter.Graph()
                    chain = [graph.add_buffer(template=vs)]
                    for name, arg in {90: [("transpose", "clock")], 180: [("hflip", None), ("vflip", None)],
                                      270: [("transpose", "cclock")]}.get(theta, []):
                        chain.append(graph.add(name, arg) if arg else graph.add(name))
                    chain.append(graph.add("scale", f"{W}:{H}"))
                    chain.append(graph.add("format", "yuv420p"))
                    chain.append(graph.add("buffersink"))
                    for a, b in zip(chain, chain[1:]):
                        a.link_to(b)
                    graph.configure()
                graph.push(fr)
                while True:
                    try:
                        of = graph.pull()
                    except (av.error.BlockingIOError, av.error.EOFError, BlockingIOError):
                        break
                    if of.pts is None or (last is not None and of.pts <= last):
                        of.pts = (last + 1) if last is not None else 0
                    last = of.pts
                    of.time_base = vs.time_base
                    for pk in ov.encode(of):
                        out.mux(pk)
                    if progress and of.pts is not None:
                        try:
                            progress(min(0.99, float(of.pts * vs.time_base) / dur))
                        except Exception:  # noqa: BLE001
                            pass
            elif oa is not None:
                fr.pts = None
                for r in res.resample(fr):
                    for pk in oa.encode(r):
                        out.mux(pk)
        for pk in ov.encode():
            out.mux(pk)
        if oa is not None:
            for r in res.resample(None) or []:
                for pk in oa.encode(r):
                    out.mux(pk)
            for pk in oa.encode():
                out.mux(pk)
        out.close()
        out = None
    finally:
        if out is not None:
            try:
                out.close()
            except Exception:  # noqa: BLE001
                pass
        inp.close()
    if last is None:
        tmp.unlink(missing_ok=True)
        raise ValueError("В видео нет кадров")
    os.replace(tmp, dst)
    if progress:
        progress(1.0)
    return probe(dst)


def poster(src, dst, side=480) -> bool:
    """A frame about a second in (the first one of a shorter clip), turned upright, as a JPEG — the preview of a video."""
    import av  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415
    try:
        inp = av.open(str(src))
    except Exception:  # noqa: BLE001
        return False
    try:
        if not inp.streams.video:
            return False
        vs = inp.streams.video[0]
        img = theta = None
        for fr in inp.decode(vs):
            theta = _theta(vs, fr)
            img = fr.to_image()
            if fr.pts is not None and float(fr.pts * vs.time_base) >= 0.8:
                break
        if img is None:
            return False
        if theta:
            img = img.rotate(-theta, expand=True)
        img.thumbnail((side, side), Image.LANCZOS)
        img.convert("RGB").save(str(dst), "JPEG", quality=82)
        return True
    except Exception as e:  # noqa: BLE001
        log.info("poster of %s: %s", src, e)
        return False
    finally:
        inp.close()


def pdf_pages(data: bytes) -> int:
    """The number of pages of a PDF, roughly (the «/Type /Page» objects) — «PDF · 4 страницы»."""
    try:
        return len(re.findall(rb"/Type\s*/Page(?![s\w])", data)) or 0
    except Exception:  # noqa: BLE001
        return 0


def dur_text(sec) -> str:
    try:
        s = int(round(float(sec or 0)))
    except (TypeError, ValueError):
        return ""
    return f"{s // 60}:{s % 60:02d}"


# -------------------------------------------------------------------------------------------------- signed addresses --
def sign(fid: str, ttl: int = URL_TTL, now=None) -> str:
    """`e=…&s=…` for /media/<fid>: anyone with the address may load that one file until it expires."""
    exp = int((now or time.time()) + ttl)
    sig = hmac.new(_SECRET, f"{fid}:{exp}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"e={exp}&s={sig}"


def check(fid: str, exp, sig, now=None) -> bool:
    try:
        e = int(exp)
    except (TypeError, ValueError):
        return False
    if e < (now or time.time()):
        return False
    want = hmac.new(_SECRET, f"{fid}:{e}".encode(), hashlib.sha256).hexdigest()[:32]
    return hmac.compare_digest(want, str(sig or ""))


def url(fid: str, phone=False) -> str:
    return f"{'/s' if phone else ''}/media/{fid}?{sign(fid)}"


def serve(handler, path: str, resolve):
    """GET /media/<fid>?e&s (or /s/media/…): the file with Range (206), in pieces. `resolve(fid)` → (path, mime) or None;
    3.34: or (path, mime, ensure(start, end), ahead(pos)) — a lesson's video streamed from another computer (kb_stream): each
    piece is made present before it is read, and the next part is fetched ahead."""
    from urllib.parse import parse_qs, urlsplit  # noqa: PLC0415
    parts = urlsplit(handler.path)
    fid = path.rsplit("/", 1)[-1]
    fid = fid.rsplit(".", 1)[0] if fid.endswith((".mp4", ".pdf", ".jpg")) else fid
    q = parse_qs(parts.query)
    if not re.match(r"^[A-Za-z0-9_-]{3,80}$", fid) or not check(fid, (q.get("e") or [""])[0], (q.get("s") or [""])[0]):
        return _plain(handler, 403, "Ссылка на видео устарела — откройте его заново")
    found = resolve(fid)
    if not found:
        return _plain(handler, 404, "Файл ещё не пришёл на этот компьютер")
    fpath, mime = found[0], found[1]
    ensure = found[2] if len(found) > 2 else None
    ahead = found[3] if len(found) > 3 else None
    try:
        size = os.path.getsize(fpath)
    except OSError:
        return _plain(handler, 404, "Файл не найден")
    start, end, code = 0, size - 1, 200
    rng = handler.headers.get("Range") or ""
    m = re.match(r"^bytes=(\d*)-(\d*)$", rng.strip())
    if m and size:
        a, b = m.group(1), m.group(2)
        if a == "" and b:
            start = max(0, size - int(b))
        else:
            start = int(a or 0)
            end = min(size - 1, int(b)) if b else size - 1
        if start > end or start >= size:
            handler.send_response(416)
            handler.send_header("Content-Range", f"bytes */{size}")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return None
        code = 206
    handler.send_response(code)
    handler.send_header("Content-Type", mime)
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(end - start + 1))
    handler.send_header("Cache-Control", "private, max-age=3600")
    if code == 206:
        handler.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    handler.end_headers()
    if handler.command == "HEAD":
        return None
    left, pos = end - start + 1, start
    try:
        with open(fpath, "rb") as f:
            f.seek(start)
            while left > 0:
                if ensure is not None:  # 3.34: the part being read is fetched first (a few seconds on the clinic's Wi-Fi)
                    ensure(pos, pos + min(256 * 1024, left) - 1)
                    if ahead is not None:
                        ahead(pos)
                buf = f.read(min(256 * 1024, left))
                if not buf:
                    break
                handler.wfile.write(buf)
                left -= len(buf)
                pos += len(buf)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError, LookupError):
        pass  # the player stopped or jumped elsewhere (or no computer gave the part: the connection ends, the player says so)
    return None


def _plain(handler, code, text):
    body = text.encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "text/plain; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(body)


# ----------------------------------------------------------------------------------------------- uploads and jobs --
def _updir() -> Path:
    p = config.data_dir() / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


class Uploads:
    """A file sent in pieces: begin → chunk … → finish. The pieces go into uploads/<id>.part; a piece sent again (a phone's
    network dropped) is taken once."""

    def __init__(self):
        self._lock = threading.Lock()
        self.items: dict[str, dict] = {}

    def _clean(self):
        cut = time.time() - UPLOAD_KEEP_H * 3600
        for k, u in list(self.items.items()):
            if u["t"] < cut:
                self.items.pop(k, None)
                Path(u["path"]).unlink(missing_ok=True)
        for p in _updir().glob("*.part"):
            try:
                if p.stat().st_mtime < cut:
                    p.unlink()
            except OSError:
                pass

    def begin(self, name, size, meta, who="") -> str:
        try:
            size = int(size)
        except (TypeError, ValueError):
            raise ValueError("Неизвестен размер файла") from None
        ext = Path(str(name or "")).suffix.lower()
        if ext not in VIDEO_EXT:
            raise ValueError("Выберите видео (MP4 или MOV, снятое камерой телефона)")
        if size <= 0:
            raise ValueError("Пустой файл")
        if size > MAX_RAW:
            raise ValueError(f"Видео больше {MAX_RAW // 1024 ** 3} ГБ — снимите ролик короче (до 2 минут)")
        free = shutil.disk_usage(str(_updir())).free
        if free < size * 2 + 200 * 1024 ** 2:
            raise ValueError("На диске компьютера мало места для этого видео")
        with self._lock:
            self._clean()
            uid = "U" + uuid.uuid4().hex[:16]
            path = _updir() / f"{uid}.part"
            path.write_bytes(b"")
            self.items[uid] = {"id": uid, "name": str(name)[:200], "ext": ext, "size": size, "got": 0, "path": str(path),
                               "meta": dict(meta or {}), "who": who, "t": time.time()}
        return uid

    def get(self, uid) -> dict:
        u = self.items.get(str(uid or ""))
        if not u:
            raise ValueError("Загрузка прервалась — выберите видео ещё раз")
        return u

    def chunk(self, uid, offset, data: bytes) -> int:
        u = self.get(uid)
        try:
            offset = int(offset)
        except (TypeError, ValueError):
            raise ValueError("Неверная часть файла") from None
        if len(data) > CHUNK_MAX:
            raise ValueError("Слишком большая часть файла")
        with self._lock:
            if offset + len(data) <= u["got"]:  # sent again
                return u["got"]
            if offset != u["got"]:
                raise ValueError(f"Часть файла пришла не по порядку (ждём с {u['got']})")
            if u["got"] + len(data) > u["size"]:
                raise ValueError("Файл больше, чем было сказано")
            with open(u["path"], "ab") as f:
                f.write(data)
            u["got"] += len(data)
            u["t"] = time.time()
        return u["got"]

    def finish(self, uid) -> dict:
        u = self.get(uid)
        if u["got"] != u["size"]:
            raise ValueError("Видео загрузилось не полностью — выберите его ещё раз")
        with self._lock:
            self.items.pop(u["id"], None)
        return u

    def drop(self, uid):
        with self._lock:
            u = self.items.pop(str(uid or ""), None)
        if u:
            Path(u["path"]).unlink(missing_ok=True)


class Jobs:
    """Compression in the background, one video at a time (it takes the processor): the state and the percent for the window
    and the phone, «было 214 МБ → станет около 20 МБ»."""

    def __init__(self):
        self._lock = threading.Lock()
        self._q: list[tuple] = []
        self.items: dict[str, dict] = {}
        self._worker = None

    def add(self, src, name, size, done, title="") -> str:
        """`done(mp4_path, info)` stores the result (the doc row) and returns what the window needs; ValueError — refused."""
        jid = "J" + uuid.uuid4().hex[:12]
        with self._lock:
            for k in [k for k, j in self.items.items() if j["state"] in ("done", "error") and j["t"] < time.time() - 3600]:
                self.items.pop(k, None)
            self.items[jid] = {"id": jid, "state": "queued", "pct": 0, "title": title or name, "before": int(size or 0),
                               "after": 0, "error": "", "result": None, "t": time.time()}
            self._q.append((jid, str(src), done))
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="media-jobs", daemon=True)
                self._worker.start()
        return jid

    def get(self, jid) -> dict:
        j = self.items.get(str(jid or ""))
        if not j:
            raise ValueError("Задача сжатия не найдена — возможно, программа перезапускалась")
        out = {k: v for k, v in j.items() if k != "t"}
        out["before_mb"] = round(j["before"] / 1024 ** 2, 1)
        out["after_mb"] = round(j["after"] / 1024 ** 2, 1) if j["after"] else 0
        return out

    def _run(self):
        while True:
            with self._lock:
                if not self._q:
                    self._worker = None
                    return
                jid, src, done = self._q.pop(0)
            j = self.items[jid]
            j["state"] = "work"
            dst = Path(src).with_suffix(".mp4.out")
            try:
                def prog(x, j=j, dur=None):
                    j["pct"] = int(x * 100)
                    j["t"] = time.time()
                info = probe(src)
                j["dur"] = info["dur"]
                # «станет около …»: 2.5 Mbit/s at most, usually about half of it
                j["after"] = int(min(j["before"], info["dur"] * 1.4e6 / 8))
                info = compress(src, dst, HIGH, prog)
                j["after"] = os.path.getsize(dst)
                j["result"] = done(dst, info)
                j["state"], j["pct"] = "done", 100
            except ValueError as e:
                j["state"], j["error"] = "error", str(e)
            except Exception as e:  # noqa: BLE001
                log.exception("video %s", jid)
                j["state"], j["error"] = "error", f"Не удалось сжать видео: {e}"
            finally:
                j["t"] = time.time()
                Path(src).unlink(missing_ok=True)
                dst.unlink(missing_ok=True)
                Path(str(dst) + ".tmp").unlink(missing_ok=True)


UPLOADS = Uploads()
JOBS = Jobs()


def media_json(info: dict, size: int = 0, pages: int = 0) -> str:
    d = {k: info[k] for k in ("dur", "w", "h") if info and info.get(k) is not None}
    if size:
        d["size"] = int(size)
    if pages:
        d["pages"] = int(pages)
    return json.dumps(d, ensure_ascii=False)
