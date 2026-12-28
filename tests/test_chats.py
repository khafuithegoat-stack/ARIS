"""A message always goes into the open chat: same chat in every window, after a restart and after a job from the Tasks page."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import chats  # noqa: E402
import hive  # noqa: E402


class ChatsTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "chats.db"
        self.c = chats.Chats(self.path)
        self.addCleanup(lambda: self.c.close())

    def test_everything_survives_a_restart(self):
        cid = self.c.open_id
        t = hive.Talk(type("L", (), {"cloud": type("C", (), {"active": True})()})(), self.c.remember)
        t.reset(cid)
        for q, a in (("build a game", "Done."), ("make it blue", "It's blue.")):
            t.add(q, a)
            self.c.add(cid, q, a, "2s")
        self.c.close()
        self.c = chats.Chats(self.path, [("old", "ignored", 1)])
        back = self.c.get()
        self.assertEqual((back["id"], back["title"], [x["q"] for x in back["turns"]]), (cid, "build a game", ["build a game", "make it blue"]))
        self.assertEqual(back["memory"], [("build a game", "Done."), ("make it blue", "It's blue.")])

    def test_only_new_chat_starts_one_and_empty_ones_do_not_pile_up(self):
        first = self.c.open_id
        self.c.add(first, "hi", "hello")
        second = self.c.new()
        self.assertNotEqual(first, second)
        self.assertEqual(self.c.new(), second)
        self.assertEqual([x["id"] for x in self.c.list()], [first])
        self.c.open(first)
        self.assertEqual(self.c.open_id, first)
        with self.assertRaises(ValueError):
            self.c.open(999)
        self.assertEqual(self.c.open_id, first)

    def test_old_messages_are_brought_over_as_whole_chats(self):
        now = time.time()
        c = chats.Chats(Path(tempfile.mkdtemp()) / "c.db", [("a", "1", now - 9000), ("b", "2", now - 8900), ("c", None, now)])
        self.addCleanup(c.close)
        self.assertEqual([(x["title"], x["open"]) for x in c.list()], [("c", True), ("a", False)])
        self.assertEqual(len(c.get(1)["turns"]), 2)


if __name__ == "__main__":
    unittest.main()
