"""Optional AI layer: a language model puts a dictated protocol into the record fields and words it
the way a medical record is written (form 043/у style, ICD-10, FDI tooth numbers).

Providers:
  yandex    — YandexGPT in Yandex AI Studio (OpenAI-compatible API, API key + folder id)
  gigachat  — GigaChat (Sber): OAuth by authorization key, then chat API
  local     — Ollama with Qwen or Gemma downloaded and run by the program itself (llm_local.py)
  openai    — any other OpenAI-compatible service or a local model server (e.g. Ollama)

Off by default. Before anything is sent, the patient's name and phone numbers are removed.
If the AI is off, offline or fails, the offline rules in dictation.py are used.
"""
from __future__ import annotations

import json
import re
import ssl
import time
import uuid

import config
import dictation
from catalog import MKB, TOOTH_STATUSES

PROVIDERS = {
    "yandex": {"title": "YandexGPT (Яндекс)", "base_url": "https://llm.api.cloud.yandex.net/v1",
               "models": {"yandexgpt-lite": "YandexGPT Lite — дешевле", "yandexgpt": "YandexGPT Pro — точнее"},
               "price": {"yandexgpt-lite": 0.2, "yandexgpt": 0.8}},
    "gigachat": {"title": "GigaChat (Сбер)", "base_url": "https://gigachat.devices.sberbank.ru/api/v1",
                 "oauth_url": "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
                 "models": {"GigaChat-2": "GigaChat Lite — дешевле", "GigaChat-2-Pro": "GigaChat Pro", "GigaChat-2-Max": "GigaChat Max — точнее"},
                 "price": {"GigaChat-2": 0.065, "GigaChat-2-Pro": 0.5, "GigaChat-2-Max": 0.65}},
    "local": {"title": "ИИ на этом компьютере (бесплатно)", "base_url": "", "models": {}, "price": {}},
    "openai": {"title": "Другой сервис или своя модель (OpenAI-совместимый API)", "base_url": "", "models": {}, "price": {}},
}
TOKENS_PER_DICTATION = 3000  # instructions + ICD-10 list + dictation + answer, measured roughly

DEFAULTS = {"enabled": False, "provider": "yandex", "base_url": "", "model": "yandexgpt-lite", "key_enc": "", "folder": "",
            "scope": "GIGACHAT_API_CORP", "oauth_url": "", "style": True, "auto_insert": False, "timeout": 30}

SYSTEM = (
    "Ты медицинский регистратор стоматологической клиники. Тебе дают продиктованный врачом протокол приёма "
    "(распознанная речь, возможны ошибки распознавания). Разложи его по разделам медицинской карты и верни ТОЛЬКО JSON без пояснений:\n"
    '{"complaints": "", "anamnesis": "", "objective": "", "treatment": "", "recommendations": "", "next_visit": "", '
    '"diagnoses": [{"code": "", "tooth": ""}], "teeth": {"36": "Пломба"}}\n'
    "Разделы: complaints — жалобы; anamnesis — анамнез заболевания и жизни; objective — объективно: внешний осмотр, "
    "осмотр полости рта, локальный статус (Status localis), данные зондирования, перкуссии, ЭОД, рентгенографии; "
    "treatment — проведённое лечение по этапам с названиями препаратов и материалов; recommendations — рекомендации пациенту; "
    "next_visit — дата или срок следующего визита и план.\n"
    "{style}"
    "Нельзя: добавлять факты, которых нет в диктовке; ставить диагнозы, которые врач не называл; придумывать препараты, "
    "дозировки и зубы. Если раздела нет в диктовке — пустая строка. Исправляй очевидные ошибки распознавания медицинских терминов. "
    "Номера зубов — по системе FDI (ВОЗ): 11–48, молочные 51–85. Коды МКБ-10 бери только из списка: {mkb}. "
    "Состояния зубов для формулы — только из списка: {statuses}; ставь состояние после лечения (вылеченный кариес — «Пломба»)."
)
STYLE = (
    "Стиль записи — как в медицинской карте стоматологического больного (форма 043/у): официально-деловой медицинский язык, "
    "безличные и страдательные конструкции («Жалобы на…», «Проведено…», «Рекомендовано…»), полные медицинские термины "
    "без разговорных слов и без сокращений, кроме общепринятых (МКБ-10, ЭОД, ЭДТА, мм, мл, мг); каждый раздел — законченные "
    "предложения с заглавной буквы и точкой в конце; единицы измерения — по ГОСТ 8.417 (мм, мл, мг, мин); даты — ДД.ММ.ГГГГ; "
    "номер зуба пиши в тексте как «зуб 3.6» или «36» — так, как продиктовал врач.\n"
)

