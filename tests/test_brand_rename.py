"""3.20: a build renamed in brand.json («name»; «was» — the names it had) keeps its data folder, its exe and its update feed:
the installer closes the open older version by the title of its earlier name, the shortcuts and the firewall rule made under
an earlier name are taken over (no second shortcut, no second request for administrator rights), the program renames the
shortcuts once after an update «только изменения»; the mark of the menu can be drawn like a logo of plain letters
(brand.json → «mark»: «sans»), the icon is made from the logo picture (brand.json → «logo»), the exe files carry the name
in their version information. Neutral names only: the clinic's own name is never in the repository."""
import json
import os
import re
import subprocess
import sys
import tempfile
import types
from pathlib import Path

os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import config  # noqa: E402
import installer  # noqa: E402
import swap  # noqa: E402

FAIL, OK = [], [0]


def check(name, cond, info=""):
    if cond:
        OK[0] += 1
    else:
        FAIL.append(f"{name} {info}")


TMP = Path(tempfile.mkdtemp())
NEW, OLD, OLDER = "Clinic Nova", "Clinic Vetus", "Clinic Prima"  # Latin: WScript.Shell saves no shortcut with letters outside the ANSI code page

# ------------------------------------------------------------------ config: the earlier names
src = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
CODE = src[src.index("TITLE_SUFFIX ="):src.index("UPDATE_KEY =")]


def names_of(brand):
    g = {"BRAND": brand}
    exec(CODE, g)  # noqa: S102 — the lines of config.py that make the names, on a brand of the test
    return g


ns = names_of({"name": NEW, "folder": "X", "was": [OLD, NEW, OLD, "", 5, OLDER]})
check("earlier names: without the name itself, repeats, blanks and non-texts", ns["EARLIER_NAMES"] == [OLD, OLDER], ns["EARLIER_NAMES"])
check("window titles: the name first, then the earlier ones", ns["WINDOW_TITLES"] == [f"{n} — программа клиники" for n in (NEW, OLD, OLDER)], ns["WINDOW_TITLES"])
ns1 = names_of({"name": NEW, "was": OLD})
check("«was» may be one name", ns1["EARLIER_NAMES"] == [OLD], ns1["EARLIER_NAMES"])
ns2 = names_of({"name": NEW})
check("a build never renamed: one title", ns2["WINDOW_TITLES"] == [f"{NEW} — программа клиники"] and ns2["EARLIER_NAMES"] == [])
check("the data folder, the exe and the feed are not the name", 'APP_NAME = BRAND["folder"]' in src and "def data_dir" in src
      and 'BRAND["name"]' not in src[src.index("def data_dir"):src.index("def resource_dir")])
check("the installer's paths are the folder and the exe, not the name",
      "config.APP_NAME" in installer.install_dir.__code__.co_names or "APP_NAME" in installer.install_dir.__code__.co_names)
inst_src = (ROOT / "app" / "installer.py").read_text(encoding="utf-8")
check("target exe from brand «exe»", 'config.BRAND["exe"] + ".exe"' in inst_src[inst_src.index("def target_exe"):inst_src.index("def _ps")])

saved = {k: getattr(config, k) for k in ("BRAND", "APP_TITLE", "EARLIER_NAMES", "WINDOW_TITLES")}
config.BRAND = {**config.BRAND, "name": NEW, "was": [OLD, OLDER]}
config.APP_TITLE = f"{NEW} — программа клиники"
config.EARLIER_NAMES = [OLD, OLDER]
config.WINDOW_TITLES = [config.APP_TITLE, f"{OLD} — программа клиники", f"{OLDER} — программа клиники"]

# ------------------------------------------------------------------ the installer closes the older version by its old title
asked, state = [], {"locked": 3}
real = {k: getattr(swap, k) for k in ("locked", "ask_close")}
swap.ask_close = lambda title: asked.append(title)


def fake_locked(path):
    state["locked"] -= 1
    return state["locked"] > 0


swap.locked = fake_locked
check("close_running: the open program is gone", installer.close_running("C:\\x\\App.exe", seconds=5) is True)
check("close_running: every title asked — the new one and the earlier ones", asked[:3] == config.WINDOW_TITLES, asked)
asked.clear()
state["locked"] = 0
check("nothing open: nothing asked", installer.close_running("C:\\x\\App.exe", seconds=1) is True and not asked, asked)
swap.locked = lambda path: True
asked.clear()
check("still open after the wait: False (М17 — the installer asks to wait more)", installer.close_running("C:\\x\\App.exe", seconds=0.6) is False)
check("…and the earlier titles were asked too", set(config.WINDOW_TITLES) <= set(asked), asked)
for k, v in real.items():
    setattr(swap, k, v)
check("the update «только изменения» closes the running version by its own title (the job is written by it)",
      '"title": config.APP_TITLE' in (ROOT / "app" / "updates.py").read_text(encoding="utf-8"))

