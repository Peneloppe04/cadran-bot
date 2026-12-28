"""Deliver a finished carousel to the Notion database "CADRAN — à publier". Notion-Version 2026-03-11.

Needs NOTION_TOKEN and NOTION_DATABASE_ID. Any failure raises NotionError: the run must stop loudly."""
import os
import random
import time
import unicodedata

import requests

API, VERSION = "https://api.notion.com/v1", "2026-03-11"
NEEDED = {"Titre": "title", "Slides": "files", "Caption": "rich_text", "Statut": "select", "Source": "url"}
READY = "Prêt"
TRANSIENT = {429, 500, 502, 503, 504, 529}


class NotionError(Exception):
    pass


def _explain(r):
    try:
        body = r.json()
        text = f"HTTP {r.status_code} {body.get('code', '')}: {body.get('message', '')}"
    except ValueError:
        text = f"HTTP {r.status_code}"
    if r.status_code == 401:
        text += " -> the NOTION_TOKEN secret is wrong or was revoked."
    elif r.status_code == 404:
        text += ' -> open the "CADRAN — à publier" database in Notion, ••• > Connections, and add the integration. Then check NOTION_DATABASE_ID.'
    elif r.status_code == 403:
        text += " -> the integration needs the Read content, Insert content and Update content capabilities."
    return text


class Notion:
    def __init__(self, token=None, database=None, tries=5, sleep=time.sleep):
        self.token, self.database = token or os.environ.get("NOTION_TOKEN"), database or os.environ.get("NOTION_DATABASE_ID")
        missing = [n for n, v in (("NOTION_TOKEN", self.token), ("NOTION_DATABASE_ID", self.database)) if not v]
        if missing:
            raise NotionError(f"missing GitHub secret: {', '.join(missing)}")
        self.tries, self.sleep, self.source = tries, sleep, None

    def call(self, method, path, before_retry=None, **kw):
        """One request, tried again on 429, 5xx and network errors. before_retry may return a result to use instead."""
        for attempt in range(1, self.tries + 1):
            wait = min(60, 2 ** attempt) + random.random()
            try:
                r = requests.request(method, f"{API}/{path}", timeout=60, headers={"Authorization": f"Bearer {self.token}", "Notion-Version": VERSION}, **kw)
                if r.ok:
                    return r.json()
                problem = _explain(r)
                if r.status_code not in TRANSIENT:
                    raise NotionError(f"{method} {path}: {problem}")
                after = r.headers.get("Retry-After", "")
                wait = min(300, max(wait, int(after))) if after.isdigit() else wait
            except requests.RequestException as e:
                problem = f"network error ({type(e).__name__})"
            if attempt == self.tries:
                break
            print(f"Notion {method} {path}: {problem}. Attempt {attempt}/{self.tries}, waiting {wait:.0f} s.")
            self.sleep(wait)
            done = before_retry() if before_retry else None
            if done:
                return done
        raise NotionError(f"{method} {path}: {problem}. Gave up after {self.tries} attempts.")

    def connect(self):
        """Find the table inside the database and check its columns before anything is sent."""
        if self.source:
            return self.source
        tables = self.call("GET", f"databases/{self.database}").get("data_sources", [])
        if not tables:
            raise NotionError("the database contains no table")
        table = self.call("GET", f"data_sources/{tables[0]['id']}")
        columns = {unicodedata.normalize("NFC", k): v for k, v in table["properties"].items()}
        wrong = [f'"{n}" ({t})' for n, t in NEEDED.items() if columns.get(n, {}).get("type") != t]
        if wrong:
            raise NotionError(f"missing or changed columns in Notion: {', '.join(wrong)}")
        if READY not in {unicodedata.normalize("NFC", o["name"]) for o in columns["Statut"]["select"]["options"]}:
            raise NotionError(f'the "Statut" column has no "{READY}" option')
        self.source = tables[0]["id"]
        return self.source

    def find(self, title, url):
        """The existing row with the same Titre or the same Source, or None."""
        rows = self.call("POST", f"data_sources/{self.connect()}/query", json={
            "filter": {"or": [{"property": "Titre", "title": {"equals": title}}, {"property": "Source", "url": {"equals": url}}]}, "page_size": 1})
        return rows["results"][0] if rows["results"] else None

    def upload(self, path):
        """Create a file upload, then send the bytes. A failed send starts again with a new upload."""
        data = path.read_bytes()
        for attempt in (1, 2, 3):
            created = self.call("POST", "file_uploads", json={"filename": path.name, "content_type": "image/jpeg"})
            try:
                sent = Notion.call(self, "POST", f"file_uploads/{created['id']}/send", files={"file": (path.name, data, "image/jpeg")})
            except NotionError as e:
                if attempt == 3 or "HTTP 401" in str(e) or "HTTP 403" in str(e):
                    raise
                print(f"{path.name}: {e} Starting this upload again.")
                continue
            if sent.get("status") != "uploaded":
                raise NotionError(f"{path.name}: unexpected upload status {sent.get('status')}")
            return created["id"]

    def deliver(self, title, caption, url, images):
        """(row, created). Nothing is created when the row already exists."""
        existing = self.find(title, url)
        if existing:
            return existing, False
        ids = [(p.name, self.upload(p)) for p in images]
        page = {
            "parent": {"type": "data_source_id", "data_source_id": self.source},
            "properties": {
                "Titre": {"title": [{"type": "text", "text": {"content": title}}]},
                "Slides": {"files": [{"type": "file_upload", "name": n, "file_upload": {"id": i}} for n, i in ids]},
                "Caption": {"rich_text": [{"type": "text", "text": {"content": caption[k:k + 1900]}} for k in range(0, len(caption), 1900)]},
                "Statut": {"select": {"name": READY}},
                "Source": {"url": url},
            },
        }
        # After a timeout the row may exist already: look before trying again, so it is never created twice.
        return self.call("POST", "pages", json=page, before_retry=lambda: self.find(title, url)), True

    def published_caption(self, page_id):
        """The final caption once Muse has published the row, else None."""
        p = self.call("GET", f"pages/{page_id}")["properties"]
        if ((p.get("Statut") or {}).get("select") or {}).get("name") != "Publié":
            return None
        return "".join(t.get("plain_text", "") for t in p["Caption"]["rich_text"])
