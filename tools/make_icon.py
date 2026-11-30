"""Generate the app icon: white tile, serif mark, burgundy line.

python tools/make_icon.py           -> app/assets/app.ico   (neutral "DD", committed)
python tools/make_icon.py --brand   -> app/assets/brand.ico (mark from app/brand.json, git-ignored)
         [--brand-file <brand.json>] [--out <file.ico>]   (another brand file and another place for the icon: the tests)

3.20: brand.json → "logo" (a picture of the build's logo, a path from the repository's root, kept out of git) makes the icon
from that logo instead: the logo on the white tile; the small sizes (16–48 px) leave out its last line of small letters
(a word under a line), which no one could read there.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
def arg(name, default):
    return Path(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv[:-1] else default


brand = "--brand" in sys.argv
BRAND_FILE = arg("--brand-file", ROOT / "app" / "brand.json")
info = json.loads(BRAND_FILE.read_text(encoding="utf-8")) if brand else {}
text = info.get("short", "DD") if brand else "DD"

S = 1024


def tile() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, S - 1, S - 1), radius=200, fill=(255, 255, 255, 255), outline=(229, 227, 223, 255), width=14)
    return img


def bands(ink: Image.Image) -> list[tuple[int, int]]:
    """The horizontal bands of a black-and-white picture that have something drawn (top, bottom)."""
    w, h = ink.size
    rows = [y for y in range(h) if ink.crop((0, y, w, y + 1)).getbbox()]
    out = []
    for y in rows:
        if out and y == out[-1][1] + 1:
            out[-1] = (out[-1][0], y)
        else:
            out.append((y, y))
    return out


def on_tile(pic: Image.Image, pad: float) -> Image.Image:
    img = tile()
    room = int(S * (1 - 2 * pad))
    k = min(room / pic.width, room / pic.height)
    pic = pic.resize((max(1, round(pic.width * k)), max(1, round(pic.height * k))), Image.LANCZOS)
    img.paste(pic, ((S - pic.width) // 2, (S - pic.height) // 2))
    return img


logo = ROOT / info["logo"] if brand and info.get("logo") else None
if logo is not None and logo.exists():
    src = Image.open(logo).convert("RGB")
    ink = ImageOps.invert(src.convert("L")).point(lambda v: 255 if v > 40 else 0)
    box = ink.getbbox()
    if not box:
        sys.exit(f"{logo}: пустой логотип")
    rows = bands(ink.crop((0, box[1], src.width, box[3])))
    full = src.crop(box)
    # small sizes: the letters and the line only — without the last band of small letters (3+ bands: letters, line, word)
    small = src.crop((box[0], box[1], box[2], box[1] + rows[-2][1] + 1)) if len(rows) >= 3 else full
    big_img, small_img = on_tile(full, 0.12), on_tile(small, 0.10)
    img = big_img
    pics = [(small_img if w <= 48 else big_img).resize((w, h), Image.LANCZOS) for w, h in SIZES]
    out = arg("--out", ROOT / "app" / "assets" / "brand.ico")
    pics[-1].save(out, sizes=SIZES, append_images=pics[:-1])
    print(out)
    sys.exit(0)

img = tile()
d = ImageDraw.Draw(img)
font = None
for f in ("C:/Windows/Fonts/georgia.ttf", "C:/Windows/Fonts/times.ttf"):
    try:
        font = ImageFont.truetype(f, 400 if len(text) > 2 else 470)
        break
    except OSError:
        continue
box = d.textbbox((0, 0), text, font=font)
w, h = box[2] - box[0], box[3] - box[1]
d.text(((S - w) / 2 - box[0], S * 0.40 - h / 2 - box[1]), text, font=font, fill=(30, 30, 30, 255))
d.rectangle((S * 0.17, S * 0.66, S * 0.83, S * 0.66 + 22), fill=(109, 1, 0, 255))
out = arg("--out", ROOT / "app" / "assets" / ("brand.ico" if brand else "app.ico"))
img.save(out, sizes=SIZES)
if not brand and "--out" not in sys.argv:
    img.resize((256, 256), Image.LANCZOS).save(out.with_suffix(".png"))
print(out)
