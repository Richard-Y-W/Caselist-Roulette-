import hashlib
import json
import os
import re
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


def default_home():
    if os.environ.get("ROULETTE_DATA_DIR"):
        return Path(os.environ["ROULETTE_DATA_DIR"]).expanduser().resolve()
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CaselistRoulette"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/CaselistRoulette"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "caselist-roulette"


class Store:
    def __init__(self, home=None):
        self.home = Path(home or default_home())
        self.home.mkdir(parents=True, exist_ok=True)
        for name in ("originals", "exports"):
            (self.home / name).mkdir(exist_ok=True)
        self.path = self.home / "library.sqlite3"
        with self.db() as c:
            c.executescript("""
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS documents(
                id TEXT PRIMARY KEY, name TEXT NOT NULL, hash TEXT UNIQUE NOT NULL,
                filename TEXT NOT NULL, source TEXT NOT NULL, source_url TEXT NOT NULL,
                created TEXT NOT NULL, warning TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS cards(
                id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
                title TEXT NOT NULL, citation TEXT NOT NULL, text TEXT NOT NULL,
                paragraphs TEXT NOT NULL, tags TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
                ordinal INTEGER NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0);
              CREATE VIRTUAL TABLE IF NOT EXISTS cards_fts USING fts5(
                title,citation,text,tags,content='cards',content_rowid='rowid',tokenize='unicode61');
              CREATE TRIGGER IF NOT EXISTS cards_ai AFTER INSERT ON cards BEGIN
                INSERT INTO cards_fts(rowid,title,citation,text,tags)
                VALUES(new.rowid,new.title,new.citation,new.text,new.tags); END;
              CREATE TRIGGER IF NOT EXISTS cards_ad AFTER DELETE ON cards BEGIN
                INSERT INTO cards_fts(cards_fts,rowid,title,citation,text,tags)
                VALUES('delete',old.rowid,old.title,old.citation,old.text,old.tags); END;
              CREATE TRIGGER IF NOT EXISTS cards_au AFTER UPDATE ON cards BEGIN
                INSERT INTO cards_fts(cards_fts,rowid,title,citation,text,tags)
                VALUES('delete',old.rowid,old.title,old.citation,old.text,old.tags);
                INSERT INTO cards_fts(rowid,title,citation,text,tags)
                VALUES(new.rowid,new.title,new.citation,new.text,new.tags); END;
              CREATE TABLE IF NOT EXISTS blocks(id TEXT PRIMARY KEY,title TEXT NOT NULL,
                target TEXT NOT NULL,items TEXT NOT NULL,updated TEXT NOT NULL);
            """)
            if "source_documents" not in {r[1] for r in c.execute("PRAGMA table_info(blocks)")}:
                c.execute("ALTER TABLE blocks ADD COLUMN source_documents TEXT NOT NULL DEFAULT '[]'")

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        finally:
            c.close()

    def get_setting(self, key, default=""):
        with self.db() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key, value):
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, value))

    def stats(self):
        with self.db() as c:
            return {t: c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                    for t in ("documents", "cards", "blocks")}

    def add_document(self, name, data, cards, warning="", source="upload", source_url=""):
        digest = hashlib.sha256(data).hexdigest()
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            existing = c.execute("SELECT id FROM documents WHERE hash=?", (digest,)).fetchone()
            if existing:
                return {"id": existing[0], "duplicate": True, "cards": c.execute(
                    "SELECT count(*) FROM cards WHERE document_id=?", (existing[0],)).fetchone()[0]}
            doc_id = uid()
            filename = digest + Path(name).suffix.lower()
            (self.home / "originals" / filename).write_bytes(data)
            c.execute("INSERT INTO documents VALUES(?,?,?,?,?,?,?,?)",
                      (doc_id, name, digest, filename, source, source_url, now(), warning))
            for index, card in enumerate(cards):
                c.execute("INSERT INTO cards(id,document_id,title,citation,text,paragraphs,ordinal) VALUES(?,?,?,?,?,?,?)",
                          (uid(), doc_id, card["title"], card["citation"], card["text"],
                           json.dumps(card["paragraphs"], ensure_ascii=False), index))
        return {"id": doc_id, "duplicate": False, "cards": len(cards), "warning": warning}

    def documents(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("""SELECT d.*,count(c.id) AS cards FROM documents d
                LEFT JOIN cards c ON c.document_id=d.id GROUP BY d.id ORDER BY d.created DESC""")]

    def document(self, doc_id):
        with self.db() as c:
            r = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return dict(r) if r else None

    def search(self, query="", tag="", document_id="", offset=0, limit=40, document_ids=None, exclude_document_ids=()):
        args, clauses = [], []
        join, order = "", "d.created DESC,c.ordinal"
        # Treat syntax as text; quoted phrases remain phrases. No raw FTS operators.
        tokens = re.findall(r'"([^"\n]+)"|(\w[\w-]*)', query, re.UNICODE)[:32]
        terms = [a or b for a, b in tokens]
        if terms:
            join = "JOIN cards_fts ON cards_fts.rowid=c.rowid"
            clauses.append("cards_fts MATCH ?")
            args.append(" OR ".join('"' + t.replace('"', '""') + '"' for t in terms))
            order = "bm25(cards_fts,5,2,1,2),c.ordinal"
        if tag:
            clauses.append("(',' || lower(c.tags) || ',') LIKE ? ESCAPE '\\'")
            safe = tag.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            args.append("%," + safe + ",%")
        if document_id:
            clauses.append("c.document_id=?")
            args.append(document_id)
        if document_ids is not None:
            ids = list(dict.fromkeys(document_ids))
            if len(ids) > 1000:
                raise ValueError("Search at most 1,000 source documents at a time.")
            clauses.append("c.document_id IN (" + ",".join("?" for _ in ids) + ")" if ids else "0=1")
            args.extend(ids)
        if exclude_document_ids:
            ids = list(dict.fromkeys(exclude_document_ids))
            if len(ids) > 1000:
                raise ValueError("Exclude at most 1,000 source documents at a time.")
            clauses.append("c.document_id NOT IN (" + ",".join("?" for _ in ids) + ")")
            args.extend(ids)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        base = f"FROM cards c JOIN documents d ON d.id=c.document_id {join}{where}"
        with self.db() as c:
            total = c.execute("SELECT count(*) " + base, args).fetchone()[0]
            rows = c.execute("SELECT c.*,d.name AS document_name,d.source_url,d.warning " + base +
                             f" ORDER BY {order} LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        return {"total": total, "cards": [self.decode_card(r) for r in rows]}

    @staticmethod
    def decode_card(row):
        card = dict(row)
        card["paragraphs"] = json.loads(card["paragraphs"])
        return card

    def card(self, card_id):
        with self.db() as c:
            r = c.execute("""SELECT c.*,d.name AS document_name,d.source_url,d.warning
                FROM cards c JOIN documents d ON d.id=c.document_id WHERE c.id=?""", (card_id,)).fetchone()
        return self.decode_card(r) if r else None

    def update_card(self, card_id, title, citation, tags, notes, reviewed):
        with self.db() as c:
            c.execute("UPDATE cards SET title=?,citation=?,tags=?,notes=?,reviewed=? WHERE id=?",
                      (title, citation, tags, notes, int(reviewed), card_id))

    def save_block(self, block):
        with self.db() as c:
            c.execute("INSERT OR REPLACE INTO blocks(id,title,target,items,updated,source_documents) VALUES(?,?,?,?,?,?)", (block["id"], block["title"],
                      block["target"], json.dumps(block["items"], ensure_ascii=False), now(), json.dumps(block.get("source_documents", []))))
        return self.block(block["id"])

    def block(self, block_id):
        with self.db() as c:
            r = c.execute("SELECT * FROM blocks WHERE id=?", (block_id,)).fetchone()
        if not r:
            return None
        result = dict(r)
        result["items"] = json.loads(result["items"])
        result["source_documents"] = json.loads(result["source_documents"])
        return result

    def blocks(self):
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT id,title,target,updated FROM blocks ORDER BY updated DESC")]
