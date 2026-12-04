"""3.19.1: «Руководство» inside the program — the user guide to read in a section of its own, and the PDF to save and
open in any PDF program.

The guide is one Markdown file, docs/Руководство Dental Desk.md, with its screenshots in docs/guide/img. The exe carries
the same files in guide/ (build.ps1) and guide/guide.pdf, built from that text by tools/build_guide.py — in the clinic's
build with the clinic's name. The page in the program is made here, from the Markdown, with the name of this build in
place of «Dental Desk»; the PDF is made from the same HTML (body_html), so both always say the same.
"""
from __future__ import annotations

import html
import os
import re
import shutil
from pathlib import Path

import config

NEUTRAL = "Dental Desk"
MD_NAME = f"Руководство {NEUTRAL}.md"
REPO_DOCS = Path(__file__).resolve().parent.parent / "docs"
PDF_NAMES = ("guide.pdf", f"Руководство {NEUTRAL}.pdf")  # in the exe; in the repository
IMG_RE = re.compile(r"^[\w.-]+\.(?:jpg|jpeg|png|webp)$", re.I)
IMG_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


def guide_dir() -> Path | None:
    """guide/ next to ui/ in the exe; the repository's docs/ while developing (the same layout in both)."""
    for d in (config.resource_dir() / "guide", REPO_DOCS):
        if (d / MD_NAME).is_file():
            return d
    return None


def version(md_text: str) -> str:
    """The version the guide describes: «Версия программы 3.19» under its title."""
    m = re.search(r"Версия программы ([\d.]+)", md_text)
    return m.group(1) if m else ""


def figure_size(path: Path) -> tuple:
    """(width on the page in % of the text column, pixels wide, pixels high) of a screenshot. Full screens are saved
    1400 px wide, a window cut out of a 2160 px screenshot keeps its pixels — so its width follows its size, and a small
    dialog stays small; a tall one is held to ≤ 118 mm on the 180 mm of an A4 column."""
    try:
        from PIL import Image  # noqa: PLC0415
        with Image.open(path) as im:
            w, h = im.size
    except Exception:  # noqa: BLE001
        return 100, 0, 0
    return round(min(100, w / 2160 * 160, 118 / 180 * 100 * w / max(h, 1))), w, h


def body_html(md_text: str, root: Path) -> str:
    """The Markdown as HTML: screenshots become figures with their captions (the alt text), the first table (who sees
    which section) gets the check-mark style. `root` is the folder the image paths (guide/img/...) start from."""
    import markdown  # noqa: PLC0415
    # the extensions as objects, not by name: PyInstaller sees these imports and puts them into the exe
    from markdown.extensions.attr_list import AttrListExtension  # noqa: PLC0415
    from markdown.extensions.sane_lists import SaneListExtension  # noqa: PLC0415
    from markdown.extensions.tables import TableExtension  # noqa: PLC0415
    body = markdown.markdown(md_text, extensions=[TableExtension(), AttrListExtension(), SaneListExtension()])

    def figure(m):
        alt, src = m.group(1), m.group(2)
        pct, w, h = figure_size(root / src)
        # its pixels as width and height: the page keeps the place of a picture not loaded yet, so a link to a chapter
        # lands on it and does not slide away as the pictures above it load
        size = f' width="{w}" height="{h}"' if w and h else ""
        return (f'<figure><img src="{src}" alt="{alt}"{size} style="width:{pct}%;height:auto">'
                f'<figcaption>{alt}</figcaption></figure>')
    body = re.sub(r'<p><img alt="([^"]*)" src="([^"]+)" ?/?></p>', figure, body)
    return body.replace("<table>", '<table class="roles">', 1)


_cache: dict = {}


def page() -> dict:
    """The guide for the section «Руководство»: its chapters (the menu on the left) and the text. The title, the version
    line and the table of contents of the Markdown are left out — the program shows its own; every id gets «g-» so the
    guide's anchors never meet the ids of the program's page."""
    d = guide_dir()
    if d is None:
        return {"ok": False, "message": "В этой сборке программы нет руководства"}
    src = d / MD_NAME
    title = str(config.BRAND.get("name") or NEUTRAL)
    key = (str(src), src.stat().st_mtime_ns, title)
    if _cache.get("key") == key:
        return _cache["page"]
    text = src.read_text(encoding="utf-8")
    if title != NEUTRAL:
        text = text.replace(NEUTRAL, title)
    body = body_html(text, d)
    head, _, rest = body.partition('<h2 id="toc">')
    chapters = rest.partition("</ol>")[2] if rest else head
    lead = re.sub(r"<h1[^>]*>.*?</h1>", "", head, flags=re.S) if rest else ""
    lead = re.sub(r"<p><strong>Версия программы[^<]*</strong></p>", "", lead)
    out = lead + chapters
    out = re.sub(r'(<[a-z0-9]+[^>]*?\s)id="', r'\1id="g-', out)
    out = out.replace('href="#', 'href="#g-')
    out = out.replace('src="guide/img/', 'src="/guide/img/')
    toc = [{"id": i, "title": html.unescape(re.sub(r"<[^>]+>", "", t)).strip()}
           for i, t in re.findall(r'<h2 id="(g-[^"]+)">(.*?)</h2>', out, flags=re.S)]
    ver = version(text)
    res = {"ok": True, "title": title, "version": ver, "html": out, "toc": toc,
           "pdf": pdf_file() is not None, "pdf_name": pdf_name(ver)}
    _cache.update(key=key, page=res)
    return res


