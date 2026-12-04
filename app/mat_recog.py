"""3.32: a new material by the photo of its package — what is printed on it, read on the clinic's computer.

The phone of someone who creates material cards (the right «Склад: приход, списание, инвентаризация» — the stock manager, the
управляющий, the director) photographs a package. The photo comes to a computer of the clinic — through the cloud of the
stock (it waits there until a computer takes it, stock_cloud.py) or straight over the clinic's Wi-Fi (phone_lan.py) — and
this module reads it:

1. the text of the package by the OCR built into Windows 10 and 11 (Windows.Media.Ocr, Russian and English; free, nothing
   leaves the computer, a second or two) — the lines with the height of their letters;
2. the AI of the program set in «Голос и ИИ», when it is on: a model that sees pictures (Gemma 3 on this computer, an
   OpenAI-compatible service with pictures) reads the photo itself, with the text of step 1 as a hint; a model that does
   not (YandexGPT, GigaChat, Qwen) gets the text of step 1. It answers the fields of the card as JSON;
3. without the AI, or when it fails, simple rules over the text of step 1: the barcode (EAN with a right check digit),
   «годен до», the lot, the pack («2 шприца по 2 г»), the unit, a known manufacturer, the largest line as the name.

What comes back is a draft: the person checks every field on the phone before the card is made. A package carries no
patient data, so the photo may go to the AI service the clinic chose (with the AI on this computer it goes nowhere).
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

log = logging.getLogger("mat_recog")

UNITS = ["шт", "уп", "мл", "г", "фл", "амп", "карп", "набор", "пара", "м"]  # stock.UNITS
# the categories the program offers for a material (app/ui/stock.js MAT_CATS); the clinic's own ones in use come first
CATS = ["Пломбировочные материалы", "Анестезия", "Эндодонтия", "Ортопедия и слепочные материалы", "Хирургия и имплантация",
        "Гигиена и профилактика", "Дезинфекция и стерилизация", "Расходные одноразовые", "Хозяйственные товары", "Канцелярия"]
FIELDS = {"name": 200, "manufacturer": 120, "description": 200, "form": 120, "unit": 20, "category": 100, "barcode": 60,
          "expires": 10, "lot": 40, "shelf_life": 80, "storage": 200}
OCR_TIMEOUT = 40
AI_TIMEOUT = 150

# the makers of dental materials a package usually names (the rules find them in the text; the AI reads any)
MAKERS = ["3M", "3M ESPE", "Dentsply Sirona", "Dentsply", "Ivoclar Vivadent", "Ivoclar", "GC", "VOCO", "Kerr", "Septodont",
          "Kulzer", "Heraeus Kulzer", "Ultradent", "Coltene", "Shofu", "Tokuyama", "Bisco", "Kuraray Noritake", "Kuraray",
          "Zhermack", "Spident", "Meta Biomed", "Medicept", "Inibsa", "Pierre Rolland", "Acteon", "Detax", "DMG", "Micerium",
          "Cerkamed", "Produits Dentaires", "PD", "Mani", "VDW", "FKG", "Dentaurum", "Hu-Friedy", "Medenta", "Sirona",
          "Promedica", "Dentex", "Latus", "Целит", "ВладМиВа", "Омега-Дент", "Стома", "Технодент", "Радуга-Р", "Медполимер",
          "Стомаджен", "Латус", "Вертекс", "Ультрадент", "Септодонт", "Дентсплай", "ВОКО"]
# what a word of the package says about the category (the program's own list; the clinic's similar one is taken instead)
CAT_RULES = [
    ("Анестезия", r"анест|артикаин|ультракаин|убистезин|септанест|мепивака|лидокаин|скандонест|карпул|articain|anesth|lidocain|mepivac"),
    ("Эндодонтия", r"эндо|endo|файл|file|гуттаперч|gutta|каналь|канал|гипохлорит|hypochlor|эдта|edta|штифт|точк[аи]|paper point|apex"),
    ("Пломбировочные материалы", r"композит|composit|пломб|адгез|adhes|бонд|bond|протрав|etch|цемент|cement|стеклоиономер|glass ionomer|flow|флоу|херметик|герметик|sealant"),
    ("Ортопедия и слепочные материалы", r"слепоч|оттиск|impression|альгинат|alginat|силикон|silicon|гипс|plaster|воск|wax|коронк|crown|временн"),
    ("Хирургия и имплантация", r"шовн|sutur|нить|имплант|implant|костн|bone|мембран|membran|хирург|surg|гемостат|hemostat|скальпел|scalpel"),
    ("Гигиена и профилактика", r"профилакт|фтор|fluor|гигиен|hygien|полир|polish|паст[аы]\s+проф|отбел|whiten|реминерал"),
    ("Дезинфекция и стерилизация", r"дезинф|disinf|антисепт|antisept|стерил|steril|хлоргекс|chlorhex|спирт|alcohol|крафт-пакет|пакет для стерил"),
    ("Расходные одноразовые", r"перчат|glove|маск[аи]|mask|салфет|нагрудник|слюноотсос|saliva ejector|стакан|шапоч|бахил|валик|roll|аппликатор|applicator|микробраш|microbrush"),
]
# the unit a word of the pack means
UNIT_WORDS = [(r"карпул|cartridge|carpule", "карп"), (r"флакон|bottle|vial|флак", "фл"), (r"ампул|ampoul", "амп"),
              (r"набор|kit|комплект", "набор"), (r"пар[аы]\b|pairs?\b", "пара"),
              (r"упаковк|пачк|коробк|\bуп\b|box|pack", "уп"),
              (r"шприц|syringe|капсул|capsule|туб[аы]?|tube|банк|jar|штук|\bшт\b|pcs|pieces|рулон|roll", "шт")]
PACK = re.compile(r"(\d+)\s*(шприц\w*|карпул\w*|флакон\w*|ампул\w*|капсул\w*|туб\w*|банк\w*|пакет\w*|рулон\w*|пар\w*|шт\.?|pcs|syringes?|"
                  r"capsules?|cartridges?|bottles?)(?:\s*(?:по|x|х|×|\*)\s*(\d+(?:[.,]\d+)?)\s*(мл|ml|г|g|мг|mg|м|m)\b)?", re.I)
VOLUME = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(мл|ml|г|g|гр)(?![a-zа-яё])", re.I)
SHADE = re.compile(r"(?<![\w.,])(O?[ABCDАВСО][1-4](?:[.,]5)?|OA\d|BL\d)(?![\w.,])")  # a shade by the VITA scale
LOOKALIKE = str.maketrans("АВСЕНКМОРТХ", "ABCEHKMOPTX")
DATE_HINT = r"(?:годен\s*до|годн\w*\s*до|срок\s*годности(?:\s*до)?|использовать\s*до|exp(?:iry|\.|iration)?(?:\s*date)?|use\s*by|best\s*before)"
DATE = r"(\d{4}[./-]\d{1,2}(?:[./-]\d{1,2})?|\d{1,2}[./-]\d{4}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})"
LOT = re.compile(r"(?:сери[яи]|партия|lot(?:\s*no\.?)?|batch|ch\.?-?b\.?)\s*[:№#.]?\s*([A-Z0-9][A-Z0-9/-]{2,19})", re.I)


# ------------------------------------------------------------------------------------------------- the barcode --
def ean_ok(code: str) -> bool:
    """An EAN-8, UPC-A, EAN-13 or GTIN-14 with a right check digit."""
    s = str(code or "")
    if not s.isdigit() or len(s) not in (8, 12, 13, 14):
        return False
    body, check = s[:-1], int(s[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def _barcode_in(text: str) -> str:
    for m in re.finditer(r"(?<!\d)(\d[\d ]{6,22}\d)(?!\d)", text):
        d = m.group(1).replace(" ", "")
        if ean_ok(d):
            return d
    return ""


# ----------------------------------------------------------------------------------------------------- the OCR --
OCR_PS = r"""
param([string]$Path, [string]$Lang)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Op($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $null = $task.Wait(-1); $task.Result }
$out = @()
$file = Wait-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Path)) ([Windows.Storage.StorageFile])
$stream = Wait-Op ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$dec = Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bmp = Wait-Op ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
foreach ($tag in $Lang.Split(',')) {
  $lng = New-Object Windows.Globalization.Language $tag
  if (-not [Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lng)) { continue }
  $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lng)
  $res = Wait-Op ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  foreach ($ln in $res.Lines) {
    $h = 0; $y = 1e9; $x = 1e9
    foreach ($w in $ln.Words) { $r = $w.BoundingRect; if ($r.Height -gt $h) { $h = $r.Height }; if ($r.Y -lt $y) { $y = $r.Y }; if ($r.X -lt $x) { $x = $r.X } }
    $out += [pscustomobject]@{ lang = $tag; text = $ln.Text; h = [int]$h; y = [int]$y; x = [int]$x }
  }
}
$stream.Dispose()
ConvertTo-Json -InputObject @($out) -Compress
"""


def _ps_file() -> Path:
    """The OCR script, written next to the program's data on first use (nothing to ship, no encoded command line)."""
    import config  # noqa: PLC0415
    p = config.data_dir() / "ocr" / "ocr-3.32.ps1"
    if not p.exists() or p.read_text(encoding="utf-8-sig", errors="replace") != OCR_PS:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(OCR_PS, encoding="utf-8-sig")  # the BOM: PowerShell 5.1 reads the file as UTF-8
    return p


