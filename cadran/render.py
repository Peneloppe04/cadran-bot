"""Draw 1080x1350 slides: one full-screen photo each, comment over a dark fade at the bottom."""
import io
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat

from . import checks
from .sources import LONG_SIDE, get

W, H, M = 1080, 1350, 70
FONTS = Path(__file__).resolve().parent.parent / "fonts"
WHITE, SOFT, GOLD = "#FFFFFF", "#F1EEE7", "#E3BE76"
Image.MAX_IMAGE_PIXELS = 80_000_000


@lru_cache(maxsize=None)
def font(name, weight, size):
    return ImageFont.truetype(str(FONTS / f"{name}-latin-{weight}-normal.woff2"), int(size))


def load(url):
    im = Image.open(io.BytesIO(get(url).content))
    if max(im.size) < LONG_SIDE:  # measured on the file itself, not on what the site declares
        raise ValueError(f"photo trop petite : {im.width}x{im.height}, minimum {LONG_SIDE} pixels")
    im.draft("RGB", (W * 2, H * 2))
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        a = im.convert("RGBA")
        im = Image.new("RGB", a.size, "#F2F1EE")
        im.paste(a, mask=a.getchannel("A"))
    im = im.convert("RGB")
    im.thumbnail((2400, 2400), Image.LANCZOS)
    return im


def fingerprint(im):
    g = im.convert("L").resize((12, 12), Image.LANCZOS)
    px, mean = g.tobytes(), ImageStat.Stat(g).mean[0]
    return [p > mean for p in px]


def distinct(images, wanted):
    """Keep photos that really differ, in the brand's order."""
    kept = []
    for im in images:
        f = fingerprint(im)
        if all(sum(a != b for a, b in zip(f, g)) > 14 for _, g in kept):
            kept.append((im, f))
        if len(kept) == wanted:
            break
    return [im for im, _ in kept]


def plain_background(im):
    """Median border colour when the photo is a studio shot on a plain background, else None."""
    s = im.resize((120, max(1, round(120 * im.height / im.width))))
    w, h = s.size
    px = [s.getpixel((x, y)) for y in range(h) for x in (0, 1, w - 2, w - 1)]
    med = tuple(sorted(c[i] for c in px)[len(px) // 2] for i in range(3))
    near = sum(max(abs(c[i] - med[i]) for i in range(3)) < 14 for c in px)
    return med if near / len(px) > .93 else None


def fill(im):
    bg = plain_background(im)
    if bg is None:
        return ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(.5, .45))
    small = im.resize((200, round(200 * im.height / im.width)))
    mask = ImageChops.difference(small, Image.new("RGB", small.size, bg)).convert("L").point(lambda v: 255 if v > 22 else 0)
    widths = []
    for y in range(small.height):
        box = mask.crop((0, y, 200, y + 1)).getbbox()
        widths.append((box[2] - box[0]) if box else 0)
    top = max(widths)
    if top < 30:
        return ImageOps.fit(im, (W, H), Image.LANCZOS)
    rows = [y for y, w in enumerate(widths) if w > top * .8]  # the watch case is the widest part
    k = im.width / 200
    scale = min(860 / (top * k), 1.25 * W / im.width, 1.6)
    centre = (rows[0] + rows[-1]) / 2 * k * scale
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    y = round(570 - centre)
    if widths[1] > 8:
        y = min(y, 0)  # a strap cut by the top edge must reach the top of the slide
    out = Image.new("RGB", (W, H), bg)
    soft = Image.new("L", im.size, 255)
    if y + im.height < H:
        ImageDraw.Draw(soft).rectangle((0, im.height - 60, im.width, im.height), fill=0)
        soft = soft.filter(ImageFilter.GaussianBlur(30))
    out.paste(im, ((W - im.width) // 2, y), soft)
    return out


def _wrap(text, f, width):
    for p in ":;!?»":
        text = text.replace(" " + p, "\u00a0" + p)
    lines, cur = [], ""
    for word in text.split(" "):
        if cur and f.getlength(f"{cur} {word}") > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip(" ")
    return lines + [cur]


def wrap(text, f, width):
    """Balanced lines: no single word left alone at the end."""
    n, x = len(_wrap(text, f, width)), width
    while x > 300 and len(_wrap(text, f, x - 15)) == n:
        x -= 15
    lines = _wrap(text, f, x)
    return lines if max(map(f.getlength, lines)) <= width else _wrap(text, f, width)


def slide(image, s, first, media):
    im = fill(image)
    a, b = (64, 40) if first else (46, 35)
    for k in range(9):
        f1, f2 = font("archivo", 800, a * .96 ** k), font("archivo", 400, b * .96 ** k)
        l1, l2 = wrap(s["title"].upper(), f1, W - 2 * M), wrap(s["text"].upper(), f2, W - 2 * M)
        h1, h2 = int(f1.size * 1.14), int(f2.size * 1.3)
        h = len(l1) * h1 + 14 + len(l2) * h2
        if h <= 390 and max(map(f1.getlength, l1)) <= W - 2 * M:
            break
    else:
        raise ValueError(f"texte trop long : {s['title']}")
    top = 1268 - h
    fade = Image.new("L", (1, H))
    for y in range(H):
        head = int(165 * (1 - y / 270)) if y < 270 else 0
        fade.putpixel((0, y), max(head, min(240, max(0, int(240 * (y - top + 170) / 200)))))
    im.paste(Image.new("RGB", (W, H), "#060606"), (0, 0), fade.resize((W, H)))
    d = ImageDraw.Draw(im)
    def spaced(text, f, colour, x, y, gap):
        for ch in text:
            d.text((x, y), ch, font=f, fill=colour)
            x += f.getlength(ch) + gap
        return x
    spaced(media, font("bodoni-moda", 700, 54), WHITE, M, 52, 8)
    label = font("archivo", 600, 25)
    d.rectangle((M, 126, M + 28 + sum(label.getlength(c) + 3 for c in s["tag"]), 168), fill=GOLD)  # readable on any photo
    spaced(s["tag"], label, "#14120C", M + 15, 133, 3)
    y = top
    for lines, f, colour, step in ((l1, f1, WHITE, h1), (l2, f2, SOFT, h2)):
        for line in lines:
            d.text((W / 2, y), line, font=f, fill=colour, anchor="ma")
            y += step
        y += 14
    d.text((W / 2, 1302), s["credit"], font=font("archivo", 400, 20), fill="#B9B4A8", anchor="ma")
    return im


def render(post, folder, media):
    """Draw every slide of a post. Slides use their own "photo", or share the post's "photos"."""
    folder.mkdir(parents=True, exist_ok=True)
    slides = post["slides"]
    if all("photo" in s for s in slides):
        images = [load(s["photo"]) for s in slides]
    else:
        loaded = []
        for u in post["photos"][:10]:
            try:
                im = load(u)
            except ValueError as e:
                print(f"Photo refused: {e}")
                continue
            if checks.sharpness(im) < checks.BLURRY:
                continue
            loaded.append(im)
            if len(distinct(loaded, len(slides))) == len(slides):
                break
        images = distinct(loaded, len(slides))
        if len(images) < min(3, len(slides)):
            raise ValueError("pas assez de photos nettes et différentes")
        images += [images[0]] * (len(slides) - len(images))
    names = []
    for i, (image, s) in enumerate(zip(images, slides), 1):
        slide(image, s, i == 1, media).save(folder / f"slide-{i}.jpg", "JPEG", quality=93, subsampling=0)
        names.append(f"slide-{i}.jpg")
    return names
