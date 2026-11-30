"""Petite base SQLite locale : sauvegardes, propositions, suivi de positions, historique des scores."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "seo_local.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS backups (id INTEGER PRIMARY KEY, product_id INTEGER, product_name TEXT,
    date TEXT, data TEXT, note TEXT, restored INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY, product_id INTEGER, product_name TEXT,
    keyword TEXT, date TEXT, data TEXT, status TEXT DEFAULT 'en attente');
CREATE TABLE IF NOT EXISTS tracked (id INTEGER PRIMARY KEY, keyword TEXT, url TEXT, product_id INTEGER,
    UNIQUE(keyword, url));
CREATE TABLE IF NOT EXISTS positions (id INTEGER PRIMARY KEY, tracked_id INTEGER, date TEXT,
    position INTEGER, found_url TEXT, engine TEXT);
CREATE TABLE IF NOT EXISTS scores (id INTEGER PRIMARY KEY, product_id INTEGER, date TEXT, score INTEGER);
"""


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(PATH)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------- sauvegardes
def add_backup(pid: int, name: str, data: dict, note: str) -> int:
    with conn() as c:
        return c.execute("INSERT INTO backups(product_id, product_name, date, data, note) VALUES (?,?,?,?,?)",
                         (pid, name, now(), json.dumps(data, ensure_ascii=False), note)).lastrowid


def backups(pid: int | None = None) -> list[dict]:
    with conn() as c:
        q = "SELECT id, product_id, product_name, date, note, restored FROM backups"
        rows = c.execute(q + (" WHERE product_id=?" if pid else "") + " ORDER BY id DESC LIMIT 300",
                         (pid,) if pid else ()).fetchall()
    return [dict(r) for r in rows]


def get_backup(bid: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM backups WHERE id=?", (bid,)).fetchone()
    return {**dict(r), "data": json.loads(r["data"])} if r else None


def mark_restored(bid: int):
    with conn() as c:
        c.execute("UPDATE backups SET restored=1 WHERE id=?", (bid,))


# ---------- propositions (textes générés en attente de validation)
def add_proposal(pid: int, name: str, keyword: str, data: dict) -> int:
    with conn() as c:
        c.execute("UPDATE proposals SET status='remplacée' WHERE product_id=? AND status='en attente'", (pid,))
        return c.execute("INSERT INTO proposals(product_id, product_name, keyword, date, data) VALUES (?,?,?,?,?)",
                         (pid, name, keyword, now(), json.dumps(data, ensure_ascii=False))).lastrowid


def proposals(status: str | None = None) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT id, product_id, product_name, keyword, date, status FROM proposals"
                         + (" WHERE status=?" if status else "") + " ORDER BY id DESC LIMIT 300",
                         (status,) if status else ()).fetchall()
    return [dict(r) for r in rows]


def get_proposal(prop_id: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM proposals WHERE id=?", (prop_id,)).fetchone()
    return {**dict(r), "data": json.loads(r["data"])} if r else None


def set_proposal_status(prop_id: int, status: str):
    with conn() as c:
        c.execute("UPDATE proposals SET status=? WHERE id=?", (status, prop_id))


# ---------- suivi de positions
def track(keyword: str, url: str, product_id: int | None = None) -> None:
    keyword = keyword.strip().lower()
    if not keyword or not url:
        return
    with conn() as c:
        c.execute("INSERT OR IGNORE INTO tracked(keyword, url, product_id) VALUES (?,?,?)", (keyword, url, product_id))


def untrack(tid: int):
    with conn() as c:
        c.execute("DELETE FROM positions WHERE tracked_id=?", (tid,))
        c.execute("DELETE FROM tracked WHERE id=?", (tid,))


def tracked() -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM tracked ORDER BY keyword").fetchall()
        out = []
        for r in rows:
            hist = c.execute("SELECT date, position, found_url FROM positions WHERE tracked_id=? "
                             "ORDER BY id DESC LIMIT 10", (r["id"],)).fetchall()
            out.append({**dict(r), "history": [dict(h) for h in hist]})
    return out


def add_position(tid: int, position: int | None, found_url: str, engine: str):
    with conn() as c:
        c.execute("INSERT INTO positions(tracked_id, date, position, found_url, engine) VALUES (?,?,?,?,?)",
                  (tid, now(), position, found_url, engine))


# ---------- historique des scores
def add_scores(scores: dict[int, int]):
    with conn() as c:
        d = now()
        c.executemany("INSERT INTO scores(product_id, date, score) VALUES (?,?,?)",
                      [(pid, d, s) for pid, s in scores.items()])


def previous_scores() -> dict[int, int]:
    """Score de l'audit précédent (pour afficher la progression)."""
    with conn() as c:
        dates = [r[0] for r in c.execute("SELECT DISTINCT date FROM scores ORDER BY date DESC LIMIT 2")]
        if len(dates) < 2:
            return {}
        return {r["product_id"]: r["score"] for r in
                c.execute("SELECT product_id, score FROM scores WHERE date=?", (dates[1],))}