def ocr(jpeg: bytes, langs=("ru", "en-US"), timeout=OCR_TIMEOUT) -> list[dict]:
    """The lines of text on the photo: [{"lang", "text", "h" (the height of the letters, px), "y", "x"}], by the OCR of Windows.
    [] when there is no text, no OCR (not Windows, an old Windows, no language) or it failed — recognition goes on without it."""
    if os.name != "nt" or not jpeg:
        return []
    fd, tmp = tempfile.mkstemp(suffix=".jpg", prefix="dd-ocr-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(jpeg)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(_ps_file()),
                            "-Path", tmp, "-Lang", ",".join(langs)], capture_output=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
        if r.returncode != 0:
            log.info("ocr: %s", r.stderr.decode("utf-8", "replace")[:300])
            return []
        raw = r.stdout.decode("utf-8", "replace").strip().lstrip("﻿")
        data = json.loads(raw or "[]")
        return [{"lang": str(x.get("lang") or ""), "text": str(x.get("text") or "").strip(), "h": int(x.get("h") or 0),
                 "y": int(x.get("y") or 0), "x": int(x.get("x") or 0)} for x in (data if isinstance(data, list) else [data])
                if isinstance(x, dict) and str(x.get("text") or "").strip()]
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        log.info("ocr failed: %s", e)
        return []
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def ocr_text(lines: list[dict]) -> str:
    """The text for a model, a line per line of the package."""
    return "\n".join(x["text"] for x in merged(lines))[:3000]


