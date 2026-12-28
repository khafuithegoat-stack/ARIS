"""Models that get the JSON format wrong: what ARIS repairs, whom it asks next, and what survives when a worker breaks down."""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hive

STEP = hive.STEP_SCHEMA
GOOD = {"thought": "t", "action": "finish", "args": {}, "answer": "done", "facts": []}


class Repair(unittest.TestCase):
    def test_windows_paths(self):
        o = hive.parse_json(r'{"action": "open_file", "args": {"path": "C:\Users\PC\Desktop\snake.html"}}')
        self.assertEqual(o["args"]["path"], "C:\\Users\\PC\\Desktop\\snake.html")
        self.assertEqual(hive.parse_json(r'{"a": "C:\\Users\\x", "b": "\u00e9\n"}'), {"a": "C:\\Users\\x", "b": "\u00e9\n"})

    def test_two_steps_or_words_around(self):
        two = json.dumps(dict(GOOD, action="list_files")) + "\n" + json.dumps(GOOD)
        self.assertEqual(hive.parse_json(two)["action"], "list_files")
        self.assertEqual(hive.parse_json("Sure!\n" + json.dumps(GOOD) + "\nHope {that} helps"), GOOD)
        self.assertEqual(hive.parse_json('{"a": [1, 2,], }'), {"a": [1, 2]})

    def test_what_stays_refused(self):
        self.assertIsNone(hive.parse_json("Here is what I found."))
        self.assertIsNone(hive.parse_json('{"action": "write_file", "args": {"path": "a.html", "content": "<p>cut o'))
        self.assertIsNone(hive.parse_json('{"action": "write_file", "args": {"path": "a.html", "content": ""}}\n```html\n<p>cut o'))

    def test_only_harmless_fields_are_filled_in(self):
        self.assertEqual(hive.filled({"action": "list_files"}, STEP), {"thought": "", "args": {}, "answer": "", "facts": [], "action": "list_files"})
        self.assertEqual(hive.filled({"answer": "All done"}, STEP)["action"], "finish")
        self.assertEqual(hive.filled({"tool": "recall", "args": '{"query": "x"}'}, STEP)["args"], {"query": "x"})
        self.assertNotIn("action", hive.filled({"thought": "hmm"}, STEP))
        self.assertEqual(hive.filled({"feedback": "ok"}, hive.REVIEW_SCHEMA), {"feedback": "ok"})  # a verdict is never made up


class Retry(unittest.TestCase):
    def setUp(self):
        self.llm = hive.LLM.__new__(hive.LLM)
        self.llm.core, self.asked = None, []
        self.llm.cloud = type("C", (), {"active": True, "mine": threading.local()})()

    def says(self, *replies):
        left = list(replies)

        def chat(messages, role, temp, max_tokens, think=True, on_text=None, as_json=False, avoid=()):
            model = next(m for m in ("one", "two", "three", "four") if m not in avoid)
            self.asked.append((model, as_json))
            self.llm.cloud.mine.used = model
            return left.pop(0)
        self.llm.cloud.chat, self.llm.calls = chat, 0

    def test_another_model_is_asked_and_held_to_json(self):
        self.says("I looked at it and it is fine.", json.dumps(GOOD))
        self.assertEqual(self.llm._json([], STEP), GOOD)
        self.assertEqual(self.asked, [("one", False), ("two", True)])  # a file may follow a worker's first try

    def test_verdicts_and_plans_are_held_to_json_at_once(self):
        self.says('{"tasks": []}')
        self.llm._json([], hive.PLAN_SCHEMA, "queen")
        self.assertEqual(self.asked, [("one", True)])

    def test_plain_words_are_kept_for_the_critic(self):
        self.says(*["The exam timetable has three papers in the first week."] * 3)
        with self.assertRaises(hive.BadReply) as e:
            self.llm._json([], STEP)
        self.assertIn("three papers", e.exception.said)
        self.says(*['{"broken'] * 3)
        with self.assertRaises(hive.BadReply) as e:
            self.llm._json([], STEP)
        self.assertEqual(e.exception.said, "")


