"""permissions.py: rules, risky actions always ask, the approval queue, the action log. Offline."""
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from permissions import Permissions, norm  # noqa: E402


def answer_soon(p, ans, delay=0.05):
    def go():
        for _ in range(100):
            if p.pending:
                p.answer(next(iter(p.pending)), ans)
                return
            time.sleep(delay)
    threading.Thread(target=go, daemon=True).start()


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.p = Permissions(Path(self.tmp) / "permissions.json", wait_s=5)

    def tearDown(self):
        self.p.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults(self):
        self.assertEqual(self.p.decide("Notepad.exe", "type")[0], "always")
        self.assertEqual(self.p.decide("PowerShell.exe", "type")[0], "ask")  # a terminal can run anything
        self.assertEqual(self.p.decide("chrome", "something_new")[0], "ask")

    def test_risky_actions_always_ask(self):
        for action in ("pay", "send", "delete", "sign_in", "submit"):
            self.assertEqual(self.p.decide("chrome", action)[0], "ask", action)
        self.p.set_rule("chrome:*", "always")
        self.assertEqual(self.p.decide("chrome", "type")[0], "always")
        self.assertEqual(self.p.decide("chrome", "send")[0], "ask")  # app-wide "always" never covers risky
        with self.assertRaises(ValueError):
            self.p.set_rule("*:pay", "always")
        self.p.set_rule("*:pay", "never")
        self.assertEqual(self.p.decide("chrome", "pay")[0], "never")

    def test_most_specific_rule_wins_and_rules_persist(self):
        self.p.set_rule("Chrome.exe:type", "never")
        self.assertEqual(self.p.decide("chrome", "type")[0], "never")
        self.assertEqual(self.p.decide("notepad", "type")[0], "always")
        again = Permissions(Path(self.tmp) / "permissions.json")
        self.assertEqual(again.decide("chrome", "type")[0], "never")
        again.close()
        self.p.set_rule("chrome:type", "default")
        self.assertEqual(self.p.decide("chrome", "type")[0], "always")
        self.assertEqual(json.loads((Path(self.tmp) / "permissions.json").read_text()), {})

    def test_bad_rules_are_refused(self):
        with self.assertRaises(ValueError):
            self.p.set_rule("chrome:type", "sometimes")
        with self.assertRaises(ValueError):
            self.p.set_rule("chrome", "never")

    def test_norm(self):
        self.assertEqual(norm("Windows Terminal.exe"), "windowsterminal")
        self.assertEqual(norm(""), "*")


class QueueAndLogTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.p = Permissions(None, wait_s=5, notify=self.seen.append)

    def tearDown(self):
        self.p.close()

    def test_allowed_and_blocked_are_logged(self):
        self.assertTrue(self.p.check("task 1", "notepad", "type", "hello"))
        self.p.set_rule("notepad:type", "never")
        self.assertFalse(self.p.check("task 1", "notepad", "type", "hello"))
        log = self.p.history()
        self.assertEqual([r["decision"] for r in log], ["blocked", "allowed"])
        self.assertEqual(log[0]["task"], "task 1")

    def test_ask_waits_for_the_owner(self):
        answer_soon(self.p, "yes")
        self.assertTrue(self.p.check("t", "chrome", "send", "email to Sam"))
        self.assertEqual(self.seen[0]["label"], "Send a message or email")
        self.assertTrue(self.seen[0]["risky"])
        answer_soon(self.p, "no")
        self.assertFalse(self.p.check("t", "chrome", "send", "email to Sam"))
        self.assertEqual(self.p.pending, {})

    def test_always_saves_a_rule_but_not_for_risky(self):
        answer_soon(self.p, "always")
        self.assertTrue(self.p.check("t", "powershell", "type", "dir"))
        self.assertEqual(self.p.decide("powershell", "type")[0], "always")
        answer_soon(self.p, "always")
        self.assertTrue(self.p.check("t", "chrome", "submit", "form"))
        self.assertEqual(self.p.decide("chrome", "submit")[0], "ask")  # yes this once only

    def test_stop_and_timeout_block(self):
        stop = threading.Event()
        threading.Timer(0.1, stop.set).start()
        self.assertFalse(self.p.check("t", "chrome", "pay", "$5", stop=stop))
        self.p.wait_s = 0.2
        self.assertFalse(self.p.check("t", "chrome", "pay", "$5"))
        self.assertEqual([r["by"] for r in self.p.history(2)], ["no answer in time", "stopped"])
        self.assertEqual(self.p.pending, {})

    def test_bad_answers(self):
        with self.assertRaises(ValueError):
            self.p.answer(1, "maybe")
        self.assertFalse(self.p.answer(99, "yes"))

    def test_view(self):
        v = self.p.view()
        self.assertIn("send", v["risky"])
        self.assertEqual(v["pending"], [])


if __name__ == "__main__":
    unittest.main()