def merged(lines: list[dict]) -> list[dict]:
    """One reading per line: the Russian one, unless the line is written in Latin letters (a brand, «Filtek») — then the
    English one, which reads Latin better; a line only one of them found is kept. In the order of the package."""
    ru = [x for x in lines if x.get("lang", "ru") == "ru"]
    en = [x for x in lines if x.get("lang", "ru") != "ru"]
    out, used = [], set()
    for r in ru:
        twin = next((i for i, e in enumerate(en) if i not in used and abs(e["y"] - r["y"]) <= 4 and abs(e["x"] - r["x"]) <= 6), None)
        if twin is not None:
            used.add(twin)
            if len(re.findall(r"[A-Za-z]", r["text"])) > len(re.findall(r"[А-Яа-яЁё]", r["text"])):
                out.append(en[twin])
                continue
        out.append(r)
    if not ru:
        out = list(en)
    return sorted(out, key=lambda x: (x["y"], x["x"]))


# --------------------------------------------------------------------------------------------------- the rules --
def _norm_date(s: str) -> str:
    """«2028-06», «06.2028», «06/28/2028», «30.06.2028» → «2028-06» or «2028-06-30»; "" when it is no date."""
    p = [x for x in re.split(r"[./-]", s) if x]
    try:
        if len(p) == 2:
            y, m = (int(p[0]), int(p[1])) if len(p[0]) == 4 else (int(p[1]), int(p[0]))
            d = 0
        elif len(p) == 3:
            if len(p[0]) == 4:
                y, m, d = int(p[0]), int(p[1]), int(p[2])
            else:
                d, m, y = int(p[0]), int(p[1]), int(p[2])
                y += 2000 if y < 100 else 0
        else:
            return ""
    except ValueError:
        return ""
    if not (2015 <= y <= 2050 and 1 <= m <= 12 and 0 <= d <= 31):
        return ""
    return f"{y:04d}-{m:02d}" + (f"-{d:02d}" if d else "")


