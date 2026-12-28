"""Offline tests for content.py. Stand-in backends play the models."""
import json, sys, tempfile, time, unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import content
from brain import Brain
from content import (PLATFORMS, Queue, clips_spec, cut_clips, find_clips, load_taste, parse_transcript,
                     platform_spec, repurpose, seconds, stamp)

TASTE = """# Taste
## Voice
- Direct and plain.
## Hooks
- First line stops the scroll.
## Never use
- delve
- game-changer
"""

GOOD = {
    "x": {"post": "Small models can beat big ones when the harness does the steering. #AI"},
    "threads": {"post": "Structure beats size. A 4B model with checks shipped what a 70B model fumbled."},
    "linkedin": {"post": "Your model is not the bottleneck.\n\n" + "The harness is what decides quality. " * 12 + "#AI"},
    "instagram": {"caption": "Structure beats size.\nSmall model, strict checks.\n#ai #buildinpublic"},
    "tiktok": {"caption": "A 4B model with a critic beat my 70B setup. #ai #coding"},
    "youtube_shorts": {"title": "Why a tiny model beat a giant one", "description": "Structure beats size."},
    "youtube": {"title": "Small models, big results", "description": "How strict checks make small models useful. " * 8},
    "facebook": {"post": "Structure beats size: a small model with checks shipped the work. #ai"},
}

SOURCE = "Podcast: we found that small models with strict checks beat a big model on our content tasks."


def which(messages):
    sys_msg = messages[0]["content"]
    if "strict critic" in sys_msg:
        return "judge"
    for name, p in PLATFORMS.items():
        if f"You write the {p['label']}" in sys_msg:
            return name
    if "extract what matters" in sys_msg:
        return "brief"
    if "short-form video editor" in sys_msg:
        return "clips"
    return "?"


def all_pass_judge(messages):
    n = messages[1]["content"].split("Criteria:\n")[1].split("\n\nAnswer:")[0].count("\n") + 1
    return json.dumps({"results": [{"n": i, "pass": True, "why": "ok"} for i in range(1, n + 1)]})


class Stand:
    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def __call__(self, tier, messages, temperature, max_tokens):
        kind = which(messages)
        self.calls.append((tier, kind))
        if kind == "judge":
            return all_pass_judge(messages)
        r = self.replies[kind]
        return r(messages) if callable(r) else json.dumps(r) if isinstance(r, dict) else r


class TasteTests(unittest.TestCase):
    def test_parse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "taste.md"
            p.write_text(TASTE, encoding="utf-8")
            text, banned, criteria = load_taste(p)
        self.assertEqual(banned, ["delve", "game-changer"])
        self.assertEqual(criteria, ["Direct and plain.", "First line stops the scroll."])
        self.assertIn("Never use", text)

    def test_missing_file(self):
        self.assertEqual(load_taste("nope/taste.md"), ("", [], []))

    def test_repo_taste_guide_parses(self):
        text, banned, criteria = load_taste(content.ROOT / "taste.md")
        self.assertIn("delve", banned)
        self.assertTrue(criteria)


class PlatformTests(unittest.TestCase):
    def test_good_posts_pass_hard_limits(self):
        b = Brain(lambda *a: "", available=lambda t: True)
        for name, answer in GOOD.items():
            spec = platform_spec(name, banned=["delve"])
            spec.judge = []
            ok, report = b.check(answer, spec)
            self.assertTrue(ok, (name, [r for r in report if not r["pass"]]))

    def test_limits_enforced(self):
        b = Brain(lambda *a: "", available=lambda t: True)
        bad = [("x", {"post": "x" * 281}), ("x", {"post": "a #b #c #d"}),
               ("linkedin", {"post": "too short"}), ("instagram", {"caption": "#a #b #c #d #e #f"}),
               ("tiktok", {"caption": "no tags at all"}), ("youtube_shorts", {"title": "t" * 101, "description": "d"}),
               ("x", {"post": "Let's delve into it"}), ("x", {"wrong": "field"})]
        for name, answer in bad:
            spec = platform_spec(name, banned=["delve"])
            spec.judge = []
            self.assertFalse(b.check(answer, spec)[0], (name, answer))


