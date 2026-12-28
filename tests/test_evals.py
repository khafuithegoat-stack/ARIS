"""The eval set itself must be sound: every task's checks are valid and a correct answer passes them."""
import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evals
from brain import Brain, Spec, run_check, CHECK_TYPES

# A known-good answer per task: proves each task's checks are passable (no impossible evals).
GOLD = {
    "rewrite-friendly": "Sorry, your order is running late. We're on it and will update you soon.",
    "summarize-3": "- Small models fail when nobody checks them\n- A critic plus one retry lifts quality\n- Caching makes repeats free",
    "tweet-limit": "Students: a free AI assistant that runs on your own laptop is here.",
    "hook-short": "You're overpaying for groceries by 30% and don't know it.",
    "json-extract": {"name": "Ama", "city": "Kumasi", "age": "24"},
    "classify": "negative",
    "math-word": "Day 2: 1500\nDay 3: 1875",
    "logic": "Yaw",
    "code-function": "```python\ndef is_palindrome(s):\n    t = [c.lower() for c in s if c.isalpha()]\n    return t == t[::-1]\n```",
    "code-explain": "It removes duplicates from xs. It keeps the order in which items first appear.",
    "plan-launch": "Day 1: a\nDay 2: b\nDay 3: c\nDay 4: d\nDay 5: e",
    "hard-design": "word " * 130,
}


class EvalSetTests(unittest.TestCase):
    def test_tasks_are_well_formed(self):
        ids = [t["id"] for t in evals.TASKS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 10)
        for t in evals.TASKS:
            for c in t["spec"].get("checks", []):
                self.assertIn(c["type"], CHECK_TYPES, t["id"])

    def test_gold_answers_pass_free_checks(self):
        for t in evals.TASKS:
            for c in t["spec"].get("checks", []):
                ok, why = run_check(c, GOLD[t["id"]])
                self.assertTrue(ok, (t["id"], c, why))

    def test_run_and_score_with_stand_in(self):
        def backend(tier, messages, temp, mx):
            if "strict critic" in messages[0]["content"]:
                n = messages[1]["content"].split("Criteria:\n")[1].split("\n\nAnswer:")[0].count("\n") + 1
                return json.dumps({"results": [{"n": i, "pass": True, "why": "ok"} for i in range(1, n + 1)]})
            prompt = messages[1]["content"]
            t = next(t for t in evals.TASKS if t["prompt"] == prompt)
            g = GOLD[t["id"]]
            return json.dumps(g) if isinstance(g, dict) else g
        b = Brain(backend, available=lambda t: True, higher_thought=False)
        res = evals.run(b, log=lambda m: None)
        s = evals.score(res)
        self.assertEqual(s["pass_rate"], 100.0, [r for r in res if not r["passed"]])
        self.assertEqual(s["tasks"], len(evals.TASKS))
        again = evals.score(evals.run(b, log=lambda m: None))
        self.assertEqual(again["cached"], len(evals.TASKS))  # a second run costs nothing
        self.assertEqual(again["calls"], 0)

    def test_score_counts_failures(self):
        s = evals.score([{"kind": "a", "passed": True, "tier": "local", "calls": 1, "cached": False},
                         {"kind": "a", "passed": False, "tier": "cloud_big", "calls": 4, "cached": False}])
        self.assertEqual((s["pass_rate"], s["by_kind"], s["calls"]), (50.0, {"a": "1/2"}, 5))


if __name__ == "__main__":
    unittest.main()
