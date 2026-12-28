"""CADRAN bot.  python -m cadran.bot prepare | deliver | learn | watch | write | alert"""
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import checks, news, render, sources, texts
from .notion import Notion, NotionError

ROOT = Path(__file__).resolve().parent.parent
POSTS, MANUAL, STATE = ROOT / "posts", ROOT / "manuels", ROOT / "state.json"
SLIDES, HASHTAGS = 4, (5, 8)


def read(path, default=None):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")


def state():
    return {"vus": {}, "marques": {}, "phrases": {}, "corrections": {}, "pannes": {}} | (read(STATE) or {})


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:70]


def check(post):
    """Last control before drawing: 4 slides and a caption that can be published as it is."""
    tags = len(re.findall(r"(?<!\w)#\w+", post["legende"]))
    if len(post["slides"]) != SLIDES:
        raise ValueError(f"{len(post['slides'])} slides au lieu de {SLIDES}")
    if not HASHTAGS[0] <= tags <= HASHTAGS[1]:
        raise ValueError(f"{tags} hashtags au lieu de {HASHTAGS[0]} à {HASHTAGS[1]}")
    if len(post["legende"]) > 2200 or "Abidjan" not in post["legende"]:
        raise ValueError("légende trop longue ou sans angle ouest-africain")
    if not post.get("url", "").startswith("http"):
        raise ValueError("source manquante")


def finish(post, folder, st, config, now):
    check(post)
    names = render.render(post, folder, config["media"])
    save(folder / "post.json", post | {"images": names})
    st["vus"][post["id"]] = now.date().isoformat()
    st["marques"][post["marque"]] = now.isoformat()
    for p in post.get("phrases", []):
        st["phrases"][p] = st["phrases"].get(p, 0) + 1
    save(STATE, st)
    print(f"Carousel ready: {folder.name}")


def failing(st, names):
    """Count consecutive days a site has been unreachable; the third day opens an alert."""
    st["pannes"] = {n: st["pannes"].get(n, 0) + 1 for n in names}
    save(STATE, st)


def alert():
    """One issue when brand sites have been unreachable for 3 days in a row."""
    down = sorted(n for n, days in state()["pannes"].items() if days == 3)
    if down:
        github("POST", "issues", title="Sites injoignables depuis 3 jours", body=f"{people(read(ROOT / 'config.json'))} {', '.join(down)}. Le bot continue avec les autres. Vérifiez l’adresse dans `config.json`.")


def prepare():
    config, st, now = read(ROOT / "config.json"), state(), datetime.now(timezone.utc)
    for f in sorted(MANUAL.glob("*.json")):  # posts you wrote yourself go first
        post = read(f)
        post["id"] = f"manuel/{f.stem}"
        if post["id"] not in st["vus"]:
            return finish(post, POSTS / f"{now:%Y-%m-%d}-{slug(f.stem)}", st, config, now)
    stories, _ = news.read(config, now)
    found, errors = sources.collect(config, st, now, news.buzz(stories))
    print(f"{sum(w['nouveau'] for w in found)} new watches with enough facts and photos." + (f" Unreachable: {', '.join(errors)}" if errors else ""))
    failing(st, [e.split(":")[0] for e in errors])
    rates = sources.rates() if found else {}
    no_price, tries = set(), 0
    for w in found:
        if w["marque"] in no_price or tries >= 20:
            continue
        tries += 1
        folder = POSTS / f"{now:%Y-%m-%d}-{slug(w['marque'] + ' ' + w['titre'])}"
        try:
            page = sources.get(w["url"]).text
            confirmed, removed = checks.compare(w, page)
            price = checks.price(w["variante"], sources.page_price(page), w["variantes"])
            if not price or price[1] not in rates:
                no_price.add(w["marque"])  # usually the whole site: do not spend the day's tries on it
                raise ValueError("price missing or different between the page and the catalogue")
            if price[0] * rates[price[1]] < config["prix_minimum_usd"]:
                raise ValueError("price below the minimum")
            if len([k for k in w["specs"] if k != "traits"]) < 3:
                raise ValueError(f"not enough reliable facts, contradictions: {', '.join(removed)}")
            post = texts.write(w, price, rates, st["phrases"], config, st["corrections"]) | {"photos": w["photos"]}
            post["controle"] = {"confirmes": ["prix", *confirmed], "une_source": [k for k in w["specs"] if k != "traits" and k not in confirmed], "retires": removed}
            return finish(post, folder, st, config, now)
        except (requests.RequestException, OSError, ValueError) as e:
            shutil.rmtree(folder, ignore_errors=True)  # never leave half a carousel behind
            print(f"Skipped {w['titre']}: {e}")
    print("No watch worth posting today: nothing will be sent to Notion.")


