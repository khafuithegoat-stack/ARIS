#!/usr/bin/env python3
"""Content pipeline: source -> brief -> one post per platform -> review queue -> schedule.
Plus shorts: timestamped transcript -> clip candidates -> 9:16 clips (when ffmpeg is installed).

Everything runs through brain.Brain, so easy writing stays on the local model, the critic holds every
post to the platform's hard limits and the taste guide, and repeated work comes from the cache.
Nothing is ever posted: posts wait in the queue until the owner approves them, and real posting
connectors are a later piece.

  python content.py repurpose FILE [--platforms x,linkedin]   draft posts from a transcript/article/idea
  python content.py clips TRANSCRIPT [--n 5] [--video FILE]   find short clips (and cut them if ffmpeg exists)
  python content.py queue [STATUS]                            list drafts / approved / posted
  python content.py approve ID [ID...]                        approve drafts for posting
  python content.py reject ID [ID...]
  python content.py plan [--days 7]                           give approved posts posting times
"""
import json, re, shutil, sqlite3, subprocess, sys, threading, time
from securedb import ProtectedSQLite
import config as config_loader
from datetime import datetime, timedelta
from pathlib import Path

import brain
from brain import Spec

ROOT = Path(__file__).resolve().parent


# ------------------------------------------------------------------ taste
def load_taste(path):
    """taste.md -> (full text for prompts, banned phrases, judge criteria)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return "", [], []
    banned, criteria, section = [], [], ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
        elif line.lstrip().startswith("- "):
            item = line.strip()[2:].strip()
            if not item:
                continue
            if section.startswith("never"):
                banned.append(item)
            elif section in ("hooks", "always", "voice"):
                criteria.append(item)
    return text.strip(), banned, criteria


# -------------------------------------------------------------- platforms
# Hard limits are programmatic checks (free); the rest is for the judge. Fields are what the model returns.
PLATFORMS = {
    "x": {"fields": ["post"], "label": "X (Twitter) post",
          "checks": [("max_chars", 280, "post"), ("max_hashtags", 2, "post")],
          "style": "One punchy post. Max 280 characters. 0-2 hashtags at the end."},
    "threads": {"fields": ["post"], "label": "Threads post",
                "checks": [("max_chars", 500, "post"), ("max_hashtags", 1, "post")],
                "style": "Conversational, max 500 characters, at most 1 topic tag."},
    "linkedin": {"fields": ["post"], "label": "LinkedIn post",
                 "checks": [("max_chars", 3000, "post"), ("min_words", 60, "post"), ("max_hashtags", 5, "post"),
                            ("first_line_max_words", 14, "post")],
                 "style": "Short first line as the hook (max 14 words), then short paragraphs with line breaks. "
                          "60-300 words. 0-5 hashtags at the end."},
    "instagram": {"fields": ["caption"], "label": "Instagram caption",
                  "checks": [("max_chars", 2200, "caption"), ("max_hashtags", 5, "caption"),
                             ("first_line_max_words", 12, "caption")],
                  "style": "Hook in the first line (max 12 words), 2-5 short lines, then up to 5 hashtags."},
    "tiktok": {"fields": ["caption"], "label": "TikTok caption",
               "checks": [("max_chars", 2200, "caption"), ("min_hashtags", 2, "caption"),
                          ("max_hashtags", 5, "caption"), ("max_words", 60, "caption")],
               "style": "Short caption (max 60 words) that adds to the video, 2-5 relevant hashtags."},
    "youtube_shorts": {"fields": ["title", "description"], "label": "YouTube Shorts title and description",
                       "checks": [("max_chars", 100, "title"), ("max_chars", 5000, "description"),
                                  ("max_words", 12, "title")],
                       "style": "Title max 12 words and 100 characters, curiosity without clickbait lies. "
                                "Description 1-3 sentences."},
    "youtube": {"fields": ["title", "description"], "label": "YouTube video title and description",
                "checks": [("max_chars", 100, "title"), ("max_chars", 5000, "description"),
                           ("min_words", 50, "description")],
                "style": "Title max 100 characters. Description: 2-sentence summary first, then key points."},
    "facebook": {"fields": ["post"], "label": "Facebook post",
                 "checks": [("max_chars", 1500, "post"), ("max_hashtags", 3, "post")],
                 "style": "Friendly, 40-200 words, at most 3 hashtags."},
}


EXAMPLE_CHARS = 700  # per example: enough to show voice and shape, short enough for a 4B model's prompt


def examples_text(examples):
    """Approved posts -> a prompt block. They teach voice and shape; the facts must still come from the source."""
    blocks = []
    for ex in examples:
        body = "\n".join(f"{k}: {v}" for k, v in ex.items()) if isinstance(ex, dict) else str(ex)
        blocks.append(body[:EXAMPLE_CHARS])
    if not blocks:
        return ""
    return ("Posts the owner approved before, for this platform (match their voice, length and shape; "
            "never reuse their facts or wording):\n" + "\n---\n".join(blocks))


def platform_spec(name, taste_text="", banned=(), criteria=(), examples=()):
    p = PLATFORMS[name]
    checks = [{"type": "fields", "value": p["fields"]}]
    checks += [{"type": t, "value": v, "field": f} for t, v, f in p["checks"]]
    for field in p["fields"]:
        if banned:
            checks.append({"type": "must_not_include", "value": list(banned), "field": field})
    judge = [f"Reads like a native {p['label']}, not a pasted summary",
             "Every claim comes from the source; nothing is invented"]
    judge += list(criteria)[:3]  # keep the judged call short: the top taste rules
    learned = examples_text(examples)
    system = (f"You write the {p['label']} for the owner's content.\n{p['style']}\n\n"
              + (f"Taste guide (follow it):\n{taste_text}" if taste_text else "")
              + (f"\n\n{learned}" if learned else ""))
    return Spec(goal=f"Write the {p['label']} from the source", checks=checks, judge=judge,
                schema={f: "string" for f in p["fields"]}, system=system, difficulty="local",
                temperature=0.7, max_tokens=900, name=f"platform:{name}")


# ------------------------------------------------------------------ brief
BRIEF_LIMIT = 6000  # chars of source a 4B model can handle well inside one prompt


def brief_spec():
    def validate(a):
        return [] if all(isinstance(x, str) for x in a.get("key_points", [])) else ["key_points must be strings"]
    return Spec(goal="Condense the source into a brief other writers can work from",
                steps=["Find the 3-7 most valuable ideas", "Copy 1-4 short quotable lines word for word",
                       "Say who it is for"],
                checks=[{"type": "fields", "value": ["summary", "key_points", "audience"]},
                        {"type": "json_list_min", "value": 3, "field": "key_points"},
                        {"type": "max_words", "value": 120, "field": "summary"}],
                schema={"summary": "string", "key_points": "list of strings", "quotes": "list of strings",
                        "audience": "string"},
                system="You extract what matters from long content. Never invent anything.",
                temperature=0.3, max_tokens=1200, validate=validate, name="brief")


def make_brief(b, source):
    """Long sources are condensed once (cached), so every platform prompt stays short."""
    if len(source) <= BRIEF_LIMIT:
        return None
    hint = "cloud_fast" if len(source) > 3 * BRIEF_LIMIT else None  # too long for the local context window
    r = b.run(f"Source:\n{source[:60000]}", brief_spec(), hint=hint)
    return r.answer if r.passed else None


def brief_text(brief):
    lines = [f"Summary: {brief.get('summary', '')}", "Key points:"]
    lines += [f"- {p}" for p in brief.get("key_points", [])]
    if brief.get("quotes"):
        lines += ["Quotes (exact):"] + [f'- "{q}"' for q in brief["quotes"]]
    if brief.get("audience"):
        lines.append(f"Audience: {brief['audience']}")
    return "\n".join(lines)


def repurpose(b, source, platforms, taste_path=None, kind="source", examples=None):
    """One source -> {platform: Result}. Each post is held to its platform spec by the critic.

    examples: optional platform -> list of approved posts (the learning loop); they change the prompt,
    so drafts written after new approvals are not served from the old cache."""
    taste_text, banned, criteria = load_taste(taste_path or ROOT / "taste.md")
    brief = make_brief(b, source)
    material = brief_text(brief) if brief else source
    out = {}
    for name in platforms:
        if name not in PLATFORMS:
            raise ValueError(f"unknown platform {name!r}; choose from {', '.join(PLATFORMS)}")
        prompt = f"Write it from this {kind}.\n\n{material}"
        learned = examples(name) if examples else ()
        out[name] = b.run(prompt, platform_spec(name, taste_text, banned, criteria, learned))
    return out


# ----------------------------------------------------------------- shorts
TIME = re.compile(r"\[?((?:\d{1,2}:)?\d{1,2}:\d{2})(?:[.,]\d+)?\]?")


def seconds(stamp):
    parts = [float(x) for x in str(stamp).strip("[]").replace(",", ".").split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def stamp(sec):
    sec = int(round(sec))
    return f"{sec // 3600:d}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:d}:{sec % 60:02d}"


def parse_transcript(text):
    """'[00:01:23] words' / '01:23 words' lines, or SRT blocks -> [(start_s, end_s, text)]."""
    segs = []
    blocks = re.split(r"\n\s*\n", text.strip())
    if blocks and re.search(r"-->", text):  # SRT / VTT
        for blk in blocks:
            lines = blk.splitlines()
            for i, line in enumerate(lines):
                m = re.search(r"([\d:.,]+)\s*-->\s*([\d:.,]+)", line)
                if m:
                    body = " ".join(l.strip() for l in lines[i + 1:] if l.strip())
                    segs.append((seconds(m.group(1)), seconds(m.group(2)), body))
                    break
        return [s for s in segs if s[2]]
    for line in text.splitlines():
        m = TIME.match(line.strip())
        if m:
            segs.append([seconds(m.group(1)), None, line.strip()[m.end():].strip(" -:")])
        elif segs and line.strip():
            segs[-1][2] += " " + line.strip()
    for i, s in enumerate(segs):
        s[1] = segs[i + 1][0] if i + 1 < len(segs) else s[0] + max(5.0, len(s[2].split()) / 2.5)
    return [tuple(s) for s in segs if s[2]]


def clips_spec(total, n, min_s=15, max_s=60):
    def validate(a):
        problems, spans = [], []
        clips = a.get("clips")
        if not isinstance(clips, list) or not clips:
            return ["clips must be a non-empty list"]
        if len(clips) > n:
            problems.append(f"give at most {n} clips, not {len(clips)}")
        for i, c in enumerate(clips, 1):
            try:
                s, e = seconds(c["start"]), seconds(c["end"])
            except Exception:
                problems.append(f"clip {i}: start/end must be timestamps like 1:23")
                continue
            if not (0 <= s < e <= total + 1):
                problems.append(f"clip {i}: {c['start']}-{c['end']} is outside the transcript (0:00-{stamp(total)})")
            elif not (min_s <= e - s <= max_s):
                problems.append(f"clip {i}: lasts {e - s:.0f}s, must be {min_s}-{max_s}s")
            if not str(c.get("hook", "")).strip():
                problems.append(f"clip {i}: needs a hook")
            spans.append((s, e, i))
        spans.sort()
        for (s1, e1, i1), (s2, e2, i2) in zip(spans, spans[1:]):
            if s2 < e1:
                problems.append(f"clips {i1} and {i2} overlap")
        return problems
    return Spec(goal=f"Pick up to {n} moments that work as stand-alone vertical shorts",
                steps=["Find moments with a strong opening line and a payoff",
                       f"Each clip {min_s}-{max_s} seconds, starting at a segment start",
                       "Write a hook caption (max 10 words) and why it works"],
                checks=[{"type": "fields", "value": ["clips"]}],
                judge=["Each clip makes sense on its own without the rest of the episode"],
                schema={"clips": "list of {start, end, hook, why}"},
                system="You are a short-form video editor who finds viral moments in long recordings.",
                temperature=0.4, max_tokens=1500, validate=validate, name=f"clips:{n}:{min_s}:{max_s}")


def find_clips(b, transcript, n=5):
    segs = parse_transcript(transcript)
    if not segs:
        raise ValueError("no timestamps found: lines should start like [01:23] or 01:23, or use SRT")
    total = segs[-1][1]
    listing = "\n".join(f"[{stamp(s)}-{stamp(e)}] {t}" for s, e, t in segs)
    hint = "cloud_fast" if len(listing) > 3 * BRIEF_LIMIT else None
    return b.run(f"Transcript ({stamp(total)} long):\n{listing[:60000]}", clips_spec(total, n), hint=hint)


def ffmpeg_cmd(video, start, end, out, vertical=True, exe="ffmpeg"):
    vf = ["-vf", "crop=ih*9/16:ih,scale=1080:1920"] if vertical else []
    return [exe, "-y", "-loglevel", "error", "-ss", str(seconds(start)), "-to", str(seconds(end)),
            "-i", str(video), *vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", str(out)]


def cut_clips(video, clips, out_dir, runner=subprocess.run, ffmpeg=None, vertical=True):
    """Cuts each clip (to 9:16 unless vertical=False). Returns [(clip, path or None, note)].
    ffmpeg: a path (e.g. the video editor's portable copy), else the one on PATH."""
    exe = ffmpeg or shutil.which("ffmpeg")
    if runner is subprocess.run and not exe:
        return [(c, None, "ffmpeg is not installed") for c in clips]
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    done = []
    for i, c in enumerate(clips, 1):
        out = out_dir / f"{Path(video).stem}_clip{i:02d}.mp4"
        try:
            r = runner(ffmpeg_cmd(video, c["start"], c["end"], out, vertical, exe or "ffmpeg"),
                       capture_output=True, text=True, timeout=600)
            ok = r.returncode == 0
            done.append((c, out if ok else None, "ok" if ok else (r.stderr or "ffmpeg failed")[-200:]))
        except Exception as e:
            done.append((c, None, str(e)[:200]))
    return done


# ------------------------------------------------------------------ queue
class Queue:
    """Drafts wait here until the owner approves them. Nothing is posted from here yet."""

    STATUSES = ("draft", "approved", "rejected", "posted", "failed")

    def __init__(self, path=":memory:"):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False) if str(path) == ":memory:" else ProtectedSQLite(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS posts (id INTEGER PRIMARY KEY, platform TEXT, content TEXT,
            source TEXT, status TEXT DEFAULT 'draft', due_at TEXT, created REAL, passed INTEGER, note TEXT)""")
        have = {r[1] for r in self.db.execute("PRAGMA table_info(posts)")}
        for col, kind in (("edited", "INTEGER DEFAULT 0"), ("decided", "REAL")):  # learning loop (added 2026-12-19)
            if col not in have:
                self.db.execute(f"ALTER TABLE posts ADD COLUMN {col} {kind}")
        self.db.commit()

    def add(self, platform, content, source="", passed=True, note=""):
        with self.lock:
            cur = self.db.execute("INSERT INTO posts (platform, content, source, created, passed, note) VALUES (?,?,?,?,?,?)",
                                  (platform, json.dumps(content, ensure_ascii=False), source[:200], time.time(),
                                   int(bool(passed)), note))
            self.db.commit()
            return cur.lastrowid

    def list(self, status=None):
        q = "SELECT id, platform, content, source, status, due_at, passed, note FROM posts"
        with self.lock:
            rows = self.db.execute(q + (" WHERE status=?" if status else "") + " ORDER BY COALESCE(due_at, ''), id",
                                   (status,) if status else ()).fetchall()
        keys = ("id", "platform", "content", "source", "status", "due_at", "passed", "note")
        return [dict(zip(keys, r), content=json.loads(r[2])) for r in rows]

    def set_status(self, ids, status, only_from=None):
        if status not in self.STATUSES:
            raise ValueError(status)
        with self.lock:
            n = 0
            for i in ids:
                q, args = "UPDATE posts SET status=?, decided=? WHERE id=?", [status, time.time(), i]
                if only_from:
                    q += " AND status=?"
                    args.append(only_from)
                n += self.db.execute(q, args).rowcount
            self.db.commit()
        return n

    def approve(self, ids):
        return self.set_status(ids, "approved", only_from="draft")

    def reject(self, ids):
        return self.set_status(ids, "rejected", only_from="draft")

    def edit(self, pid, content):
        """The owner's own wording: marks the post as edited, the strongest learning signal."""
        with self.lock:
            n = self.db.execute("UPDATE posts SET content=?, edited=1 WHERE id=? AND status='draft'",
                                (json.dumps(content, ensure_ascii=False), pid)).rowcount
            self.db.commit()
        return n

    def examples(self, platform, n=2):
        """Posts the owner approved (or posted) for this platform: ones they edited first, then the newest."""
        if n <= 0:
            return []
        with self.lock:
            rows = self.db.execute("SELECT content FROM posts WHERE platform=? AND status IN ('approved','posted') "
                                   "ORDER BY edited DESC, COALESCE(decided, created) DESC, id DESC LIMIT ?",
                                   (platform, n)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def learned(self):
        """platform -> how many approved posts it can learn from."""
        with self.lock:
            rows = self.db.execute("SELECT platform, COUNT(*) FROM posts WHERE status IN ('approved','posted') "
                                   "GROUP BY platform").fetchall()
        return dict(rows)

    def plan(self, per_day, times, start=None, days=7):
        """Gives approved posts without a time the next free slots: per platform, per_day[p] a day, at `times`."""
        start = start or datetime.now()
        with self.lock:
            taken = {(p, d) for p, d in self.db.execute(
                "SELECT platform, due_at FROM posts WHERE due_at IS NOT NULL AND status IN ('approved','posted')")}
            waiting = self.db.execute("SELECT id, platform FROM posts WHERE status='approved' AND due_at IS NULL "
                                      "ORDER BY id").fetchall()
            planned = []
            for pid, platform in waiting:
                slot = self._next_slot(platform, per_day.get(platform, 1), times, start, days, taken)
                if slot is None:
                    continue  # no room in the window: stays unscheduled
                taken.add((platform, slot))
                self.db.execute("UPDATE posts SET due_at=? WHERE id=?", (slot, pid))
                planned.append((pid, platform, slot))
            self.db.commit()
        return planned

    @staticmethod
    def _next_slot(platform, per_day, times, start, days, taken):
        """At most per_day posts per platform per day, at the first free configured time after start."""
        for d in range(days + 1):
            day = (start + timedelta(days=d)).date()
            prefix = day.strftime("%Y-%m-%d")
            if sum(p == platform and k.startswith(prefix) for p, k in taken) >= max(1, per_day):
                continue
            for t in sorted(times):
                hh, mm = map(int, t.split(":"))
                when = datetime(day.year, day.month, day.day, hh, mm)
                key = when.strftime("%Y-%m-%d %H:%M")
                if when > start and (platform, key) not in taken:
                    return key
        return None

    def due(self, now=None):
        now = (now or datetime.now()).strftime("%Y-%m-%d %H:%M")
        return [p for p in self.list("approved") if p["due_at"] and p["due_at"] <= now]

    def close(self):
        self.db.close()


# ----------------------------------------------------------------- studio
class Studio:
    """What the web UI talks to: one job at a time in the background, the queue, and actions.

    POST /content/<action> -> post(action, body);  GET /content -> view().
    """

    def __init__(self, brain_obj, queue, cfg, taste_path=None, log=None, editor=None, runner=subprocess.run):
        self.b, self.q, self.cfg, self.editor, self.runner = brain_obj, queue, cfg, editor, runner
        self.taste = taste_path or ROOT / cfg.get("taste", "taste.md")
        self.log = log or (lambda msg: None)
        self.lock = threading.Lock()
        self.job = {"state": "idle"}  # idle | running | done | error
        self.clips = []
        self.clip_source = None  # the editor export the clips were found in, so they can be cut from it
        self.cut = []            # [{"file", "hook"}] clips cut and ready to send to the editor

    def view(self):
        ed = None
        if self.editor is not None:
            try:
                ed = self.editor.view()
            except Exception as e:
                ed = {"installed": False, "error": str(e)[:200], "exports": []}
        return {"job": dict(self.job), "posts": self.q.list(), "clips": self.clips, "clip_source": self.clip_source,
                "cut": self.cut, "platforms": list(PLATFORMS), "chosen": self.cfg.get("platforms", list(PLATFORMS)),
                "stats": self.b.stats, "cache": self.b.cache.stats(), "editor": ed,
                "learned": self.q.learned() if int(self.cfg.get("learn_examples", 2)) > 0 else {}}

    def _examples(self, platform):
        return self.q.examples(platform, int(self.cfg.get("learn_examples", 2)))

    def _need_editor(self):
        if self.editor is None:
            raise ValueError("the video editor isn't connected")
        return self.editor

    def _drafts(self, results, label):
        passed = 0
        for name, r in results.items():
            passed += bool(r.passed)
            self.q.add(name, r.answer if isinstance(r.answer, dict) else {"text": str(r.answer)}, label,
                       r.passed, "" if r.passed else "; ".join(x["why"] for x in r.report if not x["pass"])[:300])
        return f"{len(results)} drafts ({passed} passed every check)"

    def _platforms(self, body):
        platforms = [p for p in body.get("platforms") or self.cfg.get("platforms", PLATFORMS) if p in PLATFORMS]
        if not platforms:
            raise ValueError("choose at least one platform")
        return platforms

    def _find(self, transcript, n, source):
        if not parse_transcript(transcript):  # fail fast, before starting a job
            raise ValueError("no timestamps found: lines should start like [01:23] or 01:23, or use SRT")

        def run():
            r = find_clips(self.b, transcript, n)
            self.clips = r.answer.get("clips", []) if isinstance(r.answer, dict) else []
            self.clip_source, self.cut = (source if r.passed else None), []  # clips that failed are never cut
            if not r.passed:
                raise ValueError("clips did not pass: " + "; ".join(x["why"] for x in r.report if not x["pass"])[:250])
            return f"{len(self.clips)} clips found" + (f" in {source}" if source else "")
        self._start(f"Finding up to {n} clips", run)

    def _start(self, what, fn):
        with self.lock:
            if self.job.get("state") == "running":
                raise ValueError("a content job is already running")
            self.job = {"state": "running", "what": what, "started": time.time()}

        def work():
            try:
                note = fn()
                self.job = {"state": "done", "what": what, "note": note, "secs": round(time.time() - self.job["started"])}
            except Exception as e:
                self.job = {"state": "error", "what": what, "note": str(e)[:300]}
                self.log(f"content job failed: {e}")
        t = threading.Thread(target=work, daemon=True)
        t.start()
        return t

    def post(self, action, body):
        if action == "repurpose":
            source = str(body.get("source", "")).strip()
            if len(source) < 20:
                raise ValueError("paste a transcript, article or idea (at least a sentence)")
            platforms = self._platforms(body)
            label = str(body.get("label", "")).strip()[:80] or source[:60]
            self._start(f"Drafting {len(platforms)} posts",
                        lambda: self._drafts(repurpose(self.b, source, platforms, self.taste, examples=self._examples), label))
            return {"ok": True}
        if action == "clips":
            transcript, n = str(body.get("transcript", "")), max(1, min(int(body.get("n", 5)), 12))
            self._find(transcript, n, None)
            return {"ok": True}
        # ---- the video editor
        if action == "editor-start":
            return {"url": self._need_editor().start()}
        if action == "export-posts":
            ed, base = self._need_editor(), str(body.get("base", ""))
            source, platforms = ed.export_source(base), self._platforms(body)
            title = ed.export(base)["title"]
            self._start(f"Drafting posts for {title}",
                        lambda: self._drafts(repurpose(self.b, source, platforms, self.taste, kind="finished video",
                                                       examples=self._examples),
                                             f"video: {title}"[:80]))
            return {"ok": True}
        if action == "export-clips":
            ed, base = self._need_editor(), str(body.get("base", ""))
            self._find(ed.export_transcript(base), max(1, min(int(body.get("n", 5)), 12)), base)
            return {"ok": True}
        if action == "cut":
            ed = self._need_editor()
            if not (self.clips and self.clip_source):
                raise ValueError("find clips in one of the editor's videos first")
            exe = ed.ffmpeg()
            if not exe and self.runner is subprocess.run:
                raise ValueError("Cutting clips needs ffmpeg, and none was found (not in the video editor's tools "
                                 "folder or on PATH). The clip list is kept: run the editor's setup.bat, or "
                                 "'scoop install ffmpeg' (about 80 MB), then press Cut again.")
            video, base = ed.best_video(self.clip_source), self.clip_source
            clips = list(self.clips)

            def run():
                done = cut_clips(video, clips, ROOT / self.cfg.get("clips_dir", "workspace/clips"),
                                 runner=self.runner, ffmpeg=exe, vertical="9x16" not in Path(video).name)
                self.cut = [{"file": str(p), "hook": c.get("hook", "")} for c, p, note in done if p]
                bad = [note for c, p, note in done if not p]
                return f"{len(self.cut)} clips cut from {base}" + (f"; {len(bad)} failed: {bad[0]}" if bad else "")
            self._start(f"Cutting {len(clips)} clips", run)
            return {"ok": True}
        if action == "send":
            ed = self._need_editor()
            files = [c["file"] for c in self.cut] if body.get("all") else [str(f) for f in body.get("files") or []]
            allowed = {c["file"] for c in self.cut}
            files = [f for f in files if f in allowed]  # only clips ARIS cut can be sent from here
            if not files:
                raise ValueError("cut some clips first")
            return {"sent": ed.send(files)}
        if action in ("approve", "reject"):
            ids = [int(i) for i in body.get("ids") or []]
            return {"changed": (self.q.approve if action == "approve" else self.q.reject)(ids)}
        if action == "edit":
            pid, content = int(body["id"]), body.get("content")
            if not isinstance(content, dict):
                raise ValueError("content must be an object")
            if not self.q.edit(pid, content):
                raise ValueError("only drafts can be edited")
            return {"ok": True}
        if action == "plan":
            planned = self.q.plan(self.cfg.get("posts_per_day", {}), self.cfg.get("post_times", ["09:00"]))
            return {"planned": len(planned)}
        raise ValueError(f"unknown action {action!r}")


# -------------------------------------------------------------------- CLI
def shown(content):
    return "\n".join(f"{k}: {v}" for k, v in content.items()) if isinstance(content, dict) else str(content)


def main(argv):
    cfg = config_loader.load(ROOT / "config.json")
    cc = cfg.get("content", {})
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]

    def opt(name, default=None):
        if name in args:
            i = args.index(name)
            val = args[i + 1]
            del args[i:i + 2]
            return val
        return default

    q = Queue(ROOT / cc.get("db", "content.db"))
    if cmd == "queue":
        for p in q.list(args[0] if args else None):
            flag = "" if p["passed"] else "  (did NOT pass all checks)"
            print(f"#{p['id']} [{p['status']}] {p['platform']} {p['due_at'] or ''}{flag}\n  "
                  + shown(p["content"]).replace("\n", "\n  "))
        return 0
    if cmd in ("approve", "reject"):
        n = (q.approve if cmd == "approve" else q.reject)([int(x) for x in args])
        print(f"{n} post(s) {cmd}d")
        return 0
    if cmd == "plan":
        for pid, platform, slot in q.plan(cc.get("posts_per_day", {}), cc.get("post_times", ["09:00"]),
                                          days=int(opt("--days", 7))):
            print(f"#{pid} {platform} -> {slot}")
        return 0

    cloud = None
    try:
        import hive
        cloud = hive.Cloud()
    except Exception as e:
        print(f"[content] NVIDIA client unavailable ({e}); local only")
    b = brain.from_config(cfg, cloud)
    if cmd == "repurpose":
        platforms = (opt("--platforms") or ",".join(cc.get("platforms", PLATFORMS))).split(",")
        path = Path(args[0])
        results = repurpose(b, path.read_text(encoding="utf-8"), platforms, ROOT / cc.get("taste", "taste.md"))
        for name, r in results.items():
            pid = q.add(name, r.answer, str(path), r.passed,
                        "" if r.passed else "; ".join(x["why"] for x in r.report if not x["pass"])[:300])
            print(f"\n#{pid} {name} ({'passed' if r.passed else 'NOT passed'}, {r.tier})\n" + shown(r.answer))
        print("\nReview with: python content.py queue draft   then approve the ones you like.")
        return 0
    if cmd == "clips":
        n, video = int(opt("--n", 5)), opt("--video")
        r = find_clips(b, Path(args[0]).read_text(encoding="utf-8"), n)
        clips = r.answer.get("clips", []) if isinstance(r.answer, dict) else []
        for c in clips:
            print(f"{c.get('start')}-{c.get('end')}  {c.get('hook')}\n   why: {c.get('why', '')}")
        if not r.passed:
            print("NOT passed: " + "; ".join(x["why"] for x in r.report if not x["pass"]))
        if video and r.passed:
            for c, out, note in cut_clips(video, clips, ROOT / cc.get("clips_dir", "workspace/clips")):
                print(f"{c['start']}-{c['end']}: {out or note}")
        return 0 if r.passed else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
