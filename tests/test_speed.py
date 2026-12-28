"""Kept-open connections, model re-tests, two-at-once answers and clearing full chats. Local stand-in servers only."""
import json, sys, tempfile, threading, time, unittest, unittest.mock, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coder, hive  # noqa: E402
hive.HEALTH = Path(tempfile.mkdtemp()) / "h.json"


class Api(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    links, down, asked = set(), set(), []

    def log_message(self, *a): pass

    def do_GET(self):
        b = json.dumps({"data": [{"id": "big"}, {"id": "small"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        Api.links.add(self.client_address)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Api.asked.append(body["model"])
        if body["model"] in Api.down:
            self.send_response(503); self.send_header("Content-Length", "4"); self.end_headers(); self.wfile.write(b"busy"); return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
        for t in ("hello ", "there"):
            d = b"data: " + json.dumps({"choices": [{"delta": {"content": t}}]}).encode() + b"\n\n"
            self.wfile.write(b"%x\r\n%s\r\n" % (len(d), d))
        d = b"data: [DONE]\n\n"
        self.wfile.write(b"%x\r\n%s\r\n0\r\n\r\n" % (len(d), d))


srv = ThreadingHTTPServer(("127.0.0.1", 0), Api)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()


def cloud(**conf):
    c = hive.Cloud()
    c.c = dict(c.c, base_url=f"http://127.0.0.1:{srv.server_port}/v1", rpm=1000, roles={"default": ["big", "small"]}, quick=["big", "small"], **conf)
    c.key, c.on, c.ids, c.health = "k", True, None, {}
    Api.links.clear(); Api.down.clear(); Api.asked.clear()
    return c


class Speed(unittest.TestCase):
    def test_one_connection_serves_many_calls(self):
        c = cloud()
        for _ in range(5):
            self.assertEqual("".join(d["choices"][0]["delta"]["content"] for d in c.sse({"model": "big"})), "hello there")
        self.assertEqual(len(Api.links), 1)

    def test_a_spare_connection_the_server_closed_is_replaced(self):
        c = cloud(); list(c.sse({"model": "big"}))
        for v in c.wire.idle.values():
            v[0][1].sock.shutdown(2)
        self.assertEqual(len(list(c.sse({"model": "big"}))), 2)

    def test_errors_keep_their_code(self):
        c = cloud(); Api.down.add("big")
        with self.assertRaises(urllib.error.HTTPError) as e:
            list(c.sse({"model": "big"}))
        self.assertEqual((e.exception.code, e.exception.read()), (503, b"busy"))

    def test_a_failed_model_comes_back_without_a_restart(self):
        c = cloud(retest_s=.2); c.tested = 0; Api.down.add("big")
        threading.Thread(target=c.retest, daemon=True).start()
        time.sleep(.6); self.assertEqual(c.health["big"], "error 503"); self.assertEqual(c.pick("code")[0], "small")
        Api.down.clear(); time.sleep(.6)
        self.assertIsInstance(c.health["big"], float); self.assertEqual(c.pick("code")[0], "big")

    def test_no_internet_at_start_marks_nothing_broken(self):
        c = cloud(); c.c["base_url"] = "http://127.0.0.1:9/v1"; c.health = {"big": 1.0}
        with unittest.mock.patch.object(hive.time, "sleep", lambda s: None):
            self.assertFalse(c.online(3))
        self.assertEqual(c.health, {"big": 1.0})

    def test_quick_answers_ask_two_and_survive_the_winner_breaking(self):
        c = cloud(); c.health = {"big": 1.0, "small": 1.0}
        def sse(body, key=None, timeout=None):
            if body["model"] == "big":
                yield {"choices": [{"delta": {"content": "half"}}]}
                raise OSError("dropped")
            time.sleep(.3); yield {"choices": [{"delta": {"content": "whole"}}]}
        c.sse, c.ids = sse, ["big", "small", "third"]
        c.c["roles"] = {"default": ["big", "small", "third"]}; c.c["quick"] = ["big", "small", "third"]
        out = []; t = threading.Thread(target=lambda: out.append(c.quick([])), daemon=True); t.start(); t.join(5)
        self.assertEqual(out, ["whole"])


class Hunting(unittest.TestCase):
    def test_fastest_wins_but_strength_counts_more_for_planning(self):
        c = cloud(); c.ids = ["big", "small"]; c.c["roles"] = {"default": ["big", "small"], "queen": ["big", "small"]}
        c.health = {"big": 3.0, "small": 2.0}
        self.assertEqual(c.pick("queen")[0], "big"); self.assertEqual(c.pick("fast")[0], "small")
        c.health["big"] = 9.0; self.assertEqual(c.pick("queen")[0], "small")

    def test_a_busy_model_is_left_at_once(self):
        c = cloud(); c.ids = ["big", "small"]; c.health = {"big": 1.0, "small": 1.0}
        def sse(body, key=None, timeout=None):
            if body["model"] == "big": raise urllib.error.HTTPError("u", 429, "x", {}, None)
            yield {"choices": [{"delta": {"content": "fine"}}]}
        c.sse = sse; t = time.time()
        self.assertEqual(c.chat([], "worker", 0, 10), "fine"); self.assertLess(time.time() - t, 2)
        self.assertEqual(c.switches[0]["why"], "busy"); self.assertLess(c.dead["big"] - time.time(), 31)

    def test_when_all_fail_it_looks_again(self):
        c = cloud(); c.ids = ["big", "small"]; c.health = {"big": 1.0, "small": 1.0}; n = []
        def sse(body, key=None, timeout=None):
            n.append(1)
            if len(n) <= 2: raise urllib.error.HTTPError("u", 503, "x", {}, None)
            yield {"choices": [{"delta": {"content": "back"}}]}
        c.sse = sse; self.assertEqual(c.chat([], "worker", 0, 10), "back")

    def test_missing_models_are_not_hammered(self):
        c = cloud(); c.ids = ["big"]; c.health = {"big": 1.0}; n = []
        def sse(body, key=None, timeout=None):
            n.append(1); raise urllib.error.HTTPError("u", 404, "x", {}, None); yield
        c.sse = sse
        with self.assertRaises(RuntimeError): c.chat([], "worker", 0, 10)
        self.assertEqual(len(n), 1)

    def test_new_strong_models_are_found_small_ones_are_not(self):
        c = cloud(); c.ids = ["big", "x/qwen9-90b", "x/gemma-3-4b-it", "x/nemotron-guard-30b", "x/ising-31b"]
        self.assertEqual(c.wanted("code"), ["big", "x/qwen9-90b"])

    def test_board_names_a_model_per_job(self):
        c = cloud(); c.ids = ["big", "small"]; c.health = {"big": 1.0, "small": "error 404"}
        self.assertEqual(c.board()["jobs"]["Coding"], ["big", 1.0])


class Clearing(unittest.TestCase):
    def talk(self):
        llm = type("L", (), {"cloud": type("C", (), {"active": True})(), "chat": lambda s, *a, **k: "SUMMARY"})()
        hive.CFG["chat"] = {"context_tokens": 1000}
        return hive.Talk(llm)

    def test_chat_is_cleared_at_the_chosen_level_and_keeps_the_newest(self):
        hive.CFG["auto_clear"] = {"on": True, "at": 75}
        t = self.talk(); t.reset(1)
        for i in range(5): t.add(f"q{i}", "x" * 400)
        time.sleep(.2); self.assertEqual(len(t.turns), 5)     # 66% full: untouched
        t.add("q5", "x" * 400); time.sleep(.3)
        self.assertEqual([q for q, _ in t.turns], ["(Summary of our chat so far)", "q3", "q4", "q5"]); self.assertEqual(t.turns[0][1], "SUMMARY")
        self.assertLess(t.used(), 75)

    def test_switched_off_waits_until_really_full(self):
        hive.CFG["auto_clear"] = {"on": False, "at": 75}
        t = self.talk(); t.reset(1)
        for i in range(6): t.add(f"q{i}", "x" * 400)
        time.sleep(.2); self.assertEqual(len(t.turns), 6)

    def test_new_chat_during_a_summary_is_left_alone(self):
        t = self.talk(); t.reset(1); t.turns = [("q", "a")] * 5
        t.llm.chat = lambda *a, **k: (t.reset(2), "S")[1]
        type(t.llm).chat = lambda s, *a, **k: (t.reset(2), "S")[1]
        self.assertFalse(t.shorten()); self.assertEqual(t.turns, [])

    def test_code_session_uses_the_setting(self):
        s = coder.Session.__new__(coder.Session); s.hub = type("H", (), {"cfg": {"context_tokens": 1000}})(); done = []
        s.compact = lambda: done.append(1); s.messages = [{"role": "user", "content": "x" * 2340}]  # 78%
        s.hub.auto_clear = lambda: (True, 75); s.fit(); self.assertEqual(len(done), 1)
        s.hub.auto_clear = lambda: (True, 85); s.fit(); self.assertEqual(len(done), 1)
        s.hub.auto_clear = lambda: (False, 75); s.fit(); self.assertEqual(len(done), 1)


if __name__ == "__main__":
    unittest.main()
