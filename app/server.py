"""Clinic server: one computer keeps the database and syncs with Dentist Plus; every computer in the
clinic network (including this one) opens the program as a page served from here.

HTTP  :8765  — UI files, /api/<method> (data), /auth/<method> (login, staff), /ping,
               /p2p/<method> (3.0: the clinic's computers exchange changes, sealed with the clinic key — p2p.py),
               GET /p2p/upd/<sha256> (3.12: a checked update file for another computer of the clinic)
UDP   :8766  — answers "who is there?" broadcasts: this computer's node id and the clinic id (no patient data)
HTTPS :8767  — 3.19: only the stock app of the phones (/s/...), with the certificate of the clinic (clinic_ca.py)
GET /media/<file>?e&s, /s/media/… — 3.33: a video or an instruction of a card by a short-lived signed address (media.py)

3.19: /s/ — the stock app of a phone on the clinic's Wi-Fi, without the internet (the files of phone/, the same as on Vercel;
its API /s/api/p/... is answered by phone_lan.py). On http (:8765) there is no camera scanner (a phone's browser gives the
camera only to a secure page); on https (:8767, «со сканером») there is, once the phone trusts the clinic's certificate.

3.0: every computer runs this server for itself (its own window, tablets, the other computers of the clinic).
"""
from __future__ import annotations

import json
import logging
import socket
import sys
import threading
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import config
from auth import AUDITED, Auth, AuthError, request_scope, set_current_user

log = logging.getLogger("server")

DISCOVER_MSG = b"DENTALDESK_DISCOVER_V1"
MAX_BODY = 25 * 1024 * 1024
APP_ID = "dentaldesk"


def server_id() -> str:
    s = config.load_settings()
    if not s.get("server_id"):
        s = config.save_settings({"server_id": uuid.uuid4().hex})
    return s["server_id"]


def server_info(port) -> dict:
    info = {"app": APP_ID, "server_id": server_id(), "name": config.BRAND["name"], "version": config.VERSION,
            "host": socket.gethostname(), "port": port}
    try:
        import p2p
        info.update(p2p.identity())
    except Exception:  # noqa: BLE001
        pass
    return info


def discovery_ports(port) -> list:
    """UDP ports to ask: ours, the standard one, and (tests, several copies on one computer) DD_DISCOVERY_PORTS."""
    import os
    extra = [int(x) for x in os.environ.get("DD_DISCOVERY_PORTS", "").split(",") if x.strip().isdigit()]
    return sorted({port + 1, 8766, *extra})


SECRET_ARGS = {"test_connection", "stock_cloud_join"}  # 3.18.2: nor a code that connects a computer to the cloud of the stock
FIRST_ARG_ONLY = {"voice_enroll", "patient", "file_get"}  # М19: an id, never a recording or a whole record
VIEWS = {"patient", "file_get"}  # М19: opening a card or a file — once per employee and id in VIEW_EVERY seconds
VIEW_EVERY = 600
_VIEWED: dict = {}
_VLOCK = threading.Lock()


def _worth_logging(user, name, args) -> bool:
    if name not in VIEWS:
        return True
    if name == "file_get" and len(args) > 1 and args[1] == "thumb":
        return False
    import time
    key, now = (user.get("id"), name, str(args[0] if args else "")[:40]), time.time()
    with _VLOCK:
        if now - _VIEWED.get(key, 0) < VIEW_EVERY:
            return False
        if len(_VIEWED) > 5000:
            _VIEWED.clear()
        _VIEWED[key] = now
    return True


def _brief(args) -> str:
    """Short description of what was changed, for the action journal (ids, titles — not whole records)."""
    parts = []
    for a in args[:3]:
        if isinstance(a, dict):
            for k in ("id", "patient_id", "title", "start", "amount", "method", "status"):
                if a.get(k) not in (None, ""):
                    parts.append(f"{k}={str(a[k])[:40]}")
        elif isinstance(a, bool):  # 3.3: «да» / «нет», not True / False
            parts.append("да" if a else "нет")
        elif isinstance(a, (str, int, float)):
            parts.append(str(a)[:40])
        elif isinstance(a, list):
            parts.append(f"{len(a)} шт.")
    return ", ".join(parts)[:300]


