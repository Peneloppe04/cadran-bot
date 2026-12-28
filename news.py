"""Follow the watch news sites through their public feeds: headlines and links only, never their text or photos."""
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse
from xml.etree import ElementTree

import requests

from . import sources, texts

BRANDS = ["A. Lange & Söhne", "Andersen Genève", "Armin Strom", "Arnold & Son", "Audemars Piguet", "Baume & Mercier", "Bell & Ross", "Blancpain", "Breguet", "Breitling", "Bremont",
          "Bulgari", "Bvlgari", "Cartier", "Casio", "Chanel", "Chopard", "Citizen", "Corum", "Czapek", "De Bethune", "Eberhard", "F.P. Journe", "Franck Muller", "Frederique Constant", "G-Shock",
          "Girard-Perregaux", "Glashütte Original", "Grand Seiko", "Greubel Forsey", "Hamilton", "Hermès", "Hublot", "IWC", "Jacob & Co", "Jaeger-LeCoultre", "Junghans", "King Seiko",
          "Laurent Ferrier", "Longines", "Maurice Lacroix", "MB&F", "Mido", "Montblanc", "Moser", "Nomos", "Omega", "Oris", "Panerai", "Parmigiani", "Patek Philippe", "Philippe Dufour", "Piaget",
          "Rado", "Richard Mille", "Roger Dubuis", "Rolex", "Seiko", "Swatch", "TAG Heuer", "Tissot", "Tudor", "Ulysse Nardin", "Urban Jürgensen", "Urwerk", "Vacheron Constantin", "Van Cleef", "Zenith"]
AFRICA = re.compile(r"afri(?:ca|que)|abidjan|dakar|lagos|accra|nairobi|johannesburg|casablanca|marrakech|ivoire|s[ée]n[ée]gal|nigeria|ghana|cameroun|maroc|morocco", re.I)
NOT_NEWS = re.compile(r"\bbest\b|in partnership|\bpicks\b|top brands|(?:\b(?:5|6|7|8|9|10|15|five|six|seven|ten)\b.{0,30}\bwatch(?:es)?\b)|year in review|recap|podcast|readers.? poll|showdown|editors.? picks|weekly|roundup|round-up|classement|\bguide\b|counting down|merry christmas|christmas!|"
                      r"favou?rite|sponsored|giveaway|stories, ?& ?gear", re.I)


def _entry(e):
    v = {}
    for c in e:
        k = c.tag.split("}")[-1]
        v.setdefault(k, (c.text or c.attrib.get("href") or "").strip())
    raw = v.get("pubDate") or v.get("published") or v.get("updated") or ""
    try:
        when = parsedate_to_datetime(raw) if "," in raw else datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    links = [c.attrib["href"] for c in e if c.tag.endswith("}link") and c.attrib.get("rel", "alternate") == "alternate" and "href" in c.attrib]
    link = links[0] if links else v.get("link", "")
    title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\s*\|\s*Deployant$", "", v.get("title", ""))).strip()
    if not title or not link.startswith("http"):
        return None
    return title, link, when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def names(config):
    return sorted({*BRANDS, *config["marques"]}, key=len, reverse=True)


def brand_of(title, config):
    return next((b for b in names(config) if re.search(rf"(?<!\w){re.escape(b)}(?!\w)", title, re.I)), None)


def read(config, now, hours=48):
    """([story], [unreachable site]). Stories about the same brand are grouped, the most covered first."""
    items, errors = [], []
    for site, url in config["sites"].items():
        try:
            root = ElementTree.fromstring(sources.get(url).content)
        except (requests.RequestException, ElementTree.ParseError):
            errors.append(site)
            continue
        for e in root.iter():
            x = _entry(e) if e.tag.split("}")[-1] in ("item", "entry") else None
            if x and now - timedelta(hours=hours) <= x[2] <= now + timedelta(hours=1) and not NOT_NEWS.search(x[0]):
                items.append({"site": site, "titre": x[0], "lien": x[1], "marque": brand_of(x[0], config), "afrique": bool(AFRICA.search(x[0]))})
    groups = {}
    for i in items:
        groups.setdefault(i["marque"] or i["lien"], []).append(i)
    stories = [{"marque": g[0]["marque"], "afrique": any(i["afrique"] for i in g), "sites": sorted({i["site"] for i in g}), "articles": g} for g in groups.values()]
    return sorted(stories, key=lambda s: (-3 * s["afrique"] - len(s["sites"]), s["marque"] is None)), errors


