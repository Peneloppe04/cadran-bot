"""French comments. Each comment only appears when the brand states the fact it relies on.
To change the tone, edit the sentences here. {braces} are filled from the watch's specifications."""
import json
import re
from pathlib import Path

MINE = Path(__file__).resolve().parent.parent / "ma-voix.json"  # your own sentences, used before the ones below

HOOKS = [  # (condition, sentences) for the cover, most specific first
    ("meteorite", ["Un morceau de ciel au poignet", "Sur le cadran, une matière venue de l’espace"]),
    ("aventurine", ["Une nuit étoilée sur le cadran", "Le cadran brille comme un ciel sans nuage"]),
    ("tourbillon", ["Une grande complication à surveiller de près"]),
    ("damas", ["Un métal dont le motif attire tout de suite l’œil"]),
    ("email", ["L’émail, un savoir-faire qui demande de la patience"]),
    ("gmt", ["Pour ceux qui vivent entre deux villes", "Deux heures à lire, une seule montre"]),
    ("phase de lune", ["La lune s’invite sur le cadran"]),
    ("guilloche", ["Un cadran travaillé qui joue avec la lumière"]),
    ("chronographe", ["Le chronographe, toujours aussi séduisant"]),
    ("destro", ["La couronne passe à gauche, et ça change tout"]),
    ("limite", ["Seulement {limite} exemplaires annoncés", "{limite} exemplaires, et il faudra être rapide"]),
    ("plongee", ["Une plongeuse à l’aise aussi en ville", "L’esprit de la plongée, au quotidien"]),
    ("manuel", ["Une montre que l’on remonte à la main"]),
    ("", ["Une montre à regarder de près", "Elle mérite plus qu’un coup d’œil", "Prenez le temps de la regarder"]),
]

DETAILS = [  # (condition, title, text) for the close-up, most specific first
    ("meteorite", "La météorite : aucun cadran pareil", "Le motif vient de la structure du métal. D’une tranche à l’autre, le dessin change : votre cadran ne ressemble pas tout à fait à celui du voisin"),
    ("aventurine", "L’aventurine : un ciel dans le verre", "Ce verre contient de fines particules qui accrochent la lumière. À l’ombre, il reste discret. Au soleil, il s’allume"),
    ("tourbillon", "Le tourbillon : la mécanique en scène", "L’organe régulateur tourne sur lui-même. À l’origine, l’idée servait la précision. Aujourd’hui, c’est surtout un spectacle"),
    ("damas", "L’effet Damas : des couches révélées", "Des couches de métal sont assemblées puis travaillées. Le dessin apparaît ensuite, comme les veines du bois"),
    ("email", "L’émail : la couleur par le feu", "La matière est cuite au four, à haute température. C’est délicat à produire, et la couleur est réputée pour bien vieillir"),
    ("gmt", "GMT : lire deux heures à la fois", "Une aiguille supplémentaire suit un second fuseau. Pratique quand la famille, les clients ou les amis vivent ailleurs"),
    ("phase de lune", "Phase de lune : l’utile et le poétique", "Un disque suit le cycle lunaire. Peu de gens en ont besoin. Beaucoup tombent sous le charme"),
    ("guilloche", "Le guilloché : graver la lumière", "De fins motifs réguliers couvrent le cadran. Le reflet bouge dès que le poignet bouge"),
    ("chronographe", "Chronographe : le temps à la demande", "On lance, on arrête, on remet à zéro. Une fonction née pour mesurer, adoptée pour son allure"),
    ("destro", "Destro : la couronne à gauche", "Elle ne s’enfonce plus dans le dos de la main. Pensée pour le poignet droit, elle séduit aussi au poignet gauche"),
    ("calibre", "Le calibre {calibre} sous le capot", "La marque annonce le mouvement, et c’est une bonne chose : un calibre identifié aide l’horloger qui devra un jour l’entretenir"),
    ("reserve60", "{reserve} heures sans la porter", "Posée le vendredi soir, elle peut encore donner l’heure le dimanche. Un vrai confort si vous alternez plusieurs montres"),
    ("titane", "Le titane : solide et léger", "À volume égal, il pèse bien moins que l’acier. On oublie vite la montre, surtout quand il fait chaud"),
    ("bronze", "Le bronze : une montre qui change", "Le métal se patine avec l’air, la peau et l’humidité. Dans un an, la vôtre aura sa propre couleur"),
    ("saphir", "Verre saphir : le bon choix", "C’est l’un des verres les plus résistants aux rayures du quotidien. Il reste sensible aux chocs violents"),
    ("automatique", "Automatique : elle vit avec vous", "Le mouvement du poignet la remonte. Pas de pile à changer, mais il faut la porter régulièrement"),
    ("quartz", "Le quartz, sans complexe", "Précis, simple, prêt à partir. Pour une montre que l’on porte sans y penser, c’est un choix qui se défend"),
    ("", "Regardez les proportions", "Avant la fiche technique, une montre se juge au poignet. Essayez la même taille en boutique avant de commander"),
]

