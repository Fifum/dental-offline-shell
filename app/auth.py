"""Staff accounts: registration requests, director approval, password login, roles and permissions.

Passwords are stored as PBKDF2-SHA256 hashes with a per-user salt. Session tokens are random and
only their SHA-256 is kept in the database, so a copied database file does not let anyone log in.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from datetime import datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT, login TEXT UNIQUE COLLATE NOCASE, name TEXT, position TEXT,
    role TEXT, perms TEXT, pass_hash TEXT, status TEXT, doctor_id TEXT,
    created_at TEXT, approved_at TEXT, approved_by INTEGER, last_login TEXT);
CREATE TABLE IF NOT EXISTS sessions(
    token_hash TEXT PRIMARY KEY, user_id INTEGER, created_at TEXT, last_seen TEXT, ip TEXT, agent TEXT);
CREATE TABLE IF NOT EXISTS audit(
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, user_id INTEGER, user_name TEXT, action TEXT,
    detail TEXT, ip TEXT);
CREATE INDEX IF NOT EXISTS ix_audit_at ON audit(at);
CREATE TABLE IF NOT EXISTS staff_roles(
    key TEXT PRIMARY KEY, title TEXT, base TEXT, perms TEXT, known TEXT, sort INTEGER DEFAULT 0, updated_at TEXT);
"""

# ------------------------------------------------------------------ permissions --
PERMS = [
    ("schedule_view", "Расписание: просмотр"),
    ("schedule_edit", "Расписание: запись, перенос, отмена"),
    ("patients_view", "Пациенты: просмотр карточки"),
    ("patients_edit", "Пациенты: новые пациенты и примечания"),
    ("medcard_view", "Медкарта: просмотр лечений и формулы"),
    ("medcard_edit", "Медкарта: проведение лечения"),
    ("docs", "Документы: создание и печать"),
    ("billing", "Счета и планы лечения"),
    ("payments", "Приём оплат"),
    ("cash_report", "Касса: отчёт за день"),
    ("reports", "Отчёты и экран директора: выручка, загрузка, план"),
    ("accounting", "Бухгалтерия: расходы, зарплата, прибыль"),
    ("marketing", "CRM: заявки, задачи, обзвон, рассылки, отзывы, источники"),
    ("shifts_edit", "Графики работы: составление"),
    ("transfer", "Перенос в Dentist Plus"),
    ("refs", "Шаблоны, прайс, реквизиты"),
    ("fiscal", "Касса: чеки, смены, X- и Z-отчёты, возвраты"),
    ("stock_view", "Склад: просмотр остатков"),
    ("stock_edit", "Склад: приход, списание, инвентаризация"),
    ("equipment", "Оборудование: учёт, обслуживание, списание"),
    ("sterilization", "Журнал стерилизации"),
    ("lab", "Лаборатория: заказ-наряды"),
    ("settings", "Настройки и подключение к Dentist Plus"),
    ("staff", "Сотрудники, права и журнал действий"),
    # 2.14
    ("expenses_day", "Расходы за день: вносить и видеть только сегодняшние"),
    ("export", "Выгрузка таблиц в Excel"),
    # 3.10: the nurse's stock — whatever she writes off waits for a manager or the director
    ("stock_ops", "Склад: заявки, приём поставки, выдача в кабинет, расход (списание — после согласования)"),
    ("stock_approve", "Склад: согласование списаний и заявок, списание без согласования"),
    # 3.15: the purchases of equipment are agreed and its moves approved by the director and the founder
    ("equipment_approve", "Оборудование: согласование закупок и утверждение перемещений"),
    # 3.22: «Передача денежных средств» — by an act, confirmed by the recipient under their own account
    ("cash_transfer", "Касса: передача денег из кассы по акту (директору, инкассатору, сотруднику)"),
    ("cash_receive", "Касса: получение переданных денег — подтверждение под своей учётной записью"),
    ("cash_control", "Касса: контроль передач денег — все передачи, отчёт по получателям, журнал"),
    # 3.27: «Задачи» — set a task for an employee (everyone with a login gets tasks and marks their own done)
    ("tasks_assign", "Задачи сотрудникам: ставить"),
    # 3.30: purchases (orders to suppliers) and shortages (an inventory found less) are decided by the управляющий up to the
    # limit the director sets, above it by the director
    ("stock_control", "Склад: согласование закупок и недостач (до порога, который задаёт директор)"),
    ("stock_control_all", "Склад: закупки и недостачи дороже порога"),
    # 3.31: the doctor orders for his cabinet and records what he used; a write-off is only a request (as the nurse's)
    ("stock_request", "Склад: заявки и расход своего кабинета (списание — после согласования)"),
    # 3.34 «База знаний»: lessons (video, PDF, subtitles) linked to the cards; only the director approves (the role, no right)
    ("kb_view", "База знаний: смотреть уроки и учиться"),
    ("kb_propose", "База знаний: предложить видео (уходит на проверку)"),
    ("kb_edit", "База знаний: готовить уроки (черновики; администратор — для своей должности)"),
    ("kb_manage", "База знаний: загрузка, привязка к карточкам, отправка на утверждение"),
]
PERM_KEYS = [k for k, _ in PERMS]
PERM_KEYS_2_13 = PERM_KEYS[:PERM_KEYS.index("expenses_day")]   # what a permission list saved before 2.14 knew about
# groups for the director's checkboxes («Должности» in «Сотрудники»)
PERM_GROUPS = [
    ("Расписание и пациенты", ["schedule_view", "schedule_edit", "patients_view", "patients_edit", "transfer"]),
    ("Медкарта и документы", ["medcard_view", "medcard_edit", "docs", "lab", "sterilization"]),
    ("Деньги", ["billing", "payments", "cash_report", "fiscal", "expenses_day", "cash_transfer", "cash_receive", "cash_control"]),
    ("Управление", ["reports", "accounting", "marketing", "shifts_edit", "export", "tasks_assign"]),
    ("Склад", ["stock_view", "stock_request", "stock_ops", "stock_edit", "stock_approve", "stock_control", "stock_control_all",
              "equipment", "equipment_approve"]),
    ("База знаний", ["kb_view", "kb_propose", "kb_edit", "kb_manage"]),
    ("Настройки", ["refs", "settings", "staff"]),
]

ROLES = {
    "director": {"title": "Директор", "perms": PERM_KEYS},
    "admin": {"title": "Администратор", "perms": [
        "schedule_view", "schedule_edit", "patients_view", "patients_edit", "medcard_view", "docs",
        "billing", "payments", "cash_report", "fiscal", "transfer", "refs", "stock_view", "stock_edit",
        "marketing", "shifts_edit", "sterilization", "lab", "expenses_day", "export", "stock_approve",
        "cash_transfer", "cash_receive", "kb_view", "kb_propose", "kb_edit"]},  # 3.22: hands money over by an act; takes the drawer from another administrator
    "doctor": {"title": "Врач", "perms": [
        "schedule_view", "patients_view", "patients_edit", "medcard_view", "medcard_edit", "docs", "billing", "stock_view",
        "sterilization", "lab", "export", "stock_request", "kb_view", "kb_propose", "kb_edit"]},  # 3.31: orders and consumption of his cabinet (the phone)
    "assistant": {"title": "Ассистент", "perms": ["schedule_view", "patients_view", "medcard_view", "stock_view", "sterilization", "export",
                                                 "kb_view", "kb_propose"]},
    # 3.10.1: the nurse's write-offs are approved by the administrator (and the director), not by the storekeeper
    "storekeeper": {"title": "Кладовщик", "perms": ["stock_view", "stock_edit", "equipment", "export", "kb_view", "kb_propose"]},
    # 3.13: the stock manager takes the cabinets' requests, checks and approves what the nurses write off, receives and counts
    "stock_manager": {"title": "Менеджер склада", "perms": ["stock_view", "stock_edit", "stock_approve", "export", "kb_view", "kb_propose"]},
    # 3.10: the nurse takes deliveries, issues to the cabinets and records what was used; a write-off waits for approval
    "nurse": {"title": "Медсестра", "perms": ["schedule_view", "patients_view", "stock_view", "stock_ops", "sterilization", "export",
                                             "kb_view", "kb_propose"]},
    # 3.30: the управляющий controls the stock and the staff — the stock in full, the approvals of write-offs, purchases and
    # shortages up to the director's limit, the reports, the work schedules and the tasks
    "chief": {"title": "Управляющий", "perms": ["schedule_view", "reports", "shifts_edit", "export", "tasks_assign", "stock_view",
                                               "stock_edit", "stock_approve", "stock_control", "equipment",
                                               "kb_view", "kb_propose", "kb_edit", "kb_manage"]},  # 3.34: uploads and links lessons
}
BASE_ROLES = [k for k in ROLES if k != "director"]   # a position the director makes is built on one of these
_DB = {"db": None}   # the clinic database, for positions the director changed (set by Auth)


def _loads(v, default):
    try:
        x = json.loads(v) if v else default
        return x if isinstance(x, type(default)) else default
    except (TypeError, ValueError):
        return default


def _merge(saved: list, known: list, default: list) -> list:
    """Saved permissions + what appeared after they were saved (taken from the default of the role)."""
    return [p for p in PERM_KEYS if p in saved or (p not in known and p in default)]


def roles(db=None) -> dict:
    """Every position: {key: {'title', 'base', 'perms', 'builtin', 'edited', 'sort'}}. Built-in ones come from the code
    until the director changes them; the director's own positions come from `staff_roles` (synced between laptops)."""
    db = db or _DB["db"]
    out = {k: {"title": v["title"], "base": k, "perms": list(v["perms"]), "builtin": True, "edited": False, "sort": i}
           for i, (k, v) in enumerate(ROLES.items())}
    rows = []
    if db is not None:
        try:
            rows = db.q("SELECT * FROM staff_roles ORDER BY sort, title")
        except Exception:  # noqa: BLE001 — a database without the table (old tests)
            rows = []
    nurse_title = ROLES["nurse"]["title"].casefold()
    chief_title = ROLES["chief"]["title"].casefold()
    own_nurse = own_chief = False
    for r in rows:
        key = r["key"]
        if key == "director":
            continue
        base = key if key in ROLES else (r["base"] if r["base"] in BASE_ROLES else "assistant")
        default = ROLES[base]["perms"]
        title = (r["title"] or "").strip() or ROLES.get(key, {}).get("title", key)
        if key not in ROLES and title.casefold() == nurse_title:
            # 3.10: the clinic made its own «Медсестра» before the built-in one came: it is that position — it gets the
            # nurse's stock right once (as a right added later), and the built-in one is not shown twice
            default = list(dict.fromkeys(default + NURSE_STOCK))
            own_nurse = True
        if key not in ROLES and title.casefold() == chief_title:
            # 3.30: the same for the clinic's own «Управляющий» made before the built-in one: it decides the purchases and
            # shortages up to the limit (a right added later), and the built-in one is not shown twice
            default = list(dict.fromkeys(default + ["stock_control"]))
            own_chief = True
        known = _loads(r["known"], PERM_KEYS_2_13)
        perms = _merge(_loads(r["perms"], []), known, default)
        if "equipment_approve" not in known and "accounting" in perms and "equipment_approve" not in perms:
            perms = _merge(perms + ["equipment_approve"], PERM_KEYS, [])  # 3.15: the founder's own position agrees purchases
        if "cash_control" not in known and "accounting" in perms:
            perms = _merge(perms + ["cash_receive", "cash_control"], PERM_KEYS, [])  # 3.22: and sees the transfers of cash
        if "stock_control_all" not in known and "equipment_approve" in perms:
            # 3.30: whoever agrees the purchases of equipment (the founder's own position) agrees those of materials too
            perms = _merge(perms + ["stock_control", "stock_control_all"], PERM_KEYS, [])
        out[key] = {"title": title, "base": base, "perms": perms,
                    "builtin": key in ROLES, "edited": True, "sort": (r["sort"] or 0) + (0 if key in ROLES else 100)}
    if own_nurse and "nurse" in out and not out["nurse"]["edited"] and not _anyone_is(db, "nurse"):
        out.pop("nurse")
    if own_chief and "chief" in out and not out["chief"]["edited"] and not _anyone_is(db, "chief"):
        out.pop("chief")
    return dict(sorted(out.items(), key=lambda kv: (kv[1]["sort"], kv[1]["title"])))