def _strip_patient(p, perms):
    """A card without medcard / billing rights shows only what the role may see."""
    if not p:
        return p
    if "medcard_view" not in perms:
        p["records"], p["teeth_local"], p["surf_local"] = [], {}, {}
    if not perms.intersection({"billing", "payments"}):
        p["invoices"], p["balance_local"] = [], 0
    if "docs" not in perms:
        p["documents"] = []
    return p


class _ExclusiveServer(ThreadingHTTPServer):
    """2.14.1: the port belongs to this program alone. On Windows another process may otherwise bind 127.0.0.1 on
    the same port while we listen on 0.0.0.0 — and the program's own window would then talk to that process
    (it looked like «Неверный логин или пароль»). SO_EXCLUSIVEADDRUSE forbids that.

    3.12.1: the queue of connections not accepted yet was 5 (socketserver's default). The window asks for ~50 files
    at once right when the program starts and is busy; Windows dropped the connections over 5, and the page lacked
    whole scripts («loadVoiceSettings is not defined», Settings without their sections)."""
    allow_reuse_address = False
    request_queue_size = 128

    def handle_error(self, request, client_address):  # a dropped connection is not a traceback on stderr
        log.debug("connection from %s failed", client_address, exc_info=True)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def phone_dir():
    """The files of the phone app: bundled next to ui/ in the exe, the repository's phone/ while developing."""
    from pathlib import Path
    for d in (config.resource_dir() / "phone", Path(__file__).resolve().parent.parent / "phone"):
        if (d / "index.html").exists():
            return d
    return None


PHONE_CSP = ("default-src 'self'; script-src 'self' https://cdn.jsdelivr.net 'wasm-unsafe-eval'; "
             "connect-src 'self' https://cdn.jsdelivr.net https://fastly.jsdelivr.net; img-src 'self' data: blob:; "
             "media-src 'self' blob:; style-src 'self'; font-src 'self'; worker-src 'self' blob:; manifest-src 'self'; "
             "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
PHONE_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
               ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png",
               ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".json": "application/json"}
CLOUD_APP = config.PHONE_URL


def phone_config(secure: bool, https_port: int = 0) -> bytes:
    """config.js of the app on this computer: its API is here, not in the cloud. `https_port` — where the app with the scanner
    answers (0 while the mode «со сканером» is off), so the app on http can hand the phone over there."""
    return ("/* The stock app on the clinic's Wi-Fi: its API is this computer (app/phone_lan.py). */\n"
            "window.DD_API = location.origin + \"/s/api\";\n"
            "window.DD_LOCAL = true;\nwindow.DD_BASE = \"/s/\";\n"
            f"window.DD_SECURE = {'true' if secure else 'false'};\n"
            f"window.DD_HTTPS_PORT = {int(https_port or 0)};\n"
            f"window.DD_CLOUD_APP = {json.dumps(CLOUD_APP)};\n"
            "window.DD_SCAN_POLYFILL = \"https://cdn.jsdelivr.net/npm/barcode-detector@3.2.3/+esm\";\n").encode("utf-8")