# ------------------------------------------------------------------ firewall: the rule of an earlier name counts
names = installer.firewall_rule_names()
check("rule names: the new one first, then the earlier ones", names == [f"{n} — сеть клиники" for n in (NEW, OLD, OLDER)], names)
cmds = installer.firewall_commands("C:\\x\\App.exe")
check("a new rule removes the rules of the earlier names", all(f'delete rule name="{n}"' in " ".join(cmds) for n in names), cmds)
check("and adds the new one only", sum("add rule" in c for c in cmds) == 2 and all(f'name="{NEW} — сеть клиники"' in c for c in cmds if "add rule" in c))
check("deletes go first (cmd runs them with «&»)", [("delete" in c) for c in cmds] == [True] * len(names) + [False, False])
shown = []


def fake_run(args, **kw):
    name = next(a for a in args if a.startswith("name="))[5:]
    shown.append(name)
    ok = name == f"{OLD} — сеть клиники"
    out = (f"Имя правила: {name}\r\nПрограмма: c:\\x\\app.exe\r\nЛокальный порт: 8765,8767\r\nЛокальный порт: 8766\r\n" if ok else "Нет правил").encode("cp866", "replace")
    return types.SimpleNamespace(returncode=0 if ok else 1, stdout=out)


real_run = installer.subprocess.run
installer.subprocess.run = fake_run
check("a rule made under an earlier name: no new request for administrator rights", installer.firewall_ok("C:\\x\\App.exe") is True, shown)
check("…looked for under the new name first", shown[:2] == [f"{NEW} — сеть клиники", f"{OLD} — сеть клиники"], shown)
shown.clear()
check("another program's rule does not count", installer.firewall_ok("C:\\y\\Other.exe") is False)
installer.subprocess.run = real_run

# ------------------------------------------------------------------ shortcuts: the earlier names are taken over
if os.name == "nt":
    desk = TMP / "desk"
    desk.mkdir()
    exe = TMP / "prog" / "App.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    other = TMP / "other.exe"
    other.write_bytes(b"MZ")

    def lnk(name, target):
        ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{desk / (name + '.lnk')}'); "
              f"$s.TargetPath='{target}'; $s.Save()")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], check=True, capture_output=True, timeout=60)

    def target_of(name):
        ps = f"(New-Object -ComObject WScript.Shell).CreateShortcut('{desk / (name + '.lnk')}').TargetPath"
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=60)
        return r.stdout.decode("cp866", "replace").strip()

    os.environ["APP_DESKTOP"] = str(desk)
    have = lambda: sorted(p.name for p in desk.iterdir())  # noqa: E731
    installer.make_shortcuts(str(exe), only_renamed=True)
    check("after an update: no shortcut was there — none appears", have() == [], have())
    lnk(OLD, exe)
    lnk(OLDER, other)  # an earlier name, but another program: not ours to touch
    installer.make_shortcuts(str(exe), only_renamed=True)
    check("after an update: the shortcut of the earlier name gets the new one", have() == sorted([f"{NEW}.lnk", f"{OLDER}.lnk"]), have())
    check("the new shortcut starts the program", target_of(NEW).lower() == str(exe).lower(), target_of(NEW))
    check("the shortcut of another program stays", target_of(OLDER).lower() == str(other).lower())
    lnk(OLD, exe)
    installer.make_shortcuts(str(exe))
    check("the installer: one shortcut of the new name, the earlier one of this program goes", have() == sorted([f"{NEW}.lnk", f"{OLDER}.lnk"]), have())
    (desk / f"{NEW}.lnk").unlink()
    installer.make_shortcuts(str(exe))
    check("the installer makes the shortcut even where none was", (desk / f"{NEW}.lnk").exists())
    del os.environ["APP_DESKTOP"]
else:
    print("not Windows: the shortcut checks skipped")

# ------------------------------------------------------------------ the program renames the shortcuts once
main_src = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
once = main_src[main_src.index("def _rename_shortcuts_once"):main_src.index("def _focus_running")]
check("once per name: the name is kept in the settings", 'config.load_settings().get("shortcuts_name") == name' in once
      and 'config.save_settings({"shortcuts_name": name})' in once)
check("only in the installed program of a renamed build, in the background", all(x in once for x in (
    "not config.EARLIER_NAMES", 'getattr(sys, "frozen", False)', "installer.is_onedir()", "only_renamed=True", "threading.Thread(")))
m = main_src[main_src.index("    if not single_instance():"):]
check("after the single-instance check, before the window", m.index("_rename_shortcuts_once()") < m.index("webview.create_window("))
check("a second start finds the open window by any of its titles", "for t in config.WINDOW_TITLES" in main_src[main_src.index("def _focus_running"):])

# ------------------------------------------------------------------ the mark of the menu like the logo
ui = ROOT / "app" / "ui"
app_js, setup, offline = ((ui / n).read_text(encoding="utf-8") for n in ("app.js", "setup.html", "offline.html"))
typ = (ui / "styles-type.css").read_text(encoding="utf-8")
check("the page takes the style of the mark from brand.json", 'document.documentElement.dataset.brandmark = b.mark || ""' in app_js
      and app_js.count("dataset.brandmark") >= 2)
