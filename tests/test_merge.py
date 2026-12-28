"""What broke when the security work was first added, so it can't come back: starting, order of tasks, the Critic, encrypted stores."""
import json, os, sqlite3, sys, tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import browser, hive, parts, planner, proactive, securedb, securefile, serverguard  # noqa: E402

FAKE = lambda b: bytes(x ^ 0x5a for x in b)
GOOD = {"checks": [{"need": "done", "met": "yes", "proof": "seen"}], "pass": True, "feedback": ""}


def protected(path):
    """A store as another process would open it."""
    securedb.ProtectedSQLite._instances.clear()
    return securedb.ProtectedSQLite(path, FAKE, FAKE)


class Starts(unittest.TestCase):
    def test_the_browser_can_be_made(self):
        with tempfile.TemporaryDirectory() as d:
            b = browser.Browser(d, None)
            self.assertIsNone(b.proxy)
            b.close()

    def test_every_file_the_screens_ask_for_is_there(self):
        for name in ("lg/liquid-glass.css", "lg/liquid-glass.js", ".gitignore"):
            self.assertTrue((hive.ROOT / name).is_file(), name)


class Order(unittest.TestCase):
    def plan(self, *tasks):
        return planner.normalize({"tasks": list(tasks)}, "g", {"writer": "", "researcher": ""})

    def test_a_task_waits_for_the_one_it_needs(self):
        out = self.plan({"n": 1, "role": "researcher", "task": "a"}, {"n": 2, "role": "writer", "task": "b", "depends_on": [1, 1, 9, "x"]})
        self.assertEqual([t["deps"] for t in out], [[], [1]])

    def test_numbers_stay_unique_and_nothing_waits_in_a_circle(self):
        out = self.plan({"n": 1, "task": "a", "depends_on": [2]}, {"n": 1, "task": "b"}, {"task": "c", "depends_on": None})
        self.assertEqual([t["n"] for t in out], [1, 2, 3])
        self.assertEqual([t["deps"] for t in out], [[], [], []])


class Critic(unittest.TestCase):
    def setUp(self):
        self.h = hive.Hive.__new__(hive.Hive)
        self.h.looked, self.h.room, self.h.lately, self.h.check_stop = threading.local(), lambda n: n, lambda: "", lambda: None
        self.h.llm = SimpleNamespace(cloud=SimpleNamespace(active=True))
        self.keep = hive.CFG.get("use_critic")

    def tearDown(self):
        hive.CFG["use_critic"] = self.keep

    def reply(self, verdict, proof=""):
        self.h.llm._json = lambda *a, **k: verdict
        with mock.patch.object(hive, "usable", return_value=[]), mock.patch.object(hive.guide, "capabilities", return_value=""), \
                mock.patch.object(self.h, "computer_ok", return_value=False, create=True):
            return self.h.check_reply("hi", [], "hello", proof)

    def test_switched_off_still_answers(self):
        hive.CFG["use_critic"] = False
        self.h.quick = lambda *a: "Accra."
        self.assertEqual(self.h.talk_or_act("capital of ghana?", ()), "Accra.")
        self.assertEqual(self.h.checked, "not checked")

    def test_small_models_wording_is_understood(self):
        for v in ({"true": "Yes", "answers": "yes ", "act": "No", "problem": "No problems found."}, {"true": True, "answers": True, "act": False}):
            self.assertIs(self.reply(v)[0], True, v)
        self.assertIs(self.reply({"true": "no", "answers": "yes", "act": "no", "problem": "wrong city"})[0], False)

    def test_half_a_verdict_never_passes(self):
        self.assertIsNone(self.reply({"true": "yes", "answers": "maybe", "act": "no"})[0])
        self.assertIsNone(self.reply({"true": "no", "answers": "yes", "act": "no", "problem": ""}, "Opened Chrome")[0])

    def test_work_is_asked_about_again_when_the_verdict_is_unusable(self):
        said = [{"pass": True, "feedback": "", "checks": []}, GOOD]
        self.h.llm.json = self.h.llm._json = lambda *a, **k: said.pop(0)
        self.assertEqual(self.h.review({"task": "x"}, "y"), (True, ""))
        said += [{"pass": True, "feedback": "", "checks": []}] * 2
        self.assertFalse(self.h.review({"task": "x"}, "y")[0])
        self.assertTrue(self.h.looked.down)


class Stores(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "x.db"

    def tearDown(self):
        securedb.ProtectedSQLite._instances.clear()
        self.tmp.cleanup()

    def test_for_you_reads_rows_by_name(self):
        with mock.patch.object(proactive, "ProtectedSQLite", protected):
            p = proactive.Proactive(SimpleNamespace(), threading.Lock(), lambda *a, **k: "", self.path, {}, lambda *a, **k: None)
            self.assertEqual(p.view()["watches"][0]["kind"], "brief")
            p.db.close()

    def test_two_programs_do_not_wipe_each_other(self):
        a = protected(self.path)
        a.execute("CREATE TABLE t(x)"); a.commit()
        b = protected(self.path)
        b.execute("INSERT INTO t VALUES('from b')"); b.commit()
        a.execute("INSERT INTO t VALUES('from a')"); a.commit()
        self.assertEqual({r[0] for r in protected(self.path).execute("SELECT x FROM t")}, {"from a", "from b"})

    def test_an_old_plain_database_comes_over_and_can_go_back(self):
        old = sqlite3.connect(self.path)
        old.execute("CREATE TABLE t(x)"); old.execute("INSERT INTO t VALUES('kept')"); old.commit(); old.close()
        self.assertEqual(protected(self.path).execute("SELECT x FROM t").fetchall(), [("kept",)])
        self.assertTrue(self.path.read_bytes().startswith(securedb.MAGIC))
        out = Path(self.tmp.name) / "out"
        with mock.patch.object(securedb, "dpapi_open", FAKE):
            securedb.export(self.tmp.name, out)
        plain = sqlite3.connect(out / "x.db")
        self.assertEqual(plain.execute("SELECT x FROM t").fetchall(), [("kept",)])
        plain.close()

    def test_the_memory_works_on_the_encrypted_store_and_survives_a_restart(self):
        with mock.patch.object(hive, "ProtectedSQLite", protected):
            b = hive.Board(self.path)
            b.remember("Owner: my exam is on Friday", "you", "owner")
            b.mem.shelve("files", {"a.md": ("a.md", "The rent is due in March")})
            b = hive.Board(self.path)
            self.assertIn("Friday", b.brief("when is my exam?"))
            self.assertIn("March", b.brief("when is the rent due?"))
        self.assertTrue(self.path.read_bytes().startswith(securedb.MAGIC))

    def test_part_picker_finds_encrypted_code_sessions(self):
        root = Path(self.tmp.name)
        (root / "proj").mkdir()
        securefile.save_json(root / "s" / "1" / "session.json", {"folder": str(root / "proj")}, FAKE)
        load = securefile.load_json
        with mock.patch.object(parts.securefile, "load_json", lambda f: load(f, unseal=FAKE, seal=FAKE)):
            self.assertIn("proj", [n for _, n in parts.Studio(root, root / "s", None).folders()])


class Server(unittest.TestCase):
    def test_speech_and_skill_files_fit(self):
        self.assertGreater(serverguard.limit_for("/voice/hear"), 45 * 32000 * 4 / 3)
        self.assertGreater(serverguard.limit_for("/skills/upload"), 8_000_000 * 4 / 3)
        self.assertEqual(serverguard.limit_for("/run"), serverguard.MAX_REQUEST_BYTES)


if __name__ == "__main__":
    unittest.main()
