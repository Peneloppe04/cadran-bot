"""Read watch specifications from a brand's own description (English or French). Never guesses: no match, no fact."""
import html
import re

MATERIALS = {"titane": r"titanium|titane", "acier": r"(?:316l |904l |stainless )*steel|acier(?: inoxydable| 316l)*",
             "bronze": r"bronze", "céramique": r"ceramic|céramique", "or": r"(?:18k|yellow|rose|white) gold|or (?:jaune|rose|blanc)"}
CASE = r"(?:case|boîtier|boitier)\b(?! ?back)"
CALIBRES = (r"(?:Sellita )?SW ?\d{3}|ETA ?\d{4}(?:-\d)?|Miyota ?(?:cal(?:ib(?:er|re))?\.? ?)?\d[A-Z0-9]{2,3}|"
            r"(?:La )?Joux[- ]Perret ?[A-Z]\d{3}|(?:Seiko )?NH ?\d{2}\w?|Ronda ?\d{3,4}|Seagull ?ST ?\d{2,4}|Soprod ?[A-Z]?\d{2,3}")
FEATURES = {"gmt": r"\bgmt\b|dual[- ]time|second (?:time ?zone|fuseau)", "meteorite": r"meteorite|météorite", "aventurine": r"aventurine",
            "tourbillon": r"tourbillon", "chronographe": r"chronograph", "phase de lune": r"moon ?phase|phases? de (?:la )?lune",
            "email": r"\benamel|\bémail\b", "damas": r"damascus|\bdamas\b", "guilloche": r"guilloch",
            "destro": r"\bdestro\b", "plongee": r"\bdiver?s?\b|dive[- ]watch|diving|plongée|skindiver"}


def clean(body):
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", body or "", flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()


def _num(s):
    return float(s.replace(",", "."))


def diameter(text):
    for m in re.finditer(r"\b(\d{2}(?:[.,]\d{1,2})?)\s?mm\b", text, re.I):
        before, after, v = text[max(0, m.start() - 40):m.start()].lower(), text[m.end():m.end() + 45].lower(), _num(m[1])
        if not 28 <= v <= 47:
            continue
        bad = r"(?:thick\w*|strap|lugs?|lug[- ]to[- ]lug|bracelet|band|épaisseur|entrecornes?|height|hauteur|length|corne)"
        if re.search(bad + r"[^a-zà-ÿ0-9]*(?:is|of|de|:|width|size)?[^a-zà-ÿ0-9]*$", before) or re.match(r"\s*(?:x|lug|thick|strap|band|bracelet|d.épaisseur|height|\()", after):
            continue
        if re.search(r"case|diam|boîtier|boitier|watch|montre|size", before) or re.search(r"case|diam|boîtier|boitier|watch|montre|\w+ steel|automati", after):
            return v
    return None


def water(text):
    found = set()
    for m in re.finditer(r"\b(\d{1,4})\s?(m|meters?|metres?|mètres?|atm|bars?)\b", text, re.I):
        around = text[max(0, m.start() - 50):m.end() + 45].lower()
        if not re.search(r"water|étanch|etanch|waterproof", around):
            continue
        n = int(m[1]) * (10 if m[2].lower().startswith(("atm", "bar")) else 1)
        if 30 <= n <= 2000:
            found.add(n)
    return found.pop() if len(found) == 1 else None


def reserve(text):
    for m in re.finditer(r"\b(\d{2,3})\s?-?\s?(?:hours?|hrs?|h|heures)\b", text, re.I):
        if re.search(r"reserve|réserve", text[max(0, m.start() - 45):m.end() + 40], re.I) and 30 <= int(m[1]) <= 300:
            return int(m[1])
    return None


def material(text):
    hits = set()
    for name, rx in MATERIALS.items():
        if re.search(rf"\b(?:{rx})(?:\W+[\w-]+){{0,1}}\W+{CASE}", text, re.I) or re.search(rf"\b{CASE}(?:\W+(?:is|in|en|made|of|grade|\d|brushed|polished|material|matériau))*\W+(?:{rx})\b", text, re.I):
            hits.add(name)
    return hits.pop() if len(hits) == 1 else None


def movement(text):
    kinds = {k for k, rx in {"automatique": r"\bautomati(?:c|que)\b|self-winding|micro-rotor", "manuel": r"hand[- ]w(?:ou|i)nd|manual(?:ly)?[- ]w(?:ou|i)nd|remontage manuel|chronographe manuel",
                             "quartz": r"\bquartz\b", "solaire": r"\bsolar\b|\bsolaire\b"}.items() if re.search(rx, text, re.I)}
    if kinds == {"quartz", "solaire"}:
        kinds = {"solaire"}
    return kinds.pop() if len(kinds) == 1 else None


def limited(text):
    m = (re.search(r"limited (?:edition )?(?:to|of) (?:only |just )?(\d{1,3}(?:[ ,]\d{3})|\d{2,4})\b", text, re.I)
         or re.search(r"édition limitée (?:à|de) (\d{2,4})\b", text, re.I)
         or re.search(r"\b(\d{2,4}) (?:numbered |limited )?(?:pieces|exemplaires)\b", text, re.I))
    return int(re.sub(r"\D", "", m[1])) if m else None


def extract(title, body):
    text = f"{title}. {clean(body)}"
    cal = re.search(rf"\b(?:{CALIBRES})\b", text)
    out = {"diametre": diameter(text), "etancheite": water(text), "reserve": reserve(text), "boitier": material(text),
           "mouvement": movement(text), "calibre": re.sub(r"\s+", " ", cal[0]) if cal else None, "limite": limited(text),
           "saphir": True if re.search(r"sapphire|saphir", text, re.I) else None,
           "cuir": True if re.search(r"leather (?:watch )?(?:strap|band)|bracelet (?:en )?cuir|(?:strap|bracelet)[^.]{0,20}(?:leather|cuir)", text, re.I) else None}
    out = {k: v for k, v in out.items() if v is not None}
    out["traits"] = [k for k, rx in FEATURES.items() if re.search(rx, text[:900], re.I)]
    return out
