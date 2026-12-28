"""Everything that must be true before a post is proposed. A doubt means no post."""
import re

from PIL import ImageChops, ImageFilter, ImageStat

from . import specs

END_OF_PRODUCT = re.compile(r"you may also like|related products|recommended|recently viewed|more from|customers also|vous aimerez|produits similaires|complete the look|other colou?rs", re.I)
DIAL = ("meteorite", "aventurine", "email", "damas", "guilloche")  # features that can change from one version to another
STRAP_OPTION = re.compile(r"strap|bracelet|band|size|taille|title|buckle|warranty|engrav|gravure|🔒", re.I)


def compare(watch, page):
    """Second source: the rest of the product page. Same value = confirmed. Different value = the fact is removed."""
    body = specs.clean(watch["description"])
    text = specs.clean(page).replace(body, " ") if body else specs.clean(page)
    text = END_OF_PRODUCT.split(text)[0]
    second = specs.extract("", text)
    confirmed, removed = [], []
    for k in [k for k in watch["specs"] if k != "traits"]:
        if k not in second or k in ("saphir", "cuir"):
            continue
        a, b = watch["specs"][k], second[k]
        if str(a).lower().replace(" ", "") == str(b).lower().replace(" ", ""):
            confirmed.append(k)
        else:
            removed.append(f"{k} ({a} / {b})")
            del watch["specs"][k]
    return confirmed, removed


def version(p, s):
    """(variant, photos allowed, features allowed). One colour is chosen, and only its photos and features are used."""
    colours = [i for i, o in enumerate(p.get("options", []), 1) if not STRAP_OPTION.search(o.get("name", "")) and len(o.get("values", [])) > 1]
    variants = [v for v in p.get("variants", []) if v.get("available")] or p.get("variants", [])
    if not colours or not variants:
        return (variants[0] if variants else None), p.get("images", []), s["traits"], None

    def label(v):
        return " ".join(str(v.get(f"option{i}") or "") for i in colours)

    def special(v):
        return [t for t in s["traits"] if t in DIAL and re.search(specs.FEATURES[t], label(v), re.I)]
    best = max(variants, key=lambda v: len(special(v)))
    traits = [t for t in s["traits"] if t not in DIAL or t in special(best) or re.search(specs.FEATURES[t], p["title"], re.I)]
    mine = set(re.findall(r"[a-zà-ÿ]{4,}", label(best).lower()))
    others = set(re.findall(r"[a-zà-ÿ]{4,}", " ".join(label(v) for v in p["variants"]).lower())) - mine
    linked, neutral = [], []
    for i in p.get("images", []):
        ids = i.get("variant_ids") or []
        name = f"{i.get('src', '').rsplit('/', 1)[-1]} {i.get('alt') or ''}".lower()
        if best["id"] in ids:
            linked.append(i)
        elif not ids and not any(w in name for w in others):
            neutral.append(i)
    return best, linked + neutral, traits, label(best).strip()


def price(variant, on_page, catalogue):
    """The chosen version's price, only if the page and the catalogue speak the same currency (they share an amount)."""
    if not variant or not on_page:
        return None
    try:
        amounts, mine = {float(v["price"]) for v in catalogue}, float(variant["price"])
    except (KeyError, TypeError, ValueError):
        return None
    return (mine, on_page[1]) if mine > 0 and on_page[0] in amounts else None


def sharpness(im):
    """Fine detail in the sharpest area of the photo. Out-of-focus or enlarged photos score low."""
    g = im.convert("L")
    g = g.resize((1080, round(1080 * g.height / g.width)))
    fine = ImageChops.difference(g, g.filter(ImageFilter.GaussianBlur(1.5)))
    t = 135
    return max(ImageStat.Stat(fine.crop((x, y, x + t, y + t))).mean[0] for y in range(0, g.height - t + 1, t) for x in range(0, 1080 - t + 1, t))


BLURRY = 3.7  # measured on 22 brand photos: sharp 4.0 and above, blurred 3.3 and below
