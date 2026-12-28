"""pilot.py (computer control) with a fake screen and scripted vision replies: no real input, no NVIDIA."""
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from permissions import Permissions  # noqa: E402
from pilot import Pilot, parse, risk_of  # noqa: E402
from tasks import Tasks  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nfake"


class FakeScreen:
    def __init__(self, front="notepad"):
        self.did, self.front = [], front

    def shot(self, path=None, grid=0):
        return PNG, 1280, 720

    def front_app(self):
        return self.front

    def windows(self):
        return [{"title": "Untitled - Notepad", "app": "notepad"}]

    def click(self, x, y, button="left", double=False):
        self.did.append(("click", x, y, button, double))

    def move(self, x, y):
        self.did.append(("move", x, y))

    def drag(self, *a):
        self.did.append(("drag",) + a)

    def scroll(self, x, y, clicks):
        self.did.append(("scroll", x, y, clicks))

    def type(self, text):
        self.did.append(("type", text))

    def keys(self, combo):
        self.did.append(("keys", combo))

    def open_app(self, name):
        self.did.append(("open_app", name))
        return name.title()

    def open_url(self, url):
        self.did.append(("open_url", url))

    def focus(self, title):
        self.did.append(("focus", title))
        return title

    def zoom(self, x1, y1, x2, y2):
        self.did.append(("zoom", x1, y1, x2, y2))
        return b"\x89PNG\r\n\x1a\nzoom", 600, 400


class TakenOver(Exception):
    pass


class GrabbyScreen(FakeScreen):
    """The owner grabs the mouse after `after` checks, or while typing."""
    def __init__(self, after=99, during_type=False):
        super().__init__()
        self.checks, self.after, self.during_type, self.marks = 0, after, during_type, 0

    def mark(self):
        self.marks += 1

    def taken_over(self):
        self.checks += 1
        return self.checks > self.after

    def type(self, text):
        if self.during_type:
            raise TakenOver()
        super().type(text)


