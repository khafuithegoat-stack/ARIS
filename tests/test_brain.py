"""Offline tests for brain.py. Stand-in backends play the models."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import brain
from brain import Brain, Cache, Spec, route, run_check, read_verdict, validate_schematic


class Script:
    """A stand-in backend: replies come from a function of (tier, messages); every call is recorded."""

    def __init__(self, reply, down=()):
        self.reply, self.down, self.calls = reply, set(down), []

    def __call__(self, tier, messages, temperature, max_tokens):
        if tier in self.down:
            raise RuntimeError(f"{tier} down")
        self.calls.append((tier, messages))
        return self.reply(tier, messages)

    def available(self, tier):
        return tier not in self.down


def is_judge(messages):
    return "strict critic" in messages[0]["content"]


def is_schematic(messages):
    return "schematic" in messages[0]["content"]


class CacheTests(unittest.TestCase):
    def test_put_get_and_hits(self):
        c = Cache()
        self.assertIsNone(c.get("k"))
        c.put("k", {"a": 1})
        self.assertEqual(c.get("k"), {"a": 1})
        self.assertEqual(c.stats(), {"entries": 1, "hits": 1})

    def test_expiry(self):
        c = Cache(ttl_s=1)
        c.put("k", "v")
        c.db.execute("UPDATE answers SET created = ?", (time.time() - 5,))
        self.assertIsNone(c.get("k"))
        self.assertEqual(c.stats()["entries"], 0)

    def test_persists_on_disk(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.db"
            a = Cache(p)
            a.put("k", [1, 2])
            a.close()
            b = Cache(p)
            self.assertEqual(b.get("k"), [1, 2])
            b.close()


class RouterTests(unittest.TestCase):
    def test_easy_goes_local(self):
        for p in ["Rewrite this sentence to sound friendlier: we are closed today.",
                  "Give me 5 hashtags for a cooking reel", "Summarize: the meeting moved to Friday."]:
            self.assertEqual(route(p)[0], "local", p)

    def test_medium_goes_cloud_fast(self):
        self.assertEqual(route("Compare SQLite and Postgres for a small app and explain how indexing differs, "
                               "then give a plan for migrating.")[0], "cloud_fast")

    def test_hard_goes_cloud_big(self):
        p = ("Design a distributed system architecture for a video platform, analyze the trade-offs, "
             "and write a server that handles concurrent uploads without race conditions.")
        self.assertEqual(route(p)[0], "cloud_big")

    def test_hint_and_spec_override(self):
        self.assertEqual(route("prove the theorem", hint="local")[0], "local")
        self.assertEqual(route("hi", spec=Spec(difficulty="cloud_big"))[0], "cloud_big")


class CheckTests(unittest.TestCase):
    def ok(self, c, a):
        return run_check(c, a)[0]

    def test_lengths(self):
        self.assertTrue(self.ok({"type": "max_chars", "value": 5}, "hello"))
        self.assertFalse(self.ok({"type": "max_chars", "value": 4}, "hello"))
        self.assertTrue(self.ok({"type": "min_words", "value": 2}, "two words"))
        self.assertFalse(self.ok({"type": "max_words", "value": 1}, "two words"))
        self.assertFalse(self.ok({"type": "max_lines", "value": 1}, "a\n\nb"))

    def test_include_regex_hashtags_emoji(self):
        self.assertTrue(self.ok({"type": "must_include", "value": ["ARIS"]}, "meet aris"))
        self.assertFalse(self.ok({"type": "must_not_include", "value": "delve"}, "let's delve"))
        self.assertTrue(self.ok({"type": "regex", "value": r"^Hook"}, "Hook: x"))
        self.assertFalse(self.ok({"type": "not_regex", "value": r"\?$"}, "why?"))
        self.assertTrue(self.ok({"type": "max_hashtags", "value": 2}, "a #one #two c#notatag"))
        self.assertFalse(self.ok({"type": "min_hashtags", "value": 3}, "#one #two"))
        self.assertFalse(self.ok({"type": "no_emoji", "value": None}, "fire \U0001F525"))
        self.assertTrue(self.ok({"type": "first_line_max_words", "value": 3}, "\nStop scrolling now\nrest of it"))

    def test_fields_and_json(self):
        a = {"title": "T", "body": "", "tags": [1, 2]}
        self.assertFalse(self.ok({"type": "fields", "value": ["title", "body"]}, a))
        self.assertTrue(self.ok({"type": "max_chars", "value": 1, "field": "title"}, a))
        self.assertTrue(self.ok({"type": "json_list_min", "value": 2, "field": "tags"}, a))
        self.assertFalse(self.ok({"type": "fields", "value": ["x"]}, "not json"))

    def test_unknown_check_fails(self):
        self.assertFalse(self.ok({"type": "vibes", "value": 1}, "x"))

    def test_verdict_missing_or_broken_is_fail(self):
        self.assertEqual(read_verdict("garbage", 2), [(False, "no usable verdict")] * 2)
        v = read_verdict('{"results": [{"n": 1, "pass": true, "why": "ok"}, {"n": 2, "pass": "yes"}]}', 2)
        self.assertEqual(v[0], (True, "ok"))
        self.assertFalse(v[1][0])


class SchematicTests(unittest.TestCase):
    def test_valid(self):
        spec, err = validate_schematic({"goal": "g", "steps": ["a", "b"], "judge": ["clear"],
                                        "checks": [{"type": "max_words", "value": 50},
                                                   {"type": "regex", "value": "(["},   # bad regex dropped
                                                   {"type": "max_chars", "value": "lots"},  # bad value dropped
                                                   {"type": "rm -rf", "value": 1}]})  # unknown type dropped
        self.assertIsNone(err)
        self.assertEqual(spec.checks, [{"type": "max_words", "value": 50}])

    def test_rejected(self):
        self.assertEqual(validate_schematic("x")[1], "not a JSON object")
        self.assertEqual(validate_schematic({"steps": []})[1], "no steps")
        self.assertEqual(validate_schematic({"steps": ["a"]})[1], "no benchmarks")


class PipelineTests(unittest.TestCase):
    def test_pass_first_time_then_cache_hit(self):
        s = Script(lambda t, m: "Short answer.")
        b = Brain(s, available=s.available)
        spec = Spec(checks=[{"type": "max_words", "value": 5}])
        r = b.run("Summarize this: hello", spec)
        self.assertTrue(r.passed)
        self.assertEqual(r.tier, "local")
        self.assertEqual(len(s.calls), 1)
        r2 = b.run("Summarize this: hello", spec)
        self.assertTrue(r2.cached)
        self.assertEqual(len(s.calls), 1)  # nothing paid twice
        self.assertEqual(b.stats["cache_hits"], 1)

    def test_retry_with_exact_feedback(self):
        def reply(t, m):
            return "fixed" if any("reviewer found" in x["content"] for x in m) else "way too many words here"
        s = Script(reply)
        b = Brain(s, available=s.available)
        r = b.run("Shorten: x", Spec(checks=[{"type": "max_words", "value": 1}]))
        self.assertTrue(r.passed)
        self.assertEqual(r.tiers_tried, ["local", "local"])
        self.assertIn("words (max 1)", s.calls[1][1][-1]["content"])

    def test_escalates_when_small_model_cannot(self):
        s = Script(lambda t, m: "ok" if t == "cloud_fast" else "nope nope nope")
        b = Brain(s, available=s.available)
        r = b.run("Shorten: x", Spec(checks=[{"type": "max_words", "value": 1}]))
        self.assertTrue(r.passed)
        self.assertEqual(r.tier, "cloud_fast")
        self.assertEqual(r.tiers_tried, ["local", "local", "cloud_fast"])
        self.assertEqual(b.stats["escalations"], 1)

    def test_failed_answers_are_not_cached(self):
        s = Script(lambda t, m: "always far too long")
        b = Brain(s, available=s.available)
        spec = Spec(checks=[{"type": "max_words", "value": 1}])
        r = b.run("Shorten: x", spec)
        self.assertFalse(r.passed)
        self.assertEqual(b.cache.stats()["entries"], 0)
        b.run("Shorten: x", spec)
        self.assertEqual(len(s.calls), 12)  # 2 runs x 3 tiers x 2 attempts: no cache hit for a failure

    def test_judge_checks_and_broken_judge_fails(self):
        verdict = {"value": '{"results": [{"n": 1, "pass": true, "why": "friendly"}]}'}
        s = Script(lambda t, m: verdict["value"] if is_judge(m) else "Hi there!")
        b = Brain(s, available=s.available, retries=0)
        spec = Spec(judge=["sounds friendly"])
        self.assertTrue(b.run("Say hi", spec, hint="local").passed)
        verdict["value"] = "I think it's fine"  # unusable verdict
        r = b.run("Say hi again", spec, hint="cloud_big")
        self.assertFalse(r.passed)
        self.assertIn("no usable verdict", r.report[-1]["why"])

    def test_judge_skipped_when_free_check_fails(self):
        s = Script(lambda t, m: "nope" if not is_judge(m) else '{"results": []}')
        b = Brain(s, available=s.available, retries=0)
        b.run("x", Spec(checks=[{"type": "must_include", "value": "yes"}], judge=["good"]), hint="cloud_big")
        self.assertFalse(any(is_judge(m) for _, m in s.calls))

    def test_higher_thought_big_plans_fast_executes(self):
        schematic = json.dumps({"goal": "explain", "steps": ["define", "example"],
                                "checks": [{"type": "max_words", "value": 30}], "judge": []})
        s = Script(lambda t, m: schematic if is_schematic(m) else "A short clear explanation.")
        b = Brain(s, available=s.available)
        hard = ("Design a distributed system architecture, analyze the trade-offs and prove the algorithm "
                "handles concurrency without race conditions.")
        r = b.run(hard)
        self.assertTrue(r.passed)
        self.assertEqual([t for t, _ in s.calls], ["cloud_big", "cloud_fast"])
        self.assertIn("1. define", s.calls[1][1][0]["content"])  # the worker sees the schematic
        b.run(hard + " ")  # different prompt, but the schematic for it is cached separately
        self.assertEqual(b.cache.stats()["entries"], 4)

    def test_tier_down_falls_through(self):
        s = Script(lambda t, m: "fine", down={"local"})
        b = Brain(s, available=s.available)
        r = b.run("Summarize: x", Spec(checks=[{"type": "max_words", "value": 3}]))
        self.assertEqual(r.tier, "cloud_fast")

    def test_cloud_down_hard_work_stays_local(self):
        s = Script(lambda t, m: "local did it", down={"cloud_fast", "cloud_big"})
        b = Brain(s, available=s.available)
        r = b.run("Design a distributed system architecture and prove it", Spec(checks=[{"type": "min_words", "value": 1}]))
        self.assertTrue(r.passed)
        self.assertEqual(r.tier, "local")

    def test_schema_answers(self):
        s = Script(lambda t, m: '```json\n{"title": "Hi", "body": "There"}\n```')
        b = Brain(s, available=s.available)
        r = b.run("x", Spec(schema={"title": "", "body": ""}, checks=[{"type": "fields", "value": ["title", "body"]}]))
        self.assertTrue(r.passed)
        self.assertEqual(r.answer["title"], "Hi")


class LiveLocalTest(unittest.TestCase):
    """Runs against LM Studio / llama-server only when it is up (ARIS_LIVE=1 or the server answers)."""

    def test_real_local_model(self):
        cfg = json.loads((Path(brain.ROOT) / "config.json").read_text(encoding="utf-8"))
        if not brain.local_up(cfg["base_url"]):
            self.skipTest("local model server is not running")
        call = brain.local_backend(cfg["base_url"], cfg["models"]["default"], timeout=300)
        b = Brain(lambda t, m, temp, mx: call(m, temp, mx), available=lambda t: t == "local", retries=1)
        r = b.run("Reply with exactly the word: ready", Spec(checks=[{"type": "must_include", "value": "ready"},
                                                                     {"type": "max_words", "value": 5}]),
                  use_cache=False)
        self.assertTrue(r.passed, r.report)


if __name__ == "__main__":
    unittest.main()
