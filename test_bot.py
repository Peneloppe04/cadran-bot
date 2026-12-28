import json
from datetime import datetime, timezone

import pytest
from PIL import Image, ImageDraw

from cadran import bot, notion, render, sources, specs, texts

AUTODROMO = "Swiss Made with Sellita SW200 Automatic Movement 38 hour power reserve Stainless Steel Case Sapphire Crystal Water Resistant to 50 Meters (5 ATM) Hand Made Italian Leather Strap Case Diameter - 39mm Case Thickness - 10.7mm Strap - 18mm x 16mm Aventurine dials"
VENEZIANICO = "a 0.4 mm disc of layered titanium Damascus. Protecting it is a 40 mm 316L steel case under sapphire crystal, with the Miyota 9039 automatic movement"
MARCH = "montre automatique au boîtier octogonal de 39 mm. réserve de marche de 68 heures. verre saphir bombé, étanchéité à 10 ATM / 100 m"


def test_reads_english():
    s = specs.extract("barchetta automatic", AUTODROMO)
    assert (s["diametre"], s["etancheite"], s["reserve"], s["boitier"], s["mouvement"], s["cuir"]) == (39, 50, 38, "acier", "automatique", True)
    assert s["calibre"] == "Sellita SW200" and "aventurine" in s["traits"]


def test_titanium_dial_is_not_a_titanium_case():
    s = specs.extract("Arsenale", VENEZIANICO)
    assert s["boitier"] == "acier" and s["diametre"] == 40


def test_reads_french():
    s = specs.extract("Montre AM2", MARCH)
    assert (s["diametre"], s["etancheite"], s["reserve"]) == (39, 100, 68)


@pytest.mark.parametrize("text", ["strap width 38 mm", "lug-to-lug 46 mm", "case thickness 28 mm"])
def test_other_lengths_are_not_a_diameter(text):
    assert specs.diameter(text) is None


def test_conflicting_facts_are_dropped():
    assert specs.water("Water resistant to 100 m. The diver has 300 m water resistance") is None
    assert specs.movement("automatic or quartz") is None


def test_only_real_new_watches():
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    p = {"title": "Leather Strap", "product_type": "", "tags": [], "published_at": "2026-12-20T00:00:00Z", "created_at": "2026-12-01T00:00:00Z"}
    assert not sources.is_watch(p) and sources.is_watch(p | {"title": "Falcon"})
    assert not sources.is_watch(p | {"title": "Falcon", "tags": ["private"]})
    assert sources.recent(p, now, 21) and not sources.recent(p | {"created_at": "2024-01-01T00:00:00Z"}, now, 21)


def test_price_needs_its_own_currency():
    assert sources.page_price('<meta property="og:price:amount" content="1,900.00"><meta property="og:price:currency" content="USD">') == (1900, "USD")
    assert sources.page_price('<meta property="og:price:amount" content="1,900.00">') is None
    ld = '<script type="application/ld+json">{"offers":[{"price":"10","priceCurrency":"EUR"},{"price":"20","priceCurrency":"EUR"}]}</script>'
    assert sources.page_price(ld) is None


CONFIG = {"hashtags": ["#montres"], "media": "CADRAN"}


def watch(body, title="Barchetta"):
    return {"id": "x/y", "marque": "Autodromo", "titre": title, "url": "https://autodromo.com/products/y", "specs": specs.extract(title, body), "nouveau": True}


def test_text_uses_only_stated_facts():
    post = texts.write(watch("Case diameter 39mm. sapphire crystal. automatic"), None, {}, {}, CONFIG)
    everything = json.dumps(post, ensure_ascii=False)
    assert "étanche" not in everything and "{" not in "".join(s["title"] + s["text"] for s in post["slides"])
    assert "Prix à confirmer" in everything and post["slides"][-1]["tag"] == "VU D’ABIDJAN"


def test_every_sentence_fits_and_has_no_empty_field():
    full = {"diametre": 41.5, "etancheite": 1000, "reserve": 168, "boitier": "titane", "mouvement": "automatique", "calibre": "La Joux-Perret G100", "limite": 1000, "saphir": True, "cuir": True, "traits": []}
    im = Image.new("RGB", (1600, 2000), "#445566")
    for group in (texts.DETAILS, texts.ABIDJAN):
        for _, title, text in group:
            render.slide(im, {"tag": "T", "title": title.format(**full), "text": text.format(**full), "credit": "Photo : X"}, False, "CADRAN")
    for _, hooks in texts.HOOKS:
        for h in hooks:
            render.slide(im, {"tag": "T", "title": "Studio Underd0g Modèle au nom vraiment long", "text": h.format(**full), "credit": "x"}, True, "CADRAN")


