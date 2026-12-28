"""Change one part of a page: nothing outside the pick may move."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import parts

PAGE = ('<!doctype html>\r\n<html><head><title>T</title><style>.buy{color:red}</style></head>\r\n<body class="x">\r\n'
        '<h1>Sunday menu</h1>\r\n<ul><li>one<li>two</ul>\r\n<button class="buy" data-v="55">Order</button>\r\n'
        '<button class="buy" data-v="40">Order</button>\r\n<script>var a="<div>";</script>\r\n</body></html>\r\n')


class Parts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name) / "ws"
        self.ws.mkdir()
        (self.ws / "menu.html").write_bytes(PAGE.encode())
        self.replies, self.asked = [], []
        self.s = parts.Studio(self.ws, Path(self.tmp.name) / "code_sessions", self.ask)
        self.pid = self.s.pages()[0]["id"]

    def tearDown(self):
        self.tmp.cleanup()

    def ask(self, msgs, schema):
        self.asked.append(json.dumps(msgs))
        return self.replies.pop(0)

    def raw(self):
        return (self.ws / "menu.html").read_bytes()

    def n(self, tag, k=0):
        return [i for i, p in enumerate(parts.Scan(PAGE).pickable()) if p["tag"] == tag][k]

    def test_only_the_picked_button_changes_and_undo_restores(self):
        self.replies = [{"html": '<button class="buy" data-v="55" style="background:green">Get it</button>'}]
        r = self.s.change(self.pid, self.n("button"), "green, say Get it")
        self.assertTrue(r["changed"])
        self.assertEqual(self.raw().decode(), PAGE.replace('<button class="buy" data-v="55">Order</button>', r["after"]))
        self.assertNotIn('data-v=\\"40', self.asked[0])  # the model never saw the other button
        self.assertNotIn("Sunday menu", self.asked[0])
        self.s.undo(self.pid)
        self.assertEqual(self.raw(), PAGE.encode())

    def test_extra_elements_are_refused_and_the_file_is_untouched(self):
        bad = {"html": '<button>a</button><button>b</button>'}
        self.replies = [bad, {"html": '<button onclick="x()">a</button>'}]
        with self.assertRaises(ValueError):
            self.s.change(self.pid, self.n("button"), "bigger")
        self.assertEqual(self.raw(), PAGE.encode())
        self.assertEqual(len(self.asked), 2)

    def test_second_try_is_used(self):
        self.replies = [{"html": "here you go: <h1>x</h1>"}, {"html": "<h1>Lunch</h1>"}]
        self.s.change(self.pid, self.n("h1"), "say Lunch")
        self.assertIn(b"<h1>Lunch</h1>\r\n<ul>", self.raw())

    def test_body_changes_only_its_opening_tag(self):
        self.replies = [{"html": '<body class="x" style="background:#000">'}]
        self.s.change(self.pid, self.n("body"), "black page")
        self.assertEqual(self.raw().decode(), PAGE.replace('<body class="x">', '<body class="x" style="background:#000">'))

    def test_remove_and_no_change(self):
        self.replies = [{"html": '<h1>Sunday menu</h1>', "note": "Only the heading is selected."}]
        self.assertFalse(self.s.change(self.pid, self.n("h1"), "change the buttons")["changed"])
        self.replies = [{"html": ""}]
        self.s.change(self.pid, self.n("h1"), "remove it")
        self.assertNotIn(b"<h1>", self.raw())

    def test_unclosed_items_and_script_text_are_not_pickable(self):
        tags = [p["tag"] for p in parts.Scan(PAGE).pickable()]
        self.assertEqual(tags, ["body", "h1", "ul", "button", "button"])

    def test_numbering_matches_and_view_stays_inside_the_folder(self):
        page, ctype = self.s.view(self.pid, "")
        self.assertIn(f'data-aris="{self.n("h1")}"'.encode(), page)
        self.assertEqual(self.raw(), PAGE.encode())
        (Path(self.tmp.name) / "secrets.json").write_text("{}")
        for bad in ("../secrets.json", "menu.py"):
            with self.assertRaises(ValueError):
                self.s.view(self.pid, bad)
        with self.assertRaises(ValueError):
            self.s.view("0000000000000000", "")


if __name__ == "__main__":
    unittest.main()