def unit_of(text: str) -> str:
    t = str(text or "").lower()
    if t.strip() in UNITS:
        return t.strip()
    for pat, u in UNIT_WORDS:
        if re.search(pat, t):
            return u
    if re.search(r"\d\s*(мл|ml)\b", t):
        return "мл"
    if re.search(r"\d\s*(г|g|гр)\b", t):
        return "г"
    return ""


def fit_cat(cat: str, cats=()) -> str:
    """A category of the clinic's own list when there is a like one («Пломбировочные» for «Пломбировочные материалы»), else
    one of the program's list, else ""."""
    c = str(cat or "").strip()
    if not c:
        return ""
    own = [x for x in cats if x and x.strip()]
    stem = c.casefold().split()[0][:6]
    for pool in (own, CATS):
        for x in pool:
            if x.casefold() == c.casefold():
                return x
        for x in pool:
            if x.casefold().split()[0][:6] == stem:
                return x
    return ""


def _maker(text: str) -> str:
    low = text.lower()
    best = ""
    for m in MAKERS:
        if re.search(rf"(?<![\w-]){re.escape(m.lower())}(?![\w-])", low) and len(m) > len(best):
            best = m
    return best


def parse(lines: list[dict], barcode: str = "", cats=()) -> dict:
    """The fields of the card from the text of the package by rules (no AI). Only what is found; the rest is not there."""
    ru = merged(lines)
    full = "\n".join(x["text"] for x in ru)
    out: dict = {}
    bc = re.sub(r"\D", "", str(barcode or ""))
    out["barcode"] = bc if ean_ok(bc) else _barcode_in(full)
    m = re.search(DATE_HINT + r"\s*[:.]?\s*" + DATE, full, re.I)
    if m:
        out["expires"] = _norm_date(m.group(1))
    m = LOT.search(full)
    if m and not re.fullmatch(r"\d{1,2}[./-]\d{2,4}", m.group(1)):
        out["lot"] = m.group(1)[:40]
    m = re.search(r"(?:хранить|храните|условия хранения|store)[^\n]{0,80}", full, re.I)
    if m:
        out["storage"] = m.group(0).strip(" .;")[:200]
    else:
        t = re.search(r"(?:от\s*)?[+]?\d{1,2}\s*(?:°\s*[CС])?\s*(?:до|[-–—])\s*[+]?\d{1,2}\s*°\s*[CС]", full)
        if t:
            out["storage"] = "при " + t.group(0).strip()
    m = re.search(r"срок\s*годности\s*[:—-]?\s*(\d+\s*(?:лет|года|год|месяц\w*|мес\.?))", full, re.I)
    if m:
        out["shelf_life"] = m.group(1)
    m = PACK.search(full)
    if m:
        out["form"] = re.sub(r"\s+", " ", m.group(0)).strip()
        out["unit"] = unit_of(m.group(2))
    else:
        v = VOLUME.search(full)
        if v:
            out["form"] = f"{v.group(1)} {v.group(2).lower().replace('ml', 'мл').replace('гр', 'г').replace('g', 'г')}"
    maker = _maker(full)
    if maker:
        out["manufacturer"] = maker
    # the name: the largest letters that are not the maker, a number, a date or the barcode; the shade («A2») joins it
    def plain(t):
        s = t.strip()
        letters = len(re.findall(r"[A-Za-zА-Яа-яЁё]", s))
        if letters < 3 or len(s) > 60:
            return False
        if maker and re.sub(r"\W", "", s.lower()) == re.sub(r"\W", "", maker.lower()):
            return False
        if re.search(DATE_HINT, s, re.I) or LOT.search(s) or re.search(r"\d{6,}", s.replace(" ", "")):
            return False
        return True
    if not maker:  # a maker the list does not know: a short line in capitals, about as large as the name (a band at the top)
        top = max((x["h"] for x in ru), default=0)
        caps = [x for x in ru if 1 <= len(x["text"].split()) <= 3 and len(re.findall(r"[A-Za-zА-ЯЁ]", x["text"])) >= 4
                and x["text"] == x["text"].upper() and not re.search(r"\d{3}", x["text"]) and x["h"] >= top * 0.5]
        if caps and len(caps) < len(ru):
            maker = caps[0]["text"].strip()
            out["manufacturer"] = maker.title() if re.search(r"[А-ЯЁ]", maker) and len(maker) > 4 else maker
    cand = sorted([x for x in ru if plain(x["text"])], key=lambda x: (-x["h"], x["y"]))
    sm = next((m for x in ru for m in [SHADE.search(x["text"])] if m), None)
    shade = sm.group(1).upper().translate(LOOKALIKE).replace(",", ".") if sm else ""
    if cand:
        title = cand[0]["text"].strip()
        desc = next((x["text"].strip() for x in cand[1:] if len(x["text"].split()) >= 2 and not PACK.search(x["text"])
                     and not SHADE.search(x["text"])), "")
        if desc:
            out["description"] = desc[:200]
        name = title + (f" {shade}" if shade and shade not in title.upper() else "")
        if desc and len(desc) <= 45:
            name += ", " + desc[0].lower() + desc[1:]
        out["name"] = name[:200]
    for cat, pat in CAT_RULES:
        if re.search(pat, full, re.I):
            out["category"] = fit_cat(cat, cats)
            break
    return {k: v for k, v in out.items() if v}