def test_comments_rotate():
    used, seen = {}, set()
    for _ in range(4):
        p = texts.write(watch(AUTODROMO), None, {}, used, CONFIG)
        for x in p["phrases"]:
            used[x] = used.get(x, 0) + 1
        seen.add(p["phrases"][2])
    assert len(seen) >= 3


def test_price_in_fcfa():
    assert texts.price_line((1000, "EUR"), {"EUR": 1.16}) == "1\u00a0000 EUR, environ 656\u00a0000 FCFA"
    assert texts.price_line((1160, "USD"), {"EUR": 1.16, "USD": 1}) == "1\u00a0160 USD, environ 656\u00a0000 FCFA"
    assert texts.price_line((1000, "HKD"), {"EUR": 1.16}) is None


def test_studio_photo_keeps_the_dial_above_the_text():
    im = Image.new("RGB", (2000, 2000), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((800, 0, 1200, 2000), fill="#222222")
    d.ellipse((400, 500, 1600, 1700), fill="#0044AA")
    out = render.fill(im)
    ys = [y for y in range(1350) if out.getpixel((540, y))[2] > 120 and out.getpixel((540, y))[0] < 60]
    assert out.size == (1080, 1350) and min(ys) > 60 and max(ys) < 1010


def test_same_photo_is_not_shown_twice():
    a = Image.linear_gradient("L").convert("RGB")
    b = a.rotate(90)
    assert len(render.distinct([a, a.copy(), b], 4)) == 2


@pytest.fixture
def github_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "ange/cadran")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setattr(bot, "STATE", tmp_path / "state.json")
    calls = []
    monkeypatch.setattr(bot, "github", lambda m, p, **b: calls.append((m, p, b)) or {})
    return None, calls


class Reply:
    def __init__(self, data, code=200):
        self.data, self.status_code, self.ok = data, code, code < 400

    def json(self):
        return self.data


def test_catalogue_only_fills_quiet_days(monkeypatch):
    now = datetime(2026, 12, 28, tzinfo=timezone.utc)
    img = [{"src": f"{i}.jpg", "width": 2000, "height": 2000} for i in range(3)]
    old = {"title": "Falcon", "handle": "falcon", "body_html": AUTODROMO + " limited to 50 pieces", "tags": [], "images": img, "variants": [{"available": True}],
           "published_at": "2024-01-01T00:00:00Z", "created_at": "2024-01-01T00:00:00Z"}
    new = old | {"title": "Gemini", "handle": "gemini", "body_html": MARCH, "published_at": "2026-12-20T00:00:00Z", "created_at": "2026-12-19T00:00:00Z"}
    sold = old | {"handle": "sold", "variants": [{"available": False}]}
    monkeypatch.setattr(sources, "get", lambda url: Reply({"products": [old, new, sold]}))
    cfg = {"marques": {"Lorier": "l.com"}, "pause_marque_jours": 10, "age_max_jours": 21, "combler_avec_catalogue": True}
    st = {"vus": {}, "marques": {}}
    assert [w["titre"] for w in sources.collect(cfg, st, now)[0]] == ["Gemini", "Falcon"]
    assert [w["titre"] for w in sources.collect(cfg | {"combler_avec_catalogue": False}, st, now)[0]] == ["Gemini"]
    assert sources.collect(cfg, st | {"marques": {"Lorier": "2026-12-25T00:00:00+00:00"}}, now)[0] == []


@pytest.mark.parametrize("title,brand,expected", [
    ("Arsenale Ti-Damascus - 6221561C", "Venezianico", "Arsenale Ti-Damascus"), ("A10 Anniversary Navy Auto - 38mm USA", "Vaer", "A10 Anniversary Navy Auto"),
    ("Montre AM2 Grall", "March LA.B", "AM2 Grall"), ("barchetta automatic", "Autodromo", "barchetta automatic")])
