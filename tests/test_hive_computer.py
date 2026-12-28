"""ARIS deciding by itself to use the computer: the quick answer hands a job to the screen, workers get a
use_computer tool, and it is refused when it can't or shouldn't run. Stand-ins only: no screen, no NVIDIA."""
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hive  # noqa: E402
from permissions import Permissions  # noqa: E402


class FakeCloud:
    def __init__(self, active=True):
        self.active = active


class FakeLLM:
    def __init__(self, reply, active=True):
        self.reply, self.cloud, self.calls, self.prompts = reply, FakeCloud(active), 0, []

    def quick(self, msgs, show):
        self.prompts.append(msgs[0]["content"])
        show(self.reply[:5])
        return self.reply


def make_hive(tmp, reply, active=True):
    h = hive.Hive.__new__(hive.Hive)  # no real memory database
    h.llm, h.board = FakeLLM(reply, active), hive.Board(Path(tmp) / "h.db")
    h.on_text, h.unattended, h.stop = (lambda t: h.shown.append(t)), False, threading.Event()
    h.shown, h.asked = [], []

    def computer(goal, stop):
        h.asked.append(goal)
        return "done", "Opened Spotify and started your liked songs."
    h.computer = computer
    h.size_up = lambda goal: "ask"
    h.plan = lambda *a: (_ for _ in ()).throw(AssertionError("should not plan"))
    return h


QUICK = unittest.skipUnless(hasattr(hive.Hive, "quick"), "needs the quick-answer path (not committed yet)")


class ComputerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_works_without_a_vision_model(self):  # the blind tools need only a text model
        h = make_hive(self.tmp, "", active=False)
        self.assertTrue(h.use_computer("open notepad").startswith("Done"))
        h.computer = None  # outside the app (tests, command line) there is no computer to use
        self.assertIn("isn't available", h.use_computer("open notepad"))
        h.board.db.close()

    def test_a_plain_command_skips_every_model(self):
        h = make_hive(self.tmp, "should not be asked")
        h.run("pause the music")
        self.assertEqual((h.asked, h.llm.prompts), (["pause the music"], []))
        h.unattended = True
        self.assertFalse(h.plain_command("pause the music"))
        h.board.db.close()

    @QUICK
    def test_quick_model_hands_a_screen_job_to_the_computer(self):
        h = make_hive(self.tmp, "USE_COMPUTER")
        answer = h.run("open spotify and play my liked songs")
        self.assertEqual(h.asked, ["open spotify and play my liked songs"])
        self.assertTrue(answer.startswith("Done on the computer. Opened Spotify"))
        self.assertIn("begin the line with PC:", h.llm.prompts[0])  # the model was told it can
        self.assertNotIn("USE_C", "".join(h.shown))  # the marker never flashes on screen
        h.board.db.close()

    @QUICK
    def test_chat_context_goes_along(self):
        h = make_hive(self.tmp, "USE_COMPUTER")
        h.run("do that now", history=[("what's a good lo-fi playlist?", "Try 'lofi beats' on YouTube.")])
        self.assertIn("lofi beats", h.asked[0])
        h.board.db.close()

    @QUICK
    def test_without_a_computer_it_is_not_offered(self):
        h = make_hive(self.tmp, "USE_COMPUTER")
        h.computer = None
        self.assertIsNone(h.quick("open notepad", []))  # marker ignored: the team takes it instead
        self.assertNotIn("begin the line with PC:", h.llm.prompts[0])
        h.board.db.close()

    @QUICK
    def test_ordinary_answers_still_come_straight_back(self):
        h = make_hive(self.tmp, "Paris is the capital of France.")
        self.assertEqual(h.run("capital of france?"), "Paris is the capital of France.")
        self.assertEqual(h.asked, [])
        h.board.db.close()

    def test_worker_tool_and_background_jobs(self):
        h = make_hive(self.tmp, "")
        out = hive.TOOLS["use_computer"][0](h, {"goal": "open notepad and type hi"}, "worker-1")
        self.assertIn("Done on the computer", out)
        self.assertIn("Don't use the computer again", out)
        h.unattended = True
        self.assertIn("Background jobs", hive.t_use_computer(h, {"goal": "open notepad"}, "w"))
        self.assertEqual(len(h.asked), 1)
        self.assertIn("ERROR", hive.t_use_computer(h, {"goal": " "}, "w"))
        h.board.db.close()

    def test_prompts_mention_the_tool_only_when_it_works(self):
        self.assertIn("use_computer", hive.worker_prompt("w", next(iter(hive.CFG["roles"])), 5, True))
        self.assertNotIn("use_computer", hive.worker_prompt("w", next(iter(hive.CFG["roles"])), 5, False))
        self.assertIn("use_computer", hive.plan_prompt(True))
        self.assertNotIn("use_computer", hive.plan_prompt(False))

    def test_permission_default_and_owner_choice(self):
        p = Permissions(None)
        self.assertEqual(p.decide("aris", "computer")[0], "always")
        p.set_rule("*:computer", "ask")
        self.assertEqual(p.decide("aris", "computer")[0], "ask")
        p.close()


if __name__ == "__main__":
    unittest.main()