NURSE_STOCK = ["stock_view", "stock_ops"]


def _tick(v):
    """3.28 users.writeoff_approve: None — as the position, True / False — the director's own choice for this employee."""
    if v is None or v == "":
        return None
    try:
        return bool(int(v))
    except (TypeError, ValueError):
        return None


def _anyone_is(db, role) -> bool:
    try:
        return bool(db.one("SELECT 1 AS x FROM users WHERE role=? LIMIT 1", (role,)))
    except Exception:  # noqa: BLE001
        return False


def role_base(key) -> str:
    """The built-in role a position stands on (voices, «doctor» in the schedule): 'admin', 'doctor', …"""
    r = roles().get(str(key or ""))
    return r["base"] if r else str(key or "")

# who is calling the data API right now (set by the server for each request)
_current = threading.local()


def set_current_user(user):
    _current.user = user


LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")


class request_scope:
    """М18/М20: this thread serves a network request from `ip`. Inside it a missing user means «refuse», not «the
    program itself» (background jobs and startup run outside any request and keep full access)."""

    def __init__(self, ip):
        self.ip = str(ip or "")

    def __enter__(self):
        self.prev = (getattr(_current, "request", False), getattr(_current, "ip", ""))
        _current.request, _current.ip = True, self.ip
        return self

    def __exit__(self, *exc):
        _current.request, _current.ip = self.prev
        return False


def in_request() -> bool:
    return bool(getattr(_current, "request", False))


def acting_user():
    """The calling employee; None only for the program itself. A network request without a checked user is refused."""
    u = getattr(_current, "user", None)
    if u is None and in_request():
        raise AuthError("Войдите в программу заново")
    return u


def local_call() -> bool:
    """The program's own window on this computer (or the program itself), not a session from another device."""
    return not in_request() or getattr(_current, "ip", "") in LOOPBACK



def current_user_name() -> str:
    u = getattr(_current, "user", None)
    return u["name"] if u else ""