# ------------------------------------------------------------------------------------------------------ the AI --
TASK = (
    "Ты помогаешь вести справочник материалов стоматологической клиники. {what} Верни ТОЛЬКО JSON без пояснений:\n"
    '{{"name": "", "manufacturer": "", "description": "", "form": "", "unit": "", "category": "", "barcode": "", '
    '"expires": "", "lot": "", "shelf_life": "", "storage": ""}}\n'
    "name — торговое название с оттенком, размером или концентрацией и коротко что это, как в справочнике клиники{examples}.\n"
    "manufacturer — фирма-производитель, как на упаковке.\n"
    "description — что это за материал, одной короткой фразой («Композит текучий светоотверждаемый»).\n"
    "form — форма выпуска: сколько и чего в упаковке («2 шприца по 2 г», «50 карпул по 1,7 мл»).\n"
    "unit — в чём считать на складе, одно из: {units} (шприц, капсула, штука — «шт»; карпула — «карп»; флакон — «фл»; "
    "ампула — «амп»).\n"
    "category — одно из: {cats}; если не подходит ни одна — пустая строка.\n"
    "barcode — цифры под штрихкодом (EAN-13), только цифры.\n"
    "expires — «годен до» в виде ГГГГ-ММ или ГГГГ-ММ-ДД; lot — серия или партия (LOT).\n"
    "shelf_life — срок годности, если он написан сроком («3 года»); storage — условия хранения («при 2–25 °C»).\n"
    "Пиши только то, что напечатано на упаковке, ничего не выдумывай. Чего на упаковке нет или не видно — пустая строка."
)
SEE = "На фото — упаковка материала: прочитай, что на ней напечатано."
READ = "Тебе дают текст, который компьютер распознал на упаковке материала (возможны ошибки распознавания): по нему заполни поля."


def task(see: bool, cats=(), examples=()) -> str:
    ex = [str(x).strip() for x in examples if str(x or "").strip()][:4]
    pool = list(dict.fromkeys([x for x in cats if x] + CATS))[:16]
    return TASK.format(what=SEE if see else READ, units=", ".join(UNITS), cats="; ".join(pool),
                       examples=(", например: " + "; ".join(f"«{x}»" for x in ex)) if ex else "")


def _json(text: str) -> dict:
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    if not m:
        raise ValueError("ИИ не вернул данные в нужном виде")
    try:
        obj = json.loads(m.group(0))
    except ValueError as e:
        raise ValueError("ИИ вернул данные с ошибкой") from e
    if not isinstance(obj, dict):
        raise ValueError("ИИ вернул данные с ошибкой")
    return obj


