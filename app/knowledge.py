"""3.34 «База знаний»: lessons of the clinic — a video, PDF instructions and subtitles, in versions, linked to many cards.

A lesson (`kb_lessons`, УР-0001) is what the clinic teaches: «Ежедневный уход и тест Bowie-Dick». Its content lives in versions
(`kb_versions`): the video (a file of the stock, made small by media.py), the PDFs, the subtitles (WebVTT text, speech.py), the
note «что изменилось». A version goes черновик → на проверке → опубликовано; only the director approves (no right of its own:
the role), and the approved version replaces the one shown before in every card at once — the cards are linked to the lesson,
not to a version. The old version stays in the history (status `old`).

One lesson is shown in many cards without copying its file (`kb_links`): a material, a piece of equipment (instruments and sets
are equipment rows), or a MODEL of equipment — every unit of that model shows it, the ones bought later too.

Who does what (auth.py): «База знаний: смотреть» — everyone; «предложить видео» (a nurse) — the lesson goes straight to
«на проверке»; «готовить уроки» (a doctor; an administrator — the lessons meant for their own position) — drafts; «загрузка и
привязка» (the управляющий) — any lesson, links, sending for approval; the director approves, returns, archives.

Progress (`kb_progress`): per person and version — where they stopped, how much they watched, when they finished (≥ 90 %).
The journal (`kb_journal`) keeps every publication and change. Every table is replicated like the stock (replica.TABLES).

3.33 kept a video as a document «Видео» of one card: `migrate` makes each of them a published lesson linked to its card (the
same ids on every computer, so two computers make the same rows).
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime

CATEGORIES = {"equipment": "Оборудование", "instrument": "Инструменты", "material": "Материалы", "general": "Общее"}
TOPICS = ["Ежедневный уход", "Эксплуатация", "Неисправности", "Обслуживание", "Стерилизация", "Применение", "Дозирование",
          "Хранение", "Безопасность"]
SOURCES = {"clinic": "Снято в клинике", "vendor": "Видео производителя", "other": "Другое"}
STATUS = {"draft": "Черновик", "review": "На проверке", "published": "Опубликовано", "archived": "Архив"}
V_STATUS = {"draft": "Черновик", "review": "На проверке", "published": "Опубликована", "old": "Прежняя версия"}
LINK_KINDS = {"material": "Материал", "equipment": "Карточка", "model": "Модель"}
ACTIONS = {"create": "Создан урок", "propose": "Предложено видео", "edit": "Изменён урок", "version": "Новая версия",
           "video": "Загружено видео", "pdf": "Добавлен PDF", "pdf_del": "Убран PDF", "subs": "Субтитры", "send": "Отправлено на утверждение",
           "approve": "Утверждено и опубликовано", "return": "Возвращено на доработку", "archive": "В архиве", "restore": "Возвращено из архива",
           "link": "Привязан к карточке", "unlink": "Отвязан от карточки", "outside": "Вне клиники", "delete": "Урок удалён",
           "migrate": "Перенесено из видео карточки"}
FINISH_PCT = 90           # watched this much — «изучено»
MIGRATED_BY = "Перенесено из 3.33"
SCHEMA = """
CREATE TABLE IF NOT EXISTS kb_lessons(
    id TEXT PRIMARY KEY, number TEXT, title TEXT, description TEXT, category TEXT, topic TEXT, model TEXT, source TEXT,
    author TEXT, author_login TEXT, positions TEXT, status TEXT, outside INTEGER DEFAULT 0, pub_version TEXT, last_version TEXT,
    created_by TEXT, created_at TEXT, updated_at TEXT, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS kb_versions(
    id TEXT PRIMARY KEY, lesson_id TEXT, n INTEGER, status TEXT, video_file_id TEXT, media TEXT, pdfs TEXT, subs TEXT,
    subs_state TEXT, note TEXT, made_by TEXT, made_login TEXT, made_at TEXT, sent_by TEXT, sent_at TEXT, approved_by TEXT,
    approved_at TEXT, return_note TEXT, updated_at TEXT, deleted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_kbv_lesson ON kb_versions(lesson_id);
CREATE TABLE IF NOT EXISTS kb_links(
    id TEXT PRIMARY KEY, lesson_id TEXT, kind TEXT, target TEXT, created_by TEXT, created_at TEXT, deleted INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_kbl_lesson ON kb_links(lesson_id);
CREATE INDEX IF NOT EXISTS ix_kbl_target ON kb_links(kind, target);
CREATE TABLE IF NOT EXISTS kb_progress(
    id TEXT PRIMARY KEY, login TEXT, lesson_id TEXT, version_id TEXT, pos REAL, dur REAL, pct INTEGER, finished_at TEXT,
    updated_at TEXT);
CREATE INDEX IF NOT EXISTS ix_kbp_login ON kb_progress(login);
CREATE TABLE IF NOT EXISTS kb_journal(
    id TEXT PRIMARY KEY, lesson_id TEXT, version_id TEXT, action TEXT, note TEXT, who TEXT, at TEXT);
CREATE INDEX IF NOT EXISTS ix_kbj_lesson ON kb_journal(lesson_id);
"""


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _clean(s, n=200):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _text(s, n=2000):
    return "\n".join(_clean(x, n) for x in str(s or "").replace("\r", "").split("\n")).strip()[:n]


def _jl(v, default):
    try:
        x = json.loads(v or "null")
    except (TypeError, ValueError):
        return default
    return x if isinstance(x, type(default)) else default


def _dj(x) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def _key(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().replace("ё", "е")).strip()


def dur_text(sec) -> str:
    try:
        s = int(round(float(sec or 0)))
    except (TypeError, ValueError):
        return ""
    return f"{s // 60}:{s % 60:02d}" if s else ""


class Me:
    """The person acting: login, name, their rights, the base role and the title of their position."""

    def __init__(self, login="", name="", perms=(), role="director", base="director", position=""):
        self.login, self.name, self.perms = str(login or ""), str(name or ""), set(perms or ())
        self.role, self.base, self.position = str(role or ""), str(base or ""), _clean(position, 120)

    @property
    def director(self) -> bool:
        return self.role == "director"

    def has(self, *perms) -> bool:
        return self.director or bool(self.perms & set(perms))


class Knowledge:
    def __init__(self, db, files=None):
        self.db, self.files = db, files
        with db._lock:
            db.conn.executescript(SCHEMA)
            db.conn.commit()
        try:
            self.migrate()
        except Exception:  # noqa: BLE001 — a card's video that cannot move yet is tried again at the next start
            import logging  # noqa: PLC0415
            logging.getLogger("knowledge").exception("migrate")

    # -------------------------------------------------------------------------------------------------- the rights --
    def can_view(self, me: Me) -> bool:
        return me.has("kb_view", "kb_propose", "kb_edit", "kb_manage")

    def can_edit(self, me: Me, l: dict) -> bool:
        """Edit the lesson (its fields, a new version, files): the director and «загрузка и привязка» — any; «готовить уроки» —
        one's own, and an administrator also the lessons meant for their position; «предложить видео» — one's own proposal
        while it waits. An archived lesson only the director and the manager touch."""
        if me.has("kb_manage"):
            return True
        if l.get("status") == "archived":
            return False
        own = bool(me.login) and l.get("author_login") == me.login
        if "kb_edit" in me.perms:
            if own:
                return True
            if me.base == "admin" and me.position and me.position in _jl(l.get("positions"), []):
                return True
            return False
        return own and "kb_propose" in me.perms and l.get("status") == "review" and not l.get("pub_version")

    def _need_view(self, me):
        if not self.can_view(me):
            raise ValueError("Нет доступа к базе знаний")

    def _lesson(self, lid, live=True) -> dict:
        l = self.db.one("SELECT * FROM kb_lessons WHERE id=?", (str(lid or ""),))
        if not l or (live and int(l.get("deleted") or 0)):
            raise ValueError("Урок не найден")
        return l

    def _version(self, vid) -> dict:
        v = self.db.one("SELECT * FROM kb_versions WHERE id=? AND COALESCE(deleted,0)=0", (str(vid or ""),))
        if not v:
            raise ValueError("Версия урока не найдена")
        return v

    def _need_edit(self, me, l):
        if not self.can_edit(me, l):
            raise ValueError("Этот урок может менять его автор, управляющий или директор")

    # ------------------------------------------------------------------------------------------------- the helpers --
    def _log(self, c, lid, action, note="", who="", vid=""):
        c.execute("INSERT INTO kb_journal(id, lesson_id, version_id, action, note, who, at) VALUES(?,?,?,?,?,?,?)",
                  ("KJ-" + uuid.uuid4().hex[:14], lid, vid or "", action, _clean(note, 300), who or "", _now()))

    def _next_number(self) -> str:
        nums = [int(m[1]) for r in self.db.q("SELECT number FROM kb_lessons WHERE COALESCE(number,'')<>''")
                if (m := re.match(r"^УР-(\d+)$", str(r["number"] or "").strip()))]
        return f"УР-{max(nums, default=0) + 1:04d}"

    def _cur(self, l) -> dict | None:
        """The version a viewer sees: the published one (None — nothing published yet)."""
        return self.db.one("SELECT * FROM kb_versions WHERE id=? AND COALESCE(deleted,0)=0", (l.get("pub_version") or "",)) \
            if l.get("pub_version") else None

    def _work(self, l) -> dict | None:
        """The version being prepared: the newest one that is not published yet (a draft or one waiting for the director)."""
        v = self.db.one("SELECT * FROM kb_versions WHERE id=? AND COALESCE(deleted,0)=0", (l.get("last_version") or "",))
        return v if v and v["status"] in ("draft", "review") else None

    def _set_status(self, c, lid):
        l = c.execute("SELECT status, pub_version, last_version FROM kb_lessons WHERE id=?", (lid,)).fetchone()
        if not l or l[0] == "archived":
            return
        if l[1]:
            st = "published"
        else:
            v = c.execute("SELECT status FROM kb_versions WHERE id=?", (l[2] or "",)).fetchone()
            st = "review" if v and v[0] == "review" else "draft"
        c.execute("UPDATE kb_lessons SET status=?, updated_at=? WHERE id=?", (st, _now(), lid))

    def _fields(self, f, l=None) -> dict:
        l = l or {}
        title = _clean(f.get("title", l.get("title")), 200)
        if not title:
            raise ValueError("Напишите название урока")
        cat = str(f.get("category", l.get("category")) or "general")
        if cat not in CATEGORIES:
            raise ValueError("Неизвестная категория урока")
        src = str(f.get("source", l.get("source")) or "clinic")
        if src not in SOURCES:
            src = "other"
        pos = f.get("positions", _jl(l.get("positions"), []))
        if isinstance(pos, str):
            pos = [p for p in (x.strip() for x in pos.split(",")) if p]
        pos = sorted({_clean(p, 80) for p in (pos or []) if _clean(p, 80)})[:20]
        return {"title": title, "description": _text(f.get("description", l.get("description")), 2000), "category": cat,
                "topic": _clean(f.get("topic", l.get("topic")), 80), "model": _clean(f.get("model", l.get("model")), 120),
                "source": src, "author": _clean(f.get("author", l.get("author")), 160), "positions": _dj(pos)}

    # --------------------------------------------------------------------------------------------- create and edit --
    def create(self, me: Me, f: dict, links=()) -> dict:
        """A new lesson with its first version: a draft («готовить уроки», the manager, the director) or, for «предложить
        видео» only, straight to «на проверке». `links` [(kind, target)] — the card it was made from."""
        if not me.has("kb_propose", "kb_edit", "kb_manage"):
            raise ValueError("Нет права добавлять уроки")
        d = self._fields(f)
        propose = not me.has("kb_edit", "kb_manage")
        if not d["author"]:
            d["author"] = me.name
        if propose:  # a nurse names no one else, and her proposal is meant for her own position by default
            d["author"] = me.name
        lid, vid, now = "KL-" + uuid.uuid4().hex[:12], "KV-" + uuid.uuid4().hex[:12], _now()
        st = "review" if propose else "draft"
        with self.db.tx() as c:
            c.execute("""INSERT INTO kb_lessons(id, number, title, description, category, topic, model, source, author, author_login,
                         positions, status, outside, pub_version, last_version, created_by, created_at, updated_at, deleted)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                      (lid, self._next_number(), d["title"], d["description"], d["category"], d["topic"], d["model"], d["source"],
                       d["author"], me.login, d["positions"], st, 0, "", vid, me.name, now, now))
            c.execute("""INSERT INTO kb_versions(id, lesson_id, n, status, video_file_id, media, pdfs, subs, subs_state, note, made_by,
                         made_login, made_at, sent_by, sent_at, updated_at, deleted) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                      (vid, lid, 1, st, "", "{}", "[]", "", "", _clean(f.get("note") or "Первая версия", 300), me.name, me.login, now,
                       me.name if propose else "", now if propose else "", now))
            self._log(c, lid, "propose" if propose else "create", d["title"], me.name, vid)
            for kind, target in links or ():
                self._link(c, lid, kind, target, me.name)
        return {"id": lid, "version": vid, "status": st}

    def save(self, me: Me, lid, f: dict) -> dict:
        """The lesson's fields (not its files): its title, description, category, model, topic, source, author, for whom."""
        l = self._lesson(lid)
        self._need_edit(me, l)
        d = self._fields(f, l)
        if not me.has("kb_edit", "kb_manage"):
            d["author"] = l.get("author") or me.name
        changed = [k for k in d if str(d[k] or "") != str(l.get(k) or "")]
        if changed:
            with self.db.tx() as c:
                c.execute(f"UPDATE kb_lessons SET {', '.join(k + '=?' for k in d)}, updated_at=? WHERE id=?", (*d.values(), _now(), l["id"]))
                self._log(c, l["id"], "edit", ", ".join(changed), me.name)
        return self.lesson(me, l["id"])

    def version_new(self, me: Me, lid, note="") -> dict:
        """A new version of a published lesson: a draft that starts as a copy of the published one (its video, PDFs and
        subtitles); the viewers keep the published version until the director approves the new one."""
        l = self._lesson(lid)
        self._need_edit(me, l)
        if self._work(l):
            raise ValueError("У урока уже есть версия в работе — допишите её")
        cur = self._cur(l)
        if not cur:
            raise ValueError("Урок ещё не опубликован — меняйте его черновик")
        n = int((self.db.one("SELECT MAX(n) AS n FROM kb_versions WHERE lesson_id=?", (l["id"],)) or {}).get("n") or 0) + 1
        vid, now = "KV-" + uuid.uuid4().hex[:12], _now()
        with self.db.tx() as c:
            c.execute("""INSERT INTO kb_versions(id, lesson_id, n, status, video_file_id, media, pdfs, subs, subs_state, note, made_by,
                         made_login, made_at, updated_at, deleted) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                      (vid, l["id"], n, "draft", cur.get("video_file_id") or "", cur.get("media") or "{}", cur.get("pdfs") or "[]",
                       cur.get("subs") or "", cur.get("subs_state") or "", _clean(note, 300) or f"Версия {n}", me.name, me.login, now, now))
            c.execute("UPDATE kb_lessons SET last_version=?, updated_at=? WHERE id=?", (vid, now, l["id"]))
            self._log(c, l["id"], "version", f"Версия {n}", me.name, vid)
        return self.lesson(me, l["id"])

    def _editable_version(self, me, vid) -> tuple[dict, dict]:
        v = self._version(vid)
        l = self._lesson(v["lesson_id"])
        self._need_edit(me, l)
        if v["status"] not in ("draft", "review") or (v["status"] == "review" and not me.has("kb_manage")
                                                         and l.get("pub_version")):
            raise ValueError("Опубликованную версию не меняют — сделайте новую версию урока")
        return v, l

    def set_video(self, me: Me, vid, file_id, media_json="{}") -> dict:
        v, l = self._editable_version(me, vid)
        with self.db.tx() as c:
            c.execute("UPDATE kb_versions SET video_file_id=?, media=?, subs='', subs_state='', updated_at=? WHERE id=?",
                      (str(file_id or ""), media_json or "{}", _now(), v["id"]))
            self._log(c, l["id"], "video", "", me.name, v["id"])
        return {"lesson": l["id"], "version": v["id"]}

    def pdf_add(self, me: Me, vid, file_id, title, pages=0, size=0) -> dict:
        v, l = self._editable_version(me, vid)
        pdfs = _jl(v.get("pdfs"), [])
        if any(p.get("file_id") == file_id for p in pdfs):
            return self.lesson(me, l["id"])
        pdfs.append({"file_id": str(file_id), "title": _clean(title, 200) or "Инструкция", "pages": int(pages or 0), "size": int(size or 0)})
        with self.db.tx() as c:
            c.execute("UPDATE kb_versions SET pdfs=?, updated_at=? WHERE id=?", (_dj(pdfs), _now(), v["id"]))
            self._log(c, l["id"], "pdf", _clean(title, 200), me.name, v["id"])
        return self.lesson(me, l["id"])

    def pdf_remove(self, me: Me, vid, file_id) -> dict:
        v, l = self._editable_version(me, vid)
        pdfs = _jl(v.get("pdfs"), [])
        keep = [p for p in pdfs if p.get("file_id") != file_id]
        if len(keep) != len(pdfs):
            with self.db.tx() as c:
                c.execute("UPDATE kb_versions SET pdfs=?, updated_at=? WHERE id=?", (_dj(keep), _now(), v["id"]))
                self._log(c, l["id"], "pdf_del", "", me.name, v["id"])
        return self.lesson(me, l["id"])

    def subs_set(self, me: Me | None, vid, vtt, state="edited") -> dict:
        """The subtitles of a version (WebVTT). `me` None — speech.py made them (state «auto»)."""
        v = self._version(vid)
        l = self._lesson(v["lesson_id"])
        if me is not None:
            self._need_edit(me, l)
        text = normalize_vtt(vtt)
        with self.db.tx() as c:
            c.execute("UPDATE kb_versions SET subs=?, subs_state=?, updated_at=? WHERE id=?", (text, state, _now(), v["id"]))
            self._log(c, l["id"], "subs", {"auto": "сделаны автоматически", "edited": "исправлены"}.get(state, state),
                      me.name if me else "", v["id"])
        return {"lesson": l["id"], "version": v["id"], "phrases": vtt_count(text)}

    def subs_state(self, vid, state):
        with self.db.tx() as c:
            c.execute("UPDATE kb_versions SET subs_state=? WHERE id=?", (state, str(vid or "")))

    # ----------------------------------------------------------------------------------------------- the workflow --
    def send(self, me: Me, lid) -> dict:
        """«Отправить на утверждение»: the draft waits for the director."""
        l = self._lesson(lid)
        self._need_edit(me, l)
        if not me.has("kb_edit", "kb_manage"):
            raise ValueError("Нет права отправлять уроки на утверждение")
        v = self._work(l)
        if not v or v["status"] != "draft":
            raise ValueError("Нечего отправлять: у урока нет черновика")
        if not v.get("video_file_id") and not _jl(v.get("pdfs"), []):
            raise ValueError("Добавьте видео или PDF, затем отправляйте на утверждение")
        with self.db.tx() as c:
            c.execute("UPDATE kb_versions SET status='review', sent_by=?, sent_at=?, return_note='', updated_at=? WHERE id=?",
                      (me.name, _now(), _now(), v["id"]))
            self._log(c, l["id"], "send", f"Версия {v['n']}", me.name, v["id"])
            self._set_status(c, l["id"])
        return self.lesson(me, l["id"])

    def approve(self, me: Me, lid) -> dict:
        """«Утвердить и опубликовать» — the director only: the version waiting becomes the one every linked card shows."""
        if not me.director:
            raise ValueError("Утверждает и публикует уроки только директор")
        l = self._lesson(lid)
        v = self._work(l)
        if not v or v["status"] not in ("review", "draft"):
            raise ValueError("Нет версии, которая ждёт утверждения")
        if not v.get("video_file_id") and not _jl(v.get("pdfs"), []):
            raise ValueError("В версии нет ни видео, ни PDF")
        now = _now()
        with self.db.tx() as c:
            if l.get("pub_version"):
                c.execute("UPDATE kb_versions SET status='old', updated_at=? WHERE id=?", (now, l["pub_version"]))
            c.execute("UPDATE kb_versions SET status='published', approved_by=?, approved_at=?, sent_by=COALESCE(NULLIF(sent_by,''), ?), "
                      "sent_at=COALESCE(NULLIF(sent_at,''), ?), updated_at=? WHERE id=?", (me.name, now, me.name, now, now, v["id"]))
            c.execute("UPDATE kb_lessons SET pub_version=?, status='published', updated_at=? WHERE id=?", (v["id"], now, l["id"]))
            self._log(c, l["id"], "approve", f"Версия {v['n']}", me.name, v["id"])
        return self.lesson(me, l["id"])

    def return_back(self, me: Me, lid, note="") -> dict:
        """«Вернуть на доработку»: the director or the manager; the version is a draft again, with the reason."""
        if not me.has("kb_manage"):
            raise ValueError("Вернуть урок на доработку может директор или управляющий")
        l = self._lesson(lid)
        v = self._work(l)
        if not v or v["status"] != "review":
            raise ValueError("Урок не ждёт утверждения")
        with self.db.tx() as c:
            c.execute("UPDATE kb_versions SET status='draft', return_note=?, updated_at=? WHERE id=?", (_clean(note, 300), _now(), v["id"]))
            self._log(c, l["id"], "return", _clean(note, 300), me.name, v["id"])
            self._set_status(c, l["id"])
        return self.lesson(me, l["id"])

    def archive(self, me: Me, lid, on=True) -> dict:
        if not me.has("kb_manage"):
            raise ValueError("Убрать урок в архив может директор или управляющий")
        l = self._lesson(lid)
        with self.db.tx() as c:
            if on:
                c.execute("UPDATE kb_lessons SET status='archived', outside=0, updated_at=? WHERE id=?", (_now(), l["id"]))
            else:
                c.execute("UPDATE kb_lessons SET status='', updated_at=? WHERE id=?", (_now(), l["id"]))
                self._set_status(c, l["id"])
            self._log(c, l["id"], "archive" if on else "restore", "", me.name)
        return self.lesson(me, l["id"])

    def delete(self, me: Me, lid) -> bool:
        """A draft nobody saw (never published) is deleted by its author or the manager; a published lesson goes to the archive."""
        l = self._lesson(lid)
        self._need_edit(me, l)
        if l.get("pub_version"):
            raise ValueError("Опубликованный урок не удаляют — уберите его в архив")
        with self.db.tx() as c:
            c.execute("UPDATE kb_lessons SET deleted=1, outside=0, updated_at=? WHERE id=?", (_now(), l["id"]))
            c.execute("UPDATE kb_links SET deleted=1 WHERE lesson_id=?", (l["id"],))
            self._log(c, l["id"], "delete", l["title"], me.name)
        return True

    def outside_set(self, me: Me, lid, on: bool, fits=None) -> dict:
        """«Доступно вне клиники»: its 480 px copy goes to the cloud (stock_cloud). `fits(lesson)` → None or why it cannot."""
        if not me.has("kb_manage"):
            raise ValueError("Открыть урок вне клиники может директор или управляющий")
        l = self._lesson(lid)
        if on and l.get("status") == "archived":
            raise ValueError("Урок в архиве — сначала верните его")
        if on and fits is not None:
            why = fits(l)
            if why:
                raise ValueError(why)
        with self.db.tx() as c:
            c.execute("UPDATE kb_lessons SET outside=?, updated_at=? WHERE id=?", (1 if on else 0, _now(), l["id"]))
            self._log(c, l["id"], "outside", "включено" if on else "выключено", me.name)
        return self.lesson(me, l["id"])

    # ------------------------------------------------------------------------------------------------------ links --
    def _link(self, c, lid, kind, target, who):
        if kind not in LINK_KINDS:
            raise ValueError("Неизвестная привязка")
        target = _clean(target, 160) if kind == "model" else str(target or "")
        if not target:
            raise ValueError("Выберите, к чему привязать урок")
        k = _key(target) if kind == "model" else target
        for r in c.execute("SELECT id, kind, target, deleted FROM kb_links WHERE lesson_id=? AND kind=?", (lid, kind)).fetchall():
            if (_key(r[2]) if kind == "model" else r[2]) == k:
                if r[3]:
                    c.execute("UPDATE kb_links SET deleted=0 WHERE id=?", (r[0],))
                return r[0]
        lk = "KK-" + uuid.uuid4().hex[:12]
        c.execute("INSERT INTO kb_links(id, lesson_id, kind, target, created_by, created_at, deleted) VALUES(?,?,?,?,?,?,0)",
                  (lk, lid, kind, target, who, _now()))
        self._log(c, lid, "link", self._link_title({"kind": kind, "target": target}), who)
        return lk

    def link_add(self, me: Me, lid, kind, target) -> dict:
        l = self._lesson(lid)
        if not (me.has("kb_manage") or self.can_edit(me, l)):
            raise ValueError("Привязывать уроки к карточкам может управляющий или директор")
        if kind == "material" and not self.db.one("SELECT 1 AS x FROM materials WHERE id=?", (str(target or ""),)):
            raise ValueError("Материал не найден")
        if kind == "equipment" and not self.db.one("SELECT 1 AS x FROM equipment WHERE id=?", (str(target or ""),)):
            raise ValueError("Карточка не найдена")
        with self.db.tx() as c:
            self._link(c, l["id"], kind, target, me.name)
        return self.lesson(me, l["id"])

    def link_remove(self, me: Me, link_id) -> dict:
        r = self.db.one("SELECT * FROM kb_links WHERE id=? AND deleted=0", (str(link_id or ""),))
        if not r:
            raise ValueError("Привязка не найдена")
        l = self._lesson(r["lesson_id"])
        if not (me.has("kb_manage") or self.can_edit(me, l)):
            raise ValueError("Отвязывать уроки может управляющий или директор")
        with self.db.tx() as c:
            c.execute("UPDATE kb_links SET deleted=1 WHERE id=?", (r["id"],))
            self._log(c, l["id"], "unlink", self._link_title(r), me.name)
        return self.lesson(me, l["id"])

    def _link_title(self, r) -> str:
        if r["kind"] == "model":
            return f"Модель «{r['target']}»"
        if r["kind"] == "material":
            m = self.db.one("SELECT name, number FROM materials WHERE id=?", (r["target"],))
            return f"{m['name']}" + (f" · {m['number']}" if m and m.get("number") else "") if m else "Материал убран"
        e = self.db.one("SELECT name, inv_number FROM equipment WHERE id=?", (r["target"],))
        return f"{e['name']}" + (f" ({e['inv_number']})" if e.get("inv_number") else "") if e else "Карточка убрана"

    def _links_of(self, lids) -> dict:
        out: dict = {}
        if not lids:
            return out
        q = ",".join("?" * len(lids))
        for r in self.db.q(f"SELECT * FROM kb_links WHERE deleted=0 AND lesson_id IN ({q}) ORDER BY created_at", tuple(lids)):
            out.setdefault(r["lesson_id"], []).append(r)
        return out

    def _model_units(self) -> dict:
        """{model key: [equipment rows in use]} — «Модель «Автоклав 23 л»: 1 шт в клинике»."""
        out: dict = {}
        for e in self.db.q("SELECT id, name, inv_number, model, section FROM equipment WHERE status<>'written_off' AND COALESCE(model,'')<>''"):
            out.setdefault(_key(e["model"]), []).append(e)
        return out

    def _link_view(self, r, units) -> dict:
        d = {"id": r["id"], "kind": r["kind"], "kind_title": LINK_KINDS.get(r["kind"], ""), "target": r["target"],
             "title": self._link_title(r)}
        if r["kind"] == "model":
            n = len(units.get(_key(r["target"]), []))
            d["sub"] = f"Все единицы этой модели: сейчас {n}" if n else "В клинике пока нет — урок появится в карточке, когда такой предмет добавят"
            d["count"] = n
        elif r["kind"] == "equipment":
            e = self.db.one("SELECT section FROM equipment WHERE id=?", (r["target"],)) or {}
            d["kind_title"] = {"instrument": "Инструмент", "set": "Набор"}.get(e.get("section") or "", "Оборудование")
            d["owner"] = "equipment"
        else:
            d["owner"] = "material"
        return d

    # ------------------------------------------------------------------------------------------------- the reading --
    def _thumbs(self, fids) -> dict:
        if not self.files or not fids:
            return {}
        try:
            return self.files.stock_thumbs([f for f in fids if f])
        except Exception:  # noqa: BLE001
            return {}

    def _here(self, fid) -> bool:
        try:
            return bool(fid and self.files and self.files.stock_file_path(fid))
        except Exception:  # noqa: BLE001
            return False

    def _vview(self, v, thumbs=None) -> dict:
        if not v:
            return {}
        m = _jl(v.get("media"), {})
        fid = v.get("video_file_id") or ""
        return {"id": v["id"], "n": v["n"], "status": v["status"], "status_title": V_STATUS.get(v["status"], ""),
                "video": fid, "dur": m.get("dur") or 0, "dur_text": dur_text(m.get("dur")), "size": m.get("size") or 0,
                "w": m.get("w"), "h": m.get("h"), "pdfs": _jl(v.get("pdfs"), []), "subs": bool(v.get("subs")),
                "subs_state": v.get("subs_state") or "", "phrases": vtt_count(v.get("subs") or ""), "note": v.get("note") or "",
                "made_by": v.get("made_by") or "", "made_at": v.get("made_at") or "", "sent_by": v.get("sent_by") or "",
                "sent_at": v.get("sent_at") or "", "approved_by": v.get("approved_by") or "", "approved_at": v.get("approved_at") or "",
                "return_note": v.get("return_note") or "", "thumb": (thumbs or {}).get(fid), "here": self._here(fid)}

    def _row(self, l, me, versions, links, units, thumbs, prog) -> dict:
        cur = versions.get(l.get("pub_version") or "")
        work = versions.get(l.get("last_version") or "")
        work = work if work and work["status"] in ("draft", "review") else None
        show = cur or work or {}
        r = {k: l.get(k) for k in ("id", "number", "title", "description", "category", "topic", "model", "source", "author", "status")}
        r.update({"category_title": CATEGORIES.get(l["category"], ""), "source_title": SOURCES.get(l.get("source") or "", ""),
                  "status_title": STATUS.get(l["status"], ""), "positions": _jl(l.get("positions"), []), "outside": bool(l.get("outside")),
                  "cur": self._vview(cur, thumbs) if cur else None, "work": self._vview(work, thumbs) if work else None,
                  "links": [self._link_view(x, units) for x in links.get(l["id"], [])], "can_edit": self.can_edit(me, l),
                  "updated_at": l.get("updated_at") or ""})
        sv = self._vview(show, thumbs) if show else {}
        r.update({"thumb": sv.get("thumb"), "dur": sv.get("dur") or 0, "dur_text": sv.get("dur_text") or "", "pdf": bool(sv.get("pdfs")),
                  "subs": bool(sv.get("subs")), "n": sv.get("n") or 1})
        p = prog.get(cur["id"]) if cur else None
        r["progress"] = _pview(p)
        return r

    def library(self, me: Me, q="", category="", model="", topic="", position="", status="") -> dict:
        """«База знаний»: the lessons with filters; drafts and lessons waiting are seen by the ones who prepare lessons."""
        self._need_view(me)
        rows = self.db.q("SELECT * FROM kb_lessons WHERE COALESCE(deleted,0)=0 ORDER BY number")
        editor = me.has("kb_edit", "kb_manage", "kb_propose")
        rows = [l for l in rows if l["status"] == "published" or me.has("kb_manage")
                or (editor and self.can_edit(me, l)) or (l["status"] == "archived" and me.has("kb_manage"))]
        ids = [l["id"] for l in rows]
        versions = self._versions_of(ids)
        links = self._links_of(ids)
        units = self._model_units()
        thumbs = self._thumbs([v.get("video_file_id") for v in versions.values()])
        prog = self._progress_of(me.login)
        all_rows = [self._row(l, me, versions, links, units, thumbs, prog) for l in rows]
        facets = {"categories": CATEGORIES, "topics": sorted({r["topic"] for r in all_rows if r["topic"]} | set(TOPICS)),
                  "models": sorted({r["model"] for r in all_rows if r["model"]} | {x["target"] for r in all_rows for x in r["links"] if x["kind"] == "model"}),
                  "positions": sorted({p for r in all_rows for p in r["positions"]}), "statuses": STATUS}
        qk = _key(q)
        out = []
        for r in all_rows:
            if category and r["category"] != category:
                continue
            if topic and r["topic"] != topic:
                continue
            if model and _key(model) not in {_key(r["model"])} | {_key(x["target"]) for x in r["links"] if x["kind"] == "model"}:
                continue
            if position and position not in r["positions"]:
                continue
            if status == "review":
                if not (r["status"] == "review" or (r["work"] and r["work"]["status"] == "review")):
                    continue
            elif status and r["status"] != status:
                continue
            if qk:
                subs = _vtt_text((versions.get(r["cur"]["id"]) or {}).get("subs") or "") if r["cur"] else ""
                hay = _key(" ".join([r["number"] or "", r["title"], r["description"] or "", r["topic"] or "", r["model"] or "",
                                     " ".join(x["title"] for x in r["links"]), subs]))
                if qk not in hay:
                    continue
            out.append(r)
        counts = {"published": sum(r["status"] == "published" for r in all_rows), "draft": sum(r["status"] == "draft" for r in all_rows),
                  "review": sum(1 for r in all_rows if r["status"] == "review" or (r["work"] and r["work"]["status"] == "review")),
                  "archived": sum(r["status"] == "archived" for r in all_rows), "all": len(all_rows)}
        return {"rows": out, "counts": counts, "facets": facets, "can_add": me.has("kb_propose", "kb_edit", "kb_manage"),
                "can_manage": me.has("kb_manage"), "director": me.director, "propose_only": not me.has("kb_edit", "kb_manage")}

    def _versions_of(self, lids) -> dict:
        if not lids:
            return {}
        q = ",".join("?" * len(lids))
        return {v["id"]: v for v in self.db.q(f"SELECT * FROM kb_versions WHERE COALESCE(deleted,0)=0 AND lesson_id IN ({q})", tuple(lids))}

    def lesson(self, me: Me, lid) -> dict:
        """The lesson's page: its fields, the version shown and the one prepared, the history, the links, the journal."""
        self._need_view(me)
        l = self._lesson(lid)
        if l["status"] != "published" and not (me.has("kb_manage") or self.can_edit(me, l)):
            raise ValueError("Урок ещё не опубликован")
        vers = self.db.q("SELECT * FROM kb_versions WHERE lesson_id=? AND COALESCE(deleted,0)=0 ORDER BY n DESC", (l["id"],))
        vmap = {v["id"]: v for v in vers}
        thumbs = self._thumbs([v.get("video_file_id") for v in vers])
        units = self._model_units()
        r = self._row(l, me, vmap, self._links_of([l["id"]]), units, thumbs, self._progress_of(me.login))
        r["versions"] = [self._vview(v, thumbs) for v in vers] if (me.has("kb_manage") or self.can_edit(me, l)) else \
            [self._vview(v, thumbs) for v in vers if v["status"] in ("published", "old")]
        r["journal"] = self.db.q("SELECT action, note, who, at, version_id FROM kb_journal WHERE lesson_id=? ORDER BY at DESC LIMIT 50", (l["id"],))
        for j in r["journal"]:
            j["title"] = ACTIONS.get(j["action"], j["action"])
        r["can_approve"] = me.director and bool(r["work"]) and r["work"]["status"] in ("review", "draft")
        r["can_return"] = me.has("kb_manage") and bool(r["work"]) and r["work"]["status"] == "review"
        r["can_send"] = r["can_edit"] and me.has("kb_edit", "kb_manage") and bool(r["work"]) and r["work"]["status"] == "draft"
        r["can_manage"] = me.has("kb_manage")
        r["director"] = me.director
        r["viewers"] = self.db.one("SELECT COUNT(*) AS n FROM kb_progress WHERE lesson_id=? AND pct>0", (l["id"],))["n"]
        return r

    def for_card(self, me: Me, owner, oid) -> dict:
        """The tab «Обучение и инструкции» of a card: the published lessons linked to it — to the card itself or to its model
        (equipment; instruments and sets are equipment rows) — with one's own progress. A draft is shown to its editors."""
        self._need_view(me)
        oid = str(oid or "")
        if owner == "material":
            lids = {r["lesson_id"] for r in self.db.q("SELECT lesson_id FROM kb_links WHERE deleted=0 AND kind='material' AND target=?", (oid,))}
            model = ""
        else:
            e = self.db.one("SELECT model FROM equipment WHERE id=?", (oid,)) or {}
            model = _clean(e.get("model"), 160)
            lids = {r["lesson_id"] for r in self.db.q("SELECT lesson_id FROM kb_links WHERE deleted=0 AND kind='equipment' AND target=?", (oid,))}
            if model:
                lids |= {r["lesson_id"] for r in self.db.q("SELECT lesson_id, target FROM kb_links WHERE deleted=0 AND kind='model'")
                         if _key(r["target"]) == _key(model)}
        ls = [l for l in (self.db.one("SELECT * FROM kb_lessons WHERE id=? AND COALESCE(deleted,0)=0", (x,)) for x in lids) if l]
        ls = [l for l in ls if l["status"] == "published" or (l["status"] != "archived" and self.can_edit(me, l))]
        ids = [l["id"] for l in ls]
        versions = self._versions_of(ids)
        thumbs = self._thumbs([v.get("video_file_id") for v in versions.values()])
        prog = self._progress_of(me.login)
        rows = [self._row(l, me, versions, self._links_of(ids), self._model_units(), thumbs, prog) for l in ls]
        rows.sort(key=lambda r: (0 if r["status"] == "published" else 1, r["number"] or ""))
        pub = [r for r in rows if r["status"] == "published"]
        done = sum(1 for r in pub if r["progress"]["done"])
        nxt = next((r for r in pub if r["progress"]["pct"] and not r["progress"]["done"]), None) or \
            next((r for r in pub if not r["progress"]["done"]), None)
        return {"rows": rows, "model": model, "count": len(pub), "done": done, "next": nxt["id"] if nxt else "",
                "pct": round(sum(min(100, r["progress"]["pct"]) for r in pub) / len(pub)) if pub else 0,
                "can_add": me.has("kb_propose", "kb_edit", "kb_manage")}

    def card_counts(self) -> dict:
        """{("equipment"|"material", id): published lessons} — the badges «Обучение и инструкции 3»."""
        pub = {r["id"] for r in self.db.q("SELECT id FROM kb_lessons WHERE status='published' AND COALESCE(deleted,0)=0")}
        out: dict = {}
        units = self._model_units()
        for r in self.db.q("SELECT lesson_id, kind, target FROM kb_links WHERE deleted=0"):
            if r["lesson_id"] not in pub:
                continue
            if r["kind"] == "model":
                for e in units.get(_key(r["target"]), []):
                    out.setdefault(("equipment", e["id"]), set()).add(r["lesson_id"])
            else:
                out.setdefault(("material" if r["kind"] == "material" else "equipment", r["target"]), set()).add(r["lesson_id"])
        return {k: len(v) for k, v in out.items()}

    def play(self, me: Me, lid, vid="") -> dict:
        """What the player needs: the version (published for a viewer, any for its editors), where one stopped."""
        self._need_view(me)
        l = self._lesson(lid)
        v = self._version(vid) if vid else self._cur(l)
        if not v or v["lesson_id"] != l["id"]:
            raise ValueError("У урока ещё нет опубликованной версии")
        if v["status"] not in ("published", "old") and not (me.has("kb_manage") or self.can_edit(me, l)):
            raise ValueError("Эта версия урока ещё не опубликована")
        p = self.db.one("SELECT * FROM kb_progress WHERE id=?", (f"{me.login}:{v['id']}",)) if me.login else None
        out = self._vview(v, self._thumbs([v.get("video_file_id")]))
        out.update({"lesson": l["id"], "title": l["title"], "description": l.get("description") or "", "number": l.get("number") or "",
                    "progress": _pview(p)})
        return out

    # ---------------------------------------------------------------------------------------------------- progress --
    def _progress_of(self, login) -> dict:
        if not login:
            return {}
        return {p["version_id"]: p for p in self.db.q("SELECT * FROM kb_progress WHERE login=?", (login,))}

    def progress_save(self, me: Me, vid, pos, dur=0, ended=False) -> dict:
        """Where one stopped (every few seconds and on a pause): a later position never goes back, «изучено» at 90 %."""
        self._need_view(me)
        if not me.login:
            return _pview(None)
        v = self._version(vid)
        try:
            pos, dur = max(0.0, float(pos or 0)), max(0.0, float(dur or 0) or float(_jl(v.get("media"), {}).get("dur") or 0))
        except (TypeError, ValueError):
            raise ValueError("Неверная позиция видео") from None
        pct = 100 if ended else (min(100, int(pos * 100 / dur)) if dur else 0)
        pid = f"{me.login}:{v['id']}"
        old = self.db.one("SELECT * FROM kb_progress WHERE id=?", (pid,))
        fin = (old or {}).get("finished_at") or (_now() if pct >= FINISH_PCT else "")
        best = max(pct, int((old or {}).get("pct") or 0))
        with self.db.tx() as c:
            c.execute("""INSERT INTO kb_progress(id, login, lesson_id, version_id, pos, dur, pct, finished_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(id) DO UPDATE SET pos=excluded.pos, dur=excluded.dur, pct=excluded.pct,
                         finished_at=excluded.finished_at, updated_at=excluded.updated_at""",
                      (pid, me.login, v["lesson_id"], v["id"], 0.0 if ended else round(pos, 1), round(dur, 1), best, fin, _now()))
        return _pview(self.db.one("SELECT * FROM kb_progress WHERE id=?", (pid,)))

    # ----------------------------------------------------------------------------------------------- the journal --
    def journal(self, me: Me, limit=300) -> list:
        self._need_view(me)
        if not me.has("kb_manage", "kb_edit"):
            raise ValueError("Журнал базы знаний видят управляющий и директор")
        rows = self.db.q("""SELECT j.*, l.title, l.number FROM kb_journal j LEFT JOIN kb_lessons l ON l.id=j.lesson_id
                            ORDER BY j.at DESC LIMIT ?""", (int(limit),))
        for r in rows:
            r["action_title"] = ACTIONS.get(r["action"], r["action"])
        return rows

    def storage(self) -> dict:
        """The library's files: how many videos and their bytes (the published and prepared versions), how many are on this
        computer, the lessons open outside the clinic."""
        fids, out_fids = {}, set()
        for v in self.db.q("""SELECT v.video_file_id, v.media, v.pdfs, l.outside, l.pub_version = v.id AS pub FROM kb_versions v
                              JOIN kb_lessons l ON l.id=v.lesson_id WHERE COALESCE(v.deleted,0)=0 AND COALESCE(l.deleted,0)=0
                              AND v.status IN ('published','draft','review')"""):
            if v["video_file_id"]:
                fids[v["video_file_id"]] = int(_jl(v["media"], {}).get("size") or 0)
                if v["outside"] and v["pub"]:
                    out_fids.add(v["video_file_id"])
            for p in _jl(v["pdfs"], []):
                if p.get("file_id"):
                    fids[p["file_id"]] = int(p.get("size") or 0)
        here = [f for f in fids if self._here(f)]
        return {"files": len(fids), "bytes": sum(fids.values()), "here": len(here), "here_bytes": sum(fids[f] for f in here),
                "outside": len(out_fids), "outside_ids": sorted(out_fids)}

    def outside_files(self) -> dict:
        return outside_files(self.db)

    def file_lessons(self) -> set:
        """The file ids of every lesson's videos (a computer «скачивать по запросу» does not pull them ahead)."""
        return {v["video_file_id"] for v in self.db.q("SELECT video_file_id FROM kb_versions WHERE COALESCE(video_file_id,'')<>''")}

    # ---------------------------------------------------------------------------------------------- the migration --
    def migrate(self) -> int:
        """3.33 → 3.34: every live video document of a card (equipment, instrument, set, material) becomes a published lesson
        linked to that card, open outside the clinic as it was. A clip a phone sent since 3.34 (its media marked «kb»: «review»
        by Api._video_done) becomes a lesson «На проверке» instead, like a nurse's proposal: only the director publishes it,
        and it is not open outside the clinic until someone turns that on. The same ids on every computer; a document done
        once (or a lesson deleted since) is not made again."""
        docs = []
        for q, owner in (("""SELECT d.*, e.name AS oname, e.model AS omodel, e.section AS osec FROM equipment_docs d
                             LEFT JOIN equipment e ON e.id=d.equipment_id
                             WHERE d.kind='video' AND d.deleted=0 AND COALESCE(d.archived,0)=0 AND COALESCE(d.file_id,'')<>''""", "equipment"),
                         ("""SELECT d.*, m.name AS oname, '' AS omodel, '' AS osec FROM material_docs d LEFT JOIN materials m ON m.id=d.material_id
                             WHERE d.kind='video' AND d.deleted=0 AND COALESCE(d.file_id,'')<>''""", "material")):
            try:
                docs += [(owner, r) for r in self.db.q(q)]
            except Exception:  # noqa: BLE001 — a database before 3.33 (no media column, no section)
                continue
        have = {r["id"] for r in self.db.q("SELECT id FROM kb_lessons WHERE id LIKE 'KL-M%'")}
        todo = [(o, d) for o, d in docs if "KL-M" + d["id"] not in have]
        if not todo:
            return 0
        todo.sort(key=lambda x: (x[1].get("created_at") or "", x[1]["id"]))
        n0 = int((self._next_number())[3:])
        with self.db.tx() as c:
            for i, (owner, d) in enumerate(todo):
                lid, vid, at = "KL-M" + d["id"], "KV-M" + d["id"], d.get("created_at") or _now()
                m = _jl(d.get("media"), {})
                review, who = m.get("kb") == "review", d.get("created_by") or ""
                st, by = ("review", who) if review else ("published", MIGRATED_BY)
                cat = "material" if owner == "material" else ("instrument" if d.get("osec") in ("instrument", "set") else "equipment")
                c.execute("""INSERT OR IGNORE INTO kb_lessons(id, number, title, description, category, topic, model, source, author,
                             author_login, positions, status, outside, pub_version, last_version, created_by, created_at, updated_at, deleted)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                          (lid, f"УР-{n0 + i:04d}", _clean(d.get("title"), 200) or "Видео", "", cat, "", "", "clinic",
                           who, "", "[]", st, 0 if review else 1, "" if review else vid, vid, who, at, at))
                c.execute("""INSERT OR IGNORE INTO kb_versions(id, lesson_id, n, status, video_file_id, media, pdfs, subs, subs_state, note,
                             made_by, made_login, made_at, sent_by, sent_at, approved_by, approved_at, updated_at, deleted)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)""",
                          (vid, lid, 1, st, d["file_id"], _dj({k: m[k] for k in ("dur", "w", "h", "size") if m.get(k) is not None}),
                           "[]", "", "", "Снято на телефоне" if review else "Видео карточки из версии 3.33", who, "", at,
                           who if review else "", at if review else "", "" if review else MIGRATED_BY, "" if review else at, at))
                c.execute("INSERT OR IGNORE INTO kb_links(id, lesson_id, kind, target, created_by, created_at, deleted) VALUES(?,?,?,?,?,?,0)",
                          ("KK-M" + d["id"], lid, "material" if owner == "material" else "equipment",
                           d["material_id"] if owner == "material" else d["equipment_id"], by, at))
                c.execute("INSERT OR IGNORE INTO kb_journal(id, lesson_id, version_id, action, note, who, at) VALUES(?,?,?,?,?,?,?)",
                          ("KJ-M" + d["id"], lid, vid, "propose" if review else "migrate", _clean(d.get("oname"), 200), by, at))
        return len(todo)


def outside_files(db) -> dict:
    """{file id: kind} the cloud keeps for the phones outside the clinic: the published video of every lesson marked «вне
    клиники» (its 480 px copy) and the PDFs of every published lesson (small: a lesson not marked is shown outside with its
    title, description and PDF)."""
    out = {}
    try:
        rows = db.q("""SELECT v.video_file_id, v.pdfs, l.outside FROM kb_lessons l JOIN kb_versions v ON v.id=l.pub_version
                       WHERE l.status='published' AND COALESCE(l.deleted,0)=0 AND COALESCE(v.deleted,0)=0""")
    except Exception:  # noqa: BLE001 — a database before 3.34
        return out
    for v in rows:
        if v["video_file_id"] and int(v["outside"] or 0):
            out[v["video_file_id"]] = "video"
        for p in _jl(v["pdfs"], []):
            if p.get("file_id"):
                out.setdefault(p["file_id"], "manual")
    return out


def lesson_files(db) -> set:
    """Every file of every version of every lesson (videos and PDFs)."""
    out = set()
    try:
        rows = db.q("SELECT video_file_id, pdfs FROM kb_versions")
    except Exception:  # noqa: BLE001
        return out
    for v in rows:
        if v["video_file_id"]:
            out.add(v["video_file_id"])
        out |= {p["file_id"] for p in _jl(v["pdfs"], []) if p.get("file_id")}
    return out


def _pview(p) -> dict:
    if not p:
        return {"pos": 0, "pct": 0, "done": False, "finished_at": "", "pos_text": ""}
    return {"pos": float(p.get("pos") or 0), "pct": int(p.get("pct") or 0), "done": bool(p.get("finished_at")),
            "finished_at": p.get("finished_at") or "", "pos_text": dur_text(p.get("pos"))}


# ------------------------------------------------------------------------------------------------------- WebVTT --
_TS = re.compile(r"^\s*(\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{1,3}\s*-->\s*(\d{1,2}:)?\d{1,2}:\d{2}[.,]\d{1,3}")


def vtt_ts(sec) -> str:
    ms = int(round(max(0.0, float(sec)) * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def make_vtt(segments) -> str:
    """[(start, end, text)] → WebVTT."""
    out = ["WEBVTT", ""]
    for i, (a, b, t) in enumerate(segments, 1):
        t = _clean(t, 300)
        if not t:
            continue
        out += [str(i), f"{vtt_ts(a)} --> {vtt_ts(max(float(b), float(a) + 0.3))}", t, ""]
    return "\n".join(out).strip() + "\n"


def normalize_vtt(text) -> str:
    """What a person edited: the header added, commas of the times made dots, at most 200 KB. ValueError — not subtitles."""
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:200_000]
    if not s:
        return ""
    if not s.startswith("WEBVTT"):
        s = "WEBVTT\n\n" + s
    lines = []
    for ln in s.split("\n"):
        if _TS.match(ln):
            ln = ln.replace(",", ".")
        lines.append(ln)
    s = "\n".join(lines)
    if not vtt_count(s):
        raise ValueError("В субтитрах нет ни одной фразы со временем (00:00:01.000 --> 00:00:04.000)")
    return s + "\n"


def vtt_count(text) -> int:
    return sum(1 for ln in str(text or "").split("\n") if _TS.match(ln))


def _vtt_text(text) -> str:
    return " ".join(ln for ln in str(text or "").split("\n") if ln.strip() and not _TS.match(ln) and not ln.startswith("WEBVTT")
                    and not ln.strip().isdigit())