# Which permission each Api method needs. A tuple means "any of these". Methods that are not listed
# are refused: a new method stays closed until someone decides who may call it.
ANY_USER = "*"
KB_ANY = ("kb_view", "kb_propose", "kb_edit", "kb_manage")   # 3.34 «База знаний»
KB_ADD = ("kb_propose", "kb_edit", "kb_manage")
METHOD_PERMS = {
    "status": ANY_USER, "ui_settings": ANY_USER, "reference": ANY_USER, "offline_snapshot": ANY_USER,
    "day": "schedule_view", "month_counts": "schedule_view", "visit": ("schedule_view", "patients_view"),
    "save_visit": "schedule_edit", "set_visit_status": ("schedule_edit", "medcard_edit"), "revert_visit": "schedule_edit",
    "search": ("patients_view", "schedule_edit"), "patient": "patients_view",
    "create_patient": "patients_edit", "patient_edit": "patients_edit", "add_note": "patients_edit", "delete_note": "patients_edit",
    "record": "medcard_view", "save_record": "medcard_edit", "delete_record": "medcard_edit",
    "templates": ("docs", "medcard_edit", "refs"), "save_template": "refs", "delete_template": "refs", "reset_template": "refs", "restore_templates": "refs",
    "doc_context": "docs", "save_document": "docs", "document": "docs", "delete_document": "docs",
    "services": ("billing", "refs", "docs"), "save_service": "refs", "delete_service": "refs", "import_services": "refs",
    "invoice": ("billing", "payments"), "save_invoice": "billing", "delete_invoice": "billing",
    "plan_to_invoice": "billing", "set_plan_status": "billing", "plan_choose": "billing", "plan_pdf": ("billing", "docs"),
    # 3.6: plan statuses for sales — the history, the call list for abandoned plans (CRM), the report (a doctor: own plans)
    "plan_status_meta": ("billing", "marketing", "reports"), "plan_history": ("billing", "marketing", "reports"),
    "plan_status_settings_save": ("reports", "settings"), "plan_calls": "marketing", "plan_call": "marketing",
    "plan_report": ("reports", "billing"),
    "add_payment": "payments", "delete_payment": "payments", "cash_day": "cash_report",
    "allergy_check": ("medcard_view", "medcard_edit", "billing", "patients_view"),
    "steril_options": ("sterilization", "equipment"), "steril_list": ("sterilization", "equipment"),
    "steril_save": "sterilization", "steril_delete": "sterilization",
    "lab_options": ("lab", "billing", "accounting"), "lab_orders": ("lab", "billing", "accounting"), "lab_order": ("lab", "billing", "accounting"),
    "lab_summary": ("lab", "billing", "accounting"), "lab_save": "lab", "lab_status": "lab", "labs_save": "lab", "lab_pay": "accounting",
    "loyalty_settings": ("settings", "payments", "billing"), "loyalty_settings_save": "settings",
    "cert_sell": "payments", "cert_info": ("payments", "billing"), "cert_list": ("payments", "cash_report", "accounting"), "cert_cancel": "accounting",
    "bonus_info": ("payments", "billing", "patients_view"), "bonus_adjust": "settings",
    "family_save": ("patients_edit", "payments"), "family_leave": ("patients_edit", "payments"),
    "sbp_settings": ("payments", "settings"), "sbp_settings_save": "settings", "sbp_to_tablet": "payments",    "taxcert_data": ("payments", "cash_report", "docs"), "taxcert_issue": ("payments", "docs"), "taxcert_list": ("payments", "cash_report", "docs"),
    "export_xlsx": "export",  # 2.14: a right of its own (was open to everyone)
    "document_signatures": ("docs", "medcard_view", "patients_view"), "document_sign": "docs",
    "questionnaire_questions": ("patients_view", "docs", "patients_edit"), "questionnaire_save": ("patients_edit", "docs", "medcard_edit"),
    "questionnaire_latest": ("patients_view", "medcard_view"),
    "tablet_code": "settings", "tablets_list": ("settings", "docs", "patients_edit"), "tablet_revoke": "settings",
    "tablet_send": ("docs", "patients_edit"), "tablet_status": ("docs", "patients_edit"), "tablet_cancel": ("docs", "patients_edit"),
    "files_list": ("medcard_view", "patients_view"), "file_thumbs": ("medcard_view", "patients_view"),
    "file_get": ("medcard_view", "patients_view"), "file_add": ("medcard_edit", "patients_edit"),
    "file_update": ("medcard_edit", "patients_edit"), "file_delete": "medcard_edit",
    "files_inbox": ("medcard_edit", "patients_edit"), "files_inbox_import": ("medcard_edit", "patients_edit"),
    "files_settings": ("settings", "medcard_edit", "patients_edit"), "files_settings_save": "settings",
    "perio_list": "medcard_view", "perio_get": "medcard_view", "perio_save": "medcard_edit", "perio_delete": "medcard_edit",
    "perio_parse": "medcard_edit", "perio_voice": "medcard_edit",
    "save_visit_series": "schedule_edit", "visit_series": ("schedule_view", "schedule_edit"), "cancel_series": "schedule_edit",
    "waitlist": ("schedule_view", "schedule_edit"), "waitlist_count": ("schedule_view", "schedule_edit"),
    "waitlist_save": "schedule_edit", "waitlist_done": "schedule_edit", "waitlist_remove": "schedule_edit",
    "reminder_template": ("marketing", "schedule_edit"), "reminder_template_save": "marketing",
    "journal": "transfer", "mark_transferred": "transfer", "retry_push": "transfer", "force_push": "transfer", "sync_now": ANY_USER,
    # 3.3: no double entry — a doctor sees and marks own records, «Отчёты» / «Перенос» see everything (checked in Api)
    "dp_transfer_settings": ("medcard_view", "medcard_edit", "transfer", "reports", "settings"),
    "dp_transfer_settings_save": "settings", "dp_text": ("medcard_edit", "medcard_view"),
    "dp_copy": ("medcard_view", "medcard_edit", "transfer"), "dp_mark": ("transfer", "medcard_edit"),
    "dp_pending": ("transfer", "reports", "medcard_edit"), "dp_reconcile": ("reports", "transfer"),
    "write_map_default": "settings", "get_settings": "settings", "settings_overview": "settings", "save_settings": "settings",
    "test_connection": "settings", "diagnostics": "settings", "open_data_dir": "settings",
    "dev_report": "settings", "show_dev_report": "settings",
    "guide": ANY_USER,  # 3.19.1: «Руководство» — for every position
    "network_info": "settings", "save_clinic": "refs",
    # backups (restore: directors only, checked again in Api.backup_restore)
    "backup_status": "settings", "backup_now": "settings", "backup_list": "settings",
    "backup_settings_save": "settings", "backup_restore": "settings", "security_status": "settings",
    # dictation and AI
    "speech_status": ("medcard_edit", "settings"), "dictate": "medcard_edit", "parse_dictation": "medcard_edit",
    "speech_download": "settings", "speech_use": "settings", "ai_settings_save": "settings", "ai_test": "settings",
    "voice_status": "settings", "voice_download": "settings", "voice_enroll": "settings", "voice_delete": "settings",
    "local_ai_status": "settings", "local_ai_install": "settings", "local_ai_pull": "settings",
    "local_ai_use": "settings", "local_ai_delete": "settings",
    # 2.13 AI: the assistant checks the rights of every question itself (the same rights as the screens)
    "local_ai_custom": "settings", "local_ai_eval": "settings",
    "assistant_ask": ANY_USER, "assistant_voice": ANY_USER, "ai_langs": ANY_USER,
    "ai_write": ("docs", "medcard_edit"), "ai_plan_variant": "billing",
    "ai_translate": ("docs", "marketing", "medcard_edit", "patients_edit"),
    "medcheck_patient": ("medcard_view", "patients_view"), "medcheck_record": ("medcard_edit", "medcard_view"),
    "director_weekly": "reports", "teeth_voice": "medcard_edit", "teeth_parse": "medcard_edit",
    "voice_note": ("patients_edit", "marketing"), "note_parse": ("patients_edit", "marketing"),
    "consent_get": ("patients_view", "medcard_view", "medcard_edit"), "consent_give": ("medcard_edit", "patients_edit"),
    "consent_revoke": ("medcard_edit", "patients_edit"),
    # 2.14: expenses of the day and the day report by e-mail
    "day_expenses": ("expenses_day", "accounting"), "day_expense_save": ("expenses_day", "accounting"),
    "day_expense_delete": ("expenses_day", "accounting"), "day_report": ("expenses_day", "accounting", "cash_report"),
    "day_report_send": ("expenses_day", "accounting", "cash_report"), "day_report_settings": "settings",
    "day_report_settings_save": "settings",
    "day_report_tg_check": "settings", "day_report_tg_chats": "settings",  # 2.14.1: the report in Telegram
    "day_report_tg_invite": "settings", "day_report_tg_wait": "settings",  # 3.21.3: a recipient joins by a link / QR
    # stock and equipment
    "stock_summary": ("stock_view", "equipment", "stock_ops"), "materials": ("stock_view", "stock_edit", "stock_ops"),
    "material": ("stock_view", "stock_edit", "stock_ops"), "stock_moves": ("stock_view", "stock_edit"),
    "stock_docs": ("stock_view", "stock_edit"), "stock_doc": ("stock_view", "stock_edit", "stock_ops"),
    "suppliers": ("stock_view", "stock_edit", "stock_ops"), "norms": ("stock_view", "stock_edit", "refs"),
    "norm_services": ("stock_view", "stock_edit", "refs"),  # 3.24.5: «Нормы списания» without the right to the price list
    "save_material": "stock_edit", "delete_material": "stock_edit", "save_supplier": "stock_edit",
    "delete_supplier": "stock_edit", "stock_receive": ("stock_edit", "stock_ops"), "stock_write_off": "stock_edit",
    "stock_inventory": "stock_edit", "save_norms": "stock_edit",
    "stock_lots": ("stock_view", "stock_edit", "stock_ops"), "stock_expired": ("stock_view", "stock_edit"),
    "purchase_list": ("stock_view", "stock_edit"), "stock_scan": ("stock_view", "stock_edit", "stock_ops", "equipment"),
    # 3.5: places and transfers, write-off by Dentist Plus visits, the cost of services
    "stock_locations": ("stock_view", "stock_edit", "stock_ops"), "stock_location_save": "stock_edit", "stock_location_delete": "stock_edit",
    "stock_transfer": ("stock_edit", "stock_ops"), "stock_auto_settings": ("stock_view", "stock_edit"), "stock_auto_settings_save": "stock_edit",
    "stock_visits": ("stock_view", "stock_edit"), "stock_visit": ("stock_view", "stock_edit"), "stock_visit_save": "stock_edit",
    "stock_visit_confirm": "stock_edit", "stock_visit_revert": "stock_edit", "stock_visit_skip": "stock_edit",
    "stock_visit_restore": "stock_edit", "service_costs": "accounting", "service_cost_save": "accounting",
    "stock_cost_settings_save": "accounting",
    "equipment_list": ("equipment", "stock_view", "stock_ops"), "equipment": ("equipment", "stock_view", "stock_ops"),
    "save_equipment": "equipment", "equipment_event": "equipment", "write_off_equipment": "equipment",
    # 3.13: the equipment card (its money is cut out by the method itself without «Бухгалтерия»)
    "equipment_card": ("equipment", "stock_view", "stock_ops"), "equipment_next_inv": "equipment", "equipment_set": "equipment",
    "equipment_inventory": "equipment", "equipment_replace_plan": "equipment", "equipment_dispose": "equipment",
    # 3.14: «Инвентаризация» and «ТО и ремонт» as sections of their own
    "equipment_inventory_batch": "equipment", "equipment_inventory_log": ("equipment", "stock_view", "stock_edit"),
    "equipment_service_log": ("equipment", "stock_view"),
    "equipment_doc_add": "equipment", "equipment_doc_delete": "equipment", "equipment_doc_open": ("equipment", "stock_view"),
    # 3.16: the photo gallery of the card
    # 3.20: the photos of a new material card are stored the same way, before the card exists
    "equipment_photo_upload": ("equipment", "stock_edit"), "equipment_photo_add": "equipment", "equipment_photo_main": "equipment",
    "equipment_photo_delete": "equipment",
    "equipment_settings_save": "accounting", "equipment_qr": ("equipment", "stock_view"), "equipment_stickers": ("equipment", "stock_view"),
    # 3.33 «Инструменты»: the rights of «Оборудование» (no right of its own); the videos and instructions of every card — the
    # owner of the card is checked by the method (equipment: «Оборудование», a material: the stock's rights)
    "instruments": ("equipment", "stock_view", "stock_ops"), "instrument": ("equipment", "stock_view", "stock_ops"), "instrument_save": "equipment",
    "instrument_receipt": "equipment", "instrument_move": "equipment", "instrument_writeoff": "equipment",
    "instrument_to_equipment": "equipment", "equipment_to_instruments": "equipment", "instrument_moves": ("equipment", "stock_view", "stock_ops"),
    "instrument_sets": ("equipment", "stock_view", "stock_ops", "sterilization"), "instrument_set": ("equipment", "stock_view", "stock_ops"),
    "instrument_set_save": "equipment", "instrument_set_mark": ("equipment", "sterilization"), "instrument_set_delete": "equipment",
    "instrument_media": ("equipment", "stock_view", "stock_ops"), "instrument_settings_save": "equipment", "steril_sets": ("sterilization", "equipment"),
    # 3.34 «База знаний»: who may do what with a lesson is checked by knowledge.py (its author, the position, the director)
    "kb_library": KB_ANY, "kb_lesson": KB_ANY, "kb_card": KB_ANY, "kb_play": KB_ANY, "kb_progress": KB_ANY, "kb_open": KB_ANY,
    "kb_subs": KB_ANY, "kb_create": KB_ADD, "kb_save": KB_ADD, "kb_version_new": KB_ADD, "kb_upload_begin": KB_ADD,
    "kb_upload_chunk": KB_ADD, "kb_upload_end": KB_ADD, "kb_upload_cancel": KB_ADD, "kb_job": KB_ADD, "kb_pdf_add": KB_ADD,
    "kb_pdf_remove": KB_ADD, "kb_subs_save": KB_ADD, "kb_subs_make": KB_ADD, "kb_send": ("kb_edit", "kb_manage"),
    "kb_approve": KB_ANY, "kb_return": "kb_manage", "kb_archive": "kb_manage", "kb_delete": KB_ADD,
    "kb_link_add": KB_ADD, "kb_link_remove": KB_ADD, "kb_outside": "kb_manage", "kb_journal": ("kb_edit", "kb_manage"),
    "kb_storage": KB_ANY, "kb_storage_save": "settings", "kb_targets": KB_ADD,
    "media_docs": ("equipment", "stock_view", "stock_ops", "stock_edit", "stock_request"), "media_open": ("equipment", "stock_view", "stock_ops", "stock_edit", "stock_request"), "media_job": ("equipment", "stock_edit"),
    "media_upload_begin": ("equipment", "stock_edit"), "media_upload_chunk": ("equipment", "stock_edit"),
    "media_upload_end": ("equipment", "stock_edit"), "media_upload_cancel": ("equipment", "stock_edit"),
    "media_pdf_add": ("equipment", "stock_edit"), "media_doc_delete": ("equipment", "stock_edit"),
    "media_doc_rename": ("equipment", "stock_edit"),
    # 3.10: the nurse's stock — requests, consumption waiting for approval, photos, depreciation of equipment.
    # A write-off by someone without «Склад: приход, списание» or «согласование» is only a request (checked in Api)
    "stock_home": ("stock_view", "stock_edit", "stock_ops", "equipment"),
    # 3.31: «stock_request» — the doctor's requests and consumption, with the nurse's limits
    "stock_requests": ("stock_view", "stock_edit", "stock_ops", "stock_approve", "stock_request"),
    "stock_request": ("stock_view", "stock_edit", "stock_ops", "stock_approve", "stock_request"),
    "stock_request_save": ("stock_edit", "stock_ops", "stock_request"),
    "stock_request_cancel": ("stock_edit", "stock_ops", "stock_approve", "stock_request"),
    "stock_request_reject": ("stock_edit", "stock_approve"), "stock_request_accept": ("stock_edit", "stock_approve"),
    "stock_use": ("stock_edit", "stock_ops", "stock_request"), "stock_use_options": ("stock_edit", "stock_ops", "stock_request"),
    "stock_approvals": ("stock_edit", "stock_ops", "stock_approve", "stock_request"),
    "stock_approval": ("stock_edit", "stock_ops", "stock_approve", "stock_request"),
    "stock_approval_decide": ("stock_approve", "stock_control", "stock_control_all"),  # 3.30: the kind decides who (stock_flow)
    "stock_approval_cancel": ("stock_edit", "stock_ops", "stock_approve", "stock_request"),
    "stock_approval_pass": ("stock_control", "stock_control_all"),     # 3.30 «Передать директору»
    "stock_limits": ("stock_view", "stock_edit", "stock_ops", "stock_approve", "stock_control", "stock_control_all"),
    "stock_limits_save": "stock_control_all",                           # 3.30: the director sets the limit and the budget
    "stock_photos": ("stock_view", "stock_edit", "stock_ops", "equipment"), "stock_photo": ("stock_view", "stock_edit", "stock_ops", "equipment"),
    "stock_photo_set": ("stock_edit", "stock_ops", "equipment"), "stock_photo_clear": ("stock_edit", "stock_ops", "equipment"),
    "equipment_amortization": "accounting", "amort_settings_save": "accounting",
    "equipment_capex_candidates": "accounting", "expenses_to_capex": "accounting",  # 3.14
    # 3.15: the section «Оборудование» by the mockups
    "equipment_refs": ("equipment", "stock_view", "stock_ops", "equipment_approve"), "equipment_refs_save": "equipment",
    "equipment_overview": ("equipment", "stock_view", "equipment_approve"),
    "equipment_receipts": ("equipment", "equipment_approve"), "equipment_receipt": ("equipment", "equipment_approve"),
    "equipment_receipt_save": "equipment", "equipment_receipt_accept": "equipment", "equipment_receipt_cancel": "equipment",
    "equipment_moves": ("equipment", "stock_view", "equipment_approve"), "equipment_move_save": "equipment",
    "equipment_move_decide": "equipment_approve", "equipment_move_step": "equipment",
    "equipment_move_cancel": ("equipment", "equipment_approve"),
    "equipment_requests": ("equipment", "stock_view", "equipment_approve"),
    "equipment_request_save": ("equipment", "stock_ops", "stock_view"), "equipment_request_status": "equipment",
    "equipment_plans": ("equipment", "stock_view"), "equipment_plan_save": "equipment", "equipment_plan_delete": "equipment",
    "equipment_confirm": ("equipment", "stock_ops"),
    "equipment_amort_year": "accounting", "equipment_disposals": ("equipment", "stock_view", "equipment_approve"),
    "equipment_purchases": ("equipment", "equipment_approve", "accounting"), "equipment_purchase_save": "equipment",
    "equipment_purchase_status": ("equipment", "equipment_approve"), "equipment_purchase_offer_add": "equipment",
    "equipment_purchase_offer_open": ("equipment", "equipment_approve", "accounting"),
    "equipment_third_party": ("equipment", "stock_view", "equipment_approve"),
    "equipment_all_docs": ("equipment", "stock_view", "equipment_approve"), "equipment_analytics": ("equipment", "equipment_approve", "accounting"),
    "equipment_log": ("equipment", "equipment_approve", "staff"),
    # 3.16 «Справочники и настройки», the bell of the service dates
    "equipment_ref_save": "equipment", "equipment_module_save": "equipment", "equipment_place_chair": "equipment", "equipment_refs_export": ("equipment", "equipment_approve"),
    "equipment_refs_import": "equipment", "equipment_due": ("equipment", "stock_view", "equipment_approve", "stock_ops"),
    "equipment_rights": ("staff", "equipment_approve"), "equipment_integrations": ("equipment", "equipment_approve", "settings"),
    "equipment_doc_save": "equipment", "equipment_doc_archive": "equipment",
    # 3.14: the material card by the mockup — its quick fields, label, documents, analogs and the orders to suppliers
    "material_set": "stock_edit", "material_qr": ("stock_view", "stock_edit", "stock_ops"), "material_stickers": ("stock_view", "stock_edit", "stock_ops"),
    "material_label": ("stock_edit", "stock_ops"), "material_doc_add": ("stock_edit", "stock_ops"), "material_doc_delete": "stock_edit",
    "material_doc_open": ("stock_view", "stock_edit", "stock_ops"), "material_analog_add": "stock_edit",
    "material_analog_delete": "stock_edit", "stock_orders": ("stock_view", "stock_edit"), "stock_order": ("stock_view", "stock_edit"),
    "stock_order_save": "stock_edit", "stock_order_cancel": "stock_edit",
    # money 2.12: advance, refunds, installments, memberships, cash shifts, insurance (ДМС)
    "money_patient": ("payments", "billing", "patients_view"), "deposit_use": "payments", "refund": "payments",
    "schedule": ("payments", "billing"), "schedule_draft": ("payments", "billing"), "schedule_save": ("payments", "billing"),
    "schedule_delete": ("payments", "billing"), "overdue_payments": ("reports", "accounting", "payments", "marketing"),
    "membership_types": ("payments", "billing", "refs"), "membership_type_save": ("refs", "accounting"),
    "membership_type_delete": ("refs", "accounting"), "membership_sell": "billing",
    "memberships": ("payments", "billing", "patients_view"), "membership_cancel": "accounting",
    "cash_shift": ("cash_report", "payments"), "cash_shift_open": "payments", "cash_move": "payments",
    "cash_shift_close": "payments", "cash_shifts": ("cash_report", "accounting"), "cash_shift_info": ("cash_report", "accounting"),
    # 3.23: «Оплата лечения» from «Касса» — the payment taken before the doctor entered the services, and its check
    "pay_context": "payments", "treatment_pay": "payments", "treatment_link": "payments", "treatment_unlink": "payments",
    "treatment_to_advance": "payments", "treatment_pending": ("payments", "cash_report", "billing", "accounting"),
    "insurers": ("billing", "payments", "accounting", "patients_view"), "insurer_save": ("accounting", "refs"),
    "ins_docs": ("billing", "payments", "patients_view"), "ins_doc_save": ("patients_edit", "billing"),
    "ins_doc_delete": ("patients_edit", "billing"), "ins_summary": ("accounting", "reports"), "ins_candidates": "accounting",
    "registry_make": "accounting", "registry": "accounting", "registry_status": "accounting", "registry_pay": "accounting",
    "registry_delete": "accounting", "registry_xlsx": "accounting",
    # fiscal receipts
    "fiscal_status": ("fiscal", "cash_report", "payments"), "fiscal_receipts": ("fiscal", "cash_report"),
    "fiscal_receipt": ("fiscal", "cash_report", "payments"), "fiscal_open_shift": "fiscal", "fiscal_close_shift": "fiscal",
    "fiscal_x_report": "fiscal", "fiscal_retry": ("fiscal", "payments"), "fiscal_refund": "fiscal",
    "fiscal_for_payment": ("fiscal", "payments"), "fiscal_settings": ("settings", "fiscal"),
    "fiscal_save_settings": "settings", "fiscal_check": ("settings", "fiscal"),
    # reports and accounting
    "report_revenue": ("reports", "accounting"), "report_visits": "reports", "report_debts": ("reports", "accounting"),
    "director_dashboard": "reports", "report_patients": "reports", "report_load": "reports", "report_conversion": "reports",
    "report_materials": ("reports", "accounting"), "kpi": "reports", "kpi_save": "reports",
    "director_settings": "reports", "director_settings_save": "reports",
    "acc_summary": "accounting", "expenses": "accounting", "save_expense": "accounting", "delete_expense": "accounting",
    "salary_schemes": "accounting", "save_salary_scheme": "accounting", "payroll": "accounting", "pay_salary": "accounting",
    "finmodel": "accounting", "finmodel_scenario": "accounting", "finmodel_brief": "accounting",
    # 3.4: profit and loss by months, the cash flow, the administrators' motivation, the week and month report
    "fin_pnl": "accounting", "fin_cashflow": "accounting", "motivation_rules": "accounting", "motivation_save": "accounting",
    "motivation_month": "accounting", "period_report": "accounting", "period_report_send": "accounting",
    # 3.4: the timesheet — everyone marks own arrival and sees own days; the whole clinic is checked in Api
    "time_me": ANY_USER, "time_clock": ANY_USER, "timesheet": ANY_USER,
    # 3.27: «Задачи» — one's own for everyone; setting and cancelling with the right
    "tasks": ANY_USER, "task_done": ANY_USER, "task_add": "tasks_assign", "task_cancel": "tasks_assign", "task_people": "tasks_assign",
    "time_mark_save": ("shifts_edit", "staff"), "timesheet_settings_save": ("shifts_edit", "staff"),
    # 3.29: «Моя смена» — the shift's checklist of each position («Графики работы» → «Чек-лист смены»)
    "shift_lists": ("shifts_edit", "staff"), "shift_list_save": ("shifts_edit", "staff"),
    # marketing
    "mk_summary": "marketing", "mk_sources": ("marketing", "patients_view", "patients_edit"), "save_mk_sources": "marketing",
    "mk_sources_report": "marketing", "call_list": "marketing", "log_call": "marketing",
    "set_patient_marketing": ("marketing", "patients_edit"),
    # CRM: requests, tasks, segments, after-visit survey
    "crm_summary": "marketing", "crm_tasks": "marketing", "crm_task_save": "marketing", "crm_task_done": "marketing",
    "crm_task_reopen": "marketing", "crm_task_delete": "marketing", "crm_leads": "marketing", "crm_lead": "marketing",
    "crm_lead_save": "marketing", "crm_lead_stage": "marketing", "crm_lead_link": "marketing",
    "crm_lead_patient": ("marketing", "patients_edit"), "crm_match": ("marketing", "patients_view"),
    "crm_funnel": ("marketing", "reports"), "crm_segments": "marketing", "crm_segment_run": "marketing",
    "crm_segment_save": "marketing", "crm_segment_delete": "marketing", "crm_settings": "marketing", "crm_settings_save": "marketing",
    "crm_review_save": "marketing", "crm_review_delete": "marketing", "crm_reviews": ("marketing", "reports"),
    "crm_review_queue": "marketing", "crm_patient": "marketing",
    # work schedules
    "shifts_month": ("schedule_view", "shifts_edit", "staff"), "save_shift": "shifts_edit", "fill_shifts": "shifts_edit",
    "clear_shifts": "shifts_edit",
    # SaaS platform: cloud sync, updates, moving a base in (director-only actions are checked again in Api).
    # 3.1: any employee may update the program (laptops work on their own; the file is signed and checked)
    "cloud_status": "settings", "cloud_join": "settings", "cloud_sync": "settings", "cloud_code": "settings",
    "cloud_leave": "settings", "cloud_revoke": "settings", "cloud_conflicts": "settings",
    "cloud_conflict_seen": "settings", "cloud_conflict_restore": "settings",
    # 3.13: the cloud of the stock (connecting is checked for the director in Api) and the QR for the phones
    "stock_cloud_status": ("settings", "stock_view", "stock_edit", "stock_ops", "stock_approve", "equipment"),
    "stock_cloud_phone": ("settings", "stock_view", "stock_edit", "stock_ops", "stock_approve", "equipment"),
    "stock_cloud_join": "settings", "stock_cloud_leave": "settings", "stock_cloud_invite": "settings",
    "phone_wifi_state": ("settings", "stock_view", "stock_edit", "stock_ops", "stock_approve", "equipment"),  # 3.19
    "phone_wifi_full": "settings",
    # 3.18.2: the tab connects by itself (a new clinic of the cloud only for the director, checked in Api)
    "stock_cloud_connect": ("settings", "stock_view", "stock_edit", "stock_ops", "stock_approve", "equipment"),
    "stock_cloud_sync": ("settings", "stock_edit", "stock_approve"),
    # 3.18.3: «Подключить мой телефон» — the employee signed in, for themselves (checked in Api); 3.25: every employee —
    # the phone is the workplace of every position, not only of the stock
    "stock_cloud_pair": ANY_USER,
    # 3.0: the clinic network (accepting a computer and merging laptops are checked for the director in Api)
    "dp_main_status": ANY_USER, "dp_main_claim": "settings",
    "dp_main_failover": "settings", "dp_main_resume": "settings", "dp_main_release": "settings",  # 3.21.1
    "p2p_status": "settings", "p2p_accept": "settings", "p2p_reject": "settings", "p2p_sync": ANY_USER,
    "p2p_join_other": "settings",
    "update_status": ANY_USER, "update_check": ANY_USER, "update_download": ANY_USER, "update_install": "settings",  # М20: and only in this computer's window
    "update_auto": ANY_USER, "update_auto_save": "settings",  # 3.21: the warning of an update by itself (this window only); the setting
    # 3.22: «Передача денежных средств» (who of the parties may do what is checked again in Api / cash_transfer.py)
    "cash_transfer_form": "cash_transfer", "cash_transfer_make": "cash_transfer",
    "cash_transfers": ("cash_transfer", "cash_receive", "cash_control"), "cash_transfer_info": ("cash_transfer", "cash_receive", "cash_control"),
    "cash_transfer_confirm": ("cash_receive", "cash_control"), "cash_transfer_reject": ("cash_receive", "cash_control"),
    "cash_transfer_return": ("cash_transfer", "cash_control"), "cash_transfer_printed": ("cash_transfer", "cash_receive", "cash_control"),
    "cash_transfer_file_add": ("cash_transfer", "cash_receive", "cash_control"),
    "cash_transfer_file_open": ("cash_transfer", "cash_receive", "cash_control"),
    "cash_transfer_report": ("cash_control", "cash_receive", "cash_transfer"), "cash_transfer_journal": ("cash_control", "cash_receive", "cash_transfer"),
    "import_preview": "settings", "import_run": "settings", "import_dp_all": "settings",
}

