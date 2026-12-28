"""The critic's standards: files load, the right one is picked, workers don't see the examples, and the critic test counts fairly."""
import json, sys, tempfile, threading, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import benchmark, coder, hive, standards  # noqa: E402


class Standards(unittest.TestCase):
    def test_every_file_is_complete(self):
        kinds = standards.load()
        self.assertEqual(len(kinds), 8)
        for k, v in kinds.items():
            self.assertTrue(v["must"] and v["words"], k)
            self.assertEqual({x for x, _ in v["examples"]}, {"Good", "Weak"}, k)
            for x, body in v["examples"]:
                self.assertIn(f"Why it is {x.lower()}:", body, k)
            self.assertLess(len(standards.for_critic(k)), 7000, k)  # must also fit the small local model

    def test_the_benchmark_has_35_right_cases_of_every_kind(self):
        cases = benchmark.load()
        count = {k: sum(c["kind"] == k for c in cases) for k in standards.load()}
        self.assertEqual(count, dict.fromkeys(standards.load(), 35))
        self.assertEqual(len({c["task"] + c["good"] for c in cases}), 280)
        for k in count:
            if k != "webpage":  # those need a browser: python benchmark.py check
                self.assertEqual(benchmark.check(lambda *a: None, k), [])

    def test_the_critic_never_sees_the_case_it_is_tested_on(self):
        for c in benchmark.load():
            shown = standards.for_critic(c["kind"], task=c["task"])
            for t in (c["task"], c["good"], c["weak"]):
                if len(t) > 40:
                    self.assertNotIn(t, shown, c["id"])
        self.assertIn("A similar task", standards.for_critic("code", task="Write a Python function that splits a bill in cents between people"))

    def test_pick(self):
        for t, r, k in [("Write a WhatsApp message to a bakery", "writer", "message"), ("Fix the bug in login", "builder", "code"),
                        ("Build a landing page for a salon", "designer", "webpage"), ("Work out 15% of 240", "analyst", "answer")]:
            self.assertEqual(standards.pick(t, r), k)

    def hive(self, seen):
        h = hive.Hive()
        def answer(msgs, schema, *a, **k):
            seen.append(msgs)
            return {"pass": False, "feedback": "x"} if schema is hive.REVIEW_SCHEMA else {"thought": "", "action": "finish", "args": {}, "answer": "done", "facts": []}
        h.llm.json = h.llm._json = answer
        return h

    def test_critic_sees_examples_and_worker_sees_only_rules(self):
        seen = []; h = self.hive(seen); t = {"n": 1, "role": "writer", "task": "Write a WhatsApp message to a bakery", "deps": []}
        self.assertEqual(h.review(t, "hi"), (False, "x")); self.assertIn("Adom Pastries", seen[0][0]["content"])
        h.work("g", t, {}); worker = json.dumps(seen[1])
        self.assertIn("It asks for one easy thing", worker); self.assertNotIn("Adom Pastries", worker)

    def test_missing_folder_changes_nothing(self):
        old, standards.HOME = standards.HOME, Path("/nowhere")
        try:
            seen = []; self.hive(seen).review({"task": "x"}, "y"); self.assertNotIn("STANDARD FOR", seen[0][0]["content"].split("Reply ONLY")[1])
        finally:
            standards.HOME = old

    def test_the_score_is_fair_and_a_stopped_run_carries_on(self):
        keep, benchmark.OUT = benchmark.OUT, Path(tempfile.mkdtemp())
        quiet, calls = lambda *a: None, []
        try:
            r = benchmark.critic(lambda *a: (True, ""), 2, say=quiet)  # passes everything
            self.assertEqual((r["total"]["caught"], r["total"]["passed"], r["total"]["weak"], r["total"]["score"]), (0, 16, 16, 50))
            stop = threading.Event()

            def judge(task, words, kind, files):
                calls.append(task)
                if len(calls) == 5:
                    stop.set()
                if len(calls) == 3:
                    raise RuntimeError("down")
                return False, "flaw"
            r = benchmark.critic(judge, 2, say=quiet, stop=stop, at_once=1)
            self.assertTrue(r["stopped"])
            self.assertEqual((len(calls), r["total"]["no_answer"]), (5, 1))
            r = benchmark.critic(judge, 2, say=quiet, at_once=1)  # only what is missing is asked again
            self.assertEqual((len(calls), r["total"]["no_answer"], r["total"]["caught"], r["total"]["passed"]), (33, 0, 16, 0))
            self.assertIn("| code |", r["text"])
        finally:
            benchmark.OUT = keep

    def test_work_must_be_right_before_the_critic_is_asked(self):
        keep, benchmark.OUT = benchmark.OUT, Path(tempfile.mkdtemp())
        try:
            code, asked = {c["task"]: c for c in benchmark.load("code")}, []
            pick = lambda key: lambda task, kind: "```python\n" + code[task.split("\n\nReply")[0]][key] + "\n```"
            judge = lambda *a: (asked.append(1), (True, ""))[1]
            self.assertEqual(benchmark.work(pick("good"), judge, 4, "code", lambda *a: None)["good"], 4)
            self.assertEqual(benchmark.work(pick("weak"), judge, 4, "code", lambda *a: None)["good"], 0)
            self.assertEqual(len(asked), 4)
        finally:
            benchmark.OUT = keep

    def test_code_tab_judge_reads_the_level(self):
        s = coder.Session.__new__(coder.Session); got = []
        ask = lambda msgs, *a, **k: (got.append(msgs), {"content": '{"checks":[{"n":1,"ok":true,"why":"y"}]}'})[1]
        s.hub = type("H", (), {"brain": type("B", (), {"ask": staticmethod(ask)})()})(); s.stop = None; s.update = lambda *a, **k: None
        s.local = type("L", (), {"diffs": [], "ran": []})()
        self.assertEqual(s.judge({"goal": "Fix the bug", "worker": "builder"}, {}, ["It runs"], "ok")[0], True)
        self.assertIn("<good_example>", got[0][0]["content"]); self.assertIn("1. It runs", got[0][1]["content"])


if __name__ == "__main__":
    unittest.main()
