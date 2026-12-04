"""2.13 (14.1): the AI assistant in the corner of the screen.

«Кто у меня завтра?», «Сколько выручки у Гусевой за октябрь?», «Найди пациентов без гигиены больше 6 месяцев»,
«Запиши Петрову на четверг к Гусевой» — the answer is made by the program from its own data, with the rights of the
employee who asks (the same permissions as the screens). Changes (a booking, a task, a note) are only proposed:
the employee presses «Да», and the normal method of the program does it, with its own check of rights and the
action journal.

How a question is understood: simple rules first (they work without the AI and without the internet); if the rules
do not know the question and the AI is on, the model picks one of the tools below and its parameters (it sees the
question only, never patient data). A general question («как объяснить пациенту, что такое пульпит») is answered
by the model in plain words, marked «ответ ИИ — проверьте».

«Как…» and «где…» about the program («как дать задание медсестре?») are answered from the guide (its chapter and the
points of its section, a button that opens it), never with a proposed change. «Поставь задачу медсестре: …» sets a task
for an employee (3.27 «Задачи», with «Задачи сотрудникам: ставить»). What the model fills in its fields is kept only when
the question says it: a surname, a date, a time or a task's text that is not in the question is dropped — a small model
used to invent a patient, a doctor and a day for a question that named none."""
from __future__ import annotations

import calendar
import json
import math
import re
import uuid
from datetime import date, datetime, timedelta

import ai
from reports import status_kind

WD_RE = [r"понедельник\w{0,2}", r"вторник\w{0,2}", r"сред[ауеы]", r"четверг\w{0,2}", r"пятниц[ауеы]", r"суббот[ауеы]", r"воскресень[еяю]"]  # «до пятницы» too
WD_SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
MONTH_RE = [r"январ[ьяе]", r"феврал[ьяе]", r"март[ае]?", r"апрел[ьяе]", r"ма[йяе]", r"июн[ьяе]", r"июл[ьяе]", r"август[ае]?",
            r"сентябр[ьяе]", r"октябр[ьяе]", r"ноябр[ьяе]", r"декабр[ьяе]"]
MONTHS_ANY = "(" + "|".join(f"(?:{m})" for m in MONTH_RE) + ")"
MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
NUM_WORDS = {"один": 1, "одну": 1, "одна": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6, "семь": 7,
             "восемь": 8, "девять": 9, "десять": 10, "двенадцать": 12, "полгода": 6, "год": 12}

# tool: (who may use it — any of these rights, what it does — for the help and for the model)
TOOLS = {
    "schedule": (("schedule_view",), "расписание на день или несколько дней, можно по врачу («кто у меня завтра»)"),
    "patient": (("patients_view",), "карточка пациента: телефон, последний и следующий визит, долг, планы"),
    "revenue": (("reports", "accounting"), "выручка (поступления) клиники, врача или пациента за период"),
    "debts": (("reports", "accounting", "payments"), "кто должен клинике"),
    "segment": (("marketing",), "списки пациентов: без гигиены или без визита N месяцев, именинники, с незавершённым планом"),
    "tasks": (("marketing",), "мои задачи CRM на сегодня и просроченные"),
    "stock": (("stock_view", "stock_edit"), "что заканчивается на складе и у чего истекает срок"),
    "week": (("reports",), "сводка за прошлую неделю для директора"),
    "book": (("schedule_edit",), "записать пациента к врачу на день и время"),
    "task": (("marketing",), "задача CRM по пациенту: перезвонить, напомнить пациенту, пригласить"),
    "staff_task": (("tasks_assign",), "поставить задачу сотруднику клиники (медсестре, администратору, врачу): что сделать и к какому сроку"),
    "note": (("patients_edit",), "записать примечание в карточку пациента"),
    "translate": (("docs", "marketing", "medcard_edit", "patients_edit", "schedule_edit"),
                  "перевести сообщение или текст для пациента на другой язык (нужен ИИ)"),
    "howto": ((), "как сделать что-то в самой программе, где найти раздел или кнопку («как дать задание медсестре?», "
                  "«где поменять ПИН-код?»)"),
}
ACTIONS = ("book", "task", "staff_task", "note")  # the tools that propose a change
EXAMPLES = [("Кто у меня завтра?", "schedule"), ("Расписание Гусевой на четверг", "schedule"), ("Выручка за октябрь", "revenue"),
            ("Сколько заплатила Петрова в этом году?", "revenue"), ("Пациенты без гигиены больше 6 месяцев", "segment"),
            ("Кто должен клинике?", "debts"), ("Запиши Петрову на четверг к Гусевой в 15:00", "book"),
            ("Напомни перезвонить Иванову через неделю", "task"),
            ("Поставь задачу медсестре: проверить стерилизатор завтра до 12:00", "staff_task"),
            ("Что заканчивается на складе?", "stock"), ("Сводка за неделю", "week"), ("Как подключить телефон?", "howto")]

ROUTE_TASK = (
    "Определи, что просит сотрудник клиники, и верни ТОЛЬКО JSON без пояснений: "
    '{"tool": "", "name": "", "doctor": "", "date": "", "date_to": "", "time": "", "months": 0, "service": "", "text": ""}. '
    "tool — одно из: " + "; ".join(f"{k} — {v[1]}" for k, v in TOOLS.items()) + "; free — вопрос о стоматологии или общий "
    "вопрос, на который можно ответить без данных клиники (что такое пульпит, как объяснить пациенту, чем отличается…). "
    "name — фамилия пациента как в вопросе, doctor — фамилия врача, date и date_to — даты ГГГГ-ММ-ДД (сегодня {today}, {wd}), "
    "time — ЧЧ:ММ, months — число месяцев (год = 12), service — услуга (например «гигиена»), text — текст задачи или примечания. "
    "Пиши в поля только то, что есть в вопросе, ничего не придумывай; пустые поля оставь пустыми. Вопрос «как…» или «где…» "
    "о работе в программе — howto, а не задача. Примеры: «Кто у Орлова в среду?» → {\"tool\": \"schedule\", \"doctor\": \"Орлов\"}; "
    "«Сколько принесла Иванова за год?» → {\"tool\": \"revenue\", \"name\": \"Иванова\"}; "
    "«Как дать задание медсестре?» → {\"tool\": \"howto\"}; "
    "«Почему болит зуб после пломбы?» → {\"tool\": \"free\"}.")

# «как…» about the program: the question's form, and the words that make it a dental question instead (answered as «free»)
HOWTO_RE = re.compile(r"^(?:а\s+|и\s+|скажи\w*,?\s+|подскаж\w*,?\s+|расскаж\w*,?\s+|объясни\w*,?\s+)?"
                      r"(?:как|где|куда|откуда|каким\s+образом|можно\s+ли|могу\s+ли|что\s+нужно,?\s+чтобы|что\s+делать,?\s+если)\b")
MED_RE = re.compile(r"пульп|кари[её]с|зуб|имплант|болит|боль\b|лечени|пломб|анестез|коронк|десн|удалени|периодонт|гингив|протез|"
                    r"брекет|отбел|кровоточ|опух|флюс|антибиот|обезбол|лунк|прикус|эмал|нерв")
PROG_RE = re.compile(r"кнопк|раздел|вкладк|экран|програм|настро|окн[оае]|меню|печат|задач|задани|поруч|запис|отмет|телефон|"
                     r"парол|пин\b|пин-|логин|войти|вход|выйти|сотрудн|касс|сч[её]т|оплат|склад|материал|отч[её]т|табел|смен|"
                     r"график|руководств|обновл|dentist|crm|црм|qr|сертификат|бонус|скидк|прайс|шаблон|документ|медкарт|"
                     r"формул|карточк|прав[аох]|должност|план\w* лечени|копи|фото|снимок|снимк")
STAFF_TASK_RE = re.compile(r"задач|задани|поруч")
# a position named in a task: «задачу медсестре» is an employee's task even when nobody of that position has a login yet
ROLE_RE = re.compile(r"медсестр|администратор|ассистент|\bврач[уа]?\b|кладовщ|бухгалтер|менеджер|директор|управляющ|санитар|"
                     r"техник|сотрудник|коллег")
STAFF_DENIED = ("Ставить задачи сотрудникам может тот, у кого есть право «Задачи сотрудникам: ставить». Его даёт директор: "
                "Сотрудники → Должности и права.")
