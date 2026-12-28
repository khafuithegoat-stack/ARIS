"""ARIS tasks: every job the owner can see, with its state, steps and summary.

States (the owner's words): working, ready (needs you), stopped, done.
A task may carry a channel (a subject such as "Content" or "School"); channels share one memory.

Stdlib only. Kept in tasks.db (a runtime file, not in git). Steps are capped so a long job can't
grow without end; screenshots are stored as files and referenced by name.
"""
import json
import sqlite3
import threading
import time
from securedb import ProtectedSQLite

STATES = ("working", "ready", "stopped", "done")
MAX_STEPS = 300
DEFAULT_RETENTION_DAYS = 90
MAX_FINISHED_TASKS = 5000


class Task:
    def __init__(self, board, tid, kind, title, channel, stoppable):
        self.board, self.id, self.kind, self.title = board, tid, kind, title
        self.channel, self.stoppable = channel, stoppable
        self.stop = threading.Event()
        self.outcome = None  # (state, summary) once it ends, for whoever started it

    def step(self, text, image=""):
        self.board._step(self.id, text, image)

    def ready(self, why):
        """Needs the owner: an approval, a question, or a result to look at."""
        self.board._set(self.id, "ready", why)

    def needs_you(self, question):
        """Ends the run waiting on the owner (a question only they can answer). It stays 'ready'."""
        self.outcome = ("ready", question)
        self.board._set(self.id, "ready", question, final=True)

    def working(self, now=""):
        self.board._set(self.id, "working", now)

    def done(self, summary):
        self.outcome = ("done", summary)
        self.board._set(self.id, "done", summary, final=True)

    def stopped(self, why):
        self.outcome = ("stopped", why)
        self.board._set(self.id, "stopped", why, final=True)


class Tasks:
    def __init__(self, path=":memory:", on_change=None, retention_days=DEFAULT_RETENTION_DAYS, max_finished=MAX_FINISHED_TASKS):
        self.lock = threading.RLock()
        self.on_change = on_change or (lambda tid: None)
        self.retention_days = max(1, int(retention_days))
        self.max_finished = max(1, int(max_finished))
        self.db = sqlite3.connect(str(path), check_same_thread=False) if str(path) == ":memory:" else ProtectedSQLite(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY, kind TEXT, title TEXT,
            channel TEXT, state TEXT, now TEXT, summary TEXT, steps TEXT, created REAL, updated REAL,
            stoppable INTEGER)""")
        # a task still "working" or "ready" when ARIS starts was cut off by a restart
        self.db.execute("UPDATE tasks SET state='stopped', summary=COALESCE(NULLIF(summary,''), 'ARIS restarted "
                        "before this finished.') WHERE state IN ('working','ready')")
        self.db.execute("CREATE INDEX IF NOT EXISTS tasks_history ON tasks(state, updated)")
        self.db.commit()
        self.live = {}
        self.cleanup()

    def cleanup(self, now=None):
        """Bound retained finished-task rows while preserving every active or approval-waiting task."""
        now = time.time() if now is None else float(now)
        cutoff = now - self.retention_days * 86400
        with self.lock:
            self.db.execute("DELETE FROM tasks WHERE state IN ('done','stopped') AND updated < ?", (cutoff,))
            self.db.execute("DELETE FROM tasks WHERE state IN ('done','stopped') AND id NOT IN "
                            "(SELECT id FROM tasks WHERE state IN ('done','stopped') ORDER BY updated DESC LIMIT ?)",
                            (self.max_finished,))
            self.db.commit()

    def start(self, kind, title, channel="", stoppable=True):
        now = time.time()
        with self.lock:
            tid = self.db.execute("INSERT INTO tasks (kind, title, channel, state, now, summary, steps, created, "
                                  "updated, stoppable) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                  (kind, str(title)[:300], str(channel or "")[:60], "working", "", "", "[]", now, now,
                                   int(bool(stoppable)))).lastrowid
            self.db.commit()
            t = Task(self, tid, kind, title, channel, stoppable)
            self.live[tid] = t
            self.cleanup(now)
        self.on_change(tid)
        return t

    def _row(self, tid):
        return self.db.execute("SELECT state, steps FROM tasks WHERE id=?", (tid,)).fetchone()

    def _step(self, tid, text, image=""):
        with self.lock:
            row = self._row(tid)
            if not row:
                return
            steps = json.loads(row[1])
            steps.append({"ts": time.time(), "text": str(text)[:1000], "image": str(image or "")})
            if len(steps) > MAX_STEPS:
                steps = steps[:20] + [{"ts": time.time(), "text": "(earlier steps trimmed)", "image": ""}] + steps[-(MAX_STEPS - 21):]
            self.db.execute("UPDATE tasks SET steps=?, now=?, updated=? WHERE id=?",
                            (json.dumps(steps), str(text)[:300], time.time(), tid))
            self.db.commit()
        self.on_change(tid)

    def _set(self, tid, state, text="", final=False):
        if state not in STATES:
            raise ValueError(state)
        with self.lock:
            row = self._row(tid)
            if not row or row[0] in ("done", "stopped") or (row[0] == "ready" and tid not in self.live):
                return  # a finished task stays finished
            if final:
                self.db.execute("UPDATE tasks SET state=?, summary=?, now='', updated=? WHERE id=?",
                                (state, str(text)[:4000], time.time(), tid))
                self.live.pop(tid, None)
            else:
                self.db.execute("UPDATE tasks SET state=?, now=?, updated=? WHERE id=?",
                                (state, str(text)[:300], time.time(), tid))
            self.db.commit()
        self.on_change(tid)

    def request_stop(self, tid):
        """Asks a running task to stop at its next step. False if it isn't running or can't be stopped."""
        with self.lock:
            t = self.live.get(int(tid))
        if not t or not t.stoppable:
            return False
        t.stop.set()
        t.step("Stop pressed: stopping at the next step")
        return True

    def list(self, n=50, channel=None):
        q = "SELECT id, kind, title, channel, state, now, summary, steps, created, updated, stoppable FROM tasks"
        with self.lock:
            rows = self.db.execute(q + (" WHERE channel=?" if channel else "") + " ORDER BY updated DESC LIMIT ?",
                                   ((channel, n) if channel else (n,))).fetchall()
        keys = ("id", "kind", "title", "channel", "state", "now", "summary", "steps", "created", "updated", "stoppable")
        out = []
        for r in rows:
            d = dict(zip(keys, r))
            d["steps"] = json.loads(d["steps"])
            d["stoppable"] = bool(d["stoppable"]) and d["id"] in self.live
            out.append(d)
        return out

    def channels(self):
        with self.lock:
            rows = self.db.execute("SELECT channel, COUNT(*), SUM(state='ready') FROM tasks WHERE channel<>'' "
                                   "GROUP BY channel ORDER BY MAX(updated) DESC").fetchall()
        return [{"name": c, "tasks": n, "ready": r or 0} for c, n, r in rows]

    def close(self):
        self.db.close()
