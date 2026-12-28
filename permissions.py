"""ARIS permissions: what each app and action may do, one approval queue, and a log of every action.

Rules are "always", "ask" or "never", per app and per action, looked up most specific first:
    "<app>:<action>"  ->  "<app>:*"  ->  "*:<action>"  ->  built-in default.

Anything that pays, sends, deletes, signs in or submits (RISKY) always asks first: a rule can say
"never" for those, but "always" counts as "ask". The owner answers in the app (or later the phone);
the answer "always" saves a rule, except for risky actions, where it means yes this once.

Stdlib only. Rules live in permissions.json, the log in actions.db (both runtime files, not in git).
"""
import json
import sqlite3
from securedb import ProtectedSQLite
import threading
import time
from pathlib import Path

RISKY = ("pay", "send", "delete", "sign_in", "submit", "app_change")
CHOICES = ("always", "ask", "never")

# Defaults (owner's decision log, 2026-12-19): looking and ordinary input run inside a task the owner
# started; typing into a terminal or system settings asks, because there it can run anything.
DEFAULTS = {
    "*:look": "always",
    "*:mouse": "always",
    "*:keys": "always",
    "*:type": "always",
    "*:open_app": "always",
    "*:browse": "always",
    "*:read": "always",
    "*:draft": "always",
    "*:save": "always",  # a new document in Desktop, Documents or Downloads; never writes over anything
    "*:computer": "always",  # ARIS decides by itself to use the screen; set "ask" to approve each time
    "powershell:*": "ask", "pwsh:*": "ask", "cmd:*": "ask", "windowsterminal:*": "ask", "wt:*": "ask",
    "regedit:*": "ask", "systemsettings:*": "ask", "mmc:*": "ask", "taskmgr:*": "ask",
    "*": "ask",
}

ACTIONS = {  # what the UI shows for each action
    "look": "See the screen", "mouse": "Move, click and scroll", "keys": "Press keys and shortcuts",
    "type": "Type text", "open_app": "Open apps", "browse": "Open and read web pages", "read": "Read data",
    "draft": "Write drafts", "save": "Save a file to your folders", "pay": "Pay or buy", "send": "Send a message or email", "delete": "Delete things",
    "sign_in": "Sign in", "submit": "Submit a form", "fill": "Fill a box on a web page",
    "app_read": "Read from a connected app", "app_change": "Change or post in a connected app", "add_event": "Add to your calendar", "computer": "Start using the computer by itself",
}
LOG_ONLY = {  # the Code tab keeps its own Yes / No / Always prompts; these only name its entries in the action log
    "run": "Run a command (Code)", "edit": "Change files (Code)", "web": "Use the web (Code)",
    "connector": "Use a connector (Code)", "test_page": "Test a page (Code)",
}