class RepurposeTests(unittest.TestCase):
    def test_short_source_one_call_per_platform_plus_judge(self):
        s = Stand(dict(GOOD))
        b = Brain(s, available=lambda t: True)
        out = repurpose(b, SOURCE, ["x", "linkedin", "youtube"], taste_path="missing.md")
        self.assertTrue(all(r.passed for r in out.values()), {k: r.report for k, r in out.items()})
        self.assertEqual([k for _, k in s.calls], ["x", "judge", "linkedin", "judge", "youtube", "judge"])
        self.assertTrue(all(t == "local" for t, k in s.calls if k != "judge"))  # writing stays on the local model

    def test_long_source_condensed_once(self):
        brief = {"summary": "Small models with checks win.", "key_points": ["a", "b", "c"],
                 "quotes": ["structure beats size"], "audience": "builders"}
        prompts = []

        def x_reply(messages):
            prompts.append(messages[1]["content"])
            return json.dumps(GOOD["x"])
        s = Stand({"brief": brief, "x": x_reply, "threads": GOOD["threads"]})
        b = Brain(s, available=lambda t: True)
        out = repurpose(b, SOURCE * 100, ["x", "threads"], taste_path="missing.md")
        self.assertTrue(all(r.passed for r in out.values()))
        self.assertEqual(sum(k == "brief" for _, k in s.calls), 1)
        self.assertIn("structure beats size", prompts[0])
        self.assertLess(len(prompts[0]), 1000)  # platform prompts use the brief, not the 9k-char source

    def test_bad_post_is_fixed_on_retry(self):
        tries = {"n": 0}

        def x_reply(messages):
            tries["n"] += 1
            return json.dumps({"post": "y" * 400}) if tries["n"] == 1 else json.dumps(GOOD["x"])
        b = Brain(Stand({"x": x_reply}), available=lambda t: True)
        r = repurpose(b, SOURCE, ["x"], taste_path="missing.md")["x"]
        self.assertTrue(r.passed)
        self.assertEqual(tries["n"], 2)

    def test_unknown_platform(self):
        with self.assertRaises(ValueError):
            repurpose(Brain(Stand({}), available=lambda t: True), SOURCE, ["myspace"], taste_path="missing.md")


TRANSCRIPT = """[00:00] Welcome back to the show.
[00:12] Here's the thing nobody tells you about small models.
[00:31] They fail because nobody checks their work, not because they're small.
[00:55] So we built a critic that marks every answer.
[01:20] And the results surprised us.
[01:45] Thanks for listening.
"""

SRT = """1
00:00:01,000 --> 00:00:04,000
Hello there.

2
00:00:04,500 --> 00:00:09,000
Second line
continues here.
"""


class ShortsTests(unittest.TestCase):
    def test_time_helpers(self):
        self.assertEqual(seconds("01:23"), 83)
        self.assertEqual(seconds("1:02:03"), 3723)
        self.assertEqual(seconds("00:00:04,500"), 4.5)
        self.assertEqual(stamp(83), "1:23")
        self.assertEqual(stamp(3723), "1:02:03")

    def test_parse_timestamp_lines(self):
        segs = parse_transcript(TRANSCRIPT)
        self.assertEqual(len(segs), 6)
        self.assertEqual(segs[1][:2], (12, 31))
        self.assertTrue(segs[-1][1] > segs[-1][0])

    def test_parse_srt(self):
        segs = parse_transcript(SRT)
        self.assertEqual(segs, [(1.0, 4.0, "Hello there."), (4.5, 9.0, "Second line continues here.")])

    def test_clip_rules(self):
        v = clips_spec(total=105, n=2).validate
        self.assertEqual(v({"clips": [{"start": "0:12", "end": "0:55", "hook": "h"}]}), [])
        problems = " ".join(v({"clips": [
            {"start": "0:12", "end": "0:20", "hook": "h"},     # too short
            {"start": "1:30", "end": "3:00", "hook": "h"},     # past the end
            {"start": "0:15", "end": "0:50", "hook": ""},      # no hook, overlaps the first
        ]}))
        for expected in ("at most 2", "lasts 8s", "outside", "needs a hook", "overlap"):
            self.assertIn(expected, problems)
        self.assertEqual(v({"clips": "x"}), ["clips must be a non-empty list"])

    def test_find_clips_retries_bad_timing(self):
        replies = iter([{"clips": [{"start": "0:12", "end": "0:20", "hook": "h", "why": "w"}]},
                        {"clips": [{"start": "0:12", "end": "0:55", "hook": "Small models fail for one reason",
                                    "why": "contrarian"}]}])
        b = Brain(Stand({"clips": lambda m: json.dumps(next(replies))}), available=lambda t: True)
        r = find_clips(b, TRANSCRIPT, n=3)
        self.assertTrue(r.passed, r.report)
        self.assertEqual(r.answer["clips"][0]["end"], "0:55")

    def test_no_timestamps(self):
        with self.assertRaises(ValueError):
            find_clips(Brain(Stand({}), available=lambda t: True), "just words", 3)

    def test_cut_clips_builds_9x16_command(self):
        seen = []

        class Done:
            returncode, stderr = 0, ""

        def runner(cmd, **kw):
            seen.append(cmd)
            return Done()
        with tempfile.TemporaryDirectory() as d:
            out = cut_clips("ep1.mp4", [{"start": "0:12", "end": "0:55"}], d, runner=runner)
        self.assertEqual(out[0][2], "ok")
        cmd = seen[0]
        self.assertEqual(cmd[cmd.index("-ss") + 1], "12.0")
        self.assertEqual(cmd[cmd.index("-to") + 1], "55.0")
        self.assertIn("crop=ih*9/16:ih,scale=1080:1920", cmd)
        self.assertTrue(str(out[0][1]).endswith("ep1_clip01.mp4"))