check("the first start and the saved copy too", 'dataset.brandmark = i.brand.mark || ""' in setup and 'dataset.brandmark = info.brand.mark || ""' in offline)
check("sans mark: plain letters, the line as wide as they are, the word in wide spacing", all(x in typ for x in (
    ':root[data-brandmark="sans"] .brandmark{width:max-content', "font-family:var(--font);font-weight:500",
    ':root[data-brandmark="sans"] .brandmark i{width:auto', "text-transform:uppercase")))
check("sans mark: light letters in the dark theme", ':root[data-theme="dark"][data-brandmark="sans"] .brandmark b{color:var(--ink)}' in typ)
check("sans mark: the menu folded to icons keeps it small", typ.count(':root[data-brandmark="sans"] .app.rail-mini .rail .brandmark b{font-size:17px}') == 1
      and '@media (max-width:1180px){\n  :root[data-brandmark="sans"] .rail .brandmark b' in typ)
check("the neutral build keeps its serif mark", ".brandmark b,.brand b{font-family:var(--font-brand)}" in typ)

# ------------------------------------------------------------------ the icon from the logo picture
from PIL import Image, ImageDraw  # noqa: E402

pic = Image.new("RGB", (600, 600), "white")
d = ImageDraw.Draw(pic)
d.rectangle((100, 150, 500, 330), fill=(60, 60, 60))     # the letters
d.rectangle((100, 360, 500, 372), fill=(230, 0, 0))     # the line
d.rectangle((100, 410, 500, 440), fill=(60, 60, 60))     # the word under it
(TMP / "logo.png").parent.mkdir(exist_ok=True)
pic.save(TMP / "logo.png")
bf = TMP / "brand.json"
bf.write_text(json.dumps({"name": NEW, "short": "КН", "logo": str(TMP / "logo.png")}, ensure_ascii=False), encoding="utf-8")
r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py"), "--brand", "--brand-file", str(bf), "--out", str(TMP / "i.ico")],
                   capture_output=True, text=True, timeout=120)
check("make_icon --brand with a logo", r.returncode == 0 and (TMP / "i.ico").exists(), r.stderr[-300:])
if (TMP / "i.ico").exists():
    ico = Image.open(TMP / "i.ico")
    check("all the sizes of the icon", ico.info.get("sizes") == {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)}, ico.info.get("sizes"))

    def frame(s):
        f = Image.open(TMP / "i.ico")
        f.size = (s, s)
        f = f.convert("RGBA")
        bg = Image.new("RGBA", f.size, "white")  # the round corners are see-through: on white, as on a desktop
        return Image.alpha_composite(bg, f).convert("RGB")

    def dark_rows(img):
        g = img.convert("L")
        return [y for y in range(img.height) if any(g.getpixel((x, y)) < 140 for x in range(img.width))]

    big = frame(256)
    rows = dark_rows(big)
    check("the big icon: the logo with its word under the line", rows and max(rows) - min(rows) > 256 * 0.45, (min(rows), max(rows)) if rows else rows)
    small = frame(32)
    red = [(x, y) for y in range(32) for x in range(32) if (lambda p: p[0] > 150 and p[1] < 90 and p[2] < 90)(small.getpixel((x, y)))]
    below = [y for y in dark_rows(small) if red and y > max(y2 for _, y2 in red) + 1]
    check("the small icon: the letters and the red line, no word under it", red and not below, (len(red), below))
r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py"), "--out", str(TMP / "n.ico")], capture_output=True, text=True, timeout=120)
check("the neutral icon is made as before", r.returncode == 0 and (TMP / "n.ico").exists(), r.stderr[-300:])

# ------------------------------------------------------------------ the name in the exe's version information
vf = TMP / "ver.txt"
r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_version_file.py"), str(vf), "--brand-file", str(bf)], capture_output=True, text=True, timeout=60)
check("version file made", r.returncode == 0 and vf.exists(), r.stderr[-300:])
try:
    from PyInstaller.utils.win32 import versioninfo
    v = str(versioninfo.load_version_info_from_text_file(str(vf)))
    nums = tuple(int(x) for x in re.findall(r"\d+", config.VERSION)[:3])
    check("PyInstaller reads it: the name as the description and the product", f"StringStruct('FileDescription', '{NEW}')" in v
          and f"StringStruct('ProductName', '{NEW}')" in v, v[:300])
    check("the version of the program", f"filevers=({nums[0]}, {nums[1]}, {nums[2]}, 0)" in v and f"'{config.VERSION}'" in v)
    check("the exe's own name stays the brand's «exe»", "StringStruct('OriginalFilename', 'DentalDesk.exe')" in v)
except ImportError:
    print("PyInstaller not installed: the version file is not parsed")
build = (ROOT / "build.ps1").read_text(encoding="utf-8")
check("build.ps1: the version information in the program and in the installer", build.count("--version-file $verFile") == 2
      and "tools\\make_version_file.py $verFile" in build)
check("build.ps1: the helper of the updates stays without it (its bytes never change)",
      "--version-file" not in build[build.index("--name dd-update-helper"):build.index('"$PSScriptRoot\\app\\update_helper.py"')])

for k, v in saved.items():
    setattr(config, k, v)
print(f"OK: {OK[0]}  FAIL: {len(FAIL)}")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
