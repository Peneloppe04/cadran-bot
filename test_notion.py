"""The delivery to Notion, against a simulated Notion that can fail like the real one."""
import io
from datetime import datetime, timezone

import pytest
from PIL import Image

from cadran import bot, news, notion, render, sources, texts
from tests.test_bot import AUTODROMO, CONFIG, Reply, textured, watch


class Answer(Reply):
    def __init__(self, data, code=200):
        super().__init__(data, code)
        self.headers = {"Retry-After": "7"} if code == 429 else {}


class FakeNotion:
    """`failures` maps "METHOD path-start" to a list of replies to give first."""

    def __init__(self, failures=None):
        self.rows, self.uploads, self.failures = [], {}, failures or {}
        self.columns = {"Titre": {"type": "title"}, "Slides": {"type": "files"}, "Caption": {"type": "rich_text"}, "Source": {"type": "url"}, "Lien du post": {"type": "url"},
                        "Statut": {"type": "select", "select": {"options": [{"name": n} for n in ("Brouillon", "Prêt", "Publié")]}}}

    def request(self, method, url, headers=None, json=None, files=None, timeout=None):
        path = url.split("/v1/")[1]
        assert headers == {"Authorization": "Bearer secret", "Notion-Version": "2026-03-11"}
        for start, replies in self.failures.items():
            if f"{method} {path}".startswith(start) and replies:
                reply = replies.pop(0)
                if reply == "created-then-timeout":
                    self.rows.append(json | {"id": "row1", "url": "u"})
                    raise notion.requests.Timeout()
                return Answer({"code": "x", "message": "raison"}, reply)
        if path == "databases/db":
            return Answer({"data_sources": [{"id": "ds"}]})
        if path == "data_sources/ds":
            return Answer({"properties": self.columns})
        if path == "data_sources/ds/query":
            title, source = json["filter"]["or"]
            return Answer({"results": [r for r in self.rows if r["properties"]["Titre"]["title"][0]["text"]["content"] == title["title"]["equals"]
                                       or r["properties"]["Source"]["url"] == source["url"]["equals"]][:1]})
        if path == "file_uploads":
            key = f"f{len(self.uploads) + 1}"
            self.uploads[key] = None
            return Answer({"id": key, "status": "pending"})
        if path.endswith("/send"):
            self.uploads[path.split("/")[1]] = files["file"][1]
            return Answer({"status": "uploaded"})
        if path == "pages":
            self.rows.append(json | {"id": f"row{len(self.rows) + 1}", "url": "u"})
            return Answer(self.rows[-1])
        return Answer(next(r for r in self.rows if r["id"] == path.split("/")[1]))


