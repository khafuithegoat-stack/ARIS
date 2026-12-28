"""Easy messages get one direct answer, hard ones the team; slow models are overtaken. Stand-ins only, no network."""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hive  # noqa: E402


def cloud(models, **conf):
    """A Cloud whose models are {name: function(body) yielding text pieces}."""
    c = hive.Cloud()
    c.c = dict(c.c, first_s=0.3, quick_first_s=0.3, finish_s={"queen": 0.6}, rpm=1000, quick=list(models),
               roles={"default": list(models), "queen": list(models)}, **conf)
    c.key, c.on, c.ids, c.health, c.asked = "k", True, list(models), {m: 1.0 for m in models}, []

    def sse(body, key=None, timeout=None):
        c.asked.append(body["model"])
        for piece in models[body["model"]](body):
            yield {"choices": [{"delta": {"content": piece}}]}
    c.sse = sse
    return c


def slow(body):
    time.sleep(3)
    yield "late"


def crawl(body):
    yield "a"
    time.sleep(3)
    yield "b"


def good(body):
    yield "good "
    yield "answer"


def broken(body):
    raise urllib.error.HTTPError("u", 500, "x", {}, None)
    yield


class RaceTest(unittest.TestCase):
    def test_a_model_that_never_starts_is_overtaken_and_blamed(self):
        c, t = cloud({"slow": slow, "good": good}), time.time()
        self.assertEqual(c.chat([], "worker", 0, 10), "good answer")
        self.assertLess(time.time() - t, 1.5)
        self.assertGreater(c.health["slow"], 6)

    def test_a_queen_that_takes_too_long_to_finish_is_overtaken(self):
        c, t = cloud({"crawl": crawl, "good": good}), time.time()
        self.assertEqual(c.chat([], "queen", 0, 10), "good answer")
        self.assertLess(time.time() - t, 2)

    def test_a_quick_model_is_asked_alone(self):
        hive.CFG["hunt"] = {"on": False}  # the model hunter asks two on purpose
        self.addCleanup(hive.CFG.pop, "hunt")
        c = cloud({"good": good, "slow": slow})
        self.assertEqual(c.chat([], "queen", 0, 10), "good answer")
        self.assertEqual(c.asked, ["good"])

    def test_errors_move_to_the_next_model_and_all_failing_raises(self):
        self.assertEqual(cloud({"broken": broken, "good": good}).chat([], "queen", 0, 10), "good answer")
        with self.assertRaises(RuntimeError):
            cloud({"broken": broken}).chat([], "queen", 0, 10)

    def test_quick_streams_one_model_and_hides_thinking(self):
        def thinker(body):
            yield "<think>hmm"
            yield "</think>Hi"
            yield " there"
        seen = []
        self.assertEqual(cloud({"thinker": thinker}).quick([], seen.append), "Hi there")
        self.assertEqual(seen, ["Hi", "Hi there"])

    def test_a_model_without_the_no_thinking_switch_is_retried_without_it(self):
        def picky(body):
            if "chat_template_kwargs" in body:
                raise urllib.error.HTTPError("u", 400, "x", {}, None)
            yield "ok"
        c = cloud({"picky": picky})
        self.assertEqual(c.quick([]), "ok")
        self.assertNotIn("picky", c.dead)


class SizeTest(unittest.TestCase):
    def setUp(self):
        self.h = hive.Hive.__new__(hive.Hive)
        self.h.unattended, self.h.stop, self.h.on_text = False, threading.Event(), lambda t: None
        self.h.board = hive.Board(Path(tempfile.mkdtemp()) / "t.db")
        self.asked = []
        me = self

        class L:
            calls, reply = 0, "Hey!"
            cloud = type("C", (), {"active": True})()

            def quick(self, msgs, show=None):
                me.asked.append(msgs)
                self.calls += 1
                show(self.reply)
                return self.reply
        self.h.llm = L()
        self.h.plan = lambda goal, history=(): (_ for _ in ()).throw(LookupError("team"))

    def test_sizes(self):
        for g, want in {"hey": "chat", "Thanks!": "chat", "what's up": "chat", "what is the capital of Ghana?": "ask",
                        "write a caption for my bakery": "ask", "hi, research solar prices": "team",
                        "remember that my exam is on Friday": "team", "save it to a file": "team",
                        "build an app that tracks expenses": "team"}.items():
            self.assertEqual(self.h.size_up(g), want, g)
        self.h.unattended = True
        self.assertEqual(self.h.size_up("hey"), "team")

    def test_hey_takes_one_call(self):
        self.assertEqual(self.h.run("hey"), "Hey!")
        self.assertEqual(self.h.llm.calls, 1)

    def test_the_chat_so_far_is_included(self):
        self.h.run("make it shorter", [("write a poem", "Roses...")])
        self.assertEqual([m["content"] for m in self.asked[0][1:]], ["write a poem", "Roses...", "make it shorter"])

    def test_the_queen_can_call_the_team_and_the_marker_is_never_shown(self):
        shown = []
        self.h.on_text, self.h.llm.reply = shown.append, "NEEDS_TEAM"
        with self.assertRaises(LookupError):
            self.h.run("compare these two laptops for me")
        self.assertEqual(set(shown), {""})

    def test_team_can_be_forced(self):
        with self.assertRaises(LookupError):
            self.h.run("hey", team=True)
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
