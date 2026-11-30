"""Background sync worker: pulls Dentist Plus data into the local SQLite DB."""
from __future__ import annotations

import logging
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import json

import config
import dp_main  # noqa: F401 — imported at start: dp_main._STARTED is the start of the program (push_wait)
from api_client import ApiError, DentistPlusClient, KickedOut, OfflineError
from normalize import as_id, get, utcnow, visit_fields

log = logging.getLogger("sync")

HOURLY = 60 * 60   # dictionaries (chairs, visit statuses) and the doctors' schedule change rarely
SCHEDULE_LIMIT = 100   # GET /schedule returns at most 100 rows: a fuller answer is asked again in halves
CARD_PAUSE_S = 0.7     # pause between patient cards asked one by one after a 429 / 5xx
RETRY_MAX = 2000       # cards remembered for the next sync
# 3.7.3: visits a year ahead. The near weeks are asked at every sync (7-day chunks); the far months in 31-day chunks
# once in FAR_EVERY, so the year adds about ten requests per half hour, not fifty per sync. Patient cards of the far
# months are asked only when the card is not loaded yet (the visit itself carries the name and the phone).
NEAR_DAYS = 62
FAR_CHUNK_DAYS = 31
FAR_EVERY = 30 * 60
SCHEDULE_FAR_EVERY = 24 * 60 * 60   # the doctors' schedule beyond NEAR_DAYS: once a day
TICK_S = 60   # 3.21.1: between syncs dp_main.tick() renews this computer's mark and checks the main computer


def _card_reason(e) -> str:
    """Short reason of a patient card that did not load, for the sync log and the developer's report."""
    st = getattr(e, "status", None)
    if isinstance(st, int):
        return "HTTP 5xx" if st >= 500 else f"HTTP {st}"
    if isinstance(e, OfflineError) or "не ответил" in str(e):
        return "нет ответа"
    if isinstance(e, ApiError):
        return "ошибка API"
    return e.__class__.__name__


def _chunks(a: date, b: date, step: int) -> list[tuple[date, date]]:
    out = []
    while a <= b:
        out.append((a, min(b, a + timedelta(days=step - 1))))
        a += timedelta(days=step)
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