def norm(name):
    """App names are matched loosely: 'PowerShell.exe' and 'powershell' are the same app."""
    name = str(name or "*").strip().lower()
    for suffix in (".exe", ".lnk"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return name.replace(" ", "") or "*"


class Permissions:
    def __init__(self, rules_path=None, log_path=":memory:", wait_s=600, notify=None):
        self.rules_path = Path(rules_path) if rules_path else None
        self.wait_s, self.notify = wait_s, notify or (lambda req: None)
        self.lock = threading.RLock()
        self.rules = {}
        if self.rules_path and self.rules_path.is_file():
            try:
                saved = json.loads(self.rules_path.read_text(encoding="utf-8"))
                self.rules = {k: v for k, v in saved.items() if v in CHOICES}
            except (ValueError, OSError):
                self.rules = {}
        self.db = sqlite3.connect(str(log_path), check_same_thread=False) if str(log_path) == ":memory:" else ProtectedSQLite(log_path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS actions (id INTEGER PRIMARY KEY, ts REAL, task TEXT, app TEXT,
            action TEXT, detail TEXT, decision TEXT, by TEXT, result TEXT)""")
        self.db.commit()
        self.pending, self._n = {}, 0

    # -- rules
    def decide(self, app, action):
        """('always'|'ask'|'never', the rule that decided)."""
        app, action = norm(app), str(action)
        strict = {"never": 0, "ask": 1, "always": 2}

        def found(key):
            for table in (self.rules, DEFAULTS):
                if key in table:
                    return table[key]
            return None
        with self.lock:
            exact = found(f"{app}:{action}")
            if exact:  # a rule for exactly this app and action wins outright
                choice, key = exact, f"{app}:{action}"
            else:  # between "this app, anything" and "this action, any app", the stricter one wins
                both = [(c, k) for k in (f"{app}:*", f"*:{action}") for c in [found(k)] if c]
                choice, key = min(both, key=lambda ck: strict[ck[0]]) if both else (DEFAULTS["*"], "*")
        if action in RISKY and choice == "always":
            return "ask", key + " (risky: always asks)"
        return choice, key

    def set_rule(self, key, choice):
        app, _, action = str(key).partition(":")
        if choice not in CHOICES and choice != "default":
            raise ValueError(f"choose one of {', '.join(CHOICES)}")
        if not action:
            raise ValueError("a rule looks like app:action, for example chrome:type or *:send")
        if action in RISKY and choice == "always":
            raise ValueError(f"'{ACTIONS.get(action, action)}' always asks first; it can be 'ask' or 'never'")
        key = f"{norm(app)}:{action}"
        with self.lock:
            if choice == "default":
                self.rules.pop(key, None)
            else:
                self.rules[key] = choice
            self._save()
        return key

    def _save(self):
        if self.rules_path:
            tmp = self.rules_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.rules, indent=1, sort_keys=True), encoding="utf-8")
            tmp.replace(self.rules_path)

    # -- the check every action goes through
    def check(self, task, app, action, detail="", stop=None):
        """True if the action may run. Blocks while it waits for the owner's answer (or `stop`)."""
        choice, why = self.decide(app, action)
        if choice == "always":
            self.log(task, app, action, detail, "allowed", f"rule {why}")
            return True
        if choice == "never":
            self.log(task, app, action, detail, "blocked", f"rule {why}")
            return False
        return self.ask(task, app, action, detail, stop)

    def ask(self, task, app, action, detail="", stop=None):
        with self.lock:
            self._n += 1
            req = {"id": self._n, "ts": time.time(), "task": str(task), "app": norm(app), "action": action,
                   "label": ACTIONS.get(action, action), "detail": str(detail)[:2000], "risky": action in RISKY,
                   "answer": None, "event": threading.Event()}
            self.pending[req["id"]] = req
        try:
            self.notify(self.public(req))
        except Exception:
            pass
        deadline = time.time() + self.wait_s
        while not req["event"].wait(0.25):
            if (stop and stop.is_set()) or time.time() > deadline:
                with self.lock:
                    self.pending.pop(req["id"], None)
                self.log(task, app, action, detail, "blocked", "stopped" if stop and stop.is_set() else "no answer in time")
                return False
        ans = req["answer"]
        if ans == "always" and action not in RISKY:
            self.set_rule(f"{norm(app)}:{action}", "always")
        ok = ans in ("yes", "always")
        self.log(task, app, action, detail, "allowed" if ok else "blocked", f"owner said {ans}")
        return ok

    def answer(self, rid, ans):
        if ans not in ("yes", "no", "always"):
            raise ValueError("answer yes, no or always")
        with self.lock:
            req = self.pending.pop(int(rid), None)
        if not req:
            return False
        req["answer"] = ans
        req["event"].set()
        return True

    @staticmethod
    def public(req):
        return {k: v for k, v in req.items() if k != "event"}

    # -- the action log
    def log(self, task, app, action, detail, decision, by, result=""):
        with self.lock:
            cur = self.db.execute("INSERT INTO actions (ts, task, app, action, detail, decision, by, result) "
                                  "VALUES (?,?,?,?,?,?,?,?)", (time.time(), str(task), norm(app), action,
                                                               str(detail)[:2000], decision, by, str(result)[:500]))
            self.db.commit()
            return cur.lastrowid

    def history(self, n=100, task=None):
        q = "SELECT id, ts, task, app, action, detail, decision, by, result FROM actions"
        with self.lock:
            rows = self.db.execute(q + (" WHERE task=?" if task else "") + " ORDER BY id DESC LIMIT ?",
                                   ((task, n) if task else (n,))).fetchall()
        keys = ("id", "ts", "task", "app", "action", "detail", "decision", "by", "result")
        return [dict(zip(keys, r)) for r in rows]

    def view(self):
        with self.lock:
            pending = [self.public(r) for r in self.pending.values()]
            rules = dict(self.rules)
        return {"rules": rules, "defaults": DEFAULTS, "actions": ACTIONS, "labels": {**ACTIONS, **LOG_ONLY}, "risky": list(RISKY),
                "pending": pending, "log": self.history(60)}

    def close(self):
        self.db.close()
