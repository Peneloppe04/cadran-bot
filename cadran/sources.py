"""Find new watches in the public catalogues of the brands listed in config.json, and their official price."""
import html
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree

import requests
from PIL import Image

from . import checks, specs

UA = {"User-Agent": "Mozilla/5.0 (compatible; CadranBot/1.0; watch news)", "Accept-Language": "en"}
NOT_A_WATCH = re.compile(r"strap|band\b|bracelet|buckle|boucle|wallet|roll\b|\bcap\b|gift|cadeau|tool|pouch|\bcase only|box\b|shirt|chemise|clock|winder|"
                         r"warranty|service|book|poster|\btee\b|hoodie|sticker|jewel|sandbox|\btest\b|deposit|pre-?owned|refurb|100% off", re.I)
PRIVATE = re.compile(r"private|priv[ée]\b|hidden|exclusive access|b-?stock|end-of-line", re.I)


def get(url, **kw):
    for attempt in (1, 2):
        try:
            r = requests.get(url, headers=UA, timeout=25, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2)


def rates():
    """USD value of one unit of each currency, from the European Central Bank's free daily file."""
    root = ElementTree.fromstring(get("https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml").content)
    eur = {n.attrib["currency"]: float(n.attrib["rate"]) for n in root.iter() if "currency" in n.attrib}
    eur["EUR"] = 1.0
    return {c: eur["USD"] / v for c, v in eur.items()}


def is_watch(p):
    label = f"{p.get('title', '')} {p.get('product_type', '')}"
    tags = p.get("tags") or []
    tags = tags if isinstance(tags, str) else " ".join(tags)
    return not NOT_A_WATCH.search(label) and not PRIVATE.search(f"{label} {tags} {specs.clean(p.get('body_html'))[:120]}")


def recent(p, now, days):
    """Both dates must be recent: brands often republish old watches, which only changes published_at."""
    try:
        pub, made = (datetime.fromisoformat(p[k].replace("Z", "+00:00")) for k in ("published_at", "created_at"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return now - timedelta(days=days) <= pub <= now and made >= now - timedelta(days=days + 60)


def page_price(page):
    """(amount, currency) written together on the product page, or None. Never mixes two sources."""
    a = re.search(r'property="og:price:amount"\s+content="([\d.,]+)"', page)
    c = re.search(r'property="og:price:currency"\s+content="([A-Z]{3})"', page)
    if a and c:
        s = a[1]
        s = s.replace(",", "") if re.search(r",\d{3}(?:\.|$)", s) else s.replace(".", "").replace(",", ".") if re.search(r",\d{1,2}$", s) else s
        return float(s), c[1]
    found = set()
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            stack = [json.loads(block)]
        except ValueError:
            continue
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack += x
            elif isinstance(x, dict):
                if "priceCurrency" in x and "price" in x:
                    try:
                        found.add((float(x["price"]), x["priceCurrency"]))
                    except (TypeError, ValueError):
                        pass
                stack += [v for k, v in x.items() if k not in ("isRelatedTo", "isSimilarTo")]
    return found.pop() if len(found) == 1 else None


def page_photos(url, limit=6):
    """Large photos shown on a brand's own page (for posts written with the form)."""
    from urllib.parse import urljoin
    page = html.unescape(get(url).text.replace("\\/", "/"))
    found = []
    for u in re.findall(r"""["'(\s,]((?:https?:)?/{1,2}[^"'()\s,<>]+?\.(?:jpe?g|png|webp))""", page, re.I):
        u = re.sub(r"-\d{2,4}x\d{2,4}(?=\.\w+$)", "", urljoin(url, u))
        if u not in found and not re.search(r"logo|icon|favicon|sprite|avatar|thumb|flag|payment", u, re.I):
            found.append(u)
    good = []
    for u in found[:40]:
        try:
            r = requests.get(u, headers=UA, timeout=20)
            w, h = Image.open(io.BytesIO(r.content)).size
        except (requests.RequestException, OSError):
            continue
        if w >= 1080 and h >= .98 * w and max(w, h) >= LONG_SIDE:
            good.append(u)
        if len(good) == limit:
            break
    return good


LONG_SIDE = 1500  # minimum, in pixels, of the brand's original photo


def photos(images):
    """Large, square or upright photos only: a wide photo would leave an empty slide."""
    sizes = [(i["src"], i.get("width") or 0, i.get("height") or 0) for i in images]
    return [src for src, w, h in sizes if w >= 1080 and h >= .98 * w and max(w, h) >= LONG_SIDE]


def collect(config, state, now=None, buzz=None):
    """(candidates, errors). New watches first; then, if allowed, watches already in the catalogues, marked as such."""
    now = now or datetime.now(timezone.utc)
    new, old, errors = [], [], []
    for brand, domain in config["marques"].items():
        last = state["marques"].get(brand)
        if last and now - datetime.fromisoformat(last) < timedelta(days=config["pause_marque_jours"]):
            continue
        try:
            products = get(f"https://{domain}/products.json?limit=60").json()["products"]
        except (requests.RequestException, ValueError, KeyError) as e:
            errors.append(f"{brand}: {type(e).__name__}")
            continue
        for p in products:
            key = f"{domain}/{p.get('handle')}"
            if key in state["vus"] or not is_watch(p):
                continue
            fresh = recent(p, now, config["age_max_jours"])
            if not fresh and not (config["combler_avec_catalogue"] and any(v.get("available") for v in p.get("variants", []))):
                continue
            s = specs.extract(p["title"], p.get("body_html"))
            variant, images, s["traits"], label = checks.version(p, s)
            ph = photos(images)
            facts = [k for k in s if k != "traits"]
            if len(facts) < 3 or len(ph) < 3:
                continue
            age = (now - datetime.fromisoformat(p["published_at"].replace("Z", "+00:00"))).days if fresh else 0
            (new if fresh else old).append({
                "id": key, "marque": brand, "titre": p["title"], "url": f"https://{domain}/products/{p['handle']}", "specs": s, "photos": ph, "nouveau": fresh,
                "description": p.get("body_html") or "", "version": label, "variante": variant, "variantes": p.get("variants", []),
                "score": len(facts) + 2 * len(s["traits"][:2]) + (2 if "limite" in s else 0) + min(len(ph), 6) / 3 - age / 5
                         + 3 * min(len((buzz or {}).get(brand, ())), 2)})  # watch sites are talking about this brand

    def ranked(group):
        return sorted(group, key=lambda x: (-x["score"], x["id"]))
    return ranked(new) + ranked(old), errors