_token = {"value": "", "until": 0}


def settings() -> dict:
    return {**DEFAULTS, **(config.load_settings().get("ai") or {})}


def public_settings() -> dict:
    s = settings()
    return {k: s[k] for k in ("enabled", "provider", "base_url", "model", "folder", "scope", "style", "auto_insert")} | {
        "has_key": bool(s["key_enc"]), "providers": {k: {"title": v["title"], "models": v["models"]} for k, v in PROVIDERS.items()},
        "cost": cost_estimate(s)}


def cost_estimate(s=None) -> dict:
    """Roughly how much one dictation and a month of dictations cost with the chosen model."""
    s = s or settings()
    price = PROVIDERS.get(s["provider"], {}).get("price", {}).get(s["model"])
    if price is None:
        return {}
    one = price * TOKENS_PER_DICTATION / 1000
    return {"per_1000_tokens": price, "per_dictation": round(one, 2), "per_month_10_doctors": round(one * 10 * 15 * 22)}


def endpoint_error(url: str, what: str = "ключ и данные передаются открыто (http — только для ИИ на этом компьютере)") -> str:
    """Logins and keys go only over https; plain http only to this computer (a local model). '' when fine."""
    from urllib.parse import urlsplit  # noqa: PLC0415
    try:
        u = urlsplit(str(url or "").strip())
        host = (u.hostname or "").lower()
    except ValueError:
        return "Неверный адрес сервиса"
    if u.scheme not in ("http", "https") or not host:
        return "Адрес сервиса должен начинаться с https://"
    if u.scheme == "http" and host not in ("localhost", "127.0.0.1", "::1"):
        return f"Адрес сервиса должен начинаться с https:// — по http {what}"
    return ""


def _dest(s: dict) -> str:
    return (s.get("base_url") or PROVIDERS.get(s.get("provider"), {}).get("base_url") or "").strip().rstrip("/")


def save(f: dict) -> dict:
    cur = settings()
    new = {k: f[k] for k in ("provider", "base_url", "model", "folder", "scope") if k in f}
    new = {k: str(v or "").strip() for k, v in new.items()}
    for k in ("enabled", "style", "auto_insert"):
        if k in f:
            new[k] = bool(f[k])
    if f.get("key"):
        new["key_enc"] = config.protect(str(f["key"]).strip())
    merged = {**cur, **new}
    if merged["provider"] not in PROVIDERS:
        raise ValueError("Неизвестный сервис ИИ")
    if not f.get("key") and merged["key_enc"] and _dest(merged) != _dest(cur):
        merged["key_enc"] = ""  # the saved key never goes to another address: type it again for the new one
    if merged["provider"] != "local" and merged["base_url"]:
        bad = endpoint_error(merged["base_url"])
        if bad:
            raise ValueError(bad)
    if merged["enabled"]:
        if not merged["model"]:
            raise ValueError("Скачайте модель ниже — после скачивания она включится сама" if merged["provider"] == "local"
                             else "Выберите модель")
        if merged["provider"] == "yandex" and not merged["folder"]:
            raise ValueError("Укажите идентификатор каталога Yandex Cloud (folder id)")
        if merged["provider"] == "openai" and not merged["base_url"]:
            raise ValueError("Укажите адрес сервиса")
        if merged["provider"] in ("yandex", "gigachat") and not merged["key_enc"]:
            raise ValueError("Укажите ключ")
    merged["base_url"] = merged["base_url"].rstrip("/")
    config.save_settings({"ai": merged})
    _token.update(value="", until=0)
    return public_settings()


