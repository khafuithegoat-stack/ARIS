"""hands.py (computer use without seeing) and eyes.py (vision in parallel, short waits).
A fake Windows and scripted models: nothing is opened, typed or sent."""
import io
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import eyes  # noqa: E402
import hands  # noqa: E402
import screen  # noqa: E402
from permissions import Permissions  # noqa: E402
from tasks import Tasks  # noqa: E402


class TakenOver(Exception):
    pass


class FakePC:
    """Windows as the tools see it: a list of windows, the last-brought one in front."""

    def __init__(self, *wins):
        self.wins = [dict(hwnd=i, title=t, app=a) for i, (t, a) in enumerate(wins, 1)]
        self.at, self.did, self.steal_after, self.grab = (self.wins[0] if self.wins else None), [], None, False

    def windows(self):
        return list(self.wins)

    def front(self):
        return self.at or {"hwnd": None, "title": "", "app": ""}

    def bring(self, hwnd):
        self.at = next(w for w in self.wins if w["hwnd"] == hwnd)
        return True

    def show(self, title, app):
        self.at = {"hwnd": 100 + len(self.wins), "title": title, "app": app}
        self.wins.append(self.at)

    def launch(self, target):
        self.did.append(("launch", target))
        self.show(Path(target).stem, Path(target).stem.lower())

    def open_url(self, url):
        self.did.append(("url", url))
        self.show("New page - Google Chrome", "chrome")

    def open_note(self, path):
        self.did.append(("note", Path(path)))
        self.show(Path(path).name + " - Notepad", "notepad")

    def type(self, text):
        if self.grab:
            raise TakenOver()
        self.did.append(("type", text))
        if self.steal_after and len(self.did) >= self.steal_after:
            self.show("Incoming call", "whatsapp")

    def keys(self, k):
        self.did.append(("keys", k))

    def media(self, c):
        self.did.append(("media", c))

    def mark(self):
        pass


def do(action, thought="", **args):
    return {"thought": thought, "action": action, "args": args}


class HandsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.perms, self.tasks = Permissions(None, wait_s=3), Tasks()
        self.asked, self.heard = [], []
        self.perms.notify = self.owner
        self.owner_says = "no"
        p = mock.patch.object(screen, "find_app", lambda n: (n, f"C:/apps/{n}.lnk"))
        p.start()
        self.addCleanup(p.stop)

    def direct(self, goal, pc=None):
        """A run where asking any model is a failure."""
        pc, task = pc or FakePC(), self.tasks.start("operator", goal)
        h = hands.Hands(pc, mock.Mock(side_effect=AssertionError("asked a model")), self.perms, self.tmp, wait_s=0.3)
        return h.run(goal, task), pc

    def test_plain_commands_need_no_model(self):
        self.assertEqual(self.direct("open notepad for me")[0], "done")
        self.assertEqual(self.direct("Please open Spotify!")[1].did, [("launch", "C:/apps/spotify.lnk")])
        self.assertEqual(self.direct("pause the music")[1].did, [("media", "play_pause")])
        with mock.patch.object(screen, "find_app", side_effect=ValueError("no")):
            self.assertEqual(self.direct("open youtube")[1].did, [("url", "https://www.youtube.com")])
            self.assertEqual(self.direct("open example.com/a")[1].did, [("url", "https://example.com/a")])

    def test_an_app_that_is_already_open_comes_forward(self):
        pc = FakePC(("Inbox - Google Chrome", "chrome"), ("list - Notepad", "notepad"))
        pc.launch = lambda target: None  # Windows reuses the open window
        t = time.time()
        self.assertEqual(self.direct("open notepad", pc)[0], "done")
        self.assertEqual(pc.front()["app"], "notepad")
        self.assertLess(time.time() - t, 2)
        self.assertIn("already open", self.tasks.list()[0]["summary"])

    def test_anything_longer_is_left_to_a_model(self):
        for g in ("open notepad and type hello", "open spotify, then play jazz", "how do I open notepad?", "open the pod bay doors on my phone",
                  "play some jazz", "write a note", "don't open spotify", "open a file with notepad"):
            self.assertIsNone(hands.simple(g), g)
        with mock.patch.object(screen, "find_app", side_effect=ValueError("no")):
            self.assertIsNone(hands.simple("open my essay"))
        with mock.patch.object(screen, "find_app", lambda n: ("Backdoor Tool", "x")):
            self.assertIsNone(hands.simple("open door"))  # only part of a name: a model decides

    def test_a_note_without_text_just_opens_notepad(self):
        pc, task = FakePC(), self.tasks.start("operator", "x")
        h = hands.Hands(pc, None, self.perms, self.tmp, wait_s=0.3)
        self.assertIn("opened notepad", h.t_write_note(task, {}))
        self.assertEqual(list(Path(self.tmp).glob("*.txt")), [])

    def tearDown(self):
        self.perms.close()
        self.tasks.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def owner(self, req):
        self.asked.append((req["app"], req["action"]))
        threading.Thread(target=self.perms.answer, args=(req["id"], self.owner_says)).start()

    def go(self, pc, *steps, eyes=None, max_steps=8):
        steps = list(steps)

        def model(msgs, schema):
            self.heard.append(msgs[-1]["content"])
            return steps.pop(0)
        task = self.tasks.start("operator", "goal")
        out = hands.Hands(pc, model, self.perms, self.tmp, max_steps=max_steps, wait_s=0, eyes=eyes).run("goal", task)
        return out, self.tasks.list()[0]["summary"]

    def test_guidance_is_not_computer_work(self):
        pc = FakePC()
        self.go(pc, do("guidance", tool="press"), do("done"), do("done"))
        self.assertIn("## press", self.heard[1])
        self.assertIn("Nothing has been done", self.heard[2])
        self.assertEqual(self.asked, [])

    def test_planned_lookup_stops_script_and_reaches_step_model(self):
        plan = lambda goal: [do("guidance", tool="press"), do("open_app", app="notepad")]
        model = mock.Mock(return_value=do("ask", question="Which app?"))
        h = hands.Hands(FakePC(), model, self.perms, self.tmp, plan=plan)
        self.assertIn("guidance", hands.planner_prompt())
        h.run("goal", self.tasks.start("operator", "goal"))
        msgs, schema = model.call_args.args
        self.assertIn("## press", msgs[-1]["content"])
        self.assertIn("guidance", hands.step_tools(schema))
        self.assertEqual(self.asked, [])
        with mock.patch.object(hands.skills, "OFF", return_value={"tool-computer"}):
            self.assertEqual(hands.planner_prompt(), hands.PLANNER)
            self.assertEqual(h.script("goal"), [])
            h.run("goal", self.tasks.start("operator", "goal"))
            self.assertNotIn("guidance", hands.step_tools(model.call_args.args[1]))

    def test_unknown_action_has_no_computer_guidance(self):
        self.go(FakePC(), do("guidance", tool="use_computer"), do("ask", question="Which app?"))
        self.assertIn("No guidance", self.heard[1])
        self.assertEqual(self.asked, [])

    def test_open_notepad_and_type_makes_a_new_note(self):
        pc = FakePC(("my essay - Notepad", "notepad"))
        out, summary = self.go(pc, do("write_note", text="hello", name="greeting"), do("done", summary="Wrote hello."))
        self.assertEqual((out, summary), ("done", "Wrote hello."))
        kind, path = pc.did[0]
        self.assertEqual((kind, path.name, path.read_text("utf-8")), ("note", "greeting.txt", "hello"))
        self.assertNotIn("type", [d[0] for d in pc.did])  # the open essay is never typed into

    def test_notes_never_overwrite_and_stay_in_their_folder(self):
        pc = FakePC()
        self.go(pc, do("write_note", text="one", name="a"), do("write_note", text="two", name="a"),
                do("write_note", text="three", name="..\\..\\evil"), do("done", summary="ok"))
        self.assertEqual((Path(self.tmp) / "a.txt").read_text("utf-8"), "one")
        self.assertEqual((Path(self.tmp) / "a (2).txt").read_text("utf-8"), "two")
        self.assertTrue(all(d[1].parent == Path(self.tmp) for d in pc.did))

    def test_open_app_and_search(self):
        pc = FakePC(("Desktop", "explorer"))
        out, _ = self.go(pc, do("open_app", name="Spotify"), do("search_web", query="lo-fi & chill", site="youtube"),
                         do("open_website", url="bbc.com/news"), do("done", summary="ok"))
        self.assertEqual(out, "done")
        self.assertEqual(pc.did, [("launch", "C:/apps/Spotify.lnk"),
                                  ("url", "https://www.youtube.com/results?search_query=lo-fi+%26+chill"), ("url", "https://bbc.com/news")])
        self.assertIn("in front now: 'Spotify'", self.heard[1])

    def test_only_web_addresses_open(self):
        pc = FakePC()
        self.go(pc, do("open_website", url="file:///C:/Windows"), do("open_website", url="ms-settings:"), do("ask", question="?"))
        self.assertEqual(pc.did, [])

    def test_typing_goes_only_to_the_named_window(self):
        pc = FakePC(("Chat", "whatsapp"), ("Doc - Word", "winword"))
        self.go(pc, do("type_text", window="word", text="hi there"), do("done", summary="ok"))
        self.assertEqual((pc.did, pc.at["app"]), ([("type", "hi there")], "winword"))

    def test_typing_stops_when_another_window_pops_up(self):
        pc = FakePC(("Doc - Word", "winword"))
        pc.steal_after = 1
        self.go(pc, do("type_text", window="word", text="x" * 60), do("ask", question="?"))
        self.assertEqual(len(pc.did), 1)
        self.assertIn("another window came to the front", self.heard[1])

    def test_no_blind_typing_into_browsers_or_open_notepad(self):
        pc = FakePC(("Bank - Google Chrome", "chrome"), ("essay - Notepad", "notepad"))
        self.go(pc, do("type_text", window="chrome", text="a"), do("type_text", window="notepad", text="b"), do("ask", question="?"))
        self.assertEqual(pc.did, [])

    def test_sending_submitting_and_deleting_wait_for_the_owner(self):
        pc = FakePC(("Chat", "whatsapp"))
        self.go(pc, do("press_keys", window="chat", keys="Enter"), do("type_text", window="chat", text="hi\n"),
                do("press_keys", window="chat", keys="alt+f4"), do("ask", question="?"))
        self.assertEqual(self.asked, [("whatsapp", "submit"), ("whatsapp", "send"), ("whatsapp", "delete")])
        self.assertEqual(pc.did, [])
        self.assertIn("NOT ALLOWED", self.heard[1])

    def test_unlisted_keys_are_refused(self):
        pc = FakePC(("Chat", "whatsapp"))
        self.go(pc, do("press_keys", window="chat", keys="win+r"), do("press_keys", window="chat", keys="ctrl+v"), do("ask", question="?"))
        self.assertEqual((pc.did, self.asked), ([], []))

    def test_terminals_and_settings_ask_whatever_they_are_called(self):
        pc = FakePC(("Settings", "applicationframehost"))
        self.go(pc, do("open_app", name="Windows PowerShell (x86)"), do("type_text", window="settings", text="x"), do("ask", question="?"))
        self.assertEqual(self.asked, [("powershell", "open_app"), ("systemsettings", "type")])
        self.assertEqual(pc.did, [])

    def test_passwords_are_never_typed(self):
        pc = FakePC(("Login", "someapp"))
        self.go(pc, do("type_text", "Type the password", window="login", text="hunter2"), do("ask", question="?"))
        self.assertEqual(pc.did, [])

    def test_done_without_doing_anything_is_not_believed(self):
        out, summary = self.go(FakePC(), do("done", summary="Opened it!"), do("done", summary="Really."))
        self.assertEqual(out, "stopped")
        self.assertIn("Nothing was done", summary)

    def test_the_same_action_is_not_done_twice(self):
        pc = FakePC()
        self.go(pc, do("open_app", name="Spotify"), do("open_app", name="Spotify"), do("done", summary="ok"))
        self.assertEqual(len(pc.did), 1)

    def test_owner_taking_the_mouse_ends_it(self):
        pc = FakePC(("Doc", "winword"))
        pc.grab = True
        out, summary = self.go(pc, do("type_text", window="doc", text="hello"))
        self.assertEqual(out, "stopped")
        self.assertIn("You moved the mouse", summary)

    def test_hands_over_to_eyes_with_what_is_done(self):
        got = []

        def see(left, story, task):
            got.append((left, story))
            task.done("clicked it")
            return "done"
        out, _ = self.go(FakePC(), do("search_web", query="cats"), do("need_eyes", left="click the first result"), eyes=see)
        self.assertEqual(out, "done")
        self.assertEqual(got[0][0], "click the first result")
        self.assertIn("cats", got[0][1][0])

    def test_without_eyes_it_says_what_is_left(self):
        out, summary = self.go(FakePC(), do("search_web", query="cats"), do("need_eyes", left="click the first result"))
        self.assertEqual(out, "stopped")
        self.assertIn("Done so far", summary)
        self.assertIn("click the first result", summary)