class ClinicServer:
    def __init__(self, api, db, port=8765, host="0.0.0.0"):
        self.api, self.db, self.port, self.host = api, db, port, host
        self.auth = Auth(db)
        self.httpd = None
        self.httpsd = None  # 3.19: the stock app with the scanner (the clinic's certificate)
        self.ui_dir = str(config.resource_dir() / "ui")
        self._phone = None
        try:
            api._clinic_server = self
        except Exception:  # noqa: BLE001 — a test double without attributes
            pass

    @property
    def https_port(self):
        return self.port + 2

    def phone(self):
        if self._phone is None:
            import phone_lan
            self._phone = phone_lan.PhoneLan(self.api, self.db, self.auth)
        return self._phone

    # ------------------------------------------------------------ dispatch --
    def call_auth(self, name, args, token, ip, agent, is_local):
        a = self.auth
        if name == "state":
            return a.state(token, is_local)
        if name == "bootstrap":
            return a.bootstrap(args[0] if args else {}, ip, agent, is_local)
        if name == "register":
            return a.register(args[0] if args else {}, ip)
        if name == "login":
            return a.login(*(list(args) + ["", ""])[:2], ip, agent)
        if name == "logout":
            return a.logout(token)
        if name == "pin_users":
            return a.pin_users()
        if name == "pin_login":
            return a.pin_login(*(list(args) + ["", ""])[:2], ip, agent)
        user = a.user_for(token)
        if not user:
            raise AuthError("Войдите в программу заново")
        if name == "change_password":  # 3.25: the phone signs in by the password of the program too
            return self._stock_kick(a.change_password(user, *(list(args) + ["", ""])[:2]))
        if name == "set_pin":
            return a.set_pin(user, *(list(args) + ["", ""])[:2])
        if name == "clear_pin":
            return a.clear_pin(user)
        if name == "phone_pin_new":  # 3.13: the personal PIN of the stock app on a phone
            return self._stock_kick(a.new_phone_pin(user, args[0] if args else ""))
        if "staff" not in a.effective_perms(user):
            raise AuthError("Раздел «Сотрудники» доступен только директору", 403)
        if name == "staff_list":
            return {"staff": a.staff_list(), "doctors": self.db.doctors()}
        if name == "staff_save":  # a dismissal or the rights of the stock taken away disconnect the phones
            return self._stock_kick(a.staff_save(user, args[0]))
        if name == "staff_reject":
            return a.staff_reject(user, args[0])
        if name == "staff_reset_password":
            return self._stock_kick(a.staff_reset_password(user, args[0], args[1] if len(args) > 1 else ""))
        if name == "staff_phone_pin_reset":
            return self._stock_kick(a.staff_phone_pin_reset(user, args[0] if args else 0))
        if name == "audit_list":
            return a.audit_list(*args[:3])
        if name == "roles_list":    # 2.14: positions and what each may see and do
            return a.roles_list()
        if name == "role_save":  # 3.25: the phone has every right of the position — it hears of a change at once
            return self._stock_kick(a.role_save(user, args[0] if args else {}))
        if name == "role_reset":
            return self._stock_kick(a.role_reset(user, args[0] if args else ""))
        if name == "role_delete":
            return self._stock_kick(a.role_delete(user, args[0] if args else ""))
        raise AuthError("Неизвестное действие", 404)

    def _stock_kick(self, result):
        """3.18.3: a PIN made or reset, a dismissal — the cloud of the stock hears of it now, not with the minute's sync (a
        phone waiting for the person in «Кто вы?» sees them at once, a lost phone is disconnected at once). 3.25: a password
        changed or reset and the rights of a position too (the phone signs in by the password and has every right)."""
        w = getattr(self.api, "_stock_cloud_worker", None)
        if w is not None:
            try:
                w.trigger()
            except Exception:  # noqa: BLE001 — the change itself is saved; the minute's sync sends it
                pass
        return result

    def call_api(self, name, args, token, ip):
        if name.startswith("_") or not callable(getattr(self.api, name, None)):
            raise AuthError("Неизвестное действие", 404)
        user = self.auth.require(token, name)
        set_current_user(user)
        try:
            with request_scope(ip):
                result = getattr(self.api, name)(*args)
        finally:
            set_current_user(None)
        if name == "patient":
            result = _strip_patient(result, set(self.auth.effective_perms(user)))
        elif name == "visit" and result:
            perms = set(self.auth.effective_perms(user))
            if "medcard_view" not in perms:
                result["records"] = []
            if not perms.intersection({"billing", "payments"}):
                result["invoices"] = []
        if name in AUDITED and _worth_logging(user, name, args):
            # 3.7.2: the arguments of a connection check are a login and a password — never written
            brief = "" if name in SECRET_ARGS else _brief(args[:1] if name in FIRST_ARG_ONLY else args)
            self.auth.log(user, AUDITED[name], brief, ip)
        return result

    # --------------------------------------------------------------- start --
    def start(self):
        srv = self

        class Handler(SimpleHTTPRequestHandler):
            timeout = 30  # a slow or silent client does not hold a thread forever
            # 3.18: the pictures of the stock (img/stock/*.webp) and the fonts — Windows may not know these types
            extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webp": "image/webp", ".woff2": "font/woff2"}

            def __init__(self, *a, **kw):
                super().__init__(*a, directory=srv.ui_dir, **kw)

            def end_headers(self):
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                super().end_headers()

            def _json(self, code, obj):
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            secure = False  # the https server's handler: only the stock app of the phones

            def _send(self, code, body, ctype, extra=()):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _phone_get(self, path):
                """3.19: the files of the phone app, its config for this computer, the clinic's certificate."""
                head = (("Content-Security-Policy", PHONE_CSP), ("Referrer-Policy", "no-referrer"),
                        ("Permissions-Policy", "camera=(self), microphone=(), geolocation=()"))
                if path in ("/s", ""):
                    self.send_response(302)
                    self.send_header("Location", "/s/")
                    self.end_headers()
                    return None
                rel = path[len("/s/"):]
                if rel == "config.js":
                    return self._send(200, phone_config(self.secure, srv.https_port if srv.httpsd is not None else 0),
                                      PHONE_TYPES[".js"], (*head, ("Cache-Control", "no-cache")))
                if rel in ("ca", "ca/", "ca.crt", "ca.pem", "ca.mobileconfig"):
                    import phone_cert_page
                    code, body, ctype, extra = phone_cert_page.serve(srv, rel, self.secure)
                    return self._send(code, body, ctype, (*head, *extra))
                d = phone_dir()
                if d is None:
                    return self._send(404, "Нет файлов приложения склада".encode(), "text/plain; charset=utf-8")
                if rel in ("", "index.html", "j", "j/") or rel.startswith(("e/", "m/")):
                    rel = "index.html"
                f = (d / rel).resolve()
                try:
                    f.relative_to(d.resolve())
                except ValueError:
                    return self._send(404, b"", "text/plain")
                if not f.is_file() or rel.startswith(".") or "/." in rel or f.name in ("vercel.json", "deploy.ps1") \
                        or f.suffix in (".py", ".ps1"):
                    return self._send(404, "Не найдено".encode(), "text/plain; charset=utf-8")
                body = f.read_bytes()
                if f.name == "index.html":  # the same page as on Vercel, its files under /s/
                    body = body.replace(b'="/', b'="/s/')
                elif f.name == "manifest.webmanifest":
                    body = body.replace(b'"/', b'"/s/')
                fresh = (("Cache-Control", "no-cache"),) if f.suffix in (".html", ".js", ".css", ".webmanifest") else ()
                return self._send(200, body, PHONE_TYPES.get(f.suffix, "application/octet-stream"), (*head, *fresh))

            def do_GET(self):
                p = self.path.split("?")[0].split("#")[0]
                if p.startswith(("/media/", "/s/media/")):  # 3.33: a video or an instruction of a card, by a signed address
                    import media
                    return media.serve(self, p, srv.api._files.stock_file_path)
                if p == "/s" or p.startswith("/s/"):
                    return self._phone_get(p)
                if self.secure:  # the https port is only for the stock app
                    self.send_response(302)
                    self.send_header("Location", "/s/")
                    self.end_headers()
                    return None
                if self.path.split("?")[0] == "/ping":
                    return self._json(200, server_info(srv.port))
                if p.startswith("/guide/"):  # 3.19.1: the screenshots of «Руководство» and its PDF (guide.py)
                    import guide
                    rel = p[len("/guide/"):]
                    f = guide.pdf_file() if rel == "guide.pdf" else guide.image(rel[len("img/"):]) if rel.startswith("img/") else None
                    if f is None:
                        return self._send(404, "Не найдено".encode(), "text/plain; charset=utf-8")
                    ctype = "application/pdf" if f.suffix == ".pdf" else guide.IMG_TYPES.get(f.suffix.lower(), "application/octet-stream")
                    return self._send(200, f.read_bytes(), ctype)
                if self.path.startswith("/p2p/upd/"):  # 3.12: an update file for a computer of the clinic
                    import p2p
                    return p2p.serve_update(self, self.path.split("?")[0][len("/p2p/upd/"):])
                if self.path.split("?")[0] in ("/t", "/t/"):  # short address for the patient tablet
                    self.send_response(302)
                    self.send_header("Location", "/tablet.html")
                    self.end_headers()
                    return None
                return super().do_GET()

            def do_POST(self):
                ip = self.client_address[0]
                is_local = ip in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if length < 0:  # -1 would read until the client closes, past MAX_BODY
                    return self._json(400, {"error": "Неверный запрос"})
                if length > MAX_BODY:
                    return self._json(413, {"error": "Слишком большой запрос"})
                try:
                    args = json.loads(self.rfile.read(length) or b"[]")
                    if not isinstance(args, list):
                        args = [args]
                except ValueError:
                    return self._json(400, {"error": "Неверный запрос"})
                p = self.path.split("?")[0]
                if p.startswith("/s/api/p/"):  # 3.19: the stock app of a phone on the clinic's Wi-Fi
                    return self._phone_post(p[len("/s/api/p/"):], args[0] if args and isinstance(args[0], dict) else {}, ip)
                if self.secure:
                    return self._json(404, {"error": "Не найдено"})
                token = self.headers.get("X-Session", "")
                agent = self.headers.get("User-Agent", "")
                kind, _, name = self.path.split("?")[0].lstrip("/").partition("/")
                try:
                    if kind == "auth":
                        result = srv.call_auth(name, args, token, ip, agent, is_local)
                    elif kind == "api":
                        result = srv.call_api(name, args, token, ip)
                    elif kind == "p2p":
                        import p2p
                        try:
                            with request_scope(ip):
                                result = p2p.handle(name, args[0] if args and isinstance(args[0], dict) else {}, ip)
                        except p2p.P2PError as e:
                            return self._json(e.code if e.code >= 400 else 400, {"error": str(e)})
                    elif kind == "tablet":
                        from tablet import TabletError
                        try:
                            with request_scope(ip):  # М18: no employee here — every permission check refuses
                                result = srv.api._tablet_public(name, args, self.headers.get("X-Tablet-Key", ""), ip)
                        except TabletError as e:
                            return self._json(403, {"error": str(e), "tablet": True})
                    else:
                        return self._json(404, {"error": "Не найдено"})
                    return self._json(200, result)
                except AuthError as e:
                    return self._json(e.code, {"error": str(e), "auth": e.code == 401})
                except (ValueError, KeyError, TypeError) as e:
                    log.info("bad request %s: %s", name, e)
                    return self._json(400, {"error": str(e) or "Неверные данные"})
                except Exception as e:  # noqa: BLE001
                    log.exception("api %s failed", name)
                    return self._json(500, {"error": f"Ошибка на сервере: {e}"})

            def _phone_post(self, name, body, ip):
                import phone_lan
                from auth import AuthError as AE
                try:
                    return self._json(200, srv.phone().handle(name, body, self.headers, ip))
                except phone_lan.PhoneError as e:
                    return self._json(e.code, {"error": str(e)})
                except AE as e:
                    return self._json(e.code, {"error": str(e)})
                except (ValueError, KeyError, TypeError) as e:
                    log.info("phone %s: %s", name, e)
                    return self._json(400, {"error": str(e) or "Неверные данные"})
                except Exception as e:  # noqa: BLE001
                    log.exception("phone %s failed", name)
                    return self._json(500, {"error": f"Ошибка на компьютере клиники: {e}"})

            def log_message(self, *a):
                pass

        class SecureHandler(Handler):
            secure = True

            def setup(self):  # the TLS handshake in this connection's own thread, never in the one that accepts
                super().setup()
                try:
                    self.connection.do_handshake()
                    self.tls_ok = True
                except (OSError, ValueError):  # a phone that does not trust the clinic yet closes it here
                    self.tls_ok = False

            def handle(self):
                if self.tls_ok:
                    super().handle()

            def finish(self):
                try:
                    super().finish()
                except (OSError, ValueError):
                    pass

        self._handlers = (Handler, SecureHandler)
        self.httpd = _ExclusiveServer((self.host, self.port), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, name="http", daemon=True).start()
        threading.Thread(target=self._discovery, name="discovery", daemon=True).start()
        import phone_lan
        phone_lan.SERVER["port"] = self.port
        if self.https_on():
            self.start_https()
        threading.Thread(target=self._addresses_watch, name="cert-watch", daemon=True).start()
        log.info("server on %s:%s", self.host, self.port)
        return self

    # ------------------------------------------- 3.19: https for the phones --
    def https_on(self) -> bool:
        return bool(config.load_settings().get("phone_https"))

    def start_https(self):
        """The stock app with the scanner: https on port+2 with the certificate of this computer from the clinic's root."""
        if self.httpsd is not None or not getattr(self, "_handlers", None):
            return self.httpsd is not None
        import clinic_ca
        import phone_lan
        try:
            ctx = clinic_ca.get().ssl_context(local_addresses())
            httpsd = _ExclusiveServer((self.host, self.https_port), self._handlers[1], bind_and_activate=False)
            httpsd.socket = ctx.wrap_socket(httpsd.socket, server_side=True, do_handshake_on_connect=False)
            httpsd.server_bind()
            httpsd.server_activate()
        except Exception as e:  # noqa: BLE001 — the port is taken, a broken certificate: the http one works all the same
            log.warning("https for the phones: %s", e)
            return False
        httpsd.daemon_threads = True
        self.httpsd = httpsd
        phone_lan.SERVER["https_port"] = self.https_port
        threading.Thread(target=httpsd.serve_forever, name="https", daemon=True).start()
        log.info("https for the phones on %s:%s", self.host, self.https_port)
        return True

    def stop_https(self):
        import phone_lan
        if self.httpsd is not None:
            h, self.httpsd = self.httpsd, None
            phone_lan.SERVER["https_port"] = 0
            threading.Thread(target=lambda: (h.shutdown(), h.server_close()), daemon=True).start()

    def _addresses_watch(self):
        """A new address of this computer (another Wi-Fi, a router that gave another one): a new certificate for it."""
        import time
        while True:
            time.sleep(600)
            if self.httpsd is None:
                continue
            try:
                import clinic_ca
                clinic_ca.get().ensure_server(local_addresses())
            except Exception:  # noqa: BLE001
                log.exception("certificate of this computer")

    def _discovery(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("0.0.0.0", self.port + 1))
        except OSError as e:
            log.warning("discovery disabled: %s", e)
            return
        while True:
            try:
                data, addr = s.recvfrom(256)
                if data.strip() == DISCOVER_MSG:
                    s.sendto(json.dumps(server_info(self.port)).encode(), addr)  # 3.0: fresh, the clinic may change
            except OSError:
                continue

    def stop(self):
        self.stop_https()
        if self.httpd:
            self.httpd.shutdown()


