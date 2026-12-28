"""The blanks harness (blanks.py) against a stand-in for llama-server: no model needed."""
import json
import re
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import blanks  # noqa: E402
import hands  # noqa: E402
import personal  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    """Types `wants` one piece at a time, the way the real server does under a grammar."""
    wants, slots, template, broken = "", [], "<|im_start|>", False

    def log_message(self, *a):
        pass

    def out(self, o, code=200):
        b = json.dumps(o).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.out({"total_slots": 4, "chat_template": Fake.template, "model_path": "m", "build_info": "1"})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if Fake.broken:
            return self.out({"error": "no"}, 500)
        if self.path.startswith("/slots"):
            Fake.slots.append(self.path.split("action=")[1])
            if "save" in self.path:
                (Path(Fake.dir) / body["filename"]).write_bytes(b"x")
            return self.out({"n_restored": 5})
        done = body["prompt"].split("<|im_start|>assistant\n")[-1] if "<|im_start|>assistant" in body["prompt"] else ""
        rest = Fake.wants[len(done):] if Fake.wants.startswith(done) else ""
        if body["n_predict"] == 1:
            rest = rest[:4]
            fits = [json.loads(o) for o in re.findall(r'"(?:[^"\\]|\\.)*"', body["grammar"])]
            while rest and not any(f.startswith(rest) for f in fits):
                rest = rest[:-1]
        self.out({"content": rest, "timings": {"predicted_n": 1, "prompt_n": 1}})


class BlanksTests(unittest.TestCase):
    def setUp(self):
        self.srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}/v1"
        self.dir = Fake.dir = tempfile.mkdtemp()
        Fake.slots, Fake.template, Fake.broken = [], "<|im_start|>", False
        self.b = blanks.Blanks(self.url, 10, keep=self.dir)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def step(self, action, args):
        Fake.wants = json.dumps({"thought": "", "action": action, "args": args}, ensure_ascii=False)
        return self.b.step([{"role": "system", "content": "s"}, {"role": "user", "content": "GOAL: x"}], hands.TOOLS, hands.LISTS)

    def test_every_kind_of_value(self):
        for act, args in (("open_app", {"name": "Notepad"}), ("media", {"command": "volume_down"}), ("list_windows", {}),
                          ("open_website", {"url": "https://ug.edu.gh/a?b=1"}), ("done", {"summary": 'Said "hi" {to} Kofi\nand Ama é'}),
                          ("search_web", {"query": "lofi", "site": "youtube"}), ("search_web", {"query": "lofi"})):
            self.assertEqual(self.step(act, args), {"thought": "", "action": act, "args": args})

    def test_every_tool_has_a_form(self):
        for name, doc in hands.TOOLS.items():
            if name != "list_windows":
                self.assertTrue(blanks.fields(doc, hands.LISTS.get(name)), name)

    def test_instructions_are_saved_once_then_loaded(self):
        self.assertTrue(self.b.fits())
        self.assertEqual(self.b.slot, 3)
        self.b.ready("rules")
        self.b.ready("rules")
        self.assertEqual(Fake.slots, ["save", "restore"])
        self.b.ready("new rules")  # changed: the old file goes
        self.assertEqual(len(list(Path(self.dir).glob("*.bin"))), 1)

    def test_other_chat_formats_are_left_alone(self):
        Fake.template = "[INST]"
        self.assertFalse(self.b.fits())

    def test_private_forms_ask_only_the_fields_of_that_move(self):
        forms = personal.forms(["search_mail", "read_mail", "answer"], {"11", "12"})
        self.assertEqual({k: [f[0] for f in v] for k, v in forms.items()}, {"search_mail": ["query"], "read_mail": ["id"], "answer": ["text"]})
        Fake.wants = '{"action": "read_mail", "id": "12"}'
        self.assertEqual(self.b.form([{"role": "user", "content": "x"}], forms), {"action": "read_mail", "id": "12"})


class FallbackTests(BlanksTests):
    """The same server through hive.LLM: any trouble means the normal way, never a failed job."""

    def llm(self):
        import hive
        self.hive = hive
        llm = hive.LLM.__new__(hive.LLM)
        llm.cloud, llm.wake, llm.calls = mock.Mock(active=False), None, 0
        llm.blanks_lock, llm.blanks_off = threading.Lock(), 0
        llm._json = mock.Mock(return_value={"normal": 1})
        return llm

    def ask(self, llm):
        Fake.wants = '{"thought": "", "action": "open_app", "args": {"name": "Notepad"}}'
        with mock.patch.dict(self.hive.CFG, {"base_url": self.url, "blanks": True}), mock.patch.object(self.hive, "SLOTS", Path(self.dir)):
            return llm.step_json([{"role": "system", "content": "s"}, {"role": "user", "content": "g"}], hands.SCHEMA, "fast", hands.TOOLS, hands.LISTS)

    def test_used_when_nvidia_is_off(self):
        llm = self.llm()
        self.assertEqual(self.ask(llm)["action"], "open_app")
        llm._json.assert_not_called()

    def test_trouble_means_the_normal_way(self):
        for broken, template in ((True, "<|im_start|>"), (False, "[INST]")):
            llm = self.llm()
            Fake.broken, Fake.template = broken, template
            self.assertEqual(self.ask(llm), {"normal": 1})
            self.assertGreater(llm.blanks_off, 0)

    def test_never_used_while_nvidia_is_on(self):
        llm = self.llm()
        llm.cloud.active = True
        llm.cloud.step.return_value = '{"thought": "", "action": "done", "args": {}}'
        self.assertEqual(self.ask(llm)["action"], "done")
        self.assertEqual(Fake.slots, [])


if __name__ == "__main__":
    unittest.main()