@pytest.fixture
def carousel(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTION_TOKEN", "secret")
    monkeypatch.setenv("NOTION_DATABASE_ID", "db")
    monkeypatch.setattr(bot, "POSTS", tmp_path / "posts")
    monkeypatch.setattr(bot, "STATE", tmp_path / "state.json")
    waits = []
    monkeypatch.setattr(notion.Notion.__init__, "__defaults__", (None, None, 5, waits.append))

    def use(fake, name="2026-12-28-a", **changes):
        monkeypatch.setattr(notion.requests, "request", fake.request)
        folder = bot.POSTS / name
        folder.mkdir(parents=True)
        for i in range(1, 5):
            (folder / f"slide-{i}.jpg").write_bytes(f"image {i}".encode())
        post = {"slides": [{"title": "Laurent Ferrier Square Auto Jubilé"}], "legende": "é" * 2100, "url": "https://laurentferrier.ch/x", "images": [f"slide-{i}.jpg" for i in range(1, 5)]}
        bot.save(folder / "post.json", post | changes)
        return folder / "post.json", waits
    return use


def test_one_complete_row(carousel):
    fake = FakeNotion()
    file, _ = carousel(fake)
    bot.deliver()
    row = fake.rows[0]["properties"]
    assert fake.rows[0]["parent"] == {"type": "data_source_id", "data_source_id": "ds"} and len(fake.rows) == 1
    assert [f["name"] for f in row["Slides"]["files"]] == [f"slide-{i}.jpg" for i in range(1, 5)]
    assert [fake.uploads[f["file_upload"]["id"]] for f in row["Slides"]["files"]] == [f"image {i}".encode() for i in range(1, 5)]
    assert row["Statut"] == {"select": {"name": "Prêt"}} and row["Source"]["url"] == "https://laurentferrier.ch/x" and "Lien du post" not in row
    parts = [p["text"]["content"] for p in row["Caption"]["rich_text"]]
    assert "".join(parts) == "é" * 2100 and max(map(len, parts)) <= 2000
    bot.deliver()
    assert len(fake.rows) == 1 and bot.read(file)["notion"] == {"page": "row1", "cree": True}


@pytest.mark.parametrize("change", [{"url": "https://autre.com"}, {"slides": [{"title": "Autre titre"}]}])
def test_same_title_or_same_source_is_skipped(carousel, capsys, change):
    fake = FakeNotion()
    carousel(fake)
    carousel(fake, "2026-12-29-b", **change)
    bot.deliver()
    assert len(fake.rows) == 1 and len(fake.uploads) == 4 and "Skipped, already in Notion" in capsys.readouterr().out


def test_no_carousel_means_no_call(tmp_path, monkeypatch):
    monkeypatch.setattr(bot, "POSTS", tmp_path)
    monkeypatch.setattr(notion.requests, "request", lambda *a, **k: pytest.fail("Notion was called"))
    bot.deliver()


def test_waits_and_retries(carousel):
    fake = FakeNotion({"POST pages": [429, 503], "POST file_uploads/f1/send": [500]})
    _, waits = carousel(fake)
    bot.deliver()
    assert len(fake.rows) == 1 and len(waits) == 3 and max(waits) >= 7


def test_timeout_after_creation_makes_no_duplicate(carousel):
    fake = FakeNotion({"POST pages": ["created-then-timeout"]})
    file, _ = carousel(fake)
    bot.deliver()
    assert len(fake.rows) == 1 and bot.read(file)["notion"]["page"] == "row1"


@pytest.mark.parametrize("failures,expected", [({"GET databases": [404]}, "Connections"), ({"GET databases": [401]}, "NOTION_TOKEN"),
                                               ({"POST pages": [400]}, "raison"), ({"POST pages": [503] * 5}, "Gave up after 5")])
def test_failure_is_loud_and_the_carousel_is_kept(carousel, failures, expected):
    fake = FakeNotion(failures)
    file, _ = carousel(fake)
    with pytest.raises(SystemExit) as e:
        bot.deliver()
    assert expected in str(e.value) and str(e.value).startswith("::error") and fake.rows == [] and "notion" not in bot.read(file)
    bot.deliver()  # the next day
    assert len(fake.rows) == 1


def test_missing_secret_and_changed_column(carousel, monkeypatch):
    fake = FakeNotion()
    carousel(fake)
    del fake.columns["Caption"]
    with pytest.raises(SystemExit, match="Caption"):
        bot.deliver()
    monkeypatch.delenv("NOTION_TOKEN")
    with pytest.raises(SystemExit, match="NOTION_TOKEN"):
        bot.deliver()
    assert fake.uploads == {}


def test_corrections_made_in_notion_are_learnt(carousel):
    fake = FakeNotion()
    post = texts.write(watch(AUTODROMO), None, {}, {}, CONFIG)
    carousel(fake, **{k: post[k] for k in ("slides", "legende", "modeles")})
    bot.deliver()
    final = post["legende"].replace(post["slides"][0]["text"], "Celle-là, je la porterais au maquis")
    fake.rows[0]["properties"]["Caption"] = {"rich_text": [{"plain_text": final}]}
    bot.learn()
    assert bot.state()["corrections"] == {}
    fake.rows[0]["properties"]["Statut"] = {"select": {"name": "Publié"}}
    bot.learn()
    assert list(bot.state()["corrections"].values()) == ["Celle-là, je la porterais au maquis"]


def test_a_whole_day_from_catalogue_to_notion(carousel, tmp_path, monkeypatch):
    fake = FakeNotion()
    monkeypatch.setattr(notion.requests, "request", fake.request)
    monkeypatch.setattr(bot, "MANUAL", tmp_path / "none")
    today = datetime.now(timezone.utc).isoformat()
    product = {"title": "Barchetta", "handle": "b", "body_html": AUTODROMO, "tags": [], "variants": [{"id": 1, "price": "1900.00", "available": True}],
               "published_at": today, "created_at": today, "images": [{"src": f"https://x/{i}.jpg", "width": 1200, "height": 1500} for i in range(4)]}

    class Web(Reply):
        def __init__(self, url):
            super().__init__({"products": [product] if "autodromo" in url else []})
            self.text = '<meta property="og:price:amount" content="1900.00"><meta property="og:price:currency" content="USD">'
            if url.endswith(".jpg"):
                buf = io.BytesIO()
                textured(int(url[-5])).save(buf, "JPEG")
                self.content = buf.getvalue()
    for module in (sources, render):
        monkeypatch.setattr(module, "get", Web)
    monkeypatch.setattr(sources, "rates", lambda: {"USD": 1.0, "EUR": 1.16})
    monkeypatch.setattr(news, "read", lambda *a, **k: ([], []))
    bot.prepare()
    bot.deliver()
    row = fake.rows[0]["properties"]
    caption = row["Caption"]["rich_text"][0]["text"]["content"]
    assert "1\u00a0900 USD, environ 1\u00a0074\u00a0000 FCFA" in caption and "Vu d’Abidjan" in caption and caption.count("#") == 5
    assert row["Titre"]["title"][0]["text"]["content"] == "Autodromo Barchetta" and row["Source"]["url"] == "https://autodromo.com/products/b"
    assert {Image.open(io.BytesIO(v)).size for v in fake.uploads.values()} == {(1080, 1350)} and len(fake.uploads) == 4
    bot.prepare()
    bot.deliver()
    assert len(fake.rows) == 1


def test_file_smaller_than_declared_is_refused(monkeypatch):
    buf = io.BytesIO()
    textured().resize((1000, 1250)).save(buf, "JPEG")
    monkeypatch.setattr(render, "get", lambda u: type("R", (), {"content": buf.getvalue()}))
    with pytest.raises(ValueError, match="1500"):
        render.load("x")


def test_nothing_talks_to_instagram():
    for f in [*bot.ROOT.glob("cadran/*.py"), *(bot.ROOT / ".github").rglob("*.yml"), bot.ROOT / "requirements.txt"]:
        assert not [w for w in ("instagram", "ig_token", "graph.") if w in f.read_text("utf-8").lower()], f