def clean(obj: dict, cats=()) -> dict:
    """The answer of a model (or the rules) as the fields of a card: known keys, trimmed, a unit of the list, a category of
    the clinic, a barcode with a right check digit, a date «годен до» that is a date. Empty ones are left out."""
    out = {}
    for k, n in FIELDS.items():
        v = obj.get(k)
        if v is None or isinstance(v, (dict, list)):
            continue
        s = re.sub(r"\s+", " ", str(v)).strip().strip("«»\"' ")
        if not s or s.lower() in ("-", "—", "нет", "null", "none", "не указано", "не видно", "неизвестно"):
            continue
        if k == "unit":
            s = unit_of(s)
        elif k == "category":
            s = fit_cat(s, cats)
        elif k == "barcode":
            s = re.sub(r"\D", "", s)
            s = s if ean_ok(s) else ""
        elif k == "expires":
            s = _norm_date(s)
        elif k == "lot":
            s = re.sub(r"^(?:сери[яи]|партия|lot(?:\s*no\.?)?|batch)\s*[:№#.]?\s*", "", s, flags=re.I)
        elif k == "manufacturer" and s == s.upper() and re.search(r"[А-ЯЁ]", s) and len(s) > 4:
            s = s.title()  # «ДЕНТАКС» as the list writes it: «Дентакс» («GC», «VOCO» stay)
        elif k == "name":  # a shade by the VITA scale in Latin letters, as the program writes it («А2» read as Cyrillic)
            s = SHADE.sub(lambda m: m.group(1).upper().translate(LOOKALIKE), s)
        out[k] = s[:n]
    return {k: v for k, v in out.items() if v}


def _see_default(prompt, text: str, image_b64: str) -> str:
    """The program's AI («Голос и ИИ»): the photo to a model that sees pictures, else the text. ValueError when off."""
    import ai  # noqa: PLC0415
    return ai.look(prompt(True), prompt(False), text, image_b64, timeout=AI_TIMEOUT)


def recognize(jpeg: bytes, barcode: str = "", cats=(), examples=(), see=None, ocr_fn=None, first=None) -> dict:
    """{"fields": {...}, "engine": "ai" | "ocr" | "none", "seconds", "error", "ocr": n lines} — a draft for the person to check.
    `see(prompt, text, image_b64)` answers the AI's text (tests give a stand-in); `prompt(see_pictures)` makes the task.
    `first(draft)` — the reading of the text, in a second, while the AI still looks (the phone shows it at once)."""
    t0 = time.time()
    lines = (ocr_fn or ocr)(jpeg)
    rules = parse(lines, barcode, cats)
    out = {"fields": rules, "engine": "ocr" if rules else "none", "error": "", "ocr": len(lines)}
    if first and rules:
        try:
            first({**out, "seconds": round(time.time() - t0, 1)})
        except Exception:  # noqa: BLE001 — a draft that did not reach the phone: the full answer will
            log.info("recognition: the first draft was not sent", exc_info=True)
    text = ocr_text(lines)
    b64 = base64.b64encode(jpeg).decode("ascii") if jpeg else ""
    try:
        reply = (see or _see_default)(lambda pic: task(pic, cats, examples),
                                      ("Текст, распознанный на упаковке (может быть с ошибками):\n" + text) if text else "", b64)
        got = clean(_json(reply), cats)
        if got:
            # the model's reading wins; what it missed comes from the rules; the barcode the phone read wins over both
            merged = {**rules, **got}
            bc = re.sub(r"\D", "", str(barcode or ""))
            if ean_ok(bc):
                merged["barcode"] = bc
            elif rules.get("barcode") and not got.get("barcode"):
                merged["barcode"] = rules["barcode"]
            out.update(fields=merged, engine="ai")
    except ValueError as e:
        out["error"] = str(e)
    except Exception as e:  # noqa: BLE001 — a model or a service that fails never stops the rules
        log.exception("recognition by the AI failed")
        out["error"] = f"ИИ не ответил: {e.__class__.__name__}"
    out["seconds"] = round(time.time() - t0, 1)
    return out


def context(db) -> dict:
    """What the clinic's own list says: its categories in use (the most used first) and a few names as examples of its style."""
    try:
        cats = [r["category"] for r in db.q("SELECT category, COUNT(*) AS n FROM materials WHERE COALESCE(active,1)=1 "
                                            "AND COALESCE(category,'')<>'' GROUP BY category ORDER BY n DESC LIMIT 12")]
        ex = [r["name"] for r in db.q("SELECT name FROM materials WHERE COALESCE(active,1)=1 AND COALESCE(name,'')<>'' "
                                      "ORDER BY COALESCE(created_at,'') DESC LIMIT 4")]
    except Exception:  # noqa: BLE001 — an empty or a broken list: the program's own categories
        cats, ex = [], []
    return {"cats": cats, "examples": ex}