class SyncWorker(threading.Thread):
    def __init__(self, db):
        super().__init__(daemon=True, name="sync")
        self.db = db
        self.wake = threading.Event()
        self.stop_flag = False
        self.follower = False
        self.lock = threading.Lock()
        self.state = {
            "running": False, "online": None, "phase": "", "progress": 0,
            "last_ok": db.meta_get("last_ok"), "last_error": db.meta_get("last_error"),
            "last_attempt": None,
        }

    # -------------------------------------------------------------- API --
    def trigger(self):
        self.wake.set()

    def status(self):
        with self.lock:
            return dict(self.state)

    def _set(self, **kw):
        with self.lock:
            self.state.update(kw)

    # ------------------------------------------------------------- loop --
    def run(self):
        # Let the window open and show the saved data first: the first sync writes to the database and would
        # make the first screens wait. A fresh database (nothing synced yet) is filled almost at once.
        delay = 6 if self.db.meta_get("last_ok") else 1.5
        if self.wake.wait(delay):  # «Обновить» pressed meanwhile: go now
            self.wake.clear()
        while not self.stop_flag:
            try:
                s = config.load_settings()
                ok = self.sync_once(s)
                # while offline: re-check every 30 s, sync immediately when the link is back
                wait = max(1, int(s.get("interval_min", 5))) * 60 if ok else 30
                if self.follower:  # the copy from the main computer is cheap (the clinic network): every minute
                    wait = 60
            except Exception as e:  # noqa: BLE001 — В21: one error must not stop the sync for good
                log.exception("sync loop")
                self._set(running=False, phase="", last_error=f"Ошибка синхронизации: {e}")
                wait = 60
            end, next_tick = time.time() + wait, time.time() + TICK_S
            away = self.follower and not self._main_visible()  # the main computer out of reach: watch for it closely
            while not self.stop_flag:  # 3.21.1: a tick every minute — the role may move here before the next sync
                left = end - time.time()
                if left <= 0 or self.wake.wait(min(left, 5 if away else TICK_S)):
                    break
                if away and self._main_visible():
                    break  # the main computer is back: its data (and no warning at the top) right away, not in a minute
                if time.time() >= next_tick:
                    next_tick = time.time() + TICK_S
                    if self._tick():
                        break
            self.wake.clear()

    def _main_visible(self) -> bool:
        try:
            return dp_main.main_visible(self.db)
        except Exception:  # noqa: BLE001
            return True

    def _tick(self) -> bool:
        try:
            import dp_main
            return dp_main.tick(self.db)
        except Exception:  # noqa: BLE001 — never stops the sync
            log.exception("dp_main tick")
            return False

    def sync_once(self, s=None) -> bool:
        s = s or config.load_settings()
        if s.get("demo") and self.db.has_real_data():  # К1: never demo data over the clinic's own
            self._set(online=None, running=False,
                      phase="Демо-режим недоступен: в базе данные клиники. Выключите демо-режим в настройках")
            return True
        if not s.get("demo") and self.db.data_kind() != "real":
            self.db.data_kind("real")
        if s.get("demo"):
            from demo import ensure_demo
            ensure_demo(self.db)
            from demo import ensure_office, ensure_director, ensure_crm
            ensure_office(self.db)
            ensure_director(self.db)
            ensure_crm(self.db)
            if s.get("transfer_mode") == "auto":
                from pusher import simulate_demo
                simulate_demo(self.db)
            self._set(online=None, phase="Демо-режим", running=False, last_ok=self.db.meta_get("last_ok"))
            return True
        import dp_main
        try:
            dp_main.tick(self.db, s)  # 3.21.1: the mark of this computer; a follower may take the role here
        except Exception:  # noqa: BLE001
            log.exception("dp_main tick")
        role = dp_main.role(self.db)
        self.follower = role == "follower"
        if self.follower:  # 3.7.2: another computer of the clinic talks to Dentist Plus — take the copy from it
            return self._follow()
        password = config.unprotect(s.get("pass_enc", ""))
        if not s.get("login") or not password:
            self._set(phase="Укажите логин и пароль API в настройках", online=None)
            return True
        if role == "solo" and dp_main._in_network():
            dp_main.claim(self.db)  # the first computer of the clinic network with a login talks to Dentist Plus
        kick = dp_main.kick_note(self.db)
        if kick:  # 3.21.1: Dentist Plus logged this computer out right after its login — no war of logins
            self.db.meta_set("last_error", kick["text"])
            self._set(running=False, online=None, phase=kick["text"], last_error=kick["text"])
            return True
        hold = dp_main.start_wait(self.db)
        if hold:  # 3.21.1: the role may have moved while this computer was off — the clinic's rows first
            self._set(running=False, phase=hold)
            return False

        started = utcnow()
        self._set(running=True, phase="Проверка связи…", progress=0, last_attempt=started)
        client = DentistPlusClient(s["base_url"], s["login"], password)
        client.guard = dp_main.guarded()
        counts = {}
        try:
            if not client.is_online():
                raise OfflineError("Нет интернета")
            self._set(online=True, phase="Авторизация…")
            client.auth()
            if s.get("transfer_mode") == "auto":
                self.db.reopen_changed_visits()  # review 2026-11 (К3): sent visits changed since go again
            wait = dp_main.push_wait(self.db) if s.get("transfer_mode") == "auto" else ""
            if wait and self.db.pending_count():
                counts["push_waiting"] = wait  # review 2026-11 (В17): not before the clinic network brought the latest rows
            elif s.get("transfer_mode") == "auto" and self.db.pending_count():
                from pusher import Pusher
                if not self.db.one("SELECT 1 FROM branches LIMIT 1"):
                    self._branches_first(client, s, counts)  # review minor 12: a fresh base knows no branch to send to
                self._set(phase="Отправка изменений в Dentist Plus…", progress=2)
                pushed = Pusher(self.db, client, s).run()
                counts["pushed"] = pushed
            if client.kicked:
                raise client.kicked
            self._pull(client, s, counts)
            self._pull_more(client, s, counts)
            if client.kicked:  # the threads of the cards count errors one by one: the kick is said once, here
                raise client.kicked
            from pusher import apply_patient_edits
            apply_patient_edits(self.db)
            self.db.purge(int(s["days_back"]))
            self.db.cleanup_transferred(started, int(s["days_back"]))
            from pusher import merge_pushed_patients
            merge_pushed_patients(self.db)
            self.db.meta_set("last_ok", utcnow())
            self.db.meta_set("last_error", "")
            p = counts.get("pushed") or {}
            note = ""
            if p:
                note = f" · отправлено в DP: {p['sent']}" + (f", ошибок: {p['errors']}" if p["errors"] else "") + \
                       (f", проверить вручную: {p['unknown'] + p['warnings']}" if p["unknown"] or p["warnings"] else "")
            if counts.get("push_waiting"):
                note += " · отправка в DP ждёт обмена с компьютерами клиники"
            if p.get("held"):
                note += f" · ждут прежний основной компьютер: {p['held']}"
            self.db.log_sync(started, True, "Успешно" + note, counts)
            self._set(running=False, phase="Готово", progress=100, last_ok=utcnow(), last_error="")
            return True
        except OfflineError as e:
            self._set(running=False, online=False, phase="Офлайн — работаем с сохранёнными данными", last_error=str(e))
            return False
        except KickedOut:
            self._fail(started, dp_main.note_kick(self.db), counts)
            return True
        except ApiError as e:
            msg = f"Ошибка API: {e}"
            self._fail(started, msg, counts)
            return e.status is not None and e.status in (401, 403, 422)  # bad creds: don't hammer every 30 s
        except Exception as e:  # noqa: BLE001
            log.error("sync failed\n%s", traceback.format_exc())
            self._fail(started, f"Сбой синхронизации: {e}", counts)
            return False

    def _follow(self) -> bool:
        """3.7.2: the copy of the Dentist Plus data from the computer that talks to Dentist Plus (dp_main.py)."""
        import dp_main
        started = utcnow()
        self._set(running=True, phase="Данные Dentist Plus с компьютера клиники…", online=None, last_attempt=started)
        try:
            r = dp_main.pull(self.db)
        except dp_main.DpMainError as e:
            msg = str(e)
            self.db.meta_set("last_error", msg)
            self._set(running=False, phase=msg, last_error=msg)
            return True
        except Exception as e:  # noqa: BLE001
            log.error("dp mirror failed\n%s", traceback.format_exc())
            msg = f"Сбой получения данных Dentist Plus: {e}"
            self.db.meta_set("last_error", msg)
            self._set(running=False, phase=msg, last_error=msg)
            return True
        err = f"{r['error']} (на компьютере «{r['name']}»)" if r["error"] else ""
        if r["stamp"]:
            self.db.meta_set("last_ok", r["stamp"])
        self.db.meta_set("last_error", err)
        if r["changed"]:
            self.db.log_sync(started, True, f"Данные Dentist Plus с компьютера «{r['name']}»", {**r["counts"], "via": r["name"]})
        self._set(running=False, phase=f"Данные Dentist Plus — через компьютер «{r['name']}»", progress=100,
                  last_ok=r["stamp"] or self.db.meta_get("last_ok"), last_error=err)
        return True

    def _fail(self, started, msg, counts):
        self.db.meta_set("last_error", msg)
        self.db.log_sync(started, False, msg, counts)
        self._set(running=False, phase=msg, last_error=msg)

    # ------------------------------------------------------------ steps --
    def _branches_first(self, c: DentistPlusClient, s: dict, counts: dict):
        """Branches and doctors before the very first send (POST /patients, /visits need a branch_id); _pull loads
        them again right after, and prunes the doctors."""
        self._set(phase="Филиалы…", progress=1)
        per_page = int(s.get("per_page", 100))
        try:
            self.db.upsert_branches(list(c.paged("branches", per_page=per_page)))
            self.db.upsert_doctors(list(c.paged("doctors", per_page=per_page)))
        except OfflineError:
            raise
        except ApiError as e:
            counts["branches_error"] = str(e)

    def _pull(self, c: DentistPlusClient, s: dict, counts: dict):
        per_page = int(s.get("per_page", 100))

        self._set(phase="Филиалы…", progress=3)
        try:
            branches = list(c.paged("branches", per_page=per_page))
            self.db.upsert_branches(branches)
            counts["branches"] = len(branches)
        except ApiError as e:
            counts["branches_error"] = str(e)

        self._set(phase="Врачи…", progress=6)
        doctor_ids = set()
        try:
            doctors = list(c.paged("doctors", per_page=per_page))
            self.db.upsert_doctors(doctors)
            counts["doctors"] = len(doctors)
            doctor_ids = {str(d["id"]) for d in doctors if isinstance(d, dict) and d.get("id") is not None}
        except ApiError as e:
            counts["doctors_error"] = str(e)

        # price list (GET /services; deleted services are not returned without with_deleted=1)
        try:
            from normalize import get as g
            svc = list(c.paged("services", per_page=per_page, max_pages=50))
            with self.db.tx() as cx:
                for it in svc:
                    if not isinstance(it, dict) or it.get("id") is None or it.get("deleted") in (True, 1):
                        continue
                    price = g(it, "price", "cost", "amount", "sum", default=0)
                    try:
                        price = float(price)
                    except (TypeError, ValueError):
                        price = 0.0
                    cx.execute("INSERT OR REPLACE INTO services VALUES(?,?,?,?,?,?,1)",
                               (f"api_{it['id']}", str(g(it, "code", "article", "number", default="") or ""),
                                str(g(it, "title", "name", default="Услуга") or ""), price,
                                str(g(it, "category.title", "category.name", "group", "category", default="") or ""), "api"))
            counts["services"] = len(svc)
        except ApiError:
            pass

        # visits in chunks: oldest -> newest, each chunk replaced atomically
        today = date.today()
        start = today - timedelta(days=int(s["days_back"]))
        end = today + timedelta(days=int(s["days_forward"]))
        near_end = min(end, today + timedelta(days=NEAR_DAYS))
        far = near_end < end and self._far_due(end)
        chunks = _chunks(start, near_end, max(1, int(s.get("chunk_days", 7))))
        n_near = len(chunks)
        if far:
            chunks += _chunks(near_end + timedelta(days=1), end, FAR_CHUNK_DAYS)
        far_patients: set[str] = set()
        patient_ids: set[str] = set()
        embedded_patients = []
        total_visits = 0
        for i, (a, b) in enumerate(chunks):
            self._set(phase=f"Записи {a:%d.%m}–{b:%d.%m}…", progress=8 + int(52 * i / len(chunks)))
            # with_deleted=1: cancelled visits come too (is_cancelled) and are shown as «Отменён» instead of vanishing
            params = {s["visit_from_param"]: a.isoformat(), s["visit_to_param"]: b.isoformat(), "with_deleted": 1}
            rows = []
            for raw in c.paged("visits", params, per_page=per_page):
                if not isinstance(raw, dict):
                    continue
                f = visit_fields(raw)
                f["raw"] = raw
                if f["start"] and not (a.isoformat() <= f["start"][:10] <= b.isoformat()):
                    continue  # API ignored the date filter for this one
                rows.append(f)
                if f["patient_id"]:
                    (patient_ids if i < n_near else far_patients).add(f["patient_id"])
                if f["patient"]:
                    embedded_patients.append(f["patient"])
                if f["doctor"] and f["doctor"].get("id") is not None:
                    self.db.upsert_doctors([f["doctor"]])
            self.db.replace_visits(a.isoformat(), b.isoformat(), rows)
            total_visits += len(rows)
        counts["visits"] = total_visits
        counts["visits_to"] = (end if far else near_end).isoformat()
        # review 2026-11 (В3): doctors gone from GET /doctors (also those only named by visits — assistants, deleted
        # doctors) are dropped, or kept inactive while something here names them; the schedule skips them
        pruned = self.db.prune_doctors(doctor_ids)
        if pruned["deleted"] or pruned["inactive"]:
            counts["doctors_pruned"] = pruned
        if far:
            self.db.meta_set("visits_far_at", str(int(time.time())))
            self.db.meta_set("visits_far_to", end.isoformat())
        if embedded_patients:
            self.db.upsert_patients(embedded_patients)
        far_patients -= patient_ids
        if far_patients:  # far months: only the cards never loaded
            have = set()
            ids_far = sorted(far_patients)
            for k in range(0, len(ids_far), 500):
                part = ids_far[k:k + 500]
                have |= {r["id"] for r in self.db.q(
                    f"SELECT id FROM patients WHERE detail IS NOT NULL AND id IN ({','.join('?' * len(part))})", part)}
            patient_ids |= far_patients - have

        if s.get("sync_all_patients"):
            self._set(phase="Список пациентов…", progress=62)
            batch = []
            for p in c.paged("patients", per_page=per_page):
                batch.append(p)
                if len(batch) >= 500:
                    self.db.upsert_patients(batch)
                    batch = []
            self.db.upsert_patients(batch)

        # patient cards (detail + extras): 4 parallel requests. 3.7.1: a card that did not load is not lost —
        # on «too many requests» (429), a server error (5xx) or a timeout the parallel pass stops sending, the rest
        # are asked one by one with a pause, and what still failed is asked again by the next sync
        # (meta «patients_retry»). A 404 is a patient deleted or merged in Dentist Plus: counted, not retried.
        retry_before = self._retry_list()
        ids = sorted(patient_ids | set(retry_before))
        extras = [e for e in s.get("patient_extras", []) if e.get("path")]
        disabled_extras: set[str] = set()
        slow = threading.Event()   # set at the first transient error: the parallel pass stops sending
        done = 0
        reasons: dict[str, int] = {}
        examples: dict[str, str] = {}
        deferred: list[str] = []
        failed_transient: list[str] = []
        loaded = 0

        def fetch(pid, parallel=True):
            if parallel and slow.is_set():
                return pid, None
            detail = c.request(f"patients/{pid}")
            if isinstance(detail, dict) and isinstance(detail.get("data"), dict):
                detail = detail["data"]
            out = {"detail": detail, "extras": {}}
            for ex in extras:
                if ex["key"] in disabled_extras:
                    continue
                params = {k: str(v).replace("{id}", pid) for k, v in (ex.get("params") or {}).items()}
                path = ex["path"].replace("{id}", pid)
                try:
                    items = list(c.paged(path, params, per_page=per_page, max_pages=20))
                    out["extras"][ex["key"]] = items
                except ApiError as e:
                    if e.status in (400, 403, 404, 405, 422):
                        disabled_extras.add(ex["key"])
            return pid, out

        def save(pid, out):
            nonlocal loaded
            if isinstance(out["detail"], dict):
                out["detail"].setdefault("id", pid)
                self.db.upsert_patients([out["detail"]], detail=True)
            for k, items in out["extras"].items():
                self.db.upsert_extra(pid, k, items)
            loaded += 1

        def failed(pid, e, final):
            """Count the reason; a transient one is retried (now one by one, or by the next sync)."""
            reason = _card_reason(e)
            # review 2026-11 (В3): a 401 is a token renewed by another thread meanwhile — asked again, not lost
            transient = reason in ("HTTP 429", "HTTP 5xx", "нет ответа", "HTTP 401")
            if transient and not final:
                slow.set()
                deferred.append(pid)
                return
            if transient:
                failed_transient.append(pid)
            reasons[reason] = reasons.get(reason, 0) + 1
            examples.setdefault(reason, str(e)[:160])

        def progress():
            if done % 5 == 0 or done == len(ids):
                self._set(phase=f"Карты пациентов {done}/{len(ids)}…", progress=62 + int(37 * done / max(1, len(ids))))

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [(pid, pool.submit(fetch, pid)) for pid in ids]
            for pid, fut in futs:
                n_deferred = len(deferred)
                try:
                    _, out = fut.result()
                    if out is None:
                        deferred.append(pid)
                    else:
                        save(pid, out)
                except OfflineError as e:
                    if loaded == 0 and done == 0:
                        raise  # the link is gone, not one card
                    failed(pid, e, final=False)
                except Exception as e:  # noqa: BLE001
                    failed(pid, e, final=False)
                if len(deferred) == n_deferred:  # a deferred card is counted when it is asked again
                    done += 1
                    progress()
        for i, pid in enumerate(deferred):
            if self.stop_flag:
                failed_transient.extend(deferred[i:])
                reasons["не успели"] = reasons.get("не успели", 0) + len(deferred) - i
                break
            time.sleep(CARD_PAUSE_S)
            try:
                _, out = fetch(pid, parallel=False)
                save(pid, out)
            except OfflineError as e:  # the link is gone: the rest waits for the next sync
                failed(pid, e, final=True)
                rest = deferred[i + 1:]
                failed_transient.extend(rest)
                if rest:
                    reasons["нет ответа"] = reasons.get("нет ответа", 0) + len(rest)
                break
            except Exception as e:  # noqa: BLE001
                failed(pid, e, final=True)
            done += 1
            progress()

        self._save_retry_list(failed_transient)
        counts["patients"] = len(ids)
        errors = sum(reasons.values())
        if errors:
            counts["patient_errors"] = errors
            counts["patient_error_reasons"] = dict(sorted(reasons.items()))
            log.warning("patient cards: %d of %d not loaded: %s; e.g. %s", errors, len(ids),
                        ", ".join(f"{k} — {v}" for k, v in sorted(reasons.items())),
                        "; ".join(f"{k}: {v}" for k, v in sorted(examples.items())))
        if deferred:
            counts["patient_retried_slowly"] = len(deferred)
        if failed_transient:
            counts["patient_retry_next_sync"] = len(failed_transient)
        if retry_before:
            counts["patient_retry_from_last_sync"] = len(retry_before)
        if disabled_extras:
            counts["extras_unavailable"] = sorted(disabled_extras)

    def _retry_list(self) -> list[str]:
        try:
            v = json.loads(self.db.meta_get("patients_retry") or "[]")
            return [str(x) for x in v if x][:RETRY_MAX] if isinstance(v, list) else []
        except ValueError:
            return []

    def _save_retry_list(self, ids):
        self.db.meta_set("patients_retry", json.dumps(sorted(set(ids))[:RETRY_MAX]))

    # ------------------------------------------------- documented extras --
    def _pull_more(self, c: DentistPlusClient, s: dict, counts: dict):
        """Dictionaries for the automatic transfer, Dentist Plus payments for «Сверка», the doctors' schedule.
        Each part is optional: an error is noted in the sync log and the rest goes on."""
        today = date.today()
        start = today - timedelta(days=int(s["days_back"]))
        end = today + timedelta(days=int(s["days_forward"]))
        hourly = self._due("dp_dicts_at")
        if hourly:
            for key, path in (("dp_chairs", "chairs"), ("dp_record_statuses", "record_statuses")):
                try:
                    items = [x for x in c.paged(path, per_page=200, max_pages=10) if isinstance(x, dict)]
                    self.db.meta_set(key, json.dumps(items, ensure_ascii=False))
                except ApiError as e:
                    counts[f"{path}_error"] = str(e)
            self.db.meta_set("dp_dicts_at", str(int(time.time())))

        self._set(phase="Оплаты Dentist Plus…")
        try:
            pays = list(c.paged("payments", {"date_from": start.isoformat(), "date_to": end.isoformat()}, per_page=200))
            self._save_payments(start.isoformat(), end.isoformat(), pays)
            counts["dp_payments"] = len(pays)
        except ApiError as e:
            counts["payments_error"] = str(e)

        if hourly or not self.db.one("SELECT 1 AS x FROM dp_schedule LIMIT 1"):
            self._set(phase="Расписание врачей…")
            far = self._due("dp_schedule_far_at", SCHEDULE_FAR_EVERY)
            s_end = end if far else min(end, today + timedelta(days=NEAR_DAYS))
            # 3.12.2: the past days of the visits too (the hours over a doctor's column on a past day), once a day
            past = self._due("dp_schedule_past_at", SCHEDULE_FAR_EVERY)
            s_start = start if past else today - timedelta(days=7)
            try:
                n = self._pull_schedule(c, min(s_start, today - timedelta(days=7)), s_end)
                if far:
                    self.db.meta_set("dp_schedule_far_at", str(int(time.time())))
                if past:
                    self.db.meta_set("dp_schedule_past_at", str(int(time.time())))
                counts["dp_schedule"] = n["received"]
                counts["dp_schedule_saved"] = n["saved"]
                if n["skipped"]:
                    counts["dp_schedule_skipped"] = n["skipped"]
                if n.get("failed"):
                    counts["dp_schedule_failed"] = n["failed"]  # {doctor id: "HTTP 404"}
            except ApiError as e:
                counts["schedule_error"] = str(e)

    def _due(self, key, every=HOURLY):
        try:
            return time.time() - int(self.db.meta_get(key) or 0) >= every
        except ValueError:
            return True

    def _far_due(self, end: date) -> bool:
        """The far months of visits: once in FAR_EVERY, and at once when the horizon grew (the update to 3.7.3)."""
        if (self.db.meta_get("visits_far_to") or "") < (end - timedelta(days=7)).isoformat():
            return True
        return self._due("visits_far_at", FAR_EVERY)

    def _save_payments(self, a, b, pays):
        now = utcnow()
        end = (date.fromisoformat(b) + timedelta(days=1)).isoformat()
        with self.db.tx() as cx:
            cx.execute("DELETE FROM dp_payments WHERE date >= ? AND date < ?", (a, end))
            for p in pays:
                if not isinstance(p, dict) or p.get("id") is None:
                    continue
                cx.execute("INSERT OR REPLACE INTO dp_payments VALUES(?,?,?,?,?,?,?,?)",
                           (str(p["id"]), str(p.get("date") or "")[:19], _num(get(p, "sum", "amount", default=0)),
                            as_id(get(p, "client_id", "patient_id")), as_id(p.get("visit_id")),
                            str(p.get("payment_type") or ""), json.dumps(p, ensure_ascii=False), now))

    def _pull_schedule(self, c: DentistPlusClient, a: date, b: date) -> int:
        """GET /schedule per doctor in windows of up to 31 days (the answer is capped at 100 rows).
        Review 2026-11 (В3): a doctor whose schedule fails is logged (id, HTTP code) and keeps the rows saved before;
        the others go on. Only doctors of GET /doctors are asked."""
        doctors = self.db.active_doctor_ids()
        rows = []
        failed: dict[str, str] = {}

        def fetch(doc, x, y):
            items = c.request("schedule", {"doctor_id": doc, "date_from": x.isoformat(), "date_to": y.isoformat()})
            items = items if isinstance(items, list) else (c._items(items)[0] if isinstance(items, dict) else [])
            if len(items) >= SCHEDULE_LIMIT and x < y:
                mid = x + (y - x) // 2
                return fetch(doc, x, mid) + fetch(doc, mid + timedelta(days=1), y)
            return [i for i in items if isinstance(i, dict)]

        for doc in doctors:
            got = []
            try:
                x = a
                while x <= b:
                    y = min(b, x + timedelta(days=30))
                    got += fetch(doc, x, y)
                    x = y + timedelta(days=1)
            except OfflineError:
                raise
            except ApiError as e:
                failed[str(doc)] = f"HTTP {e.status}" if e.status else str(e)[:120]
                log.warning("schedule of doctor %s not loaded: %s", doc, failed[str(doc)])
                continue
            rows += got
        now = utcnow()
        skipped = 0
        with self.db.tx() as cx:
            keep = sorted(failed)
            cx.execute(f"DELETE FROM dp_schedule WHERE day >= ? AND day <= ? AND doctor_id NOT IN ({','.join('?' * len(keep))})",
                       (a.isoformat(), b.isoformat(), *keep))
            for r in rows:
                day, doc = str(r.get("day") or "")[:10], as_id(r.get("doctor_id"))
                if not day or not doc or not r.get("time_from") or not r.get("time_to"):
                    skipped += 1  # 3.7.1: counted, so «пришло» = «сохранено» + «пропущено» in the sync log
                    continue
                cx.execute("INSERT OR REPLACE INTO dp_schedule VALUES(?,?,?,?,?,?,?)",
                           (doc, day, as_id(r.get("chair_id")) or "", as_id(r.get("branch_id")),
                            str(r["time_from"])[:5], str(r["time_to"])[:5], now))
            saved = cx.execute("SELECT COUNT(*) FROM dp_schedule WHERE day >= ? AND day <= ?",
                               (a.isoformat(), b.isoformat())).fetchone()[0]
        return {"received": len(rows), "saved": saved, "skipped": skipped, **({"failed": failed} if failed else {})}