class FakeCloud:
    active = True

    def __init__(self, **behave):
        self.behave, self.asked = behave, []
        self.c = {"roles": {"vision": list(behave), "default": ["texty"]}}

    def wanted(self, role):
        return ["nv/" + m for m in self.behave] + ["nv/texty"]  # the real one adds the text backups too

    def wait_turn(self):
        pass

    def sse(self, body, key=None, timeout=None):
        m = body["model"].split("/")[1]
        self.asked.append(m)
        delay, reply = self.behave[m]
        time.sleep(delay)
        if isinstance(reply, int):
            raise urllib.error.HTTPError("u", reply, "x", {}, io.BytesIO(b'{"error":"content safety screening is temporarily unavailable"}'))
        yield {"choices": [{"delta": {"content": reply}}]}


class EyesTests(unittest.TestCase):
    MSG = [{"role": "user", "content": "look"}]

    def test_a_hanging_model_does_not_hold_up_a_working_one(self):
        c = FakeCloud(slow=(5, "late"), quick=(0.05, "seen"))
        t = time.time()
        self.assertEqual(eyes.Eyes(c, limit=4, stagger=0.2).ask(self.MSG), "seen")
        self.assertLess(time.time() - t, 2)

    def test_gives_up_at_the_deadline(self):
        t = time.time()
        with self.assertRaises(eyes.VisionDown):
            eyes.Eyes(FakeCloud(a=(5, "x"), b=(5, "y")), limit=0.6, stagger=0.1).ask(self.MSG)
        self.assertLess(time.time() - t, 2)

    def test_outage_is_said_plainly_and_text_models_are_not_tried(self):
        c = FakeCloud(a=(0, 503), b=(0, 503))
        with self.assertRaises(eyes.VisionDown) as e:
            eyes.Eyes(c, limit=5, stagger=5).ask(self.MSG)
        self.assertIn("image checking is down", str(e.exception))
        self.assertEqual(sorted(c.asked), ["a", "b"])

    def test_ready_calls_again_right_away_and_does_not_sit_out_the_wait(self):
        c = FakeCloud(a=(0, 503))
        e, stop = eyes.Eyes(c, limit=2, retry=60), threading.Event()
        e.watch(stop)
        time.sleep(0.4)
        t = time.time()
        self.assertFalse(e.ready(8))
        self.assertLess(time.time() - t, 2)
        self.assertEqual(len(c.asked), 2)
        c.behave["a"] = (0, "ok")
        self.assertTrue(e.ready(8))
        stop.set()

    def test_watch_keeps_calling_until_vision_is_back(self):
        c = FakeCloud(a=(0, 503))
        e, stop = eyes.Eyes(c, limit=2, retry=0.1), threading.Event()
        t = time.time()
        e.watch(stop)
        self.assertLess(time.time() - t, 0.1)  # returns at once: the work starts at the same time
        time.sleep(0.35)
        self.assertFalse(e.up.is_set())
        c.behave["a"] = (0, "ok")
        self.assertTrue(e.up.wait(3))
        stop.set()


if __name__ == "__main__":
    unittest.main()
