"""3.33 «Инструменты»: hand and surgical instruments, handpieces and the sets they are packed in — how many and where, how
each is cleaned (videos and instructions of the clinic), the sterility of the sets.

An instrument and a set are rows of `equipment` with `section` 'instrument' / 'set', so a card keeps everything a piece of
equipment has: its number, the sticker with the QR (/e/<id>), the history, the documents and photos, the depreciation of the
ones on the books. The equipment of the category «Медицинские инструменты» moves here once, as it is (`migrate`); «Вернуть в
оборудование» moves one back (section '' — never moved again).

Instruments are counted by quantity: `instrument_moves` (append-only, like the moves of the stock) say how many came, went
where and were written off; the balance of a place is what came in minus what went out, `equipment.qty` is the total.

A set («Набор терапевтический № 3», ИН-Н03) has its contents (`set_items`), its place and its state: стерилен до …, в работе,
на обработке, брак. A cycle of the sterilization journal names the sets of its load (`steril_cycles.sets`): a «годно» cycle
makes them sterile for `steril_days` (the set's own, else the clinic's, 20 by default — a craft bag), «брак» — to be done again.

Videos and instructions («Как обрабатывать»): documents of the kind «Видео» (media.py makes a clip small) and «Инструкция» of
the card — of an instrument, a piece of equipment or a material (`media_docs`).
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime, timedelta

SECTION_INS, SECTION_SET = "instrument", "set"
SECTIONS = (SECTION_INS, SECTION_SET)
CATEGORY = "Медицинские инструменты"
KINDS = ["Ручные", "Хирургические", "Эндодонтия", "Наконечники", "Насадки", "Ортопедические", "Прочие"]
UNITS = ["шт", "компл.", "пара"]
SET_STATES = {"sterile": "Стерилен", "in_use": "В работе", "processing": "На обработке", "defect": "Брак — повторно",
              "expired": "Срок стерильности истёк"}
STERILE_DAYS = 20      # a craft bag after an autoclave: 20 days (the clinic sets its own)
SOON_DAYS = 3          # «стерильность истекает за 3 дня»
MOVE_KINDS = {"init": "Перенесено из оборудования", "receipt": "Поступление", "move": "Перемещение", "writeoff": "Списание"}
WRITEOFF_REASONS = ["Сломан", "Затупился", "Утерян", "Коррозия", "Не проходит контроль качества"]
EQ_COLS = ("section TEXT", "ins_kind TEXT", "unit TEXT", "steril_mode TEXT", "steril_pack TEXT", "steril_days INTEGER",
           "set_items TEXT", "set_state TEXT", "sterile_until TEXT", "set_cycle TEXT")
SCHEMA = """
CREATE TABLE IF NOT EXISTS instrument_moves(
    id TEXT PRIMARY KEY, equipment_id TEXT, kind TEXT, from_loc TEXT, to_loc TEXT, qty INTEGER, reason TEXT, at TEXT,
    user_name TEXT, created_at TEXT, deleted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_insmoves_eq ON instrument_moves(equipment_id);
"""
MAIN = "Основной склад"
_GUESS = [("Наконечники", ("наконечник", "турбин", "микромотор")), ("Эндодонтия", ("эндо", "файл", "k-file", "h-file", "протейпер", "пульпоэкстрактор")),
          ("Хирургические", ("щипц", "элеватор", "скальпел", "кюрет", "распатор", "иглодерж", "ножниц", "долото", "кусачк")),
          ("Насадки", ("насадк",)), ("Ортопедические", ("слепочн", "ложк", "оттиск"))]


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _clean(s, n=200):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _int(v, what="Количество", lo=1, hi=100000):
    try:
        x = int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        raise ValueError(f"{what}: укажите целое число") from None
    if not lo <= x <= hi:
        raise ValueError(f"{what}: от {lo} до {hi}")
    return x


def guess_kind(name) -> str:
    n = str(name or "").lower().replace("ё", "е")
    return next((k for k, words in _GUESS if any(w in n for w in words)), "Ручные")


def _jl(v, default):
    try:
        x = json.loads(v or "null")
    except (TypeError, ValueError):
        return default
    return x if isinstance(x, type(default)) else default


class Instruments:
    def __init__(self, db, stock):
        self.db, self.stock = db, stock
        with db._lock:
            db.conn.executescript(SCHEMA)
            have = {r[1] for r in db.conn.execute("PRAGMA table_info(equipment)")}
            for col in EQ_COLS:
                if col.split()[0] not in have:
                    db.conn.execute(f"ALTER TABLE equipment ADD COLUMN {col}")
            for t in ("equipment_docs", "material_docs"):  # 3.33: the duration, size and pages of a video or an instruction
                if "media" not in {r[1] for r in db.conn.execute(f"PRAGMA table_info({t})")}:
                    db.conn.execute(f"ALTER TABLE {t} ADD COLUMN media TEXT")
            db.conn.commit()
        self.migrate()

    # ------------------------------------------------------------------------------------------------- migration --
    def migrate(self) -> int:
        """Once: the equipment of «Медицинские инструменты» becomes instruments — the same rows (id, number, sticker, history,
        documents, depreciation), with what they have counted at their place. The same on every computer (the same move ids)."""
        if self.stock._setting("ins_migrated", "") == "1":
            return 0
        rows = self.db.q("SELECT * FROM equipment WHERE section IS NULL AND category=?", (CATEGORY,))
        today = date.today().isoformat()
        with self.db.tx() as c:
            for e in rows:
                c.execute("UPDATE equipment SET section=?, ins_kind=COALESCE(NULLIF(ins_kind,''), ?), unit=COALESCE(NULLIF(unit,''), 'шт'), "
                          "accounting=COALESCE(NULLIF(accounting,''), 'qty') WHERE id=?", (SECTION_INS, guess_kind(e["name"]), e["id"]))
                if e["status"] != "written_off":
                    at = str(e.get("in_service") or e.get("purchase_date") or (e.get("created_at") or "")[:10] or today)[:10]
                    c.execute("INSERT OR IGNORE INTO instrument_moves(id, equipment_id, kind, from_loc, to_loc, qty, reason, at, user_name, created_at) "
                              "VALUES(?,?,?,?,?,?,?,?,?,?)", ("IMI-" + e["id"], e["id"], "init", "", e.get("location_id") or "",
                                                               int(e.get("qty") or 1), "Перенесено из раздела «Оборудование»", at, "", _now()))
                self.stock._ev(c, e["id"], "edit", "Перенесено в раздел «Инструменты»", "", today,
                               data={"changes": [{"t": "Раздел", "old": "Оборудование", "new": "Инструменты"}]})
            self.stock._set_setting(c, "ins_migrated", "1")
        return len(rows)

    # ---------------------------------------------------------------------------------------------------- helpers --
    def _ins(self, eid, section=SECTION_INS, live=True):
        e = self.db.one("SELECT * FROM equipment WHERE id=?", (str(eid or ""),))
        if not e or e.get("section") != section:
            raise ValueError("Инструмент не найден" if section == SECTION_INS else "Набор не найден")
        if live and e["status"] == "written_off":
            raise ValueError("Инструмент списан — изменить его нельзя" if section == SECTION_INS else "Набор разобран")
        return e

    def _places(self):
        return {r["id"]: r["name"] for r in self.db.q("SELECT id, name FROM stock_locations")}

    def balances(self, eid=None) -> dict:
        """{equipment id: {place id ('' — the main stock): qty}} from the moves."""
        sql, args = "SELECT equipment_id, kind, from_loc, to_loc, qty FROM instrument_moves WHERE COALESCE(deleted,0)=0", []
        if eid:
            sql += " AND equipment_id=?"
            args.append(eid)
        out: dict = {}
        for m in self.db.q(sql, args):
            b = out.setdefault(m["equipment_id"], {})
            q = int(m["qty"] or 0)
            if m["kind"] in ("init", "receipt", "move"):
                b[m["to_loc"] or ""] = b.get(m["to_loc"] or "", 0) + q
            if m["kind"] in ("move", "writeoff"):
                b[m["from_loc"] or ""] = b.get(m["from_loc"] or "", 0) - q
        return out

    def _place_list(self, bal: dict, names=None):
        names = names if names is not None else self._places()
        rows = [{"id": k, "name": names.get(k, MAIN) if k else MAIN, "qty": v} for k, v in bal.items() if v]
        return sorted(rows, key=lambda r: (-r["qty"], r["name"]))

    def _add_move(self, c, eid, kind, qty, frm="", to="", reason="", user="", day=None):
        mid = "IM-" + uuid.uuid4().hex[:12]
        c.execute("INSERT INTO instrument_moves(id, equipment_id, kind, from_loc, to_loc, qty, reason, at, user_name, created_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?)", (mid, eid, kind, frm or "", to or "", int(qty), _clean(reason, 300),
                                                  day or date.today().isoformat(), user or "", _now()))
        return mid

    def _total(self, eid) -> int:
        return sum(self.balances(eid).get(eid, {}).values())

    def _place_ok(self, lid):
        if lid and not self.db.one("SELECT 1 AS x FROM stock_locations WHERE id=?", (lid,)):
            raise ValueError("Такого места нет в «Местах хранения»")
        return lid or ""

    def _sets_of(self, eid, sets=None):
        sets = sets if sets is not None else self._set_rows()
        return [s for s in sets if any(i.get("id") == eid for i in s["items"])]

    def _set_rows(self, with_off=False):
        rows = self.db.q("SELECT * FROM equipment WHERE section=?" + ("" if with_off else " AND status<>'written_off'") + " ORDER BY inv_number",
                         (SECTION_SET,))
        today = date.today().isoformat()
        names = self._places()
        for s in rows:
            s["items"] = [i for i in _jl(s.get("set_items"), []) if isinstance(i, dict) and i.get("id")]
            s["state"] = self.set_state(s, today)
            s["state_title"] = self.state_title(s)
            s["place"] = names.get(s.get("location_id")) or s.get("location") or MAIN
        return rows

    @staticmethod
    def set_state(s, today=None) -> str:
        st = s.get("set_state") or "in_use"
        if st == "sterile" and (s.get("sterile_until") or "") and s["sterile_until"] < (today or date.today().isoformat()):
            return "expired"
        return st if st in SET_STATES else "in_use"

    @staticmethod
    def state_title(s) -> str:
        st = s.get("state") or Instruments.set_state(s)
        if st == "sterile" and s.get("sterile_until"):
            d = s["sterile_until"]
            return f"Стерилен до {d[8:10]}.{d[5:7]}"
        return SET_STATES.get(st, st)

    def _next_number(self, set_=False) -> str:
        pre = "ИН-Н" if set_ else "ИН-"
        rx = re.compile(r"^ИН-Н(\d+)$" if set_ else r"^ИН-(\d+)$")
        used = {str(r["inv_number"] or "").strip() for r in self.db.q("SELECT inv_number FROM equipment")}
        n = max([int(m[1]) for u in used if (m := rx.match(u))] or [0]) + 1
        width = 2 if set_ else 4
        while f"{pre}{n:0{width}d}" in used:
            n += 1
        return f"{pre}{n:0{width}d}"

    # ---------------------------------------------------------------------------------------------------- media --
    def media_docs(self, owner, oid) -> list:
        """«Как обрабатывать»: the videos (newest first) and the instructions of a card. owner: equipment | material."""
        if owner == "material":
            rows = self.db.q("""SELECT d.id, d.kind, d.title, d.file_id, d.created_by, d.created_at, d.media, f.ext, f.size
                                FROM material_docs d LEFT JOIN patient_files f ON f.id=d.file_id
                                WHERE d.material_id=? AND d.deleted=0 AND d.kind IN ('video','manual')""", (oid,))
        else:
            rows = self.db.q("""SELECT d.id, d.kind, d.title, d.file_id, d.created_by, d.created_at, d.media, f.ext, f.size
                                FROM equipment_docs d LEFT JOIN patient_files f ON f.id=d.file_id
                                WHERE d.equipment_id=? AND d.deleted=0 AND COALESCE(d.archived,0)=0 AND d.kind IN ('video','manual')""", (oid,))
        import media  # noqa: PLC0415
        out = []
        for r in rows:
            m = _jl(r.pop("media", None), {})
            r["video"] = r["kind"] == "video"
            r["dur"] = m.get("dur") or 0
            r["dur_text"] = media.dur_text(r["dur"]) if r["video"] else ""
            r["size"] = r.get("size") or m.get("size") or 0
            r["pages"] = m.get("pages") or 0
            r["pdf"] = (r.get("ext") or "") == ".pdf"
            r["w"], r["h"] = m.get("w"), m.get("h")
            out.append(r)
        out.sort(key=lambda r: (0 if r["video"] else 1, "" if not r["video"] else "~", r["created_at"] or ""), reverse=False)
        vids = sorted([r for r in out if r["video"]], key=lambda r: r["created_at"] or "", reverse=True)
        docs = sorted([r for r in out if not r["video"]], key=lambda r: r["created_at"] or "", reverse=True)
        return vids + docs

    def media_counts(self) -> dict:
        """{equipment id: {"videos": n, "docs": n, "dur": first video's seconds}} — the badges of the register."""
        out: dict = {}
        for r in self.db.q("""SELECT equipment_id, kind, media, created_at FROM equipment_docs
                              WHERE deleted=0 AND COALESCE(archived,0)=0 AND kind IN ('video','manual') ORDER BY created_at DESC"""):
            c = out.setdefault(r["equipment_id"], {"videos": 0, "docs": 0, "dur": 0})
            if r["kind"] == "video":
                c["videos"] += 1
                if not c["dur"]:
                    c["dur"] = _jl(r["media"], {}).get("dur") or 0
            else:
                c["docs"] += 1
        return out

    # ------------------------------------------------------------------------------------------------- register --
    def register(self, q="", kind="", place="", media_filter="", show_off=False) -> dict:
        import media  # noqa: PLC0415
        rows = self.db.q("SELECT * FROM equipment WHERE section=? ORDER BY inv_number, name", (SECTION_INS,))
        bal, names, counts = self.balances(), self._places(), self.media_counts()
        sets = self._set_rows()
        live_rows = []
        for e in rows:
            e["places"] = self._place_list(bal.get(e["id"], {}), names)
            e["total"] = sum(p["qty"] for p in e["places"])
            e["unit"] = e.get("unit") or "шт"
            e["ins_kind"] = e.get("ins_kind") or "Ручные"
            e["sets"] = len(self._sets_of(e["id"], sets))
            mc = counts.get(e["id"], {"videos": 0, "docs": 0, "dur": 0})
            e["videos"], e["docs"], e["video_dur"] = mc["videos"], mc["docs"], media.dur_text(mc["dur"]) if mc["videos"] else ""
            e["off"] = e["status"] == "written_off"
            for k in ("price", "salvage", "market_value", "replace_cost", "reserve_monthly", "disposal_amount", "residual"):
                e.pop(k, None)
            live_rows.append(e)
        live = [e for e in live_rows if not e["off"]]
        today = date.today()
        soon = (today + timedelta(days=SOON_DAYS)).isoformat()
        sterile = [s for s in sets if s["state"] == "sterile"]
        tiles = {"total": sum(e["total"] for e in live), "names": len(live), "sets": len(sets), "sets_sterile": len(sterile),
                 "expiring": sum(1 for s in sterile if (s.get("sterile_until") or "") <= soon),
                 "no_media": sum(1 for e in live if not e["videos"] and not e["docs"])}
        out = live_rows if show_off else live
        if kind:
            out = [e for e in out if e["ins_kind"] == kind]
        if place:
            out = [e for e in out if any(p["id"] == (place if place != "_main" else "") for p in e["places"])]
        if media_filter == "none":
            out = [e for e in out if not e["videos"] and not e["docs"]]
        elif media_filter == "video":
            out = [e for e in out if e["videos"]]
        elif media_filter == "pdf":
            out = [e for e in out if e["docs"]]
        ql = (q or "").strip().lower()
        if ql:
            set_hit = {i["id"] for s in sets if ql in f"{s['inv_number']} {s['name']}".lower() for i in s["items"]}
            out = [e for e in out if ql in f"{e['inv_number']} {e['name']} {e.get('manufacturer') or ''} {e.get('model') or ''} "
                                         f"{e.get('comment') or ''} {e['id']}".lower() or e["id"] in set_hit]
        used = sorted({e["ins_kind"] for e in live} | set(KINDS), key=lambda k: (KINDS.index(k) if k in KINDS else 99, k))
        places = sorted({(p["id"], p["name"]) for e in live for p in e["places"]}, key=lambda x: x[1])
        return {"rows": out, "count": len(out), "all": len(live), "tiles": tiles, "kinds": used,
                "places": [{"id": i or "_main", "name": n} for i, n in places]}

    # ----------------------------------------------------------------------------------------------------- card --
    def card(self, eid, money=True) -> dict:
        e = self.stock.equipment(eid, money)
        if not e or e.get("section") != SECTION_INS:
            raise ValueError("Инструмент не найден")
        names = self._places()
        bal = self.balances(eid).get(eid, {})
        e["places"] = self._place_list(bal, names)
        e["total"] = sum(p["qty"] for p in e["places"])
        e["unit"] = e.get("unit") or "шт"
        e["ins_kind"] = e.get("ins_kind") or "Ручные"
        e["steril_days"] = e.get("steril_days") or None
        sets = self._sets_of(eid)
        e["sets"] = [{"id": s["id"], "number": s["inv_number"], "name": s["name"], "place": s["place"], "state": s["state"],
                      "state_title": s["state_title"], "sterile_until": s.get("sterile_until") or "",
                      "qty": sum(int(i.get("qty") or 1) for i in s["items"] if i["id"] == eid)} for s in sets]
        e["in_sets"] = sum(x["qty"] for x in e["sets"])
        e["how"] = self.media_docs("equipment", eid)
        e["last_cycle"] = self._last_cycle([s["id"] for s in sets])
        e["moves"] = self.moves(eid, limit=50)
        e["kinds"], e["units"], e["reasons"] = KINDS, UNITS, WRITEOFF_REASONS
        e["default_days"] = self.sterile_days()
        return e

    def moves(self, eid=None, kind=None, year=None, limit=500) -> list:
        sql, args = "SELECT m.*, e.name, e.inv_number, e.unit FROM instrument_moves m LEFT JOIN equipment e ON e.id=m.equipment_id WHERE COALESCE(m.deleted,0)=0", []
        if eid:
            sql += " AND m.equipment_id=?"
            args.append(eid)
        if kind:
            sql += " AND m.kind=?"
            args.append(kind)
        if year:
            sql += " AND substr(m.at,1,4)=?"
            args.append(str(year))
        rows = self.db.q(sql + " ORDER BY m.at DESC, m.created_at DESC LIMIT ?", (*args, int(limit)))
        names = self._places()
        for r in rows:
            r["kind_title"] = MOVE_KINDS.get(r["kind"], r["kind"])
            r["from_name"] = (names.get(r["from_loc"]) or MAIN) if r["kind"] in ("move", "writeoff") else ""
            r["to_name"] = (names.get(r["to_loc"]) or MAIN) if r["kind"] in ("init", "receipt", "move") else ""
            r["unit"] = r.get("unit") or "шт"
        return rows

    def _last_cycle(self, set_ids) -> dict | None:
        if not set_ids:
            return None
        try:
            rows = self.db.q("SELECT * FROM steril_cycles WHERE COALESCE(sets,'')<>'' ORDER BY at DESC LIMIT 300")
        except Exception:  # noqa: BLE001 — no journal yet
            return None
        for r in rows:
            ids = set(_jl(r.get("sets"), []))
            hit = [s for s in set_ids if s in ids]
            if hit:
                names = {s["id"]: s["name"] for s in self._set_rows(True)}
                return {"id": r["id"], "at": r["at"], "cycle_no": r["cycle_no"], "sterilizer": r["sterilizer"], "result": r["result"],
                        "chem": r["chem"], "bio": r["bio"], "sets": [names.get(s, "") for s in hit]}
        return None

    # ----------------------------------------------------------------------------------------------- save / move --
    def save(self, f, user="", money=True) -> str:
        """A new instrument or its card: the fields of equipment plus its kind, unit and how it is sterilized. A new one may
        come with a quantity at a place (a receipt)."""
        f = dict(f or {})
        eid = f.get("id")
        old = self._ins(eid) if eid else None
        form = {k: f[k] for k in ("name", "manufacturer", "model", "comment", "price", "purchase_date", "accounting", "in_service",
                                  "useful_months", "salvage", "photo_id") if k in f}
        form["category"] = CATEGORY
        if old:
            form["id"] = eid
        else:
            form["inv_number"] = _clean(f.get("inv_number"), 50) or self._next_number()
            form.setdefault("accounting", "qty")
        qty = _int(f.get("qty"), "Количество", 0) if not old and f.get("qty") not in (None, "") else 0
        lid = self._place_ok(str(f.get("location_id") or "")) if not old else ""
        kind = _clean(f.get("ins_kind"), 60) or (old or {}).get("ins_kind") or guess_kind(f.get("name"))
        unit = _clean(f.get("unit"), 20) or (old or {}).get("unit") or "шт"
        days = f.get("steril_days")
        days = _int(days, "Срок стерильности", 1, 365) if days not in (None, "") else None
        eid = self.stock.save_equipment(form, user, money)
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET section=?, ins_kind=?, unit=?, steril_mode=?, steril_pack=?, steril_days=?, qty=? WHERE id=?",
                      (SECTION_INS, kind, unit, _clean(f.get("steril_mode") if "steril_mode" in f else (old or {}).get("steril_mode"), 120),
                       _clean(f.get("steril_pack") if "steril_pack" in f else (old or {}).get("steril_pack"), 80),
                       days if "steril_days" in f else (old or {}).get("steril_days"),
                       max(1, qty) if not old else (old.get("qty") or 1), eid))
            if qty:
                self._add_move(c, eid, "receipt", qty, to=lid, reason="Поставлено на учёт", user=user)
        if qty:
            self._sync_qty(eid)
        if f.get("photo_id") and not old:
            try:
                self.stock.equipment_photo_add(eid, f["photo_id"], "", user, True)
            except ValueError:
                pass
        return eid

    def _sync_qty(self, eid):
        total = self._total(eid)
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET qty=? WHERE id=? AND COALESCE(qty,0)<>?", (max(total, 0), eid, max(total, 0)))
        return total

    def receipt(self, f, user="") -> str:
        e = self._ins(f.get("id"))
        qty = _int(f.get("qty"))
        to = self._place_ok(str(f.get("to") or ""))
        with self.db.tx() as c:
            self._add_move(c, e["id"], "receipt", qty, to=to, reason=f.get("reason") or "Поступление", user=user, day=self._day(f))
            self.stock._ev(c, e["id"], "edit", f"Поступление: {qty} {e.get('unit') or 'шт'}", user)
        self._sync_qty(e["id"])
        return e["id"]

    def move(self, f, user="") -> str:
        e = self._ins(f.get("id"))
        qty = _int(f.get("qty"))
        frm, to = self._place_ok(str(f.get("from") or "")), self._place_ok(str(f.get("to") or ""))
        if frm == to:
            raise ValueError("Выберите другое место")
        have = self.balances(e["id"]).get(e["id"], {}).get(frm, 0)
        if qty > have:
            raise ValueError(f"Там только {have} {e.get('unit') or 'шт'}")
        names = self._places()
        with self.db.tx() as c:
            self._add_move(c, e["id"], "move", qty, frm, to, f.get("reason") or "", user, self._day(f))
            self.stock._ev(c, e["id"], "move", f"{names.get(frm) or MAIN} → {names.get(to) or MAIN}: {qty} {e.get('unit') or 'шт'}", user)
        return e["id"]

    def writeoff(self, f, user="") -> str:
        """«Списать (сломан, затупился)»: from a place (the main stock if not said), with the reason."""
        e = self._ins(f.get("id"))
        qty = _int(f.get("qty") or 1)
        frm = self._place_ok(str(f.get("from") or ""))
        bal = self.balances(e["id"]).get(e["id"], {})
        if "from" not in f or f.get("from") in (None, ""):  # a phone does not say where: the place that has most
            frm = max(bal, key=lambda k: bal[k]) if bal else ""
        have = bal.get(frm, 0)
        if qty > have:
            raise ValueError(f"Там только {have} {e.get('unit') or 'шт'}")
        reason = _clean(f.get("reason"), 300) or "Сломан"
        with self.db.tx() as c:
            self._add_move(c, e["id"], "writeoff", qty, frm=frm, reason=reason, user=user, day=self._day(f))
            self.stock._ev(c, e["id"], "writeoff", f"Списано {qty} {e.get('unit') or 'шт'}: {reason}", user)
        self._sync_qty(e["id"])
        return e["id"]

    @staticmethod
    def _day(f):
        d = str(f.get("date") or "")[:10]
        try:
            return date.fromisoformat(d).isoformat() if d else None
        except ValueError:
            raise ValueError("Дата указана неверно") from None

    def to_equipment(self, eid, user="") -> str:
        """«Вернуть в оборудование»: the card goes back to the section «Оборудование» as it is (never moved here again)."""
        e = self._ins(eid, live=False)
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET section='' WHERE id=?", (e["id"],))
            self.stock._ev(c, e["id"], "edit", "Возвращено в раздел «Оборудование»", user,
                           data={"changes": [{"t": "Раздел", "old": "Инструменты", "new": "Оборудование"}]})
        return e["id"]

    def to_instruments(self, eid, user="") -> str:
        """A piece of equipment becomes an instrument (the card's «⋮» in «Оборудование»)."""
        e = self.db.one("SELECT * FROM equipment WHERE id=?", (str(eid or ""),))
        if not e or (e.get("section") or "") in SECTIONS:
            raise ValueError("Оборудование не найдено")
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET section=?, ins_kind=COALESCE(NULLIF(ins_kind,''), ?), unit=COALESCE(NULLIF(unit,''), 'шт') WHERE id=?",
                      (SECTION_INS, guess_kind(e["name"]), e["id"]))
            if e["status"] != "written_off" and not c.execute("SELECT 1 FROM instrument_moves WHERE equipment_id=?", (e["id"],)).fetchone():
                c.execute("INSERT OR IGNORE INTO instrument_moves(id, equipment_id, kind, from_loc, to_loc, qty, reason, at, user_name, created_at) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)", ("IMI-" + e["id"], e["id"], "init", "", e.get("location_id") or "",
                                                           int(e.get("qty") or 1), "Перенесено из раздела «Оборудование»",
                                                           date.today().isoformat(), user, _now()))
            self.stock._ev(c, e["id"], "edit", "Перенесено в раздел «Инструменты»", user,
                           data={"changes": [{"t": "Раздел", "old": "Оборудование", "new": "Инструменты"}]})
        return e["id"]

    # ------------------------------------------------------------------------------------------------------ sets --
    def sterile_days(self) -> int:
        try:
            return int(self.stock._setting("ins_sterile_days", STERILE_DAYS))
        except (TypeError, ValueError):
            return STERILE_DAYS

    def set_sterile_days(self, n, user="") -> int:
        n = _int(n, "Срок стерильности", 1, 365)
        with self.db.tx() as c:
            self.stock._set_setting(c, "ins_sterile_days", str(n))
        return n

    def sets(self, q="") -> dict:
        rows = self._set_rows()
        ins = {e["id"]: e for e in self.db.q("SELECT id, name, inv_number, unit FROM equipment WHERE section=?", (SECTION_INS,))}
        for s in rows:
            s["count"] = sum(int(i.get("qty") or 1) for i in s["items"])
            s["lines"] = [{"id": i["id"], "qty": int(i.get("qty") or 1), "name": (ins.get(i["id"]) or {}).get("name") or "—",
                           "number": (ins.get(i["id"]) or {}).get("inv_number") or ""} for i in s["items"]]
        ql = (q or "").strip().lower()
        if ql:
            rows = [s for s in rows if ql in f"{s['inv_number']} {s['name']} {s['place']} {s['id']}".lower()]
        soon = (date.today() + timedelta(days=SOON_DAYS)).isoformat()
        return {"rows": rows, "count": len(rows), "states": SET_STATES, "default_days": self.sterile_days(),
                "sterile": sum(1 for s in rows if s["state"] == "sterile"),
                "expiring": sum(1 for s in rows if s["state"] == "sterile" and (s.get("sterile_until") or "") <= soon)}

    def set_card(self, sid) -> dict:
        s = next((x for x in self._set_rows(True) if x["id"] == sid), None)
        if not s:
            raise ValueError("Набор не найден")
        ins = {e["id"]: e for e in self.db.q("SELECT id, name, inv_number, unit, photo_id, pic FROM equipment WHERE section=?", (SECTION_INS,))}
        s["lines"] = [{"id": i["id"], "qty": int(i.get("qty") or 1), "name": (ins.get(i["id"]) or {}).get("name") or "—",
                       "number": (ins.get(i["id"]) or {}).get("inv_number") or "", "unit": (ins.get(i["id"]) or {}).get("unit") or "шт"}
                      for i in s["items"]]
        s["count"] = sum(x["qty"] for x in s["lines"])
        s["how"] = self.media_docs("equipment", sid)
        s["last_cycle"] = self._last_cycle([sid])
        s["events"] = self.db.q("SELECT * FROM equipment_events WHERE equipment_id=? ORDER BY date DESC, id DESC LIMIT 50", (sid,))
        s["states"], s["default_days"] = SET_STATES, self.sterile_days()
        return s

    def set_save(self, f, user="") -> str:
        f = dict(f or {})
        sid = f.get("id")
        old = self._ins(sid, SECTION_SET) if sid else None
        name = _clean(f.get("name"), 200)
        if not name:
            raise ValueError("Укажите название набора")
        items = []
        for i in f.get("items") or []:
            iid = str((i or {}).get("id") or "")
            if not iid:
                continue
            self._ins(iid)
            q = _int((i or {}).get("qty") or 1, "Количество в наборе", 1, 100)
            hit = next((x for x in items if x["id"] == iid), None)
            if hit:
                hit["qty"] += q
            else:
                items.append({"id": iid, "qty": q})
        lid = self._place_ok(str(f.get("location_id") or "")) if "location_id" in f else (old or {}).get("location_id") or ""
        days = f.get("steril_days")
        days = _int(days, "Срок стерильности", 1, 365) if days not in (None, "") else None
        form = {"name": name, "category": CATEGORY, "comment": f.get("comment") or "", "accounting": "qty", "price": 0}
        if lid:
            form["location_id"] = lid
        if old:
            form["id"] = sid
        else:
            form["inv_number"] = _clean(f.get("inv_number"), 50) or self._next_number(True)
        sid = self.stock.save_equipment(form, user, True)
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET section=?, set_items=?, steril_days=?, unit='набор', set_state=COALESCE(set_state, 'in_use') WHERE id=?",
                      (SECTION_SET, json.dumps(items, ensure_ascii=False), days if "steril_days" in f else (old or {}).get("steril_days"), sid))
        return sid

    def set_mark(self, sid, state, user="", note="") -> dict:
        """The state of a set by hand: «В работе» (opened at the chair), «На обработке» (sent to the sterilization room), «Брак»."""
        s = self._ins(sid, SECTION_SET)
        if state not in ("in_use", "processing", "defect"):
            raise ValueError("Неизвестное состояние набора")
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET set_state=?, sterile_until=CASE WHEN ?='in_use' THEN sterile_until ELSE NULL END WHERE id=?",
                      (state, state, s["id"]))
            self.stock._ev(c, s["id"], "status", SET_STATES[state] + (f": {_clean(note, 200)}" if note else ""), user)
        return self.set_card(s["id"])

    def set_note_missing(self, sid, text, user="") -> str:
        """«Не хватает инструмента» from a phone: a line of the set's history the stock manager sees."""
        s = self._ins(sid, SECTION_SET)
        text = _clean(text, 300) or "Не хватает инструмента"
        with self.db.tx() as c:
            self.stock._ev(c, s["id"], "note", f"Не хватает инструмента: {text}", user)
        return s["id"]

    def set_delete(self, sid, user="") -> str:
        """«Разобрать набор»: the set is gone, its instruments stay where they are."""
        s = self._ins(sid, SECTION_SET)
        with self.db.tx() as c:
            c.execute("UPDATE equipment SET status='written_off', writeoff_date=?, writeoff_reason='Набор разобран' WHERE id=?",
                      (date.today().isoformat(), s["id"]))
            self.stock._ev(c, s["id"], "writeoff", "Набор разобран", user)
        return s["id"]

    def on_cycle(self, cycle: dict, user="") -> int:
        """A cycle of the sterilization journal with the sets of its load: «годно» — each is sterile until the cycle's day + its
        days; «брак» — to be sterilized again. A cycle edited later sets them again (the newest cycle of a set wins)."""
        ids = [i for i in _jl(cycle.get("sets"), []) if isinstance(i, str)]
        if not ids:
            return 0
        day = str(cycle.get("at") or "")[:10] or date.today().isoformat()
        n = 0
        with self.db.tx() as c:
            for s in c.execute(f"SELECT * FROM equipment WHERE section=? AND id IN ({','.join('?' * len(ids))})", (SECTION_SET, *ids)).fetchall():
                s = dict(s)
                newer = s.get("set_cycle") and s["set_cycle"] != cycle["id"] and c.execute(
                    "SELECT 1 FROM steril_cycles WHERE id=? AND at>?", (s["set_cycle"], cycle.get("at") or "")).fetchone()
                if newer:
                    continue
                if cycle.get("result") == "брак":
                    c.execute("UPDATE equipment SET set_state='defect', sterile_until=NULL, set_cycle=? WHERE id=?", (cycle["id"], s["id"]))
                    self.stock._ev(c, s["id"], "status", f"Брак стерилизации (цикл № {cycle.get('cycle_no') or ''}) — стерилизовать повторно", user, day)
                else:
                    days = int(s.get("steril_days") or self.sterile_days())
                    until = (date.fromisoformat(day) + timedelta(days=days)).isoformat()
                    c.execute("UPDATE equipment SET set_state='sterile', sterile_until=?, set_cycle=? WHERE id=?", (until, cycle["id"], s["id"]))
                    self.stock._ev(c, s["id"], "status", f"Стерилизован (цикл № {cycle.get('cycle_no') or ''}, {cycle.get('sterilizer') or ''}), "
                                                         f"стерилен до {until[8:10]}.{until[5:7]}.{until[:4]}", user, day)
                n += 1
        return n

    def steril_sets(self) -> list:
        """The sets for «Что в закладке» of the journal: the ones not sterile first."""
        rows = self._set_rows()
        order = {"processing": 0, "defect": 1, "expired": 2, "in_use": 3, "sterile": 4}
        return [{"id": s["id"], "number": s["inv_number"], "name": s["name"], "state": s["state"], "state_title": s["state_title"],
                 "sterile_until": s.get("sterile_until") or "", "place": s["place"]} for s in sorted(rows, key=lambda s: (order.get(s["state"], 5), s["inv_number"] or ""))]

    # --------------------------------------------------------------------------------------- the section's tabs --
    def media_overview(self) -> dict:
        """«Инструкции и видео»: every instrument and set with what it has, the ones without first."""
        import media  # noqa: PLC0415
        counts = self.media_counts()
        rows = self.db.q("SELECT id, inv_number, name, section, ins_kind, photo_id, pic FROM equipment WHERE section IN (?,?) "
                         "AND status<>'written_off' ORDER BY inv_number", SECTIONS)
        vids = self.db.q("""SELECT d.id, d.equipment_id, d.title, d.media, d.created_at, d.created_by, d.file_id FROM equipment_docs d
                            JOIN equipment e ON e.id=d.equipment_id WHERE d.deleted=0 AND COALESCE(d.archived,0)=0 AND d.kind='video'
                            AND e.section IN (?,?) ORDER BY d.created_at DESC LIMIT 60""", SECTIONS)
        names = {r["id"]: r for r in rows}
        for v in vids:
            m = _jl(v.pop("media", None), {})
            v["dur_text"] = media.dur_text(m.get("dur"))
            v["item"] = (names.get(v["equipment_id"]) or {}).get("name") or ""
        for r in rows:
            c = counts.get(r["id"], {"videos": 0, "docs": 0, "dur": 0})
            r.update(videos=c["videos"], docs=c["docs"])
        rows.sort(key=lambda r: (1 if (r["videos"] or r["docs"]) else 0, r["inv_number"] or ""))
        return {"rows": rows, "latest": vids, "without": sum(1 for r in rows if not r["videos"] and not r["docs"])}
