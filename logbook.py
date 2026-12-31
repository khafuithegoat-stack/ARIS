"""What went wrong and what ARIS did, kept for the Logs screen.

Every log line passes through here. Lines that mean trouble are grouped: the same problem with other names or numbers
counts as one, with how often and when it was seen, and what it means in plain words. Kept encrypted, like the chats."""
import re
import threading
import time
from collections import deque
from pathlib import Path

import securefile

# (what the line looks like, how bad, what it means and what to do). The first that fits wins.
MEANING = [
    (r"^(?:Traceback|page error)", "error", "Something in ARIS's own program broke. Press Copy and give it to whoever fixes ARIS."),
    (r"(?i)getaddrinfo|no internet|name resolution|connection (?:reset|aborted|refused)|network is unreachable", "warning", "The internet dropped. ARIS uses the model on this PC until it is back."),
    (r"(?i)\b(?:401|403)\b.*(?:key|unauthor|forbidden)|invalid api key", "error", "An AI key was refused. Check it under Models & permissions."),
    (r"(?i)\b429\b|too many requests|out of (?:room|credit)", "warning", "A free AI service hit its limit. ARIS switches to another by itself."),
    (r"(?i)got the format wrong|invalid JSON|wrong format", "warning", "An AI model answered in the wrong shape. ARIS asks another model, so this only costs time."),
    (r"(?i)not allowed by the owner|didn't allow", "warning", "A permission was refused, or nobody answered the question in time."),
    (r"(?i)no open window matches", "warning", "ARIS looked for a window that was closed or had changed its title."),
    (r"(?i)Windows (?:refused|didn'?t let)", "warning", "Windows kept another window in front, so ARIS couldn't type or press there."),
    (r"(?i)couldn'?t be checked|couldn'?t be reached|not checked", "warning", "The Critic didn't answer, so that result is unchecked."),
    (r"(?i)^(?:#\d+ )?rejected|isn'?t satisfied|ran it and it is broken", "warning", "The Critic found a fault and sent the work back."),
    (r"(?i)llama-server.*(?:not found|stopped)|did not become chat-ready|didn'?t start", "error", "The model on this PC didn't start. Pick it again, or run setup.bat."),
    (r"(?i)couldn'?t do this part", "error", "One part of a job failed. The answer says which."),
    (r"(?i)^ERROR\b", "warning", "One step on the computer failed. ARIS usually tries another way."),
    (r"(?i)\b(?:failed|error|crashed|couldn'?t|timed out)\b", "warning", ""),
]
SAID = {"goal", "done", "plan", "text"}  # what people and models said, not what happened
SECRET = re.compile(r"\b(?:nvapi-|gsk_|sk-(?:ant-)?|AIza|ghp_|ak_|github_pat_)[\w-]{8,}")


def meaning(who, msg, kind=""):
    """(how bad, what it means) for one line. Most lines are plain "info"."""
    if who in ("you", "queen", "model") or kind in SAID or re.match(r"\s*(?:\w+ \{|found: |using the computer: )", msg):  # words, plans and orders that only mention an error
        return "info", ""
    head = msg[:400]
    for pattern, bad, words in MEANING:
        if re.search(pattern, head):
            return bad, words
    return "info", ""


def shape(who, msg):
    """The same problem with another name, path or number has the same shape."""
    if who == "critic":  # every verdict is worded differently
        return "critic|" + (meaning(who, msg)[1] or "other")
    s = msg.splitlines()[0][:300] if msg else ""
    s = re.split(r" It wrote:| HOW TO GET IT RIGHT", s)[0]
    s = re.sub(r"'[^']{2,}'|\"[^\"]*\"|“[^”]*”|https?://\S+|[A-Za-z]:\\\S+", "…", s)
    s = re.sub(r"^[\w.:/-]+/[\w.:-]+ ", "… ", s)  # which model it was
    return re.sub(r"-\d+$", "", who) + "|" + re.sub(r"\d+", "#", s)[:120].lower()


class Logbook:
    def __init__(self, path, limit=3000, days=14):
        self.path, self.days, self.lock = Path(path), days, threading.Lock()
        self.lines, self.dirty, self.quiet = deque(maxlen=limit), False, False
        self.cleared = 0.0
        try:
            old = securefile.load_json(self.path)
            self.cleared = float(old.get("cleared", 0))
            self.lines.extend(x for x in old["lines"] if x["t"] > time.time() - days * 86400)
        except Exception:  # none yet, or unreadable: start a new one
            pass

    def add(self, event):
        who, msg, kind = str(event.get("who", "")), str(event.get("msg", "")), str(event.get("kind", ""))
        if not msg.strip():
            return
        msg = SECRET.sub("(key hidden)", msg)[:700]
        bad, _ = meaning(who, msg, kind)
        with self.lock:
            self.lines.append({"t": time.time(), "who": who[:30], "msg": msg, "bad": bad})
            self.dirty = True

    def save(self):
        with self.lock:
            if not self.dirty:
                return
            data, self.dirty = {"cleared": self.cleared, "lines": list(self.lines)}, False
        try:
            securefile.save_json(self.path, data)
        except OSError:
            self.dirty = True

    def keep(self, every=30):
        """Runs in the background: one small save now and then, not one for each line."""
        while True:
            time.sleep(every)
            try:
                self.save()
            except Exception:
                pass

    def clear(self):
        """Hides the problems seen so far. The activity itself stays."""
        with self.lock:
            self.cleared, self.dirty = time.time(), True

    def problems(self, since=0):
        groups = {}
        with self.lock:
            lines = [x for x in self.lines if x["bad"] != "info" and x["t"] > max(since, self.cleared)]
        for x in lines:
            g = groups.setdefault(shape(x["who"], x["msg"]), {"who": x["who"], "bad": x["bad"], "count": 0, "first": x["t"]})
            g.update(count=g["count"] + 1, last=x["t"], msg=x["msg"], means=meaning(x["who"], x["msg"])[1])
        return sorted(groups.values(), key=lambda g: (g["bad"] == "error", g["last"]), reverse=True)

    def view(self, words="", limit=300):
        words = str(words).lower().split()
        with self.lock:
            lines = [x for x in self.lines if all(w in (x["who"] + " " + x["msg"]).lower() for w in words)]
        return {"problems": [g for g in self.problems() if all(w in (g["who"] + " " + g["msg"]).lower() for w in words)][:80],
                "lines": lines[-limit:][::-1], "total": len(self.lines)}

    def brief(self, n=8):
        """For the models, when the owner asks what went wrong."""
        return "\n".join(f"- {time.strftime('%d %b %H:%M', time.localtime(g['last']))}, {g['count']}x, {g['who']}: {g['msg'].splitlines()[0][:160]}" for g in self.problems(time.time() - 2 * 86400)[:n])
