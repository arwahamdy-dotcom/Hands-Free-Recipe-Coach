"""
db.py - the SQLite database of the Hands-Free Recipe Coach (standard library only).

One file, integration/data/recipe_coach.db (override with the RECIPE_COACH_DB environment variable).
It is shared by two processes: the hub (profiles) and the camera worker (faces, action log), so every
call opens its own short connection (WAL mode, 5 s busy timeout).

Tables
    users             one row per cook: name, level, first-visit flag, preferred meal categories
    face_templates    face embeddings (128 numbers each, NOT photos) used by face_id.py
    profile_state     what the cook left behind: saved recipe ids, history, where cooking stopped
    action_events     every $1 action result (accepted or rejected) - the evidence for the experiments
    action_templates  optional recorded $1 templates per user (the app falls back to built-in ones)

Recipes are stored by their recipe ID (a string such as "13"), never by position in the page's list,
because the page's list grows in the order recipes are opened and changes between sessions.

    python db.py list                 show users and how many face samples each has
    python db.py forget-face NAME     delete the stored face data of one user (the profile stays)
    python db.py delete-user NAME     delete a user with all their data
    python db.py actions              summary of logged actions
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import numpy as np

DB_PATH = Path(os.environ.get("RECIPE_COACH_DB") or Path(__file__).resolve().parent / "data" / "recipe_coach.db")

NAME_RE = re.compile(r"[\w\- ]{1,30}")
MAX_SAVED, MAX_HISTORY = 300, 500
MAX_ID_LEN = 12

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    level TEXT NOT NULL DEFAULT 'New cook',
    first_visit INTEGER NOT NULL DEFAULT 1,
    prefs TEXT NOT NULL DEFAULT '[]',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS face_templates(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model TEXT NOT NULL,
    dim INTEGER NOT NULL,
    embedding BLOB NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_face_user ON face_templates(user_id);
CREATE TABLE IF NOT EXISTS profile_state(
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    saved TEXT NOT NULL DEFAULT '[]',
    history TEXT NOT NULL DEFAULT '[]',
    resume TEXT,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS action_events(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    source TEXT NOT NULL,
    shape TEXT,
    action TEXT,
    score REAL,
    accepted INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS action_templates(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    points TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""

# The three demo profiles that were hard-coded in index.html, converted from page positions to recipe ids
# (the first six positions of the page's list are always these built-in recipes).
BUILT_IN_IDS = ["9", "13", "5", "3", "10", "11"]
DEMO_PROFILES = {
    "Salma": dict(level="Cook", first=False, prefs=["Dinner", "Soup"], saved=["13", "5"],
                  hist=[["13", "👍"], ["5", "👍"], ["10", "Not now"]], resume={"id": "13", "step": 2}),
    "Omar": dict(level="Beginner", first=True, prefs=["Breakfast", "Lunch"], saved=["3", "5"], hist=[], resume=None),
    "Mariam": dict(level="Expert", first=False, prefs=["Dessert"], saved=["3"], hist=[["3", "👍"]], resume=None),
}


def clean_name(name) -> str | None:
    """A valid user name or None. Letters (any language), digits, space, - and _; 1 to 30 characters."""
    if not isinstance(name, str):
        return None
    name = " ".join(name.split())
    if not NAME_RE.fullmatch(name) or name.lower() == "guest":
        return None
    return name[0].upper() + name[1:]


def _clean_ids(values, limit):
    out = []
    for v in values if isinstance(values, list) else []:
        v = str(v)
        if v.isascii() and v.isdigit() and len(v) <= MAX_ID_LEN and v not in out:
            out.append(v)
    return out[:limit]


def _clean_history(values):
    out = []
    for h in values if isinstance(values, list) else []:
        if isinstance(h, (list, tuple)) and len(h) == 2:
            rid, rating = str(h[0]), str(h[1])[:20]
            if rid.isascii() and rid.isdigit() and len(rid) <= MAX_ID_LEN:
                out.append([rid, rating])
    return out[:MAX_HISTORY]


def _clean_resume(value):
    if isinstance(value, dict):
        rid, step = str(value.get("id", "")), value.get("step")
        if rid.isascii() and rid.isdigit() and len(rid) <= MAX_ID_LEN and isinstance(step, int) \
                and not isinstance(step, bool) and 0 <= step < 500:
            return {"id": rid, "step": step}
    return None


class Database:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else DB_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path, timeout=5.0)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA foreign_keys = ON")
            c.execute("PRAGMA journal_mode = WAL")
            yield c
            c.commit()
        finally:
            c.close()

    # ------------------------------------------------------------------ users and profiles
    def ensure_user(self, name, level="New cook", prefs=None, first=True) -> int | None:
        """Id of the user, creating the user (with an empty profile) if it does not exist yet."""
        name = clean_name(name)
        if name is None:
            return None
        with self.conn() as c:
            row = c.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
            if row:
                return row["id"]
            cur = c.execute("INSERT INTO users(name, level, first_visit, prefs, created_at) VALUES(?,?,?,?,?)",
                            (name, level, int(first), json.dumps(prefs or []), time.time()))
            c.execute("INSERT INTO profile_state(user_id, updated_at) VALUES(?,?)", (cur.lastrowid, time.time()))
            return cur.lastrowid

    def user_id(self, name) -> int | None:
        name = clean_name(name)
        if name is None:
            return None
        with self.conn() as c:
            row = c.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
        return row["id"] if row else None

    def user_name(self, name) -> str | None:
        """The name as stored (original capitalisation), or None."""
        name = clean_name(name)
        if name is None:
            return None
        with self.conn() as c:
            row = c.execute("SELECT name FROM users WHERE name = ?", (name,)).fetchone()
        return row["name"] if row else None

    def save_profile(self, name, saved=None, history=None, resume=None, first=None, create=True) -> bool:
        """Store what the page sends. Everything is validated; unknown names are created (create=True)."""
        uid = self.ensure_user(name) if create else self.user_id(name)
        if uid is None:
            return False
        with self.conn() as c:
            c.execute("UPDATE profile_state SET saved=?, history=?, resume=?, updated_at=? WHERE user_id=?",
                      (json.dumps(_clean_ids(saved, MAX_SAVED)), json.dumps(_clean_history(history)),
                       json.dumps(_clean_resume(resume)), time.time(), uid))
            if isinstance(first, bool):
                c.execute("UPDATE users SET first_visit=? WHERE id=?", (int(first), uid))
        return True

    def all_profiles(self) -> dict:
        with self.conn() as c:
            rows = c.execute("SELECT u.name, u.level, u.first_visit, u.prefs, s.saved, s.history, s.resume "
                             "FROM users u LEFT JOIN profile_state s ON s.user_id = u.id ORDER BY u.id").fetchall()
        out = {}
        for r in rows:
            out[r["name"]] = {"level": r["level"], "first": bool(r["first_visit"]),
                              "pref": json.loads(r["prefs"] or "[]"),
                              "saved": json.loads(r["saved"] or "[]"), "hist": json.loads(r["history"] or "[]"),
                              "resume": json.loads(r["resume"]) if r["resume"] else None}
        return out

    def seed_demo_profiles(self) -> bool:
        """Create the three demo profiles the page always had, but only into an empty database."""
        with self.conn() as c:
            if c.execute("SELECT COUNT(*) FROM users").fetchone()[0]:
                return False
        for name, p in DEMO_PROFILES.items():
            self.ensure_user(name, p["level"], p["prefs"], p["first"])
            self.save_profile(name, p["saved"], p["hist"], p["resume"], p["first"])
        return True

    def delete_user(self, name) -> bool:
        uid = self.user_id(name)
        if uid is None:
            return False
        with self.conn() as c:
            c.execute("DELETE FROM users WHERE id=?", (uid,))
        return True

    # ------------------------------------------------------------------ face templates
    def add_face_templates(self, name, embeddings, model: str) -> int:
        """Store embeddings (n x d array) for a user, creating the user if needed. Returns how many were stored."""
        uid = self.ensure_user(name)
        arr = np.asarray(embeddings, dtype=np.float32)
        if uid is None or arr.ndim != 2 or not len(arr) or not np.isfinite(arr).all():
            return 0
        with self.conn() as c:
            c.executemany("INSERT INTO face_templates(user_id, model, dim, embedding, created_at) VALUES(?,?,?,?,?)",
                          [(uid, model, arr.shape[1], row.tobytes(), time.time()) for row in arr])
        return len(arr)

    def face_templates(self, model: str) -> dict:
        """{user name: array (n x d)} for one embedding model. Samples of other models are ignored."""
        with self.conn() as c:
            rows = c.execute("SELECT u.name, f.dim, f.embedding FROM face_templates f JOIN users u ON u.id = f.user_id "
                             "WHERE f.model = ? ORDER BY f.id", (model,)).fetchall()
        grouped: dict[str, list] = {}
        for r in rows:
            grouped.setdefault(r["name"], []).append(np.frombuffer(r["embedding"], dtype=np.float32, count=r["dim"]))
        return {k: np.vstack(v) for k, v in grouped.items()}

    def delete_face_templates(self, name) -> int:
        uid = self.user_id(name)
        if uid is None:
            return 0
        with self.conn() as c:
            return c.execute("DELETE FROM face_templates WHERE user_id=?", (uid,)).rowcount

    def replace_face_templates(self, name, embeddings, model: str) -> int:
        """Re-registering a face replaces the old samples instead of piling up."""
        self.delete_face_templates(name)
        return self.add_face_templates(name, embeddings, model)

    # ------------------------------------------------------------------ action log and templates
    def log_action(self, user, source, shape, action, score, accepted) -> None:
        uid = self.user_id(user) if user else None
        with self.conn() as c:
            c.execute("INSERT INTO action_events(ts, user_id, source, shape, action, score, accepted) VALUES(?,?,?,?,?,?,?)",
                      (time.time(), uid, str(source), shape, action, None if score is None else float(score), int(bool(accepted))))

    def action_summary(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT source, COALESCE(action, shape, '?') AS what, COUNT(*) AS n, "
                             "SUM(accepted) AS accepted, ROUND(AVG(score), 3) AS mean_score "
                             "FROM action_events GROUP BY source, what ORDER BY source, what").fetchall()
        return [dict(r) for r in rows]

    def save_action_template(self, name, points, user=None) -> None:
        uid = self.user_id(user) if user else None
        with self.conn() as c:
            c.execute("INSERT INTO action_templates(user_id, name, points, created_at) VALUES(?,?,?,?)",
                      (uid, str(name)[:30], json.dumps([[float(x), float(y)] for x, y in points]), time.time()))

    def action_templates(self, user=None) -> list[tuple[str, list]]:
        uid = self.user_id(user) if user else None
        with self.conn() as c:
            rows = c.execute("SELECT name, points FROM action_templates WHERE user_id IS ? OR user_id IS NULL",
                             (uid,)).fetchall()
        return [(r["name"], [tuple(p) for p in json.loads(r["points"])]) for r in rows]


def _cli(argv):
    cmd = argv[0] if argv else "list"
    db = Database()
    if cmd == "list":
        faces = db.face_templates("sface-2021dec")
        for name, p in db.all_profiles().items():
            print(f"{name:12} level={p['level']:10} saved={len(p['saved'])} history={len(p['hist'])} "
                  f"face samples={len(faces.get(name, []))}")
    elif cmd == "forget-face" and len(argv) > 1:
        print("deleted", db.delete_face_templates(argv[1]), "face samples")
    elif cmd == "delete-user" and len(argv) > 1:
        print("deleted" if db.delete_user(argv[1]) else "no such user")
    elif cmd == "actions":
        for r in db.action_summary():
            print(r)
    else:
        print(__doc__)


if __name__ == "__main__":
    _cli(sys.argv[1:])