# Changes worth keeping in the action journal, with a human label.
AUDITED = {
    # 3.34 «База знаний»
    "kb_create": "Урок базы знаний", "kb_save": "Урок базы знаний изменён", "kb_version_new": "Новая версия урока",
    "kb_upload_end": "Видео урока", "kb_pdf_add": "PDF урока", "kb_pdf_remove": "PDF урока убран", "kb_subs_save": "Субтитры урока",
    "kb_send": "Урок отправлен на утверждение", "kb_approve": "Урок утверждён и опубликован", "kb_return": "Урок возвращён на доработку",
    "kb_archive": "Урок в архиве", "kb_delete": "Урок удалён", "kb_link_add": "Урок привязан к карточке",
    "kb_link_remove": "Урок отвязан от карточки", "kb_outside": "Урок вне клиники", "kb_storage_save": "Хранение видео базы знаний",
    "save_visit": "Запись на приём", "set_visit_status": "Статус приёма", "revert_visit": "Отмена изменения записи",
    "lab_save": "Заказ-наряд в лабораторию", "lab_status": "Статус заказ-наряда", "labs_save": "Лаборатория в справочнике",
    "lab_pay": "Оплата лаборатории", "loyalty_settings_save": "Настройки бонусов и сертификатов", "cert_sell": "Продажа сертификата",
    "cert_cancel": "Аннулирование сертификата", "bonus_adjust": "Ручное изменение бонусов", "family_save": "Семья пациента",
    "family_leave": "Выход из семьи", "sbp_settings_save": "QR-код СБП",    "taxcert_issue": "Справка для налогового вычета", "export_xlsx": "Выгрузка таблицы в Excel",
    "document_sign": "Подпись документа", "questionnaire_save": "Анкета о здоровье",
    "tablet_code": "Код подключения планшета", "tablet_revoke": "Отключение планшета", "tablet_send": "Задание на планшет",
    "file_add": "Файл в карте пациента", "file_update": "Описание файла пациента", "file_delete": "Удаление файла пациента",
    "files_inbox_import": "Снимки из визиографа в карту", "files_settings_save": "Папка снимков визиографа",
    "perio_save": "Пародонтограмма", "perio_delete": "Удаление пародонтограммы",
    "steril_save": "Цикл стерилизации", "steril_delete": "Удаление цикла стерилизации",
    "save_visit_series": "Повторяющиеся записи", "cancel_series": "Отмена серии записей",
    "waitlist_save": "Лист ожидания", "waitlist_done": "Запись из листа ожидания", "waitlist_remove": "Удаление из листа ожидания",
    "reminder_template_save": "Текст напоминания о визите",
    "dp_main_claim": "Обмен с Dentist Plus перенесён на этот компьютер",
    "dp_main_failover": "Автоматический переход обмена с Dentist Plus", "dp_main_resume": "Возобновлён вход в Dentist Plus",
    "dp_main_release": "Отправка в Dentist Plus без ожидания прежнего основного компьютера",
    "create_patient": "Новый пациент", "patient_edit": "Изменение карточки пациента", "add_note": "Примечание", "delete_note": "Удаление примечания",
    "save_record": "Лечение в медкарте", "delete_record": "Удаление лечения",
    "save_template": "Шаблон", "delete_template": "Удаление шаблона", "reset_template": "Сброс шаблона",
    "restore_templates": "Возврат встроенных шаблонов",
    "save_document": "Документ", "delete_document": "Удаление документа",
    "save_service": "Услуга в прайсе", "delete_service": "Удаление услуги", "import_services": "Импорт прайса",
    "save_invoice": "Счёт / план", "delete_invoice": "Удаление счёта", "plan_to_invoice": "Счёт по плану",
    "set_plan_status": "Статус плана", "plan_choose": "Выбор варианта плана",
    "plan_status_settings_save": "Настройки статусов планов лечения", "plan_call": "Звонок по брошенному плану лечения", "add_payment": "Оплата", "delete_payment": "Удаление оплаты",
    "mark_transferred": "Отметка переноса в DP", "dp_mark": "Медкарта: отметка «перенесено в Dentist Plus»",
    "dp_transfer_settings_save": "Настройки переноса медкарты в Dentist Plus", "retry_push": "Повтор отправки в DP", "force_push": "Отправка в DP несмотря на двойную запись",
    "save_settings": "Настройки", "test_connection": "Проверка подключения", "save_clinic": "Реквизиты клиники",
    "backup_now": "Резервная копия вручную", "backup_settings_save": "Настройки резервных копий",
    "backup_restore": "Восстановление базы из резервной копии",
    # 3.21.2: «delete_material» writes its own line «Удаление карточки материала» with the card's name (Api.delete_material)
    "save_material": "Материал в справочнике", "save_supplier": "Поставщик",
    "delete_supplier": "Удаление поставщика", "stock_receive": "Приход на склад", "stock_write_off": "Списание материалов",
    "stock_inventory": "Инвентаризация", "save_norms": "Нормы списания по услуге",
    "stock_location_save": "Место хранения (кабинет, филиал)", "stock_location_delete": "Место хранения закрыто",
    "stock_transfer": "Перемещение материалов", "stock_auto_settings_save": "Настройки списания по приёмам",
    "stock_visit_save": "Услуги приёма для списания", "stock_visit_confirm": "Списание материалов по приёмам Dentist Plus",
    "stock_visit_revert": "Отмена списания по приёму", "stock_visit_skip": "Приём: не списывать материалы",
    "stock_visit_restore": "Приём возвращён в черновики списания", "service_cost_save": "Себестоимость услуги",
    "stock_cost_settings_save": "Настройки себестоимости и материалов в ОПиУ",
    "save_equipment": "Оборудование", "equipment_event": "Обслуживание оборудования",
    "write_off_equipment": "Списание оборудования",
    "equipment_set": "Оборудование: место, состояние, ремонт", "equipment_inventory": "Инвентаризация оборудования",
    "equipment_inventory_batch": "Инвентаризация оборудования списком",
    "equipment_replace_plan": "Замена оборудования запланирована", "equipment_dispose": "Выбытие оборудования",
    "equipment_doc_add": "Документ оборудования", "equipment_doc_delete": "Документ оборудования убран",
    "equipment_photo_add": "Фото оборудования", "equipment_photo_main": "Главное фото оборудования",
    "equipment_photo_delete": "Фото оборудования убрано",
    # 3.33 «Инструменты»
    "instrument_save": "Инструмент", "instrument_receipt": "Поступление инструментов", "instrument_move": "Перемещение инструментов",
    "instrument_writeoff": "Списание инструментов", "instrument_to_equipment": "Инструмент возвращён в оборудование",
    "equipment_to_instruments": "Оборудование перенесено в инструменты", "instrument_set_save": "Набор инструментов",
    "instrument_set_mark": "Состояние набора инструментов", "instrument_set_delete": "Набор инструментов разобран",
    "instrument_settings_save": "Срок стерильности наборов", "media_upload_end": "Видео карточки",
    "media_pdf_add": "Инструкция карточки", "media_doc_delete": "Видео или инструкция убраны", "media_doc_rename": "Название видео",
    "equipment_settings_save": "Часы работы кресла в месяц",
    "stock_request_save": "Заявка на выдачу материалов", "stock_request_cancel": "Заявка на материалы отменена",
    "stock_request_reject": "Заявка на материалы отклонена", "stock_request_accept": "Заявка на материалы принята", "stock_use": "Расход материалов (медсестра — на согласование)",
    "stock_approval_decide": "Согласование списания материалов", "stock_approval_cancel": "Отмена списания на согласовании",
    "stock_approval_pass": "Закупка или недостача передана директору", "stock_limits_save": "Порог закупок и бюджет закупок",
    "stock_cloud_join": "Склад подключён к облаку (телефоны)", "stock_cloud_leave": "Склад отключён от облака",
    "stock_cloud_invite": "Код подключения другого компьютера к облаку склада",
    "stock_photo_set": "Фото материала или оборудования", "stock_photo_clear": "Фото материала или оборудования убрано",
    "amort_settings_save": "Амортизация оборудования в ОПиУ",
    "expenses_to_capex": "Расходы перенесены в «Покупку оборудования»",
    "equipment_refs_save": "Оборудование: категории и нормативы",
    "equipment_ref_save": "Оборудование: справочник", "equipment_module_save": "Оборудование: настройки модуля",
    "equipment_place_chair": "Оборудование: кресло кабинета",
    "equipment_doc_save": "Документ оборудования изменён", "equipment_doc_archive": "Документ оборудования: архив",
    "equipment_refs_import": "Оборудование: импорт справочников",
    "equipment_receipt_save": "Поступление оборудования", "equipment_receipt_accept": "Оборудование введено в эксплуатацию",
    "equipment_receipt_cancel": "Поступление оборудования отменено", "equipment_move_save": "Перемещение оборудования",
    "equipment_move_decide": "Перемещение оборудования: утверждение", "equipment_move_step": "Перемещение оборудования: этап",
    "equipment_move_cancel": "Перемещение оборудования отменено",
    "equipment_request_save": "Заявка на ремонт или ТО оборудования", "equipment_request_status": "Заявка на ремонт или ТО: статус",
    "equipment_plan_save": "График ТО оборудования", "equipment_plan_delete": "График ТО: строка убрана",
    "equipment_confirm": "Наличие оборудования подтверждено",
    "equipment_purchase_save": "План закупок оборудования", "equipment_purchase_status": "Закупка оборудования: статус, согласование",
    "equipment_purchase_offer_add": "Коммерческое предложение к закупке",
    "material_set": "Материал: минимум, оптимум, срок поставки, поставщик", "material_label": "Наклейка материала (штрихкод)",
    "material_doc_add": "Документ материала", "material_doc_delete": "Документ материала убран",
    "material_analog_add": "Аналог материала", "material_analog_delete": "Аналог материала убран",
    "stock_order_save": "Заказ поставщику", "stock_order_cancel": "Заказ поставщику отменён",
    "fiscal_open_shift": "Открытие смены на кассе", "fiscal_close_shift": "Закрытие смены (Z-отчёт)",
    "fiscal_x_report": "X-отчёт", "fiscal_retry": "Повтор чека", "fiscal_refund": "Чек возврата",
    "fiscal_for_payment": "Чек по оплате", "fiscal_save_settings": "Настройки кассы",
    "save_expense": "Расход", "delete_expense": "Удаление расхода", "save_salary_scheme": "Схема оплаты сотрудника",
    "pay_salary": "Выплата зарплаты", "save_mk_sources": "Источники пациентов", "log_call": "Звонок пациенту",
    "motivation_save": "Правила мотивации администраторов", "period_report_send": "Отчёт за неделю / месяц владельцу",
    "time_clock": "Отметка прихода / ухода", "time_mark_save": "Исправление табеля",
    "timesheet_settings_save": "Настройки табеля",
    "task_add": "Задача сотруднику", "task_done": "Задача сделана", "task_cancel": "Задача отменена",
    "set_patient_marketing": "Источник пациента", "save_shift": "Смена в графике", "fill_shifts": "Заполнение графика",
    "clear_shifts": "Очистка графика",
    "dictate": "Диктовка в медкарту", "speech_download": "Скачивание модели речи", "ai_settings_save": "Настройки ИИ",
    "p2p_accept": "Новый компьютер подключён к сети клиники", "p2p_reject": "Отклонено подключение компьютера",
    "p2p_join_other": "Запрос на объединение с другим компьютером клиники",
    "cloud_join": "Подключение к облаку клиники", "cloud_code": "Показан код подключения к облаку",
    "cloud_leave": "Отключение от облака", "cloud_revoke": "Отключение компьютера клиники от облака",
    "cloud_conflict_restore": "Возврат значения после синхронизации", "update_download": "Скачивание обновления",
    "update_install": "Установка обновления программы", "update_auto_save": "Настройка «Устанавливать обновления сами»",
    "import_run": "Перенос пациентов из файла",
    "import_dp_all": "Загрузка всех пациентов из Dentist Plus",
    "kpi_save": "План на месяц", "director_settings_save": "Число кресел для загрузки",
    "crm_task_save": "Задача CRM", "crm_task_done": "Задача CRM выполнена", "crm_task_reopen": "Задача CRM снова открыта",
    "crm_task_delete": "Удаление задачи CRM", "crm_lead_save": "Заявка", "crm_lead_stage": "Этап заявки",
    "crm_lead_link": "Заявка связана с пациентом", "crm_lead_patient": "Пациент из заявки",
    "crm_segment_save": "Сегмент пациентов", "crm_segment_delete": "Удаление сегмента", "crm_settings_save": "Настройки CRM",
    "crm_review_save": "Оценка визита", "crm_review_delete": "Удаление оценки визита",
    "treatment_pay": "Оплата лечения без услуг (ждёт сверки)", "treatment_link": "Оплата без услуг привязана к счёту",
    "treatment_unlink": "Оплата без услуг отвязана от счёта", "treatment_to_advance": "Оплата без услуг переведена в аванс",
    "deposit_use": "Оплата счёта из аванса", "refund": "Возврат денег пациенту", "schedule_save": "График платежей (рассрочка)",
    "schedule_delete": "Удаление графика платежей", "membership_type_save": "Вид абонемента",
    "membership_type_delete": "Вид абонемента убран из продажи", "membership_sell": "Продажа абонемента",
    "membership_cancel": "Аннулирование абонемента", "cash_shift_open": "Открытие кассовой смены",
    "cash_move": "Внесение или изъятие денег из кассы", "cash_shift_close": "Закрытие кассовой смены",
    "insurer_save": "Страховая компания", "ins_doc_save": "Полис или гарантийное письмо ДМС",
    "ins_doc_delete": "Удаление полиса или гарантийного письма", "registry_make": "Реестр для страховой",
    "registry_status": "Реестр отправлен в страховую", "registry_pay": "Оплата реестра страховой",
    "registry_delete": "Удаление реестра", "registry_xlsx": "Реестр для страховой в Excel",
    "local_ai_custom": "Модель клиники для ИИ на компьютере", "consent_give": "Согласие пациента на запись приёма",
    "consent_revoke": "Отзыв согласия на запись приёма", "teeth_voice": "Зубная формула голосом",
    "day_expense_save": "Расход за день", "day_expense_delete": "Удаление расхода за день",
    "day_report_send": "Отчёт за день отправлен на почту", "day_report_settings_save": "Настройки отчёта за день",
    "day_report_tg_invite": "Ссылка для нового получателя отчётов в Telegram",
    # М19
    "voice_enroll": "Образец голоса сотрудника", "voice_delete": "Удаление образца голоса",
    "local_ai_install": "Установка ИИ на компьютер", "local_ai_pull": "Скачивание модели ИИ",
    "local_ai_delete": "Удаление модели ИИ", "speech_use": "Выбор модели распознавания речи",
    "tablet_cancel": "Отмена задания на планшете",
    "patient": "Открыта карточка пациента", "file_get": "Открыт файл пациента",  # only the id (server.py: once in 10 min)
}

