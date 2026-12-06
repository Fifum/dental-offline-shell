"""Offline shell over Dentist Plus: schedule, patient cards and front-desk work without internet."""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
from db import DB  # noqa: E402

logging.basicConfig(filename=str(config.LOG_PATH), level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _acting_user():
    """М18: the calling employee; None only for the program itself (background jobs, startup). A network request
    without a checked employee raises — the checks below (`u is None or …`) never let it through."""
    from auth import acting_user
    return acting_user()


def _local_only(what):
    """М20: only in the program's window on this computer, not from a session on another device."""
    from auth import local_call
    if not local_call():
        raise ValueError(f"{what} можно только на этом компьютере, в окне программы")


def _eq_ai_ask(task, text):
    """3.18: the AI set in «Голос и ИИ» (on this computer or a service), for the picture of a new piece of equipment."""
    import ai  # noqa: PLC0415
    if not ai.enabled():
        raise ValueError("ИИ выключен")
    return ai.generate(task, text, base=False, timeout=120, max_chars=40)


def _dt(v) -> str:
    """«02.12 16:40» from «2026-12-02 16:40:05» or «2026-12-02T16:40:05» (3.24: the cards of «Настройки → Обзор»)."""
    v = str(v or "")
    return f"{v[8:10]}.{v[5:7]} {v[11:16]}" if len(v) >= 16 else v


class Api:
    """Methods exposed to the web UI as window.pywebview.api.*"""

    def __init__(self, db: DB, worker):
        from local import Local
        import catalog
        self._db = db
        self._worker = worker
        from fiscal import Fiscal
        from stock import Stock
        self._local = Local(db)
        self._cloud = None          # cloud.Cloud, set by start_platform (or made on first use)
        self._cloud_worker = None
        self._stock_cloud = None    # 3.13: stock_cloud.StockCloud (the phones of the staff), set by start_platform
        self._stock_cloud_worker = None
        self._stock = Stock(db)
        self._stock.ai_ask = _eq_ai_ask  # 3.18: the AI of the program chooses the picture of new equipment
        self._fiscal = Fiscal(db)
        from accounting import Accounting
        from marketing import Marketing
        from reports import Reports
        from shifts import Shifts
        self._reports = Reports(db)
        from director import Director
        self._dir = Director(db, self._reports)
        self._shifts = Shifts(db)
        self._acc = Accounting(db)
        self._mk = Marketing(db)
        from crm import CRM
        self._crm = CRM(db, self._local, self._mk)
        from waitlist import Waitlist
        self._wait = Waitlist(db)
        from sterilization import Sterilization
        self._steril = Sterilization(db)
        from perio import Perio
        self._perio = Perio(db)
        from files import Files
        self._files = Files(db)
        from instruments import Instruments  # 3.33: «Инструменты» — instruments, sets, their sterility; videos of the cards
        self._ins = Instruments(db, self._stock)
        from knowledge import Knowledge  # 3.34 «База знаний»: lessons linked to the cards (moves the 3.33 videos in)
        self._kb = Knowledge(db, self._files)
        self._steril.on_saved = lambda row, who: self._ins.on_cycle(row, who)
        self._steril.sets_named = lambda: {x["id"]: f"{x['inv_number']} {x['name']}" for x in self._ins._set_rows(True)}
        from forms import Forms
        from tablet import Tablets
        self._forms = Forms(db, self._local)
        self._tablets = Tablets(db)
        from plans import Plans
        self._plans = Plans(db, self._local, self._forms)
        from taxcert import TaxCerts
        self._tax = TaxCerts(db)
        from lab import Lab
        from loyalty import Loyalty
        self._lab = Lab(db)
        self._loyal = Loyalty(db)
        from finance import Finance
        self._fin = Finance(db, self._local, self._loyal)
        from cash_transfer import CashTransfers  # 3.22: «Передача денежных средств»
        self._ct = CashTransfers(db, self._fin)
        from consents import Consents
        self._consents = Consents(db)
        from daily import Daily
        self._daily = Daily(db, self._acc, self._fin)
        # 3.4: time tracking, the administrators' motivation (it adds to the payroll), the week and month report
        from timesheet import Timesheet
        from motivation import Motivation
        from finreport import PeriodReports
        self._ts = Timesheet(db)
        from staff_tasks import StaffTasks  # 3.27: «Задачи» — the bell at the top and the phone
        self._tasks = StaffTasks(db)
        self._mot = Motivation(db, self._dir)
        self._acc.bonus_fn = self._mot.bonuses
        self._prep = PeriodReports(db, self)
        # 3.5: write-off by Dentist Plus visits, places of the stock (on Stock) and the cost of services
        from stock_auto import StockAuto
        self._sauto = StockAuto(db, self._stock, self._acc)
        # 3.10: the nurse's stock — requests, consumption waiting for a manager's approval
        from stock_flow import StockFlow
        self._sflow = StockFlow(db, self._stock, self._files)
        # 3.6: treatment plan statuses for sales, the call list for abandoned plans, the reports
        from plan_status import PlanStatus
        self._pst = PlanStatus(db, self._local, self._crm, self._mk, self._sauto)
        self._crm.plan_hook = self._pst.after_task
        import updates  # 3.21: «Устанавливать обновления сами» — one setting of the clinic (replicated)
        updates.auto_schema(db)
        # 3.6.1: staff in the schedules, pay schemes and payouts by login, not by the local account id
        import staffref
        try:
            staffref.migrate(db)
        except Exception:  # noqa: BLE001 — never stops the start; the rows stay as they were and show as unknown
            import logging
            logging.getLogger("staffref").warning("staff references not converted", exc_info=True)
        demo_set = bool(config.load_settings().get("demo"))
        demo_on = demo_set and not db.has_real_data()  # К1: never demo over real data
        catalog.seed(db, demo=demo_on)
        import demo_sandbox
        try:  # 3.19.3: the demo is a sandbox (demo_sandbox.py)
            if demo_on and not demo_sandbox.active(db):  # just installed, or the demo began before 3.19.3: kept from now
                demo_sandbox.begin(db, late=True)
            elif not demo_set:
                demo_sandbox.forget(db)  # a copy left from a demo is never applied over real work
                demo_sandbox.once(db)  # what a demo left with an older version leaves now
        except Exception:  # noqa: BLE001 — never stops the start
            import logging
            logging.getLogger("demo").warning("demo sandbox", exc_info=True)
        if demo_on:
            self._demo_stock()

    def _demo_stock(self):
        """The demo's materials, lots and equipment — at the start of a demo program and (3.21.4) at once when the demo
        mode is turned on, not only after the program is opened again."""
        import demo
        demo.ensure_stock(self._stock)
        demo.ensure_stock_lots(self._stock)
        demo.ensure_instruments(self._stock)  # 3.33
        self._stock.fill_numbers()  # 3.14: the demo puts its materials in directly

    # ------------------------------------------------- stock and equipment --
    @staticmethod
    def _who():
        from auth import current_user_name
        return current_user_name()

    def stock_summary(self):
        from stock import EQ_STATUS, LOC_KINDS, MOVE_KINDS, UNITS
        locs = self._stock.locations()
        summ = self._stock.summary()
        if not self._eq_money():  # 3.13: the equipment's money only with «Бухгалтерия»
            summ.pop("eq_residual", None)
            summ.pop("eq_cost", None)
        return {**summ, "units": UNITS, "move_kinds": MOVE_KINDS, "eq_status": EQ_STATUS, "eq_money": self._eq_money(),
                "locations": [{"id": x["id"], "name": x["name"], "kind": x["kind"]} for x in locs], "loc_kinds": LOC_KINDS,
                "dp_link": self._sauto.settings()["mode"] != "off",  # 3.13: the stock is separate from Dentist Plus
                "eq_module": self._stock.eq_module()}  # 3.16: the rounding of sums, «Учёт стороннего оборудования»

    # ------------------------------------- 3.5: places, transfers, write-off by visits, cost --
    def _stock_me(self):
        _, u = self._my_perms()
        return (u or {}).get("login") or "", self._who()

    def stock_locations(self):
        return self._stock.locations()

    def stock_location_save(self, f):
        return self._stock.save_location(f if isinstance(f, dict) else {})

    def stock_location_delete(self, lid):
        return self._stock.delete_location(lid)

    def stock_transfer(self, f):
        """A transfer between places; 3.10: `request_ids` — the cabinets' requests it issues («Выдать в кабинет»)."""
        f = f if isinstance(f, dict) else {}
        did = self._stock.transfer(f, self._who())
        if f.get("request_ids"):
            self._sflow.issued(f.get("request_ids"), did, f.get("lines"))
        return did

    def stock_auto_settings(self):
        from stock_auto import MODES
        chairs = sorted({r["c"] for r in self._db.q("""SELECT chair AS c FROM visits_archive WHERE COALESCE(chair,'')<>''
                                                       UNION SELECT chair AS c FROM local_visits WHERE COALESCE(chair,'')<>''""")})
        return {**self._sauto.settings(), "modes": MODES, "locations": self._stock.locations(), "chairs": chairs[:100],
                "branches": self._db.branches()}

    def stock_auto_settings_save(self, f):
        return self._sauto.save_settings(f)

    def stock_visits(self, f=None):
        f = f if isinstance(f, dict) else {}
        return self._sauto.visits(f.get("from"), f.get("to"), f.get("status"))

    def stock_visit(self, vid):
        return self._sauto.visit(vid)

    def stock_visit_save(self, vid, services, location=None):
        return self._sauto.save_services(vid, services, location)

    def stock_visit_confirm(self, ids):
        login, name = self._stock_me()
        return self._sauto.confirm(ids, login, name)

    def stock_visit_revert(self, vid):
        login, name = self._stock_me()
        return self._sauto.revert(vid, login, name)

    def stock_visit_skip(self, vid, note=""):
        return self._sauto.skip(vid, note)

    def stock_visit_restore(self, vid):
        return self._sauto.restore(vid)

    def service_costs(self, month=None):
        return self._sauto.costs(month)

    def service_cost_save(self, f):
        return self._sauto.save_cost(f)

    def stock_cost_settings_save(self, f):
        return self._sauto.save_cost_settings(f)

    def _stock_view(self, rows):
        """2.14.1: the balance «по документам» is the accountant's view — only with the «Бухгалтерия» right."""
        if "accounting" in self._my_perms()[0]:
            return rows
        for r in rows if isinstance(rows, list) else [rows]:
            if r:
                r.pop("balance_doc", None)
                r.pop("value_doc", None)
        return rows

    def materials(self, q="", only_low=False, only_expiring=False, location=None):
        return self._stock_view(self._stock.materials(q, bool(only_low), only_expiring=bool(only_expiring), location=location))

    def stock_lots(self, mid):
        return self._stock.lots(mid)

    def stock_expired(self):
        return self._stock.expired_lines()

    def purchase_list(self, cover_days=30):
        return self._stock.purchase_list(cover_days)

    def stock_scan(self, code):
        return self._stock.scan(code)

    def material(self, mid):
        """The material and, for its card (3.13), what this employee may do there."""
        m = self._stock_view(self._stock.material(mid))
        if m:
            perms, _, _, direct, _ = self._stock_rights()
            u = _acting_user()
            m["can"] = {"edit": "stock_edit" in perms, "ops": bool(perms & {"stock_edit", "stock_ops"}), "direct": direct,
                        "photo": bool(perms & {"stock_edit", "stock_ops"}),
                        # 3.21.2: deleting the card — the director only (delete_material checks it again)
                        "delete": "stock_edit" in perms and (u is None or u.get("role") == "director")}
            if not perms & {"stock_view", "stock_edit"}:  # 3.14: the orders (prices of suppliers) — for the stock's own people
                m["orders"] = []
        return m

    # ------------------------------------------------------ 3.14: the material card --
    def material_set(self, mid, field, value):
        """Минимальный и оптимальный остаток, срок поставки, основной поставщик — saved at once from the card."""
        return self._stock.material_set(mid, field, value)

    def material_qr(self, mid):
        """The label of a material: its barcode (EAN-13 of the box or the internal one) and the QR with its number."""
        import crm
        m = self._stock.db.one("SELECT * FROM materials WHERE id=?", (str(mid or ""),))
        if not m:
            raise ValueError("Материал не найден")
        clinic = (config.load_settings().get("clinic") or {}).get("name") or config.BRAND.get("name") or ""
        text = self._stock.material_qr_text(m, clinic)
        import barcodes
        bar = m["barcode"] or ""
        ean = bar if barcodes.valid_ean(bar) else ("" if bar else barcodes.internal_ean(m["id"]))
        return {"text": text, "png": crm.qr_data_uri(text), "link": text.startswith("https://"), "clinic": clinic,
                "number": m["number"] or "", "name": m["name"], "code": m["code"] or "", "barcode": bar, "ean": ean,
                "ean_svg": barcodes.ean_svg(ean) if ean else "", "ean_internal": bool(ean and ean != bar)}

    def material_stickers(self, ids):
        """3.32.1 «Печать наклеек»: the stickers of the materials on the screen, in its order (the QR, the number, the name)."""
        import crm
        clinic = (config.load_settings().get("clinic") or {}).get("name") or config.BRAND.get("name") or ""
        out = []
        for mid in list(ids or [])[:1000]:
            m = self._stock.db.one("SELECT * FROM materials WHERE id=?", (str(mid),))
            if m:
                text = self._stock.material_qr_text(m, clinic)
                out.append({"id": m["id"], "png": crm.qr_data_uri(text), "number": m["number"] or m["code"] or "",
                            "name": m["name"], "clinic": clinic, "link": text.startswith("https://")})
        return out

    def material_label(self, mid):
        """«Печать наклейки»: a material without a barcode gets its internal EAN-13 written down first."""
        return self.material_qr(self._stock.material_label(mid))

    def material_doc_add(self, mid, kind, name, data_b64, title=""):
        import files
        perms, _ = self._my_perms()
        if kind != "photo" and "stock_edit" not in perms:
            raise ValueError("Документы материала загружает кладовщик или администратор склада")
        if not self._db.one("SELECT 1 AS x FROM materials WHERE id=? AND active=1", (str(mid or ""),)):
            raise ValueError("Материал не найден или убран из справочника")
        fr = self._files.add_stock_file(name, files.b64_bytes(data_b64), self._who())
        self._stock.material_doc_add(mid, kind, title or fr.get("title") or name, fr["id"], self._who())
        return self.material(mid)

    def material_doc_delete(self, did):
        return self.material(self._stock.material_doc_delete(did))

    def material_doc_open(self, did):
        d = self._stock.material_doc_file(did)
        return {**self._files.stock_photo(d["file_id"]), "title": d["title"]}

    # ---------------------------------------- 3.33 «Инструменты» and «Как обрабатывать» (videos and instructions) --
    def instruments(self, q="", kind="", place="", media=""):
        return self._ins.register(q, kind, place, media)

    def instrument(self, eid):
        e = self._ins.card(eid, money=self._eq_money())
        perms = set(self._my_perms()[0])
        e["can_edit"] = "equipment" in perms
        e["locations"] = [{"id": x["id"], "name": x["name"]} for x in self._stock.locations()]
        return e

    def instrument_save(self, f):
        return self.instrument(self._ins.save(f if isinstance(f, dict) else {}, self._who(), self._eq_money()))

    def instrument_receipt(self, f):
        return self.instrument(self._ins.receipt(f if isinstance(f, dict) else {}, self._who()))

    def instrument_move(self, f):
        return self.instrument(self._ins.move(f if isinstance(f, dict) else {}, self._who()))

    def instrument_writeoff(self, f):
        return self.instrument(self._ins.writeoff(f if isinstance(f, dict) else {}, self._who()))

    def instrument_to_equipment(self, eid):
        return {"id": self._ins.to_equipment(eid, self._who())}

    def equipment_to_instruments(self, eid):
        return {"id": self._ins.to_instruments(eid, self._who())}

    def instrument_moves(self, kind="", year=None):
        return self._ins.moves(kind=kind or None, year=year or None)

    def instrument_sets(self, q=""):
        return self._ins.sets(q)

    def instrument_set(self, sid):
        s = self._ins.set_card(sid)
        s["can_edit"] = "equipment" in set(self._my_perms()[0])
        s["locations"] = [{"id": x["id"], "name": x["name"]} for x in self._stock.locations()]
        return s

    def instrument_set_save(self, f):
        return self.instrument_set(self._ins.set_save(f if isinstance(f, dict) else {}, self._who()))

    def instrument_set_mark(self, sid, state, note=""):
        return self._ins.set_mark(sid, state, self._who(), note)

    def instrument_set_delete(self, sid):
        return {"id": self._ins.set_delete(sid, self._who())}

    def instrument_media(self):
        r = self._ins.media_overview()
        th = self._files.stock_thumbs([v["file_id"] for v in r["latest"] if v.get("file_id")])
        for v in r["latest"]:
            v["thumb"] = th.get(v.get("file_id"))
        return r

    def instrument_settings_save(self, f):
        return {"sterile_days": self._ins.set_sterile_days((f or {}).get("sterile_days"), self._who())}

    def steril_sets(self):
        return self._ins.steril_sets()

    def _media_owner(self, owner, oid, write=False):
        """The card a video or an instruction belongs to, checked: equipment (instruments and sets too) by «Оборудование»,
        a material by the rights of the stock (to add: «Склад: справочник»)."""
        perms = set(self._my_perms()[0])
        oid = str(oid or "")
        if owner == "material":
            if write and "stock_edit" not in perms:
                raise ValueError("Видео и инструкции материала загружает кладовщик или администратор склада")
            if not perms & {"stock_view", "stock_edit", "stock_ops", "stock_request", "equipment"}:
                raise ValueError("Нет доступа к складу")
            if not self._db.one("SELECT 1 AS x FROM materials WHERE id=? AND active=1", (oid,)):
                raise ValueError("Материал не найден или убран из справочника")
            return "material", oid
        if write and "equipment" not in perms:
            raise ValueError("Видео и инструкции загружает тот, у кого есть право «Оборудование»")
        if not perms & {"equipment", "stock_view", "stock_ops", "stock_edit", "stock_request"}:
            raise ValueError("Нет доступа к оборудованию")
        if write:
            self._stock._eq_live(oid)
        elif not self._db.one("SELECT 1 AS x FROM equipment WHERE id=?", (oid,)):
            raise ValueError("Карточка не найдена")
        return "equipment", oid

    def media_docs(self, owner, oid):
        owner, oid = self._media_owner(owner, oid)
        rows = self._ins.media_docs(owner, oid)
        thumbs = self._files.stock_thumbs([r["file_id"] for r in rows if r["video"] and r.get("file_id")])
        for r in rows:
            r["thumb"] = thumbs.get(r.get("file_id"))
            r["here"] = bool(r.get("file_id") and self._files.stock_file_path(r["file_id"]))
        return {"rows": rows, "can_edit": "equipment" in set(self._my_perms()[0]) if owner == "equipment"
                else "stock_edit" in set(self._my_perms()[0])}

    def media_upload_begin(self, owner, oid, name, size, title=""):
        import media
        owner, oid = self._media_owner(owner, oid, True)
        return {"id": media.UPLOADS.begin(name, size, {"owner": owner, "oid": oid, "title": str(title or "")[:200]}, self._who()),
                "chunk": 4 * 1024 * 1024}

    def media_upload_chunk(self, uid, offset, data_b64):
        import files
        import media
        return {"got": media.UPLOADS.chunk(uid, offset, files.b64_bytes(data_b64))}

    def media_upload_cancel(self, uid):
        import media
        media.UPLOADS.drop(uid)
        return True

    def media_upload_end(self, uid):
        """The whole clip is here: it is made small in the background (media_job says how far); then it is a document «Видео»
        of the card."""
        import media
        u = media.UPLOADS.finish(uid)
        return {"job": media.JOBS.add(u["path"], u["name"], u["size"], self._video_done(u), u["meta"].get("title") or "")}

    def _video_done(self, u):
        def done(path, info):
            import media
            from pathlib import Path
            m = u["meta"]
            title = (m.get("title") or Path(u["name"]).stem or "Видео")[:200]
            fr = self._files.add_stock_video(path, u["name"], info, u["who"])
            if m["owner"] == "material":
                did = self._stock.material_doc_add(m["oid"], "video", title, fr["id"], u["who"])
                table = "material_docs"
            else:
                did = self._stock.equipment_doc_add(m["oid"], "video", title, fr["id"], u["who"])
                table = "equipment_docs"
            mj = json.loads(media.media_json(info, fr["size"]))
            mj["kb"] = "review"  # 3.34: a clip of a phone waits for the director (Knowledge.migrate), as a nurse's proposal does
            with self._db.tx() as c:
                c.execute(f"UPDATE {table} SET media=? WHERE id=?", (json.dumps(mj, ensure_ascii=False), did))
            try:  # 3.34: a clip taken on a phone is a lesson «На проверке» of «База знаний» at once; the director publishes it
                self._kb.migrate()
            except Exception:  # noqa: BLE001 — made at the next start
                log.exception("kb migrate")
            return {"doc": did, "owner": m["owner"], "id": m["oid"], "size": fr["size"]}
        return done

    def media_job(self, jid):
        import media
        return media.JOBS.get(jid)

    def media_pdf_add(self, owner, oid, name, data_b64, title=""):
        """«Загрузить видео или инструкцию» — an instruction (PDF): a document «Инструкция» of the card with its pages."""
        import files
        import media
        owner, oid = self._media_owner(owner, oid, True)
        data = files.b64_bytes(data_b64)
        if not data.startswith(b"%PDF"):
            raise ValueError("Инструкцию добавьте в PDF (видео — файлом MP4 или MOV)")
        fr = self._files.add_stock_file(name, data, self._who())
        t = str(title or "").strip()[:200] or fr.get("title") or "Инструкция"
        if owner == "material":
            did = self._stock.material_doc_add(oid, "manual", t, fr["id"], self._who())
            table = "material_docs"
        else:
            did = self._stock.equipment_doc_add(oid, "manual", t, fr["id"], self._who())
            table = "equipment_docs"
        with self._db.tx() as c:
            c.execute(f"UPDATE {table} SET media=? WHERE id=?", (media.media_json({}, len(data), media.pdf_pages(data)), did))
        return self.media_docs(owner, oid)

    def media_open(self, owner, did):
        """A video: its signed address on this computer (and the poster); an instruction: the PDF for the viewer."""
        import media
        table = "material_docs" if owner == "material" else "equipment_docs"
        col = "material_id" if owner == "material" else "equipment_id"
        d = self._db.one(f"SELECT * FROM {table} WHERE id=? AND deleted=0", (str(did or ""),))
        if not d:
            raise ValueError("Видео или инструкция не найдены")
        self._media_owner(owner, d[col])
        if d["kind"] != "video":
            return {**self._files.stock_photo(d["file_id"]), "title": d["title"], "video": False}
        if not self._files.stock_file_path(d["file_id"]):
            raise ValueError("Видео ещё не пришло на этот компьютер — подождите обмена с другими компьютерами клиники")
        thumb = self._files.stock_thumbs([d["file_id"]]).get(d["file_id"])
        return {"id": d["id"], "title": d["title"], "video": True, "url": media.url(d["file_id"]), "poster": thumb, "mime": "video/mp4"}

    def media_doc_delete(self, owner, did):
        table = "material_docs" if owner == "material" else "equipment_docs"
        col = "material_id" if owner == "material" else "equipment_id"
        d = self._db.one(f"SELECT * FROM {table} WHERE id=? AND deleted=0", (str(did or ""),))
        if not d:
            raise ValueError("Видео или инструкция не найдены")
        owner, oid = self._media_owner(owner, d[col], True)
        if owner == "material":
            self._stock.material_doc_delete(d["id"])
        else:
            self._stock.equipment_doc_delete(d["id"], self._who())
        return self.media_docs(owner, oid)

    def media_doc_rename(self, owner, did, title):
        table = "material_docs" if owner == "material" else "equipment_docs"
        col = "material_id" if owner == "material" else "equipment_id"
        d = self._db.one(f"SELECT * FROM {table} WHERE id=? AND deleted=0", (str(did or ""),))
        if not d:
            raise ValueError("Видео или инструкция не найдены")
        owner, oid = self._media_owner(owner, d[col], True)
        t = " ".join(str(title or "").split())[:200]
        if not t:
            raise ValueError("Напишите название")
        with self._db.tx() as c:
            c.execute(f"UPDATE {table} SET title=? WHERE id=?", (t, d["id"]))
        return self.media_docs(owner, oid)

    # ----------------------------------------------------------------------------------- 3.34 «База знаний» --
    def _kb_me(self):
        """The person acting, as knowledge.py checks them: rights, the role (only the director approves), the position."""
        from auth import role_base, roles
        from knowledge import Me
        perms, u = self._my_perms()
        if u is None:
            return Me("", self._who(), perms, "director", "director", "Директор")
        role = u.get("role") or ""
        pos = (roles().get(role) or {}).get("title") or u.get("position") or ""
        return Me(u.get("login") or "", u.get("name") or self._who(), perms, role, role_base(role), pos)

    def kb_library(self, f=None):
        f = f or {}
        from auth import roles
        out = self._kb.library(self._kb_me(), **{k: str(f.get(k) or "") for k in ("q", "category", "model", "topic", "position", "status")})
        out["positions_all"] = sorted({v["title"] for k, v in roles().items() if v.get("title")})
        out["storage"] = self.kb_storage()
        return out

    def kb_lesson(self, lid):
        from auth import roles
        r = self._kb.lesson(self._kb_me(), lid)
        r["positions_all"] = sorted({v["title"] for v in roles().values() if v.get("title")})
        r["cloud"] = self._kb_cloud_usage()
        return r

    def kb_card(self, owner, oid):
        """The tab «Обучение и инструкции»: the lessons of the card and the card's own instructions (PDF)."""
        owner = "material" if owner == "material" else "equipment"
        self._media_owner(owner, oid)
        out = self._kb.for_card(self._kb_me(), owner, oid)
        out["pdfs"] = [d for d in self._ins.media_docs(owner, str(oid or "")) if not d["video"]]
        return out

    def kb_play(self, lid, vid=""):
        """The player: the version's signed address on this computer (or, «скачивать по запросу», from another computer of
        the clinic), the poster, where one stopped; the subtitles come by kb_subs."""
        import media
        r = self._kb.play(self._kb_me(), lid, vid)
        fid = r.get("video") or ""
        r["url"] = media.url(fid) if fid and self._kb_file_ready(fid) else ""
        if fid and not r["url"]:
            r["wait"] = "Видео ещё не пришло на этот компьютер — подождите обмена с другими компьютерами клиники"
        return r

    def _kb_file_ready(self, fid):
        if self._files.stock_file_path(fid):
            return True
        try:
            import kb_stream
            return kb_stream.available(self._db, fid)
        except Exception:  # noqa: BLE001
            return False

    def _media_resolve(self, fid):
        """/media/<file>: a file of the stock on this computer; 3.34: or a lesson's video streamed from another computer of the
        clinic («скачивать по запросу», kb_stream)."""
        found = self._files.stock_file_path(fid)
        if found:
            return found
        try:
            import kb_stream
            return kb_stream.resolve(self._db, fid)
        except LookupError as e:
            log.info("stream %s: %s", fid, e)
        except Exception:  # noqa: BLE001
            log.exception("stream %s", fid)
        return None

    def kb_subs(self, vid):
        v = self._kb._version(vid)
        self._kb.play(self._kb_me(), v["lesson_id"], v["id"])
        return {"vtt": v.get("subs") or "", "state": v.get("subs_state") or ""}

    def kb_progress(self, vid, pos, dur=0, ended=False):
        return self._kb.progress_save(self._kb_me(), vid, pos, dur, bool(ended))

    def kb_open(self, file_id):
        """A PDF of a lesson (or of the card) for the viewer."""
        fid = str(file_id or "")
        known = any(p.get("file_id") == fid for v in self._db.q("SELECT pdfs FROM kb_versions WHERE pdfs LIKE ?", (f"%{fid}%",))
                    for p in (json.loads(v["pdfs"] or "[]") or []))
        if not fid or not known:
            raise ValueError("Файл не найден")
        return self._files.stock_photo(fid)

    def kb_create(self, f):
        """«Добавить урок» — from the library or from a card (`owner`/`oid`: the lesson is linked to it, an equipment card by
        its model if it has one and «по модели» is chosen)."""
        f = dict(f or {})
        links = []
        owner, oid = str(f.get("owner") or ""), str(f.get("oid") or "")
        if owner and oid:
            owner, oid = self._media_owner("material" if owner == "material" else "equipment", oid)
            if owner == "material":
                links.append(("material", oid))
                f.setdefault("category", "material")
            else:
                e = self._db.one("SELECT model, section FROM equipment WHERE id=?", (oid,)) or {}
                if f.get("by_model") and (e.get("model") or "").strip():
                    links.append(("model", e["model"]))
                    f.setdefault("model", e["model"])
                else:
                    links.append(("equipment", oid))
                f.setdefault("category", "instrument" if (e.get("section") or "") in ("instrument", "set") else "equipment")
        return self._kb.create(self._kb_me(), f, links)

    def kb_save(self, lid, f):
        return self._kb.save(self._kb_me(), lid, f or {})

    def kb_version_new(self, lid, note=""):
        return self._kb.version_new(self._kb_me(), lid, note)

    def kb_upload_begin(self, vid, name, size):
        """The video of a version comes in pieces (media.UPLOADS), then it is made small in the background (kb_job)."""
        import media
        me = self._kb_me()
        v, _l = self._kb._editable_version(me, vid)
        return {"id": media.UPLOADS.begin(name, size, {"kb": v["id"]}, self._who()), "chunk": 4 * 1024 * 1024}

    def kb_upload_chunk(self, uid, offset, data_b64):
        import files
        import media
        if "kb" not in (media.UPLOADS.get(uid).get("meta") or {}):
            raise ValueError("Загрузка не найдена")
        return {"got": media.UPLOADS.chunk(uid, offset, files.b64_bytes(data_b64))}

    def kb_upload_cancel(self, uid):
        import media
        media.UPLOADS.drop(uid)
        return True

    def kb_upload_end(self, uid):
        import media
        me = self._kb_me()
        u = media.UPLOADS.finish(uid)
        vid = (u.get("meta") or {}).get("kb")
        if not vid:
            raise ValueError("Загрузка не найдена")
        self._kb._editable_version(me, vid)

        def done(path, info, u=u, me=me, vid=vid):
            fr = self._files.add_stock_video(path, u["name"], info, u["who"])
            r = self._kb.set_video(me, vid, fr["id"], media.media_json(info, fr["size"]))
            self._kb_subs_job(vid)
            return {**r, "size": fr["size"]}
        return {"job": media.JOBS.add(u["path"], u["name"], u["size"], done, Path(u["name"]).stem)}

    def kb_job(self, jid):
        import media
        return media.JOBS.get(jid)

    def kb_pdf_add(self, vid, name, data_b64, title=""):
        import files
        import media
        me = self._kb_me()
        self._kb._editable_version(me, vid)
        data = files.b64_bytes(data_b64)
        if not data.startswith(b"%PDF"):
            raise ValueError("Инструкцию добавьте в PDF")
        fr = self._files.add_stock_file(name, data, self._who())
        return self._kb.pdf_add(me, vid, fr["id"], str(title or "").strip() or Path(str(name or "")).stem or "Инструкция",
                                media.pdf_pages(data), len(data))

    def kb_pdf_remove(self, vid, file_id):
        return self._kb.pdf_remove(self._kb_me(), vid, file_id)

    def kb_subs_save(self, vid, vtt):
        return self._kb.subs_set(self._kb_me(), vid, vtt, "edited")

    def kb_subs_make(self, vid):
        """«Сделать субтитры заново» from the speech of the video (in the background)."""
        v, _l = self._kb._editable_version(self._kb_me(), vid)
        if not v.get("video_file_id"):
            raise ValueError("Сначала загрузите видео")
        self._kb_subs_job(v["id"])
        return {"state": "work"}

    def _kb_subs_job(self, vid):
        """The subtitles of a new video, made from its speech in the background (faster-whisper); a computer without the
        model leaves them for a person to write."""
        import threading

        def run():
            from knowledge import make_vtt
            try:
                v = self._kb._version(vid)
                found = self._files.stock_file_path(v.get("video_file_id") or "")
                if not found:
                    return
                self._kb.subs_state(vid, "work")
                import speech
                segs = speech.subtitles(found[0])
                if segs:
                    self._kb.subs_set(None, vid, make_vtt(segs), "auto")
                else:
                    self._kb.subs_state(vid, "none")
            except ValueError as e:
                log.info("subtitles of %s: %s", vid, e)
                self._kb.subs_state(vid, "nomodel")
            except Exception:  # noqa: BLE001
                log.exception("subtitles of %s", vid)
                self._kb.subs_state(vid, "error")
        threading.Thread(target=run, name="kb-subs", daemon=True).start()

    def kb_send(self, lid):
        return self._kb.send(self._kb_me(), lid)

    def kb_approve(self, lid):
        return self._kb.approve(self._kb_me(), lid)

    def kb_return(self, lid, note=""):
        return self._kb.return_back(self._kb_me(), lid, note)

    def kb_archive(self, lid, on=True):
        return self._kb.archive(self._kb_me(), lid, bool(on))

    def kb_delete(self, lid):
        return self._kb.delete(self._kb_me(), lid)

    def kb_link_add(self, lid, kind, target):
        return self._kb.link_add(self._kb_me(), lid, kind, target)

    def kb_link_remove(self, link_id):
        return self._kb.link_remove(self._kb_me(), link_id)

    def kb_targets(self, q=""):
        """What a lesson can be linked to: materials, equipment, instruments and sets, models — by a search."""
        qk = " ".join(str(q or "").lower().replace("ё", "е").split())
        out = []
        for e in self._db.q("SELECT id, name, inv_number, model, section FROM equipment WHERE status<>'written_off' ORDER BY name"):
            hay = f"{e['name']} {e['inv_number'] or ''} {e['model'] or ''}".lower().replace("ё", "е")
            if not qk or qk in hay:
                out.append({"kind": "equipment", "target": e["id"], "title": e["name"], "sub": e["inv_number"] or "",
                            "kind_title": {"instrument": "Инструмент", "set": "Набор"}.get(e.get("section") or "", "Оборудование")})
        models = sorted({(e["model"] or "").strip() for e in self._db.q("SELECT model FROM equipment WHERE status<>'written_off'") if (e["model"] or "").strip()})
        out += [{"kind": "model", "target": m, "title": f"Модель «{m}»", "sub": "все единицы этой модели", "kind_title": "Модель"}
                for m in models if not qk or qk in m.lower().replace("ё", "е")]
        for m in self._db.q("SELECT id, name, number FROM materials WHERE active=1 ORDER BY name"):
            if not qk or qk in f"{m['name']} {m['number'] or ''}".lower().replace("ё", "е"):
                out.append({"kind": "material", "target": m["id"], "title": m["name"], "sub": m["number"] or "", "kind_title": "Материал"})
        return out[:60]

    def _kb_cloud_usage(self):
        """What the lessons open outside the clinic take in the cloud of the stock (stock_cloud measures it) and its limit."""
        try:
            sc = self._scloud()
            return sc.kb_usage() if sc else {}
        except Exception:  # noqa: BLE001
            return {}

    def kb_outside(self, lid, on=True):
        """«Доступно вне клиники»: refused when the cloud of the stock would go past its limit."""
        usage = self._kb_cloud_usage()

        def fits(l):
            if not usage or not usage.get("limit"):
                return None
            v = self._kb._cur(l)
            if not v:
                return "Урок ещё не опубликован — открыть его вне клиники можно после утверждения"
            size = int(json.loads(v.get("media") or "{}").get("size") or 0)
            need = int(size * 0.45)  # the 480 px copy is about half of the 720 px video
            if usage.get("used", 0) + need > usage["limit"]:
                mb = lambda b: f"{b / 1024 ** 2:.0f} МБ"  # noqa: E731
                return (f"В облаке склада занято {mb(usage['used'])} из {mb(usage['limit'])} — копия этого урока (около "
                        f"{mb(need)}) не поместится. Выключите «Вне клиники» у другого урока.")
            return None
        return self._kb.outside_set(self._kb_me(), lid, bool(on), fits)

    def kb_journal(self):
        return self._kb.journal(self._kb_me())

    def kb_storage(self):
        """«Хранение»: the library on this computer, the disk, the mode «скачивать по запросу», the cloud."""
        import shutil
        from config import data_dir
        st = self._kb.storage()
        du = shutil.disk_usage(str(data_dir()))
        st.update({"disk_free": du.free, "disk_total": du.total, "mode": self._kb_mode(), "cloud": self._kb_cloud_usage()})
        try:
            import kb_stream
            st["cache"] = kb_stream.usage()
        except Exception:  # noqa: BLE001
            st["cache"] = {"files": 0, "bytes": 0}
        return st

    def _kb_mode(self):
        r = self._db.one("SELECT v FROM sync_state WHERE k='kb_mode'")
        return (r or {}).get("v") or "all"

    def kb_storage_save(self, f):
        """«Хранить все видео» or «Скачивать по запросу» — of this computer only (not replicated)."""
        mode = "demand" if str((f or {}).get("mode") or "") == "demand" else "all"
        with self._db.tx() as c:
            c.execute("INSERT OR REPLACE INTO sync_state(k, v) VALUES('kb_mode', ?)", (mode,))
        return self.kb_storage()


    def material_analog_add(self, mid, other):
        self._stock.analog_add(mid, other, self._who())
        return self._stock.analogs(mid)

    def material_analog_delete(self, mid, other):
        self._stock.analog_delete(mid, other)
        return self._stock.analogs(mid)

    def stock_orders(self, f=None):
        f = f if isinstance(f, dict) else {}
        from stock import ORDER_STATUS
        return {"orders": self._stock.orders(f.get("status"), bool(f.get("open"))), "statuses": ORDER_STATUS}

    def stock_order(self, oid):
        return self._stock.order(oid)

    def stock_order_save(self, f):
        """3.30: an order goes out as a purchase for the управляющий (up to the director's limit) or the director; someone who may
        approve it orders at once. Returns the order's id when ordered, else {status: pending, id, message}."""
        perms, login, name, _, _ = self._stock_rights()
        r = self._sflow.purchase(f if isinstance(f, dict) else {}, perms, login, name)
        if r["status"] == "approved":
            return r["order_id"]
        return {"status": "pending", "id": r["id"], "message": "Закупка отправлена на согласование — заказ появится, когда её согласуют"}

    def stock_order_cancel(self, oid):
        return self._stock.cancel_order(oid)

    def save_material(self, f):
        return self._stock.save_material({**f, "_user": self._who()})

    def delete_material(self, mid):
        """3.21.2: only the director deletes a material card (a clinic asked: no machinations with the stock); the journal
        names the card (not its id), so it is clear later what was deleted and by whom."""
        self._director("Удалять карточки материалов")
        m = self._stock.delete_material(mid)
        if m:
            self._journal("Удаление карточки материала", f"«{m['name']}»" + (f", № {m['number']}" if m.get("number") else "")
                          + (f", арт. {m['code']}" if m.get("code") else ""))
        return True

    def suppliers(self):
        return self._stock.suppliers()

    def save_supplier(self, f):
        return self._stock.save_supplier(f)

    def delete_supplier(self, sid):
        return self._stock.delete_supplier(sid)

    def stock_receive(self, f):
        """A receipt; with `pay` (a way from «Расходы за день») the purchase is also written down as today's expense,
        «без документа» when the receipt has no invoice (2.14.1)."""
        import daily
        f = f if isinstance(f, dict) else {}
        pay = f.get("pay") if f.get("pay") in daily.METHODS else None
        perms, u = self._my_perms()
        if pay and not perms & {"expenses_day", "accounting"}:
            raise ValueError("Записывать расходы за день может только сотрудник с правом «Расходы за день»")
        did = self._stock.receive(f, self._who())
        if pay:
            d = self._stock.doc(did)
            if d["total"] > 0:
                sup = d.get("supplier_name") or ""
                self._daily.save({"amount": d["total"], "category": "Материалы и закупки", "method": pay, "doc": not f.get("nodoc"),
                                  "comment": f"Приход на склад{' № ' + d['number'] if d['number'] else ''}{', ' + sup if sup else ''}"},
                                 self._who(), (u or {}).get("login") or "", "accounting" in perms)
        return did

    def stock_write_off(self, f):
        return self._stock.write_off(f, self._who())

    def stock_inventory(self, f):
        """3.30: what the count found less than the book waits for the управляющий (up to the limit) or the director, unless the
        one counting may approve it; the surplus is written at once."""
        perms, login, name, _, _ = self._stock_rights()
        r = self._stock.inventory(f, self._who(), hold=lambda total: not self._sflow.may_decide(perms, "shortage", total))
        if r.get("held"):
            r["shortage"] = self._sflow.shortage(r, login, name, (f or {}).get("comment") if isinstance(f, dict) else "")
        return r

    def stock_docs(self, kind=None):
        return self._stock.docs(kind)

    def stock_doc(self, did):
        return self._stock.doc(did)

    def stock_moves(self, f=None):
        f = f or {}
        return self._stock.moves(f.get("material_id"), f.get("from"), f.get("to"), f.get("kind"),
                                 location=f.get("location") if "location" in f and f.get("location") is not None else None)

    def norms(self, service_id=None):
        return self._stock.norms(service_id)

    def norm_services(self):
        """3.24.5: the services of «Нормы списания» for the stock's roles (a nurse, a storekeeper): code and title only —
        `services` (prices) needs «Счета», «Справочники» or «Документы»."""
        return [{"id": r["id"], "code": r["code"] or "", "title": r["title"] or "", "category": r["category"] or ""}
                for r in self._local.services("")]

    def save_norms(self, service_id, items):
        return self._stock.save_norms(service_id, items)

    # 3.13 «карточка оборудования»: the money (cost, depreciation, replacement) only for «Бухгалтерия» — never sent without it
    # and never taken from the form of someone without it.
    def _eq_money(self):
        return "accounting" in self._my_perms()[0]

    def equipment_list(self, q="", show_written_off=False):
        return self._stock.equipment_list(q, bool(show_written_off), money=self._eq_money())

    def equipment(self, eid):
        return self._stock.equipment(eid, money=self._eq_money())

    def equipment_card(self, eid):
        """The card with what its screen needs besides the equipment: places, lists, rights, the next inventory number."""
        from stock import EQ_CONDITION, EQ_DISPOSAL, EQ_DOC_KINDS, EQ_OWNERSHIP, EQ_STATUS
        perms, _ = self._my_perms()
        e = self.equipment(eid)
        if not e:
            raise ValueError("Оборудование не найдено")
        return {"e": e, "places": [{"id": x["id"], "name": x["name"]} for x in self._stock.locations() if x["id"]],
                "conditions": EQ_CONDITION, "ownerships": EQ_OWNERSHIP, "statuses": EQ_STATUS, "doc_kinds": EQ_DOC_KINDS,
                "disposals": EQ_DISPOSAL, "can": {"edit": "equipment" in perms and e["status"] != "written_off",
                                                   "money": "accounting" in perms}}

    def equipment_next_inv(self, category=""):
        return self._stock.next_inv(category)

    def save_equipment(self, f):
        """3.14: a new piece with its cost may write its payment down at once — into «Покупка оборудования» (not a cost of the
        month: the P&L takes the depreciation), on the day it was bought."""
        import accounting
        f = f if isinstance(f, dict) else {}
        pay = f.get("pay") if f.get("pay") in accounting.METHODS else None
        if pay and not self._eq_money():
            raise ValueError("Записать оплату оборудования может только сотрудник с правом «Бухгалтерия»")
        eid = self._stock.save_equipment(f, self._who(), money=self._eq_money())
        if not f.get("id") and isinstance(f.get("photos"), list):  # 3.16: the photos chosen in the form of a new piece
            for fid in self._stock.stock_photo_ids(f["photos"]):
                self._stock.equipment_photo_add(eid, fid, "", self._who())
        if pay and not f.get("id"):
            e = self._stock.equipment(eid)
            if e and (e["price"] or 0) > 0:
                self._acc.save_expense({"date": e["purchase_date"] or date.today().isoformat(), "category": accounting.CAPEX,
                                        "amount": e["price"], "method": pay,
                                        "comment": f"{e['name']}, инв. № {e['inv_number']}" if e["inv_number"] else e["name"]},
                                       self._who())
        return eid

    def equipment_event(self, f):
        return self.equipment(self._stock.equipment_event(f, self._who()))

    def equipment_set(self, f):
        return self.equipment(self._stock.equipment_set(f if isinstance(f, dict) else {}, self._who()))

    def equipment_inventory(self, f):
        return self.equipment(self._stock.equipment_inventory(f if isinstance(f, dict) else {}, self._who()))

    def equipment_inventory_batch(self, lines):
        """3.14 «Инвентаризация → Оборудование»: the rows that were checked, in one go."""
        return self._stock.equipment_inventory_batch(lines if isinstance(lines, list) else [], self._who())

    def equipment_inventory_log(self):
        return self._stock.equipment_inventory_log()

    def equipment_service_log(self, day_from=None, day_to=None):
        return self._stock.equipment_service_log(day_from, day_to)

    def equipment_replace_plan(self, f):
        return self.equipment(self._stock.equipment_replace_plan(f if isinstance(f, dict) else {}, self._who(), self._eq_money()))

    def equipment_dispose(self, f):
        return self.equipment(self._stock.equipment_dispose(f if isinstance(f, dict) else {}, self._who(), self._eq_money()))

    def write_off_equipment(self, f):
        return self.equipment(self._stock.write_off_equipment(f, self._who(), self._eq_money()))

    def equipment_doc_add(self, eid, kind, name, data_b64, title="", meta=None):
        """A document or a photo of the card. 3.16: `meta` — the number, the date, the term and the counterparty of a document
        («Добавить документ» of the section «Документы»)."""
        import files
        self._stock._eq_live(eid)  # nothing is stored for a piece that is gone
        if isinstance(meta, dict) and meta:  # checked before the file is stored
            from stock import _day
            dd_ = {k: _day(meta[k], t) for k, t in (("doc_date", "Дата документа"), ("valid_until", "Срок действия")) if meta.get(k)}
            if len(dd_) == 2 and dd_["valid_until"] < dd_["doc_date"]:
                raise ValueError("Срок действия раньше даты документа")
        fr = self._files.add_stock_file(name, files.b64_bytes(data_b64), self._who())
        did = self._stock.equipment_doc_add(eid, kind, title or fr.get("title") or name, fr["id"], self._who())
        if isinstance(meta, dict) and meta:
            self._stock.equipment_doc_save(did, {k: meta[k] for k in ("number", "doc_date", "valid_until", "counterparty") if k in meta}, self._who())
        return self.equipment(eid)

    # 3.16 «Документы» (mockup 13)
    def equipment_doc_save(self, did, f):
        return self._stock.equipment_doc_save(did, f, self._who())

    def equipment_doc_archive(self, ids, on=True):
        return self._stock.equipment_doc_archive(ids, bool(on), self._who())

    def equipment_doc_delete(self, did):
        return self.equipment(self._stock.equipment_doc_delete(did, self._who()))

    def equipment_doc_open(self, did):
        d = self._stock.equipment_doc_file(did)
        return {**self._files.stock_photo(d["file_id"]), "title": d["title"]}

    # 3.16: the photo gallery of the card — several photos from the computer, one main (the picture of the register). A photo is
    # made smaller and kept like the stock photos, so it goes to the other computers of the clinic.
    def equipment_photo_upload(self, name, data_b64):
        """A photo stored before its card exists (a new piece, a line of a receipt): its id and its preview."""
        import files
        ph = self._files.add_stock_photo(name, files.b64_bytes(data_b64), self._who())
        return {"file_id": ph["id"], "thumb": self._files.stock_thumbs([ph["id"]]).get(ph["id"])}

    def equipment_photo_add(self, eid, name, data_b64, main=False):
        import files
        self._stock._eq_live(eid)  # nothing is stored for a piece that is gone
        ph = self._files.add_stock_photo(name, files.b64_bytes(data_b64), self._who())
        self._stock.equipment_photo_add(eid, ph["id"], "", self._who(), bool(main))
        return self.equipment(eid)

    def equipment_photo_main(self, eid, file_id):
        return self.equipment(self._stock.equipment_photo_main(eid, file_id, self._who()))

    def equipment_photo_delete(self, eid, file_id):
        return self.equipment(self._stock.equipment_photo_delete(eid, file_id, self._who()))

    def equipment_qr(self, eid):
        """3.13: the QR of the inventory label (PNG) and what it holds."""
        import crm
        e = self._stock.equipment(eid, money=False)
        if not e:
            raise ValueError("Оборудование не найдено")
        clinic = (config.load_settings().get("clinic") or {}).get("name") or config.BRAND.get("name") or ""
        text = self._stock.qr_text(e, clinic)
        return {"text": text, "png": crm.qr_data_uri(text), "link": text.startswith("https://"), "clinic": clinic,
                "inv_number": e["inv_number"], "name": e["name"], "location": e["location_name"]}

    def equipment_stickers(self, ids):
        """3.32.1 «Печать наклеек»: the stickers of many items at once (the list on the screen), in its order."""
        import crm
        clinic = (config.load_settings().get("clinic") or {}).get("name") or config.BRAND.get("name") or ""
        out = []
        for eid in list(ids or [])[:1000]:
            e = self._stock.equipment(str(eid), money=False)
            if e:
                text = self._stock.qr_text(e, clinic)
                out.append({"id": e["id"], "png": crm.qr_data_uri(text), "number": e["inv_number"] or "", "name": e["name"],
                            "clinic": clinic, "link": text.startswith("https://")})
        return out

    def equipment_overview(self):
        """3.15 «Оборудование → Обзор»; the money only with «Бухгалтерия»."""
        return self._stock.equipment_overview(money=self._eq_money())

    # 3.15 «Поступление»: the prices only with «Бухгалтерия»; the payment of an accepted receipt may go to «Покупка оборудования»
    def equipment_receipts(self, year=None):
        return self._stock.eq_receipts(year, money=self._eq_money())

    def equipment_receipt(self, rid):
        return self._stock.eq_receipt(rid, money=self._eq_money())

    def equipment_receipt_save(self, f):
        rid = self._stock.eq_receipt_save(f, self._who(), money=self._eq_money())
        return self.equipment_receipt(rid)

    def equipment_receipt_accept(self, rid, pay=None):
        import accounting
        pay = pay if pay in accounting.METHODS else None
        if pay and not self._eq_money():
            raise ValueError("Записать оплату оборудования может только сотрудник с правом «Бухгалтерия»")
        ids = self._stock.eq_receipt_accept(rid, self._who(), money=self._eq_money())
        r = self._stock.eq_receipt(rid)
        total = r.get("amount") or r.get("lines_total") or 0
        if pay and total > 0:
            self._acc.save_expense({"date": r["doc_date"], "category": accounting.CAPEX, "amount": total, "method": pay,
                                    "comment": f"Поступление {r['number']}: {r['doc_kind_title']} № {r['doc_number']}"
                                               + (f", {r['supplier_name']}" if r["supplier_name"] else "")}, self._who())
        return {"equipment_ids": ids, "receipt": self.equipment_receipt(rid)}

    def equipment_receipt_cancel(self, rid):
        return self._stock.eq_receipt_cancel(rid)

    # 3.15 «Перемещения»: approved by «Оборудование: согласование»
    def equipment_moves(self, year=None, equipment_id=None):
        return self._stock.eq_moves(year, equipment_id)

    def equipment_move_save(self, f):
        perms, u = self._my_perms()
        return self._stock.eq_move_save(f, self._who(), (u or {}).get("login") or "", "equipment_approve" in perms)

    def equipment_move_decide(self, mid, action, answer=""):
        _, u = self._my_perms()
        return self._stock.eq_move_decide(mid, action, answer, (u or {}).get("login") or "", self._who())

    def equipment_move_step(self, mid, step):
        return self._stock.eq_move_step(mid, step, self._who())

    def equipment_move_cancel(self, mid):
        return self._stock.eq_move_cancel(mid)

    # 3.15 «Обслуживание и ремонт»: a nurse (or anyone who sees the stock) may only report a fault
    def equipment_requests(self, year=None, equipment_id=None):
        return self._stock.eq_requests(year, equipment_id)

    def equipment_request_save(self, f):
        perms, u = self._my_perms()
        return self._stock.eq_request_save(f, self._who(), (u or {}).get("login") or "", report_only="equipment" not in perms)

    def equipment_request_status(self, rid, status, f=None):
        return self._stock.eq_request_status(rid, status, f, self._who())

    def equipment_plans(self):
        return self._stock.eq_plans()

    def equipment_plan_save(self, f):
        return self._stock.eq_plan_save(f)

    def equipment_plan_delete(self, pid):
        return self._stock.eq_plan_delete(pid)

    def equipment_confirm(self, eid):
        return self.equipment(self._stock.eq_confirm(eid, self._who()))

    def equipment_amort_year(self, year=None):
        """3.15 «Амортизация» (only «Бухгалтерия», by the method map)."""
        from stock_auto import amort_in_pnl
        return {**self._stock.eq_amort_year(year), "in_pnl": amort_in_pnl(self._db)}

    def equipment_disposals(self, year=None):
        return self._stock.eq_disposals(year, money=self._eq_money())

    # 3.15 «Планирование закупок»: agreed by «Оборудование: согласование»
    def equipment_purchases(self, year=None):
        return self._stock.eq_purchases(year)

    def equipment_purchase_save(self, f):
        _, u = self._my_perms()
        return self._stock.eq_purchase_save(f, self._who(), (u or {}).get("login") or "")

    def equipment_purchase_status(self, pid, action, answer=""):
        perms, u = self._my_perms()
        if action in ("approve", "reject") and "equipment_approve" not in perms:
            raise ValueError("Согласовывать закупки может сотрудник с правом «Оборудование: согласование»")
        if action not in ("approve", "reject") and "equipment" not in perms and "equipment_approve" not in perms:
            raise ValueError("Нет права на оборудование")
        return self._stock.eq_purchase_status(pid, action, answer, (u or {}).get("login") or "", self._who())

    def equipment_purchase_offer_add(self, pid, name, data_b64):
        """A commercial offer (PDF or a photo) attached to a planned purchase."""
        import files
        fr = self._files.add_stock_file(name, files.b64_bytes(data_b64), self._who())
        return self._stock.eq_purchase_offer_file(pid, fr["id"], name)

    def equipment_purchase_offer_open(self, file_id):
        if not self._db.one("SELECT 1 AS x FROM equipment_purchases WHERE offers LIKE ?", (f'%"{str(file_id or "")[:40]}"%',)):
            raise ValueError("Файл не найден")
        return self._files.stock_photo(file_id)

    def equipment_third_party(self):
        return self._stock.eq_third_party()

    def equipment_all_docs(self):
        return self._stock.eq_all_docs()

    def equipment_analytics(self, year=None):
        return self._stock.eq_analytics(year, money=self._eq_money())

    def equipment_log(self, f=None):
        return self._stock.eq_log(f, money=self._eq_money())

    def equipment_refs(self):
        """3.15: categories with the usual useful life, the ways of accounting, ownership, disposal and the journals' lists."""
        return self._stock.eq_refs()

    def equipment_refs_save(self, f):
        return self._stock.eq_refs_save(f, self._who())

    def equipment_settings_save(self, f):
        """«Бухгалтерия»: how many hours a chair works in a month (for «амортизация на кресло-час»)."""
        return {"chair_hours": self._stock.set_chair_hours((f or {}).get("chair_hours"))}

    # 3.16 «Справочники и настройки» (mockup 10)
    def equipment_ref_save(self, key, rows):
        return self._stock.eq_ref_save(str(key or ""), rows, self._who())

    def equipment_place_chair(self, lid, chair):
        return self._stock.eq_place_chair(lid, chair, self._who())

    def equipment_module_save(self, f):
        """The module's settings; the depreciation (its method, the P&L) only with «Бухгалтерия»."""
        return self._stock.eq_module_save(f, self._who(), money=self._eq_money())

    def equipment_refs_export(self):
        return self._stock.eq_refs_export()

    def equipment_refs_import(self, data):
        return self._stock.eq_refs_import(data, self._who())

    def equipment_due(self):
        """«Контроль сроков ТО»: what the bell of the section and the badge of the menu show."""
        return self._stock.eq_due()

    def equipment_rights(self):
        """«Пользователи и права»: who and in what position has the rights of the equipment (they are changed in «Сотрудники»)."""
        from auth import Auth, roles
        keys = ["equipment", "equipment_approve", "stock_ops", "stock_view", "accounting"]
        rl = roles(self._db)
        users = []
        try:
            rows = self._db.q("SELECT * FROM users WHERE COALESCE(status,'')='active' ORDER BY name")
        except Exception:  # noqa: BLE001 — no logins in this clinic yet
            rows = []
        for u in rows:
            p = set(Auth.effective_perms(u))
            if p & set(keys):
                users.append({"name": u["name"] or u["login"], "login": u["login"],
                              "position": u.get("position") or (rl.get(u.get("role") or "") or {}).get("title", ""),
                              "perms": {k: k in p for k in keys}, "own": bool(u.get("perms"))})
        pos = [{"key": k, "title": r["title"], "perms": {x: x in r["perms"] for x in keys}} for k, r in rl.items()]
        pos.insert(0, {"key": "director", "title": "Директор", "perms": {x: True for x in keys}})
        from auth import PERMS
        return {"keys": keys, "titles": {k: t for k, t in PERMS if k in keys}, "users": users,
                "positions": [x for x in pos if any(x["perms"].values())]}

    def equipment_integrations(self):
        """«Интеграции»: what the section takes from and gives to the rest of the program, and whether it is set up."""
        import daily
        import stock_auto
        d = date.today()
        since = (d - timedelta(days=30)).isoformat()
        va = self._db.one("SELECT COUNT(*) AS n, COUNT(DISTINCT NULLIF(chair,'')) AS c FROM visits_archive WHERE substr(start,1,10)>=?", (since,))
        places = self._db.q("SELECT name, chair FROM stock_locations WHERE active=1")
        try:
            capex = self._db.one("SELECT COUNT(*) AS n FROM expenses WHERE category=?", (__import__("accounting").CAPEX,))["n"]
        except Exception:  # noqa: BLE001
            capex = 0
        ds = daily.public_settings()
        return {"dp": {"visits": va["n"] or 0, "chairs": va["c"] or 0, "places": len(places),
                       "linked": sum(1 for p in places if p["chair"]), "configured": bool(config.load_settings().get("login"))},
                "pnl": {"amort": stock_auto.amort_in_pnl(self._db), "capex": capex},
                "report": {"channels": daily.channels(), "to_report": self._stock.eq_module()["to_report"], "delivery": daily.delivery()},
                "phone": {"url": self._stock.phone_url()},
                "excel": "export" in self._my_perms()[0], "report_on": bool(ds.get("enabled") or ds.get("tg_on"))}

    # ------------------------------------------- 3.10: the nurse's stock --
    def _stock_rights(self):
        """(perms, login, name, may write off at once, sees everyone's requests)."""
        perms, u = self._my_perms()
        login = (u or {}).get("login") or ""
        direct = bool(perms & {"stock_edit", "stock_approve"})
        return perms, login, self._who() or login, direct, direct

    def stock_home(self, days=30):
        perms, login, _, direct, _ = self._stock_rights()
        out = self._sflow.home(perms, login, days)
        own = {"stock_edit", "stock_ops", "stock_request"}  # 3.31: the doctor orders and records his cabinet's consumption
        out["can"] = {"receive": bool(perms & {"stock_edit", "stock_ops"}), "issue": bool(perms & {"stock_edit", "stock_ops"}),
                      "use": bool(perms & own), "request": bool(perms & own),
                      "direct": direct, "approve": "stock_approve" in perms, "edit": "stock_edit" in perms,
                      # 3.30: purchases and shortages — the управляющий up to the limit («control»), the director above it («control_all»)
                      "control": bool(perms & {"stock_control", "stock_control_all"}), "control_all": "stock_control_all" in perms,
                      "patients": bool(perms & {"patients_view", "schedule_edit"})}
        return out

    def stock_requests(self, f=None):
        f = f if isinstance(f, dict) else {}
        _, login, _, _, all_ = self._stock_rights()
        mine = bool(f.get("mine")) or not all_  # a nurse sees her own requests only
        return self._sflow.requests(f.get("status"), login if mine else None)

    def stock_request(self, rid):
        _, login, _, _, all_ = self._stock_rights()
        r = self._sflow.request(rid)
        if not all_ and r["created_by"] != login:
            raise ValueError("Заявка не найдена")
        return r

    def stock_request_save(self, f):
        _, login, name, _, all_ = self._stock_rights()
        return self._sflow.save_request(f, login, name, all_)

    def stock_request_cancel(self, rid):
        _, login, _, _, all_ = self._stock_rights()
        return self._sflow.cancel_request(rid, login, all_)

    def stock_request_accept(self, rid):
        """3.13: the stock manager takes a new request into work («Принята»)."""
        _, login, name, _, _ = self._stock_rights()
        return self._sflow.accept_request(rid, login, name)

    def stock_request_reject(self, rid, answer=""):
        _, login, name, _, _ = self._stock_rights()
        return self._sflow.reject_request(rid, answer, login, name)

    def stock_use(self, f):
        """«Зафиксировать расход» / «Списать»: done at once with «Склад: приход, списание» or «согласование», otherwise
        it only waits for a manager — the stock does not change (the rule lives here, not in the screen)."""
        _, login, name, direct, _ = self._stock_rights()
        return self._sflow.use(f, direct, login, name)

    def stock_use_options(self, q=""):
        """Services for «Услуга / процедура» (with their norms) and, for someone who may see patients, the patients found."""
        perms, _, _, _, _ = self._stock_rights()
        norms = {}
        for n in self._stock.norms():
            norms.setdefault(n["service_id"], []).append({"material_id": n["material_id"], "qty": n["qty"]})
        svc = [{"id": r["id"], "code": r["code"] or "", "title": r["title"] or "", "norms": norms.get(r["id"], [])}
               for r in self._db.q("SELECT id, code, title FROM services WHERE COALESCE(active,1)=1 ORDER BY (code IS NULL OR code=''), code, title")]
        out = {"services": svc, "patients": []}
        q = str(q or "").strip()
        if q and perms & {"patients_view", "schedule_edit"}:
            out["patients"] = [{"id": p["id"], "name": p.get("name") or "", "birth": p.get("birth") or p.get("birthday") or "",
                                "phone": p.get("phone") or ""} for p in (self.search(q) or [])[:10]]
        return out

    def stock_approvals(self, f=None):
        f = f if isinstance(f, dict) else {}
        _, login, _, _, all_ = self._stock_rights()
        mine = bool(f.get("mine")) or not all_
        return self._sflow.approvals(f.get("status"), login if mine else None)

    def stock_approval(self, aid):
        _, login, _, _, all_ = self._stock_rights()
        r = self._sflow.approval(aid)
        if not all_ and r["created_by"] != login:
            raise ValueError("Запись не найдена")
        return r

    def stock_approval_decide(self, aid, action, answer=""):
        """A write-off — «stock_approve»; 3.30: a purchase or a shortage — the управляющий up to the limit, the director above it
        (stock_flow checks by the kind); «На пересчёт» of a shortage gives the one who counted a task to count again."""
        perms, login, name, _, _ = self._stock_rights()
        if not perms & {"stock_approve", "stock_control", "stock_control_all"}:  # М: the method map says so too; never by a screen alone
            raise ValueError("Согласовывать списания может менеджер или директор")
        r = self._sflow.decide(aid, action, answer, login, name, perms)
        if action == "recount" and r.get("status") == "recount":
            self._recount_task(r)
        return r

    def _recount_task(self, r):
        """3.30 «Пересчитать»: a task «Пересчитать: …» to the one who counted (if they still sign in), due today."""
        import staff_tasks
        _, u = self._my_perms()
        try:
            staff_tasks.StaffTasks(self._db).add(u or {"login": r.get("decided_by") or "", "name": r.get("decided_name") or ""}, {
                "id": "ST-rc-" + r["id"], "assignee": r.get("created_by") or "", "due": date.today().isoformat(),
                "title": f"Пересчитать: {r.get('summary') or ''}"[:190] + (f" — {r['location_name']}" if r.get("location_name") else ""),
                "details": f"Недостача по инвентаризации не утверждена{': ' + r['answer'] if r.get('answer') else ''}. Пересчитайте и проведите "
                           "инвентаризацию заново."})
        except ValueError as e:  # the one who counted no longer signs in: the shortage shows «На пересчёт» anyway
            log.info("recount task: %s", e)

    def stock_approval_pass(self, aid):
        """3.30 «Передать директору»: a purchase or a shortage above the limit."""
        perms, login, name, _, _ = self._stock_rights()
        return self._sflow.pass_up(aid, login, name, perms)

    def stock_limits(self):
        return self._sflow.limits()

    def stock_limits_save(self, f):
        """3.30: the limit above which only the director decides a purchase or a shortage, and the month's budget of purchases."""
        perms, _, _, _, _ = self._stock_rights()
        if "stock_control_all" not in perms:
            raise ValueError("Порог и бюджет закупок задаёт директор")
        return self._sflow.save_limits(f)

    def _boss_data(self):
        """3.30: the month's figures for the управляющий's and the director's phones (stock_cloud._publish_boss): the cost of the
        services made this month (StockAuto.costs), the materials by doctor (the norms of what each doctor made: the invoices of
        the program and the visits of Dentist Plus the stock wrote off) and what each service takes. No patients, no visits."""
        from stock_cloud import short_name
        c = self._sauto.costs()
        a = date.fromisoformat(c["month"] + "-01")
        b = (a.replace(day=28) + timedelta(days=4)).replace(day=1)
        mats = {r["service_id"]: r["materials"] for r in c["rows"]}
        names = {str(d["id"]): d["name"] or "" for d in self._db.q("SELECT id, name FROM doctors")}
        by = {}

        def add(doctor, amount):
            g = by.setdefault(str(doctor or ""), {"sum": 0.0, "visits": 0})
            g["sum"] += amount
            g["visits"] += 1
        for r in self._db.q("""SELECT doctor_id, items FROM invoices WHERE COALESCE(kind,'invoice')='invoice'
                               AND created_at >= ? AND created_at < ?""", (a.isoformat(), b.isoformat())):
            try:
                items = json.loads(r["items"] or "[]")
            except ValueError:
                items = []
            add(r["doctor_id"], sum(mats.get(it.get("service_id"), 0) * float(it.get("qty") or 1) for it in items if isinstance(it, dict)))
        for r in self._db.q("SELECT doctor_id, total FROM stock_visit_use WHERE status='done' AND start >= ? AND start < ?",
                            (a.isoformat(), b.isoformat())):
            add(r["doctor_id"], float(r["total"] or 0))
        by_doctor = sorted(({"name": short_name(names.get(k) or "") or "Без врача", "sum": round(g["sum"], 2), "visits": g["visits"]}
                            for k, g in by.items() if g["sum"] > 0.005), key=lambda x: -x["sum"])[:30]
        made = sorted((r for r in c["rows"] if r["made"]), key=lambda r: -r["made_revenue"])[:25]
        month = {"month": c["month"], "by_doctor": by_doctor, "revenue": c["revenue"], "cost_total": c["cost"], "margin": c["margin"],
                 "margin_pct": c["margin_pct"], "cost": [{"title": r["title"], "made": r["made"], "price": r["price"], "cost": r["cost"],
                                                          "margin_pct": r["margin_pct"]} for r in made]}
        normed = sorted((r for r in c["rows"] if r["lines"]), key=lambda r: (-r["made"], r["title"]))[:60]
        norms = {"without": c["no_norms"], "services": [{"title": r["title"], "made": r["made"], "cost": r["materials"],
                 "lines": [{"name": x["name"], "qty": x["qty"], "unit": x["unit"] or ""} for x in r["lines"][:12]]} for r in normed]}
        return {"boss:month": month, "boss:norms": norms}

    def stock_approval_cancel(self, aid):
        """Only its author or someone who approves (3.10.1: not the storekeeper — cancelling is a refusal without a reason)."""
        perms, login, _, _, _ = self._stock_rights()
        return self._sflow.cancel_approval(aid, login, "stock_approve" in perms)

    def stock_photos(self, ids):
        return self._files.stock_thumbs(ids)

    def stock_photo(self, fid):
        return self._files.stock_photo(fid)

    def _photo_target(self, kind, oid):
        perms, _ = self._my_perms()
        if kind == "material":
            if not perms & {"stock_edit", "stock_ops"}:
                raise ValueError("Фото материала может добавить кладовщик, администратор или медсестра")
            row = self._db.one("SELECT id, photo_id FROM materials WHERE id=?", (str(oid or ""),))
        elif kind == "equipment":
            if not perms & {"equipment", "stock_edit"}:
                raise ValueError("Фото оборудования может добавить сотрудник с правом «Оборудование»")
            row = self._db.one("SELECT id, photo_id FROM equipment WHERE id=?", (str(oid or ""),))
        else:
            raise ValueError("Неизвестно, к чему фото")
        if not row:
            raise ValueError("Материал или оборудование не найдено")
        return ("materials" if kind == "material" else "equipment"), row

    def stock_photo_set(self, kind, oid, name, data_b64):
        """A photo of a material or of equipment: made smaller and kept like the patients' files (it goes to the other computers)."""
        import files
        table, row = self._photo_target(kind, oid)
        ph = self._files.add_stock_photo(name, files.b64_bytes(data_b64), self._who())
        if table == "equipment":  # 3.16: into the gallery of the card, as its main photo
            self._stock.equipment_photo_add(row["id"], ph["id"], "", self._who(), main=True)
        else:
            with self._db.tx() as c:
                c.execute(f"UPDATE {table} SET photo_id=? WHERE id=?", (ph["id"], row["id"]))
        return {"photo_id": ph["id"], "thumb": self._files.stock_thumbs([ph["id"]]).get(ph["id"])}

    def stock_photo_clear(self, kind, oid):
        table, row = self._photo_target(kind, oid)
        if table == "equipment":  # 3.16: the main photo leaves the gallery, the next one becomes the main one
            if row["photo_id"]:
                self._stock.equipment_photo_delete(row["id"], row["photo_id"], self._who())
            return True
        with self._db.tx() as c:
            c.execute(f"UPDATE {table} SET photo_id=NULL WHERE id=?", (row["id"],))
        return True

    def equipment_amortization(self, m_from=None, m_to=None):
        from stock_auto import amort_in_pnl
        perms, _ = self._my_perms()
        return {**self._stock.amort_report(m_from, m_to), "in_pnl": amort_in_pnl(self._db), "can_pnl": "accounting" in perms}

    def equipment_capex_candidates(self):
        """3.14: expenses that look like a purchase of equipment written down under another category."""
        return self._stock.capex_candidates()

    def expenses_to_capex(self, ids):
        """3.14: «Перенести в «Покупку оборудования»» — the old purchases leave the costs of their months."""
        import accounting
        return {"moved": self._acc.set_category(ids if isinstance(ids, list) else [], accounting.CAPEX),
                "left": self._stock.capex_candidates()}

    def amort_settings_save(self, f):
        import stock_auto
        stock_auto.set_amort_in_pnl(self._db, bool((f or {}).get("in_pnl")))
        return self.equipment_amortization()

    # ------------------------------------------------------------- reports --
    def report_revenue(self, date_from=None, date_to=None):
        return self._reports.revenue(date_from, date_to)

    def report_visits(self, date_from=None, date_to=None):
        return self._reports.visits(date_from, date_to)

    def report_debts(self):
        r = self._reports.debts()
        later = self._fin.not_due()  # 2.12: installments whose date has not come are not overdue debt
        for x in r["debts"]:
            x["not_due"] = min(x["debt"], later.get(x["patient_id"], 0))
        r["overdue"] = self._fin.overdue()
        r["insurance"] = self._fin.ins_summary()
        return r

    # ----------------------------------------------- director's analytics --
    def director_dashboard(self):
        return self._dir.dashboard()

    def report_patients(self, date_from=None, date_to=None):
        return self._dir.patients(date_from, date_to)

    def report_load(self, date_from=None, date_to=None):
        return self._dir.load(date_from, date_to)

    def report_conversion(self, date_from=None, date_to=None):
        return self._dir.conversion(date_from, date_to)

    def report_materials(self, date_from=None, date_to=None):
        return self._dir.materials(date_from, date_to)

    def kpi(self, month=None):
        return self._dir.kpi(month)

    def kpi_save(self, month, items=None, copy_prev=False):
        return self._dir.kpi_save(month, items or [], self._who(), bool(copy_prev))

    def director_settings(self):
        return self._dir.settings()

    def director_settings_save(self, f):
        return self._dir.save_settings(f, self._who())

    # ---------------------------------------------------------- accounting --
    def acc_summary(self, date_from=None, date_to=None):
        from accounting import AD, BASES, METHODS
        return {**self._acc.summary(date_from, date_to), "debts": {k: v for k, v in self._reports.debts().items()
                                                                     if k in ("total_debt", "total_advance")},
                "categories": self._acc.categories(), "methods": METHODS, "bases": BASES,
                "ad_category": AD, "sources": self._mk.sources()}

    def expenses(self, date_from=None, date_to=None, category=None):
        return self._acc.expenses(date_from, date_to, category or None)

    def save_expense(self, f):
        return self._acc.save_expense(f, self._who())

    def delete_expense(self, eid):
        return self._acc.delete_expense(eid)

    def salary_schemes(self):
        return self._acc.schemes()

    def save_salary_scheme(self, f):
        return self._acc.save_scheme(f)

    def payroll(self, month=None):
        return self._acc.payroll(month)

    def pay_salary(self, f):
        return self._acc.pay_salary(f, self._who())

    # 2.15: the financial model — profit by steps, break-even, «what if»
    def _fm(self):
        from finmodel import FinModel
        return FinModel(self._db, self._acc, self._fin, self._dir, self._reports)

    def finmodel(self, month=None):
        return self._fm().model(month)

    def finmodel_scenario(self, month=None, f=None):
        return self._fm().scenario(month, f or {})

    def finmodel_brief(self):
        return self._fm().brief()

    # 3.4: profit and loss by months, the cash flow, the administrators' motivation, the week and month report
    def fin_pnl(self, m_from=None, m_to=None):
        import finreport
        return finreport.pnl_months(self._fm(), m_from, m_to)

    def fin_cashflow(self, date_from=None, date_to=None, group="day"):
        import finreport
        return finreport.cashflow(self._db, date_from, date_to, group, self._fin)

    def motivation_rules(self):
        return self._mot.rules()

    def motivation_save(self, f):
        return self._mot.save_rule(f if isinstance(f, dict) else {})

    def motivation_month(self, month=None):
        return self._mot.month(month)

    def period_report(self, kind="week", start=None):
        """The report for a week or a month as it goes by mail and Telegram."""
        import daily
        rep = self._prep.build(kind, start)
        return {**rep, "text": self._prep.text(rep), "subject": self._prep.subject(rep), "state": self._prep.state(rep["key"]),
                "channels": daily.channels(), "delivery": daily.delivery()}

    def period_report_send(self, kind="week", start=None, force=True):
        return self._prep.send(kind, start, self._who(), force=bool(force))

    # ----------------------------------------------------------- marketing --
    def mk_summary(self):
        return {**self._mk.summary(), "sources": self._mk.sources()}

    def mk_sources(self):
        return self._mk.sources()

    def save_mk_sources(self, items):
        return self._mk.save_sources(items)

    def mk_sources_report(self, date_from=None, date_to=None):
        return self._mk.sources_report(date_from, date_to)

    def call_list(self, kind, f=None):
        return self._mk.call_list(kind, f)

    def log_call(self, f):
        return self._mk.log_call(f, self._who(), self._login())

    def set_patient_marketing(self, pid, f):
        return self._mk.set_patient(pid, f or {})

    # ---------------------------------------------------------------- CRM --
    @staticmethod
    def _login():
        u = _acting_user()
        return (u or {}).get("login") or ""

    def crm_summary(self):
        return self._crm.summary(self._login())

    def crm_tasks(self, f=None):
        return self._crm.tasks(f or {}, self._login())

    def crm_task_save(self, f):
        return self._crm.task_save(f or {}, self._who())

    def crm_task_done(self, tid, result="", comment="", later=None):
        return self._crm.task_done(tid, result, comment, self._who(), later, self._login())

    def crm_task_reopen(self, tid):
        return self._crm.task_reopen(tid)

    def crm_task_delete(self, tid):
        return self._crm.task_delete(tid)

    def crm_leads(self, f=None):
        return self._crm.leads(f or {})

    def crm_lead(self, lid):
        return self._crm.lead(lid)

    def crm_lead_save(self, f):
        return self._crm.lead_save(f or {}, self._who())

    def crm_lead_stage(self, lid, stage, reason=""):
        return self._crm.lead_stage(lid, stage, reason)

    def crm_lead_link(self, lid, pid):
        return self._crm.lead_link(lid, pid)

    def crm_lead_patient(self, lid):
        return self._crm.lead_patient(lid)

    def crm_match(self, phone):
        return self._crm.match(phone)

    def crm_funnel(self, date_from=None, date_to=None):
        return self._crm.funnel(date_from, date_to)

    def crm_segments(self):
        return self._crm.segments()

    def crm_segment_run(self, filters):
        return self._crm.segment_run(filters or {})

    def crm_segment_save(self, f):
        return self._crm.segment_save(f or {}, self._who())

    def crm_segment_delete(self, sid):
        return self._crm.segment_delete(sid)

    def crm_settings(self):
        return {**self._crm.settings(), "review_links": self._crm.review_links(), "staff": self._crm.staff()}

    def crm_settings_save(self, f):
        self._crm.settings_save(f or {})
        return self.crm_settings()

    def crm_review_save(self, f):
        return self._crm.review_save(f or {}, self._who())

    def crm_review_delete(self, rid):
        return self._crm.review_delete(rid)

    def crm_reviews(self, date_from=None, date_to=None):
        return self._crm.reviews(date_from, date_to)

    def crm_review_queue(self, day=None):
        return self._crm.review_queue(day)

    def crm_patient(self, pid):
        return self._crm.patient(pid)

    # -------------------------------------------------------- work shifts --
    def shifts_month(self, month=None):
        return self._shifts.month(month)

    # 3.4: the timesheet — actual arrival and leaving against the schedule
    def _ts_all(self):
        perms, u = self._my_perms()
        return u is None or u.get("role") == "director" or bool(perms & {"shifts_edit", "staff", "reports", "accounting"})

    def time_me(self):
        return self._ts.me(self._me())

    def time_clock(self, kind):
        return self._ts.clock(self._me(), kind)

    def timesheet(self, month=None):
        """Everyone's timesheet for those who make schedules or see the reports; one's own for everyone else."""
        if self._ts_all():
            return {**self._ts.month(month), "all": True, "can_edit": bool(self._my_perms()[0] & {"shifts_edit", "staff"})}
        me = self._ts.me(self._me())
        only = {me["person"]} if me.get("person") else set()
        return {**self._ts.month(month, only), "all": False, "can_edit": False, "linked": bool(only)}

    # 3.27: «Задачи» — mine (everyone with a login), the ones I set and the quick form (with tasks_assign)
    def _task_me(self):
        perms, u = self._my_perms()
        if u is None or not u.get("login"):
            raise ValueError("Задачи — у сотрудников с учётной записью: войдите под своим логином")
        return u, "tasks_assign" in perms

    def tasks(self):
        u, can_assign = self._task_me()
        out = {"mine": self._tasks.mine(u["login"]), "can_assign": can_assign, "login": u["login"].lower()}
        if can_assign:
            out["set"] = self._tasks.set_by(u["login"])
            out["people"] = self._tasks.people()
        return out

    def task_people(self):
        return self._tasks.people()

    def task_add(self, f):
        u, _ = self._task_me()
        f = f if isinstance(f, dict) else {}
        return self._once(f.get("request_id"), "task_add", lambda: self._tasks.add(u, f))

    def task_done(self, tid):
        u, _ = self._task_me()
        return self._tasks.done(u, tid)

    def task_cancel(self, tid):
        u, _ = self._task_me()
        return self._tasks.cancel(u, tid)

    def time_mark_save(self, f):
        return self._ts.save(f if isinstance(f, dict) else {}, self._who())

    def timesheet_settings_save(self, f):
        import timesheet
        return timesheet.save_settings(self._db, f if isinstance(f, dict) else {})

    # 3.29: «Задачи на смену» — the daily checklist of each position the phone shows in «Моя смена»
    def shift_lists(self):
        import auth
        import timesheet
        lists = timesheet.checklists(self._db)
        rs = auth.roles(self._db)
        n = {r["role"]: r["n"] for r in self._db.q("SELECT role, COUNT(*) AS n FROM users WHERE status='active' GROUP BY role")}
        return {"roles": [{"key": k, "title": v["title"], "items": lists.get(k, []), "people": n.get(k, 0)} for k, v in
                          sorted(rs.items(), key=lambda kv: (kv[1].get("sort", 99), kv[1]["title"])) if k != "director"],
                "max": timesheet.LIST_MAX, "item_max": timesheet.ITEM_MAX}

    def shift_list_save(self, role, items):
        import timesheet
        return timesheet.save_checklist(self._db, role, items if isinstance(items, list) else [])

    def save_shift(self, f):
        return self._shifts.save(f, self._who())

    def fill_shifts(self, f):
        return self._shifts.fill(f, self._who())

    def clear_shifts(self, person, month):
        return self._shifts.clear(person, month)

    # ------------------------------------------------- offline work (local) --
    def reference(self):
        import catalog
        s = config.load_settings()
        return {"mkb": catalog.MKB, "tooth_statuses": catalog.TOOTH_STATUSES,
                "doctors": self._db.doctors(), "branches": self._db.branches(),
                "clinic": s.get("clinic", {}), "phrases": self._local.templates("phrase"),
                "exams": self._local.structured("exam"), "drugs": self._local.structured("drug")}

    def create_patient(self, f):
        return self._local.create_patient(f)

    def patient_edit(self, pid, f):
        return self._local.edit_patient(pid, f)

    def save_visit(self, f):
        vid = self._local.save_visit(f)
        if isinstance(f, dict) and not f.get("id"):  # 3.4: a new booking counts for the administrator who made it
            self._mot.log_booking(vid, f, self._me())
        return vid

    @staticmethod
    def _me():
        return _acting_user()

    def set_visit_status(self, vid, status):
        return self._local.set_visit_status(vid, status)

    # ------------------------------------------------ tax deduction certificate --
    def taxcert_data(self, patient_id, year):
        return self._tax.data(patient_id, year)

    def taxcert_issue(self, f):
        return self._tax.issue(f or {}, self._clinic(), self._local, self._who())

    def taxcert_list(self, year):
        return self._tax.list(year)

    # ------------------------------------------------------------ Excel export --
    def export_xlsx(self, title, headers, rows):
        """A table from the screen → .xlsx (returned as a data URL to save on the computer)."""
        import base64
        import xlsx
        data = xlsx.build(str(title or "Таблица")[:31], headers or [], rows or [])
        return {"name": xlsx.file_name(title), "url": "data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,"
                + base64.b64encode(data).decode()}

    # ------------------------------------------ signatures, questionnaire, tablet --
    def _clinic(self):
        return config.load_settings().get("clinic") or {}

    def document_signatures(self, doc_id):
        return self._forms.signatures(doc_id)

    def document_sign(self, doc_id, signer, image, role="patient"):
        return self._forms.sign_document(doc_id, signer, image, role, "screen", "", self._who())

    def questionnaire_questions(self):
        return self._forms.questions()

    def questionnaire_save(self, patient_id, answers, signature):
        return self._forms.save_questionnaire(patient_id, answers, signature, self._clinic(), "screen", self._who())

    def questionnaire_latest(self, patient_id):
        return self._forms.latest(patient_id)

    def tablet_code(self, name=""):
        return self._tablets.new_code(name, self._who())

    def tablets_list(self):
        return self._tablets.list()

    def tablet_revoke(self, tid):
        return self._tablets.revoke(tid)

    def tablet_send(self, tid, kind, patient_id, document_id=None, extra=None):
        """Send «sign this document», «fill in the questionnaire» or «choose and sign the plan» to a paired tablet."""
        p = self._db.patient(patient_id)
        if not p:
            raise ValueError("Пациент не найден")
        if kind == "sign":
            d = self._db.one("SELECT id, title, html, patient_id FROM documents WHERE id=?", (document_id,))
            if not d or d["patient_id"] != patient_id:
                raise ValueError("Документ не найден")
            task = {"kind": "sign", "title": d["title"], "patient": p["name"], "html": d["html"], "signer": p["name"],
                    "document_id": d["id"], "patient_id": patient_id}
        elif kind == "anketa":
            task = {"kind": "anketa", "title": "Анкета о состоянии здоровья", "patient": p["name"],
                    "questions": self._forms.questions(), "patient_id": patient_id}
        elif kind == "plan":
            import plans
            extra = extra or {}
            plan = self._plans._plan(extra.get("plan_id"))
            if plan["patient_id"] != patient_id:
                raise ValueError("План не найден")
            html = str(extra.get("html") or "")
            if not html or len(html) > 4_000_000:
                raise ValueError("Пустая презентация плана")
            by = plans.totals(plan["items"], plan["variants"], plan.get("discount") or 0)["by_variant"]
            task = {"kind": "plan", "title": plan.get("title") or "План лечения", "patient": p["name"], "html": html,
                    "signer": p["name"], "plan_id": plan["id"], "patient_id": patient_id, "chosen": plan.get("variant") or "",
                    "variants": [{"key": v["key"], "name": v["name"], "total": by.get(v["key"], 0),
                                  "warranty": v.get("warranty", ""), "term": v.get("term", "")} for v in plan["variants"]]}
        elif kind == "nps":  # the after-visit survey: a score 0–10 and a few words
            s = self._crm.settings()
            task = {"kind": "nps", "title": "Оцените, пожалуйста, визит", "patient": p["name"], "patient_id": patient_id,
                    "question": s["nps_question"], "visit_id": (extra or {}).get("visit_id") or None}
        else:
            raise ValueError("Неизвестное задание для планшета")
        return self._tablets.send(tid, task, self._who())

    def tablet_status(self, tid, task_id):
        return self._tablets.status(tid, task_id)

    def tablet_cancel(self, tid, task_id):
        return self._tablets.cancel(tid, task_id)

    def _tablet_public(self, name, args, key, ip):
        """Requests from the tablet itself (no employee login): pair, task, submit."""
        if name == "pair":
            return self._tablets.pair(args[0] if args else "", ip)
        tb = self._tablets.tablet_by_key(key, ip)
        if name == "task":
            return {"tablet": tb["name"], "task": self._tablets.current(tb["id"])}
        if name == "submit":
            task_id, data = (args + [None, None])[:2]
            t = self._tablets.take(tb["id"], task_id)
            data = data or {}
            place = f"планшет «{tb['name']}»"
            if t["kind"] == "sign":
                r = self._forms.sign_document(t["document_id"], t["signer"], data.get("image"), "patient", place, ip, "")
                result = {"signature_id": r["id"]}
            elif t["kind"] == "plan":
                before = self._pst.status_of(t.get("plan_id"))
                result = self._plans.sign_on_tablet(t, data.get("variant"), data.get("image"), place, ip)
                self._pst.record(t.get("plan_id"), before, self._pst.status_of(t.get("plan_id")), "пациент выбрал и подписал на планшете",
                                 "", "Пациент (" + place + ")")
            elif t["kind"] == "nps":
                r = self._crm.review_save({"patient_id": t["patient_id"], "visit_id": t.get("visit_id"), "score": data.get("score"),
                                           "comment": data.get("comment"), "channel": "tablet"}, place)
                self._tablets.done(tb["id"], task_id, {"review_id": r["id"], "score": r["score"]})
                return {"ok": True, "links": [{"title": x["title"], "qr": x["qr"], "url": x["url"]} for x in r["links"]]}
            else:
                r = self._forms.save_questionnaire(t["patient_id"], data.get("answers"), data.get("image"), self._clinic(), place, "")
                result = {"document_id": r["document_id"], "alerts": r["alerts"]}
            self._tablets.done(tb["id"], task_id, result)
            return {"ok": True}
        raise ValueError("Неизвестное действие")

    # ------------------------------------------------ patient files, X-rays --
    def files_list(self, patient_id):
        return self._files.list(patient_id)

    def file_thumbs(self, ids):
        return self._files.thumbs(ids)

    def file_get(self, fid, which="view"):
        return self._files.content(fid, which if which in ("view", "thumb", "orig") else "view")

    def file_add(self, patient_id, name, data_b64, meta=None):
        import files
        return self._files.add(patient_id, name, files.b64_bytes(data_b64), meta or {}, self._who())

    def file_update(self, fid, meta):
        return self._files.update(fid, meta or {})

    def file_delete(self, fid):
        return self._files.delete(fid)

    def files_inbox(self):
        return self._files.inbox()

    def files_inbox_import(self, patient_id, names, meta=None):
        return self._files.inbox_import(patient_id, names, meta or {}, self._who())

    def files_settings(self):
        import files
        return {"inbox": self._files.inbox_dir(), "folder": str(files.root()), "kinds": files.KINDS,
                "max_mb": files.MAX_BYTES // 1024 // 1024}

    def files_settings_save(self, f):
        self._files.save_inbox_dir((f or {}).get("inbox", ""))
        return self.files_settings()

    # ------------------------------------------------ periodontal chart --
    def perio_list(self, patient_id):
        return self._perio.list(patient_id)

    def perio_get(self, cid):
        return self._perio.get(cid)

    def perio_save(self, f):
        return self._perio.save(f or {}, self._who())

    def perio_delete(self, cid):
        return self._perio.delete(cid)

    def perio_parse(self, text):
        import perio
        return perio.parse_voice(text)

    def perio_voice(self, audio_b64, mime="audio/webm"):
        """The doctor dictates the chart: recognised on this computer, turned into chart commands."""
        import perio
        import speech
        audio, suffix = self._audio(audio_b64, mime)
        rec = speech.transcribe(audio, suffix, perio.PERIO_PROMPT)
        return {"text": rec["text"], "commands": perio.parse_voice(rec["text"]), "seconds": rec["seconds"]}

    # ------------------------------------------------ sterilization journal --
    def steril_options(self):
        return self._steril.options()

    def steril_list(self, date_from=None, date_to=None, sterilizer=None):
        return self._steril.list(date_from, date_to, sterilizer or None)

    def steril_save(self, f):
        return self._steril.save(f or {}, self._who())

    def steril_delete(self, cid):
        return self._steril.delete(cid)

    # --------------------------------------------------------- allergies --
    def _allergies(self, pid, anamnesis=""):
        import allergy
        p = self._db.patient(pid) if pid else None
        out = allergy.patient_allergies((p or {}).get("data") or {}, anamnesis or "")
        q = self._forms.allergy_text(pid) if pid else ""  # what the patient wrote in the questionnaire
        if q and q not in out:
            out.append(q)
        return out

    def allergy_check(self, patient_id, text, anamnesis=""):
        """Warnings for a treatment / prescription / service list against the patient's allergies."""
        import allergy
        al = self._allergies(patient_id, anamnesis)
        return {"allergies": al, "warnings": allergy.check(al, text)}

    # ---------------------------------------------- recurring visits, waiting list, reminders --
    def save_visit_series(self, f, every, count):
        """Book a visit several times; returns the dates and the ones that overlap another patient."""
        import conflicts
        r = self._local.save_series(f, every, count)
        clashes = []
        for vid in r["ids"]:
            v = self._db.visit(vid)
            if v and isinstance(f, dict) and not f.get("id"):  # 3.4: each visit of a new series is a booking
                self._mot.log_booking(vid, {**f, "start": v["start"]}, self._me())
            if v and conflicts.find(v, self._db.day(v["start"][:10]), ignore=(v["id"],)):
                clashes.append(v["start"])
        return {**r, "clashes": clashes}

    def visit_series(self, sid):
        return self._local.series(sid)

    def cancel_series(self, sid, from_start):
        return self._local.cancel_series(sid, from_start)

    def waitlist(self, status="wait", doctor_id=None, day=None):
        return self._wait.list(status, doctor_id or None, day or None)

    def waitlist_count(self, doctor_id=None, day=None):
        return self._wait.count(doctor_id or None, day or None)

    def waitlist_save(self, f):
        return self._wait.save(f or {}, self._who())

    def waitlist_done(self, wid, visit_id=None):
        return self._wait.set_status(wid, "booked", visit_id)

    def waitlist_remove(self, wid):
        return self._wait.set_status(wid, "removed")

    REMINDER_DEFAULT = ("Здравствуйте, {имя}! Напоминаем о записи в клинику {клиника} {дата} в {время}, врач {врач}. "
                        "Если планы изменились, пожалуйста, сообщите нам{телефон клиники}.")

    def reminder_template(self):
        s = config.load_settings()
        c = s.get("clinic") or {}
        return {"text": s.get("reminder_template") or self.REMINDER_DEFAULT, "default": self.REMINDER_DEFAULT,
                "clinic": {"name": c.get("name") or "", "phone": c.get("phone") or "", "address": c.get("address") or ""}}

    def reminder_template_save(self, text):
        text = str(text or "").strip()
        if len(text) > 1000:
            raise ValueError("Текст слишком длинный (до 1000 знаков)")
        config.save_settings({"reminder_template": text})
        return self.reminder_template()

    def revert_visit(self, local_id):
        self._local.revert_visit(local_id)
        return True

    def save_record(self, f):
        return self._local.save_record(f)

    def record(self, rid):
        return self._local.record(rid)

    def delete_record(self, rid):
        self._local.delete_record(rid)
        return True

    def templates(self, kind=None):
        import addon
        return addon.mark_templates(self._local.templates(kind))

    def save_template(self, t):
        return self._local.save_template(t)

    def delete_template(self, tid):
        self._local.delete_template(tid)
        return True

    def restore_templates(self, kind):
        """«Вернуть встроенные»: hidden built-in exam templates, medicines or phrases come back."""
        if kind not in ("exam", "drug", "phrase", "document"):
            raise ValueError("Неизвестный вид шаблона")
        return self._local.restore_templates(kind)

    def reset_template(self, tid):
        import catalog
        b = catalog.builtin_document(tid)
        if b:
            with self._db.tx() as c:
                c.execute("UPDATE templates SET title=?, body=?, category=? WHERE id=?", (b["title"], b["body"], b["category"], tid))
        return True

    def doc_context(self, pid, doctor_id=None, record_id=None, invoice_id=None, visit_id=None):
        """Everything a document template may need."""
        p = self._db.patient(pid) or {}
        d = (p.get("data") or {})
        from normalize import get
        doctor = self._db.one("SELECT id, name, data FROM doctors WHERE id=?", (doctor_id,)) if doctor_id else None
        visit = self._db.visit(visit_id) if visit_id else None
        if not doctor and visit and visit.get("doctor_id"):
            doctor = self._db.one("SELECT id, name, data FROM doctors WHERE id=?", (visit["doctor_id"],))
        rec = self._local.record(record_id) if record_id else None
        if not rec:
            recs = self._local.records(pid)
            rec = recs[0] if recs else None
        if rec and not doctor and rec.get("doctor_id"):
            doctor = self._db.one("SELECT id, name, data FROM doctors WHERE id=?", (rec["doctor_id"],))
        inv = self._local.invoice(invoice_id) if invoice_id else None
        if not inv:
            invs = self._local.invoices(pid)
            inv = invs[0] if invs else None
        ddata = json.loads(doctor["data"]) if doctor and doctor.get("data") else {}
        return {
            "patient": {"fio": p.get("name", ""), "birth": p.get("birth", ""), "phone": p.get("phone", ""),
                        "address": str(get(d, "address", "addr", "registration_address", default="") or ""),
                        "card": str(get(d, "card_number", "card", "medcard_number",
                                        default="" if str(p.get("id", "")).startswith("L-") else p.get("id", "")) or "")},
            "doctor": {"fio": doctor["name"] if doctor else "", "position": str(get(ddata, "position", "speciality", "specialty", "post", default="") or "")},
            "clinic": config.load_settings().get("clinic", {}),
            "visit": {"date": (visit or {}).get("start", "") or (rec or {}).get("date", "")},
            "record": rec["data"] if rec else {}, "record_id": rec["id"] if rec else None,
            "invoice": inv, "records": [{"id": r["id"], "date": r["date"], "doctor_name": r["doctor_name"]} for r in self._local.records(pid)],
            "records_full": self._local.records(pid),
            "invoices": [{"id": i["id"], "created_at": i["created_at"], "total": i["total"]} for i in self._local.invoices(pid)],
        }

    def save_document(self, d):
        return self._local.save_document(d)

    def document(self, did):
        return self._local.document(did)

    def delete_document(self, did):
        self._local.delete_document(did)
        return True

    def services(self, q=""):
        return self._local.services(q)

    def save_service(self, s):
        return self._local.save_service(s)

    def delete_service(self, sid):
        self._local.delete_service(sid)
        return True

    def import_services(self, text):
        return self._local.import_services_csv(text)

    @staticmethod
    def _inv_total(inv):
        t = 0.0
        for it in inv.get("items") or []:
            line = float(it.get("price") or 0) * float(it.get("qty") or 1)
            t += line - line * float(it.get("discount") or 0) / 100
        return round(t - t * float(inv.get("discount") or 0) / 100, 2)

    def _paid_edit(self, inv):
        """В14: once an invoice has payments, its services and sum change only with «Оплаты» or «Бухгалтерия».
        Returns the old total when they change (it goes to the journal), None when they stay."""
        old = self._db.one("SELECT items, total, discount, kind FROM invoices WHERE id=?", (inv.get("id"),)) if inv.get("id") else None
        if not old or (old["kind"] or "invoice") != "invoice" or not self._db.one("SELECT 1 AS x FROM payments WHERE invoice_id=?", (inv["id"],)):
            return None

        def sig(items, disc):
            return ([(str(x.get("title") or ""), round(float(x.get("price") or 0), 2), float(x.get("qty") or 1),
                      float(x.get("discount") or 0)) for x in items], float(disc or 0))
        try:
            same = (sig(json.loads(old["items"] or "[]"), old["discount"]) == sig(inv.get("items") or [], inv.get("discount"))
                    and abs(self._inv_total(inv) - (old["total"] or 0)) < 0.009)
        except (TypeError, ValueError, AttributeError):
            same = False
        if same:
            return None
        perms, _ = self._my_perms()
        if not perms & {"payments", "accounting"}:
            raise ValueError("По счёту уже есть оплаты: услуги и сумму может менять сотрудник с правом «Оплаты» или «Бухгалтерия»")
        return round(old["total"] or 0, 2)

    def _journal(self, action, detail):
        u = self._me()
        try:
            with self._db.tx() as c:
                c.execute("INSERT INTO audit(at, user_id, user_name, action, detail, ip) VALUES(?,?,?,?,?,?)",
                          (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), (u or {}).get("id"), (u or {}).get("name") or self._who() or "",
                           action, str(detail)[:500], ""))
        except Exception:  # noqa: BLE001 — no journal in a bare database
            pass

    def save_invoice(self, inv):
        is_inv = (inv.get("kind") or "invoice") != "plan"
        before = self._pst.status_of(inv.get("id")) if not is_inv and inv.get("id") else None
        old_total = None
        if is_inv:
            old_total = self._paid_edit(inv)
            self._fin.check_uses(inv)  # lines «по абонементу» cost 0 and need visits left on the membership
            if inv.get("insurer_id"):
                self._fin.check_payer(inv, self._inv_total(inv))
        iid = self._local.save_invoice(inv)
        if old_total is not None:
            new = (self._db.one("SELECT total, patient_id FROM invoices WHERE id=?", (iid,)) or {})
            self._journal("Изменён счёт с оплатами", f"Счёт {iid}, пациент {new.get('patient_id') or ''}: сумма {old_total:g} → {(new.get('total') or 0):g} ₽")
        self._mot.stamp_invoice(iid, self._me())  # 3.4: own sales of an administrator (motivation)
        if is_inv:
            self._fin.write_uses(iid, inv.get("items"))
            if "insurer_id" in inv:
                self._fin.set_payer(iid, inv.get("insurer_id"), inv.get("ins_doc_id"))
        self._stock.on_invoice(iid, self._who())  # materials of billed services leave the stock
        if not is_inv:  # 3.6: the history of the plan's status
            after = self._pst.status_of(iid)
            if before is None and not inv.get("id"):
                self._pst.record(iid, "", after, "план составлен", self._login(), self._who())
            elif after != before:
                why = "пациент выбрал вариант" if before == "Предварительный" and after == "Подтверждён" and inv.get("variant") else "вручную"
                self._pst.record(iid, before, after, why, self._login(), self._who())
        return iid

    def invoice(self, iid):
        inv = self._local.invoice(iid)
        if inv:
            states = self._fiscal.payment_states([p["id"] for p in inv["payments"]])
            for p in inv["payments"]:
                p["receipt"] = states.get(p["id"])
            if inv.get("kind") != "plan":
                pk = self._fin.pockets(inv["patient_id"])
                inv["deposit"] = round(sum(x["amount"] for x in pk if x["invoice_id"] != iid), 2)
                inv["overpaid"] = round(sum(x["amount"] for x in pk if x["invoice_id"] == iid), 2)
                inv["schedule"] = self._fin.schedule(iid)
                inv["pending"] = self._fin.treatment_pending(inv["patient_id"])  # 3.23: оплата без услуг, ждёт сверки
                if inv.get("insurer_id"):
                    ins = self._db.one("SELECT name FROM insurers WHERE id=?", (inv["insurer_id"],))
                    inv["insurer_name"] = ins["name"] if ins else ""
        return inv

    def plan_to_invoice(self, plan_id, item_indexes=None, visit_id=None):
        before = self._pst.status_of(plan_id)
        iid = self._local.plan_to_invoice(plan_id, item_indexes, visit_id)
        self._mot.stamp_invoice(iid, self._me())
        self._stock.on_invoice(iid, self._who())
        self._pst.record(plan_id, before, self._pst.status_of(plan_id), "счёт по плану", self._login(), self._who())
        self._pst.evaluate([plan_id])  # 3.6: everything billed → «Лечение завершено»
        return iid

    def plan_choose(self, plan_id, variant):
        """The patient chose «эконом / стандарт / премиум» ('' cancels the choice)."""
        before = self._pst.status_of(plan_id)
        out = self._plans.choose(plan_id, variant)
        self._pst.record(plan_id, before, out.get("plan_status"), "выбран вариант" if variant else "выбор варианта отменён",
                         self._login(), self._who())
        return out

    def plan_pdf(self, html, name=""):
        """The plan presentation as a real PDF (headless Edge). The UI saves it with «Сохранить как…»."""
        import plans
        if not isinstance(html, str) or len(html) > 8_000_000:
            raise ValueError("Слишком большой документ")
        return plans.pdf_payload(html, name)

    def set_plan_status(self, plan_id, status, reason=""):
        """A status set by hand (3.6: checked, with the reason and the history; the automatic rules then look only at what
        happens after it)."""
        self._pst.set_status(plan_id, status, str(reason or "").strip()[:200] or "вручную", self._login(), self._who())
        return True

    # ------------------------------------------- 3.6: plan statuses, the call list for abandoned plans, reports --
    def plan_status_meta(self):
        return self._pst.meta()

    def plan_history(self, plan_id):
        return self._pst.history(plan_id)

    def plan_status_settings_save(self, f):
        return self._pst.save_settings(f)

    def plan_calls(self, f=None):
        return self._pst.calls(f if isinstance(f, dict) else {})

    def plan_call(self, f):
        return self._pst.call(f if isinstance(f, dict) else {}, self._login(), self._who())

    def plan_report(self, date_from=None, date_to=None, f=None):
        """Everything for the director and «Отчёты»; a doctor with «Счета и планы» only — own plans."""
        f = f if isinstance(f, dict) else {}
        perms, u = self._my_perms()
        doctor = f.get("doctor_id") or None
        if not (u is None or u.get("role") == "director" or "reports" in perms):
            import auth
            if not (u or {}).get("doctor_id"):
                if auth.role_base(u.get("role")) != "doctor":
                    raise ValueError("Отчёт по планам лечения видят директор и сотрудники с правом «Отчёты»")
                raise ValueError("Ваша учётная запись не связана с врачом — попросите директора указать врача в «Сотрудниках»")
            doctor = u["doctor_id"]
        out = self._pst.report(date_from, date_to, doctor, f.get("status") or None)
        out["own"] = bool(doctor and not f.get("doctor_id"))
        return out

    def delete_invoice(self, iid):
        pays = self._db.q("SELECT id, kind FROM payments WHERE invoice_id=?", (iid,))
        for p in pays:
            if self._fiscal.payment_has_receipt(p["id"]):
                raise ValueError("По оплатам этого счёта пробиты чеки. Сначала оформите чеки возврата (раздел «Касса»).")
        self._fin.check_invoice_delete(iid)
        if any((p["kind"] or "") != "deposit_use" for p in pays):  # К8: real money goes only with «Оплаты»
            raise ValueError("По счёту есть оплаты. Сначала удалите оплаты (это может сотрудник с правом «Оплаты»), затем счёт.")
        gone = {p["id"] for p in pays}
        for g in {r["link_id"] for r in self._db.q("SELECT link_id FROM payments WHERE invoice_id=? AND kind='deposit_use'", (iid,))}:
            gone |= {r["id"] for r in self._db.q("SELECT id FROM payments WHERE link_id=? AND kind='deposit_use'", (g,))}
        self._fin.before_invoice_delete(iid)  # the advance spent on it goes back to the patient
        self._local.delete_invoice(iid)
        for pid in gone:
            self._loyal.on_payment_deleted(pid)
        self._fin.after_invoice_delete(iid)
        self._stock.on_invoice(iid)  # invoice gone: its automatic write-off goes back to stock
        return True

    # В6: an action sent twice with the same request id (double click, a repeated request) is done once
    _req_lock = threading.Lock()
    _req_busy: dict = {}

    def _once(self, rid, method, fn, keep=lambda out: True):
        rid = str(rid or "").strip()[:80]
        if not rid:
            return fn()
        key = f"{method}:{rid}"
        while True:
            with self._req_lock:
                row = self._db.one("SELECT result FROM client_requests WHERE rid=?", (key,))
                if row:
                    return json.loads(row["result"])
                ev = self._req_busy.get(key)
                mine = ev is None
                if mine:
                    ev = self._req_busy[key] = threading.Event()
            if mine:
                break
            ev.wait(180)  # the first one is still running: then its stored answer is returned
        try:
            out = fn()
            if keep(out):
                with self._db.tx() as c:
                    c.execute("DELETE FROM client_requests WHERE at < ?", ((datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S"),))
                    c.execute("INSERT OR REPLACE INTO client_requests(rid, result, at) VALUES(?,?,?)",
                              (key, json.dumps(out, ensure_ascii=False, default=str), datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            return out
        finally:
            with self._req_lock:
                self._req_busy.pop(key, None)
            ev.set()

    def add_payment(self, p):
        p = p or {}
        return self._once(p.get("request_id"), "add_payment", lambda: self._add_payment(p), lambda out: out.get("ok"))

    def _add_payment(self, p):
        import loyalty
        method = p.get("method") or "Наличные"
        try:
            amount = round(float(p.get("amount") or 0), 2)
            inv = self._db.one("SELECT patient_id FROM invoices WHERE id=?", (p.get("invoice_id"),)) if p.get("invoice_id") else None
            if p.get("invoice_id") and not inv:  # В13
                raise ValueError("Счёт удалён на другом компьютере — откройте карточку заново")
            patient = inv["patient_id"] if inv else p.get("patient_id")
            if not inv and method not in loyalty.MONEY_METHODS:
                raise ValueError("Аванс принимается деньгами: наличными, картой, по СБП или переводом")
            if not inv and not self._db.one("SELECT 1 AS x FROM patients WHERE id=?", (patient,)):
                raise ValueError("Пациент не найден")
            if method in ("Из аванса", "Страховая"):
                raise ValueError("Этот способ оплаты ставится сам: «Оплатить из аванса» в счёте или оплата реестра страховой")
            if method == loyalty.CERT:  # check before the payment exists: nothing to undo on a refusal
                self._loyal.check_redeem(p.get("cert_code"), amount)
            elif method == loyalty.BONUS:
                self._loyal.check_spend(patient, p.get("invoice_id"), amount)
            if method == loyalty.CERT:
                p = {**p, "comment": (f"сертификат {loyalty.norm_code(p.get('cert_code'))} " + str(p.get("comment") or "")).strip()}
            pid = self._local.add_payment(p)
        except ValueError as e:
            return {"ok": False, "message": str(e)}
        pay = self._db.one("SELECT * FROM payments WHERE id=?", (pid,))
        try:
            if method == loyalty.CERT:
                self._loyal.redeem(p.get("cert_code"), amount, pid)
            self._loyal.on_payment(pay, self._who())
        except ValueError as e:  # e.g. the certificate was used up a second ago on another computer
            self._local.delete_payment(pid)
            return {"ok": False, "message": str(e)}
        out = {"ok": True, "id": pid}
        import fiscal
        fs = fiscal.settings()
        if fs["enabled"] and p.get("receipt", fs["auto"]):
            try:
                out["receipt"] = self._fiscal.for_payment(pid, p.get("contact", ""), self._who(), bool(p.get("electronically")))
            except ValueError as e:  # payment stays; the receipt can be printed later from the cash screen
                out["receipt"] = {"status": "error", "error": str(e)}
        return out

    def delete_payment(self, pay_id, reason=None):
        rows = self._fin.group_rows(pay_id)  # a move of the advance or a refund goes as a whole
        for r in rows:
            if self._fiscal.payment_has_receipt(r["id"]):
                raise ValueError("По этой оплате пробит чек (или он отправлен на кассу и результат неизвестен). "
                                 "Сначала оформите чек возврата (раздел «Касса»), затем удалите оплату.")
            if self._fiscal.refund_printed(r["id"]):
                raise ValueError("По этому возврату пробит чек возврата — удалить возврат нельзя.")
        self._fin.can_delete(pay_id)
        locked = self._fin.payment_locked(rows)  # М8: a past day or a closed shift — the accountant, with a reason
        if locked:
            if "accounting" not in self._my_perms()[0]:
                raise ValueError(f"Оплату {locked} может удалить только сотрудник с правом «Бухгалтерия»")
            reason = " ".join(str(reason or "").split())[:200]
            if not reason:
                return {"need_reason": True, "message": f"Оплата {locked}: укажите причину удаления — она будет записана в журнал действий"}
        for r in rows:
            self._loyal.on_payment_deleted(r["id"])
        if len(rows) > 1 or (rows and rows[0].get("kind") in ("deposit_use", "refund")):
            self._fin.delete_group(pay_id)
        else:
            self._local.delete_payment(pay_id)
        if locked:
            p = rows[0]
            self._journal(f"Удалена оплата {locked}", f"Оплата {p['id']} от {p['created_at']}, пациент {p.get('patient_id') or ''}: "
                                                      f"{p['amount']:g} ₽, {p.get('method') or ''}. Причина: {reason}")
        return True

    # ------------------------------------------------------- money 2.12 --
    def money_patient(self, patient_id):
        """Everything about the patient's money besides invoices: advance, memberships, schedules, insurance."""
        return {"deposit": self._fin.deposit(patient_id), "pockets": self._fin.pockets(patient_id),
                "pending": self._fin.treatment_pending(patient_id), "memberships": self._fin.memberships(patient_id), "schedules": self._fin.schedules(patient_id),
                "ins_docs": self._fin.ins_docs(patient_id), "insurers": self._fin.insurers()}

    def deposit_use(self, invoice_id, amount=None, receipt=None, contact=""):
        r = self._fin.deposit_use(invoice_id, amount, self._who())
        import fiscal
        fs = fiscal.settings()
        if fs["enabled"] and (fs["auto"] if receipt is None else receipt):
            try:
                r["receipt"] = self._fiscal.for_payment(r["id"], contact, self._who())
            except ValueError as e:
                r["receipt"] = {"status": "error", "error": str(e)}
        return r

    def refund(self, f):
        f = f or {}
        return self._once(f.get("request_id"), "refund", lambda: self._refund(f))

    def _refund(self, f):
        r = self._fin.refund(f, self._who())
        import fiscal
        fs = fiscal.settings()
        if fs["enabled"] and f.get("receipt", fs["auto"]):
            out = []
            for pid in r["ids"]:
                try:
                    out.append(self._fiscal.for_refund(pid, f.get("contact", ""), self._who()))
                except ValueError as e:
                    out.append({"status": "error", "error": str(e)})
            r["receipt"] = out[0] if len(out) == 1 else {"status": out[-1].get("status"), "many": out}
        return r

    # ------------------------------------------- 3.23: «Касса» → «Оплата лечения», оплата без услуг --
    def pay_context(self, patient_id):
        """What the window «Оплата лечения» shows for the chosen patient: the visits of the last days (the doctor), the invoices
        with something left to pay, the advance, the payments waiting for the check and the last payments."""
        p = self._db.one("SELECT id, name, phone FROM patients WHERE id=?", (patient_id,))
        if not p:
            raise ValueError("Пациент не найден")
        today = date.today()
        a, b = (today - timedelta(days=7)).isoformat(), (today + timedelta(days=1)).isoformat()
        visits = self._db.q(f"""SELECT {self._db.VISIT_COLS} FROM ({self._db.ALL_VISITS}) a {self._db.VISIT_JOINS}
                                WHERE a.patient_id=? AND a.start >= ? AND a.start < ? ORDER BY a.start DESC""", (patient_id, a, b))
        visits = [{k: v[k] for k in ("id", "origin_id", "start", "doctor_id", "doctor_name", "status", "title")} for v in visits
                  if not str(v.get("status") or "").lower().startswith(("отмен", "не приш", "cancel"))]
        hist = self._db.q("""SELECT pay.id, pay.created_at, pay.amount, pay.method, pay.kind, pay.invoice_id, pay.treated_on
                             FROM payments pay WHERE pay.patient_id=? AND COALESCE(pay.kind,'') NOT IN ('deposit_use')
                             ORDER BY pay.created_at DESC LIMIT 6""", (patient_id,))
        return {"patient": p, "visits": visits, "invoices": self._fin.open_invoices(patient_id),
                "deposit": self._fin.deposit(patient_id), "debt": round(-min(0.0, self._local.balance(patient_id)), 2),
                "pending": self._fin.treatment_pending(patient_id), "history": hist,
                "doctors": self._db.q("SELECT id, name FROM doctors ORDER BY name")}

    def treatment_pay(self, f):
        f = f or {}
        return self._once(f.get("request_id"), "treatment_pay", lambda: self._treatment_pay(f))

    def _treatment_pay(self, f):
        pid = self._fin.treatment_pay(f, self._who())
        pay = self._db.one("SELECT * FROM payments WHERE id=?", (pid,))
        try:
            self._loyal.on_payment(pay, self._who())
        except ValueError:
            pass
        out = {"ok": True, "id": pid, "amount": pay["amount"]}
        import fiscal
        fs = fiscal.settings()
        if fs["enabled"] and f.get("receipt", fs["auto"]):
            try:
                out["receipt"] = self._fiscal.for_payment(pid, f.get("contact", ""), self._who())
            except ValueError as e:  # the payment stays; the receipt can be printed later from the cash screen
                out["receipt"] = {"status": "error", "error": str(e)}
        return out

    def treatment_pending(self, patient_id=None):
        return self._fin.treatment_pending(patient_id or None)

    def treatment_link(self, payment_id, invoice_id):
        return self._fin.treatment_link(payment_id, invoice_id, self._who())

    def treatment_unlink(self, payment_id):
        return self._fin.treatment_unlink(payment_id, self._who())

    def treatment_to_advance(self, payment_id):
        return self._fin.treatment_to_advance(payment_id, self._who())

    def schedule(self, invoice_id):
        return self._fin.schedule(invoice_id)

    def schedule_draft(self, invoice_id, count=3, first=None, step="month"):
        inv = self._db.one("SELECT total FROM invoices WHERE id=?", (invoice_id,))
        if not inv:
            raise ValueError("Счёт не найден")
        paid = self._db.one("SELECT COALESCE(SUM(amount),0) AS s FROM payments WHERE invoice_id=?", (invoice_id,))["s"]
        return self._fin.schedule_draft(inv["total"], paid, count, first or None, step)

    def schedule_save(self, f):
        return self._fin.schedule_save(f, self._who())

    def schedule_delete(self, invoice_id):
        return self._fin.schedule_delete(invoice_id)

    def overdue_payments(self):
        return self._fin.overdue()

    def membership_types(self, all_=False):
        return self._fin.mtypes(bool(all_))

    def membership_type_save(self, f):
        return self._fin.mtype_save(f)

    def membership_type_delete(self, mid):
        return self._fin.mtype_delete(mid)

    def membership_sell(self, f):
        r = self._fin.membership_sell(f, self._who())
        self._mot.stamp_invoice(r["invoice_id"], self._me())
        self._stock.on_invoice(r["invoice_id"], self._who())
        return r

    def memberships(self, patient_id, active_only=False):
        return self._fin.memberships(patient_id, bool(active_only))

    def membership_cancel(self, mid):
        return self._fin.membership_cancel(mid)

    def cash_shift(self):
        return self._fin.shift_current()

    def cash_shift_open(self, f):
        return self._fin.shift_open(f, self._who())

    def cash_move(self, f):
        """Money put into or taken out of the drawer; «Расход из кассы» can go to the expenses at once."""
        f = f or {}
        return self._once(f.get("request_id"), "cash_move", lambda: self._cash_move(f))

    def _cash_move(self, f):
        eid = None
        if f.get("kind") == "out" and f.get("expense"):
            cur = self._fin.shift_current()["shift"]
            if cur and float(f.get("amount") or 0) <= cur["expected_cash"] + 0.009:
                eid = self._acc.save_expense({"amount": f.get("amount"), "category": f.get("category") or "Прочее",
                                              "method": "Наличные", "comment": (f.get("reason") or "") + (": " + f["comment"] if f.get("comment") else "")},
                                             self._who())
        try:
            return self._fin.shift_move(f, self._who(), eid)
        except ValueError:
            if eid:
                self._acc.delete_expense(eid)
            raise

    def cash_shift_close(self, f):
        out = self._fin.shift_close(f, self._who())
        import daily
        s = daily.settings()
        if daily.channels(s) and s["on_close"] and not daily.is_demo():  # 2.14: the report goes to the owner when the shift is closed
            # (3.21.3: Telegram too; 3.24: never from the demo)
            day = date.today().isoformat()
            threading.Thread(target=self._send_day_quiet, args=(day,), name="day-report", daemon=True).start()
            out["report_sending"] = True
        return out

    # --------------------------------------- 2.14: expenses of the day, the day report by e-mail --
    @staticmethod
    def _my_perms():
        from auth import PERM_KEYS, Auth
        u = _acting_user()
        return (set(Auth.effective_perms(u)) if u else set(PERM_KEYS)), u

    def day_expenses(self):
        """Today's expenses: one's own (an administrator starts every day with a clean list), all of them with «Бухгалтерия»."""
        perms, u = self._my_perms()
        return self._daily.today((u or {}).get("login") or "", "accounting" in perms)

    def day_expense_save(self, f):
        perms, u = self._my_perms()
        eid = self._daily.save(f, self._who(), (u or {}).get("login") or "", "accounting" in perms)
        return {"id": eid, **self.day_expenses()}

    def day_expense_delete(self, eid):
        perms, u = self._my_perms()
        self._daily.delete(eid, (u or {}).get("login") or "", "accounting" in perms)
        return self.day_expenses()

    def _cash_for(self, day):
        try:
            return self.cash_day(day)
        except Exception:  # noqa: BLE001
            return {}

    def _send_day_quiet(self, day):
        try:
            self._daily.send(day, self._cash_for(day), self._who() or "Программа")
        except ValueError as e:
            log.info("day report: %s", e)

    def day_report(self, day=None):
        """The report of the day as it will go by mail. Without «Бухгалтерия» — today only."""
        perms, u = self._my_perms()
        day = str(day or date.today().isoformat())[:10]
        if day != date.today().isoformat() and "accounting" not in perms:
            raise ValueError("Отчёты прошлых дней видит только директор")
        full = bool(perms & {"cash_report", "accounting"})  # without them: one's own expenses, no cash figures
        rep = self._daily.report(day, self._cash_for(day) if full else {}, None if full else ((u or {}).get("login") or ""), shifts=full)
        import daily
        return {**rep, "text": self._daily.text(rep), "state": self._daily.report_state(day), "delivery": daily.delivery()}

    def day_report_send(self, day=None, force=True):
        perms, _ = self._my_perms()
        day = str(day or date.today().isoformat())[:10]
        if day != date.today().isoformat() and "accounting" not in perms:
            raise ValueError("Отчёты прошлых дней отправляет только директор")
        return self._daily.send(day, self._cash_for(day), self._who(), force=bool(force))

    def day_report_settings(self):
        import daily
        return daily.public_settings()

    def day_report_settings_save(self, f):
        import daily
        return daily.save_settings(f if isinstance(f, dict) else {}, self._who())

    # 2.14.1: the day report in Telegram through the clinic's own bot
    @staticmethod
    def _tg_token(token=""):
        import daily
        s = daily.settings()
        token = "".join(str(token or "").split()) or daily.secret(s, "tg_token_enc")
        if not token:
            raise ValueError("Токен бота сохранён на другом компьютере и здесь не читается — вставьте его заново"
                             if s["tg_token_enc"] else "Вставьте токен бота от @BotFather")
        return token

    def day_report_tg_invite(self, token=""):
        """3.21.3: a link t.me/<bot>?start=<code> and its QR — one more recipient opens it and presses «Старт»."""
        import daily
        return daily.tg_invite(token, self._who())

    def day_report_tg_wait(self, code=""):
        """3.21.3: the window with the link asks every few seconds whether the person has pressed «Старт»."""
        import daily
        added = daily.tg_poll(self._who())
        open_ = str(code or "") in daily._invites()
        return {"added": added, "waiting": open_, "settings": daily.public_settings()}

    def day_report_tg_check(self, token=""):
        """The bot behind the token (and its link for the owner to press «Старт»)."""
        import daily
        try:
            bot = daily.tg_check(self._tg_token(token))
        except daily.TgError as e:
            raise ValueError(str(e)[0].upper() + str(e)[1:]) from e
        return bot

    def day_report_tg_chats(self, token=""):
        """Who pressed «Старт» in the bot — the owner picks who gets the report."""
        import daily
        try:
            return daily.tg_chats(self._tg_token(token))
        except daily.TgError as e:
            raise ValueError(str(e)[0].upper() + str(e)[1:]) from e

    def cash_shifts(self, limit=40):
        return self._fin.shifts(limit)

    def cash_shift_info(self, sid):
        sh = self._fin.shift(sid)
        if not sh:
            raise ValueError("Смена не найдена")
        b = sh["closed_at"] or "9999"
        sh["payment_rows"] = self._db.q("""SELECT pay.*, p.name AS patient_name FROM payments pay LEFT JOIN patients p ON p.id=pay.patient_id
                                           WHERE pay.created_at>=? AND pay.created_at<=? AND pay.method IN ('Наличные','Карта','СБП','Перевод')
                                           ORDER BY pay.created_at""", (sh["opened_at"], b))
        return sh

    # ------------------------------------------------ 3.22: «Передача денежных средств» --
    def _ct_me(self):
        """(the employee, their login, whether they see every transfer). The program itself (a clinic without logins) sees all
        but cannot hand money over or confirm: the recipient confirms under their own account."""
        perms, u = self._my_perms()
        return u, (u or {}).get("login") or "", "cash_control" in perms

    @staticmethod
    def _ct_line(t):
        import cash_transfer
        return (f"№ {t['number']}: {cash_transfer._rub(t['amount'])} — {t['created_by'] or '—'} → {t['to_name'] or '—'} "
                f"({(t.get('kind_title') or '').lower()}), {(t.get('dest_title') or '').lower()}")

    def _ct_view(self, t):
        u, login, control = self._ct_me()
        t["can"] = self._ct.can(t, login, control) if u else {"view": True, "confirm": False, "reject": False, "return": False,
                                                                 "attach": False, "print": True}
        if not t["can"]["view"]:
            raise ValueError("Это передача другого сотрудника")
        return t

    def cash_transfer_form(self):
        """The form «Передать деньги»: the drawer by the count of the open shift, who may receive, where the money goes."""
        _, login, _ = self._ct_me()
        return self._ct.form(login)

    def cash_transfer_make(self, f):
        """The administrator hands cash over; the window prints the act in two copies at once (cash_transfer_printed)."""
        f = f or {}
        u, _, _ = self._ct_me()

        def run():
            t = self._ct.make(f, u)
            self._journal("Передача денег из кассы", self._ct_line(t))
            return self._ct_view(t)
        return self._once(f.get("request_id"), "cash_transfer_make", run)

    def cash_transfers(self, f=None):
        f = f if isinstance(f, dict) else {}
        u, login, control = self._ct_me()
        control = control or u is None
        return {"items": self._ct.items(login, control, f.get("from"), f.get("to"), bool(f.get("open_only"))),
                "in_transit": self._fin._in_transit(), "control": control, "login": login}

    def cash_transfer_info(self, tid):
        return self._ct_view(self._ct.get(tid))

    def cash_transfer_confirm(self, tid, note=""):
        """«Пересчитал и подтвердил получение» — only the recipient, under their own account (a collector's: the director)."""
        u, _, control = self._ct_me()
        t = self._ct.confirm(tid, u, control, note)
        self._journal("Получение денег подтверждено", self._ct_line(t))
        return self._ct_view(t)

    def cash_transfer_reject(self, tid, reason=""):
        u, _, control = self._ct_me()
        t = self._ct.reject(tid, u, control, reason)
        self._journal("Получатель не подтвердил передачу денег", self._ct_line(t) + f"; причина: {t['reject_reason']}")
        return self._ct_view(t)

    def cash_transfer_return(self, tid, reason=""):
        u, _, control = self._ct_me()
        t = self._ct.give_back(tid, u, control, reason)
        self._journal("Переданные деньги возвращены в кассу", self._ct_line(t) + f"; {t['return_reason']}")
        return self._ct_view(t)

    def cash_transfer_printed(self, tid, copies=2):
        u, _, control = self._ct_me()
        t = self._ct.printed(tid, u, control, copies)
        self._journal("Акт приёма-передачи денег напечатан", f"№ {t['number']}" + (" (повторно)" if t["printed"] > 1 else ""))
        return self._ct_view(t)

    def cash_transfer_file_add(self, tid, name, data_b64, title=""):
        """The signed act or the collector's receipt (PDF or a photo) — attached at any time, never removed."""
        import files
        u, login, control = self._ct_me()
        t = self._ct.get(tid)
        if not self._ct.can(t, login, control)["attach"]:
            raise ValueError("Это передача другого сотрудника")
        fr = self._files.add_stock_file(name, files.b64_bytes(data_b64), self._who(), files.CASH_OWNER)
        t = self._ct.file_add(tid, u, control, fr["id"], title or fr.get("title") or name)
        self._journal("Документ к передаче денег", f"№ {t['number']}: {title or name}")
        return self._ct_view(t)

    def cash_transfer_file_open(self, tid, file_id):
        import files
        _, login, control = self._ct_me()
        f = self._ct.file_of(tid, file_id, login, control)
        return {**self._files.stock_photo(f["file_id"], files.CASH_OWNER), "title": f["title"]}

    def cash_transfer_report(self, date_from=None, date_to=None):
        """Per recipient for any period (the director: everyone; anyone else: their own transfers)."""
        u, login, control = self._ct_me()
        return self._ct.report(date_from, date_to, login, control or u is None)

    def cash_transfer_journal(self, date_from=None, date_to=None):
        """«Журнал финансового контроля»: every step of every transfer (the director: all; anyone else: their own)."""
        u, login, control = self._ct_me()
        return self._ct.journal(date_from, date_to, login, control or u is None)

    def insurers(self, all_=False):
        return self._fin.insurers(bool(all_))

    def insurer_save(self, f):
        return self._fin.insurer_save(f)

    def ins_docs(self, patient_id):
        return self._fin.ins_docs(patient_id)

    def ins_doc_save(self, f):
        return self._fin.ins_doc_save(f)

    def ins_doc_delete(self, did):
        return self._fin.ins_doc_delete(did)

    def ins_summary(self):
        return {**self._fin.ins_summary(), "registries": self._fin.registries()}

    def ins_candidates(self, insurer_id, date_from=None, date_to=None):
        return self._fin.ins_invoices(insurer_id, date_from or None, date_to or None)

    def registry_make(self, f):
        return self._fin.registry_make(f, self._who())

    def registry(self, rid):
        return self._fin.registry(rid)

    def registry_status(self, rid, status):
        return self._fin.registry_status(rid, status)

    def registry_pay(self, rid, f=None):
        return self._fin.registry_pay(rid, f or {}, self._who())

    def registry_delete(self, rid):
        return self._fin.registry_delete(rid)

    def registry_xlsx(self, rid):
        title, head, rows = self._fin.registry_table(rid)
        return self.export_xlsx(title, head, rows)

    # ---------------------------------------------------------------- lab --
    def lab_options(self):
        import lab
        return {"labs": self._lab.labs(), "works": lab.WORKS, "shades": lab.SHADES, "statuses": lab.STATUSES}

    def lab_orders(self, status="open", lab_id=None, patient_id=None, doctor_id=None):
        return self._lab.orders(status, lab_id or None, patient_id or None, doctor_id or None)

    def lab_order(self, oid):
        return self._lab.order(oid)

    def lab_save(self, f):
        return self._lab.save(f or {}, self._who())

    def lab_status(self, oid, status):
        return self._lab.set_status(oid, status)

    def lab_pay(self, oids, method="Безналичный перевод"):
        return self._lab.mark_paid(oids, self._acc, method, self._who())

    def labs_save(self, f):
        return self._lab.save_lab(f or {})

    def lab_summary(self):
        return self._lab.summary()

    # ------------------------------------------------------------ loyalty --
    def loyalty_settings(self):
        import loyalty
        return loyalty.settings()

    def loyalty_settings_save(self, f):
        import loyalty
        return loyalty.save_settings(f or {})

    def cert_sell(self, f):
        return self._loyal.sell(f or {}, self._who())

    def cert_info(self, code):
        return self._loyal.certificate(code)

    def cert_list(self, status="active"):
        return self._loyal.certificates(status)

    def cert_cancel(self, code):
        return self._loyal.cancel_certificate(code)

    def bonus_info(self, patient_id):
        import loyalty
        return {"balance": self._loyal.bonus_balance(patient_id), "history": self._loyal.bonus_history(patient_id)[:30],
                "family": self._loyal.family_of(patient_id), "settings": loyalty.settings()}

    def bonus_adjust(self, patient_id, amount, comment):
        return self._loyal.adjust(patient_id, amount, comment, self._who())

    def family_save(self, f):
        return self._loyal.save_family(f or {})

    def family_leave(self, patient_id):
        return self._loyal.leave_family(patient_id)

    # ---------------------------------------------------------------- SBP --
    def sbp_settings(self):
        s = config.load_settings().get("sbp") or {}
        return {"qr": s.get("qr") or "", "label": s.get("label") or "", "clinic": self._clinic().get("name") or ""}

    def sbp_settings_save(self, f):
        f = f or {}
        qr = str(f.get("qr") or "")
        if qr and (not qr.startswith("data:image/") or len(qr) > 3_000_000):
            raise ValueError("Загрузите картинку QR-кода (PNG или JPEG до 2 МБ)")
        config.save_settings({"sbp": {"qr": qr, "label": str(f.get("label") or "")[:200]}})
        return self.sbp_settings()

    def sbp_to_tablet(self, tid, amount, patient_id=None):
        """Show the clinic's SBP QR code and the sum on the patient tablet."""
        s = self.sbp_settings()
        if not s["qr"]:
            raise ValueError("Загрузите QR-код СБП в Настройках → «Бонусы, сертификаты и СБП»")
        p = self._db.patient(patient_id) if patient_id else None
        return self._tablets.send(tid, {"kind": "qr", "title": "Оплата по СБП", "patient": (p or {}).get("name") or "",
                                        "html": "", "qr": s["qr"], "amount": round(float(amount or 0), 2), "label": s["label"]}, self._who())

    # ------------------------------------------------------ fiscal receipts --
    def fiscal_status(self):
        import fiscal
        return {**self._fiscal.status(), "pay_types": fiscal.PAY_TYPE, "method_titles": fiscal.METHOD_TITLES}

    def fiscal_open_shift(self):
        return self._fiscal.open_shift(self._who())

    def fiscal_close_shift(self):
        return self._fiscal.close_shift(self._who())

    def fiscal_x_report(self):
        return self._fiscal.x_report(self._who())

    def fiscal_receipts(self, day=None, status=None):
        return self._fiscal.receipts(day, status)

    def fiscal_receipt(self, rid):
        return self._fiscal.receipt(rid)

    def fiscal_retry(self, rid, checked=None):
        return self._fiscal.retry(rid, self._who(), checked if checked in ("printed", "not_printed") else None)

    def fiscal_refund(self, rid):
        return self._fiscal.refund(rid, self._who())

    def fiscal_for_payment(self, payment_id, contact=""):
        return self._fiscal.for_payment(payment_id, contact, self._who())

    def fiscal_settings(self):
        import fiscal
        return {"settings": fiscal.settings(), "drivers": fiscal.DRIVERS, "taxation": fiscal.TAXATION, "taxes": fiscal.TAXES}

    def fiscal_save_settings(self, f):
        import fiscal
        cur = fiscal.settings()
        new = {k: f[k] for k in fiscal.DEFAULTS if k in f}
        if new.get("driver", cur["driver"]) not in fiscal.DRIVERS:
            raise ValueError("Неизвестный тип кассы")
        if new.get("taxation", cur["taxation"]) not in fiscal.TAXATION or new.get("tax", cur["tax"]) not in fiscal.TAXES:
            raise ValueError("Неизвестная система налогообложения или ставка НДС")
        for k in ("enabled", "auto"):
            if k in new:
                new[k] = bool(new[k])
        config.save_settings({"fiscal": {**cur, **new}})
        return self.fiscal_settings()

    def fiscal_check(self):
        return self._fiscal.check()

    def cash_day(self, day):
        """The day's payments; «money» is what actually came in: without certificate and bonus payments,
        plus certificates sold that day."""
        import loyalty
        out = self._local.cash_day(day)
        out["cert_sales"] = self._loyal.sales_day(day)
        sold = round(sum(x["amount"] for x in out["cert_sales"]), 2)
        non_money = sum(v for k, v in out["by_method"].items() if k in (loyalty.CERT, loyalty.BONUS))
        out["money_total"] = round(out["total"] - non_money + sold, 2)
        out["cert_sold"] = sold
        out["refunds"] = round(-sum(x["amount"] for x in out["payments"] if x.get("kind") == "refund"), 2)
        out["by_method"].pop("Из аванса", None)  # a move of the advance: +sum on the invoice, −sum on the advance
        out["shift"] = self._fin.shift_current()["shift"]
        out["unbilled"] = self._fin.treatment_summary(day)  # 3.23: оплата лечения без услуг
        return out

    def journal(self, show_done=False):
        items = self._local.journal(show_done)
        for it in items:  # double bookings matter for manual transfer too
            if it["kind"] == "visit" and not it["transferred"] and it.get("push_status") != "conflict":
                lv = self._db.one("SELECT * FROM local_visits WHERE id=?", (it["id"],))
                if lv and lv["action"] not in ("cancel", "status"):
                    it["conflict_text"] = self._visit_conflicts(lv)
        return items

    def write_map_default(self):
        from pusher import DEFAULT_WRITE_MAP
        return DEFAULT_WRITE_MAP

    def retry_push(self, table, rid):
        if table not in ("local_visits", "patients", "patient_edits", "records"):
            return False
        with self._db.tx() as c:
            c.execute(f"UPDATE {table} SET push_status=NULL, push_error=NULL WHERE id=? AND COALESCE(transferred,0)=0", (rid,))
        self._worker.trigger()
        return True

    def mark_transferred(self, table, ids, done=True):
        self._local.mark_transferred(table, ids, done, self._who())
        return True

    # ------------------------------------------- 3.3: no double entry (medical records → Dentist Plus) --
    def _dp_scope(self):
        """Everything for the director and staff with «Отчёты» or «Перенос в Dentist Plus»; a doctor — own records."""
        perms, u = self._my_perms()
        if u is None or u.get("role") == "director" or perms & {"reports", "transfer"}:
            return {"all": True, "doctor_id": (u or {}).get("doctor_id")}
        return {"all": False, "doctor_id": (u or {}).get("doctor_id")}

    def _dp_can_mark(self, rids):
        import dp_transfer
        perms, _ = self._my_perms()
        if not perms & {"transfer", "medcard_edit"}:
            raise ValueError("Отмечать перенос может врач или сотрудник с правом «Перенос в Dentist Plus»")
        scope = self._dp_scope()
        if scope["all"]:
            return
        if not scope["doctor_id"]:
            raise ValueError("Ваша учётная запись не связана с врачом — попросите директора указать врача в «Сотрудниках»")
        for rid in rids:
            r = self._db.one("SELECT doctor_id FROM records WHERE id=?", (str(rid),))
            if r and not dp_transfer.can_see(scope, r["doctor_id"]):
                raise ValueError("Отмечать можно только свои записи медкарты")

    def dp_transfer_settings(self):
        import dp_transfer
        return dp_transfer.settings(self._db)

    def dp_transfer_settings_save(self, f):
        import dp_transfer
        return dp_transfer.save_settings(self._db, f)

    def dp_text(self, form):
        """The text of an unsaved record (the editor, dictation, the AI) by the sections of Dentist Plus."""
        import dp_transfer
        return dp_transfer.build(dp_transfer.from_form(form), dp_transfer.settings(self._db))

    def dp_copy(self, rid, section=None):
        """The text of a saved record for Dentist Plus — whole or one section; remembers who copied it and, with
        «отмечать после копирования» on, marks the whole record transferred."""
        import dp_transfer
        s = dp_transfer.settings(self._db)
        r = self._local.record(str(rid or ""))
        if not r:
            raise ValueError("Запись медкарты не найдена")
        b = dp_transfer.build(r["data"], s)
        out = {**b, "record_id": r["id"], "section": None, "marked": False, "auto_mark": s["auto_mark"]}
        if section:
            sec = next((x for x in b["sections"] if x["key"] == section), None)
            if not sec:
                raise ValueError("Этот раздел выключен в настройках переноса")
            out.update(text=sec["text"], section=sec["key"], title=sec["title"], empty=not sec["text"])
        can_mark = True
        try:
            self._dp_can_mark([r["id"]])
        except ValueError:
            can_mark = False
        out.update(dp_transfer.copied(self._db, r["id"], self._who(), auto=can_mark and not section, s=s))
        return out

    def dp_mark(self, ids, done=True):
        """Mark records «перенесено в Dentist Plus» (or take the mark off). Goes to the action journal."""
        import dp_transfer
        ids = [str(i) for i in (ids if isinstance(ids, (list, tuple)) else [ids]) if i]
        self._dp_can_mark(ids)
        n = dp_transfer.mark(self._db, ids, bool(done), self._who())
        return {"changed": n, "pending": dp_transfer.count(self._db, self._dp_scope())}

    def dp_pending(self, date_from=None, date_to=None, doctor_id=None, show_done=False):
        import dp_transfer
        scope = self._dp_scope()
        out = dp_transfer.pending(self._db, scope, date_from, date_to, doctor_id, bool(show_done))
        out["doctors"] = self._db.doctors() if scope["all"] else []
        out["linked"] = bool(scope["all"] or scope["doctor_id"])
        return out

    def dp_reconcile(self, date_from=None, date_to=None, doctor_id=None):
        import dp_transfer
        out = dp_transfer.reconcile(self._db, date_from, date_to, doctor_id or None)
        out["doctors"] = self._db.doctors()
        return out

    # ------------------------------------------------------------ status --
    def status(self):
        s = config.load_settings()
        st = self._worker.status()
        st["demo"] = bool(s.get("demo"))
        st["configured"] = bool(s.get("login") and s.get("pass_enc"))
        st["counts"] = self._db.counts()
        st["pending"] = self._db.pending_count()
        st["transfer_mode"] = s.get("transfer_mode", "manual")
        try:
            import dp_main
            st["dp_main"] = dp_main.status(self._db)
            if st["dp_main"]["role"] == "follower":
                st["configured"] = True  # the data comes from the computer that talks to Dentist Plus
        except Exception:  # noqa: BLE001
            log.exception("status dp_main")
        st["version"] = config.VERSION
        st["brand"] = config.BRAND
        import addon
        st["addon"] = addon.info(s)  # 3.2: the director may switch the mode while others work
        try:
            from auth import Auth
            u = _acting_user()
            if u is None or {"stock_view", "stock_edit"} & set(Auth.effective_perms(u)):
                mats = self._stock.materials()
                st["stock_low"] = sum(1 for m in mats if m["low"] or m["balance"] < 0)
                st["stock_exp"] = sum(1 for m in mats if m["exp_state"])
                st["stock_alerts"] = sum(1 for m in mats if m["low"] or m["balance"] < 0 or m["exp_state"])
            if u is None or {"equipment", "stock_view"} & set(Auth.effective_perms(u)):  # 3.14: the badge of «Оборудование»
                due = self._stock.eq_due()  # 3.16: «Контроль сроков ТО»: overdue and due within the set days
                st["eq_due"] = len(due["items"])
                st["eq_overdue"] = due["overdue"]
            sp = set(Auth.effective_perms(u)) if u else {"stock_approve", "stock_edit"}
            if {"stock_approve", "stock_ops", "stock_edit", "stock_request"} & sp:  # 3.10: the manager, the storekeeper, the nurse (3.31 the doctor)
                c = self._sflow.counts((u or {}).get("login") or "", "stock_approve" in sp, "stock_edit" in sp)
                st["stock_wait"] = c.get("to_approve", 0) + c.get("to_issue", 0) + c.get("my_rejected", 0)
        except Exception:  # noqa: BLE001
            pass
        try:  # 3.6: the automatic plan statuses (at most every 10 minutes) and the abandoned plans to call about
            self._pst.tick()
            from auth import Auth
            u = _acting_user()
            if u is None or "marketing" in Auth.effective_perms(u):
                st["plan_calls"] = self._pst.due_count()
        except Exception:  # noqa: BLE001
            log.exception("status 3.6")
        try:  # 3.5: the automatic write-off by visits (at most every 5 minutes, only in the mode «сразу») and the drafts
            self._sauto.tick()
            from auth import Auth
            u = _acting_user()
            if u is None or "stock_edit" in Auth.effective_perms(u):
                st["stock_visits"] = self._sauto.draft_count()
        except Exception:  # noqa: BLE001
            log.exception("status 3.5")
        try:  # 3.22: transfers of cash waiting for this employee (the notice, the badge of «Касса»); the director: every open one
            from auth import Auth
            u = _acting_user()
            p = set(Auth.effective_perms(u)) if u else set()
            if u is not None and p & {"cash_transfer", "cash_receive", "cash_control"}:
                st.update(self._ct.for_status(u.get("login") or "", "cash_control" in p))
            self._ct.tick()  # the director hears in Telegram of what is not confirmed (the computer that sends the reports)
        except Exception:  # noqa: BLE001
            log.exception("status 3.22")
        try:
            from auth import Auth
            u = _acting_user()
            if u is None or "lab" in Auth.effective_perms(u):
                ls = self._lab.summary()
                st["lab_due"] = ls["overdue"] + ls["fitting_today"]
        except Exception:  # noqa: BLE001
            pass
        try:
            from auth import Auth
            u = _acting_user()
            if u is None or "marketing" in Auth.effective_perms(u):
                self._crm.auto()  # the rules run at most every 10 minutes
                st["crm_due"] = self._crm.due_count((u or {}).get("login") or "")
        except Exception:  # noqa: BLE001
            log.exception("crm tasks")
        try:
            from auth import Auth
            u = _acting_user()
            if u is None or "settings" in Auth.effective_perms(u):
                import backup
                st["backup_warn"] = backup.warning()
                import cloud
                if cloud.configured():
                    c = self._cloud_obj().status()
                    sub = c.get("subscription") or {}
                    st["cloud"] = {"error": c["error"], "offline": c["offline"], "pending": c["pending"],
                                   "conflicts": c["conflicts"], "last_ok": c["last_ok"], "state": sub.get("state"),
                                   "days_left": sub.get("days_left"), "plan_title": sub.get("plan_title")}
        except Exception:  # noqa: BLE001
            pass
        try:
            import updates
            us = updates.UPDATER.state
            st["update"] = {"available": us["available"], "latest": us["latest"], "downloading": us["downloading"],
                            "progress": us["progress"], "ready": bool(us["ready"]), "error": us["error"] if us["available"] else "",
                            "note": us.get("note") or "", "delta": bool(us.get("delta")),  # 3.12: what and from where
                            "dl_size": us.get("dl_size") or 0,
                            "installing": bool(us.get("installing")), "auto": us.get("auto")}  # 3.21: by itself
        except Exception:  # noqa: BLE001
            pass
        try:  # 2.14: the employee's rights now (the director may change a position while the employee works)
            from auth import Auth
            u = _acting_user()
            if u is not None:
                st["me_perms"] = Auth.effective_perms(u)
            self._daily.tick(self._cash_for)  # the day report at the set time, at most every 5 minutes
            self._prep.tick()  # 3.4: the week (Mondays) and month (the 1st) report, only when a channel is set up
        except Exception:  # noqa: BLE001
            log.exception("status 2.14")
        try:  # 3.27: «Задачи» — the open tasks of this employee (the bell at the top)
            u = _acting_user()
            if u is not None and u.get("login"):
                st["tasks_mine"] = self._tasks.open_count(u["login"])
        except Exception:  # noqa: BLE001
            log.exception("status tasks")
        try:  # 3.3: records not transferred to Dentist Plus (the counter) and the reminder at the end of the day
            import dp_transfer
            perms, u = self._my_perms()
            if u is None or perms & {"transfer", "reports", "medcard_edit"}:
                st["dp"] = dp_transfer.status(self._db, self._dp_scope(), u)
        except Exception:  # noqa: BLE001
            log.exception("status 3.3")
        try:  # 3.0: a new computer asks to join the clinic network — the director answers on any of his computers
            import p2p
            u = _acting_user()
            if u is not None and u.get("role") == "director":
                st["pair_requests"] = p2p.pending_pairs()
            if p2p.NODE:
                ps = p2p.NODE.status()
                st["net"] = {"peers": len(ps["peers"]), "online": sum(1 for p in ps["peers"] if p["online"]),
                             "last_ok": ps["last_ok"], "conflicts_new": ps["conflicts_new"], "paused": ps["paused"],
                             "clock": ps.get("clock") or []}  # М14
        except Exception:  # noqa: BLE001
            log.exception("status 3.0")
        return st

    def sync_now(self):
        self._worker.trigger()
        return True

    # ------------------------------------- 3.7.2: one computer talks to Dentist Plus --
    def dp_main_status(self):
        import dp_main
        return dp_main.status(self._db)

    def dp_main_claim(self):
        self._director("Выбирать компьютер для обмена с Dentist Plus")
        import dp_main
        if not dp_main._in_network():
            raise ValueError("Обмен с Dentist Plus можно передать только компьютеру, подключённому к сети клиники. "
                             "Подключите его к сети клиники (Настройки → «Компьютеры и сеть» → «Сеть клиники») и повторите")
        s = config.load_settings()
        if not (s.get("login") and s.get("pass_enc")):
            raise ValueError("Сначала укажите на этом компьютере логин и пароль API Dentist Plus")
        dp_main.claim(self._db)
        try:
            import p2p
            if p2p.NODE:
                p2p.NODE.wake(full=True)
        except Exception:  # noqa: BLE001
            pass
        self._worker.trigger()
        return dp_main.status(self._db)

    def dp_main_failover(self, on=None, minutes=None):
        """3.21.1: the role moves by itself when the main computer is gone longer than `minutes` (a clinic setting)."""
        self._director("Менять автоматический переход обмена с Dentist Plus")
        import dp_main
        dp_main.set_failover(self._db, on, minutes)
        return dp_main.status(self._db)

    def dp_main_resume(self):
        """3.21.1: log in to Dentist Plus again before the pause after «тем же логином вошли с другого компьютера» ends."""
        self._director("Возобновлять вход в Dentist Plus")
        import dp_main
        dp_main.resume(self._db)
        self._worker.trigger()
        return dp_main.status(self._db)

    def dp_main_release(self):
        """3.21.1: send to Dentist Plus without waiting for the old main computer (the director checked Dentist Plus)."""
        self._director("Отправлять в Dentist Plus без ожидания прежнего основного компьютера")
        import dp_main
        dp_main.release(self._db)
        self._worker.trigger()
        return dp_main.status(self._db)

    # ---------------------------------------------------- dictation and AI --
    def speech_status(self):
        import ai
        import speech
        return {**speech.status(), "ai": ai.public_settings()}

    def speech_download(self, size):
        import speech
        return speech.download(size)

    def speech_use(self, size):
        import speech
        return speech.use_size(size)

    @staticmethod
    def _audio(audio_b64, mime):
        import base64
        if not audio_b64:
            raise ValueError("Пустая запись")
        audio = base64.b64decode(audio_b64.split(",", 1)[-1])
        if len(audio) > 30 * 1024 * 1024:
            raise ValueError("Слишком длинная запись. Диктуйте частями до 15 минут.")
        return audio, ".ogg" if "ogg" in mime else ".wav" if "wav" in mime else ".mp4" if "mp4" in mime else ".webm"

    def dictate(self, audio_b64, mime="audio/webm", patient_id=None, mode="dictation", doctor_id=None):
        """A recording from the doctor's microphone → text → record fields. Nothing is saved here:
        the doctor checks the result in the form and saves it.
        mode="visit": a recording of the whole visit; replies are signed «Врач», «Ассистент», «Пациент»
        by the employees' voice prints."""
        import speech
        if mode == "visit" and patient_id and not self._consents.has(patient_id):
            raise ValueError("Нет согласия пациента на запись приёма. Отметьте согласие и запишите приём снова.")
        audio, suffix = self._audio(audio_b64, mime)
        phrases = " ".join(t["title"] for t in self._local.templates("phrase")[:30])
        if mode != "visit":
            rec = speech.transcribe(audio, suffix, phrases)
            out = self.parse_dictation(rec["text"], patient_id)
            out.update(duration=rec["duration"], seconds=rec["seconds"], model=rec["model"])
            return out
        import voices
        rec = speech.transcribe(audio, suffix, phrases, words=True)
        note = ""
        try:
            me = _acting_user()
            cands = voices.candidates(self._db, doctor_id or None, me["id"] if me else None)
        except Exception:  # noqa: BLE001  (no staff table in a bare test database)
            cands = []
        if not cands:
            note = "Голоса сотрудников не записаны — реплики не подписаны. Настройки → «Голос и ИИ» → «Голоса сотрудников»."
        elif not voices.is_ready():
            cands, note = [], "Модель различения голосов не скачана — реплики не подписаны."
        lines = voices.label_words(rec["wav"], rec["words"], cands) if rec["words"] else []
        text = voices.as_text(lines) or rec["text"]
        out = self.parse_dictation(text, patient_id)
        out.update(duration=rec["duration"], seconds=rec["seconds"], model=rec["model"], mode="visit", voice_note=note,
                   speakers=sorted({lbl for lbl, _ in lines if lbl}))
        return out

    # employees' voice prints (who is speaking in a visit recording)
    def voice_status(self):
        import voices
        from auth import role_base
        vp = voices.prints(self._db)
        try:
            users = self._db.q("SELECT id, name, position, role, doctor_id FROM users WHERE status='active' ORDER BY name")
        except Exception:  # noqa: BLE001
            users = []
        staff = [{"id": u["id"], "name": u["name"], "position": u["position"] or "", "label": voices.role_label(dict(u)),
                  "role": u["role"], "voice": {k: vp[u["id"]][k] for k in ("seconds", "quality", "updated_at")} if u["id"] in vp else None}
                 for u in users if role_base(u["role"]) not in ("storekeeper",)]
        return {"model": voices.status(), "staff": staff}

    def voice_download(self):
        import voices
        return voices.download()

    def voice_enroll(self, user_id, audio_b64, mime="audio/webm"):
        import voices
        audio, suffix = self._audio(audio_b64, mime)
        p = voices.make_print(voices.decode(audio, suffix))
        voices.save_print(self._db, int(user_id), p)
        return {"seconds": p["seconds"], "quality": p["quality"]}

    def voice_delete(self, user_id):
        import voices
        voices.delete_print(self._db, int(user_id))
        return True

    def parse_dictation(self, text, patient_id=None):
        """Text (recognized or typed) → record fields: AI if it is on and reachable, otherwise offline rules.
        Text with replies signed «Врач: …», «Пациент: …» is treated as a visit conversation."""
        import ai
        import dictation
        import re
        # an employee signed by position (older recordings, or typed by hand) is the treating doctor
        text = re.sub(r"^(Директор|Администратор|Сотрудник)\s*:", "Врач:", text or "", flags=re.M)
        talk = bool(re.search(r"^(Врач|Ассистент|Пациент)\s*:", text, re.M))
        plain = re.sub(r"^(Врач|Ассистент|Пациент|Директор|Администратор|Сотрудник)\s*:\s*", "", text or "", flags=re.M)
        base = dictation.parse(plain)
        if talk:
            base["text"] = text
        out = {**base, "engine": "rules", "ai_error": None, "auto_insert": bool(ai.settings().get("auto_insert"))}
        if ai.settings()["enabled"] and (text or "").strip():
            p = self._db.patient(patient_id) if patient_id else None
            try:
                smart = ai.structure(base["text"], names=[p["name"]] if p else [], conversation=talk)
                out.update(fields={**base["fields"], **smart["fields"]}, diagnoses=smart["diagnoses"] or base["diagnoses"],
                           teeth={**base["teeth"], **smart["teeth"]}, engine="ai")
            except ValueError as e:
                out["ai_error"] = str(e)
        return out

    # AI on this computer: Ollama and a Qwen / Gemma model downloaded from the settings
    def local_ai_status(self):
        import llm_local
        return llm_local.status()

    def local_ai_install(self):
        import llm_local
        return llm_local.install()

    def local_ai_pull(self, model):
        import llm_local
        return llm_local.pull(model)

    def local_ai_use(self, model):
        import llm_local
        return llm_local.use(model)

    def local_ai_delete(self, model):
        import llm_local
        return llm_local.delete(model)

    def ai_settings_save(self, f):
        import ai
        return ai.save(f)

    def ai_test(self):
        import ai
        return ai.test()

    # 2.13: the clinic's own local model and its quality check
    def local_ai_custom(self):
        import llm_local
        return llm_local.make_custom()

    def local_ai_eval(self, model=""):
        import ai
        import llm_local
        return llm_local.evaluate(str(model or ai.settings().get("model") or llm_local.CUSTOM))

    # ------------------------------------------------ 2.13: AI in the work --
    def assistant_ask(self, text, ctx=None):
        """The assistant in the corner: an answer from the program's data with this employee's rights."""
        from assistant import Assistant
        return Assistant(self).ask(text, ctx if isinstance(ctx, dict) else {})

    def assistant_voice(self, audio_b64, mime="audio/webm", ctx=None):
        import speech
        audio, suffix = self._audio(audio_b64, mime)
        rec = speech.transcribe(audio, suffix, "Кто у меня завтра? Запиши Петрову на четверг к Гусевой. Выручка за октябрь.")
        out = self.assistant_ask(rec["text"], ctx)
        out["heard"] = rec["text"]
        return out

    def ai_write(self, kind, record_id=None, patient_id=None, invoice_id=None, data=None):
        """A draft from the record: recommendations in plain words, an extract, a letter to the insurance company.
        `data` — the record form that is not saved yet."""
        import ai_docs
        rec = self._local.record(record_id) if record_id else None
        if not rec and isinstance(data, dict) and patient_id:
            rec = {"id": None, "patient_id": patient_id, "visit_id": data.get("visit_id"), "date": data.get("date"), "data": data}
        if not rec and patient_id:
            recs = self._local.records(patient_id)
            rec = recs[0] if recs else None
        if not rec:
            raise ValueError("В медкарте пациента нет записей — сначала проведите лечение")
        services = []
        inv = self._local.invoice(invoice_id) if invoice_id else None
        if not inv and rec.get("visit_id"):
            inv = next((i for i in self._local.invoices(rec["patient_id"]) if i.get("visit_id") == rec["visit_id"]
                        and (i.get("kind") or "invoice") == "invoice"), None)
        if inv:
            services = [str(x.get("title") or "") + (f" (зуб {x['tooth']})" if x.get("tooth") else "") for x in inv["items"]]
        p = self._db.patient(rec["patient_id"])
        out = ai_docs.write(kind, rec, services, names=[p["name"]] if p else [])
        out["record_id"] = rec["id"]
        return out

    def ai_plan_variant(self, v):
        import ai_docs
        return ai_docs.plan_variant(v if isinstance(v, dict) else {})

    def ai_translate(self, lines, lang, patient_id=None):
        import ai_docs
        p = self._db.patient(patient_id) if patient_id else None
        return ai_docs.translate(lines, lang, names=[p["name"]] if p else [])

    def ai_langs(self):
        import ai
        import ai_docs
        return {"langs": ai_docs.LANG_TITLE, "kinds": ai_docs.KINDS, "enabled": ai.enabled()}

    def medcheck_patient(self, pid):
        import medcheck
        return medcheck.check_patient(self._db, self._local, pid)

    def medcheck_record(self, f):
        import medcheck
        f = f if isinstance(f, dict) else {}
        xr = [r["taken_at"] or r["created_at"] for r in self._db.q(
            "SELECT taken_at, created_at FROM patient_files WHERE patient_id=? AND kind='xray'", (str(f.get("patient_id") or ""),))]
        return medcheck.check_record(f, xr)

    def director_weekly(self, week=None, use_ai=False):
        """The weekly summary for the director; with use_ai the model retells it as a short note (kept per week)."""
        import ai
        w = self._dir.weekly(week)
        key = f"ai_weekly:{w['week']}"
        cached = self._db.meta_get(key)
        if cached:
            w["ai_text"] = cached
        if use_ai and ai.enabled():
            try:
                w["ai_text"] = ai.generate("Перескажи директору клиники сводку за неделю короткой запиской: 3–5 предложений, "
                                           "до 700 знаков, сначала главное, затем 1–2 конкретных совета, что сделать на этой "
                                           "неделе. Цифры не меняй, без приветствия и заголовка.",
                                           w["title"] + "\n" + "\n".join(w["lines"]), max_chars=800)
                self._db.meta_set(key, w["ai_text"])
            except ValueError as e:
                w["ai_error"] = str(e)
        w["ai"] = ai.enabled()
        return w

    def teeth_voice(self, audio_b64, mime="audio/webm"):
        """13.2: the tooth chart by voice → {'text', 'teeth'}; the doctor checks it in the form."""
        import dictation
        import speech
        audio, suffix = self._audio(audio_b64, mime)
        rec = speech.transcribe(audio, suffix, dictation.FORMULA_PROMPT)
        return {**dictation.formula(rec["text"]), "seconds": rec["seconds"]}

    def teeth_parse(self, text):
        import dictation
        return dictation.formula(text)

    def voice_note(self, audio_b64, mime="audio/webm"):
        """13.4: a spoken note to the patient → text, and a task if it says «перезвонить через неделю»."""
        import assistant
        import speech
        audio, suffix = self._audio(audio_b64, mime)
        rec = speech.transcribe(audio, suffix, "Перезвонить через неделю. Пригласить на гигиену. Пациент просит утреннее время.")
        return assistant.voice_note(rec["text"])

    def note_parse(self, text):
        import assistant
        return assistant.voice_note(text)

    def consent_get(self, pid):
        return self._consents.get(pid)

    def consent_give(self, pid, method="verbal", note=""):
        return self._consents.give(pid, "recording", method, note, self._who())

    def consent_revoke(self, pid):
        return self._consents.revoke(pid, "recording", self._who())

    def offline_snapshot(self, days_back=1, days_forward=14):
        """Read-only copy for a client laptop: the schedule and the cards of patients in it, cut to what
        this employee may see. The laptop keeps it encrypted for the hours the server is unreachable."""
        from auth import Auth, PERM_KEYS
        u = _acting_user()
        perms = set(Auth.effective_perms(u)) if u else set(PERM_KEYS)
        days_back, days_forward = max(0, min(int(days_back), 7)), max(1, min(int(days_forward), 31))
        today = date.today()
        out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "user": u["name"] if u else "",
               "brand": config.BRAND, "clinic": config.load_settings().get("clinic", {}),
               "from": (today - timedelta(days=days_back)).isoformat(), "to": (today + timedelta(days=days_forward)).isoformat(),
               "doctors": self._db.doctors(), "branches": self._db.branches(), "visits": [], "patients": {},
               "can": sorted(perms & {"schedule_view", "patients_view", "medcard_view"})}
        if "schedule_view" in perms:
            for i in range(-days_back, days_forward + 1):
                out["visits"].extend(self._db.day((today + timedelta(days=i)).isoformat()))
        if "patients_view" in perms:
            keep = ("id", "name", "phone", "birth", "data", "notes", "local")
            for pid in dict.fromkeys(v["patient_id"] for v in out["visits"] if v.get("patient_id")):
                p = self._db.patient(pid)
                if not p:
                    continue
                card = {k: p.get(k) for k in keep}
                card["visits"] = [{k: v.get(k) for k in ("start", "end", "status", "title", "doctor_name", "chair", "branch_name")}
                                  for v in p["visits"][:40]]
                if "medcard_view" in perms:
                    card["extras"] = p["extras"]
                    card["records"] = [{"date": r["date"], "doctor_name": r.get("doctor_name"), "data": r.get("data")}
                                       for r in self._local.records(pid)[:20]]
                    card["teeth"] = self._local.teeth_state(pid)
                out["patients"][pid] = card
        return out

    def save_clinic(self, clinic: dict):
        """Clinic requisites for documents (name, address, licence, director...)."""
        if not isinstance(clinic, dict):
            raise ValueError("Неверные реквизиты")
        config.save_settings({"clinic": {str(k): str(v)[:500] for k, v in clinic.items()}})
        return True

    def ui_settings(self):
        """Display settings every signed-in user needs (no credentials)."""
        s = config.load_settings()
        import fiscal
        fs = fiscal.settings()
        import addon
        return {**{k: s.get(k) for k in ("day_start", "day_end", "slot_min", "show_empty_doctors", "demo", "transfer_mode")},
                **addon.info(s), "fiscal_enabled": fs["enabled"], "fiscal_auto": fs["auto"], "fiscal_test": fs["driver"] == "emulator"}

    # ------------------------------------------------------------ backups --
    def backup_status(self):
        import backup
        return backup.status()

    def backup_now(self):
        import backup
        return backup.make("manual")

    def backup_list(self):
        import backup
        return backup.listing()

    def backup_settings_save(self, f):
        import backup
        return backup.save_settings(f or {})

    def security_status(self, force=False):
        import security
        return security.disk_status(bool(force))

    def backup_restore(self, where, name):
        import backup
        u = _acting_user()
        if u is not None and u.get("role") != "director":
            raise ValueError("Восстанавливать базу из копии может только директор")
        import replica
        hold = replica.HOLD
        # В2: no exchange with the other computers and the cloud until the restart; the restored rows become new
        # versions of this computer (under one lock: nothing from a peer lands between the restore and the stamps)
        replica.HOLD = "База восстановлена из копии: обмен с другими компьютерами и облаком — после перезапуска программы"
        try:
            with self._db._lock:
                nodes = replica.known_nodes(self._db)  # the copy may not know computers that joined later
                r = backup.restore(where, name, self._db.conn, self._db._lock, db_path=self._db.path)
                try:  # 3.0: the other computers take everything from this one again (its change numbers went back)
                    replica.install(self._db)
                    replica.new_epoch(self._db)
                    replica.restamp_all(self._db, config.node_id(), nodes)
                except Exception:  # noqa: BLE001
                    log.exception("new versions after restore")
        except Exception:
            replica.HOLD = hold
            raise
        return r

    def network_info(self):
        from server import local_addresses, network_categories
        s = config.load_settings()
        port = int(s.get("port") or 8765)
        ips = local_addresses()
        cats = network_categories()
        import p2p
        return {"mode": s.get("net_mode") or "node", "port": port, "addresses": ips,
                "urls": [f"http://{ip}:{port}/" for ip in ips],
                # Windows blocks incoming connections on a «Public» network: tablets and other PCs cannot connect
                "public": bool(ips) and cats.get(ips[0]) == "Public",
                "clinic": p2p.NODE.status() if p2p.NODE else None}

    # ------------------------------------------------- 3.0: clinic network --
    def p2p_status(self):
        import p2p
        return p2p.NODE.status() if p2p.NODE else {"configured": p2p.configured(), "peers": []}

    def p2p_accept(self, node, code=""):
        """`code` is the one the director saw and compared with the new computer's screen."""
        self._director("Подключать компьютеры к сети клиники")
        import p2p
        try:
            return p2p.accept_pair(node, code)
        except p2p.P2PError as e:
            raise ValueError(str(e)) from None

    def p2p_reject(self, node):
        self._director("Отклонять подключение компьютеров")
        import p2p
        return p2p.reject_pair(node)

    def p2p_sync(self):
        import p2p
        if p2p.NODE:
            p2p.NODE.wake(full=True)
        return True

    def p2p_join_other(self, clinic):
        """2.x laptops that worked apart: this one asks to join the clinic network of another one (director only)."""
        self._director("Объединять компьютеры клиники")
        import p2p
        if not p2p.NODE:
            raise ValueError("Сеть клиники не запущена")
        targets = [{"ip": o["ip"], "port": o["port"]} for o in p2p.NODE.others.values() if o.get("clinic") == clinic]
        if not targets:
            raise ValueError("Этот компьютер больше не виден в сети")
        try:
            return p2p.NODE.join(targets)
        except p2p.P2PError as e:
            raise ValueError(str(e)) from None

    # ------------------------------------------------- cloud, updates, import --
    @staticmethod
    def _director(what):
        u = _acting_user()
        if u is not None and u.get("role") != "director":
            raise ValueError(f"{what} может только директор")

    def _cloud_obj(self):
        if self._cloud is None:
            from cloud import Cloud
            self._cloud = Cloud(self._db)
        return self._cloud

    @staticmethod
    def _cloud_call(fn, *a):
        from cloud import CloudError
        try:
            return fn(*a)
        except CloudError as e:
            raise ValueError(str(e)) from None

    def cloud_status(self):
        return self._cloud_obj().status()

    def cloud_join(self, url, code, name=""):
        self._director("Подключать клинику к облаку")
        r = self._cloud_call(self._cloud_obj().join, url, code, name)
        if self._cloud_worker:
            self._cloud_worker.trigger()
        return r

    def cloud_sync(self):
        return self._cloud_call(self._cloud_obj().sync)

    def cloud_code(self):
        self._director("Смотреть код подключения")
        return {"code": self._cloud_call(self._cloud_obj().code_for_others)}

    def cloud_leave(self):
        self._director("Отключать компьютер от облака")
        return self._cloud_call(self._cloud_obj().leave)

    def cloud_revoke(self, device_id):
        self._director("Отключать компьютеры клиники")
        return self._cloud_call(self._cloud_obj().revoke_device, str(device_id or ""))

    # ------------------------------------------------ 3.13: the cloud of the stock and the phones --
    def _scloud(self):
        if self._stock_cloud is None:
            from stock_cloud import StockCloud
            self._stock_cloud = StockCloud(self._db, files=self._files, stock=self._stock)
            self._stock_cloud.boss = self._boss_data  # 3.30
        return self._stock_cloud

    @staticmethod
    def _scloud_call(fn, *a):
        from stock_cloud import StockCloudError
        try:
            return fn(*a)
        except StockCloudError as e:
            raise ValueError(str(e)) from None

    def stock_cloud_status(self):
        return self._scloud().status()

    def stock_cloud_join(self, code, name="", switch=False):
        self._director("Подключать склад к облаку")
        r = self._scloud_call(self._scloud().join, code, name, bool(switch))
        if self._stock_cloud_worker:
            self._stock_cloud_worker.trigger()
        return r

    def stock_cloud_connect(self, again=False):
        """3.18.2: «Телефон» connects this computer by itself — to the cloud of its clinic, or a new one: in the demo a demo
        clinic of this computer; a real clinic is made only by the director. `again` — the director connects a computer
        disconnected earlier."""
        sc = self._scloud()
        u = _acting_user()
        director = u is None or u.get("role") == "director"
        if sc.store.load().get("off") and not sc.configured():
            if not again:
                return {"ok": False, "off": True}
            self._director("Подключать склад к облаку")
        r = self._scloud_call(sc.connect, director or sc.demo_mode())
        if r.get("ok") and self._stock_cloud_worker:
            self._stock_cloud_worker.trigger()
        return r

    def stock_cloud_invite(self):
        self._director("Подключать другие компьютеры к облаку склада")
        return self._scloud_call(self._scloud().invite)

    def stock_cloud_leave(self):
        self._director("Отключать склад от облака")
        return self._scloud_call(self._scloud().leave)

    def stock_cloud_sync(self):
        return self._scloud_call(self._scloud().sync, True)

    def stock_cloud_phone(self):
        return self._scloud_call(self._scloud().phone)

    def stock_cloud_pair(self):
        """3.18.3 «Подключить мой телефон»: a one-time QR of the employee signed in here. A computer not connected yet connects
        first, as «Телефон» does (a new clinic of the cloud only for the director)."""
        u = _acting_user()
        if not u or not u.get("login"):
            raise ValueError("Войдите в программу под своим именем — QR-код подключит телефон к вам")
        sc = self._scloud()
        if not (sc.configured() and sc._mode_ok()):
            if sc.store.load().get("off"):
                raise ValueError("Этот компьютер отключили от облака склада. Подключить снова может директор: Склад → Телефон.")
            r = self._scloud_call(sc.connect, u.get("role") == "director" or sc.demo_mode())
            if not r.get("ok"):
                raise ValueError("Облако склада для клиники ещё не создано. Попросите директора открыть Склад → Телефон.")
        r = self._scloud_call(sc.pair, u["login"])
        if self._stock_cloud_worker:
            self._stock_cloud_worker.trigger()
        return r

    # ------------------------------------------------- 3.19: the phones on the clinic's Wi-Fi --
    def phone_wifi_state(self):
        """Склад → Телефон, «Без интернета — через Wi-Fi клиники»: the addresses of this computer for the phones, the mode
        with the scanner (the clinic's certificate) and the QR of the page the phones install it from."""
        import clinic_ca
        import crm
        import phone_lan
        srv = getattr(self, "_clinic_server", None)
        info = phone_lan.lan_info()
        full = bool(srv is not None and srv.httpsd is not None)
        ca = clinic_ca.get()
        ca_url = (info["http"] + "ca") if info.get("http") else ""
        phones = 0
        try:
            phones = self._db.one("SELECT COUNT(*) AS n FROM phone_local_devices WHERE revoked=0")["n"]
        except Exception:  # noqa: BLE001 — no table yet
            pass
        fw = None
        if getattr(sys, "frozen", False) and os.name == "nt":
            import installer
            fw = installer.firewall_ok(sys.executable)
        sc = getattr(self, "_stock_cloud", None)
        return {"ip": info["ip"], "ips": info["ips"], "name": info["name"], "http": info["http"],
                "https": info["https"] if full else "", "full": full, "want_full": bool(config.load_settings().get("phone_https")),
                "ca": ca.state() if ca.exists() else {"ca": False}, "ca_url": ca_url if full else "",
                "ca_qr": crm.qr_data_uri(ca_url) if full and ca_url else "", "phones": phones, "firewall": fw,
                "cloud": bool(sc and sc.configured()), "director": self._is_director()}

    @staticmethod
    def _is_director():
        u = _acting_user()
        return u is None or u.get("role") == "director"

    def phone_wifi_full(self, on=True):
        """«Со сканером»: the clinic's certificate (made once), https on port+2; off — only the simple mode stays."""
        self._director("Включать склад со сканером по Wi-Fi")
        srv = getattr(self, "_clinic_server", None)
        if srv is None:
            raise ValueError("Сервер программы не запущен")
        config.save_settings({"phone_https": bool(on)})
        if on and not srv.start_https():
            config.save_settings({"phone_https": False})
            raise ValueError(f"Не удалось открыть защищённый адрес для телефонов (порт {srv.https_port} занят другой программой?)")
        if not on:
            srv.stop_https()
        if self._stock_cloud_worker:  # the cloud app learns the new address at once
            self._stock_cloud_worker.trigger()
        return self.phone_wifi_state()

    def cloud_conflicts(self, show_seen=False):
        import replica
        return replica.conflicts(self._db, bool(show_seen))

    def cloud_conflict_seen(self, cid=None):
        import replica
        return replica.conflict_seen(self._db, cid)

    def cloud_conflict_restore(self, cid):
        import replica
        return replica.conflict_restore(self._db, cid)

    def update_status(self):
        import updates
        st = dict(updates.UPDATER.state)
        st["configured"] = bool(updates.source())
        st["installed"] = bool(getattr(sys, "frozen", False))
        return st

    def update_check(self):
        import updates
        updates.UPDATER.check()
        return self.update_status()

    def update_download(self):  # 3.1: any employee (signed and checked file, a backup on exit)
        import updates
        updates.UPDATER.start_download()
        return self.update_status()

    def update_install(self):
        """М20: the right «Настройки» (auth.METHOD_PERMS) and only in this computer's own window: an employee signed in
        from another device must not restart the program on this computer in the middle of an appointment."""
        if "settings" not in self._my_perms()[0]:
            raise ValueError("Обновить программу может директор или сотрудник с правом «Настройки»")
        _local_only("Установить обновление")
        import updates
        updates.UPDATER.install()
        return True

    def update_auto(self, action):
        """3.21, the program's window on this computer: «Не сейчас» / «Обновить сейчас» of the warning before an update
        installs by itself (anyone at the computer — it was going to happen in a minute anyway), and whether an edited
        dialog is open («dirty» / «clean»: the update waits for it)."""
        _local_only("Обновление программы")
        import updates
        if action in ("dirty", "clean"):
            updates.UPDATER.window(action == "dirty")
            return True
        return updates.UPDATER.auto_action(action)

    def update_auto_save(self, f):
        """3.21: «Устанавливать обновления сами» and after how many quiet minutes — for every computer of the clinic."""
        import updates
        updates.save_auto_conf(self._db, f)
        updates.UPDATER.conf(fresh=True)
        return self.update_status()

    def import_preview(self, name, data_b64, mapping=None):
        import files
        from importer import Importer
        return Importer(self._db, self._local).preview(name, files.b64_bytes(data_b64), mapping)

    def import_run(self, name, data_b64, mapping):
        import files
        from importer import Importer
        return Importer(self._db, self._local).run(name, files.b64_bytes(data_b64), mapping or {})

    def import_dp_all(self):
        s = config.load_settings()
        if s.get("demo"):
            raise ValueError("Сначала выключите демо-режим и впишите логин и пароль API Dentist Plus")
        if not (s.get("login") and s.get("pass_enc")):
            raise ValueError("Сначала впишите логин и пароль API Dentist Plus (Настройки → «Подключение к Dentist Plus»)")
        config.save_settings({"sync_all_patients": True})
        self._worker.trigger()
        return {"ok": True}

    # ---------------------------------------------------------- schedule --
    def day(self, day: str, branch_id: str | None = None):
        import conflicts
        return {"visits": conflicts.mark_day(self._db.day(day, branch_id or None)),
                "doctors": self._db.doctors(), "branches": self._db.branches(), "shifts": self._shifts.day(day)}

    def month_counts(self, first_day: str):
        d = date.fromisoformat(first_day)
        return self._db.day_counts((d - timedelta(days=7)).isoformat(), (d + timedelta(days=45)).isoformat())

    def visit(self, vid):
        v = self._db.visit(vid)
        if v:
            v["conflict_text"] = self._visit_conflicts(v)
            try:
                v["allergies"] = self._allergies(v.get("patient_id"))
            except Exception:  # noqa: BLE001
                v["allergies"] = []
        return v

    def _visit_conflicts(self, v):
        """«у врача в это время уже …» for a booking that overlaps another patient of the same doctor."""
        import conflicts
        if not v.get("start"):
            return ""
        found = conflicts.find(v, self._db.day(v["start"][:10]), ignore=(v.get("id"), v.get("origin_id")))
        return conflicts.describe(found) if found else ""

    def force_push(self, rid):
        """«Send anyway»: the user checked the double booking and wants this appointment sent."""
        with self._db.tx() as c:
            c.execute("UPDATE local_visits SET push_force=1, push_status=NULL, push_error=NULL WHERE id=? AND transferred=0", (rid,))
        self._worker.trigger()
        return True

    # ---------------------------------------------------------- patients --
    def search(self, q: str):
        return self._db.search_patients(q)

    def patient(self, pid):
        p = self._db.patient(pid)
        if p:
            p["records"] = self._local.records(pid)
            p["documents"] = self._local.documents(pid)
            p["invoices"] = self._local.invoices(pid)
            p["balance_local"] = self._local.balance(pid)
            p["teeth_local"] = self._local.teeth_state(pid)
            p["surf_local"] = self._local.surf_state(pid)
            p["marketing"] = self._mk.patient_info(pid)
            p["files_count"] = self._files.count(pid)
            p["questionnaire"] = self._forms.latest(pid)
            p["lab_count"] = len(self._lab.orders("all", patient_id=pid))
            p["bonus"] = self._loyal.bonus_balance(pid)
            fam = self._loyal.family_of(pid)
            p["family"] = {"id": fam["id"], "name": fam["name"], "discount": fam["discount"], "members": len(fam["members"])} if fam else None
            signed = self._forms.signed_ids([d["id"] for d in p["documents"]])
            for d in p["documents"]:
                d["signed"] = d["id"] in signed
            p["perio_count"] = len(self._perio.list(pid))
            p["crm_open"] = self._db.one("SELECT COUNT(*) AS n FROM crm_tasks WHERE patient_id=? AND status='open'", (pid,))["n"]
            p["deposit"] = self._fin.deposit(pid)  # 2.12: advance, memberships, insurance documents
            p["free_payments"] = self._db.q("SELECT * FROM payments WHERE patient_id=? AND COALESCE(invoice_id,'')='' ORDER BY created_at DESC",
                                            (pid,))
            p["memberships"] = self._fin.memberships(pid, True)
            p["ins_docs"] = [d for d in self._fin.ins_docs(pid) if not d["expired"]]
            p["consent_recording"] = self._consents.get(pid)  # 2.13: consent to record the visit
        return p

    def add_note(self, pid, text):
        if text and text.strip():
            self._db.add_note(pid, text.strip())
        return self._db.patient(pid)["notes"]

    def delete_note(self, pid, nid):
        self._db.delete_note(nid)
        return self._db.patient(pid)["notes"]

    # ---------------------------------------------------------- settings --
    def settings_overview(self):
        """3.24: «Настройки → Обзор» — what is set up and what is not, one line each, and the block a card leads to. A director spent
        long looking for settings; `state`: ok (works), warn (needs attention), off (not used), info (something to do)."""
        import daily
        out = []

        def add(key, panel, title, state, text):
            out.append({"key": key, "panel": panel, "title": title, "state": state, "text": text})

        def safe(fn):
            try:
                fn()
            except Exception:  # noqa: BLE001 — one card never breaks the others
                log.exception("settings overview")

        def dp():
            s = config.load_settings()
            w = self._worker.status() or {}
            m = {}
            try:
                import dp_main
                m = dp_main.status(self._db)
            except Exception:  # noqa: BLE001
                pass
            when = f" · данные на {_dt(w.get('last_ok'))}" if w.get("last_ok") else ""
            if s.get("demo"):
                add("dp", "dpConnPanel", "Dentist Plus", "warn", "Демо-режим: показаны тестовые данные, отчёты не отправляются")
            elif m.get("role") == "follower":
                add("dp", "dpConnPanel", "Dentist Plus", "warn" if m.get("online") is False else "ok",
                    f"Данные приходят через «{m.get('name') or 'основной компьютер'}»"
                    + (" — сейчас он не в сети" if m.get("online") is False else when))
            elif not (s.get("login") and s.get("pass_enc")):
                add("dp", "dpConnPanel", "Dentist Plus", "warn", "Не подключено: укажите логин и пароль API")
            elif w.get("last_error"):
                add("dp", "dpConnPanel", "Dentist Plus", "warn", str(w["last_error"])[:160])
            else:
                add("dp", "dpConnPanel", "Dentist Plus", "ok", "Подключено" + when)

        def reports():
            d = daily.delivery()
            add("reports", "dayRepPanel", "Отчёты владельцу", "warn" if d["warn"] else "off" if d["state"] == "demo" else "ok",
                "Демо-режим: отчёты не отправляются" if d["state"] == "demo" else d["text"])

        def backups():
            import backup
            st = backup.status()
            warn = backup.warning()
            if warn:
                add("backup", "backupPanel", "Резервные копии", "warn", warn)
                return
            last = st.get("last") or {}
            ex = st.get("extra")
            add("backup", "backupPanel", "Резервные копии", "ok",
                (f"Последняя копия {_dt(last.get('created') or '')}" if last else "Копии делаются сами")
                + (" · вторая папка (флешка) есть" if ex else " · второй папки (флешки) нет"))

        def disk():
            import security
            d = security.disk_status(False)
            st = d.get("state")
            if st in ("on", "encrypting"):
                add("security", "securityPanel", "Шифрование диска", "ok", f"Диск {d.get('drive', '')} зашифрован" if st == "on" else "Диск шифруется")
            elif st == "unknown":
                add("security", "securityPanel", "Шифрование диска", "off", "Не удалось проверить")
            else:
                add("security", "securityPanel", "Шифрование диска", "warn", f"Диск {d.get('drive', '')} не зашифрован")

        def kkt():
            import fiscal
            f = fiscal.settings()
            if not f.get("enabled"):
                add("fiscal", "fiscalPanel", "Касса (ККТ)", "off", "Чеки не печатаются")
            elif f.get("driver") == "emulator":
                add("fiscal", "fiscalPanel", "Касса (ККТ)", "off", "Тестовый режим, без кассы")
            else:
                add("fiscal", "fiscalPanel", "Касса (ККТ)", "ok", fiscal.DRIVERS.get(f.get("driver"), "Подключена").split(" (")[0])

        def tablet():
            n = len(self._tablets.list() or [])
            add("tablet", "tabletPanel", "Планшет для пациентов", "ok" if n else "off",
                f"Подключено планшетов: {n}" if n else "Не подключён")

        def xray():
            d = self._files.inbox_dir()
            add("files", "filesPanel", "Снимки визиографа", "ok" if d else "off", "Папка снимков указана" if d else "Папка не указана")

        def voice():
            import speech
            st = speech.status()
            if not st.get("engine"):
                add("voice", "aiPanel", "Голос и ИИ", "off", "Диктовки нет в этой сборке")
            else:
                add("voice", "aiPanel", "Голос и ИИ", "ok" if st.get("ready") else "off",
                    "Диктовка готова" if st.get("ready") else "Модель для диктовки не скачана")

        def net():
            import p2p
            if not p2p.NODE:
                add("net", "netPanel", "Сеть клиники", "off", "Сеть клиники не запущена")
                return
            ps = p2p.NODE.status()["peers"]
            on = sum(1 for p in ps if p["online"])
            add("net", "netPanel", "Сеть клиники", "ok" if ps else "off",
                f"Компьютеров клиники на связи: {on} из {len(ps)}" if ps else "Этот компьютер работает один")

        def cloud_card():
            import cloud
            if not cloud.configured():
                add("cloud", "cloudPanel", "Облако", "off", "Не подключено")
                return
            c = self._cloud_obj().status()
            add("cloud", "cloudPanel", "Облако", "warn" if c.get("error") else "ok",
                str(c["error"])[:160] if c.get("error") else ("Подключено" + (f" · обмен {_dt(c['last_ok'])}" if c.get("last_ok") else "")))

        def upd():
            import updates
            us = updates.UPDATER.state
            if us.get("available"):
                add("update", "updatePanel", "Обновления", "info", f"Доступна версия {us.get('latest')}")
            else:
                add("update", "updatePanel", "Обновления", "ok", f"Версия {config.VERSION}")

        for fn in (dp, reports, backups, disk, kkt, net, cloud_card, upd, tablet, xray, voice):
            safe(fn)
        return {"items": out}

    def get_settings(self):
        s = config.load_settings()
        s["has_password"] = bool(s.pop("pass_enc", ""))
        for k in ("cloud_token", "cloud_key", "cloud_invite"):  # stay on this computer, never shown
            s.pop(k, None)
        s["data_dir"] = str(config.data_dir())
        s["autostart"] = self._autostart_get()
        s["history"] = self._db.sync_history()
        import addon
        s.update(addon.info(s))  # 3.2: the page keeps S.settings = get_settings() — the mode must stay in it
        return s

    def save_settings(self, new: dict):
        allowed = {"base_url", "login", "demo", "interval_min", "days_back", "days_forward", "chunk_days",
                   "per_page", "visit_from_param", "visit_to_param", "sync_all_patients", "patient_extras",
                   "day_start", "day_end", "clinic", "show_empty_doctors", "slot_min", "transfer_mode", "write_map"}
        upd = {k: v for k, v in new.items() if k in allowed}
        import addon
        mode = addon.clean(new)  # 3.2: «Надстройка над Dentist Plus» — the director's decision
        cur = config.load_settings()
        if any(cur.get(k, config.DEFAULT_SETTINGS[k]) != v for k, v in mode.items()):
            self._director("Переключать режим «Надстройка над Dentist Plus»")
            upd.update(mode)
        if "write_map" in upd and isinstance(upd["write_map"], str):
            upd["write_map"] = json.loads(upd["write_map"] or "{}")
        if "patient_extras" in upd and isinstance(upd["patient_extras"], str):
            upd["patient_extras"] = json.loads(upd["patient_extras"] or "[]")
        num_names = {"interval_min": "Обновлять каждые, мин", "days_back": "Дней назад", "days_forward": "Дней вперёд",
                     "chunk_days": "Размер окна запроса, дней", "per_page": "Записей на страницу",
                     "day_start": "Рабочий день, начало", "day_end": "Рабочий день, конец", "slot_min": "Шаг сетки, мин"}
        for k, name in num_names.items():
            if k in upd:  # an empty or non-numeric field used to crash int('')
                v = upd[k]
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    upd[k] = int(v)
                    continue
                v = str(v if v is not None else "").strip()
                if not v:
                    raise ValueError(f"Заполните поле «{name}»")
                try:
                    upd[k] = int(v)
                except ValueError:
                    raise ValueError(f"Поле «{name}»: укажите целое число") from None
        if new.get("password"):
            upd["pass_enc"] = config.protect(new["password"])
        if "base_url" in upd:
            upd["base_url"] = str(upd["base_url"] or "").strip()
            if upd["base_url"].rstrip("/") != str(cur.get("base_url") or "").rstrip("/"):
                from ai import endpoint_error
                bad = endpoint_error(upd["base_url"], "логин и пароль передаются открыто")
                if bad:
                    raise ValueError(bad)
                if cur.get("pass_enc") and not new.get("password"):  # the saved password never goes to another address
                    raise ValueError("Адрес API изменился — введите пароль API ещё раз")
        old = config.load_settings()
        if old.get("demo") != upd.get("demo", old.get("demo")):
            import cloud
            import p2p
            if p2p.configured() and p2p.NODE and p2p.NODE.status()["peers"]:
                raise ValueError("Компьютер в сети клиники: демо-режим удалил бы данные на всех компьютерах клиники.")
            if cloud.configured():
                raise ValueError("Компьютер подключён к облаку клиники: демо-режим удалил бы данные на всех компьютерах. "
                                 "Сначала отключите облако (Настройки → «Облако и подписка»).")
            if not old.get("demo") and self._db.pending_count():
                raise ValueError("Есть данные, не перенесённые в Dentist Plus. Сначала перенесите их (раздел «Перенос»).")
            import demo_sandbox
            if not old.get("demo"):  # 3.19.3: the clinic's stock, equipment, CRM… as they are now come back after the demo
                try:
                    demo_sandbox.begin(self._db)
                except Exception:  # noqa: BLE001 — without the copy the demo's own rows still go when it ends
                    import logging
                    logging.getLogger("demo").warning("demo: the clinic's tables are not kept", exc_info=True)
            self._db.wipe()  # never mix demo and real data
            if old.get("demo"):
                demo_sandbox.end(self._db)  # 3.19.3: nothing made in the demo stays — the stock and equipment included
            import catalog
            catalog.seed(self._db, demo=bool(upd.get("demo")))
        config.save_settings(upd)
        if upd.get("demo") and not old.get("demo") and not self._db.has_real_data():
            self._demo_stock()  # 3.21.4: the stock and equipment of the demo are there at once (were after a restart only)
        if "autostart" in new:
            self._autostart_set(bool(new["autostart"]))
        self._worker.trigger()
        return self.get_settings()

    def test_connection(self, login: str = "", password: str = "", base_url: str = ""):
        from api_client import ApiError, DentistPlusClient
        s = config.load_settings()
        base_url = str(base_url or "").strip()
        if base_url and base_url.rstrip("/") != str(s.get("base_url") or "").rstrip("/"):
            from ai import endpoint_error
            bad = endpoint_error(base_url, "логин и пароль передаются открыто")
            if bad:
                return {"ok": False, "message": bad}
            if not login or not password:  # the saved login and password never go to another address
                return {"ok": False, "message": "Для другого адреса API введите логин и пароль заново"}
        c = DentistPlusClient(base_url or s["base_url"], login or s["login"], password or config.unprotect(s.get("pass_enc", "")))
        if not c.login or not c.password:
            return {"ok": False, "message": "Укажите логин и пароль API"}
        import dp_main
        why = dp_main.blocked_reason(self._db)
        if why:  # 3.7.2: a new token here would log out the computer that talks to Dentist Plus
            return {"ok": False, "message": why}
        try:
            c.auth()
            return {"ok": True, "message": "Подключение успешно, токен получен"}
        except ApiError as e:
            return {"ok": False, "message": str(e)}

    def diagnostics(self):
        from sync import diagnostics
        try:
            return json.dumps(diagnostics(config.load_settings(), self._db), ensure_ascii=False, indent=2)
        except Exception as e:  # noqa: BLE001
            return f"Ошибка: {e}"

    def open_data_dir(self):
        _local_only("Открыть папку с данными")  # М20: it opens on this computer's screen, not the caller's
        os.startfile(str(config.data_dir()))  # noqa: S606

    # ------------------------------------------------ report for developer --
    @staticmethod
    def _desktop_dir():
        try:
            import ctypes  # noqa: PLC0415
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:  # CSIDL_DESKTOPDIRECTORY
                return buf.value
        except Exception:  # noqa: BLE001
            pass
        return None

    def dev_report(self):
        """Anonymized report (no patient data, passwords or keys) saved to the Desktop and to
        <data>/reports. Returns the path and the text, so it can also be copied into a messenger."""
        import devreport  # noqa: PLC0415
        try:
            rep = devreport.build(self._db, self._worker.status())
        except Exception as e:  # noqa: BLE001
            log.exception("dev report failed")
            return {"ok": False, "message": f"Не удалось собрать отчёт: {e.__class__.__name__}"}
        text = json.dumps(rep, ensure_ascii=False, indent=2)
        name = devreport.filename()
        rdir = config.data_dir() / "reports"
        rdir.mkdir(parents=True, exist_ok=True)
        (rdir / name).write_text(text, encoding="utf-8")
        path = rdir / name
        desk = self._desktop_dir()
        if desk:
            try:
                p = os.path.join(desk, name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
                path = p
            except OSError:
                pass
        self._last_report = str(path)
        return {"ok": True, "path": str(path), "name": name, "text": text, "on_desktop": bool(desk) and str(path).startswith(desk)}

    def show_dev_report(self):
        _local_only("Показать отчёт в папке")  # М20
        p = getattr(self, "_last_report", None)
        if not p or not os.path.exists(p):
            return False
        import subprocess  # noqa: PLC0415
        subprocess.Popen(["explorer", "/select,", p])  # noqa: S603, S607
        return True

    # ------------------------------------------------- 3.19.1: «Руководство» --
    def guide(self):
        """The user guide for the section «Руководство»: chapters and text, with the name of this build (guide.py)."""
        import guide  # noqa: PLC0415
        return guide.page()

    # --------------------------------------------------------- autostart --
    @staticmethod
    def _exe_cmd():
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}" --minimized'
        return f'"{sys.executable}" "{os.path.abspath(__file__)}" --minimized'

    def _autostart_get(self):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, config.APP_NAME)
                return True
        except OSError:
            return False

    def _autostart_set(self, on: bool):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, config.APP_NAME, 0, winreg.REG_SZ, self._exe_cmd())
            else:
                try:
                    winreg.DeleteValue(k, config.APP_NAME)
                except OSError:
                    pass


def start_platform(api, db, holder=None):
    """Cloud sync and the update check, after every table exists (Api and Auth create theirs)."""
    from cloud import CloudWorker
    import updates
    w = CloudWorker(db)
    api._cloud, api._cloud_worker = w.cloud, w
    w.start()
    from stock_cloud import StockCloudWorker  # 3.13: the cloud of the stock for the phones of the staff
    sw = StockCloudWorker(db, files=api._files, stock=api._stock)  # 3.16: photos of equipment from the phones
    api._stock_cloud, api._stock_cloud_worker = sw.cloud, sw
    sw.cloud.boss = api._boss_data  # 3.30: the figures of the month for the управляющий's and the director's phones
    sw.start()
    updates.UPDATER.db = db  # 3.21: the clinic's «Устанавливать обновления сами»
    updates.UpdateWorker().start()
    if holder is not None:
        holder.cloud = w
    return w


def single_instance():
    """Return False if the app is already running (named mutex)."""
    if os.name != "nt":
        return True
    import ctypes
    ctypes.windll.kernel32.CreateMutexW(None, False, f"Global\\{config.APP_NAME}OfflineMutex")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def self_install():
    """Running a downloaded single-file exe (an older kind of build) installs it for this user and starts the
    installed copy. Since 2.6.1 releases are an installer (setup_main.py) that puts the program folder in place,
    and the installed folder build never installs itself. Returns True if this process should exit."""
    import installer
    if not getattr(sys, "frozen", False) or os.name != "nt" or "--no-install" in sys.argv or installer.is_onedir():
        return False
    import shutil
    exe = os.path.abspath(sys.executable)
    target_dir = installer.install_dir()
    target = installer.target_exe()
    if os.path.normcase(exe) == os.path.normcase(target):
        return False
    if not installer.close_running(target, seconds=10):
        installer.message(f"{config.BRAND['name']} уже открыта.\n\nЗакройте программу (значок в панели задач, правый щелчок → Закрыть окно) "
                          "и запустите этот файл ещё раз — программа обновится.")
        return True
    try:
        os.makedirs(target_dir, exist_ok=True)
        shutil.copy2(exe, target + ".new")
        os.replace(target + ".new", target)
    except OSError as e:
        log.warning("self-install failed, running in place: %s", e)
        return False
    try:
        installer.make_shortcuts(target)
    except Exception as e:  # noqa: BLE001
        log.warning("shortcuts failed: %s", e)
    log.info("installed to %s", target)
    installer.launch(target, [a for a in sys.argv[1:] if a != "--no-install"])
    return True


class Host:
    """Runs the clinic server on this computer when it is the server (database + sync + network)."""

    def __init__(self):
        self.server = None
        self.worker = None
        self.backups = None

    def port(self):
        return int(config.load_settings().get("port") or 8765)

    def start_server(self):
        if self.server:
            return
        from server import ClinicServer
        from sync import SyncWorker
        db = DB()
        self.worker = SyncWorker(db)
        api = Api(db, self.worker)
        self.db, self.api = db, api
        server = ClinicServer(api, db, port=self.port())
        import p2p  # 3.0: the clinic's computers find each other and sync directly
        self.node = p2p.Node(db, self.port())
        # В1: every table exists before the first background thread writes (schema scripts commit open transactions)
        self.worker.start()
        self.server = server.start()
        start_platform(api, db, self)
        self.node.start()
        from backup import BackupWorker
        self.backups = BackupWorker(db.path)
        self.backups.start()

    def stop(self):
        if self.worker:
            self.worker.stop_flag = True
        if getattr(self, "cloud", None):
            self.cloud.stop_flag = True
        if getattr(self, "node", None):
            self.node.stop_flag = True
        if self.server:
            self.server.stop()
        if self.backups:
            self.backups.stop()  # one more copy on exit


class Setup:
    """Bridge for the first-start screen (ui/setup.html). 3.0: find the clinic's computers in the network and ask
    to join (the director accepts), or — nobody found — make this the first computer of a new clinic."""

    def __init__(self, host: Host):
        self._host = host
        self._window = None
        self._error = ""
        self._print = None  # printguard.PrintGuard of the main window

    def info(self):
        s = config.load_settings()
        return {"mode": s.get("net_mode") or "", "server_url": s.get("server_url") or "", "error": self._error,
                "brand": config.BRAND, "version": config.VERSION, "port": self._host.port()}

    def discover(self):
        from server import discover
        return discover(port=self._host.port())

    # ---- 3.0: the clinic network ----
    def _app_url(self):
        return f"http://127.0.0.1:{self._host.port()}/"

    def p2p_scan(self):
        import p2p
        try:
            self._host.start_server()
        except OSError as e:
            return {"clinics": [], "error": f"Не удалось открыть порт {self._host.port()}: {e}. Возможно, программа уже запущена."}
        return {"clinics": p2p.scan(), "configured": p2p.configured(), "computer": __import__("socket").gethostname()}

    def create_clinic(self):
        import p2p
        try:
            self._host.start_server()
        except OSError as e:
            return {"ok": False, "message": f"Не удалось открыть порт {self._host.port()}: {e}"}
        p2p.create_clinic(db=self._host.db, fresh=not self._host.api._db.one("SELECT 1 AS x FROM users LIMIT 1"))
        config.save_settings({"net_mode": "node"})
        self._go(self._app_url())
        return {"ok": True}

    def join_clinic(self, clinic):
        import p2p
        try:
            self._host.start_server()
        except OSError as e:
            return {"ok": False, "message": f"Не удалось открыть порт {self._host.port()}: {e}. Возможно, программа уже запущена."}
        targets = [{"ip": c["ip"], "port": c["port"]} for x in p2p.scan() if x["clinic"] == clinic for c in x["computers"]]
        if not targets:
            return {"ok": False, "message": "Компьютеры этой клиники больше не видны в сети. Нажмите «Искать снова»."}
        try:
            return {"ok": True, **p2p.NODE.join(targets)}
        except p2p.P2PError as e:
            return {"ok": False, "message": str(e)}

    def join_state(self):
        import p2p
        j = p2p.NODE.joiner if p2p.NODE else None
        if not j:
            return {"state": "idle"}
        has_users = bool(self._host.db.one("SELECT 1 AS x FROM users WHERE status='active' LIMIT 1"))
        if j.state == "done":
            config.save_settings({"net_mode": "node"})
        return {"state": j.state, "message": j.message, "code": j.code, "clinic_name": j.clinic, "has_users": has_users}

    def open_app(self):
        self._go(self._app_url())
        return True

    def check(self, url):
        from server import ping
        url = _norm_url(url, self._host.port())
        info = ping(url)
        return {"ok": bool(info), "url": url, "info": info}

    def use_server(self):
        try:
            self._host.start_server()
        except OSError as e:
            self._error = f"Не удалось открыть порт {self._host.port()}: {e}. Возможно, программа уже запущена."
            return {"ok": False, "message": self._error}
        config.save_settings({"net_mode": "server"})
        url = f"http://127.0.0.1:{self._host.port()}/"
        self._go(url)
        return {"ok": True, "url": url}

    def use_client(self, url):
        r = self.check(url)
        if not r["ok"]:
            return {"ok": False, "message": "По этому адресу сервер клиники не отвечает"}
        config.save_settings({"net_mode": "client", "server_url": r["url"], "server_id": r["info"]["server_id"]})
        self._go(r["url"])
        return {"ok": True, "url": r["url"]}

    def open_setup(self):
        if self._window:
            self._window.load_url(_ui_page("setup.html"))
        return True

    def reconnect(self):
        """Client lost the server: try the saved address, then look for the same server in the network."""
        url = _client_url(self._host.port())
        if url:
            self._go(url)
            return {"ok": True, "url": url}
        return {"ok": False}

    # ---- read-only copy on this computer for when the server is unreachable ----
    def is_client(self):
        return config.load_settings().get("net_mode") == "client"

    def offline_remember(self, login, password):
        import offline_store
        return offline_store.remember_login(login, password) if self.is_client() else False

    def offline_save(self, login, snapshot_json):
        import offline_store
        if not self.is_client():
            return {"ok": False}
        return offline_store.save(login, snapshot_json)

    def offline_available(self):
        import offline_store
        return offline_store.available()

    def offline_open(self, login, password):
        import offline_store
        try:
            return {"ok": True, "snapshot": offline_store.open_copy(login, password)}
        except ValueError as e:
            return {"ok": False, "message": str(e)}

    def offline_forget(self, login):
        import offline_store
        return offline_store.forget(login)

    def print_state(self, on, seq=0):
        """3.15.1: the page's print preview opened (on) or closed — while it is open, the window's × closes only it."""
        return self._print.state(on, seq) if self._print else False

    def set_theme(self, pref):
        """Remember the theme chosen in the app for the pages opened from files and the window background."""
        if pref in THEMES:
            config.save_settings({"ui_theme": pref})
        return True

    def open_offline(self):
        if self._window:
            page = _ui_page("offline.html")
            threading.Timer(0.05, lambda: self._window.load_url(page)).start()
        return True

    def choose_folder(self):
        """Folder picker for the second backup folder (a flash drive or another disk)."""
        import webview
        if not self._window:
            return ""
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG", 20)
        res = self._window.create_file_dialog(kind)
        return str(res[0]) if res else ""

    def save_file(self, name, data_url):
        """«Сохранить как…» for an export (Excel). Returns the chosen path or '' when cancelled."""
        import base64
        import webview
        name = str(name or "export.xlsx")
        ext = os.path.splitext(name)[1].lower()
        if ext not in (".xlsx", ".csv", ".xml", ".pdf") or not self._window:
            return ""
        kind = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or getattr(webview, "SAVE_DIALOG", 30)
        types = {".xlsx": ("Книга Excel (*.xlsx)",), ".csv": ("CSV (*.csv)",), ".xml": ("XML (*.xml)",), ".pdf": ("PDF (*.pdf)",)}[ext]
        res = self._window.create_file_dialog(kind, save_filename=os.path.basename(name), file_types=types)
        path = res[0] if isinstance(res, (list, tuple)) and res else res
        if not path:
            return ""
        path = str(path)
        if not path.lower().endswith(ext):
            path += ext
        payload = str(data_url).split(",", 1)[1] if "," in str(data_url) else str(data_url)
        with open(path, "wb") as f:
            f.write(base64.b64decode(payload))
        return path

    def guide_pdf(self, action="open"):
        """3.19.1: the PDF of the guide, for any PDF program. «open» — into «Загрузки» and opened in the PDF program of
        Windows; «save» — «Сохранить как…» (in «Загрузки» first); «open_last» — open the file just saved; «folder» —
        the last saved file shown in Explorer."""
        import subprocess  # noqa: PLC0415
        from pathlib import Path  # noqa: PLC0415
        import guide  # noqa: PLC0415
        try:
            if action == "folder":
                p = getattr(self, "_guide_pdf", None)
                if not p or not os.path.exists(p):
                    return {"ok": False, "message": "Файл не найден — сохраните PDF ещё раз"}
                subprocess.Popen(["explorer", "/select,", p])  # noqa: S603, S607
                return {"ok": True, "path": p}
            if action == "save":
                if not self._window:
                    return {"ok": False, "message": "Сохранить можно в окне программы"}
                import webview  # noqa: PLC0415
                kind = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or getattr(webview, "SAVE_DIALOG", 30)
                res = self._window.create_file_dialog(kind, directory=str(guide.downloads_dir()),
                                                      save_filename=guide.pdf_name(), file_types=("PDF (*.pdf)",))
                path = res[0] if isinstance(res, (list, tuple)) and res else res
                if not path:
                    return {"ok": False, "cancelled": True}
                path = str(path) if str(path).lower().endswith(".pdf") else f"{path}.pdf"
                p = guide.save_pdf(os.path.dirname(path), os.path.basename(path))
            elif action == "open_last" and os.path.exists(getattr(self, "_guide_pdf", None) or ""):
                p = Path(self._guide_pdf)  # «Открыть» after «Скачать PDF»: the file where it was saved
            else:
                p = guide.save_pdf()
            self._guide_pdf = str(p)
            opened = False
            if action in ("open", "open_last"):
                try:
                    os.startfile(str(p))  # noqa: S606 — the PDF program the clinic chose in Windows (Edge by default)
                    opened = True
                except OSError:
                    pass
            return {"ok": True, "path": str(p), "name": p.name, "folder": str(p.parent), "opened": opened}
        except Exception as e:  # noqa: BLE001
            log.warning("guide pdf: %s", e)
            return {"ok": False, "message": str(e) or e.__class__.__name__}

    def open_url(self, url):
        """Open a WhatsApp / Telegram chat or a phone link in the system (only these kinds of links)."""
        import webbrowser
        url = str(url or "")
        if not url.startswith(("https://wa.me/", "https://t.me/", "tel:")):
            return False
        webbrowser.open(url)
        return True

    def restart_app(self):
        """Start a fresh copy of the program (it waits for this one to close) and close this one."""
        import subprocess
        args, skip = [], False
        for a in sys.argv[1:]:
            if skip:
                skip = False
            elif a == "--wait-pid":
                skip = True
            elif a != "--minimized":
                args.append(a)
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen([*cmd, *args, "--wait-pid", str(os.getpid())], close_fds=True,
                         creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        if self._window:
            threading.Timer(0.3, self._window.destroy).start()
        return True

    def server_alive(self):
        from server import ping
        url = config.load_settings().get("server_url")
        return bool(url and ping(url, timeout=1.5))

    def allow_firewall(self):
        """Ask Windows (UAC prompt) to let other clinic computers reach this one (3.0: the installer does it too)."""
        import installer
        port = self._host.port()
        return {"ok": installer.add_firewall_rule(sys.executable, f"{port},{port + 2}", port + 1)}  # 3.19: https for phones

    def _go(self, url):
        self._error = ""
        if self._window:
            threading.Timer(0.05, lambda: self._window.load_url(url)).start()


def _norm_url(url, port):
    url = str(url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    rest = url.split("://", 1)[1]
    if ":" not in rest.split("/", 1)[0]:
        host = rest.split("/", 1)[0]
        url = url.replace(host, f"{host}:{port}", 1)
    return url.rstrip("/") + "/"


THEMES = ("light", "dark", "system")


def _theme_pref():
    p = config.load_settings().get("ui_theme")
    return p if p in THEMES else "light"  # 3.9: light until someone picks another (the app follows the same rule)


def _theme_is_dark():
    p = _theme_pref()
    if p != "system":
        return p == "dark"
    try:  # Windows «app mode»: AppsUseLightTheme = 0 means dark
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except Exception:
        return False


def _ui_page(name):
    """A page opened from the program folder (other origin than the app): pass the theme along."""
    return str(config.resource_dir() / "ui" / name) + "?theme=" + _theme_pref()


def _old_server_v2(port) -> bool:
    """The server this client used is reachable and still runs 2.x (it cannot take part in the clinic network)."""
    from server import ping
    url = _client_url(port)
    info = ping(url) if url else None
    return bool(info and str(info.get("version", "")).startswith(("1.", "2.")))


def _client_url(port):
    """Saved server address if it answers; otherwise the same server found again in the network
    (its address may change after a router restart)."""
    from server import discover, ping
    s = config.load_settings()
    url = s.get("server_url")
    if url and ping(url):
        return url
    for info in discover(port=port):
        if info.get("server_id") == s.get("server_id"):
            config.save_settings({"server_url": info["url"]})
            return info["url"]
    return None


def _trusted_page(uri: str) -> bool:
    """Pages of the program itself: local server, the clinic server, bundled files."""
    uri = (uri or "").lower()
    srv = (config.load_settings().get("server_url") or "").lower()
    origin = "/".join(srv.split("/")[:3]) if srv else ""
    return uri.startswith(("http://127.0.0.1", "http://localhost", "file:///")) or bool(origin and uri.startswith(origin))


def _allow_microphone():
    """WebView2 asks «Site http://127.0.0.1:8765 wants to use the microphone» in its own grey popup.
    The program's own pages get the microphone silently; anything else keeps the default prompt."""
    try:
        from webview.platforms import edgechromium as ec  # noqa: PLC0415
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState  # noqa: PLC0415
    except Exception as e:  # noqa: BLE001
        log.info("microphone auto-permission unavailable: %s", e)
        return
    original = ec.EdgeChrome.on_webview_ready
    keep = []

    def on_ready(self, sender, args):
        original(self, sender, args)
        if not args.IsSuccess:
            return

        def on_permission(_s, e):
            try:
                if e.PermissionKind == CoreWebView2PermissionKind.Microphone and _trusted_page(str(e.Uri)):
                    e.State = CoreWebView2PermissionState.Allow
            except Exception as ex:  # noqa: BLE001
                log.warning("permission handler: %s", ex)
        keep.append(on_permission)
        sender.CoreWebView2.PermissionRequested += on_permission
    ec.EdgeChrome.on_webview_ready = on_ready


def _rename_shortcuts_once():
    """3.20: a renamed build (brand.json → "was") updated «только изменения» ran no installer — its shortcuts on the desktop
    and in «Пуск» still have the earlier name. Once per name, in the background: those of this exe get the new one."""
    import installer  # noqa: PLC0415
    name = config.BRAND["name"]
    if (not config.EARLIER_NAMES or os.name != "nt" or not getattr(sys, "frozen", False) or not installer.is_onedir()
            or config.load_settings().get("shortcuts_name") == name):
        return

    def run():
        try:
            installer.make_shortcuts(sys.executable, only_renamed=True)
            config.save_settings({"shortcuts_name": name})
            log.info("shortcuts: the earlier names %s → %s", config.EARLIER_NAMES, name)
        except Exception as e:  # noqa: BLE001 — the next start tries again
            log.warning("shortcuts not renamed: %s", e)
    threading.Thread(target=run, name="shortcuts", daemon=True).start()


def _focus_running() -> bool:
    """Second start: bring the open window to the front instead of a «already open» message box."""
    try:
        import ctypes  # noqa: PLC0415
        u = ctypes.windll.user32
        hwnd = next((h for h in (u.FindWindowW(None, t) for t in config.WINDOW_TITLES) if h), 0)  # 3.20: or its earlier name
        if not hwnd:
            return False
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
        u.SetForegroundWindow(hwnd)
        return True
    except Exception:  # noqa: BLE001
        return False


def main():
    import webview

    if self_install():
        return
    if "--wait-pid" in sys.argv:  # restarted after a restore from a backup: let the old window close first
        try:
            import backup
            backup.wait_for_exit(int(sys.argv[sys.argv.index("--wait-pid") + 1]))
        except (IndexError, ValueError):
            pass
    if not single_instance():
        if not _focus_running():
            ctypes_msg(f"{config.BRAND['name']} уже открыта — посмотрите в панели задач.")
        return
    _rename_shortcuts_once()
    _allow_microphone()
    host = Host()
    setup = Setup(host)
    s = config.load_settings()
    setup_page = _ui_page("setup.html")
    url = setup_page
    mode = s.get("net_mode")
    if mode == "client" and not _old_server_v2(host.port()):
        # 3.0: no more clients — this computer gets its own database and joins the clinic (the director accepts)
        config.save_settings({"net_mode": "", "client_before_3": True})
        mode = ""
    if mode in ("server", "node"):
        try:
            host.start_server()
            import p2p
            if not p2p.configured() and mode == "server":
                # a 2.x computer with its own data: it becomes a clinic of its own, the director can join it to others
                p2p.create_clinic()
                config.save_settings({"net_mode": "node"})
            url = f"http://127.0.0.1:{host.port()}/" if p2p.configured() else setup_page
        except OSError as e:
            setup._error = f"Не удалось запустить сервер на порту {host.port()}: {e}"
    elif mode == "client":  # the old server still runs 2.x: keep working as its client until it is updated
        url = _client_url(host.port()) or setup_page
        if url == setup_page:
            setup._error = f"Сервер клиники не отвечает ({s.get('server_url')}). Проверьте, что компьютер-сервер включён и программа на нём запущена."
            import offline_store
            if offline_store.available():  # server down at start: open the saved copy right away
                url = _ui_page("offline.html")
    # the microphone (dictation) is only allowed on «secure» pages; the clinic server is plain http on
    # the local network, so tell WebView2 to trust exactly that address
    srv = config.load_settings().get("server_url") or ""
    if srv.startswith("http://") and "127.0.0.1" not in srv:
        origin = "/".join(srv.split("/")[:3])
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--unsafely-treat-insecure-origin-as-secure={origin}"
    window = webview.create_window(config.APP_TITLE, url=url, js_api=setup, width=1360, height=860,
                                   min_size=(1000, 640), background_color="#141312" if _theme_is_dark() else "#F6F6F6",
                                   minimized="--minimized" in sys.argv)
    setup._window = window
    import printguard
    printguard.attach(window, setup)  # 3.15.1: × over a print preview closes the preview, not the program
    webview.start(debug="--debug" in sys.argv, private_mode=False,
                  storage_path=str(config.data_dir() / "webview"))
    host.stop()


def ctypes_msg(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, config.APP_TITLE, 0x40)
    except Exception:  # noqa: BLE001
        print(text)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        log.exception("fatal")
        raise