def buzz(stories):
    return {s["marque"]: s["sites"] for s in stories if s["marque"]}


def digest(stories, errors, repo, who):
    def safe(t):
        return re.sub(r"([\[\]<>*_`|#@])", r"\\\1", t)
    out = [f"{who} ce dont parlent les sites de montres depuis 48 heures. Pour en faire un post avec **votre** commentaire, touchez « Écrire ».\n"]
    for s in stories[:8]:
        first = s["articles"][0]
        link = (f"https://github.com/{repo}/issues/new?template=post.yml&title={quote('Post : ' + (s['marque'] or first['titre'])[:60])}"
                f"&marque={quote(s['marque'] or '')}&source={quote(first['lien'], safe='')}")
        out.append(f"### {'🌍 ' if s['afrique'] else ''}{safe(s['marque'] or first['titre'])}\n{len(s['sites'])} site(s) · [**Écrire ce post**]({link})")
        out += [f"- {i['site']} : [{safe(i['titre'])}]({i['lien']})" for i in s["articles"][:4]]
        out.append("")
    if errors:
        out.append(f"Sites injoignables aujourd’hui : {', '.join(errors)}")
    return "\n".join(out)


def from_form(body, config, rates):
    f = {k.strip().lower(): "" if v.strip() == "_No response_" else v.strip() for k, v in re.findall(r"^### (.+?)\s*\n(.*?)(?=^### |\Z)", (body or "").replace("\r\n", "\n"), re.S | re.M)}
    brand, page = f.get("marque", ""), f.get("page officielle de la marque", "")
    media = {urlparse(u).netloc.removeprefix("www.") for u in config["sites"].values()}
    photos = re.findall(r"https?://\S+", f.get("photos officielles", ""))
    for u in [page, *photos]:
        host = urlparse(u).netloc.removeprefix("www.")
        if u and any(host == m or host.endswith("." + m) for m in media):
            raise ValueError(f"{host} est un média : utilisez les photos de la marque")
    if not brand:
        raise ValueError("indiquez la marque")
    slides = []
    for field, tag in (("couverture", "ACTUALITÉ"), ("les faits", "LES FAITS"), ("gros plan", "GROS PLAN"), ("vu d’abidjan", "VU D’ABIDJAN")):
        value = re.sub(r"\s+", " ", f.get(field, ""))
        if not value:
            continue
        if "|" not in value:
            raise ValueError(f"« {field} » doit s’écrire : Titre | Commentaire")
        title, text = (x.strip() for x in value.split("|", 1))
        slides.append({"tag": tag, "title": title, "text": text, "credit": f"Photo : {brand}"})
    if len(slides) != 4:
        raise ValueError("les quatre commentaires sont obligatoires : un par slide")
    price = f.get("prix officiel", "")
    line = None
    if price:
        m = re.fullmatch(r"(\d[\d\s\u00a0]*)\s*([A-Za-z]{3})", price)
        line = texts.price_line((float(re.sub(r"\D", "", m[1])), m[2].upper()), rates) if m else None
        if not line:
            raise ValueError("le prix s’écrit avec sa devise, par exemple : 4500 USD")
    if not photos and page:
        photos = sources.page_photos(page)
    if len(photos) < 3:
        raise ValueError(f"{len(photos)} grande(s) photo(s) trouvée(s), il en faut 3 (1500 pixels minimum sur le grand côté)")
    source = f.get("source", "")
    host = urlparse(source).netloc.removeprefix("www.")
    tag = "#" + re.sub(r"[^A-Za-z0-9À-ÿ]", "", brand)
    caption = "\n\n".join([f"{slides[0]['title']}. {slides[0]['text']}", *(s["text"] for s in slides[1:-1]), *([f"Prix affiché par la marque : {line}"] if line else []), f"Vu d’Abidjan : {slides[-1]['text']}",
                           f"Photos : {brand}." + (f" Source : {host}." if host else ""), " ".join([*config["hashtags"], tag])])
    return {"marque": brand, "url": page or source, "legende": caption, "photos": photos, "slides": slides}