ABIDJAN = [  # (condition, title, text): what it means from West Africa. Advice and opinion, no unsourced local fact.
    ("gmt", "Abidjan vit déjà à l’heure GMT", "Abidjan et Dakar sont à GMT toute l’année. L’autre aiguille peut donc suivre Paris, Dubaï ou New York. Notre avis : la complication la plus utile ici"),
    ("eau200", "Prête pour la mer, d’Assinie à Saly", "Avec {etancheite} m annoncés, la baignade ne lui fait pas peur. Rincez-la à l’eau douce après le sel. Notre avis : un bon choix pour le littoral"),
    ("eau100", "La saison des pluies ? Aucun souci", "{etancheite} m d’étanchéité annoncés : l’averse et la piscine passent. Faites contrôler les joints de temps en temps, la chaleur les fatigue"),
    ("eau30", "Belle en ville, pas à la piscine", "Avec {etancheite} m annoncés, elle accepte les éclaboussures, pas la baignade. Notre avis : gardez-la pour le bureau et les soirées"),
    ("cuir", "Le cuir souffre sous nos climats", "Chaleur et transpiration l’usent plus vite. Notre avis : prévoyez un second bracelet en caoutchouc ou en acier, et gardez le cuir pour le soir"),
    ("titane", "Le titane, malin quand il fait chaud", "Plus léger que l’acier, il se fait oublier au poignet. Notre avis : sous 32 degrés, le confort compte autant que le style"),
    ("bronze", "Le bronze aime l’air marin", "Sel et humidité accélèrent la patine. Notre avis : à Abidjan ou Lomé, elle prendra du caractère plus vite. À éviter si vous aimez le neuf"),
    ("calibre", "Qui l’entretiendra près de chez vous ?", "Avant d’acheter, demandez à votre horloger s’il connaît le {calibre} et trouve les pièces. Notre avis : le service compte autant que le prix"),
    ("automatique", "Pensez à la révision dès l’achat", "Une montre automatique demande un entretien régulier. Demandez qui s’en charge à Abidjan ou Dakar, et à quel prix, avant de payer"),
    ("limite", "Édition limitée : gardez la tête froide", "Rareté ne veut pas dire bonne revente. Notre avis : achetez-la parce qu’elle vous plaît, et conservez la boîte et tous les papiers"),
    ("", "Avant de commander d’Abidjan", "Demandez si la marque livre en Afrique de l’Ouest, le coût total avec la douane, et où renvoyer la montre sous garantie"),
    ("", "Le vrai prix, c’est le prix livré", "Au tarif affiché s’ajoutent le transport et la douane. Demandez un total écrit avant de payer, ainsi que les conditions de retour"),
]


def flags(s):
    f = {"", s.get("mouvement"), s.get("boitier")} | set(s.get("traits", [])) | {k for k in ("calibre", "limite", "saphir", "cuir") if k in s}
    if s.get("reserve", 0) >= 60:
        f.add("reserve60")
    w = s.get("etancheite")
    if w:
        f.add("eau200" if w >= 200 else "eau100" if w >= 100 else "eau30")
    return f


def _least_used(options, used):
    """Most specific first, unless it was used more often than another valid one."""
    return min(options, key=lambda o: used.get(o[0], 0))


def fr_num(v):
    return f"{v:g}".replace(".", ",")


def fr_int(v):
    return f"{round(v):,}".replace(",", "\u00a0")


def model(title, brand):
    t = re.sub(r"\((?:[^)]*)\)|[®™]", "", title)
    t = re.sub(rf"^(?:montre|watch)\s+|\b{re.escape(brand)}\b|\b(?:watch|montre|wristwatch)\b", "", t, flags=re.I)
    t = re.sub(r"\bdive(?=\s*(?:-|$))", "", t, flags=re.I)
    t = re.sub(r"\b\d{2}\s?mm\b|\s-\s*(?=[A-Z0-9]*\d)[A-Z0-9]{6,}$", "", t)
    t = re.sub(r"\s-\s*USA$", "", re.sub(r"\s+", " ", t).strip())
    t = re.sub(r"\s+", " ", t).strip(" -–|:,")
    while len(t) > 34 and re.search(r"\s[-–|:]\s", t):
        t = re.split(r"\s[-–|:]\s", t)[0].strip()
    return t.title() if t.isupper() and len(t) > 6 else t


def fcfa(amount, currency, rates):
    """Approximate value in FCFA (fixed rate: 1 EUR = 655.957 FCFA), rounded to the nearest thousand."""
    return round(amount * rates[currency] / rates["EUR"] * 655.957 / 1000) * 1000


def price_line(price, rates):
    if not price or not price[0] or price[1] not in rates:
        return None
    return f"{fr_int(price[0])} {price[1]}, environ {fr_int(fcfa(*price, rates))} FCFA"