class QueueTests(unittest.TestCase):
    def test_lifecycle_and_plan(self):
        q = Queue()
        a = q.add("x", {"post": "one"})
        b = q.add("x", {"post": "two"})
        c = q.add("linkedin", {"post": "three"}, passed=False, note="too short")
        self.assertEqual(q.approve([a, b, c]), 3)
        self.assertEqual(q.approve([a]), 0)  # only drafts can be approved
        self.assertEqual(q.reject([a]), 0)   # approved posts aren't drafts anymore
        start = datetime(2026, 12, 19, 10, 0)
        planned = q.plan({"x": 2, "linkedin": 1}, ["09:00", "13:00", "18:00"], start=start, days=3)
        self.assertEqual(planned, [(a, "x", "2026-12-19 13:00"), (b, "x", "2026-12-19 18:00"),
                                   (c, "linkedin", "2026-12-19 13:00")])
        self.assertEqual([p["id"] for p in q.due(datetime(2026, 12, 19, 13, 5))], [a, c])
        d = q.add("x", {"post": "four"})
        q.approve([d])
        self.assertEqual(q.plan({"x": 2}, ["09:00", "13:00", "18:00"], start=start, days=3),
                         [(d, "x", "2026-12-20 09:00")])  # x already has 2 posts on the 19th
        self.assertEqual(q.list("approved")[0]["content"], {"post": "one"})
        q.close()

    def test_drafts_never_scheduled(self):
        q = Queue()
        q.add("x", {"post": "draft"})
        self.assertEqual(q.plan({"x": 3}, ["09:00"], start=datetime(2026, 12, 19), days=2), [])
        self.assertEqual(q.due(datetime(2030, 1, 1)), [])


