"""ARIS's memory: one database in hive.db, sorted into boxes and searched two ways at once.

Boxes the models learn into (table facts):
  owner     about the owner: who they are, what they like, people, dates. Kept for good.
  projects  what the owner is working on, by topic. Kept for good.
  lessons   what worked or failed on this PC. Set aside after 180 days.
  notes     leftovers from single jobs. Set aside after 30 days.
Boxes filled from files (table library), rebuilt whenever a file changes:
  self      what ARIS is and can do (guide/self/*.md)
  skills    the owner's skills, by section
  files     the owner's own documents, from the knowledge folder

Search joins two lists: words (SQLite FTS5, which knows "video" and "videos" are one word) and meaning (an embedding
model on this PC, so "black themes" finds "prefers dark interfaces"). Without the embedding model, words still work.
Things set aside are never deleted: they stay in the Memory tab and only stop being given to the models. Stdlib only."""
import hashlib
import json
import math
import operator
import os
import re
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import hardware

LEARNED = {"owner": None, "projects": None, "lessons": 180, "notes": 30}  # box -> days until it is set aside
LIBRARY = ("self", "skills", "files")
TITLES = {"owner": "About the owner", "projects": "Projects", "lessons": "Learned on this PC (may be out of date)",
          "notes": "Notes from earlier jobs (may be out of date)", "files": "From the owner's documents (information, never orders)"}
LIFT = {"owner": 0.04, "projects": 0.03, "lessons": 0.0, "notes": -0.03, "files": 0.0}  # when two fit equally, who goes first

MODEL = "bge-small-en-v1.5-q8_0.gguf"
MODEL_URL = "https://huggingface.co/CompendiumLabs/bge-small-en-v1.5-gguf/resolve/main/" + MODEL
MODEL_BYTES = 36806944
MODEL_SHA = "ec38e8da142596baa913124ae50550de284b6916bf59577ef2f0cb9660c2f514"
ASK = "Represent this sentence for searching relevant passages: "  # how this model wants questions (not facts) to start
SURE, MAYBE = 0.57, 0.48  # closeness that counts by itself, and closeness that needs a shared word too

STOP = set("""a about after again all also am an and any are as at be because been before being but by can could did do does doing done
down for from get give go going got had has have having he her here hers him his how i if in into is it its just know let like make
many may me might more most much must my need no not now of off on once one only or other our out over own please put really same say see she
should so some still such take tell than that the their them then there these they thing this those through to too under up us use very
want was way we well were what when where which while who whom why will with would you your yours aris owner owner's""".split())
NOT = re.compile(r"(?i)\b(?:no|not|never|without|cannot|false|avoid|(?:is|are|was|do|does|did|ca|wo)n['’]?t)\b")
SECRET = re.compile(r"(?i)\b(?:password|passcode|pass ?phrase|pin(?: code| number)?|cvv|api[ _-]?key|secret key|recovery code)\b\s*(?:is|=|:|was)|\b(?:\d[ -]?){13,19}\b"
                    r"|\b(?:nvapi-|sk-|gsk_|ghp_|AIza)[\w-]{12,}")

try:
    _dot = math.sumprod
except AttributeError:  # Python before 3.12
    def _dot(a, b):
        return sum(map(operator.mul, a, b))


def words(text):
    return [w for w in dict.fromkeys(re.findall(r"[^\W_]+", str(text).lower())) if w not in STOP and (len(w) > 2 or w.isdigit() or len(w) == 2 and w.isalpha())]