# ------------------------------------------------------------------- client side --
def discover(timeout=1.5, port=8765) -> list[dict]:
    """Ask the local network for clinic servers. Returns [{url, name, host, server_id, version}]."""
    found = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    if hasattr(socket, "SIO_UDP_CONNRESET"):  # Windows: a closed port must not break the listening (ICMP «unreachable»)
        try:
            s.ioctl(socket.SIO_UDP_CONNRESET, False)
        except OSError:
            pass
    s.settimeout(0.3)
    try:
        for _ in range(2):
            for target in ("255.255.255.255", "127.0.0.1"):
                for dport in discovery_ports(port):
                    try:
                        s.sendto(DISCOVER_MSG, (target, dport))
                    except OSError:
                        pass
            import time
            end = time.time() + timeout / 2
            while time.time() < end:
                try:
                    data, addr = s.recvfrom(2048)
                    info = json.loads(data)
                    if info.get("app") == APP_ID:
                        ip = addr[0]
                        info["url"] = f"http://{ip}:{info.get('port', port)}/"
                        info["ip"] = ip
                        found.setdefault(info["server_id"] + ("" if ip == "127.0.0.1" else ip) + str(info.get("port")), info)
                except (socket.timeout, ValueError, ConnectionResetError):
                    continue
                except OSError:
                    break
    finally:
        s.close()
    # prefer real network addresses over loopback for the same server
    by_id = {}
    for info in found.values():
        cur = by_id.get(info["server_id"])
        if not cur or cur["ip"] == "127.0.0.1":
            by_id[info["server_id"]] = info
    return list(by_id.values())


