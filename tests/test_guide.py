import sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import guide, hive, pcfiles


class Guide(unittest.TestCase):
    def test_every_prompt_says_how_to_behave(self):
        for p in (hive.plan_prompt(), hive.worker_prompt("w", "coder", 5)):
            self.assertIn("Say only what is true", p)

    def test_notes_follow_the_tools_and_the_job(self):
        have = {"web_search", "write_file", "save_to_pc", "use_computer"}
        web = guide.notes(have, "find the latest price of a Galaxy A16")
        self.assertIn("The web:", web)
        self.assertIn("Files:", web)
        self.assertNotIn("The computer:", web)
        self.assertNotIn("The web:", guide.notes({"write_file"}, "find the latest price"))
        self.assertIn("Building something:", guide.notes(have, "build me a snake game"))

    def test_it_can_say_what_aris_can_do(self):
        self.assertIn("save files to the Desktop", guide.capabilities({"save_to_pc"}))


class PCFiles(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        patch = mock.patch.object(pcfiles, "folder", lambda where: self.home / str(where or "desktop"))
        patch.start()
        self.addCleanup(patch.stop)

    def test_saves_and_never_writes_over(self):
        a = pcfiles.save(pcfiles.target("desktop", "notes.txt"), "one")
        b = pcfiles.save(pcfiles.target("desktop", "notes.txt"), "two")
        self.assertEqual((a.name, b.name, a.read_text()), ("notes.txt", "notes (2).txt", "one"))
        self.assertEqual(pcfiles.target("documents", "School/plan.md").parent.name, "School")

    def test_refuses_programs_and_ways_out(self):
        for name in ["run.bat", "x.exe", "a.ps1", "go.vbs", "x.js", "link.lnk", "noending", "../x.txt", "a/b/c.txt", "C:/x.txt",
                     "con.txt", "desktop.ini", "x.txt.exe", "", "bad.exe.", "..\\..\\x.txt"]:
            with self.assertRaises(ValueError, msg=name):
                pcfiles.target("desktop", name)

    def test_a_no_keeps_it_in_the_workspace(self):
        class No:
            def check(self, *a, **k):
                return False
        h = hive.Hive.__new__(hive.Hive)
        h.unattended, h.perms, h.stop, h.saved = False, No(), None, set()
        with self.assertRaises(PermissionError):
            hive.t_save_to_pc(h, {"name": "n.txt", "content": "x"}, "w")
        self.assertFalse((self.home / "desktop" / "n.txt").exists())
        h.unattended = True
        self.assertIn("Background", hive.t_save_to_pc(h, {"name": "n.txt", "content": "x"}, "w"))

    def test_open_it_means_the_last_thing_made(self):
        for text in ["open it", "Alright, open it for me in my browser", "I want to play the game. Open it for me in my browser", "show me the file"]:
            self.assertTrue(hive.OPEN_MADE.match(text), text)
        for text in ["open notepad", "open the file manager and delete it", "can you open whatsapp"]:
            self.assertFalse(hive.OPEN_MADE.match(text), text)


if __name__ == "__main__":
    unittest.main()