SESSION_IDLE = timedelta(hours=12)
PBKDF2_ROUNDS = 240_000
MAX_FAILS, LOCK_SECONDS = 5, 60
PIN_MAX_FAILS = 5
# 3.24.5: wrong PINs are counted per employee; a computer (one address for every employee at it) is stopped only after
# this many wrong PINs a minute — against guessing across many employees, never because one of them forgot the PIN
PIN_IP_MAX_FAILS = 20
PHONE_PIN_LEN = 6  # 3.13: the PIN of the stock app on a phone


def _weak_pin(pin: str) -> bool:
    """Same digits, a run up or down («123456», «987654») or a repeated pair/triple («121212», «123123»)."""
    return (len(set(pin)) <= 2 or pin in "01234567890123" or pin in "98765432109876"
            or pin[:3] == pin[3:] or pin[:2] * 3 == pin)


class AuthError(Exception):
    """Wrong credentials, expired session or missing permission. `code` is the HTTP status."""

    def __init__(self, message, code=401):
        super().__init__(message)
        self.code = code


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, rounds, salt, want = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(dk.hex(), want)
    except (ValueError, AttributeError):
        return False


_DUMMY = []


def _dummy_hash() -> str:
    if not _DUMMY:
        _DUMMY.append(hash_password(secrets.token_hex(8)))
    return _DUMMY[0]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clean_login(login) -> str:
    return str(login or "").strip().lower()