def deliver():
    """Send every carousel not yet in Notion. One that failed yesterday is sent again today: none is lost."""
    waiting = [f for f in sorted(POSTS.glob("*/post.json")) if "notion" not in read(f)]
    if not waiting:
        print("No new carousel: Notion was not touched.")
        return
    try:
        notion = Notion()
        for f in waiting:
            post = read(f)
            title = post["slides"][0]["title"]
            row, created = notion.deliver(title, post["legende"], post["url"], [f.parent / n for n in post["images"]])
            save(f, post | {"notion": {"page": row["id"], "cree": created}})
            print(f"{'Sent to Notion' if created else 'Skipped, already in Notion (same Titre or Source)'}: {title} {row.get('url', '')}")
    except NotionError as e:
        raise SystemExit(f"::error title=Notion delivery failed::{e}")


def learn():
    """Remember the comments you corrected in Notion before Muse published them. Never blocks the day's run."""
    st = state()
    try:
        notion = Notion()
        for f in sorted(POSTS.glob("*/post.json"))[-15:]:
            post = read(f)
            if not post.get("notion", {}).get("cree") or "relu" in post["notion"]:
                continue
            caption = notion.published_caption(post["notion"]["page"])
            if caption is not None:
                st["corrections"].update(texts.lessons(post, post["slides"], caption))
                post["notion"]["relu"] = True
                save(f, post)
    except NotionError as e:
        print(f"Corrections not read today: {e}")
    save(STATE, st)


# --- GitHub: daily news digest, form and alerts ----------------------------------------------------------------

def github(method, path, **body):
    r = requests.request(method, f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}", timeout=60, json=body or None,
                         headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    if not r.ok and r.status_code not in (404, 422):
        raise SystemExit(f"GitHub refused {method} {path}: HTTP {r.status_code}")
    return r.json() if r.content else {}


def people(config):
    return " ".join(f"@{x}" for x in [os.environ["GITHUB_REPOSITORY"].split("/")[0], *config["prevenir"]])


def watch():
    """One issue a day with what the watch sites are talking about, each with a link to write a post."""
    config, now = read(ROOT / "config.json"), datetime.now(timezone.utc)
    stories, errors = news.read(config, now)
    github("POST", "labels", name="ecrire", color="C8A96A")
    if stories:
        body = news.digest(stories, errors, os.environ["GITHUB_REPOSITORY"], people(config))
        issue = github("POST", "issues", title=f"Veille du {now:%d/%m/%Y}", body=body)
        for old in github("GET", "issues?state=open&creator=github-actions[bot]&per_page=50"):
            if old["title"].startswith("Veille du") and old["number"] != issue["number"]:
                github("PATCH", f"issues/{old['number']}", state="closed")


def write(number):
    """Turn a filled form into slides. The workflow only calls this for people with write access."""
    config, st, now = read(ROOT / "config.json"), state(), datetime.now(timezone.utc)
    try:
        post = news.from_form(github("GET", f"issues/{number}")["body"], config, sources.rates())
        post["id"] = f"formulaire/{number}"
        finish(post, POSTS / f"{now:%Y-%m-%d}-{number}-{slug(post['slides'][0]['title'])}", st, config, now)
    except (ValueError, OSError, requests.RequestException) as e:
        github("POST", f"issues/{number}/comments", body=f"Je n’ai pas pu préparer ce post : {e}. Modifiez le formulaire ci-dessus, puis remettez l’étiquette `ecrire`.")
        github("DELETE", f"issues/{number}/labels/ecrire")
        raise SystemExit(1)


def main():
    commands = {"prepare": prepare, "deliver": deliver, "learn": learn, "watch": watch, "write": write, "alert": alert}
    if len(sys.argv) < 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]](*([int(os.environ["ISSUE"])] if sys.argv[1] == "write" else []))


if __name__ == "__main__":
    main()
