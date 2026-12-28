"""Memory: the boxes, both kinds of search, the files it reads, and what ARIS knows about itself. Offline, with a stand-in for the embedding model."""
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import guide
import hive
import memory

SAME = [{"dark", "black", "theme", "themes", "interfaces"}, {"brother", "sibling"}, {"exam", "test"}, {"meat", "vegetarian"}]


class Fake:
    """Understands four ideas, and nothing else."""
    state = "ready"

    def __init__(self):
        self.asked = 0

    def embed(self, texts, timeout=0):
        self.asked += len(texts)
        out = []
        for t in texts:
            have = set(re.findall(r"[a-z]+", t.replace(memory.ASK, "").lower()))
            v = [1.0 if have & s else 0.0 for s in SAME]
            out.append(v + [0.0 if any(v) else 1.0] + [0.001 * (i % 7) for i in range(20)])
        return out

    def status(self):
        return {"state": self.state}


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "hive.db"
        self.b = hive.Board(self.path)
        self.m = self.b.mem

    def tearDown(self):
        self.b.db.close()
        self.dir.cleanup()

    def mean(self):
        self.m.embedder = Fake()
        self.m.learn_vectors()


class Boxes(Case):
    def test_facts_land_in_the_right_box(self):
        for text, box in {"The owner prefers dark interfaces": "owner", "Owner: my exam is on Friday": "owner",
                          "Typing in Notepad failed because it reopened an old file": "lessons",
                          "The client project is due on 20 January": "projects", "NEON SNAKE uses localStorage": "notes"}.items():
            self.assertEqual(memory.sort_box(text), box, text)

    def test_an_old_database_is_sorted_and_nothing_is_lost(self):
        p = Path(self.dir.name) / "old.db"
        db = sqlite3.connect(p)
        db.execute("CREATE TABLE facts(id INTEGER PRIMARY KEY, text TEXT UNIQUE, source TEXT, ts REAL)")
        db.executemany("INSERT INTO facts(text, source, ts) VALUES(?,?,?)", [("The owner is vegetarian", "w-1", time.time()), ("Snake has a high score", "coder-1", time.time())])
        db.commit()
        db.close()
        b = hive.Board(p)
        self.assertEqual([f["box"] for f in b.facts_list()], ["owner", "notes"])
        self.assertEqual(b.recall("high scores"), ["Snake has a high score"])
        b.db.close()

    def test_old_job_notes_are_set_aside_and_not_deleted(self):
        self.b.remember("The logo is green", "coder-1", "notes")
        self.b.remember("The owner likes green", "coder-1", "owner")
        self.b.db.execute("UPDATE facts SET ts=?", (time.time() - 40 * 86400,))
        self.m.sync()
        self.assertEqual(self.b.recall("green logo"), ["The owner likes green"])
        self.assertEqual([f["aside"] for f in self.b.facts_list()], [True, False])

    def test_edit_forget_and_move_reach_the_index(self):
        self.b.remember("The exam is on Monday", "w-1", "owner")
        fid = self.b.facts_list()[0]["id"]
        self.mean()
        self.b.edit_fact(fid, "The dentist is on Monday")
        self.assertNotIn(fid * 2, self.m.vecs)
        self.assertEqual(self.b.recall("dentist"), ["The dentist is on Monday"])
        self.assertEqual(self.b.recall("exam"), [])
        self.assertTrue(self.m.move(fid, "notes"))
        self.assertRaises(ValueError, self.m.move, fid, "elsewhere")
        self.b.forget(fid)
        self.assertEqual(self.b.recall("dentist"), [])

    def test_secrets_are_never_kept(self):
        for s in ("My password is hunter22", "Card 4111 1111 1111 1111", "key nvapi-abcdefghijklmnop"):
            self.assertFalse(self.b.remember(s, "you", "owner"), s)
        self.assertEqual(self.b.facts_list(), [])

    def test_prompts_get_the_boxes_with_a_warning_on_old_notes(self):
        self.b.remember("The owner likes snake games", "w-1", "owner")
        self.b.remember("The snake game has arrow keys", "coder-1", "notes")
        out = self.b.brief("snake game")
        self.assertLess(out.index("About the owner:"), out.index("may be out of date"))


