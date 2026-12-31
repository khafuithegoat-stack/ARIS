"""Finding the owner's files, matching windows, questions that aren't orders, games, and the Logs screen."""
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hands
import hive
import logbook
import pcfiles
import prove


class Files(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.root = Path(self.t.name)
        for d in ("blue-harbor/src", "School/Essays", "node_modules/blue-harbor", "Codex"):
            (self.root / d).mkdir(parents=True)
        for f in ("blue-harbor/src/blue harbor notes.md", "School/Budget 2026.xlsx", "blue-harbor.exe"):
            (self.root / f).write_text("x")

    def tearDown(self):
        self.t.cleanup()

    def test_hyphens_and_capitals_do_not_matter(self):
        for q in ("Blue Harbor", "blueharbor", "blue-harbor", "HARBOR"):
            path, is_dir = pcfiles.find(q, roots=[self.root])[0]
            self.assertEqual((path.name, is_dir), ("blue-harbor", True), q)
        self.assertFalse([p for p, _ in pcfiles.find("blue harbor", roots=[self.root]) if "node_modules" in p.parent.parts])
        self.assertEqual(pcfiles.find("no such thing", roots=[self.root]), [])
        with self.assertRaises(ValueError):
            pcfiles.find("-")

    def test_the_owners_own_sentence(self):
        said = "open a project up for me, it's name is Blue Harbor. Look for it on my PC and then open it"
        self.assertEqual(pcfiles.named(said, [self.root])[0][0].name, "blue-harbor")
        self.assertEqual(pcfiles.named("open the budget 2026 file", [self.root])[0][0].name, "Budget 2026.xlsx")
        self.assertEqual(pcfiles.named("open something else", [self.root]), [])

    def fetch(self, goal):
        h = hive.Hive.__new__(hive.Hive)
        h.unattended, h.found, h.stop, h.order, h.checked, h.saved = False, set(), None, None, "", set()
        with mock.patch.object(pcfiles, "places", return_value=[self.root]), mock.patch.object(pcfiles, "show") as show:
            return h.fetch(goal), show, h

    def test_fetch_opens_finds_and_leaves_the_rest_alone(self):
        text, show, h = self.fetch("open a project up for me, it's name is Blue Harbor. Look for it on my PC and then open it")
        self.assertIn("Opened the folder blue-harbor", text)
        show.assert_called_once_with(self.root / "blue-harbor")
        text, show, h = self.fetch("where is my budget 2026 file?")
        self.assertIn("Budget 2026.xlsx", text)
        show.assert_not_called()
        for other in ("open codex on my pc", "fix the blue harbor project", "read the budget 2026 file and summarise it", "open chrome"):
            text, show, h = self.fetch(other)
            self.assertIsNone(text, other)
            show.assert_not_called()

    def test_open_file_only_opens_what_was_found(self):
        h = types.SimpleNamespace(unattended=False, found=set(), saved=set(), held={}, stop=None)
        p = str(self.root / "School" / "Budget 2026.xlsx")
        with mock.patch.object(pcfiles, "show") as show:
            with self.assertRaises(ValueError):
                hive.t_open_file(h, {"path": p}, "x")
            h.found.add(Path(p).resolve())
            self.assertIn("opened", hive.t_open_file(h, {"path": p}, "x"))
            show.assert_called_once()
        with self.assertRaises(ValueError):  # never a program
            pcfiles.show(self.root / "blue-harbor.exe")


class Windows(unittest.TestCase):
    WINS = [{"hwnd": 1, "title": "Blue Harbor", "app": "msedge"}, {"hwnd": 2, "title": "News - Google Chrome", "app": "chrome"},
            {"hwnd": 3, "title": "Budget.xlsx - Excel", "app": "excel"}, {"hwnd": 4, "title": "New tab - School - Microsoft\u200b Edge", "app": "msedge"}]

    def find(self, name, wins=None):
        h = hands.Hands.__new__(hands.Hands)
        h.screen = types.SimpleNamespace(windows=lambda: wins or self.WINS)
        return h.find(name)["hwnd"]

    def test_the_names_that_failed_on_the_owners_pc(self):
        self.assertEqual(self.find("Blue Harbor (msedge)"), 1)
        self.assertEqual(self.find("New tab - School - Microsoft Edge"), 4)
        self.assertEqual(self.find("Microsoft Edge"), 4)
        self.assertEqual(self.find("Untitled - Google Chrome"), 2)  # the page changed; there is one Chrome window
        self.assertEqual(self.find("- Blue Harbor (msedge)"), 1)
        self.assertEqual(self.find("excel"), 3)

    def test_it_never_guesses_between_two_windows(self):
        with self.assertRaises(ValueError) as e:
            self.find("Old page - Microsoft Edge")
        self.assertIn("Blue Harbor (msedge)", str(e.exception))
        with self.assertRaises(ValueError):
            self.find("Spotify")


class Able(unittest.TestCase):
    def test_questions_and_orders(self):
        for q in ("can you access Google Sheets?", "I asked if you can access Google Sheets, not if you can redo the research. is everything okay?",
                  "are you connected to google sheets", "do you have access to my calendar?"):
            self.assertTrue(hive.Hive.asks_able(q), q)
        for q in ("can you access google sheets and add a row", "can you open chrome", "find out if you can access it and fix it", "build me a page", "hey"):
            self.assertFalse(hive.Hive.asks_able(q), q)

    def hive_with(self, replies, verdicts):
        h = hive.Hive.__new__(hive.Hive)
        h.unattended, h.order, h.checked = False, None, ""
        h.apps = types.SimpleNamespace(connected=lambda: {"googlesheets": "Google Sheets"})
        h.quick, h.check_stop, h.verdict = mock.Mock(side_effect=replies), lambda: None, lambda *a: None
        h.check_reply = mock.Mock(side_effect=verdicts)
        h.computer_ok = lambda: False
        h.abilities = lambda: "read files"
        return h

    def test_a_connected_app_needs_no_model(self):
        self.assertIn("Yes. Google Sheets is connected", self.hive_with([], []).able("can you access google sheets?"))
        self.assertIsNone(self.hive_with([], []).able("can you access my camera?"))

    def test_a_question_never_turns_into_work(self):
        q = "can you access my camera?"
        with mock.patch.dict(hive.CFG, {"use_critic": True}):
            for replies, verdicts in (([None, "USE_COMPUTER"], []), (["No.", "No, never."], [(False, "no proof", True)] * 2)):
                out = self.hive_with(replies, verdicts).talk_or_act(q, [])
                self.assertIn("What I can do right now: read files", out)


class Games(unittest.TestCase):
    def test_a_log_page_is_not_a_game(self):
        self.assertFalse(prove.is_game("<title>ARIS Log Tracker</title><h1>Logs</h1> level player score game over keydown"))
        self.assertFalse(prove.is_game("<title>Notes</title><p>log level: error</p>"))
        self.assertTrue(prove.is_game("<title>Snake Rush</title><canvas>"))
        self.assertTrue(prove.is_game("<title>Fun</title> score: 0 <div>Game Over</div>"))


class Logs(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.b = logbook.Logbook(Path(self.t.name) / "activity.json")

    def tearDown(self):
        self.t.cleanup()

    def add(self, who, msg, kind="log"):
        self.b.add({"who": who, "msg": msg, "kind": kind})

    def test_the_same_problem_counts_once(self):
        for n in "abc":
            self.add("pc", f"ERROR: no open window matches '{n} page'. Open now: x {n}")
        self.add("hive", "nvidia/one got the format wrong (That was not valid JSON.) It wrote: {}")
        self.add("hive", "poolside/two-2.1 got the format wrong (That was not valid JSON.) It wrote: {1}")
        self.add("queen", "  #1 coder: capture every error, traceback and failed job")
        self.add("critic", "#1 rejected: one thing")
        self.add("critic", "#2 rejected: ARIS ran it and it is broken")
        self.add("you", "there is an error, fix it", "goal")
        got = {g["who"]: g["count"] for g in self.b.problems()}
        self.assertEqual(got["hive"], 2)
        self.assertEqual(got["critic"], 2)
        self.assertNotIn("you", got)
        self.assertNotIn("queen", got)

    def test_clear_hides_problems_but_keeps_the_activity(self):
        self.add("pc", "ERROR: Windows refused")
        self.b.clear()
        v = self.b.view()
        self.assertEqual((v["problems"], len(v["lines"])), ([], 1))

    def test_keys_are_hidden_and_search_works(self):
        self.add("hive", "failed with nvapi-" + "abcdefgh" + "12345678")
        self.assertNotIn("abcdefgh", str(self.b.view()))
        self.assertEqual(len(self.b.view("nothing like it")["lines"]), 0)

    def test_it_survives_a_restart(self):
        self.add("aris", "Traceback: KeyError: 'x' (in hive.py, line 3)")
        with mock.patch.object(logbook.securefile, "save_json", side_effect=lambda p, v: setattr(self, "kept", v)):
            self.b.save()
        with mock.patch.object(logbook.securefile, "load_json", return_value=self.kept):
            again = logbook.Logbook(self.b.path)
        self.assertEqual(again.problems()[0]["bad"], "error")
        self.assertIn("ARIS's own program", again.problems()[0]["means"])


if __name__ == "__main__":
    unittest.main()