def voice(corrections=None):
    """(hooks, details, abidjan): your sentences first, then the built-in ones, without any sentence you corrected before."""
    mine, fixed = json.loads(MINE.read_text("utf-8")) if MINE.exists() else {}, corrections or {}

    def learned(options, always):
        kept = []
        for o in options:
            if o[-1] not in fixed:
                kept.append(o)
            elif fixed[o[-1]]:
                kept.append((*o[:-1], fixed[o[-1]]))
        return kept if any(o[0] == "" for o in kept) else kept + [o for o in options if o[0] == ""][-1:] if always else kept
    return (learned([tuple(x) for x in mine.get("accroches", [])] + [(c, h) for c, hs in HOOKS for h in hs], True),
            learned([tuple(x) for x in mine.get("details", [])] + DETAILS, True), learned([tuple(x) for x in mine.get("abidjan", [])] + ABIDJAN, True))


def lessons(post, slides, caption):
    """{sentence model: your version, or None}. Compares what the bot wrote with what you approved."""
    out = {}
    for key, number in (("accroche", 0), ("detail", 2), ("abidjan", 3)):
        m = post.get("modeles", {}).get(key)
        if not m or number >= len(slides):
            continue
        final = slides[number]["text"].strip()
        if final == m["ecrit"] and key != "detail":  # not changed on the slide: look at the caption
            if key == "accroche":
                line = caption.split("\n")[0]
                start = post["slides"][0]["title"] + ". "
                final = line[len(start):].rstrip(".") if line.startswith(start) else final
            else:
                found = re.search(r"Vu d.Abidjan\s*:\s*(.+)", caption)
                final = found[1].strip().rstrip(".") if found else final
        if final and final.lower() != m["ecrit"].lower():
            # A sentence with a figure belongs to one watch only: stop using the old one, do not reuse the new one.
            out[m["modele"]] = None if re.search(r"\d", final) or len(final) > 170 else final[:1].upper() + final[1:]
    return out


def write(w, price, rates, used, config, corrections=None):
    s, brand = w["specs"], w["marque"]
    fl, name = flags(s), model(w["titre"], w["marque"])
    if w.get("version") and w["version"].lower() not in name.lower() and len(name) + len(w["version"]) <= 38:
        name = f"{name}, {w['version']}"
    val = {k: (fr_num(v) if isinstance(v, float) else v) for k, v in s.items() if k != "traits"}
    hooks, details, abidjan = voice(corrections)
    hook, m1 = _least_used([(h.format(**val), h) for c, h in hooks if c in fl][:4], used)
    *detail, m2 = _least_used([(t.format(**val), x.format(**val), x) for c, t, x in details if c in fl][:3], used)
    *abj, m3 = _least_used([(t.format(**val), x.format(**val), x) for c, t, x in abidjan if c in fl and t.format(**val) != detail[0]], used)

    size = f"{fr_num(s['diametre'])} mm" if "diametre" in s else None
    kind = {"automatique": "automatique", "manuel": "à remontage manuel", "quartz": "à quartz", "solaire": "solaire"}.get(s.get("mouvement"))
    title = ", ".join(x for x in (size, f"en {s['boitier']}" if "boitier" in s else None, kind) if x) or "Ce que l’on sait déjà"
    bits = []
    if "etancheite" in s:
        bits.append(f"étanche à {s['etancheite']} m")
    if "saphir" in s:
        bits.append("verre saphir")
    if "reserve" in s:
        bits.append(f"{s['reserve']} heures de réserve de marche")
    if "limite" in s:
        bits.append(f"{s['limite']} exemplaires")
    facts = (", ".join(bits)[:1].upper() + ", ".join(bits)[1:] + ". ") if bits else ""
    pl = price_line(price, rates)
    facts += f"Prix affiché par la marque : {pl}" if pl else "Prix à confirmer auprès de la marque"

    slides = [("NOUVEAUTÉ" if w["nouveau"] else "À DÉCOUVRIR", f"{brand} {name}", hook), ("LES FAITS", title[:1].upper() + title[1:], facts), ("GROS PLAN", *detail), ("VU D’ABIDJAN", *abj)]
    tag = "#" + re.sub(r"[^A-Za-z0-9À-ÿ]", "", brand)
    caption = (f"{brand} {name}. {hook}.\n\n{title[:1].upper() + title[1:]}. {facts}.\n\nVu d’Abidjan : {abj[1][:1].lower() + abj[1][1:]}.\n\n"
               f"Photos et informations : {brand}, {w['url'].split('/')[2]}\n\n{' '.join([*config['hashtags'], tag])}")
    return {"id": w["id"], "marque": brand, "url": w["url"], "legende": caption, "phrases": [hook, detail[0], abj[0]],
            "modeles": {"accroche": {"modele": m1, "ecrit": hook}, "detail": {"modele": m2, "ecrit": detail[1]}, "abidjan": {"modele": m3, "ecrit": abj[1]}},
            "slides": [{"tag": a, "title": b, "text": c, "credit": f"Photo : {brand}"} for a, b, c in slides]}