def diagnostics(s: dict, db=None) -> dict:
    """Sample every endpoint once — used in Settings to see real field names."""
    if db is not None:
        import dp_main
        why = dp_main.blocked_reason(db)
        if why:
            return {"auth": why}
    password = config.unprotect(s.get("pass_enc", ""))
    if not s.get("login") or not password:
        return {"auth": "Сначала укажите логин и пароль API и нажмите «Сохранить»"}
    c = DentistPlusClient(s["base_url"], s["login"], password)
    out = {}
    try:
        c.auth()
        out["auth"] = "OK"
    except ApiError as e:
        return {"auth": f"Ошибка: {e}"}
    today = date.today().isoformat()
    probes = [("branches", {}), ("doctors", {}),
              ("visits", {s["visit_from_param"]: today, s["visit_to_param"]: today}),
              ("patients", {"per_page": 2})]
    first_patient = None
    for path, params in probes:
        try:
            data = c.request(path, {**params, "page": 1, "per_page": 3})
            items, _, _ = c._items(data)
            out[path] = {"count_on_page": len(items), "sample": items[:2],
                         "envelope_keys": list(data.keys()) if isinstance(data, dict) else "list"}
            if path == "visits" and items:
                first_patient = visit_fields(items[0])["patient_id"]
            if path == "patients" and items and not first_patient:
                first_patient = str(items[0].get("id"))
        except ApiError as e:
            out[path] = f"Ошибка: {e}"
    if first_patient:
        try:
            out[f"patients/{first_patient}"] = c.request(f"patients/{first_patient}")
        except ApiError as e:
            out[f"patients/{first_patient}"] = f"Ошибка: {e}"
        for ex in s.get("patient_extras", []):
            params = {k: str(v).replace("{id}", first_patient) for k, v in (ex.get("params") or {}).items()}
            try:
                out[ex["path"]] = c.request(ex["path"].replace("{id}", first_patient), {**params, "per_page": 3})
            except ApiError as e:
                out[ex["path"]] = f"Ошибка: {e}"
    return out