class StudioTests(unittest.TestCase):
    def studio(self, replies):
        b = Brain(Stand(replies), available=lambda t: True)
        return content.Studio(b, Queue(), {"platforms": ["x", "threads"]}, taste_path="missing.md")

    def test_repurpose_job_fills_queue(self):
        st = self.studio(dict(GOOD))
        st.post("repurpose", {"source": SOURCE, "platforms": ["x", "threads", "not-a-platform"]})
        for _ in range(100):
            if st.job["state"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(st.job["state"], "done", st.job)
        self.assertIn("2 drafts (2 passed", st.job["note"])
        v = st.view()
        self.assertEqual(sorted(p["platform"] for p in v["posts"]), ["threads", "x"])
        self.assertEqual(v["stats"]["calls"]["local"], 2)

    def test_one_job_at_a_time_and_input_checks(self):
        st = self.studio({})
        st.job = {"state": "running", "started": time.time()}
        with self.assertRaises(ValueError):
            st.post("repurpose", {"source": SOURCE})
        st.job = {"state": "idle"}
        for body in ({"source": "hi"}, {"source": SOURCE, "platforms": ["myspace"]}):
            with self.assertRaises(ValueError):
                st.post("repurpose", body)
        with self.assertRaises(ValueError):
            st.post("clips", {"transcript": "no stamps"})
        with self.assertRaises(ValueError):
            st.post("delete-everything", {})

    def test_edit_approve_plan(self):
        st = self.studio({})
        pid = st.q.add("x", {"post": "old"})
        st.post("edit", {"id": pid, "content": {"post": "new"}})
        self.assertEqual(st.q.list()[0]["content"], {"post": "new"})
        self.assertEqual(st.post("approve", {"ids": [pid]}), {"changed": 1})
        with self.assertRaises(ValueError):
            st.post("edit", {"id": pid, "content": {"post": "too late"}})  # approved posts are frozen
        self.assertEqual(st.post("plan", {}), {"planned": 1})


class LearningTests(unittest.TestCase):
    """Piece 19, step 1: approved posts (edited ones first) become style examples for the next drafts."""

    def test_examples_prefer_edited_then_newest_and_skip_drafts_and_rejects(self):
        q = Queue()
        a = q.add("x", {"post": "old approved"})
        b = q.add("x", {"post": "edited by owner"})
        c = q.add("x", {"post": "new approved"})
        d = q.add("x", {"post": "rejected"})
        q.add("x", {"post": "still a draft"})
        q.add("threads", {"post": "other platform"})
        q.edit(b, {"post": "edited by owner, in their words"})
        q.approve([a])
        time.sleep(0.01)
        q.approve([b])
        time.sleep(0.01)
        q.approve([c])
        q.reject([d])
        ex = q.examples("x", 2)
        self.assertEqual(ex, [{"post": "edited by owner, in their words"}, {"post": "new approved"}])
        self.assertEqual(q.examples("x", 0), [])
        self.assertEqual(q.learned(), {"x": 3})

    def test_examples_land_in_the_prompt_and_change_the_cache_key(self):
        seen = []

        def x_reply(messages):
            seen.append(messages[0]["content"])
            return json.dumps(GOOD["x"])
        b = Brain(Stand({"x": x_reply}), available=lambda t: True)
        repurpose(b, SOURCE, ["x"])
        repurpose(b, SOURCE, ["x"], examples=lambda p: [{"post": "My voice: short, blunt. #ai"}])
        self.assertEqual(len(seen), 2)  # the second run was not served from the cache
        self.assertNotIn("approved before", seen[0])
        self.assertIn("approved before", seen[1])
        self.assertIn("My voice: short, blunt.", seen[1])

    def test_long_examples_are_trimmed(self):
        text = content.examples_text([{"post": "y" * 5000}])
        self.assertLess(len(text), content.EXAMPLE_CHARS + 300)

    def test_old_database_is_upgraded_in_place(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "content.db"
            db = sqlite3.connect(str(path))
            db.execute("""CREATE TABLE posts (id INTEGER PRIMARY KEY, platform TEXT, content TEXT, source TEXT,
                status TEXT DEFAULT 'draft', due_at TEXT, created REAL, passed INTEGER, note TEXT)""")
            db.execute("INSERT INTO posts (platform, content, status, created) VALUES ('x', '{\"post\": \"kept\"}', 'approved', 1)")
            db.commit()
            db.close()
            q = Queue(path)
            self.assertEqual(q.examples("x"), [{"post": "kept"}])
            q.close()

    def test_studio_uses_approved_posts_and_reports_them(self):
        seen = []

        def x_reply(messages):
            seen.append(messages[0]["content"])
            return json.dumps(GOOD["x"])
        q = Queue()
        pid = q.add("x", {"post": "Owner-approved line. #ai"})
        q.approve([pid])
        st = content.Studio(Brain(Stand({"x": x_reply}), available=lambda t: True), q, {"platforms": ["x"]})
        st.post("repurpose", {"source": SOURCE, "platforms": ["x"]})
        for _ in range(100):
            if st.job.get("state") != "running":
                break
            time.sleep(0.02)
        self.assertIn("Owner-approved line.", seen[0])
        self.assertEqual(st.view()["learned"], {"x": 1})
        st2 = content.Studio(Brain(Stand({"x": x_reply}), available=lambda t: True), q, {"learn_examples": 0})
        self.assertEqual(st2.view()["learned"], {})


if __name__ == "__main__":
    unittest.main()