# the words of a «как…» question that say nothing about where in the program: left out of the search in the guide
HOW_STOP = {"как", "где", "куда", "откуда", "можно", "мне", "нам", "могу", "сделать", "делать", "нужно", "надо", "чтобы",
            "что", "это", "этот", "эту", "эти", "для", "или", "про", "программе", "программа", "программу", "программы",
            "найти", "есть", "кто", "какой", "какая", "какие", "каким", "образом", "свой", "свою", "своё", "свое", "мой", "мою",
            "моё", "мое", "подскажи", "подскажите", "скажи", "скажите", "расскажи", "расскажите", "объясни", "объясните",
            "пожалуйста", "дать", "дай", "делается", "происходит", "посмотреть", "смотреть", "увидеть", "узнать", "работает",
            "если", "его", "её", "ее", "они", "она", "оно", "тут", "там", "здесь", "теперь", "уже", "ещё", "еще", "все", "всё",
            "был", "была", "было", "будет", "при", "без", "под", "над", "так", "чем", "сегодня", "завтра", "послезавтра",
            "вчера", "после", "перед", "через", "очень", "только"}   # a day says nothing about the place in the program
HOW_SYN = (("задани", "задача"), ("поручен", "задача"), ("поручи", "задача"), ("смартфон", "телефон"), ("мобильн", "телефон"),
           ("персонал", "сотрудник"), ("ассистентк", "ассистент"), ("пинкод", "пин"), ("распечат", "печать"),
           ("напечат", "печать"), ("поменя", "сменить"), ("измени", "сменить"),
           ("вернут", "возврат"), ("верни", "возврат"))


def _hkey(w):
    """A word as the guide search compares it: «задачу», «задачи» and «задача» meet in «зада»; «медсестре» and
    «медсестры» in «медсе»."""
    w = _low(w)
    for a, b in HOW_SYN:
        if w.startswith(a):
            w = b
            break
    return w[:5] if len(w) >= 6 else w[:4] if len(w) >= 4 else w


def _hkeys_of(text):
    """Every key a word of the guide can be met by — its first 3, 4 and 5 letters («код» meets «коду») — and how many
    times."""
    out: dict = {}
    for w in re.findall(r"[a-zа-яё]+", _low(text)):
        for k in ({w[:3], w[:4], w[:5]} if len(w) >= 3 else {w}):
            out[k] = out.get(k, 0) + 1
    return out


# what the model may put into its fields, checked against the question
_DATE_WORDS = re.compile(r"\d|сегодн|завтр|вчер|недел|месяц|\bгод|понедельн|вторн|сред[ауы]|четверг|пятниц|суббот|воскрес|"
                         r"январ|феврал|март|апрел|\bма[йяе]\b|июн|июл|август|сентябр|октябр|ноябр|декабр|выходн|праздн")


def _tokens(s):
    return re.findall(r"[a-zа-яё]{3,}|\d+", _low(s))


def _grounded(value, question, share=1.0):
    """Is what the model gave said in the question? Every word (its first 4 letters, any case form) and every number
    of `value` — at least `share` of them — must be there."""
    words = _tokens(value)
    if not words:
        return True
    have = {w if w.isdigit() else w[:4] for w in _tokens(question)}
    have |= {str(int(w)) for w in have if w.isdigit()}
    hit = sum(1 for w in words if (str(int(w)) if w.isdigit() else w[:4]) in have)
    return hit / len(words) >= share


def _ground(question, a):
    """The model's fields without what the question does not say: an invented surname, date, time or task's text."""
    a = dict(a or {})
    for k, share in (("name", 1.0), ("doctor", 1.0), ("text", 0.75), ("service", 0.5)):
        if a.get(k) and not _grounded(a[k], question, share):
            a[k] = ""
    q = _low(question)
    if not _DATE_WORDS.search(q):
        a["date"] = a["date_to"] = ""
    if a.get("time") and not re.search(r"\d|час|утр|вечер|полдень|обед", q):
        a["time"] = ""
    if a.get("months") and not re.search(r"\d|месяц|полгод|\bгод|" + "|".join(NUM_WORDS), q):
        a["months"] = 0
    return a
FREE_LIMIT = 900  # letters of a free answer of the assistant
FREE_TASK = (
    "Ответь на вопрос сотрудника стоматологической клиники коротко: 2–5 предложений, до 700 знаков, простыми словами, "
    "без вступлений вроде «Отличный вопрос». Если вопрос "
    "о данных клиники (пациенты, записи, деньги) — скажи, что такие вопросы нужно задавать конкретно, например "
    "«кто у меня завтра» или «выручка за октябрь».")


def _low(s):
    return str(s or "").lower().replace("ё", "е")


def _fmt(d):
    return f"{d.day} {MONTHS_GEN[d.month - 1]}"


def _rub(v):
    return f"{round(v or 0):,}".replace(",", " ") + " ₽"


def _short(name):
    w = str(name or "").split()
    return f"{w[0]} {' '.join(x[0] + '.' for x in w[1:3])}".strip() if len(w) > 1 else (name or "")


def _plural(n, one, few, many):
    n = abs(int(n))
    return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


# ------------------------------------------------------------------ dates --
NEAR_DAYS = 62


def _day_of_year(today, mo, d):
    """A day named without a year («03.01», «3 января»): this year's, unless that is more than two months away and
    the same day of the next or the previous year is not — on 30 December «на 03.01» is next January (it was the
    January that had passed), on 2 January «30.12» is last December. None for a day that does not exist."""
    try:
        this = date(today.year, mo, d)
    except ValueError:
        this = None
    if this and abs((this - today).days) <= NEAR_DAYS:
        return this
    for y in (today.year + 1, today.year - 1):
        try:
            other = date(y, mo, d)
        except ValueError:
            continue
        if abs((other - today).days) <= NEAR_DAYS:
            return other
    return this


def parse_day(text, today=None):
    """«сегодня», «завтра», «в четверг», «15 ноября», «15.11» → date or None."""
    t, today = _low(text), today or date.today()
    if "послезавтра" in t:
        return today + timedelta(days=2)
    if re.search(r"\bзавтра", t):
        return today + timedelta(days=1)
    if re.search(r"\bвчера", t):
        return today - timedelta(days=1)
    if re.search(r"\bсегодня", t):
        return today
    m = re.search(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if not y:
            return _day_of_year(today, mo, d)
        try:
            return date(int(y) + (2000 if len(y) == 2 else 0), mo, d)
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})\s+" + MONTHS_ANY + r"\b", t)
    if m:
        return _day_of_year(today, _month(m.group(2)), int(m.group(1)))
    nxt = "следующ" in t
    for i, w in enumerate(WD_RE):
        if re.search(r"\b" + w + r"\b", t):
            delta = (i - today.weekday()) % 7
            return today + timedelta(days=delta + (7 if nxt else 0))
    return None


def _month(word):
    return next(i for i, m in enumerate(MONTH_RE) if re.fullmatch(m, word)) + 1


def parse_period(text, today=None):
    """«за октябрь», «в этом месяце», «за прошлую неделю», «за год», «с 1 по 15 ноября» → (from, to) inclusive, or None."""
    t, today = _low(text), today or date.today()
    m0 = today.replace(day=1)
    if re.search(r"прошл\w+\s+месяц", t):
        b = m0 - timedelta(days=1)
        return b.replace(day=1), b
    if re.search(r"(?:этот|этом|текущ\w+)\s+месяц|за месяц|с начала месяца", t):
        return m0, today
    if re.search(r"прошл\w+\s+недел", t):
        a = today - timedelta(days=today.weekday() + 7)
        return a, a + timedelta(days=6)
    if re.search(r"(?:эт\w+|текущ\w+)\s+недел", t):
        return today - timedelta(days=today.weekday()), today
    if re.search(r"за недел|7 дней", t):
        return today - timedelta(days=6), today
    if re.search(r"прошл\w+\s+год", t):
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if re.search(r"(?:этот|этом|текущ\w+)\s+год|за год|с начала года", t):
        return date(today.year, 1, 1), today
    m = re.search(r"\bс\s+(\d{1,2})\s+(?:" + MONTHS_ANY + r"\s+)?по\s+(\d{1,2})\s+" + MONTHS_ANY + r"\b", t)
    if m:
        mo2 = _month(m.group(4))
        mo1 = _month(m.group(2)) if m.group(2) else mo2
        try:
            return date(today.year, mo1, int(m.group(1))), date(today.year, mo2, int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"(?<!\d\s)(?<!\d)\b" + MONTHS_ANY + r"\b", t)
    if m:
        i = _month(m.group(1))
        y = today.year if i <= today.month else today.year - 1
        return date(y, i, 1), date(y, i, calendar.monthrange(y, i)[1])
    if re.search(r"сегодня", t):
        return today, today
    if re.search(r"вчера", t):
        return today - timedelta(days=1), today - timedelta(days=1)
    return None