class Search(Case):
    def test_word_endings_and_filler_words(self):
        self.b.remember("The videos are in Documents", "w-1")
        self.assertEqual(len(self.b.recall("where is the video")), 1)
        self.assertEqual(self.b.recall("what is the and for you"), [])

    def test_meaning_finds_other_words_for_the_same_thing(self):
        self.b.remember("The owner prefers dark interfaces", "w-1")
        self.assertEqual(self.b.recall("black themes"), [])
        self.mean()
        self.assertEqual(self.b.recall("black themes"), ["The owner prefers dark interfaces"])

    def test_words_still_work_when_the_model_dies(self):
        self.b.remember("The owner prefers dark interfaces", "w-1")
        self.mean()
        self.m.embedder.embed = lambda *a, **k: None
        self.assertEqual(self.b.recall("dark interfaces"), ["The owner prefers dark interfaces"])

    def test_meanings_survive_a_restart(self):
        self.b.remember("The owner prefers dark interfaces", "w-1")
        self.mean()
        again = hive.Board(self.path)
        again.mem.embedder = Fake()
        self.assertEqual(again.mem.learn_vectors(), 0)
        self.assertEqual(len(again.recall("black themes")), 1)
        again.db.close()

    def test_packing_keeps_the_closeness(self):
        import math, random, struct
        r = random.Random(3)
        a, b = ([r.gauss(0, 1) for _ in range(384)] for _ in range(2))
        b = [x + y for x, y in zip(a, b)]
        size = lambda v: math.sqrt(sum(x * x for x in v))
        real = sum(x * y for x, y in zip(a, b)) / size(a) / size(b)
        q, p = [x / size(a) for x in a], memory.pack(b)
        self.assertAlmostEqual(real, struct.unpack_from("<f", p)[0] * (sum(x * y for x, y in zip(q, p[4:])) - 128 * sum(q)), 2)

    def test_many_workers_at_once(self):
        self.mean()
        bad = []

        def go(n):
            try:
                for i in range(20):
                    self.b.remember(f"Fact {n} {i} about lamps", f"coder-{n}")
                    self.b.recall("lamps")
            except Exception as e:
                bad.append(e)
        ts = [threading.Thread(target=go, args=(n,)) for n in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(bad, [])
        self.assertEqual(len(self.b.facts_list()), 80)


class Library(Case):
    def test_only_changed_files_are_read_again(self):
        self.assertTrue(self.m.shelve("files", {"a.md": ("a.md", "# Rent\n\nThe rent is due on the first."), "b.md": ("b.md", "Bees make honey.")}))
        self.assertFalse(self.m.shelve("files", {"a.md": ("a.md", "# Rent\n\nThe rent is due on the first."), "b.md": ("b.md", "Bees make honey.")}))
        self.assertIn("[a.md > Rent]", self.b.recall("when is rent due")[0])
        self.m.shelve("files", {"b.md": ("b.md", "Bees make honey.")})
        self.assertEqual(self.b.recall("when is rent due"), [])

    def test_long_documents_are_cut_small(self):
        parts = memory.sections("# One\n\n" + "A sentence here. " * 300 + "\n\n# Two\n\nshort", "doc")
        self.assertTrue(all(len(x) <= 900 for _, x in parts))
        self.assertEqual(parts[-1], ("doc > Two", "short"))

    def test_the_knowledge_folder(self):
        f = Path(self.dir.name) / "knowledge"
        memory.welcome(f)
        (f / "page.html").write_text("<script>bad()</script><p>Goats &amp; sheep</p>", encoding="utf-8")
        (f / "broken.pdf").write_bytes(b"not a pdf")
        (f / "photo.png").write_bytes(b"x")
        docs = memory.Shelf(f).docs()
        self.assertEqual(list(docs), ["page.html"])
        self.assertIn("Goats & sheep", docs["page.html"][1])
        self.assertNotIn("bad()", docs["page.html"][1])


class Self(Case):
    def test_every_note_about_aris_is_complete(self):
        cards = guide.cards()
        self.assertGreater(len(cards), 12)
        for name, (title, text) in cards.items():
            self.assertTrue(title and len(text) > 60, name)
            meta = guide._meta(guide._read(f"self/{name}.md").partition("\n---\n")[0])
            for tool in filter(None, (t.strip() for t in meta.get("needs", "").split(","))):
                self.assertIn(tool, hive.TOOLS, name)

    def test_it_says_what_works_right_now(self):
        self.m.shelve("self", guide.cards())
        self.assertIn("NOT available right now", guide.about(self.m, "how do your skills work", {}))
        self.assertIn("works right now", guide.about(self.m, "how do your skills work", {"use_skill": 1}))
        self.assertEqual(self.b.recall("how do your skills work"), [])  # never mixed with facts

    def test_which_messages_are_about_aris(self):
        for q in ("how does your memory work", "can you send emails", "what are your limits", "why did you say that"):
            self.assertTrue(guide.ABOUT_ARIS.search(q), q)
        for q in ("make a snake game", "what is the capital of France", "open spotify"):
            self.assertFalse(guide.ABOUT_ARIS.search(q), q)


class Remember(unittest.TestCase):
    def setUp(self):
        self.h = hive.Hive.__new__(hive.Hive)
        self.h.unattended, self.kept = False, []
        self.h.board = type("B", (), {"remember": lambda s, *a: self.kept.append(a)})()

    def test_remember_that(self):
        for q, fact in {"Remember that my exam is on Friday": "my exam is on Friday", "please remember I like dark themes.": "I like dark themes",
                        "note: the client pays on Mondays": "the client pays on Mondays"}.items():
            self.assertIn(fact, self.h.keep(q) or "", q)
            self.assertEqual(self.kept[-1], ("Owner: " + fact, "you", "owner"))

    def test_what_is_not_a_fact(self):
        for q in ("remember when we built the game?", "remember to call mum at 5", "remember my name and then open youtube", "make a note taking app", "do you remember my exam?"):
            self.assertIsNone(self.h.keep(q), q)
        self.assertIn("don't store", self.h.keep("remember that my password is hunter22"))
        self.assertEqual(self.kept, [])


class Skills(Case):
    def test_long_lists_show_the_ones_that_fit(self):
        on = {f"skill-{i}": (f"Does thing {i}", Path(".")) for i in range(9)}
        on["invoice-maker"] = ("Makes invoices for clients", Path("."))
        self.m.shelve("skills", {n: (n, d) for n, (d, _) in on.items()})
        h = type("H", (), {"board": self.b, "skills": type("S", (), {"on": lambda s: on, "lines": lambda s: "all"})()})()
        first = hive.skill_lines(h, "make an invoice for a client").split("\n")
        self.assertTrue(first[0].startswith("- invoice-maker: Makes invoices"))
        self.assertIn("skill-3", first[-1])

    def test_the_owners_skills_come_before_the_tool_skills(self):
        on = {"cv-writing": ("Writes a CV", Path(".")), "tool-files": ("Files and pages", Path(".")), "tool-web": ("Search the web for files", Path(".")),
              "tool-memory": ("Files in memory", Path(".")), "tool-code-project": ("Files in a project", Path("."))}
        self.m.shelve("skills", {n: (n, d) for n, (d, _) in on.items()})
        h = type("H", (), {"board": self.b, "skills": type("S", (), {"on": lambda s: on})()})()
        lines = hive.skill_lines(h, "save the files").split("\n")
        self.assertTrue(lines[0].startswith("- cv-writing"))
        self.assertNotIn("tool-code", "\n".join(lines))
        self.assertLessEqual(sum(x.startswith("- tool-") for x in lines), 2)

    def test_a_long_skill_opens_at_the_part_that_fits(self):
        text = "Start here.\n\n" + "\n\n".join(f"# Part {i}\n\n" + f"Filler words number {i}. " * 60 for i in range(20)) + "\n\n# Refunds\n\nRefund within 14 days."
        self.m.shelve("skills", {"shop": ("shop", text)})
        h = type("H", (), {"board": self.b, "goal": "write the refund policy", "room": lambda s, n: n, "skills": type("S", (), {"text": lambda s, n, l: text})()})()
        out = hive.t_use_skill(h, {"name": "shop"}, "w")
        self.assertIn("Refund within 14 days", out)
        self.assertLess(len(out), 6400)


class ToolSkills(unittest.TestCase):
    def test_every_tool_is_taught_and_nothing_else(self):
        import coder, hands, personal, skills
        code = {t["function"]["name"] for t in coder.READ_TOOLS + coder.EDIT_TOOLS + coder.MAIN_TOOLS} | {"assign", "recall"}
        have = {"hive": set(hive.TOOLS), "computer": set(hands.TOOLS), "code": code, "google": {t["name"] for t in personal.MCP_TOOLS}}
        taught = {}
        for where, shelves in skills.SHELVES.items():
            for x in shelves:
                text = (skills.HOME / f"tool-{x}" / "SKILL.md").read_text(encoding="utf-8")
                names = re.findall(r"(?m)^## (\w+)$", text)
                self.assertEqual(re.search(r"(?m)^tools: (.+)$", text)[1].split(", "), names, x)
                taught.setdefault(where, set()).update(names)
        for where, tools in have.items():
            self.assertEqual(tools - taught[where], set(), where)
        self.assertEqual(taught["code"] - code, set())
        self.assertEqual(taught["google"] - have["google"], set())
        self.assertEqual((taught["hive"] | taught["computer"]) - have["hive"] - have["computer"], set())

    def test_examples_are_real_arguments(self):
        import json, skills
        n = 0
        for f in skills.HOME.glob("tool-*/SKILL.md"):
            for x in re.findall(r"Example(?: step)?: (\{.*?\})(?=[. \n]|$)", f.read_text(encoding="utf-8")):
                json.loads(x)
                n += 1
        self.assertGreater(n, 25)

    def test_an_error_comes_with_advice_unless_switched_off(self):
        import skills
        self.assertIn("ending", skills.tip("save_to_pc"))
        self.assertIn("read_window", skills.tip("press", "computer"))
        self.assertEqual(skills.tip("no_such_tool"), "")
        self.assertLess(max(len(skills.tip(t)) for t in hive.TOOLS), 640)
        was, skills.OFF = skills.OFF, lambda: {"tool-files"}
        self.addCleanup(setattr, skills, "OFF", was)
        self.assertEqual(skills.tip("save_to_pc"), "")


if __name__ == "__main__":
    unittest.main()