def test_model_names(title, brand, expected):
    assert texts.model(title, brand) == expected


def test_small_and_wide_photos_are_refused():
    sizes = {"ok": (1500, 1500), "upright": (1200, 1500), "small": (1400, 1400), "narrow": (900, 1600), "wide": (1800, 1672)}
    assert sources.photos([{"src": k, "width": w, "height": h} for k, (w, h) in sizes.items()]) == ["ok", "upright"]


FEED = """<rss><channel>{}</channel></rss>"""
ITEM = "<item><title>{}</title><link>{}</link><pubDate>Sun, 27 Dec 2026 {}:00:00 +0000</pubDate></item>"
SITES = {"sites": {"A": "https://a.com/feed", "B": "https://b.com/feed", "C": "https://c.com/feed"}, "marques": {"Lorier": "l.com"}, "hashtags": ["#montres"], "prevenir": []}
NOW = datetime(2026, 12, 28, 1, tzinfo=timezone.utc)


def test_news_groups_sites_and_ignores_roundups(monkeypatch):
    from cadran import news
    pages = {"https://a.com/feed": FEED.format(ITEM.format("New Tudor Black Bay", "https://a.com/1", 10) + ITEM.format("The Best of 2026: Rolex", "https://a.com/2", 11)),
             "https://b.com/feed": FEED.format(ITEM.format("Hands-on: TUDOR in steel", "https://b.com/1", 12) + ITEM.format("A boutique opens in Abidjan", "https://b.com/2", 9)), "https://c.com/feed": "not xml"}
    monkeypatch.setattr(sources, "get", lambda u: type("R", (), {"content": pages[u].encode()}))
    stories, errors = news.read(SITES, NOW)
    assert errors == ["C"] and stories[0]["afrique"] and stories[1]["marque"] == "Tudor" and stories[1]["sites"] == ["A", "B"] and len(stories) == 2
    assert news.buzz(stories) == {"Tudor": ["A", "B"]}
    text = news.digest(stories, errors, "x/y", "@x")
    assert "template=post.yml" in text and "marque=Tudor" in text


def test_longest_brand_name_wins():
    from cadran import news
    assert news.brand_of("Grand Seiko Evolution 9", SITES) == "Grand Seiko" and news.brand_of("Omegaverse", SITES) is None


FORM = "### Marque\n\nTudor\n\n### Source\n\nhttps://www.a.com/1\n\n### Page officielle de la marque\n\n_No response_\n\n### Photos officielles\n\n{}\n\n### Couverture\n\nTudor change | On en parle\n\n### Prix officiel\n\n4500 USD\n\n### Les faits\n\nLe prix | Il est connu\n\n### Gros plan\n\nLe cadran | Il change tout\n\n### Vu d’Abidjan\n\nEt chez nous ? | Notre avis : à voir"


def test_form_keeps_your_words():
    from cadran import news
    post = news.from_form(FORM.format("\n".join(f"https://tudorwatch.com/{i}.jpg" for i in range(3))), SITES, {"USD": 1, "EUR": 1.16})
    assert "4\u00a0500 USD, environ 2\u00a0545\u00a0000 FCFA" in post["legende"]
    assert [s["text"] for s in post["slides"]] == ["On en parle", "Il est connu", "Il change tout", "Notre avis : à voir"] and len(post["photos"]) == 3 and "Source : a.com" in post["legende"]


def test_form_refuses_media_photos():
    from cadran import news
    with pytest.raises(ValueError, match="média"):
        news.from_form(FORM.format("https://cdn.a.com/1.jpg"), SITES, {})


def test_your_sentences_come_first(tmp_path, monkeypatch):
    f = tmp_path / "v.json"
    f.write_text(json.dumps({"abidjan": [["", "Mon titre", "Ma phrase"]]}))
    monkeypatch.setattr(texts, "MINE", f)
    assert texts.write(watch(AUTODROMO), None, {}, {}, CONFIG)["slides"][-1]["text"] == "Ma phrase"


def textured(turn=0):
    grain = Image.effect_noise((1200, 1500), 90)
    shape = Image.linear_gradient("L").rotate(90 * turn).resize((1200, 1500))
    return Image.blend(shape, grain, .3).convert("RGB")