_sec_cache: dict = {}


def _plain(s: str) -> str:
    """A line of the Markdown as plain text: no pictures, links as their words, no «**», no anchors."""
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\s*\{#[\w-]+\}", "", s)
    return " ".join(s.replace("**", "").replace("`", "").split())


def sections() -> list:
    """The guide cut into pieces for the assistant's «как…» — a chapter's lead (the text before its first «###»)
    and every «###» under it: {'chapter': its anchor, 'chapter_title', 'title' ('' for the lead), 'lines'} with the
    paragraphs and points as plain text (no tables, no pictures). The clinic's name as in page()."""
    d = guide_dir()
    if d is None:
        return []
    src = d / MD_NAME
    name = str(config.BRAND.get("name") or NEUTRAL)
    key = (str(src), src.stat().st_mtime_ns, name)
    if _sec_cache.get("key") == key:
        return _sec_cache["list"]
    text = src.read_text(encoding="utf-8")
    if name != NEUTRAL:
        text = text.replace(NEUTRAL, name)
    out, chap, cur = [], None, None
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*\{#([\w-]+)\}\s*$", line)
        if m or line.startswith("## "):
            chap = {"id": m.group(2), "title": _plain(m.group(1))} if m and m.group(2) not in ("toc", "top") else None
            cur = {"chapter": chap["id"], "chapter_title": chap["title"], "title": "", "lines": []} if chap else None
            if cur:
                out.append(cur)
            continue
        m = re.match(r"^###\s+(.+?)\s*$", line)
        if m:
            cur = {"chapter": chap["id"], "chapter_title": chap["title"], "title": _plain(m.group(1)), "lines": []} if chap else None
            if cur:
                out.append(cur)
            continue
        s = line.strip()
        if cur is None or not s or s.startswith(("|", "![", "#", "<")):
            continue
        p = _plain(re.sub(r"^(?:[-*]|\d+\.)\s+", "", s))
        if p:
            cur["lines"].append(p)
    _sec_cache.update(key=key, list=out)
    return out


def image(name: str) -> Path | None:
    """A screenshot of the guide by its file name (nothing else of the folder is given out)."""
    d = guide_dir()
    if d is None or not IMG_RE.match(name or ""):
        return None
    f = d / "guide" / "img" / name
    return f if f.is_file() else None


def pdf_file() -> Path | None:
    d = guide_dir()
    for n in PDF_NAMES if d else ():
        if (d / n).is_file():
            return d / n
    return None


def pdf_name(ver: str | None = None) -> str:
    if ver is None:
        d = guide_dir()
        ver = version((d / MD_NAME).read_text(encoding="utf-8")) if d else ""
    return f"Руководство {config.BRAND.get('name') or NEUTRAL}{' ' + ver if ver else ''}.pdf"


def downloads_dir() -> Path:
    """The «Загрузки» folder of this Windows user (it may be moved to another disk); DD_DOWNLOADS in the tests."""
    if os.environ.get("DD_DOWNLOADS"):
        return Path(os.environ["DD_DOWNLOADS"])
    try:
        import ctypes  # noqa: PLC0415
        import uuid  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415

        class GUID(ctypes.Structure):
            _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]
        u = uuid.UUID("374DE290-123F-4565-9164-39C4925E467B")  # FOLDERID_Downloads
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) == 0:
            try:
                if p.value:
                    return Path(p.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(p)
    except Exception:  # noqa: BLE001
        pass
    return Path.home() / "Downloads"


def save_pdf(folder: Path | str | None = None, name: str | None = None) -> Path:
    """Copy the PDF of the guide into `folder` (the «Загрузки» folder by default). The same file already there is kept;
    a file of that name held open by a PDF program gets a new name next to it."""
    src = pdf_file()
    if src is None:
        raise ValueError("В этой сборке программы нет PDF руководства")
    folder = Path(folder) if folder else downloads_dir()
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / (name or pdf_name())
    stem, n = dst.stem, 1
    while True:
        if dst.is_file() and dst.stat().st_size == src.stat().st_size and dst.read_bytes() == src.read_bytes():
            return dst
        try:
            shutil.copyfile(src, dst)
            return dst
        except PermissionError:
            n += 1
            if n > 20:
                raise
            dst = folder / f"{stem} ({n}).pdf"
