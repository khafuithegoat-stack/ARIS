"""The shared core inside the Hive tab (hive.Core): cache, fresh runs, easy-step routing, the switch, fallback.

Stand-in models only: no network, no NVIDIA quota, no running ARIS needed."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hive  # noqa: E402

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
EASY = [{"role": "system", "content": "You are a worker."}, {"role": "user", "content": "Say hi to the user in one short line."}]
HARD = [{"role": "system", "content": "You are the queen."},
        {"role": "user", "content": "GOAL: Design a distributed caching architecture, analyze the trade-offs, write the code "
                                    "and prove it handles failover correctly across regions with benchmarks."}]


class FakeCloud:
    def __init__(self, active=True):
        self.active, self.calls = active, []

    def chat(self, messages, role, temperature, max_tokens, think=True, on_text=None, **how):
        self.calls.append(role)
        return json.dumps({"answer": f"cloud:{role}:{len(self.calls)}"})


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.saved_brain = json.loads(json.dumps(hive.CFG.get("brain", {})))
        hive.CFG.setdefault("brain", {}).update(cache=str(Path(self.tmp) / "cache.db"), hive=True)
        self.llm = hive.LLM()
        self.assertIsNotNone(self.llm.core)
        self.llm.cloud = FakeCloud()
        self.local_calls = []

        def local(messages, temp, schema=None, max_tokens=1200, model_key="default"):
            self.local_calls.append(model_key)
            return json.dumps({"answer": f"local:{len(self.local_calls)}"})
        self.llm.local = local
        self.llm.core.local_up = lambda: False

    def tearDown(self):
        self.llm.core.cache.close()
        hive.CFG["brain"] = self.saved_brain
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_same_request_is_answered_from_the_cache(self):
        a = self.llm.json(HARD, SCHEMA, "queen")
        b = self.llm.json(HARD, SCHEMA, "queen")
        self.assertEqual(a, b)
        self.assertEqual(self.llm.cloud.calls, ["queen"])
        self.assertEqual(self.llm.core.stats["cache_hits"], 1)
        self.assertEqual(self.llm.core.stats["saved"], 1)

    def test_fresh_run_skips_saved_answers_but_saves_the_new_one(self):
        first = self.llm.json(HARD, SCHEMA, "queen")
        self.llm.fresh = True
        second = self.llm.json(HARD, SCHEMA, "queen")
        self.llm.fresh = False
        self.assertNotEqual(first, second)
        self.assertEqual(self.llm.json(HARD, SCHEMA, "queen"), second)  # the fresh answer replaced the old one
        self.assertEqual(len(self.llm.cloud.calls), 2)

    def test_switch_off_means_no_cache_and_no_rerouting(self):
        hive.CFG["brain"]["hive"] = False
        self.llm.json(EASY, SCHEMA, "coder")
        self.llm.json(EASY, SCHEMA, "coder")
        self.assertEqual(self.llm.cloud.calls, ["coder", "coder"])  # role's own models, every time
        self.assertEqual(self.llm.core.stats["saved"], 0)

    def test_easy_step_goes_to_the_fast_models_when_local_is_down(self):
        self.llm.chat(EASY, "writer")
        self.assertEqual(self.llm.cloud.calls, ["fast"])
        self.assertEqual(self.llm.core.stats["fast"], 1)

    def test_easy_step_goes_to_local_when_it_is_already_running(self):
        self.llm.core.local_up = lambda: True
        self.llm.chat(EASY, "writer")
        self.assertEqual(self.local_calls, ["default"])
        self.assertEqual(self.llm.cloud.calls, [])

    def test_hard_step_keeps_the_roles_own_models(self):
        self.llm.chat(HARD, "queen")
        self.assertEqual(self.llm.cloud.calls, ["queen"])

    def test_critic_is_never_rerouted(self):
        self.llm.chat(EASY, "critic")
        self.assertEqual(self.llm.cloud.calls, ["critic"])

    def test_core_errors_fall_back_to_the_usual_path(self):
        def boom(*a):
            raise RuntimeError("router broke")
        self.llm.core.lane = boom
        self.llm.core.key = boom
        out = self.llm.json(EASY, SCHEMA, "coder")
        self.assertTrue(out["answer"].startswith("cloud:coder"))
        self.assertEqual(self.llm.core.stats["fallbacks"], 2)

    def test_without_nvidia_everything_stays_on_the_local_path(self):
        self.llm.cloud = FakeCloud(active=False)
        self.llm.chat(HARD, "queen")
        self.llm.chat(EASY, "coder")
        self.assertEqual(self.local_calls, ["queen", "coder"])

    def test_invalid_json_is_never_saved(self):
        replies = iter(["not json", json.dumps({"answer": "ok"})])
        self.llm.cloud.chat = lambda *a, **k: next(replies)
        self.assertEqual(self.llm.json(HARD, SCHEMA, "queen"), {"answer": "ok"})
        self.assertEqual(self.llm.core.stats["saved"], 1)  # only the valid one


if __name__ == "__main__":
    unittest.main()