def parse_time(text):
    """«в 15:00», «в 9.30», «в 15 часов», «на 10 утра» → 'HH:MM' or ''."""
    t = _low(text)
    # «на 10.11» is a date, «в 9.30» is a time: a dot counts only after «в»
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", t) or re.search(r"\bв\s+(\d{1,2})\.(\d{2})\b(?!\.\d)", t)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"\b(?:в|на|к)\s+(\d{1,2})\s*(?:час\w*|ч\b|утра|вечера|дня)?(?=\s|$|,|\.(?!\d))", t)
        if not m or re.search(r"\b(?:в|на|к)\s+" + m.group(1) + r"\s+" + MONTHS_ANY, t):
            return ""
        h, mi = int(m.group(1)), 0
        if re.search(r"\d\s*(?:вечера|дня)", t) and h < 12:
            h += 12
    return f"{h:02d}:{mi:02d}" if 0 <= h < 24 and 0 <= mi < 60 else ""


def _ai_day(a, key="date"):
    """A date the model gave (ГГГГ-ММ-ДД), or None."""
    try:
        return date.fromisoformat(str((a or {}).get(key) or "")) if re.match(r"\d{4}-\d{2}-\d{2}$", str((a or {}).get(key) or "")) else None
    except ValueError:
        return None


def parse_due(text, today=None):
    """When a task is due: «через неделю», «через 3 дня», «через месяц», «завтра», «в пятницу», a date."""
    t, today = _low(text), today or date.today()
    m = re.search(r"через\s+(\d+|" + "|".join(NUM_WORDS) + r")?\s*(дн|день|дня|недел|месяц|месяца|полгода|год)", t)
    if m:
        n = int(m.group(1)) if (m.group(1) or "").isdigit() else NUM_WORDS.get(m.group(1) or "", 1)
        u = m.group(2)
        if u.startswith("пол"):
            return today + timedelta(days=182)
        if u.startswith("д"):
            return today + timedelta(days=n)
        if u.startswith("недел"):
            return today + timedelta(days=7 * n)
        if u.startswith("год"):
            return today + timedelta(days=365 * n)
        return today + timedelta(days=int(30.4 * n))
    return parse_day(t, today)


# ----------------------------------------------------------------- names --
_STOP = {"запиши", "записать", "запишите", "найди", "найти", "покажи", "кто", "меня", "завтра", "сегодня", "послезавтра",
         "выручка", "выручки", "выручку", "сколько", "пациент", "пациента", "пациентку", "пациентов", "пациенты", "врача", "врачу",
         "доктора", "доктору", "напомни", "перезвонить", "позвонить", "через", "неделю", "месяц", "задача", "заметка", "примечание",
         "расписание", "записи", "запись", "приём", "прием", "приёмы", "часов", "утра", "вечера", "заплатил", "заплатила",
         "заплатили", "оплатил", "оплатила", "должен", "должна", "долг", "долги", "телефон", "когда", "следующий", "последний",
         "визит", "визита", "гигиены", "гигиена", "месяцев", "больше", "склад", "складе", "сводка", "неделя", "этом", "этот",
         "году", "прошлый", "прошлом", "году", "клиники", "клиника", "всего", "сумма", "задачи", "мои", "есть", "свободное",
         "время", "окно", "окна", "карточку", "карточка", "открой", "покажи", "напиши", "добавь", "про", "она", "него", "неё",
         "нее", "его", "них"} | set(MONTHS_GEN) | {w + "у" for w in ("недел",)}
_ENDS = ("ому", "ему", "ыми", "ими", "ой", "ей", "ую", "юю", "ым", "им", "ом", "ем", "ов", "ев", "у", "ю", "а", "я", "е", "ы", "и")


def _stem(w):
    w = _low(w)
    for e in _ENDS:
        if w.endswith(e) and len(w) - len(e) >= 4:
            return w[: -len(e)]
    return w


def _words(text):
    return [w for w in re.findall(r"[A-Za-zА-Яа-яЁё-]{3,}", str(text or "")) if _low(w) not in _STOP
            and not any(re.fullmatch(x, _low(w)) for x in WD_RE + MONTH_RE)]


def surname_forms(s):
    """Case forms of a Russian surname: {'nom', 'gen', 'dat', 'acc', 'ins', 'pre'} → word (lower case)."""
    s = _low(s)
    if re.search(r"(?:ов|ев|ёв|ин|ын)а$", s):
        b = s[:-1]
        return {"nom": s, "gen": b + "ой", "dat": b + "ой", "acc": b + "у", "ins": b + "ой", "pre": b + "ой"}
    if re.search(r"(?:ов|ев|ёв|ин|ын)$", s):
        return {"nom": s, "gen": s + "а", "dat": s + "у", "acc": s + "а", "ins": s + "ым", "pre": s + "е"}
    if s.endswith(("ская", "цкая")):
        b = s[:-2]
        return {"nom": s, "gen": b + "ой", "dat": b + "ой", "acc": b + "ую", "ins": b + "ой", "pre": b + "ой"}
    if s.endswith(("ский", "цкий")):
        b = s[:-2]
        return {"nom": s, "gen": b + "ого", "dat": b + "ому", "acc": b + "ого", "ins": b + "им", "pre": b + "ом"}
    if s.endswith("ая"):
        b = s[:-2]
        return {"nom": s, "gen": b + "ой", "dat": b + "ой", "acc": b + "ую", "ins": b + "ой", "pre": b + "ой"}
    return {"nom": s}   # Ли, Ким, Шевчук…: the program does not guess


def _case_wanted(text):
    """Which case the question puts the patient in: «запиши Петрову» — accusative, «перезвонить Петровой» — dative."""
    t = _low(text)
    if re.search(r"\bу\s+\w+$|\bу\s+[а-яё]+\b", t) and re.search(r"выручк|заплат|долг|телефон|когда", t):
        return "gen"
    if re.search(r"перезвон|позвон|напомни|напиши|отправ|сообщ", t):
        return "dat"
    if re.search(r"заметк|примечани|карточк", t):
        return "gen"
    if re.search(r"запиш|запис|найди|покажи|открой|пригласи|перенеси", t):
        return "acc"
    return "nom"


