"""3.20: the version information of the exe files (PyInstaller --version-file): the name of the build in «Описание файла» and
«Название продукта», so Windows shows it — the Task Manager, the file's properties, «Открыть с помощью» — and not the name
of the exe file, which stays the same for the updates.

python tools/make_version_file.py <out.txt> [--brand-file app/brand.json]
The name comes from brand.json (the clinic's build) or is the neutral «Dental Desk»; the version from app/config.py.
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def version() -> str:
    m = re.search(r'VERSION\s*=\s*"([^"]+)"', (ROOT / "app" / "config.py").read_text(encoding="utf-8"))
    if not m:
        raise SystemExit("VERSION not found in app/config.py")
    return m.group(1)


def text(name: str, exe: str, ver: str) -> str:
    nums = (list(map(int, re.findall(r"\d+", ver))) + [0, 0, 0, 0])[:4]
    q = lambda s: repr(str(s))  # noqa: E731 — a Python string literal: the file is read by PyInstaller as Python
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={tuple(nums)}, prodvers={tuple(nums)}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041904B0', [
      StringStruct('FileDescription', {q(name)}),
      StringStruct('ProductName', {q(name)}),
      StringStruct('FileVersion', {q(ver)}),
      StringStruct('ProductVersion', {q(ver)}),
      StringStruct('InternalName', {q(exe)}),
      StringStruct('OriginalFilename', {q(exe + '.exe')})])]),
    VarFileInfo([VarStruct('Translation', [0x0419, 1200])])
  ]
)
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--brand-file", default=str(ROOT / "app" / "brand.json"))
    a = ap.parse_args()
    b = {"name": "Dental Desk", "exe": "DentalDesk"}
    p = Path(a.brand_file)
    if p.exists():
        b.update(json.loads(p.read_text(encoding="utf-8")))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text(b["name"], b["exe"], version()), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