def _check_new_password(pw):
    pw = str(pw or "")
    if len(pw) < 6:
        raise AuthError("Пароль должен быть не короче 6 символов", 400)
    return pw


class Auth:
    def __init__(self, db):
        self.db = db
        _DB["db"] = db
        db.script(SCHEMA)
        have = {r[1] for r in db.conn.execute("PRAGMA table_info(users)")}
        for col in ("pin_hash TEXT", "pin_fails INTEGER DEFAULT 0",  # quick sign-in on a shared computer
                    "phone_pin_hash TEXT", "phone_pin_at TEXT",  # 3.13: the personal PIN of the stock app on a phone
                    "writeoff_approve INTEGER"):  # 3.28: «Может утверждать списания» of this employee (NULL: as the position)
            if col.split()[0] not in have:
                db.conn.execute(f"ALTER TABLE users ADD COLUMN {col}")
        # 3.7.2: before, «Проверка подключения» wrote the API login and password into the journal — wipe them
        db.conn.execute("UPDATE audit SET detail='' WHERE action='Проверка подключения' AND COALESCE(detail, '')<>''")
        db.conn.commit()
        self._fails: dict[str, list] = {}
        self._flock = threading.Lock()

    # ------------------------------------------------------------- helpers --
    def has_users(self) -> bool:
        return bool(self.db.one("SELECT 1 AS x FROM users LIMIT 1"))

    @staticmethod
    def effective_perms(user: dict) -> list[str]:
        if user.get("role") == "director":
            return list(PERM_KEYS)
        perms = Auth._position_perms(user)
        # 3.28: the client's rule — a write-off of a nurse is approved by a manager with the tick or by the управляющий; the
        # director takes the tick away from one manager (or gives it to one storekeeper) without touching the position
        tick = _tick(user.get("writeoff_approve"))
        if tick is not None and tick != ("stock_approve" in perms):
            perms = [p for p in PERM_KEYS if (p in perms or (tick and p == "stock_approve")) and (tick or p != "stock_approve")]
        return perms

    @staticmethod
    def _position_perms(user: dict) -> list[str]:
        """The rights of the position or of the employee's own list, before the tick of the write-offs."""
        role = roles().get(user.get("role") or "") or {"perms": []}
        if user.get("perms"):
            try:
                v = json.loads(user["perms"]) if isinstance(user["perms"], str) else None
            except ValueError:
                v = None
            if isinstance(v, list):           # saved before 2.14: a plain list
                return _merge(v, PERM_KEYS_2_13, role["perms"])
            if isinstance(v, dict):
                return _merge(v.get("perms") or [], v.get("known") or PERM_KEYS_2_13, role["perms"])
        return list(role["perms"])

    def public_user(self, u: dict) -> dict:
        return {"id": u["id"], "login": u["login"], "name": u["name"], "position": u.get("position") or "",
                "role": u.get("role") or "", "role_title": (roles().get(u.get("role") or "") or {}).get("title", ""),
                "status": u["status"], "doctor_id": u.get("doctor_id"), "custom_perms": bool(u.get("perms")),
                "has_pin": bool(u.get("pin_hash")),
                "has_phone_pin": bool(u.get("phone_pin_hash")), "phone_pin_at": u.get("phone_pin_at") or "",
                "perms": self.effective_perms(u), "created_at": u.get("created_at"), "last_login": u.get("last_login"),
                # 3.28: «Может утверждать списания» — the director's own choice (None: as the position or the employee's list)
                "writeoff_approve": _tick(u.get("writeoff_approve"))}

    def log(self, user, action, detail="", ip=""):
        uid = user["id"] if user else None
        name = user["name"] if user else ""
        with self.db.tx() as c:
            c.execute("INSERT INTO audit(at, user_id, user_name, action, detail, ip) VALUES(?,?,?,?,?,?)",
                      (_now(), uid, name, action, str(detail)[:500], ip))

    def _throttle(self, key, limit=MAX_FAILS):
        """Count the attempt now, under the lock: parallel requests cannot all see «no fails yet».
        Returns its mark; `_passed` gives it back when the attempt turns out right."""
        with self._flock:
            now = time.time()
            t = [x for x in self._fails.get(key, []) if now - x < LOCK_SECONDS]
            if len(t) >= limit:
                self._fails[key] = t
                raise AuthError(f"Слишком много неудачных попыток. Подождите {LOCK_SECONDS} секунд.", 429)
            t.append(now)
            self._fails[key] = t
            return now

    def _passed(self, key, mark):
        with self._flock:
            t = self._fails.get(key, [])
            if mark in t:
                t.remove(mark)

    def _fail(self, key):
        """The attempt was already counted by `_throttle`."""

    def _new_session(self, user, ip, agent):
        token = secrets.token_urlsafe(32)
        now = _now()
        with self.db.tx() as c:
            c.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)", (_token_hash(token), user["id"], now, now, ip, agent[:200]))
            c.execute("UPDATE users SET last_login=? WHERE id=?", (now, user["id"]))
            # forget sessions idle for longer than allowed
            c.execute("DELETE FROM sessions WHERE last_seen < ?", ((datetime.now() - SESSION_IDLE).strftime("%Y-%m-%d %H:%M:%S"),))
        return token

    # -------------------------------------------------------------- public --
    def state(self, token, is_local):
        user = self.user_for(token, touch=False) if token else None
        import config
        return {"brand": config.BRAND, "version": config.VERSION,
                # 3.0: a computer that joined the clinic gets the director from the others, never makes a second one
                "has_users": self.has_users(), "can_bootstrap": not self.has_users() and is_local
                and not config.load_settings().get("clinic_member"),
                "has_pins": bool(self.db.one("SELECT 1 AS x FROM users WHERE status='active' AND pin_hash IS NOT NULL LIMIT 1")),
                "user": self.public_user(user) if user else None,
                "roles": [{"key": k, "title": v["title"], "perms": v["perms"], "base": v["base"], "builtin": v["builtin"]}
                          for k, v in roles().items()],
                "perm_list": [{"key": k, "title": t} for k, t in PERMS],
                "perm_groups": [{"title": t, "keys": keys} for t, keys in PERM_GROUPS]}

    def bootstrap(self, f, ip, agent, is_local):
        """First start: the person at the server computer creates the director account."""
        if self.has_users():
            raise AuthError("Учётная запись директора уже создана. Войдите или подайте заявку.", 403)
        if not is_local:
            raise AuthError("Первую учётную запись (директора) можно создать только на компьютере-сервере.", 403)
        import config
        if config.load_settings().get("clinic_member"):
            raise AuthError("Компьютер подключён к клинике: учётные записи придут с других компьютеров. Подождите минуту.", 403)
        login, name = _clean_login(f.get("login")), str(f.get("name") or "").strip()
        if not login or not name:
            raise AuthError("Укажите имя и логин", 400)
        pw = _check_new_password(f.get("password"))
        with self.db.tx() as c:
            c.execute("INSERT INTO users(login, name, position, role, pass_hash, status, created_at, approved_at) "
                      "VALUES(?,?,?,?,?,?,?,?)", (login, name, str(f.get("position") or "Директор"), "director",
                                                  hash_password(pw), "active", _now(), _now()))
        user = self.db.one("SELECT * FROM users WHERE login=?", (login,))
        self.log(user, "Создана учётная запись директора", ip=ip)
        return {"token": self._new_session(user, ip, agent), "user": self.public_user(user)}

    def register(self, f, ip):
        if not self.has_users():
            raise AuthError("Сначала на компьютере-сервере нужно создать учётную запись директора.", 403)
        login, name = _clean_login(f.get("login")), str(f.get("name") or "").strip()
        if not login or not name:
            raise AuthError("Укажите ФИО и логин", 400)
        if len(login) < 3 or any(ch.isspace() for ch in login):
            raise AuthError("Логин: от 3 символов, без пробелов", 400)
        pw = _check_new_password(f.get("password"))
        mark = self._throttle("reg:" + ip)
        ph = hash_password(pw)  # М19: before the check — a taken login answers no faster than a free one
        if self.db.one("SELECT 1 AS x FROM users WHERE login=?", (login,)):
            # the person must learn the login is taken to pick another; guessing is held by the throttle (5 a minute per address)
            self._fail("reg:" + ip)
            raise AuthError("Такой логин уже занят", 409)
        self._passed("reg:" + ip, mark)
        wanted = f.get("role") if f.get("role") in roles() and f.get("role") != "director" else ""
        with self.db.tx() as c:
            c.execute("INSERT INTO users(login, name, position, role, pass_hash, status, created_at) VALUES(?,?,?,?,?,?,?)",
                      (login, name, str(f.get("position") or "").strip(), wanted, ph, "pending", _now()))
        user = self.db.one("SELECT * FROM users WHERE login=?", (login,))
        self.log(user, "Заявка на регистрацию", f"{name}, {f.get('position') or ''}", ip)
        return {"ok": True, "message": "Заявка отправлена. Войти можно будет после одобрения директором."}

    def login(self, login, password, ip, agent):
        login = _clean_login(login)
        key = f"{login}|{ip}"
        mark = self._throttle(key)
        u = self.db.one("SELECT * FROM users WHERE login=?", (login,))
        # М19: an unknown login costs the same PBKDF2 as a known one — the answer time does not tell which logins exist
        if not check_password(str(password or ""), u["pass_hash"] if u else _dummy_hash()) or not u:
            self._fail(key)
            self.log(None, "Неудачный вход", login, ip)
            raise AuthError("Неверный логин или пароль")
        self._passed(key, mark)
        if u["status"] == "pending":
            raise AuthError("Заявка ещё не одобрена директором", 403)
        if u["status"] != "active":
            raise AuthError("Учётная запись заблокирована. Обратитесь к директору.", 403)
        self.log(u, "Вход", ip=ip)
        if u.get("pin_fails"):
            with self.db.tx() as c:
                c.execute("UPDATE users SET pin_fails=0 WHERE id=?", (u["id"],))
        return {"token": self._new_session(u, ip, agent), "user": self.public_user(u)}

    # ------------------------------------------------------------ PIN code --
    def pin_users(self):
        """Who can sign in with a PIN on this computer: names only, for the tiles of the sign-in screen."""
        return [{"id": u["id"], "name": u["name"], "position": u.get("position") or (roles().get(u.get("role") or "") or {}).get("title", ""),
                 "locked": (u.get("pin_fails") or 0) >= PIN_MAX_FAILS}
                for u in self.db.q("SELECT * FROM users WHERE status='active' AND pin_hash IS NOT NULL ORDER BY name")]

    def pin_login(self, uid, pin, ip, agent):
        # 3.24.5: one employee's wrong PINs never stop the others at the same computer (all of them come from one address):
        # the employee is counted on their own key, the address only against guessing across many employees
        ip_key = f"pin|{ip}"
        ip_mark = self._throttle(ip_key, PIN_IP_MAX_FAILS)
        try:
            u = self.db.one("SELECT * FROM users WHERE id=?", (int(uid),))
        except (TypeError, ValueError):
            u = None
        if not u or u["status"] != "active" or not u.get("pin_hash"):
            raise AuthError("Для этого сотрудника вход по ПИН-коду не включён — войдите по паролю")
        locked = f"ПИН-код заблокирован после {PIN_MAX_FAILS} ошибок. Войдите по логину и паролю — ПИН снова заработает."
        if (u.get("pin_fails") or 0) >= PIN_MAX_FAILS:  # said as it is, never «Подождите 60 секунд»: waiting does not unlock it
            self._passed(ip_key, ip_mark)
            raise AuthError(locked, 403)
        key = f"pin|{u['id']}|{ip}"
        try:
            mark = self._throttle(key)
        except AuthError:
            self._passed(ip_key, ip_mark)
            raise
        # take the attempt before the slow check: parallel requests cannot all see «0 fails»
        with self.db.tx() as c:
            took = c.execute("UPDATE users SET pin_fails=COALESCE(pin_fails,0)+1 WHERE id=? AND COALESCE(pin_fails,0)<?",
                             (u["id"], PIN_MAX_FAILS)).rowcount == 1
        if not took:  # locked already: no PIN was checked, so neither the address nor the employee spends an attempt
            self._passed(key, mark)
            self._passed(ip_key, ip_mark)
            raise AuthError(locked, 403)
        if not check_password(str(pin or ""), u["pin_hash"]):
            self._fail(key)
            left = PIN_MAX_FAILS - ((self.db.one("SELECT pin_fails FROM users WHERE id=?", (u["id"],)) or {}).get("pin_fails") or 0)
            self.log(None, "Неверный ПИН-код", u["name"], ip)
            raise AuthError("Неверный ПИН-код" + (f". Осталось попыток: {left}" if left > 0 else
                                                  ". ПИН заблокирован — войдите по логину и паролю"))
        self._passed(key, mark)
        self._passed(ip_key, ip_mark)
        with self.db.tx() as c:
            c.execute("UPDATE users SET pin_fails=0 WHERE id=?", (u["id"],))
        self.log(u, "Вход по ПИН-коду", ip=ip)
        return {"token": self._new_session(u, ip, agent), "user": self.public_user(u)}

    def set_pin(self, user, password, pin):
        if not check_password(str(password or ""), user["pass_hash"]):
            raise AuthError("Пароль указан неверно", 400)
        pin = str(pin or "").strip()
        if not re.fullmatch(r"\d{4,6}", pin):
            raise AuthError("ПИН-код — от 4 до 6 цифр", 400)
        if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
            raise AuthError("Слишком простой ПИН-код (одинаковые цифры или подряд) — выберите другой", 400)
        with self.db.tx() as c:
            c.execute("UPDATE users SET pin_hash=?, pin_fails=0 WHERE id=?", (hash_password(pin), user["id"]))
        self.log(user, "Установлен ПИН-код")
        return True

    def clear_pin(self, user):
        with self.db.tx() as c:
            c.execute("UPDATE users SET pin_hash=NULL, pin_fails=0 WHERE id=?", (user["id"],))
        self.log(user, "ПИН-код отключён")
        return True

    # ---------------------------------------------- 3.13: the PIN of the phone --
    def new_phone_pin(self, user, password):
        """The personal PIN of the stock app on a phone: 6 random digits, shown once — only its hash is kept (and goes to the
        other computers and, later, to the cloud of the stock, which checks it). A new one replaces the old one."""
        if not check_password(str(password or ""), user["pass_hash"]):
            raise AuthError("Пароль указан неверно", 400)
        while True:
            pin = f"{secrets.randbelow(10 ** PHONE_PIN_LEN):0{PHONE_PIN_LEN}d}"
            if not _weak_pin(pin):
                break
        at = _now()
        with self.db.tx() as c:
            c.execute("UPDATE users SET phone_pin_hash=?, phone_pin_at=? WHERE id=?", (hash_password(pin), at, user["id"]))
        self.log(user, "ПИН-код телефона " + ("изменён" if user.get("phone_pin_hash") else "создан"))
        return {"pin": pin, "at": at}

    def staff_phone_pin_reset(self, actor, uid):
        """The director takes the phone PIN away (a lost phone, a PIN someone saw); the employee makes a new one. 3.18.3: the time
        of the reset stays (`phone_pin_at` with no hash) — the cloud of the stock disconnects the phones bound to the person."""
        try:
            u = self.db.one("SELECT * FROM users WHERE id=?", (int(uid),))
        except (TypeError, ValueError):
            u = None
        if not u:
            raise AuthError("Сотрудник не найден", 404)
        if self._not_director(actor) and u["role"] == "director":
            raise AuthError("ПИН-код директора может сбросить только директор", 403)
        with self.db.tx() as c:
            c.execute("UPDATE users SET phone_pin_hash=NULL, phone_pin_at=? WHERE id=?", (_now(), u["id"]))
        self.log(actor, "Сброс ПИН-кода телефона и отключение телефонов", u["name"])
        return True

    def logout(self, token):
        user = self.user_for(token, touch=False)
        with self.db.tx() as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token or ""),))
        if user:
            self.log(user, "Выход")
        return True

    def user_for(self, token, touch=True):
        if not token:
            return None
        th = _token_hash(token)
        s = self.db.one("SELECT * FROM sessions WHERE token_hash=?", (th,))
        if not s:
            return None
        if datetime.strptime(s["last_seen"], "%Y-%m-%d %H:%M:%S") < datetime.now() - SESSION_IDLE:
            with self.db.tx() as c:
                c.execute("DELETE FROM sessions WHERE token_hash=?", (th,))
            return None
        u = self.db.one("SELECT * FROM users WHERE id=?", (s["user_id"],))
        if not u or u["status"] != "active":
            return None
        if touch:
            with self.db.tx() as c:
                c.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (_now(), th))
        return u

    def require(self, token, method):
        """Return the user allowed to call `method`, or raise AuthError."""
        user = self.user_for(token)
        if not user:
            raise AuthError("Войдите в программу заново")
        need = METHOD_PERMS.get(method)
        if need is None:
            raise AuthError("Действие недоступно", 403)
        if need == ANY_USER:
            return user
        perms = set(self.effective_perms(user))
        needs = need if isinstance(need, tuple) else (need,)
        if not perms.intersection(needs):
            raise AuthError("Недостаточно прав для этого действия. Обратитесь к директору.", 403)
        return user

    def change_password(self, user, old, new):
        if not check_password(str(old or ""), user["pass_hash"]):
            raise AuthError("Текущий пароль указан неверно", 400)
        pw = _check_new_password(new)
        with self.db.tx() as c:
            c.execute("UPDATE users SET pass_hash=? WHERE id=?", (hash_password(pw), user["id"]))
        self.log(user, "Смена пароля")
        return True

    # ---------------------------------------------------- staff management --
    def staff_list(self):
        return [self.public_user(u) for u in self.db.q(
            "SELECT * FROM users ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'active' THEN 1 ELSE 2 END, name")]

    def _directors_left(self, except_id):
        return self.db.one("SELECT COUNT(*) AS n FROM users WHERE role='director' AND status='active' AND id<>?",
                           (except_id,))["n"]

    def _not_director(self, actor):
        return bool(actor) and actor.get("role") != "director"

    def _only_grant_own(self, actor, granted):
        """The right «Сотрудники» is not the director: nobody gives rights they do not have themselves."""
        if self._not_director(actor):
            extra = set(granted) - set(self.effective_perms(actor))
            if extra:
                titles = dict(PERMS)
                raise AuthError("Нельзя выдать права, которых нет у вас: " +
                                ", ".join(titles.get(p, p) for p in sorted(extra)), 403)

    def staff_save(self, actor, f):
        uid = int(f.get("id") or 0)
        u = self.db.one("SELECT * FROM users WHERE id=?", (uid,))
        if not u:
            raise AuthError("Сотрудник не найден", 404)
        role = f.get("role", u["role"])
        all_roles = roles()
        if role not in all_roles:
            raise AuthError("Выберите должность", 400)
        status = f.get("status", u["status"])
        if status not in ("active", "blocked", "pending"):
            raise AuthError("Неизвестный статус", 400)
        if self._not_director(actor) and (u["role"] == "director" or role == "director"):
            raise AuthError("Назначать директора и менять учётную запись директора может только директор", 403)
        if u["role"] == "director" and (role != "director" or status != "active") and not self._directors_left(uid):
            raise AuthError("В программе должен остаться хотя бы один директор", 400)
        perms = f.get("perms")
        perms_json = (json.dumps({"perms": [p for p in perms if p in PERM_KEYS], "known": PERM_KEYS})
                      if isinstance(perms, list) and role != "director" else None)
        # 3.28: «Может утверждать списания» — kept only where it differs from the position (or the employee's own list)
        tick = _tick(f["writeoff_approve"]) if "writeoff_approve" in f else _tick(u.get("writeoff_approve"))
        if role == "director" or (tick is not None and tick == ("stock_approve" in self._position_perms({"role": role, "perms": perms_json}))):
            tick = None
        if status == "active":
            had = set(self.effective_perms(u)) if u["status"] == "active" else set()
            self._only_grant_own(actor, set(self.effective_perms({"role": role, "perms": perms_json, "writeoff_approve": tick})) - had)
        approved = u["status"] == "pending" and status == "active"
        with self.db.tx() as c:
            c.execute("UPDATE users SET name=?, position=?, role=?, perms=?, status=?, doctor_id=?, writeoff_approve=?, "
                      "approved_at=COALESCE(?, approved_at), approved_by=COALESCE(?, approved_by) WHERE id=?",
                      (str(f.get("name") or u["name"]).strip(), str(f.get("position", u["position"]) or "").strip(), role,
                       perms_json, status, f.get("doctor_id") or None, None if tick is None else int(tick),
                       _now() if approved else None, actor["id"] if approved else None, uid))
            if status != "active":
                c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        what = "Заявка одобрена" if approved else "Блокировка" if status == "blocked" else "Изменены права сотрудника"
        tick_was = "stock_approve" in self.effective_perms(u)
        tick_now = "stock_approve" in self.effective_perms({"role": role, "perms": perms_json, "writeoff_approve": tick})
        note = "" if tick_was == tick_now else " · может утверждать списания" if tick_now else " · не утверждает списания"
        self.log(actor, what, f"{u['name']} → {all_roles[role]['title']}{note}", "")
        return self.public_user(self.db.one("SELECT * FROM users WHERE id=?", (uid,)))

    # ----------------------------------------------- 2.14: positions and their rights --
    def roles_list(self):
        rs = roles(self.db)
        n = {r["role"]: r["n"] for r in self.db.q("SELECT role, COUNT(*) AS n FROM users WHERE status<>'blocked' GROUP BY role")}
        return {"roles": [{"key": k, **v, "people": n.get(k, 0), "default": ROLES.get(v["base"], {}).get("perms", []),
                           "locked": k == "director"} for k, v in rs.items()],
                "perm_list": [{"key": k, "title": t} for k, t in PERMS],
                "perm_groups": [{"title": t, "keys": keys} for t, keys in PERM_GROUPS], "bases": BASE_ROLES}

    def role_save(self, actor, f):
        """The director changes what a position may see and do, or makes a new one («Старший администратор»)."""
        f = f or {}
        key = str(f.get("key") or "").strip()
        if key == "director":
            raise AuthError("У директора все права — их нельзя изменить", 400)
        rs = roles(self.db)
        title = str(f.get("title") or "").strip()[:60]
        if key and key not in rs:
            raise AuthError("Должность не найдена", 404)
        if not title:
            raise AuthError("Напишите название должности", 400)
        if any(v["title"].lower() == title.lower() and k != key for k, v in rs.items()):
            raise AuthError("Такая должность уже есть", 400)
        base = key if key in ROLES else (f.get("base") if f.get("base") in BASE_ROLES else (rs.get(key) or {}).get("base") or "")
        if base not in BASE_ROLES:
            raise AuthError("Выберите, на какую роль похожа должность", 400)
        perms = [p for p in (f.get("perms") or []) if p in PERM_KEYS]
        self._only_grant_own(actor, set(perms) - set((rs.get(key) or {}).get("perms") or []))
        if key and key == (actor or {}).get("role") and "staff" not in perms:
            raise AuthError("Нельзя убрать у своей должности право «Сотрудники» — иначе вы не сможете вернуть его", 400)
        new = not key
        key = key or "p_" + secrets.token_hex(4)
        sort = int(f.get("sort") or 0) if str(f.get("sort") or "0").lstrip("-").isdigit() else 0
        with self.db.tx() as c:
            c.execute("""INSERT INTO staff_roles(key, title, base, perms, known, sort, updated_at) VALUES(?,?,?,?,?,?,?)
                         ON CONFLICT(key) DO UPDATE SET title=excluded.title, base=excluded.base, perms=excluded.perms,
                         known=excluded.known, sort=excluded.sort, updated_at=excluded.updated_at""",
                      (key, title, base, json.dumps(perms), json.dumps(PERM_KEYS), sort, _now()))
        self.log(actor, "Новая должность" if new else "Изменены права должности", f"{title}: {len(perms)} прав")
        return {"key": key, **roles(self.db)[key]}

    def role_reset(self, actor, key):
        """A built-in position back to what the program gives it by default."""
        key = str(key or "")
        if key not in ROLES or key == "director":
            raise AuthError("Вернуть можно только встроенную должность", 400)
        self._only_grant_own(actor, set(ROLES[key]["perms"]) - set(roles(self.db)[key]["perms"]))
        with self.db.tx() as c:
            c.execute("DELETE FROM staff_roles WHERE key=?", (key,))
        self.log(actor, "Права должности как в программе", ROLES[key]["title"])
        return {"key": key, **roles(self.db)[key]}

    def role_delete(self, actor, key):
        key = str(key or "")
        rs = roles(self.db)
        if key not in rs or key in ROLES:
            raise AuthError("Удалить можно только свою должность", 400)
        n = self.db.one("SELECT COUNT(*) AS n FROM users WHERE role=?", (key,))["n"]
        if n:
            raise AuthError(f"На этой должности {n} сотр. — сначала переведите их на другую", 400)
        with self.db.tx() as c:
            c.execute("DELETE FROM staff_roles WHERE key=?", (key,))
        self.log(actor, "Удалена должность", rs[key]["title"])
        return True

    def staff_reject(self, actor, uid):
        u = self.db.one("SELECT * FROM users WHERE id=?", (int(uid),))
        if not u or u["status"] != "pending":
            raise AuthError("Заявка не найдена", 404)
        with self.db.tx() as c:
            c.execute("DELETE FROM users WHERE id=?", (u["id"],))
        self.log(actor, "Заявка отклонена", u["name"])
        return True

    def staff_reset_password(self, actor, uid, new):
        u = self.db.one("SELECT * FROM users WHERE id=?", (int(uid),))
        if not u:
            raise AuthError("Сотрудник не найден", 404)
        if self._not_director(actor) and u["role"] == "director":
            raise AuthError("Пароль директора может сбросить только директор", 403)
        pw = _check_new_password(new)
        with self.db.tx() as c:
            c.execute("UPDATE users SET pass_hash=? WHERE id=?", (hash_password(pw), u["id"]))
            c.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        self.log(actor, "Сброс пароля", u["name"])
        return True

    def audit_list(self, day=None, user_id=None, limit=500):
        sql, args = "SELECT * FROM audit WHERE 1=1", []
        if day:
            sql += " AND substr(at,1,10)=?"
            args.append(day)
        if user_id:
            sql += " AND user_id=?"
            args.append(int(user_id))
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(int(limit))
        return self.db.q(sql, args)