class Assistant:
    def __init__(self, api):
        self.api = api
        self.db = api._db

    # -------------------------------------------------------- who asks --
    @staticmethod
    def _user():
        try:
            from auth import _current
            return getattr(_current, "user", None)
        except Exception:  # noqa: BLE001
            return None

    def _perms(self):
        u = self._user()
        if not u:
            from auth import PERM_KEYS
            return set(PERM_KEYS)       # the desktop window itself and tests: everything
        from auth import Auth
        return set(Auth.effective_perms(u))

    def _can(self, tool):
        need = TOOLS[tool][0]
        return not need or bool(self._perms() & set(need))   # «как…» needs no right: it only points into the guide

    def _my_doctor(self):
        u = self._user()
        if u and u.get("doctor_id"):
            return str(u["doctor_id"])
        return None

    # ----------------------------------------------------------- lookups --
    def _doctor_hits(self, text):
        """[(doctor, word, after «к / у / врач»)] — a doctor named in the text by any case form of the surname."""
        toks = re.findall(r"[A-Za-zА-Яа-яЁё-]+", str(text or ""))
        out = []
        for i, w in enumerate(toks):
            lw = _low(w)
            if len(lw) < 3:
                continue
            for d in self.db.doctors():
                sur = str(d["name"] or "").split()[:1]
                if sur and (lw in surname_forms(sur[0]).values() or (len(_stem(lw)) >= 4 and _low(sur[0]).startswith(_stem(lw)))):
                    pre = i > 0 and _low(toks[i - 1]) in ("к", "у", "врач", "врача", "врачу", "доктор", "доктора", "доктору", "ко")
                    out.append((d, lw, pre))
        return out

    def find_doctors(self, text):
        hits = sorted(self._doctor_hits(text), key=lambda h: not h[2])
        out = []
        for d, _, _ in hits:
            if d not in out:
                out.append(d)
        return out

    def find_patients(self, text, skip_doctors=()):
        """Patients whose surname is in the text («Петрову» → Петрова). A word that names a doctor («к Гусевой») is
        skipped; a doctor's surname without «к / у» is still a patient when there is such a patient."""
        doc_words = {w: pre for _, w, pre in self._doctor_hits(text)} if skip_doctors else {}
        words = _words(text)
        want = _case_wanted(text)
        for i, w in enumerate(words):
            s, lw = _stem(w), _low(w)
            if len(s) < 3 or doc_words.get(lw):
                continue
            rows = self.db.q("SELECT id, name, phone, birth FROM patients WHERE search LIKE ? ORDER BY name LIMIT 60", (f"{s}%",))
            hit = [r for r in rows if _low(str(r["name"] or "").split()[0]).startswith(s)]
            if not hit:
                continue
            # the exact case form wins: «Петрову» after «запиши» is Петрова, after «перезвонить» — Петров
            exact = [r for r in hit if lw in surname_forms(str(r["name"]).split()[0]).values()]
            if exact:
                by_case = [r for r in exact if surname_forms(str(r["name"]).split()[0]).get(want) == lw]
                hit = by_case or exact
            rest = [_stem(x) for x in words[i + 1:i + 3] if len(_stem(x)) >= 3]
            if len(hit) > 1 and rest:  # «Смирнову Ольгу Петровну» — the first name and patronymic narrow it down
                score = {r["id"]: sum(1 for st in rest if any(_low(p).startswith(st) for p in str(r["name"]).split()[1:3])) for r in hit}
                best = max(score.values())
                hit = [r for r in hit if score[r["id"]] == best] if best else hit
            return hit
        return []

    # -------------------------------------------------------------- ask --
    def ask(self, text, ctx=None):
        text = " ".join(str(text or "").split())[:500]
        ctx = ctx or {}
        if not text:
            return self._help()
        intent = self.route(text)
        engine = "rules"
        if intent is None and ai.enabled():
            try:
                intent, engine = self._route_ai(text), "ai"
            except ValueError:
                intent = None
        if intent is None or intent["tool"] == "help":
            return self._help() if intent else self._free(text)
        if intent["tool"] == "free":
            return self._free(text)
        if intent["tool"] in ACTIONS and HOWTO_RE.search(_low(text)):
            intent = {"tool": "howto"}   # «как поставить задачу?» asks where it is done: it orders no change
        elif intent["tool"] == "task" and self._staff_route(text):
            intent = {**intent, "tool": "staff_task"}   # the model took «задачу медсестре» for a patient's task
        tool = intent["tool"]
        if not self._can(tool):
            return {"tool": tool, "text": STAFF_DENIED if tool == "staff_task" else
                    "Для этого вопроса нужны права, которых у вашей учётной записи нет. Обратитесь к директору.", "denied": True}
        try:
            out = getattr(self, "t_" + tool)(text, intent, ctx)
        except ValueError as e:
            out = {"text": str(e)}
        out.setdefault("tool", tool)
        out["engine"] = engine
        return out

    def route(self, text):
        """Simple rules → {'tool': ...} or None when the question is unknown."""
        t = _low(text)
        if re.search(r"что ты умеешь|что умеешь|^помо(щь|ги)\b|^help|^справка|какие вопросы", t):
            return {"tool": "help"}
        if re.match(r"^(?:переведи|перевести|перевод)\b", t):
            return {"tool": "translate"}
        if HOWTO_RE.search(t) and not (MED_RE.search(t) and not PROG_RE.search(t)) and not re.search(r"как\s+прошл\w*\s+недел|как\s+дела", t):
            found = self._howto_find(text)
            if found:
                return {"tool": "howto", "found": found}
        if (re.search(r"\b(запиш|запис\w+\s+(?:на|к)\b|назначь|поставь\s+на\s+при[её]м)", t)
                and not re.search(r"\bзаписи\b|кто записан|сколько записей|задач|задани|поруч", t)):
            return {"tool": "book"}
        if re.search(r"напомн|перезвон|^задач|постав\w*\s+задач|позвонить\s|набрать|поруч|задани|дай\w*\s+задач|назнач\w*\s+задач", t):
            return {"tool": "staff_task" if self._staff_route(text) else "task"}
        if re.search(r"^(заметк|примечани|запомни)", t):
            return {"tool": "note"}
        if re.search(r"выручк|поступлен|заработ|оборот|сколько\s+(?:денег|заплатил|оплатил|принес)|заплатил|оплатил\w*\s+за", t):
            return {"tool": "revenue"}
        if re.search(r"\bдолг|\bдолж|задолж", t):
            return {"tool": "debts"}
        if re.search(r"без\s+(?:гигиен|чистк|визит|при[её]м)|не\s+(?:был|приходил|появлял)|давно не|дн\w+ рожд|именинник|план\w*\s+не\s+(?:начат|заверш)|незаверш|не\s+начал", t):
            return {"tool": "segment"}
        if re.search(r"мои задачи|задачи на сегодня|что мне (?:сделать|сегодня)|просроченн\w+ задач", t):
            return {"tool": "tasks"}
        if re.search(r"склад|заканчива|материал|остатк|просроч|срок годн", t):
            return {"tool": "stock"}
        if re.search(r"сводк|итоги недели|как прошла неделя|отч[её]т за неделю", t):
            return {"tool": "week"}
        if re.search(r"кто\s+(?:у меня|записан|сегодня|завтра|придет|придёт)|расписани|записи на|при[её]м\w*\s+(?:на|сегодня|завтра)|сколько записей|кто на|свободн\w+ (?:время|окн)", t):
            return {"tool": "schedule"}
        if re.search(r"найди|телефон|когда\s+(?:следующ|последн|был|придет|придёт)|карточк|пациент", t) or self.find_patients(text):
            return {"tool": "patient"}
        return None

    def _route_ai(self, text):
        today = date.today()
        task = ROUTE_TASK.replace("{today}", today.isoformat()).replace("{wd}", ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"][today.weekday()])
        raw = ai.generate(task, text)
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            raise ValueError("ИИ не понял вопрос")
        try:
            j = json.loads(m.group(0))
        except ValueError as e:
            raise ValueError("ИИ не понял вопрос") from e
        tool = str(j.get("tool") or "")
        if tool not in TOOLS and tool != "free":
            raise ValueError("ИИ не понял вопрос")
        # only what the question says: a small model fills the fields of «как дать задание медсестре?» with a patient,
        # a doctor and a day of its own
        return {"tool": tool, "ai": _ground(text, {k: j.get(k) for k in ("name", "doctor", "date", "date_to", "time", "months",
                                                                          "service", "text")})}

    # ------------------------------------------------------------ «как…» --
    def _howto_find(self, text):
        """The place of the guide a «как…» question is about: {'topic': 'staff_tasks'} for a task to an employee (its own
        answer with the button of the window «Задачи»), else the section of the guide whose title the question names
        and that holds most of its words (rarer words weigh more), or None."""
        t = _low(text)
        if STAFF_TASK_RE.search(t) and not re.search(r"пациент|перезвон|позвон|crm|црм", t):
            return {"topic": "staff_tasks"}
        import guide  # noqa: PLC0415
        secs = guide.sections()
        q = []
        for w in re.findall(r"[a-zа-яё]+", t):
            if w in HOW_STOP or (len(w) < 3 and w not in ("qr", "dp")) or self._is_person(w):
                continue
            k = _hkey(w)
            if k not in q:
                q.append(k)
        if not secs or not q:
            return None
        idx = [(s, _hkeys_of(s["title"]), _hkeys_of(s["chapter_title"]), _hkeys_of(" ".join(s["lines"]))) for s in secs]
        df = {k: sum(1 for _, tk, ck, bk in idx if k in tk or k in ck or k in bk) for k in q}
        known = [k for k in q if df[k]]     # a word the guide never uses («погода») is not about the program
        if not known:
            return None
        full = len(known) == len(q)
        idf = {k: math.log(1 + len(idx) / df[k]) for k in known}
        need = 0.6 * sum(idf.values())
        best, top = {True: None, False: None}, {True: 0.0, False: 0.0}
        for s, tk, ck, bk in idx:
            head = any(k in tk or k in ck for k in known)
            cover = sum(idf[k] for k in known if k in tk or k in ck or k in bk)
            # a point that starts with the word defines it («Табель — приход и уход…»): that is the place, not a chapter
            # that only mentions it more often («Моя смена»)
            lead = _hkeys_of(" ".join((x.split() or [""])[0] for x in s["lines"]))
            score = sum(idf[k] * (3 * (k in tk) + 1.5 * (k in ck) + min(1.5, 0.5 * bk.get(k, 0)) + 2 * (k in lead)) for k in known)
            # a title that names the question wins; else a section that holds every word of it («табель» has no title) —
            # and only when the guide knows every word of the question
            if (head or full) and cover >= (need if head else sum(idf.values()) - 1e-9) and score > top[head]:
                best[head], top[head] = s, score
        return best[True] or best[False]

    def _is_person(self, w):
        """A surname of this clinic (a doctor, an employee, a patient — in any case): the guide's examples use the same
        surnames («Гусевой», «Петрову»), so they never decide the place of a «как…» question."""
        if len(w) < 4:
            return False
        if self._doctor_hits(w):
            return True
        st = _stem(w)
        if any(w in surname_forms((str(p["name"] or "").split() or [""])[0]).values() for p in self._staff_people()):
            return True
        rows = self.db.q("SELECT name FROM patients WHERE search LIKE ? LIMIT 40", (f"{st}%",)) if len(st) >= 3 else []
        return any(w in surname_forms((str(r["name"] or "").split() or [""])[0]).values() for r in rows)

    @staticmethod
    def _clip(s, n=240):
        s = str(s or "")
        if len(s) <= n:
            return s
        cut = s.rfind(". ", 0, n)
        return s[:cut + 1] if cut > n // 2 else s[:s.rfind(" ", 0, n)].rstrip(" ,;:—") + "…"

    def t_howto(self, text, intent, ctx):
        found = intent["found"] if "found" in intent else self._howto_find(text)
        if found and found.get("topic") == "staff_tasks":
            return self._howto_tasks()
        if not found:
            return {"text": "Этого я в руководстве не нашёл. Спросите другими словами или откройте руководство — в нём есть поиск по тексту.",
                    "rows": [{"label": "Открыть руководство", "sub": "", "go": {"guide": ""}}]}
        where = found["chapter_title"] + (f" → {found['title']}" if found["title"] else "")
        return {"text": f"Об этом — в руководстве, «{where}»:", "lines": [self._clip(x) for x in found["lines"][:3]],
                "rows": [{"label": "Открыть в руководстве", "sub": found["chapter_title"], "go": {"guide": found["chapter"]}}]}

    def _howto_tasks(self):
        perms = self._perms()
        rows = [{"label": "Открыть «Задачи»", "sub": "колокольчик в верхней полосе", "go": {"tasks": 1}},
                {"label": "Открыть в руководстве", "sub": "Задачи сотрудникам", "go": {"guide": "tasks"}}]
        if "tasks_assign" not in perms:
            return {"text": "Задачи сотрудникам ставят в окне «Задачи» — его открывает колокольчик в верхней полосе.",
                    "lines": [STAFF_DENIED, "Задачи, которые поставили вам, тоже там: выполнили — нажмите «Сделано»."], "rows": rows}
        lines = ["Справа, в «Поставить задачу»: что сделать, кому (например, медсестре), срок — и «Поставить». Срок можно не указывать.",
                 "Задача придёт сотруднику в колокольчик на компьютере и в телефон. Когда он нажмёт «Сделано», у вас в «Поставленные мной» "
                 "будет «сделано».",
                 "Не пишите в задаче данные пациентов — она уходит в телефон сотрудника.",
                 "Можно и через меня: «Поставь задачу медсестре: проверить стерилизатор завтра до 12:00»."]
        if "marketing" in perms:
            lines.append("Задача по пациенту — перезвонить, пригласить — ставится в CRM → «Задачи».")
        return {"text": "Задачу сотруднику ставят в окне «Задачи» — его открывает колокольчик в верхней полосе.", "lines": lines, "rows": rows}

    # ------------------------------------------------- a task to an employee --
    def _staff_people(self):
        """Whom a task can be given (StaffTasks.people), without the one who asks."""
        tasks = getattr(self.api, "_tasks", None)
        if tasks is None:
            return []
        try:
            ppl = tasks.people()
        except Exception:  # noqa: BLE001 — a base without the accounts (no table users yet): nobody to give a task
            return []
        me = str((self._user() or {}).get("login") or "").lower()
        return [p for p in ppl if p["login"] != me]

    def _employee(self, text, people=None):
        """Employees the text names: by the surname in any case («Смирновой») and by the position («медсестре»); both
        together narrow it down. → ([people], named by position, named by surname, [the words that named them])"""
        people = self._staff_people() if people is None else people
        names, roles, used = {}, {}, []
        for w in re.findall(r"[A-Za-zА-Яа-яЁё]+", str(text or "")):
            lw = _low(w)
            if len(lw) < 3:
                continue
            st = _stem(lw)
            for p in people:
                sur = _low((str(p["name"] or "").split() or [""])[0])
                if sur and (lw in surname_forms(sur).values() or (len(st) >= 4 and sur.startswith(st) and len(st) >= len(sur) - 2)):
                    names[p["login"]] = p
                    used.append(w)
                role = _stem((str(p.get("role_title") or "").split() or [""])[0])
                if len(role) >= 4 and len(st) >= 4 and st.startswith(role):
                    roles[p["login"]] = p
                    used.append(w)
        both = {k: v for k, v in names.items() if k in roles}
        return list((both or names or roles).values()), bool(roles), bool(names), used

    def _staff_route(self, text):
        """Is it a task for an employee, not a patient's task of the CRM? A position named («медсестре», «сотруднику») or,
        for one who may set them, an employee's surname next to «задача / задание / поручи» — and nothing of a patient's
        task (a call, an invitation, a visit): «задание Смирновой: сдать журнал» is the nurse's even when a patient is
        a Смирнова too."""
        t = _low(text)
        if (re.search(r"перезвон|позвон|набрать|пациент|пригла|на\s+при[её]м|визит|консультац|гигиен|напиши|сообщ|смс", t)
                or not re.search(r"задач|задани|поруч|напомн", t)):
            return False
        if ROLE_RE.search(t):
            return True
        if "tasks_assign" not in self._perms():
            return False    # «задача Смирновой: …» from the CRM's side is a patient's task
        cands, by_role, by_name, _ = self._employee(text)
        return bool(cands) and (by_role or (by_name and bool(STAFF_TASK_RE.search(t))))

    @staticmethod
    def _staff_title(text, used):
        """What to do, out of «Поставь задачу медсестре Смирновой: проверить стерилизатор завтра до 12:00»."""
        t = str(text or "")
        parts = re.split(r"(?<!\d):(?!\d)", t, maxsplit=1)   # «…медсестре: проверить…»; «12:00» is no colon of the kind
        if len(parts) == 2 and parts[1].strip():
            t = parts[1]
        t = re.sub(r"^\s*(?:пожалуйста[,\s]+)?(?:(?:постав\w*|дай|дать|назнач\w*|поруч\w*|созда\w*|добав\w*|напомн\w*|отправ\w*)\s+)?"
                   r"(?:(?:задач\w*|задани\w*|поручени\w*)\s+)?", "", t, flags=re.I)
        for w in sorted(set(used), key=len, reverse=True):
            t = re.sub(r"(?<![\w-])" + re.escape(w) + r"(?:\s+[А-ЯЁ]\.(?:\s*[А-ЯЁ]\.)?)?(?![\w-])", " ", t, flags=re.I)
        wd = "|".join(WD_RE)
        for rx in (r"\b(?:до|к|на|в)?\s*(?:сегодня|завтра|послезавтра)\b",
                   r"\b(?:до|к|в|на)\s+(?:следующ\w+\s+)?(?:" + wd + r")",
                   r"\b(?:до|к|на|в)?\s*\d{1,2}\s+" + MONTHS_ANY + r"\w*",
                   r"\b(?:до|к|на|в)?\s*\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?\b",
                   r"\b(?:до|к|в|на)\s+\d{1,2}(?::\d{2})?(?:\s*(?:час\w*|утра|вечера|дня))?\b",
                   r"\bчерез\s+\S+(?:\s+(?:дн\w*|недел\w*|месяц\w*))?",
                   r"\b(?:сотрудник\w*|коллег\w*)\b"):
            t = re.sub(rx, " ", t, flags=re.I)
        t = " ".join(t.split()).strip(" ,.;:—-")
        return (t[0].upper() + t[1:]) if t else ""

    @staticmethod
    def _until(text):
        """«до 12» / «до 9 утра» / «к 15 часам» → 'HH:MM' (not «до 15 ноября», a date); '' when none."""
        t = _low(text)
        m = re.search(r"\b(?:до|к)\s+(\d{1,2})(?:\s*(?:час\w*|ч\b))?(?:\s+(утра|вечера|дня))?(?![\d.:])(?!\s*" + MONTHS_ANY + ")", t)
        if not m:
            return ""
        h = int(m.group(1)) + (12 if m.group(2) in ("вечера", "дня") and int(m.group(1)) < 12 else 0)
        return f"{h:02d}:00" if h < 24 else ""

    def t_staff_task(self, text, intent, ctx):
        u = self._user()
        if not u or not u.get("login"):
            raise ValueError("Задачи сотрудникам ставят под своей учётной записью — войдите по логину или ПИН-коду.")
        cands, _, _, used = self._employee(text)
        if len(cands) > 1:
            return {"text": "Кому именно? Назовите фамилию, например: «Поставь задачу медсестре Смирновой: …».",
                    "lines": [f"{p['name']}" + (f" — {p['role_title']}" if p.get("role_title") else "") for p in cands[:12]]}
        if not cands:
            pos = ROLE_RE.search(_low(text))
            raise ValueError(("Такого сотрудника нет среди тех, кто входит в программу: задачи получают сотрудники с учётной записью. "
                              if pos and pos.group(0) not in ("сотрудник", "коллег") else "") + "Кому поставить задачу? Назовите фамилию или должность: «Поставь задачу медсестре Смирновой: "
                               "проверить стерилизатор завтра до 12:00».")
        p = cands[0]
        title = self._staff_title(text, used)
        a = intent.get("ai") or {}
        if not title and a.get("text"):   # the model's text, when the question says it (_ground)
            title = self._staff_title(str(a["text"]), used)
        if not title:
            raise ValueError("Что сделать? Например: «Поставь задачу медсестре: проверить стерилизатор завтра до 12:00».")
        day, tm = parse_due(text), parse_time(text) or self._until(text)
        if tm and not day:
            day = date.today()
        if day and day < date.today():
            raise ValueError("Этот день уже прошёл — назовите другой срок.")
        due = (f"{day.isoformat()} {tm}" if tm else day.isoformat()) if day else ""
        import staff_tasks  # noqa: PLC0415
        lines = [f"Кому: {p['name']}" + (f" — {_low(p['role_title'])}" if p.get("role_title") else ""),
                 f"Срок: {staff_tasks.due_label(due)}"]
        if self.find_patients(title):
            lines.append("Не пишите в задаче данные пациентов — она уходит в телефон сотрудника.")
        f = {"assignee": p["login"], "title": title[:200], "details": "", "due": due, "request_id": "ai-" + uuid.uuid4().hex[:20]}
        return {"text": f"Поставить задачу «{f['title']}»?", "lines": lines,
                "action": {"method": "task_add", "args": [f], "ok": "Поставить задачу",
                           "done": f"Задача поставлена — {_short(p['name'])} увидит её в «Задачах» и в телефоне"}}

    # the model gave names and dates in its own fields: put them into the text the tools read
    @staticmethod
    def _merged(text, intent):
        a = intent.get("ai") or {}
        extra = " ".join(str(a.get(k) or "") for k in ("name", "doctor"))
        return f"{text} {extra}".strip(), a

    def _help(self):
        can = [k for k in TOOLS if self._can(k)]
        ex = [e for e, tool in EXAMPLES if tool in can]
        return {"tool": "help", "text": "Спросите о данных программы простыми словами. Например:" if ex
                else "Для вашей учётной записи пока нет разделов, о которых можно спросить.",
                "examples": ex, "ai": ai.enabled()}

    def _free(self, text):
        if not ai.enabled():
            h = self._help()
            h["text"] = "Не понял вопрос. Без ИИ помощник отвечает на вопросы о данных программы. " + h["text"]
            return h
        try:
            return {"tool": "free", "text": ai.generate(FREE_TASK, text, max_chars=FREE_LIMIT), "engine": "ai", "ai_answer": True}
        except ValueError as e:
            return {"tool": "free", "text": f"ИИ сейчас недоступен: {e}"}

    # ------------------------------------------------------------- tools --
    def _patient_of(self, text, ctx, need=True):
        docs = [d["name"] for d in self.db.doctors()]
        found = self.find_patients(text, docs)
        if not found and ctx.get("patient_id"):
            p = self.db.one("SELECT id, name, phone, birth FROM patients WHERE id=?", (str(ctx["patient_id"]),))
            if p:
                return p, []
        if len(found) == 1:
            return found[0], []
        if not found:
            if need:
                raise ValueError("Не нашёл пациента. Напишите фамилию, например: «Запиши Петрову на четверг».")
            return None, []
        return None, found

    def _choose(self, found):
        return {"text": f"Нашлось несколько пациентов ({len(found)}) — уточните имя или откройте нужного:",
                "rows": [{"label": r["name"], "sub": (r["phone"] or "") + (f" · {r['birth'][:4]} г. р." if r.get("birth") else ""),
                          "go": {"patient": r["id"]}} for r in found[:12]]}

    def _visits(self, a, b, doctor_id=None):
        rows = self.db.q(f"""SELECT {self.db.VISIT_COLS} FROM ({self.db.ALL_VISITS}) a {self.db.VISIT_JOINS}
                             WHERE a.start >= ? AND a.start < ? ORDER BY a.start""", (a.isoformat(), (b + timedelta(days=1)).isoformat()))
        rows = [r for r in rows if status_kind(r["status"]) not in ("cancel", "noshow")]
        return [r for r in rows if not doctor_id or str(r["doctor_id"]) == str(doctor_id)]

    def t_schedule(self, text, intent, ctx):
        text, a = self._merged(text, intent)
        today = date.today()
        day = parse_day(text) or _ai_day(a) or today  # the rules count days of the week better than a small model
        per = parse_period(text) if re.search(r"недел", _low(text)) else None
        a0, b0 = per or (day, day)
        docs = self.find_doctors(text)
        doc = docs[0] if docs else None
        mine = bool(re.search(r"у меня|мои|ко мне", _low(text)))
        did = str(doc["id"]) if doc else (self._my_doctor() if mine else None)
        if mine and not did:
            mine_note = " (ваша учётная запись не связана с врачом — показываю всех)"
        else:
            mine_note = ""
        rows = self._visits(a0, b0, did)
        who = f", врач {_short(doc['name'])}" if doc else (", у вас" if did and mine else "")
        when = _fmt(a0) if a0 == b0 else f"{_fmt(a0)} — {_fmt(b0)}"
        if re.search(r"свободн", _low(text)):
            return self._free_slots(a0, did, who)
        if not rows:
            return {"text": f"{when.capitalize()}{who}: записей нет{mine_note}."}
        return {"text": f"{when.capitalize()}{who}: {len(rows)} {_plural(len(rows), 'запись', 'записи', 'записей')}{mine_note}.",
                "rows": [{"label": f"{r['start'][8:10]}.{r['start'][5:7]} {r['start'][11:16]}" if a0 != b0 else r["start"][11:16],
                          "sub": " · ".join(x for x in [r["patient_name"] or "без пациента", "" if did else _short(r["doctor_name"]), r["title"] or ""] if x),
                          "go": {"visit": r["id"]}} for r in rows[:40]]}

    def _hours(self):
        import config
        s = config.load_settings()
        return int(s.get("day_start") or 8), int(s.get("day_end") or 21)

    def _free_slots(self, day, did, who):
        h0, h1 = self._hours()
        busy = [(int(r["start"][11:13]) * 60 + int(r["start"][14:16]), int((r["end"] or r["start"])[11:13]) * 60 + int((r["end"] or r["start"])[14:16]))
                for r in self._visits(day, day, did)] if did else []
        if not did:
            return {"text": "Скажите, у какого врача искать свободное время, например: «свободное время у Гусевой завтра»."}
        now = datetime.now()
        free, t = [], h0 * 60
        while t + 30 <= h1 * 60 and len(free) < 12:
            if not any(s < t + 30 and e > t for s, e in busy) and (day > now.date() or t > now.hour * 60 + now.minute):
                free.append(f"{t // 60:02d}:{t % 60:02d}")
            t += 30
        return {"text": (f"Свободное время {_fmt(day)}{who}: " + ", ".join(free) + ".") if free else f"{_fmt(day).capitalize()}{who}: свободного времени нет."}

    def t_patient(self, text, intent, ctx):
        text, _ = self._merged(text, intent)
        p, many = self._patient_of(text, ctx)
        if many:
            return self._choose(many)
        perms = self._perms()
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        vis = [v for v in self.db.q(f"SELECT a.start, a.status, a.title, d.name AS doctor_name FROM ({self.db.ALL_VISITS}) a "
                                     "LEFT JOIN doctors d ON d.id=a.doctor_id WHERE a.patient_id=? ORDER BY a.start", (p["id"],))
               if status_kind(v["status"]) not in ("cancel", "noshow")]
        past = [v for v in vis if v["start"] < now]
        fut = [v for v in vis if v["start"] >= now]
        lines = []
        if p["phone"]:
            lines.append(f"Телефон: {p['phone']}")
        if past:
            lines.append(f"Последний визит: {past[-1]['start'][8:10]}.{past[-1]['start'][5:7]}.{past[-1]['start'][:4]} · {_short(past[-1]['doctor_name'])}")
        lines.append(f"Следующий визит: {fut[0]['start'][8:10]}.{fut[0]['start'][5:7]} в {fut[0]['start'][11:16]} · {_short(fut[0]['doctor_name'])}"
                     if fut else "Следующего визита нет.")
        if perms & {"payments", "billing", "reports", "accounting"}:
            bal = self.api._local.balance(p["id"])
            if bal < -0.009:
                lines.append(f"Долг: {_rub(-bal)}")
        if perms & {"billing", "payments"}:
            pl = self.db.one("SELECT COUNT(*) AS n, COALESCE(SUM(total),0) AS s FROM invoices WHERE patient_id=? AND kind='plan' "
                             "AND COALESCE(plan_status,'Предварительный') IN ('Предварительный','Подтверждён','Активен','Брошен')", (p["id"],))
            if pl["n"]:
                lines.append(f"Открытых планов лечения: {pl['n']} на {_rub(pl['s'])}")
        return {"text": p["name"], "lines": lines, "rows": [{"label": "Открыть карточку", "sub": "", "go": {"patient": p["id"]}}]}

    def t_revenue(self, text, intent, ctx):
        text, a = self._merged(text, intent)
        per = parse_period(text)
        if a.get("date") and re.match(r"\d{4}-\d{2}-\d{2}$", str(a["date"])):
            d0 = date.fromisoformat(a["date"])
            d1 = date.fromisoformat(a["date_to"]) if re.match(r"\d{4}-\d{2}-\d{2}$", str(a.get("date_to") or "")) else d0
            per = per or (d0, d1)
        today = date.today()
        a0, b0 = per or (today.replace(day=1), today)
        when = _fmt(a0) if a0 == b0 else f"{_fmt(a0)} — {_fmt(b0)}"
        docs = self.find_doctors(text)
        mine = re.search(r"у меня|моя|мой|мне\b", _low(text)) and self._my_doctor()
        rep = self.api._reports.revenue(a0.isoformat(), b0.isoformat())  # `to` is inclusive
        if docs or mine:
            did = str(docs[0]["id"]) if docs else self._my_doctor()
            r = next((x for x in rep["by_doctor"] if str(x["doctor_id"]) == did), None)
            name = docs[0]["name"] if docs else "у вас"
            if not r:
                return {"text": f"{when.capitalize()}: у врача {name} счетов и оплат нет." if docs else f"{when.capitalize()}: у вас счетов и оплат нет."}
            return {"text": f"{name}, {when}: поступило {_rub(r['paid'])}, выставлено счетов на {_rub(r['billed'])} "
                            f"({r['invoices']} {_plural(r['invoices'], 'счёт', 'счёта', 'счетов')}, {r['patients']} {_plural(r['patients'], 'пациент', 'пациента', 'пациентов')})."}
        p, many = self._patient_of(text, {}, need=False)
        if many:
            return self._choose(many)
        if p:
            s = self.db.one("SELECT COALESCE(SUM(amount),0) AS s, COUNT(*) AS n FROM payments WHERE patient_id=? AND created_at >= ? AND created_at < ?",
                            (p["id"], a0.isoformat(), (b0 + timedelta(days=1)).isoformat()))
            return {"text": f"{p['name']}, {when}: оплачено {_rub(s['s'])} ({s['n']} {_plural(s['n'], 'оплата', 'оплаты', 'оплат')}).",
                    "rows": [{"label": "Открыть карточку", "sub": "", "go": {"patient": p["id"]}}]}
        top = [x for x in rep["by_doctor"] if x["paid"] or x["billed"]][:8]
        return {"text": f"Клиника, {when}: поступило {_rub(rep['paid'])}, выставлено счетов на {_rub(rep['billed'])}.",
                "rows": [{"label": _short(x["name"]), "sub": f"поступило {_rub(x['paid'])} · счета {_rub(x['billed'])}"} for x in top]}

    def t_debts(self, text, intent, ctx):
        d = self.api._reports.debts()
        rows = d["debts"]
        if not rows:
            return {"text": "Долгов у пациентов нет."}
        total = sum(x["total"] for x in rows)
        return {"text": f"Должны клинике {len(rows)} {_plural(len(rows), 'пациент', 'пациента', 'пациентов')} на {_rub(total)}.",
                "rows": [{"label": x["name"], "sub": f"{_rub(x['total'])}" + (f" · {x['phone']}" if x["phone"] else ""), "go": {"patient": x["patient_id"]}}
                         for x in rows[:15]]}

    def t_segment(self, text, intent, ctx):
        text, a = self._merged(text, intent)
        t = _low(text)
        m = re.search(r"(\d+)\s*(?:месяц|мес)", t) or re.search(r"(полгода|год)", t)
        months = int(a.get("months") or 0) or (int(m.group(1)) if m and m.group(1).isdigit() else 6 if m and m.group(1) == "полгода" else 12 if m else 6)
        f, what = {}, ""
        svc = str(a.get("service") or "")
        if re.search(r"гигиен|чистк", t) or re.search(r"гигиен|чистк", _low(svc)):
            return self._no_hygiene(months)
        elif re.search(r"рожден|именинник", t):
            days = 7 if re.search(r"недел", t) else 31 if re.search(r"месяц", t) else 1 if re.search(r"сегодня", t) else 7
            f, what = {"birthday_days": days}, f"День рождения в ближайшие {days} дн."
        elif re.search(r"план", t):
            kind = "not_started" if re.search(r"не\s+начат|не\s+начал", t) else "unfinished"
            f, what = {"plan": kind}, "План лечения не начат" if kind == "not_started" else "План лечения не завершён"
        else:
            f, what = {"months": months, "no_future": True}, f"Не были больше {months} мес. и не записаны"
        res = self.api._crm.segment_run(f)
        return {"text": f"{what}: {res['count']} {_plural(res['count'], 'пациент', 'пациента', 'пациентов')}"
                        + (f", с телефоном {res['with_phone']}" if res["count"] else "") + ".",
                "rows": [{"label": r["name"], "sub": " · ".join(x for x in [r["phone"] or "", r["info"]] if x), "go": {"patient": r["patient_id"]}}
                         for r in res["rows"][:20]],
                "more": {"view": "marketing", "segment": f} if res["count"] else None}

    def _no_hygiene(self, months):
        """Patients who come to the clinic (a visit in two years) but had no hygiene in `months` (or never)."""
        today = date.today()
        border = (today - timedelta(days=int(months * 30.4))).isoformat()
        active = (today - timedelta(days=730)).isoformat()
        last = {}
        for pid, d, title in self.api._crm._events("2000-01-01"):
            if "гигиен" in title:
                last[pid] = max(last.get(pid, ""), d)
        rows = [r for r in self.api._crm.segment_run({})["rows"] if r["start"] and r["start"] >= active
                and (last.get(r["patient_id"]) or "") < border]
        for r in rows:
            h = last.get(r["patient_id"])
            r["info"] = f"гигиена {h[8:10]}.{h[5:7]}.{h[:4]}" if h else "гигиены в программе не было"
        n = len(rows)
        return {"text": f"Без профгигиены больше {months} мес.: {n} {_plural(n, 'пациент', 'пациента', 'пациентов')}"
                        + " (из тех, кто был в клинике за два года).",
                "rows": [{"label": r["name"], "sub": " · ".join(x for x in [r["phone"] or "", r["info"]] if x), "go": {"patient": r["patient_id"]}}
                         for r in rows[:20]],
                "more": {"view": "marketing", "segment": {"service": "гигиен", "service_months": months}} if n else None}

    def t_tasks(self, text, intent, ctx):
        u = self._user()
        res = self.api._crm.tasks({"scope": "my"}, u["login"] if u else "")
        today = date.today().isoformat()
        rows = [r for r in res["rows"] if (r["due"] or today) <= today]
        if not rows:
            return {"text": "На сегодня задач нет."}
        late = sum(1 for r in rows if r["overdue"])
        return {"text": f"Задач на сегодня: {len(rows)}" + (f", из них просрочено {late}" if late else "") + ".",
                "rows": [{"label": r["title"], "sub": " · ".join(x for x in [r["patient_name"] or "", r["phone"] or "",
                          "просрочено" if r["overdue"] else ""] if x), "go": {"patient": r["patient_id"]} if r["patient_id"] else {"view": "marketing"}}
                         for r in rows[:20]]}

    def t_stock(self, text, intent, ctx):
        mats = self.api._stock.materials()
        low = [m for m in mats if m["low"] or m["balance"] < 0]
        exp = [m for m in mats if m.get("exp_state") in ("expired", "soon")]
        if not low and not exp:
            return {"text": "На складе всё в порядке: ничего не заканчивается и сроки годности не истекают."}
        rows = [{"label": m["name"], "sub": f"осталось {m['balance']:g} {m['unit'] or ''} (минимум {m['min_qty']:g})", "go": {"view": "stock"}} for m in low[:15]]
        rows += [{"label": m["name"], "sub": "срок годности истёк" if m["exp_state"] == "expired" else "срок годности скоро истекает",
                  "go": {"view": "stock"}} for m in exp[:10] if m not in low]
        return {"text": f"Заканчиваются: {len(low)}, истекает срок: {len(exp)}.", "rows": rows}

    def t_week(self, text, intent, ctx):
        w = self.api._dir.weekly()
        return {"text": w["title"], "lines": w["lines"], "rows": [{"label": "Открыть экран директора", "sub": "", "go": {"view": "director"}}]}

    def t_translate(self, text, intent, ctx):
        """«Переведи на английский: Ждём вас завтра в 10:00» → the translation (to copy into a message)."""
        import ai_docs
        m = re.match(r"^\s*(?:переведи|перевести|перевод)\s*(?:на\s+)?([а-яё]+?)(?:ий|ый|ой|ом|у)?\s*(?:язык\w*)?\s*[:,—-]\s*(.+)$", text, re.I | re.S)
        if not m:
            raise ValueError("Напишите так: «Переведи на английский: текст сообщения».")
        stem, body = _low(m.group(1)), m.group(2).strip()
        lang = next((k for k, v in ai_docs.LANGS.items() if v.startswith(stem[:5])), None)
        if not lang:
            raise ValueError("Перевожу на: " + ", ".join(ai_docs.LANGS.values()) + ".")
        names = [r["name"] for r in self.find_patients(body)[:1]]
        res = ai_docs.translate(body.split("\n"), lang, names)
        return {"text": f"Перевод ({ai_docs.LANG_TITLE[lang]}):", "copy": "\n".join(res["lines"]), "engine": "ai", "ai_answer": True}

    # ------------------------------------------------- proposed changes --
    def t_book(self, text, intent, ctx):
        text, a = self._merged(text, intent)
        docs = self.find_doctors(text)
        p, many = self._patient_of(text, ctx)
        if many:
            return self._choose(many)
        doc = docs[0] if docs else None
        did = str(doc["id"]) if doc else self._my_doctor()
        if not did:
            raise ValueError("К какому врачу записать? Например: «Запиши Петрову на четверг к Гусевой».")
        doc_name = doc["name"] if doc else next((d["name"] for d in self.db.doctors() if str(d["id"]) == did), "")
        day = parse_day(text) or _ai_day(a)
        if not day:
            raise ValueError("На какой день записать? Например: «на четверг», «на 15 ноября», «завтра».")
        if day < date.today():
            raise ValueError("Этот день уже прошёл — назовите другой.")
        tm = str(a.get("time") or "") if re.match(r"\d{2}:\d{2}$", str(a.get("time") or "")) else parse_time(text)
        dur = 60 if re.search(r"на\s+час|час\b", _low(text)) and not re.search(r"\d\s*час", _low(text)) else 30
        h0, h1 = self._hours()
        visits = self._visits(day, day, did)
        busy = [(int(r["start"][11:13]) * 60 + int(r["start"][14:16]), int((r["end"] or r["start"])[11:13]) * 60 + int((r["end"] or r["start"])[14:16]), r)
                for r in visits]
        note = ""
        if tm:
            t0 = int(tm[:2]) * 60 + int(tm[3:])
            clash = [r for s, e, r in busy if s < t0 + dur and e > t0]
            if clash:
                note = f"Внимание: в это время у врача уже {clash[0]['patient_name'] or 'запись'} ({clash[0]['start'][11:16]})."
        else:
            now = datetime.now()
            t0 = next((t for t in range(h0 * 60, h1 * 60 - dur + 1, 30)
                       if not any(s < t + dur and e > t for s, e, _ in busy) and (day > now.date() or t > now.hour * 60 + now.minute)), None)
            if t0 is None:
                raise ValueError(f"{_fmt(day).capitalize()} у врача {doc_name} свободного времени нет — назовите другой день.")
            note = "Время выбрано первое свободное — его можно поменять в записи."
        start = f"{day.isoformat()} {t0 // 60:02d}:{t0 % 60:02d}"
        end_m = t0 + dur
        end = f"{day.isoformat()} {end_m // 60:02d}:{end_m % 60:02d}"
        wd = WD_SHORT[day.weekday()]
        label = f"Записать на приём: {p['name']} — {wd}, {_fmt(day)}, {start[11:]}, врач {_short(doc_name)}?"
        return {"text": label, "lines": [note] if note else [],
                "action": {"method": "save_visit", "args": [{"patient_id": p["id"], "doctor_id": did, "start": start, "end": end,
                                                             "status": "Запланирован", "title": "", "comment": "Записано через помощника"}],
                           "ok": "Записать", "done": f"{p['name']} записан(а) на {_fmt(day)}, {start[11:]}", "go": {"day": day.isoformat()}}}

    def t_task(self, text, intent, ctx):
        text2, a = self._merged(text, intent)
        p, many = self._patient_of(text2, ctx, need=False)
        if many:
            return self._choose(many)
        due = parse_due(text) or date.today()
        what = str(a.get("text") or "").strip() or re.sub(r"^(?:напомни\w*|поставь задачу|задача)\s*[:,-]?\s*", "", text, flags=re.I)
        what = re.sub(r"\s+через\s+\S+(?:\s+(?:дн\w*|недел\w*|месяц\w*))?|\s+(?:завтра|послезавтра|сегодня)\b", "", what, flags=re.I).strip(" ,.")
        what = (what[0].upper() + what[1:]) if what else "Связаться с пациентом"
        u = self._user()
        f = {"title": what[:200], "patient_id": p["id"] if p else None, "due": due.isoformat(), "assignee": u["login"] if u else "",
             "comment": "Поставлено через помощника"}
        return {"text": f"Поставить задачу «{f['title']}»" + (f" по пациенту {p['name']}" if p else "") + f" на {_fmt(due)}?",
                "action": {"method": "crm_task_save", "args": [f], "ok": "Поставить задачу", "done": "Задача поставлена — она в CRM → «Задачи»"}}

    def t_note(self, text, intent, ctx):
        text2, a = self._merged(text, intent)
        p, many = self._patient_of(text2, ctx)
        if many:
            return self._choose(many)
        body = str(a.get("text") or "").strip() or re.sub(r"^(?:заметк\w*|примечани\w*|запомни)\s*[:,-]?\s*", "", text, flags=re.I)
        sur = str(p["name"] or "").split()[0] if p["name"] else ""
        if sur:  # «заметка Петровой: …» → the text after the name (and first name)
            forms = sorted(set(surname_forms(sur).values()) | {_low(sur)}, key=len, reverse=True)
            body = re.sub(r"^(?:для\s+|к\s+|про\s+)?(?:" + "|".join(map(re.escape, forms)) + r")(?:\s+[А-ЯЁ][а-яё]+){0,2}\s*[:,-]\s*", "", body, flags=re.I)
            body = re.sub(r"^(?:для\s+|к\s+|про\s+)?(?:" + "|".join(map(re.escape, forms)) + r")\s+", "", body, flags=re.I)
        body = body.strip(" :,-") or text
        return {"text": f"Записать примечание в карточку {p['name']}: «{body}»?",
                "action": {"method": "add_note", "args": [p["id"], body], "ok": "Записать", "done": "Примечание записано в карточку"}}


# ------------------------------------------------------------ voice notes --
def voice_note(text: str, today=None) -> dict:
    """13.4: a spoken note → {'text', 'task': {'title', 'due'} | None}. «Перезвонить через неделю» becomes a task."""
    t = " ".join(str(text or "").split())
    if not t:
        return {"text": "", "task": None}
    t = t[0].upper() + t[1:]
    low = _low(t)
    task = None
    if re.search(r"перезвон|позвонить|напомн|пригласить|записать на|связаться|написать пациент", low):
        due = parse_due(low, today) or (today or date.today()) + timedelta(days=1)
        title = re.sub(r"\s+через\s+\S+(?:\s+(?:дн\w*|недел\w*|месяц\w*))?", "", t, flags=re.I).strip(" ,.")
        task = {"title": title[:200] or "Связаться с пациентом", "due": due.isoformat()}
    return {"text": t if t.endswith((".", "!", "?")) else t + ".", "task": task}