def ping(url, timeout=2.0) -> dict | None:
    import urllib.request
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/ping", timeout=timeout) as r:  # noqa: S310
            info = json.loads(r.read())
            return info if info.get("app") == APP_ID else None
    except Exception:  # noqa: BLE001
        return None


def _route_ip(target):
    """The local address Windows would send from to reach `target` (UDP connect sends nothing)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((target, 1))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return ""


def _is_lan(ip):
    """Ordinary home / office network ranges (Wi-Fi, cable): 192.168.x.x, 10.x.x.x, 172.16–31.x.x."""
    p = [int(x) for x in ip.split(".")]
    return p[0] == 10 or (p[0] == 192 and p[1] == 168) or (p[0] == 172 and 16 <= p[1] <= 31)


def local_addresses() -> list[str]:
    """IPv4 addresses of this computer that other clinic computers can use, the most likely one first.

    Skipped: loopback and 169.254.x.x (an adapter that got no address, e.g. a disconnected VPN). First comes the
    Wi-Fi / cable address the default route goes through, then other local networks, then VPN-like addresses
    (Radmin 26.x, Tailscale 100.64–127.x and the like), which a tablet on the clinic Wi-Fi cannot reach."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    main = _route_ip("8.8.8.8")  # the interface with the internet route (no packet is sent)
    for ip in (main, _route_ip("10.255.255.255"), _route_ip("192.168.255.255")):
        if ip:
            ips.add(ip)
    ips = {ip for ip in ips if ip and not ip.startswith(("127.", "169.254.", "0."))}
    return sorted(ips, key=lambda ip: (not _is_lan(ip), ip != main, [int(x) for x in ip.split(".")]))


def network_categories() -> dict:
    """Windows network type of each local address: {"192.168.1.14": "Public"} (Public / Private / DomainAuthenticated).
    A «Public» network blocks incoming connections, so a tablet or another PC cannot reach this one."""
    if sys.platform != "win32":
        return {}
    import subprocess
    ps = ("$p=@{}; Get-NetConnectionProfile | ForEach-Object { $p[$_.InterfaceIndex]=[string]$_.NetworkCategory };"
          "Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $p.ContainsKey($_.InterfaceIndex) } |"
          " ForEach-Object { $_.IPAddress + '=' + $p[$_.InterfaceIndex] }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                           timeout=8, creationflags=0x08000000, check=False)
    except (OSError, subprocess.SubprocessError):
        return {}
    out = {}
    for line in (r.stdout or "").splitlines():
        ip, _, cat = line.strip().partition("=")
        if ip and cat:
            out[ip] = cat
    return out