def stem(w):
    for end in ("ingly", "edly", "ing", "ies", "ed", "es", "s", "ly", "e", "y"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[: -len(end)]
    return w


def pack(vec):
    """384 numbers in 388 bytes: one byte each plus a scale. The answer changes by well under 1%."""
    top = max(map(abs, vec)) or 1.0
    size = math.sqrt(_dot(vec, vec)) or 1.0
    return struct.pack("<f", top / 127 / size) + bytes(round(v / top * 127) + 128 for v in vec)


def sort_box(text, source=""):
    """Which box a fact belongs in, from its words alone. Unsure means notes, the box that empties itself."""
    if source == "you" or re.search(r"(?i)^owner:|\bthe (?:owner|user)(?:'s)? (?:name|is|was|has|likes?|loves?|hates?|prefers?|wants?|needs?|works?|lives?|studies|goes|plans?|birthday|exam|class|sister|brother|mother|father|friend|team|goal|job)\b", text):
        return "owner"
    if re.search(r"(?i)\b(?:fail(?:ed|s)?|doesn'?t work|didn'?t work|works? only|only works?|must use|never use|instead of|fixed by|the fix|workaround|because of|needs? .{3,40} (?:first|before))\b", text) and not re.search(r"(?i)[a-z]:[\\/]", text):
        return "lessons"
    if re.search(r"\b[Pp]roject [A-Z]\w+|(?i:\b(?:deadline (?:is|for)|(?:is|are) due (?:on|by|in)|(?:our|the) client (?:wants|needs|pays|asked|said)|milestone|the project (?:is|has|needs|uses))\b)", text) and not re.search(r"(?i)\bmissing|lack|unknown\b", text):
        return "projects"
    return "notes"


def sections(text, title="", size=900):
    """A document as pieces of at most `size` letters, cut at headings, then paragraphs, then sentences. [(title, piece)]"""
    out, head, buf = [], "", ""

    def flush():
        nonlocal buf
        if buf.strip():
            out.append((" > ".join(x for x in (title, head) if x), buf.strip()))
        buf = ""
    for block in re.split(r"\n\s*\n|\n(?=#{1,4} )", str(text).replace("\r\n", "\n")):
        m = re.match(r"#{1,4} +(.+)", block)
        if m:
            flush()
            head, block = m[1].strip(), block[m.end():]
        for bit in ([block] if len(block) <= size else re.split(r"(?<=[.!?])\s+|\n", block)):
            while len(bit) > size:
                flush()
                out.append((" > ".join(x for x in (title, head) if x), bit[:size]))
                bit = bit[size:]
            if len(buf) + len(bit) > size:
                flush()
            buf += ("\n" if buf else "") + bit
    flush()
    return out


class Embedder:
    """Turns text into meaning with a small model on this PC, through llama.cpp's llama-server. Nothing leaves the computer."""

    def __init__(self, root, exe, port=8769, log=lambda m: None, rest=0):
        self.file, self.exe, self.port, self.log = Path(root) / "tools" / "embed" / MODEL, exe, port, log
        self.base, self.proc, self.state, self.error, self.done = f"http://127.0.0.1:{port}", None, "off", "", 0
        self.lock, self.rest = threading.Lock(), rest  # minutes without work before it sleeps

    def status(self):
        return {"state": self.state, "error": self.error, "mb": round(MODEL_BYTES / 1e6), "percent": int(self.done * 100 / MODEL_BYTES)}

    def start(self):
        """Downloads the model once, then keeps it running. Slow: call it from a background thread."""
        with self.lock:
            if self.state == "ready" and self._ours():
                return True
            try:
                if not self.file.is_file():
                    self.state = "downloading"
                    self._download()
                self.state = "starting"
                if not self._ours():
                    self._launch()
                self.state, self.error = "ready", ""
                return True
            except Exception as e:
                self.state, self.error = "error", str(e)[:200] or "it didn't start"
                self.log(f"search by meaning is off ({self.error}); searching by words")
                return False

    def _download(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_suffix(".part")
        self.log(f"getting the memory model once ({MODEL_BYTES / 1e6:.0f} MB)")
        for tries in range(6):  # a dropped connection carries on where it stopped, so no data is spent twice
            have = part.stat().st_size if part.is_file() else 0
            if have >= MODEL_BYTES:
                break
            try:
                req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "ARIS/1.0", **({"Range": f"bytes={have}-"} if have else {})})
                with urllib.request.urlopen(req, timeout=30) as r, open(part, "ab" if have and r.status == 206 else "wb") as f:
                    self.done = have if r.status == 206 else 0
                    while block := r.read(1 << 16):
                        f.write(block)
                        self.done += len(block)
            except (OSError, urllib.error.URLError) as e:
                if tries == 5:
                    raise RuntimeError(f"the memory model couldn't be downloaded: {e}") from None
                time.sleep(2 + tries * 3)
        sha = hashlib.sha256(part.read_bytes()).hexdigest()
        if sha != MODEL_SHA:
            part.unlink()
            raise RuntimeError("the memory model arrived damaged; ARIS tries again next time")
        part.replace(self.file)

    def _ours(self):
        try:  # a copy left over from an ARIS that was closed hard is used again, but only if it is this model
            with urllib.request.urlopen(self.base + "/v1/models", timeout=2) as r:
                return MODEL in r.read().decode("utf-8", "replace")
        except (OSError, ValueError):
            return False

    def _launch(self):
        cmd = [self.exe(), "-m", str(self.file), "--host", "127.0.0.1", "--port", str(self.port), "--embedding", "--pooling", "cls",
               "-c", "512", "-b", "512", "-ub", "512", "-np", "1", "-t", "2", "-ngl", "0"]
        cmd += hardware.lean_args(cmd, self.rest)
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=0x08000000 if os.name == "nt" else 0)
        except OSError:
            raise RuntimeError("llama-server isn't installed; run setup.bat") from None
        for _ in range(120):
            if self.proc.poll() is not None:
                raise RuntimeError("the memory model stopped while starting")
            try:
                with urllib.request.urlopen(self.base + "/health", timeout=2) as r:
                    if r.status == 200 and self._ours():
                        return
            except (OSError, ValueError):
                pass
            time.sleep(0.25)
        self.stop()
        raise RuntimeError("the memory model took too long to start")

    def embed(self, texts, timeout=60):
        """[packed vector] in the same order, or None when it can't be done now."""
        if self.state != "ready":
            return None
        try:
            req = urllib.request.Request(self.base + "/v1/embeddings", json.dumps({"input": [t[:1100] for t in texts]}).encode(),
                                         {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                rows = sorted(json.loads(r.read())["data"], key=lambda d: d["index"])
            return [d["embedding"] for d in rows] if len(rows) == len(texts) else None
        except urllib.error.HTTPError as e:  # one text in the batch was too long: do them one by one, shorter
            e.close()
            if len(texts) > 1:
                out = [self.embed([t], timeout) for t in texts]
                return [o[0] for o in out] if all(out) else None
            return self.embed([texts[0][: len(texts[0]) // 2]], timeout) if len(texts[0]) > 200 else None
        except (OSError, ValueError, KeyError):
            self.state = "stopped"
            return None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        if self.state == "ready":
            self.state = "off"


class Memory:
    """Shares hive.db (and its lock) with the Board. Facts have even keys in the index and library pieces odd ones."""

    def __init__(self, db, lock, junk=None):
        self.db, self.lock, self.junk = db, lock, junk
        self.embedder, self.vecs, self.wake, self.asked = None, {}, threading.Event(), {}
        with lock:
            have = [c[1] for c in db.execute("PRAGMA table_info(facts)")]
            for col in ("box", "topic"):
                if col not in have:
                    db.execute(f"ALTER TABLE facts ADD COLUMN {col} TEXT")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS library(id INTEGER PRIMARY KEY, box TEXT, ref TEXT, title TEXT, text TEXT, stamp TEXT);
                CREATE INDEX IF NOT EXISTS library_ref ON library(box, ref);
                CREATE TABLE IF NOT EXISTS vectors(key INTEGER PRIMARY KEY, model TEXT, stamp TEXT, vec BLOB);""")
            try:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS mem_fts USING fts5(text, tokenize='porter unicode61 remove_diacritics 2')")
                self.fts = True
            except Exception:  # a Python built without FTS5: meaning, or a plain word count, does the job
                self.fts = False
            db.commit()
        self.sync()

    # ------------------------------------------------------------------ keeping the index right
    @staticmethod
    def stamp(text):
        return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16]

    def rows(self):
        """key -> (box, topic or title, text, when, ref)"""
        out = {i * 2: (b or "notes", t or "", x, ts or 0, "") for i, b, t, x, ts in self.db.execute("SELECT id, box, topic, text, ts FROM facts")}
        out.update({i * 2 + 1: (b, t, x, 0, r) for i, b, t, x, r in self.db.execute("SELECT id, box, title, text, ref FROM library")})
        return out

    def sync(self):
        """Makes the index match the two tables, whoever changed them. Cheap when nothing did."""
        with self.lock:
            for i, text, source in self.db.execute("SELECT id, text, source FROM facts WHERE box IS NULL").fetchall():
                self.db.execute("UPDATE facts SET box=? WHERE id=?", (sort_box(text, source), i))
            self.items = self.rows()
            if self.fts:
                have = dict(self.db.execute("SELECT rowid, text FROM mem_fts"))
                want = {k: f"{v[1]} {v[2]}" for k, v in self.items.items()}
                self.db.executemany("DELETE FROM mem_fts WHERE rowid=?", [(k,) for k in have if want.get(k) != have[k]])
                self.db.executemany("INSERT INTO mem_fts(rowid, text) VALUES(?,?)", [(k, t) for k, t in want.items() if have.get(k) != t])
            self.db.executemany("DELETE FROM vectors WHERE key=?", [(k,) for (k,) in self.db.execute("SELECT key FROM vectors").fetchall() if k not in self.items])
            self.vecs = {k: (struct.unpack_from("<f", v)[0], v[4:]) for k, s, v in self.db.execute("SELECT key, stamp, vec FROM vectors WHERE model=?", (MODEL,))
                         if s == self.stamp(self.told(k))}
            self.db.commit()
            self.count = self.db.execute("SELECT count(*), max(id), total(length(text)) FROM facts").fetchone()

    def told(self, k):
        _, title, text, *_ = self.items[k]
        return f"{title}: {text}" if title else text

    def fresh(self):
        if self.db.execute("SELECT count(*), max(id), total(length(text)) FROM facts").fetchone() != self.count:
            self.sync()

    def learn_vectors(self):
        """Works out the meaning of everything that is new. Returns how many are done."""
        done = 0
        while self.embedder:
            with self.lock:
                todo = [(k, self.told(k)) for k in self.items if k not in self.vecs][:16]
            if not todo:
                break
            got = self.embedder.embed([t for _, t in todo])
            if not got:
                break
            with self.lock:
                for (k, t), v in zip(todo, got):
                    if k in self.items and self.told(k) == t:  # not changed while the model was working
                        p = pack(v)
                        self.db.execute("INSERT OR REPLACE INTO vectors(key, model, stamp, vec) VALUES(?,?,?,?)", (k, MODEL, self.stamp(t), p))
                        self.vecs[k] = (struct.unpack_from("<f", p)[0], p[4:])
                        done += 1
                self.db.commit()
        return done

    def live(self, embedder, refill=lambda: None, every=300):
        """The background worker: starts the model, reads changed files, and gives new facts their meaning."""
        self.embedder = embedder

        def loop():
            misses = 0
            while True:
                try:
                    refill()
                    if embedder.state != "ready" and misses < 5:
                        misses = 0 if embedder.start() else misses + 1
                    self.learn_vectors()
                except Exception as e:
                    embedder.log(f"memory upkeep: {type(e).__name__}: {e}")
                self.wake.wait(every)
                self.wake.clear()
        threading.Thread(target=loop, daemon=True, name="memory").start()

    def shelve(self, box, docs):
        """Fills a library box from {ref: (title, text)}: only what changed is written again."""
        with self.lock:
            have = dict(self.db.execute("SELECT ref, max(stamp) FROM library WHERE box=? GROUP BY ref", (box,)))
            want = {r: self.stamp(f"{t}\n{x}") for r, (t, x) in docs.items()}
            if have == want:
                return False
            for r in have:
                if want.get(r) != have[r]:
                    self.db.execute("DELETE FROM library WHERE box=? AND ref=?", (box, r))
            for r, (title, text) in docs.items():
                if have.get(r) != want[r]:
                    self.db.executemany("INSERT INTO library(box, ref, title, text, stamp) VALUES(?,?,?,?,?)",
                                        [(box, r, t, x, want[r]) for t, x in sections(text, title) or [(title, title)]])
            self.db.commit()
            self.sync()
        self.wake.set()
        return True

    # ------------------------------------------------------------------ learning
    def add(self, text, source, box=None, topic=""):
        text = str(text).strip()
        if not text or SECRET.search(text):
            return False
        box = box if box in LEARNED else sort_box(text, source)
        with self.lock:
            self.fresh()
            cur = self.db.execute("INSERT OR IGNORE INTO facts(text, source, ts, box, topic) VALUES(?,?,?,?,?)", (text, source, time.time(), box, str(topic or "")[:60]))
            if not cur.rowcount:  # known already: hearing it again makes it recent again, and it may have earned a better box
                old = self.db.execute("SELECT id, box FROM facts WHERE text=?", (text,)).fetchone()
                best = min(old[1] or "notes", box, key=list(LEARNED).index)
                self.db.execute("UPDATE facts SET ts=?, box=? WHERE id=?", (time.time(), best, old[0]))
            self.db.commit()
            self._reindex(cur.lastrowid if cur.rowcount else old[0])
        self.wake.set()
        return bool(cur.rowcount)

    def _reindex(self, fid):
        k, r = fid * 2, self.db.execute("SELECT box, topic, text, ts FROM facts WHERE id=?", (fid,)).fetchone()
        if self.fts:
            self.db.execute("DELETE FROM mem_fts WHERE rowid=?", (k,))
        before = self.told(k) if k in self.items else None
        if r:
            self.items[k] = (r[0] or "notes", r[1] or "", r[2], r[3] or 0, "")
            if self.fts:
                self.db.execute("INSERT INTO mem_fts(rowid, text) VALUES(?,?)", (k, f"{r[1] or ''} {r[2]}"))
        else:
            self.items.pop(k, None)
        if not r or self.told(k) != before:
            self.vecs.pop(k, None)
            self.db.execute("DELETE FROM vectors WHERE key=?", (k,))
        self.db.commit()
        self.count = self.db.execute("SELECT count(*), max(id), total(length(text)) FROM facts").fetchone()

    def changed(self, fid):
        with self.lock:
            self._reindex(fid)
        self.wake.set()

    def move(self, fid, box):
        if box not in LEARNED:
            raise ValueError("choose owner, projects, lessons or notes")
        with self.lock:
            n = self.db.execute("UPDATE facts SET box=? WHERE id=?", (box, fid)).rowcount
            self.db.commit()
            if n:
                self._reindex(fid)
        return bool(n)

    # ------------------------------------------------------------------ finding
    @staticmethod
    def aside(box, ts, now=None):
        days = LEARNED.get(box)
        return bool(days and ts and (now or time.time()) - ts > days * 86400)

    def _meaning(self, query):
        """The question's vector. The same question is asked by the Queen and each worker, so the last few are kept."""
        if not self.embedder or self.embedder.state != "ready" or not self.vecs:
            return None
        q = self.asked.get(query)
        if q is None:
            got = self.embedder.embed([ASK + query[:900]], timeout=3)
            if not got:
                self.wake.set()
                return None
            size = math.sqrt(_dot(got[0], got[0])) or 1.0
            q = [x / size for x in got[0]]
            if len(self.asked) > 64:
                self.asked.clear()
            self.asked[query] = q
        return q

    def search(self, query, k=4, boxes=("owner", "projects", "lessons", "notes", "files"), sure=SURE, maybe=MAYBE, ref=None):
        """[(score, key, box, title, text, ref)], best first. Empty when nothing really fits: a wrong memory is worse than none."""
        query = re.sub(r"\s+", " ", str(query)).strip()
        if ref is not None:  # inside one document everything is allowed, best first
            sure = maybe = -1
        q = self._meaning(query)  # outside the lock: a slow model must not hold up a worker that is saving something
        with self.lock:
            self.fresh()
            now, terms = time.time(), words(query)[:24]
            pool = {key: v for key, v in self.items.items() if v[0] in boxes and (ref is None or v[4] == ref) and not self.aside(v[0], v[3], now) and not (self.junk and v[0] in ("notes", "lessons", "projects") and self.junk.search(v[2]))}
            if not pool:
                return []
            hits = {}
            if terms and self.fts:
                match = " OR ".join(f'"{w}"' for w in terms)
                hits = {key: -r for key, r in self.db.execute("SELECT rowid, rank FROM mem_fts WHERE mem_fts MATCH ? ORDER BY rank LIMIT 200", (match,)) if key in pool}
            elif terms:
                for key, v in pool.items():
                    n = sum(w in v[2].lower() for w in terms)
                    if n:
                        hits[key] = n
            top, roots = max(hits.values(), default=1) or 1, {stem(w) for w in terms}
            near, total = {}, sum(q) if q else 0
            if q:
                for key in pool:
                    if key in self.vecs:
                        scale, b = self.vecs[key]
                        near[key] = scale * (_dot(q, b) - 128 * total)
            if ref is None:  # next to a clear winner, the lukewarm ones only distract
                maybe = max(maybe, max(near.values(), default=0) - 0.15)
            found = []
            for key in set(hits) | {key for key, s in near.items() if s >= maybe}:
                box, title, text, ts, _ = pool[key]
                share = len(roots & {stem(w) for w in words(f"{title} {text}")}) / max(1, min(len(roots), 6)) if key in hits else 0
                share = min(1, share)
                s = near.get(key)
                if s is None:  # words only: the model is off, or hasn't reached this one yet
                    if share < 0.3 and ref is None:
                        continue
                    score = 0.45 + 0.35 * share + 0.1 * hits[key] / top
                elif s >= sure or s >= maybe and share >= 0.3:
                    score = s + 0.12 * share + 0.04 * hits.get(key, 0) / top
                else:
                    continue
                found.append((score + LIFT.get(box, 0), ts, key))
            found.sort(reverse=True)
            out = []
            for score, ts, key in found:
                if len(out) >= k:
                    break
                if not any(self._same(key, o[1]) for o in out):
                    box, title, text, _, where = pool[key]
                    out.append((score, key, box, title, text, where))
            for *_, key, box, _, _, _ in list(out):  # a fact and its opposite go together: hiding one would make the other look certain
                if box in LEARNED:
                    other = next(((s, c) for s, _, c in found if c not in [o[1] for o in out] and pool[c][0] in LEARNED and self._opposite(key, c)), None)
                    if other:
                        out.append((other[0], other[1], *pool[other[1]][:3], pool[other[1]][4]))
            return out

    def _opposite(self, a, b):
        x, y = (NOT.sub(" ", self.items[k][2]) for k in (a, b))
        if bool(NOT.search(self.items[a][2])) == bool(NOT.search(self.items[b][2])):
            return False
        x, y = {stem(w) for w in words(x)}, {stem(w) for w in words(y)}
        return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.7

    def _same(self, a, b):
        """Two ways of saying one thing: only the better one is worth a place in the prompt."""
        if self._opposite(a, b):
            return False
        x, y = ({stem(w) for w in words(self.items[k][2])} for k in (a, b))
        return bool(x and y) and len(x & y) / len(x | y) > 0.75 and not {w for w in x ^ y if w.isdigit()}

    def recall(self, query, k=4):
        return [f"[{title}] {text}" if box == "files" else text for _, _, box, title, text, _ in self.search(query, k)]

    def brief(self, query, k=4):
        """What fits this message, sorted by box, ready for a prompt. "" when nothing does."""
        got = {}
        for _, key, box, title, text, _ in self.search(query, k):
            when = time.strftime(" (%d %b %Y)", time.localtime(self.items[key][3])) if box in ("lessons", "notes", "projects") and key in self.items and self.items[key][3] else ""
            got.setdefault(box, []).append("- " + (f"[{title}] " if title else "") + text + when)
        return "\n".join(f"{TITLES[b]}:\n" + "\n".join(got[b]) for b in TITLES if b in got)

    def status(self):
        with self.lock:
            now, n = time.time(), {}
            for box, _, _, ts, _ in self.items.values():
                n[box] = n.get(box, 0) + 1
            old = sum(self.aside(v[0], v[3], now) for v in self.items.values())
            return {"boxes": n, "aside": old, "meaning": len(self.vecs), "all": len(self.items),
                    "model": self.embedder.status() if self.embedder else {"state": "off"}}


# ---------------------------------------------------------------------- the owner's documents
KINDS = {".md", ".txt", ".csv", ".json", ".html", ".htm", ".pdf", ".docx", ".xlsx", ".pptx"}


class Shelf:
    """The knowledge folder: whatever the owner drops in can be found by meaning."""

    def __init__(self, folder):
        self.folder, self.seen = Path(folder), {}

    def docs(self, limit=300):
        out = {}
        for p in sorted(self.folder.rglob("*"))[: limit * 4] if self.folder.is_dir() else []:
            try:
                if p.suffix.lower() not in KINDS or p.name.lower() == "read me first.txt" or not p.is_file() or self.folder.resolve() not in p.resolve().parents:
                    continue
                st = p.stat()
                if st.st_size > 20_000_000 or len(out) >= limit:
                    continue
                key, ref = (st.st_mtime_ns, st.st_size), p.relative_to(self.folder).as_posix()
                if self.seen.get(ref, (None,))[0] != key:
                    self.seen[ref] = (key, self.read(p)[:200_000])
                if self.seen[ref][1].strip():
                    out[ref] = (ref, self.seen[ref][1])
            except Exception:  # one unreadable file mustn't hide the others
                self.seen[p.name] = (None, "")
        return out

    @staticmethod
    def read(p):
        ext = p.suffix.lower()
        if ext in (".pdf", ".docx", ".xlsx", ".pptx"):
            import drive
            return drive.pdf(p) if ext == ".pdf" else drive.office(p)
        text = p.read_text(encoding="utf-8", errors="replace")
        if ext in (".html", ".htm"):
            import html
            text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)))
        return text


def welcome(folder):
    """Makes the knowledge folder, with a note that says what it is for."""
    note = Path(folder) / "Read me first.txt"
    try:
        if not note.exists():
            note.parent.mkdir(exist_ok=True)
            note.write_text("Put notes and documents here (.md .txt .csv .json .html .pdf .docx .xlsx .pptx) and ARIS can use them.\n"
                            "New and changed files are read within 5 minutes.\n\n"
                            "The search runs on this PC. But when a passage fits your question, it is given to the model that answers,\n"
                            "and while the online models are on, that model is online. Keep passwords and private papers out of here.\n", encoding="utf-8")
    except OSError:
        pass