class Server(unittest.TestCase):
    """A stand-in for NVIDIA: one model refuses the JSON switch, one goes silent with it, one takes it."""

    def setUp(self):
        self.got = got = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                got.append((b["model"], "response_format" in b))
                if b["model"] == "refuses" and "response_format" in b:
                    self.send_response(400)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                text = "" if b["model"] == "silent" and "response_format" in b else json.dumps(GOOD)
                out = f"data: {json.dumps({'choices': [{'delta': {'content': text}, 'finish_reason': 'stop'}]})}\n\ndata: [DONE]\n\n".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.c = hive.Cloud()
        self.c.c = dict(self.c.c, base_url=f"http://127.0.0.1:{self.srv.server_port}", hunt=False)
        self.c.key, self.c.on = "k", True
        self.c.strong = lambda: []

    def ask(self, *models, **k):
        with mock.patch.object(self.c, "pick", lambda role: list(models)), mock.patch.object(hive.Cloud, "hunting", False, create=True):
            return self.c.chat([{"role": "user", "content": "JSON please"}], "writer", 0.2, 100, True, None, True, **k)

    def test_models_that_cannot_be_held_to_json_still_answer(self):
        for m in ("refuses", "silent"):
            self.got.clear()
            self.assertEqual(json.loads(self.ask(m)), GOOD)
            self.assertEqual(self.got, [(m, True), (m, False)])
            self.ask(m)
            self.assertEqual(self.got[-1], (m, False))  # remembered
        self.got.clear()
        self.ask("takes")
        self.assertEqual(self.got, [("takes", True)])

    def test_the_model_that_got_it_wrong_is_passed_over(self):
        self.ask("takes", "other", avoid=("takes",))
        self.assertEqual((self.got[-1][0], self.c.mine.used), ("other", "other"))
        self.ask("takes", avoid=("takes",))  # nobody else left
        self.assertEqual(self.got[-1][0], "takes")


class Breakdown(unittest.TestCase):
    """One worker fails; the others' work must survive, and the answer must say what is missing."""

    def go(self, work, review=lambda t: True, n=2):
        h = hive.Hive.__new__(hive.Hive)
        h.board, h.unattended, h.stop, h.on_text, h.looked = hive.Board(":memory:"), False, threading.Event(), lambda t: None, threading.local()
        h.made, h.saved, h.owned, h.pc_proof, h.spoken = None, set(), {}, "", False
        h.llm = type("L", (), {"calls": 0, "cloud": type("C", (), {"active": True, "used": "x"})(), "chat": lambda s, *a, **k: "Together."})()
        h.plan = lambda goal, history=(): [{"n": i, "role": "writer", "task": f"part {i}", "steps": [], "done_when": [], "deps": []} for i in range(1, n + 1)]
        h.work = lambda goal, t, results, fb="", tries=0: work(t["n"], fb)
        h.evidence = lambda name, task="": ("", [])
        h.page_to_change = lambda goal: None
        h.check_reply = lambda *a, **k: (True, "", False)

        def judge(t, result, **k):
            h.looked.down = False
            return review(t["n"]), "wrong total"
        h.review = judge
        self.h = h
        return h.run("do the parts", team=True)

    @staticmethod
    def broken(n, fb):
        if n == 2:
            raise hive.BadReply("the AI models kept answering in the wrong format")
        return "result"

    def test_the_other_part_survives(self):
        self.assertIn("(Not done, because it broke down: part 2)", self.go(self.broken))
        self.assertEqual(self.h.checked, "partly done")

    def test_when_nothing_was_done_it_says_so(self):
        with self.assertRaises(hive.BadReply):
            self.go(lambda n, fb: self.broken(2, fb))

    def test_a_fix_that_breaks_down_keeps_the_first_version(self):
        def work(n, fb):
            return self.broken(2, fb) if fb else "first version"
        answer = self.go(work, lambda n: False, 1)
        self.assertIn("first version", answer)
        self.assertIn("wrong total", answer)
        self.assertEqual(self.h.checked, "the Critic isn't satisfied")

    def test_stop_is_still_stop(self):
        def work(n, fb):
            self.h_stop = True
            raise RuntimeError("Stopped by you.")
        with self.assertRaises(RuntimeError) as e:
            self.go(work)
        self.assertIn("Stopped", str(e.exception))


if __name__ == "__main__":
    unittest.main()
