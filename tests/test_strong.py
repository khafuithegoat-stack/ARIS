"""Strong models get the first word, a queue can't freeze ARIS, and Kaggle comparisons stay within the allowance. No network."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hive  # noqa: E402
import kaggle_link  # noqa: E402


def cloud(waits, wait=.5, health=None):
    """waits: {model: seconds before it says anything}"""
    c = hive.Cloud()
    c.c = dict(c.c, strong=["kimi", "glm"], strong_wait_s=wait, strong_rest_s=60, first_s=.3, roles={"default": ["small"]}, stall_s=5, deep_first_s=1)
    c.key, c.on, c.ids, c.health, c.keys, c.seen, c.asked = "k", True, list(waits), dict({m: .4 for m in waits}, **(health or {})), {}, time.time() + 1e6, []

    def sse(body, key=None, timeout=None):
        c.asked.append(body["model"])
        time.sleep(waits[body["model"]])
        yield {"choices": [{"delta": {"content": "from " + body["model"]}, "finish_reason": "stop"}]}
    c.sse = sse
    return c


class StrongTest(unittest.TestCase):
    def test_the_strong_one_answers_even_when_a_small_one_is_faster(self):
        c = cloud({"kimi": .3, "glm": 3, "small": 0})
        for role in ("coder", "writer", "researcher", "queen"):
            self.assertEqual(c.chat([], role, 0, 10), "from kimi")
        self.assertNotIn("small", c.asked)

    def test_a_queue_costs_one_wait_then_the_others_take_over(self):
        c, t = cloud({"kimi": 4, "glm": 4, "small": 0}), time.time()
        self.assertEqual(c.chat([], "coder", 0, 10), "from small")
        self.assertLess(time.time() - t, 2)
        t = time.time()
        self.assertEqual(c.chat([], "coder", 0, 10), "from small")
        self.assertLess(time.time() - t, .4)  # they rest, so the next step doesn't wait again
        self.assertEqual(c.asked.count("kimi"), 1)

    def test_a_model_that_failed_its_test_is_never_waited_for(self):
        c, t = cloud({"kimi": 4, "glm": .1, "small": 0}, health={"kimi": "no answer"}), time.time()
        self.assertEqual(c.chat([], "coder", 0, 10), "from glm")
        self.assertLess(time.time() - t, .5)
        self.assertNotIn("kimi", c.asked)
        c.health["kimi"], c.sse = .3, lambda body, key=None, timeout=None: iter([{"choices": [{"delta": {"content": "from " + body["model"]}}]}])
        self.assertEqual(c.chat([], "coder", 0, 10), "from kimi")  # it answers its test again, so it is back in front

    def test_the_real_list_against_todays_results(self):
        c = cloud({})
        c.c = hive.CFG["cloud"]
        c.health = {"moonshotai/kimi-k3.1-pro": "no answer", "z-ai/glm-5.3-flash": "no answer", "nvidia/nemotron-3-ultra-550b-a55b": "error 404",
                    "nvidia/nemotron-3.5-super-vl-120b-a12b": 1.2, "nvidia/nemotron-3.5-lightning-30b-a3b": .9, "qwen/qwen4-35b-a3b": 2.0}
        c.ids = list(c.health)
        self.assertEqual(c.strong(), ["nvidia/nemotron-3.5-super-vl-120b-a12b"])

    def test_quick_steps_never_wait_for_a_queue(self):
        c, t = cloud({"kimi": 3, "small": 0}, wait=2), time.time()
        self.assertEqual(c.chat([], "fast", 0, 10), "from small")
        self.assertLess(time.time() - t, 1)
        self.assertNotIn("kimi", c.resting)

    def test_a_queued_model_is_not_hung_up_on(self):
        c, seen = cloud({"kimi": 0}), []
        c.c["stall_s"] = 30
        c.sse = lambda body, key=None, timeout=None: seen.append(timeout) or iter([{"choices": []}])
        list(c.stream({"model": "kimi"}, None, None, 180, 180))
        self.assertEqual(seen, [180])


class KaggleTest(unittest.TestCase):
    def setUp(self):
        self.root, kaggle_link.ROOT = kaggle_link.ROOT, Path(tempfile.mkdtemp())

    def tearDown(self):
        kaggle_link.ROOT = self.root

    def test_compare_tests_each_page_and_stops_near_the_limit(self):
        used, sent = [0.0], []

        def post(url, body, token, timeout=60):
            if url.endswith("GetModelProxyQuotas"):
                self.assertEqual(token, "KGAT")
                return {"quotaBalances": [{"refillPeriod": "REFILL_PERIOD_DAILY", "quotaUsed": used[0], "totalQuotaAllowed": 10}]}
            if url.endswith("CreateDefaultModelProxyToken"):
                return {"token": "short", "baseUri": "https://proxy.example/models"}
            self.assertEqual((url, token), ("https://proxy.example/models/openapi/chat/completions", "short"))
            sent.append(body["model"])
            used[0] += 4
            return {"choices": [{"message": {"content": "Sure!\n```html\n<!doctype html><html>x</html>\n```"}}]}
        k = kaggle_link.Kaggle("KGAT", post)
        rows = kaggle_link.compare(k, "make a snake game", ["a/one", "b/two@default", "c/three", "d/four"], say=lambda *a: None, test=lambda f: ("ran", ["dead"] if "two" in f.name else []))
        self.assertEqual(sent, ["a/one", "b/two@default", "c/three"])
        self.assertEqual([r["verdict"] for r in rows], ["works", "broken: dead", "works"])
        page = next(kaggle_link.ROOT.rglob("one.html"))
        self.assertEqual(page.read_text(), "<!doctype html><html>x</html>")

    def test_no_key_says_what_to_do(self):
        with self.assertRaisesRegex(RuntimeError, "Add AI keys"):
            kaggle_link.Kaggle("")


if __name__ == "__main__":
    unittest.main()