def _anonymize(text: str, names=()) -> str:
    for n in names:
        for part in str(n or "").split():
            if len(part) >= 3:
                text = re.sub(re.escape(part), "Пациент", text, flags=re.I)
    return re.sub(r"\+?\d[\d\s()-]{8,}\d", "[телефон]", text)


def anonymize(text: str, names=()) -> str:
    """The patient's name → «Пациент», phone numbers → «[телефон]». Everything sent to a model goes through this."""
    return _anonymize(str(text or ""), names)


def enabled() -> bool:
    return bool(settings()["enabled"])


# 2.13: the common part of every request — the same words open every prompt, so a local model reuses its cache
BASE = ("Ты помощник стоматологической клиники в программе Dental Desk. Пиши по-русски (другой язык — только когда "
        "просят перевод), простыми ясными предложениями, без markdown, звёздочек и решёток. Не выдумывай факты, диагнозы, "
        "препараты, дозировки, цены и сроки, которых нет в данных. Имя пациента в данных заменено словом «Пациент» — "
        "так и пиши или обращайся на «вы». Решения о лечении принимает врач: ты готовишь черновик, врач проверяет.")


def clean_answer(text: str) -> str:
    """A model's answer without markdown marks and polite openings («Конечно! Вот…»)."""
    t = str(text or "").replace("\r", "").strip()
    t = re.sub(r"^```\w*\n?|```$", "", t).strip()
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"(?m)^\s*#{1,6}\s*", "", t)
    t = re.sub(r"(?m)^\s*[*•]\s+", "— ", t)
    t = re.sub(r"^(?:Конечно|Хорошо|Вот|Разумеется)[^\n]{0,80}?[:!]\s*\n+", "", t, flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


GREETING = re.compile(r"^\s*(?:(?:Здравствуйте|Добрый\s+день)(?:[\s,]+«?пациент\w*»?)?|(?:Уважаем\w*|Дорог\w*)(?:\s+[^\s,.!]+){0,4})"
                      r"\s*[,.!]\s*", re.I)


def tokens_for(chars: int) -> int:
    """How many tokens a model may spend on a text of `chars` letters: a Russian token is 2.5–4 letters, plus a margin
    so the model ends its sentence itself; what goes over the length is cut by fit()."""
    return int(chars / 2.5) + 40


def fit(text: str, limit: int) -> str:
    """A text no longer than `limit` letters, cut at whole sentences (lines for a list), never in the middle of a word.
    A reply cut by the token limit loses its unfinished tail."""
    t = str(text or "").strip()
    if not limit or len(t) <= limit:
        return t
    lines = t.split("\n")
    if len(lines) > 1:  # a list or paragraphs: whole lines first
        out = []
        for ln in lines:
            if len("\n".join(out + [ln])) > limit:
                break
            out.append(ln)
        if out:
            return "\n".join(out).strip()
    parts = re.split(r"(?<=[.!?…])\s+", t)
    out = ""
    for p in parts:
        if len((out + " " + p).strip()) > limit:
            break
        out = (out + " " + p).strip()
    if out:
        return out
    cut = t[:limit - 1]
    cut = cut[:cut.rfind(" ")] if " " in cut else cut
    return cut.rstrip(" ,;:—-") + "…"


def generate(task: str, text: str, names=(), timeout=None, base=True, max_chars=None) -> str:
    """A text from the model: `task` says what to write, `text` is the data (made anonymous here).
    base=False — without the common rules (translation: they say «write in Russian»).
    max_chars — the longest text wanted: the model gets as many tokens and the reply is cut at whole sentences.
    Raises ValueError if the AI is off or fails."""
    s = settings()
    if not s["enabled"]:
        raise ValueError("ИИ выключен")
    msgs = [{"role": "system", "content": (BASE + "\n" if base else "") + task.strip()},
            {"role": "user", "content": _anonymize(str(text or ""), names)}]
    out = clean_answer(_chat(msgs, {**s, "timeout": timeout or max(int(s.get("timeout") or 30), 60),
                                    "max_tokens": tokens_for(max_chars) if max_chars else None}))
    if max_chars:
        out = fit(GREETING.sub("", out, count=1).strip(), max_chars)
        out = out[:1].upper() + out[1:]
    if not out:
        raise ValueError("ИИ вернул пустой ответ")
    return out


def can_see(s=None) -> bool:
    """3.32: may a picture be sent to the chosen model — a model on this computer that sees pictures (Gemma 3), or an
    OpenAI-compatible service (tried; a service that refuses pictures gets the text). YandexGPT and GigaChat: text only."""
    s = s or settings()
    if s.get("provider") == "local":
        import llm_local  # noqa: PLC0415
        return llm_local.can_see(s.get("model") or "")
    return s.get("provider") == "openai"


def look(task_see: str, task_read: str, text: str, image_b64: str = "", timeout=None) -> str:
    """3.32: the photo of a package (and the text the OCR read on it) to the model. A package carries no patient data, so
    nothing is made anonymous here (the digits of a barcode would pass for a phone number). A model that sees pictures gets
    the photo with `task_see`; one that does not — or refuses the picture — the text with `task_read`.
    Raises ValueError if the AI is off or fails, or there is neither a picture it can see nor text."""
    s = settings()
    if not s["enabled"]:
        raise ValueError("ИИ выключен")
    s = {**s, "timeout": timeout or max(int(s.get("timeout") or 30), 120), "max_tokens": 700}
    err = None
    if image_b64 and can_see(s):
        try:
            return _chat([{"role": "system", "content": task_see},
                          {"role": "user", "content": text or "Прочитай упаковку на фото.", "images": [image_b64]}], s)
        except ValueError as e:  # a service without pictures: the text below
            err = e
    if not str(text or "").strip():
        raise err or ValueError("Модель ИИ не видит картинок, а текст на упаковке не распознан")
    return _chat([{"role": "system", "content": task_read}, {"role": "user", "content": text}], s)


def _openai_images(messages) -> list:
    """Ollama's {"content", "images": [base64]} → the OpenAI form: a text part and image_url parts."""
    out = []
    for m in messages:
        if m.get("images"):
            parts = [{"type": "text", "text": m.get("content") or ""}]
            parts += [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in m["images"]]
            out.append({"role": m["role"], "content": parts})
        else:
            out.append(m)
    return out


def _session():
    """requests session that trusts the Windows certificate store too: GigaChat uses the Russian
    national root certificate (НУЦ Минцифры), which is installed into Windows, not into Python."""
    import requests  # noqa: PLC0415
    from requests.adapters import HTTPAdapter  # noqa: PLC0415

    class WinStore(HTTPAdapter):
        def init_poolmanager(self, *a, **kw):
            ctx = ssl.create_default_context()
            try:
                import certifi  # noqa: PLC0415
                ctx.load_verify_locations(certifi.where())
            except Exception:  # noqa: BLE001
                pass
            kw["ssl_context"] = ctx
            return super().init_poolmanager(*a, **kw)
    s = requests.Session()
    s.mount("https://", WinStore())
    return s


def _gigachat_token(s, http) -> str:
    import requests  # noqa: PLC0415
    if _token["value"] and time.time() < _token["until"] - 60:
        return _token["value"]
    url = s.get("oauth_url") or PROVIDERS["gigachat"]["oauth_url"]
    try:
        r = http.post(url, timeout=15, data={"scope": s.get("scope") or "GIGACHAT_API_CORP"},
                      headers={"Authorization": f"Basic {config.unprotect(s['key_enc'])}", "RqUID": str(uuid.uuid4()),
                               "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    except requests.exceptions.SSLError as e:
        raise ValueError("Не удалось проверить сертификат GigaChat. Установите в Windows корневой сертификат "
                         "«Russian Trusted Root CA» (Минцифры) с сайта Госуслуг и повторите.") from e
    except requests.RequestException as e:
        raise ValueError(f"GigaChat недоступен: {e.__class__.__name__}") from e
    if r.status_code != 200:
        raise ValueError(f"GigaChat не принял ключ (HTTP {r.status_code}). Проверьте ключ авторизации и тип доступа.")
    j = r.json()
    _token["value"] = j.get("access_token", "")
    exp = j.get("expires_at") or 0
    _token["until"] = exp / 1000 if exp > 1e11 else (exp or time.time() + 1500)
    return _token["value"]


def _chat(messages, s=None) -> str:
    import requests  # noqa: PLC0415
    s = s or settings()
    prov = s["provider"]
    if prov == "local":  # Ollama started by the program itself: nothing leaves the computer
        import llm_local  # noqa: PLC0415
        return llm_local.chat(messages, s["model"], s.get("timeout", 30), s.get("max_tokens"))
    messages = _openai_images(messages)  # 3.32: a picture of a package, in the form of the OpenAI API
    http = _session()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    base = (s.get("base_url") or PROVIDERS[prov]["base_url"]).rstrip("/")
    model = s["model"]
    if prov == "yandex":
        headers["Authorization"] = f"Bearer {config.unprotect(s['key_enc'])}"  # API key of a service account
        headers["OpenAI-Project"] = s["folder"]
        if not model.startswith("gpt://"):
            model = f"gpt://{s['folder']}/{model}/latest"
    elif prov == "gigachat":
        headers["Authorization"] = f"Bearer {_gigachat_token(s, http)}"
    elif s["key_enc"]:
        headers["Authorization"] = f"Bearer {config.unprotect(s['key_enc'])}"
    key = (prov, base, model)
    params = dict(_params.get(key) or _first_params(prov, base, model))
    for _ in range(6):
        reasoning = "max_completion_tokens" in params
        timeout = max(s.get("timeout", 30), 90) if reasoning else s.get("timeout", 30)
        send = dict(params)
        if s.get("max_tokens") and "max_tokens" in send:  # a short text gets a short limit (reasoning models keep theirs)
            send["max_tokens"] = min(int(send["max_tokens"]), int(s["max_tokens"]))
        try:
            r = http.post(f"{base}/chat/completions", headers=headers, timeout=timeout,
                          json={"model": model, "messages": messages, **send})
        except requests.exceptions.SSLError as e:
            raise ValueError("Ошибка сертификата при подключении к ИИ-сервису") from e
        except requests.RequestException as e:
            raise ValueError(f"ИИ-сервис недоступен: {e.__class__.__name__}") from e
        fixed = _adapt(params, r) if r.status_code in (400, 422) else None
        if fixed is None:
            break
        params = fixed
    if r.status_code == 401 and prov == "gigachat":
        _token.update(value="", until=0)
    if r.status_code != 200:
        raise ValueError(f"ИИ-сервис ответил ошибкой HTTP {r.status_code}: {r.text[:200]}")
    _params[key] = params
    try:
        choice = r.json()["choices"][0]
        content = choice["message"].get("content") or ""
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise ValueError("ИИ-сервис вернул непонятный ответ") from e
    if not content.strip() and choice.get("finish_reason") == "length":
        raise ValueError("Модель потратила весь лимит на размышления и не дала ответ. Выберите модель попроще (например, mini).")
    return content


_params: dict = {}  # request parameters that worked for (provider, address, model)


_REASONING = re.compile(r"^(gpt-5|o\d)", re.I)


def _first_params(prov: str, base: str, model: str) -> dict:
    """3.7.1: OpenAI itself gets max_completion_tokens at once — its newer models refuse max_tokens, and every
    current OpenAI chat model takes max_completion_tokens. Reasoning models (gpt-5, o-series) count their hidden
    reasoning against the limit, so they get more room and a low effort. Other services (YandexGPT, GigaChat,
    a model server of the clinic) keep the classic max_tokens."""
    if prov == "openai" and "api.openai.com" in base.lower():
        if _REASONING.match(model.split("/")[-1]):
            return {"max_completion_tokens": 8000, "reasoning_effort": "low"}
        return {"temperature": 0.1, "max_completion_tokens": 2000}
    return {"temperature": 0.1, "max_tokens": 2000}


def _adapt(params: dict, r) -> dict | None:
    """Newer OpenAI models (gpt-5, o-series) reject max_tokens and a custom temperature; older servers do not know
    max_completion_tokens. Read which parameter the service complained about and return corrected parameters,
    or None if nothing to fix."""
    msg, param = "", ""
    try:
        err = r.json().get("error") or {}
        if isinstance(err, dict):
            msg, param = str(err.get("message") or ""), str(err.get("param") or "")
        else:
            msg = str(err)
    except (ValueError, AttributeError):
        pass
    text = f"{msg} {param} {(r.text or '')[:2000]}"
    p = dict(params)
    if "max_tokens" in p and "max_completion_tokens" in text:
        # reasoning models count their hidden reasoning against this limit, so give more room
        del p["max_tokens"]
        p["max_completion_tokens"] = 8000
        p.setdefault("reasoning_effort", "low")
        return p
    if "max_completion_tokens" in p and (param == "max_completion_tokens" or re.search(r"\bmax_completion_tokens\b", text)):
        del p["max_completion_tokens"]  # a server that knows only the classic name
        p.pop("reasoning_effort", None)
        p["max_tokens"] = 2000
        return p
    for name in ("temperature", "reasoning_effort", "max_tokens"):
        if name in p and (param == name or re.search(rf"\b{name}\b", text)):
            del p[name]
            return p
    return None


def _validate(obj: dict) -> dict:
    codes = dict(MKB)
    fields = {k: str(obj.get(k) or "").strip() for k in ("complaints", "anamnesis", "objective", "treatment", "recommendations", "next_visit")}
    diagnoses = []
    for d in obj.get("diagnoses") or []:
        if not isinstance(d, dict):
            continue
        code = str(d.get("code") or "").upper().replace("К", "K").strip()
        tooth = str(d.get("tooth") or "").replace(".", "").strip()
        if code in codes and (not tooth or tooth in dictation.VALID):
            diagnoses.append({"code": code, "title": codes[code], "tooth": tooth})
    teeth = {}
    for k, v in (obj.get("teeth") or {}).items():
        k = str(k).replace(".", "")
        if k in dictation.VALID and v in TOOTH_STATUSES:
            teeth[k] = v
    return {"fields": {k: v for k, v in fields.items() if v}, "diagnoses": diagnoses, "teeth": teeth}


def prompt(s=None) -> str:
    s = s or settings()
    return (SYSTEM.replace("{style}", STYLE if s.get("style", True) else "Пиши грамотным медицинским языком.\n")
            .replace("{mkb}", "; ".join(f"{c} {t}" for c, t in MKB)).replace("{statuses}", ", ".join(TOOTH_STATUSES)))


CONVERSATION = (
    "Сейчас тебе дают не диктовку, а расшифровку разговора на приёме. Реплики подписаны программой по голосу: "
    "«Врач:», «Ассистент:», «Пациент:» (у коротких реплик подпись может быть ошибочной — проверяй по смыслу). "
    "Жалобы и анамнез бери из слов пациента и из вопросов врача, на которые пациент ответил; объективно, диагноз, "
    "лечение, рекомендации и следующий визит — из слов врача (и ассистента, если он называет материалы и препараты). "
    "Приветствия, бытовые разговоры, команды вроде «откройте рот», «сплюньте» в медкарту не переносить. "
    "Пиши разделы своими словами в стиле медкарты, а не репликами.\n"
)


def structure(text: str, names=(), conversation=False) -> dict:
    """Dictation (or a signed visit conversation) → record fields via the model.
    Raises ValueError if the AI is off or fails."""
    s = settings()
    if not s["enabled"]:
        raise ValueError("ИИ выключен")
    system = prompt(s) + ("\n" + CONVERSATION if conversation else "")
    content = _chat([{"role": "system", "content": system}, {"role": "user", "content": _anonymize(text, names)}], s)
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise ValueError("ИИ не вернул данные в нужном виде")
    try:
        return _validate(json.loads(m.group(0)))
    except ValueError as e:
        raise ValueError("ИИ вернул данные с ошибкой") from e


def test() -> str:
    s = settings()
    reply = _chat([{"role": "user", "content": "Ответь одним словом: работает"}], {**s, "timeout": 20})
    return f"ИИ отвечает: «{reply.strip()[:60]}»"