class Script:
    def __init__(self, *steps):
        self.steps, self.prompts = [json.dumps(s) if isinstance(s, dict) else s for s in steps], []

    def __call__(self, messages):
        self.prompts.append(messages[0]["content"][0]["text"])
        assert messages[0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
        return self.steps.pop(0)


def auto_answer(perms, ans):
    def go():
        for _ in range(200):
            if perms.pending:
                perms.answer(next(iter(perms.pending)), ans)
                return
            time.sleep(0.02)
    threading.Thread(target=go, daemon=True).start()


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.perms = Permissions(None, wait_s=3)
        self.tasks = Tasks()
        self.screen = FakeScreen()

    def tearDown(self):
        self.perms.close()
        self.tasks.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_goal(self, script, goal="Write hello in Notepad"):
        task = self.tasks.start("operator", goal)
        out = Pilot(self.screen, script, self.perms, self.tmp, max_steps=6, settle_s=0).run(goal, task)
        return out, self.tasks.list()[0]

    def test_happy_path_steps_screenshots_and_log(self):
        script = Script({"thought": "Notepad is open", "action": "click", "x": 400, "y": 300},
                        {"thought": "Type the text", "action": "type", "text": "hello"},
                        {"thought": "Finished", "action": "done", "summary": "Typed hello into Notepad."})
        out, row = self.run_goal(script)
        self.assertEqual(out, "done")
        self.assertEqual(self.screen.did, [("click", 400.0, 300.0, "left", False), ("type", "hello")])
        self.assertEqual((row["state"], row["summary"]), ("done", "Typed hello into Notepad."))
        self.assertEqual(len(list(Path(self.tmp).glob("task*.png"))), 3)
        self.assertTrue(any(s["image"] for s in row["steps"]))
        self.assertIn("click at 400,300", script.prompts[1])  # the model sees its own history
        self.assertEqual([r["decision"] for r in self.perms.history()].count("done"), 2)

    def test_risky_step_waits_for_the_owner_and_no_blocks_it(self):
        auto_answer(self.perms, "no")
        script = Script({"thought": "Click the Send button", "action": "click", "x": 900, "y": 650, "risk": "none"},
                        {"thought": "Owner said no", "action": "ask", "summary": "Should I send it later?"})
        out, row = self.run_goal(script, "Email Sam")
        self.assertEqual(out, "ready")
        self.assertEqual(self.screen.did, [])  # the click never happened
        self.assertEqual((row["state"], row["summary"]), ("ready", "Should I send it later?"))
        self.assertIn("NOT ALLOWED", script.prompts[1])
        self.assertEqual(self.perms.history()[0]["action"], "send")  # caught by the word check

    def test_risky_step_runs_after_yes(self):
        auto_answer(self.perms, "yes")
        script = Script({"thought": "Submit the form", "action": "click", "x": 10, "y": 10, "risk": "submit"},
                        {"action": "done", "summary": "Submitted."})
        out, _ = self.run_goal(script)
        self.assertEqual(out, "done")
        self.assertEqual(self.screen.did[0][0], "click")

    def test_terminal_typing_asks_first(self):
        self.screen.front = "powershell"
        auto_answer(self.perms, "no")
        script = Script({"thought": "Run a command", "action": "type", "text": "dir"},
                        {"action": "done", "summary": "Gave up."})
        self.run_goal(script)
        self.assertEqual(self.screen.did, [])

    def test_never_rule_blocks_without_asking(self):
        self.perms.set_rule("*:open_app", "never")
        script = Script({"thought": "Open Paint", "action": "open_app", "app": "paint"}, {"action": "done", "summary": "x"})
        self.run_goal(script)
        self.assertEqual(self.screen.did, [])
        self.assertEqual(self.perms.pending, {})

    def test_stop_button(self):
        task = self.tasks.start("operator", "loop")

        def vision(messages):
            self.tasks.request_stop(task.id)
            return json.dumps({"thought": "x", "action": "click", "x": 1, "y": 1})
        out = Pilot(self.screen, vision, self.perms, self.tmp, settle_s=0).run("loop", task)
        self.assertEqual(out, "stopped")
        self.assertEqual(self.screen.did, [])
        self.assertEqual(self.tasks.list()[0]["summary"], "Stopped by you.")

    def test_garbage_replies_end_the_run(self):
        out, row = self.run_goal(Script("I think I should click", "still not json"))
        self.assertEqual(out, "stopped")
        self.assertIn("usable action", row["summary"])

    def test_step_limit_and_repeat_warning(self):
        same = {"thought": "try", "action": "keys", "keys": "ctrl+s"}
        script = Script(*[same] * 6)
        out, row = self.run_goal(script)
        self.assertEqual(out, "stopped")
        self.assertIn("6 steps", row["summary"])
        self.assertTrue(any("same thing three times" in p for p in script.prompts))

    def test_bad_url_is_refused_not_opened(self):
        script = Script({"thought": "open", "action": "open_url", "url": "file:///C:/Windows"}, {"action": "done", "summary": "x"})
        self.run_goal(script)
        self.assertEqual(self.screen.did, [])
        self.assertIn("failed", self.perms.history()[0]["result"])


class PhaseTwoTests(unittest.TestCase):
    """Zoom, the owner taking over the mouse, and Code tab entries in the action log."""
    setUp, tearDown, run_goal = PilotTests.setUp, PilotTests.tearDown, PilotTests.run_goal

    def test_zoom_sends_a_close_up_next_time(self):
        seen = []

        def vision(messages):
            seen.append(messages[0]["content"])
            return json.dumps([{"thought": "tiny text", "action": "zoom", "x": 10, "y": 20, "x2": 210, "y2": 120},
                               {"action": "done", "summary": "Read it."}][len(seen) - 1])
        task = self.tasks.start("operator", "read")
        out = Pilot(self.screen, vision, self.perms, self.tmp, settle_s=0).run("read", task)
        self.assertEqual(out, "done")
        self.assertEqual(self.screen.did, [("zoom", 10, 20, 210, 120)])
        self.assertEqual(len(seen[0]), 2)
        self.assertEqual(len(seen[1]), 4)  # text, screenshot, note, close-up
        self.assertIn("(10,20)-(210,120)", seen[1][2]["text"])
        self.assertTrue(list(Path(self.tmp).glob("*-zoom.png")))
        self.assertEqual(self.perms.history(), [])  # looking needs no approval

    def test_owner_moving_the_mouse_between_steps_stops_it(self):
        self.screen = GrabbyScreen(after=1)
        script = Script({"thought": "a", "action": "click", "x": 1, "y": 1}, {"thought": "b", "action": "click", "x": 2, "y": 2})
        out, row = self.run_goal(script)
        self.assertEqual(out, "stopped")
        self.assertIn("You moved the mouse", row["summary"])
        self.assertEqual(len(self.screen.did), 1)

    def test_owner_grabbing_the_mouse_mid_action_stops_it(self):
        self.screen = GrabbyScreen(during_type=True)
        out, row = self.run_goal(Script({"thought": "t", "action": "type", "text": "hello"}))
        self.assertEqual(out, "stopped")
        self.assertIn("You moved the mouse", row["summary"])
        self.assertEqual(self.perms.history()[0]["result"], "you took over the mouse")

    def test_answering_an_approval_with_the_mouse_is_not_a_takeover(self):
        self.screen = GrabbyScreen()
        auto_answer(self.perms, "yes")
        script = Script({"thought": "Submit", "action": "click", "x": 1, "y": 1, "risk": "submit"}, {"action": "done", "summary": "ok"})
        out, _ = self.run_goal(script)
        self.assertEqual(out, "done")
        self.assertGreaterEqual(self.screen.marks, 2)  # once at the start, again after the approval

    def test_code_tab_labels_for_the_log(self):
        self.perms.log("code:abc", "aris code", "run", "Run a command\npytest", "allowed", "you")
        v = self.perms.view()
        self.assertEqual(v["labels"]["run"], "Run a command (Code)")
        self.assertNotIn("run", v["actions"])  # no rule picker for it: the Code tab asks for itself
        self.assertEqual(v["log"][0]["action"], "run")


class HelperTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse('```json\n{"action": "done"}\n```')["action"], "done")
        self.assertEqual(parse('<think>hmm</think> ok {"action": "wait"} trailing')["action"], "wait")
        self.assertIsNone(parse('{"thought": "no action"}'))

    def test_risk_words(self):
        self.assertEqual(risk_of({"action": "click", "thought": "Click Place order"}), "pay")
        self.assertEqual(risk_of({"action": "type", "thought": "Type the password"}), "sign_in")
        self.assertEqual(risk_of({"action": "keys", "keys": "enter", "thought": "press enter to send it"}), "send")
        self.assertIsNone(risk_of({"action": "keys", "keys": "ctrl+s", "thought": "save the file"}))
        self.assertEqual(risk_of({"action": "keys", "keys": "ctrl+s", "thought": "save before I send"}), "send")  # cautious
        self.assertIsNone(risk_of({"action": "click", "thought": "Open the Facebook tab"}))
        self.assertEqual(risk_of({"action": "scroll", "risk": "delete"}), "delete")


if __name__ == "__main__":
    unittest.main()
