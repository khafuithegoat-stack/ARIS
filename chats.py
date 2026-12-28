"""The chats with ARIS, kept on this PC (chats.db). One chat is open at a time, for every ARIS window, and a message always goes
into it. Only "New chat" starts another. Restarting ARIS, reloading the page or opening a second window changes nothing."""
import json
import sqlite3
import threading
import time
from securedb import ProtectedSQLite

GAP = 3600  # when old messages from before this file existed are brought over, an hour of silence starts another chat


class Chats:
    def __init__(self, path, old=()):
        """old: [(question, answer, time)] to bring over the first time."""
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False) if str(path) == ":memory:" else ProtectedSQLite(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT, turns TEXT, memory TEXT, updated REAL, is_open INTEGER DEFAULT 0)")
        if not self.db.execute("SELECT 1 FROM chats LIMIT 1").fetchone():
            groups = []
            for q, a, t in old:
                if not groups or t - groups[-1][-1]["t"] > GAP:
                    groups.append([])
                groups[-1].append({"q": q, "a": a or "", "foot": "", "err": False, "t": t})
            for g in groups:
                self._insert(g, [(x["q"][:6000], x["a"][:9000]) for x in g][-8:], g[-1]["t"])
            if not groups:
                self._insert([], [], time.time())
            self.db.execute("UPDATE chats SET is_open=1 WHERE id=(SELECT MAX(id) FROM chats)")
            self.db.commit()

    def _insert(self, turns, memory, t):
        title = (turns[0]["q"] if turns else "")[:80]
        return self.db.execute("INSERT INTO chats(title, turns, memory, updated) VALUES(?,?,?,?)", (title, json.dumps(turns), json.dumps(memory), t)).lastrowid

    @property
    def open_id(self):
        with self.lock:
            r = self.db.execute("SELECT id FROM chats WHERE is_open=1").fetchone()
        return r[0] if r else self.new()

    def get(self, cid=None):
        with self.lock:
            r = self.db.execute("SELECT id, title, turns, memory, updated FROM chats WHERE id=?", (cid or self.open_id,)).fetchone()
        return r and {"id": r[0], "title": r[1], "turns": json.loads(r[2]), "memory": [tuple(x) for x in json.loads(r[3])], "updated": r[4]}

    def open(self, cid):
        with self.lock:
            if not self.db.execute("SELECT 1 FROM chats WHERE id=?", (cid,)).fetchone():
                raise ValueError("That chat isn't there any more.")
            self.db.execute("UPDATE chats SET is_open=(id=?)", (cid,))
            self.db.commit()
        return cid

    def new(self):
        """An empty chat. One that is already waiting is used again, so pressing New chat twice leaves no empty ones behind."""
        with self.lock:
            r = self.db.execute("SELECT id FROM chats WHERE turns='[]' LIMIT 1").fetchone()
            cid = r[0] if r else self._insert([], [], time.time())
            self.db.execute("UPDATE chats SET is_open=(id=?)", (cid,))
            self.db.commit()
        return cid

    def add(self, cid, q, a, foot="", err=False):
        """What the screen shows. What ARIS itself remembers of the chat is saved with remember()."""
        with self.lock:
            c = self.get(cid)
            turns = c["turns"] + [{"q": q, "a": a, "foot": foot, "err": err, "t": time.time()}]
            self.db.execute("UPDATE chats SET title=?, turns=?, updated=? WHERE id=?", (c["title"] or q[:80], json.dumps(turns), time.time(), cid))
            self.db.commit()

    def remember(self, cid, memory):
        with self.lock:
            self.db.execute("UPDATE chats SET memory=? WHERE id=?", (json.dumps(memory), cid))
            self.db.commit()

    def list(self, n=60):
        with self.lock:
            rows = self.db.execute("SELECT id, title, updated, is_open FROM chats WHERE turns!='[]' ORDER BY updated DESC LIMIT ?", (n,)).fetchall()
        return [{"id": r[0], "title": r[1], "updated": r[2], "open": bool(r[3])} for r in rows]

    def close(self):
        self.db.close()