def test_blurred_photos_are_refused():
    from PIL import ImageFilter

    from cadran import checks
    assert checks.sharpness(textured()) > checks.BLURRY > checks.sharpness(textured().filter(ImageFilter.GaussianBlur(8)))


def test_two_slides_need_only_two_photos(tmp_path, monkeypatch):
    a = textured()
    shots = {"a": a, "b": a.rotate(180), "c": a}
    monkeypatch.setattr(render, "load", lambda u: shots[u])
    s = {"tag": "T", "title": "Titre", "text": "Texte", "credit": "Photo : X"}
    assert len(render.render({"photos": ["a", "b", "c"], "slides": [s, s]}, tmp_path / "p", "CADRAN")) == 2


@pytest.mark.parametrize("title,news_item", [("In Partnership - Gatherings", False), ("6 Exceptional Full-Gold Watches That Defined 2026", False), ("Best in 2026: Dress Watches", False),
                                             ("NOMOS SÉRIE NOIR : TANGENTE", True), ("Greubel Forsey announces a titanium version of the Nano Foudroyante", True), ("Business News: DKSH (Finally) Sells Maurice Lacroix", True)])
def test_what_counts_as_news(title, news_item):
    from cadran import news
    assert bool(news.NOT_NEWS.search(title)) != news_item


def test_contradicted_fact_is_removed():
    from cadran import checks
    w = {"description": "<p>39 mm steel case, sapphire, water resistant to 100 m</p>", "specs": {"diametre": 39.0, "etancheite": 100, "saphir": True, "traits": []}}
    page = "<body><p>39 mm steel case, sapphire, water resistant to 100 m</p><li>Case diameter: 39 mm</li><li>Water resistance: 50 m</li><h2>You may also like</h2> 42 mm case</body>"
    confirmed, removed = checks.compare(w, page)
    assert confirmed == ["diametre"] and removed == ["etancheite (100 / 50)"] and "etancheite" not in w["specs"]


BARCHETTA = {"title": "barchetta", "options": [{"name": "Color", "values": ["Francorchamps Yellow", "Cobalt Aventurine"]}],
             "variants": [{"id": 1, "option1": "Francorchamps Yellow", "price": "1900.00", "available": True}, {"id": 2, "option1": "Cobalt Aventurine", "price": "2100.00", "available": True}],
             "images": [{"src": "a.jpg", "variant_ids": [1]}, {"src": "b.jpg", "variant_ids": [2]}, {"src": "yellow-side.jpg", "variant_ids": []}, {"src": "back.jpg", "variant_ids": []}]}


def test_photo_price_and_text_show_the_same_version():
    from cadran import checks
    v, images, traits, label = checks.version(BARCHETTA, {"traits": ["aventurine"]})
    assert v["id"] == 2 and [i["src"] for i in images] == ["b.jpg", "back.jpg"] and traits == ["aventurine"] and label == "Cobalt Aventurine"
    assert checks.price(v, (1900.0, "USD"), BARCHETTA["variants"]) == (2100, "USD")
    plain = BARCHETTA | {"variants": BARCHETTA["variants"][:1]}
    assert checks.version(plain, {"traits": ["aventurine"]})[2] == []


def test_price_in_another_currency_is_refused():
    from cadran import checks
    v = [{"price": "1995.00"}, {"price": "1745.00"}]
    assert checks.price(v[0], (2095.0, "USD"), v) is None and checks.price(v[0], None, v) is None


def test_corrections_are_remembered():
    post = texts.write(watch(AUTODROMO), None, {}, {}, CONFIG)
    assert texts.lessons(post, post["slides"], post["legende"]) == {}
    edited = post["legende"].replace(post["slides"][0]["text"], "Celle-là, je la porterais au maquis")
    learnt = texts.lessons(post, post["slides"], edited)
    assert list(learnt.values()) == ["Celle-là, je la porterais au maquis"]
    assert texts.write(watch(AUTODROMO), None, {}, {}, CONFIG, learnt)["slides"][0]["text"] == "Celle-là, je la porterais au maquis"
    slides = [dict(s) for s in post["slides"]]
    slides[3]["text"] = "Moi, je la garde pour les mariages, à 2 000 USD"
    assert list(texts.lessons(post, slides, post["legende"]).values()) == [None]


def test_removing_every_sentence_still_leaves_one():
    everything = {o[-1]: None for group in texts.voice() for o in group}
    assert texts.write(watch(AUTODROMO), None, {}, {}, CONFIG, everything)["slides"][3]["text"]


def test_alert_on_the_third_day(github_repo):
    _, calls = github_repo
    for day in range(1, 5):
        bot.failing(bot.state(), ["Yema"])
        calls.clear()
        bot.alert()
        assert bool(calls) == (day == 3)


ARTICLE = "Tudor presents a new Black Bay in a 37 mm case. The watch costs 4,500 USD and the movement runs for 70 hours. It arrives in stores in January with a steel bracelet and a black dial."


def draft(**changes):
    d = {k: {"titre": "Tudor réduit la taille", "texte": "Un boîtier de 37 mm et 70 heures d’autonomie"} for k in ("couverture", "faits", "detail")}
    return d | {"abidjan": {"titre": "Et chez nous ?", "texte": "Notre avis : à essayer à Abidjan avant de juger"}} | changes


def test_ai_draft_checks():
    from cadran import ia
    assert ia.problems(draft(), ARTICLE) == []
    assert "chiffre" in ia.problems(draft(faits={"titre": "Prix", "texte": "Elle coûte 5 200 USD"}), ARTICLE)[0]
    assert ia.problems(draft(faits={"titre": "Prix", "texte": "Elle coûte 4 500 USD"}), ARTICLE) == []
    assert "nom" in ia.problems(draft(detail={"titre": "Un détail", "texte": "Le cadran rappelle celui de Daytona"}), ARTICLE)[0]
    assert "recopiée" in ia.problems(draft(detail={"titre": "Un détail", "texte": "a new black bay in a 37 mm case"}), ARTICLE)[0]
    assert "avis" in ia.problems(draft(abidjan={"titre": "Et ici", "texte": "La boutique la vend déjà"}), ARTICLE)[0]


def test_ai_trial_only_opens_an_issue(github_repo, monkeypatch):
    from cadran import ia, news
    _, calls = github_repo
    story = {"marque": "Tudor", "articles": [{"titre": "Tudor Black Bay", "lien": "https://a.com/1"}]}
    monkeypatch.setattr(news, "read", lambda *a, **k: ([story], []))
    monkeypatch.setattr(ia, "article", lambda u: ARTICLE * 5)
    monkeypatch.setattr(ia, "ask", lambda s: draft())
    monkeypatch.setattr(notion.Notion, "deliver", lambda *a: pytest.fail("the trial must not send anything"))
    ia.trial()
    assert [(m, p) for m, p, _ in calls] == [("POST", "issues")] and "✅" in calls[0][2]["body"]


def test_workflows_are_valid():
    yaml = pytest.importorskip("yaml")
    files = list((bot.ROOT / ".github").rglob("*.yml"))
    assert len(files) == 4 and all(yaml.safe_load(f.read_text("utf-8")) for f in files)


def test_a_brand_without_reliable_price_does_not_block_the_day(tmp_path, monkeypatch):
    from cadran import news
    for name in ("POSTS", "STATE", "MANUAL"):
        monkeypatch.setattr(bot, name, tmp_path / name)
    variant = {"id": 1, "price": "1900.00", "available": True}

    def candidate(brand, n):
        return {"id": f"{brand}{n}", "marque": brand, "titre": f"Model {n}", "url": f"https://{brand}.com/products/{n}", "specs": specs.extract("x", AUTODROMO), "photos": [], "nouveau": True,
                "description": AUTODROMO, "version": None, "variante": variant, "variantes": [variant]}
    monkeypatch.setattr(news, "read", lambda *a, **k: ([], []))
    monkeypatch.setattr(sources, "collect", lambda *a: ([candidate("bad", n) for n in range(30)] + [candidate("good", 1)], []))
    monkeypatch.setattr(sources, "rates", lambda: {"USD": 1.0, "EUR": 1.16})
    monkeypatch.setattr(sources, "get", lambda u: type("R", (), {"text": "" if "bad" in u else '<meta property="og:price:amount" content="1900"><meta property="og:price:currency" content="USD">'}))
    done = []
    monkeypatch.setattr(bot, "finish", lambda post, *a: done.append(post["marque"]))
    bot.prepare()
    assert done == ["good"]
