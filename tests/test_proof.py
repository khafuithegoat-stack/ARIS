"""The critic judges what was really made: real browser test, re-check after every fix, honest ending. Stand-in models, no network."""
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hive  # noqa: E402
import pcfiles  # noqa: E402
import prove  # noqa: E402

OVER = """<!doctype html><title>Snake</title><body style="background:#111;color:#fff"><h1 id=t>Score: 0</h1><button onclick="t.textContent='Score: 0'">Play Again</button>
<script>addEventListener('keydown',()=>{});setTimeout(()=>{t.textContent='Game Over!'},200)</script>"""
DEAD = """<!doctype html><title>Snake</title><body><p>Snake game. Score: 0</p><button>Start</button><script>addEventListener('keydown',()=>{})</script>"""
GOOD = """<!doctype html><title>Snake</title><body><p id=t>Snake game. Score: 0</p><button onclick="this.remove();go=1">Start</button><script>let go=0,n=0;
addEventListener('keydown',e=>{if(go)t.textContent='Snake game. Score: '+(++n)})</script>"""
CAN = bool(prove.browser() and shutil.which("node"))
say = lambda action, answer="", **args: {"thought": "", "action": action, "args": args, "answer": answer, "facts": []}


class Cloud:
    active, used = True, "test/critic-model"
    connected = staticmethod(dict)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.keep = hive.WS, hive.ROOT, pcfiles.folder, pcfiles.open_it, hive.CFG.get("critic_rounds")
        hive.WS, hive.ROOT = self.tmp / "ws", self.tmp
        hive.WS.mkdir()
        (self.tmp / "desk").mkdir()
        pcfiles.folder = lambda where: self.tmp / "desk"
        self.opened = []
        pcfiles.open_it = lambda p: self.opened.append(p)
        hive.CFG["critic_rounds"] = 2
        hive.CFG.setdefault("code", {})["browser_args"] = ["--no-sandbox"]
        self.h = hive.Hive()
        self.h.board = hive.Board(self.tmp / "h.db")
        self.asked, self.roles, self.wanted, self.own = [], [], [], []
        self.h.llm = type("L", (), {})()
        self.h.llm.cloud, self.h.llm.calls, self.h.llm.wake = Cloud(), 0, None
        self.h.llm.json = self.h.llm._json = self.model
        self.h.llm.quick = lambda msgs, show=None: self.quick_says

    def tearDown(self):
        hive.WS, hive.ROOT, pcfiles.folder, pcfiles.open_it, hive.CFG["critic_rounds"] = self.keep
        hive.CFG["code"].pop("browser_args", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def model(self, msgs, schema, role="default", temperature=None, think=True):
        self.roles.append(role)
        if role == "queen":
            return {"tasks": [{"n": 1, "role": "coder", "task": "Build a snake game as game.html", "steps": ["a"], "done_when": ["it can be played"], "depends_on": []}]}
        if schema is hive.TESTS_SCHEMA:
            self.wanted.append(msgs[1]["content"])
            return {"tests": self.own}
        if role == "critic":
            self.asked.append(msgs[1]["content"])
            return self.verdicts.pop(0)
        return self.script.pop(0)

    def build(self, html):
        return [say("write_file", path="game.html", content=html), say("save_to_pc", where="desktop", **{"from": "game.html"}),
                say("open_file", path="game.html"), say("finish", "The game is ready and open.")]


@unittest.skipUnless(CAN, "needs Node and Chrome")
class ProofTest(Base):
    def test_the_browser_test_finds_a_game_that_is_over_or_dead(self):
        for html, want in ((OVER, "over before anyone"), (DEAD, "controls do something"), (GOOD, None)):
            f = self.tmp / "g.html"
            f.write_text(html)
            report, bad = prove.page(f, ["--no-sandbox"])
            self.assertTrue(report)
            self.assertEqual(bool(bad), bool(want), report)
            if want:
                self.assertIn(want, " ".join(bad))

    def test_a_broken_game_goes_back_without_asking_a_model_and_opens_only_when_it_works(self):
        self.script, self.verdicts = self.build(OVER) + self.build(GOOD), [{"checks": [{"need": "done", "met": "yes", "proof": "seen"}], "pass": True, "feedback": ""}]
        out = self.h.run("make me a snake game", team=True)
        self.assertEqual(len(self.asked), 1)  # the broken one never reached the critic model
        self.assertIn("BROWSER TEST OF game.html", self.asked[0])
        self.assertIn("CONTENT OF game.html", self.asked[0])
        self.assertNotIn("Not right yet", out)
        self.assertEqual(len(self.opened), 1)
        self.assertEqual([p.name for p in (self.tmp / "desk").iterdir()], ["game.html"])  # updated, not "game (2).html"
        self.assertIn("Score: '+(++n)", (self.tmp / "desk" / "game.html").read_text())

    def test_it_says_so_when_it_never_gets_right(self):
        self.script, self.verdicts = self.build(OVER) * 3, []
        out = self.h.run("make me a snake game", team=True)
        self.assertIn("Not right yet, after 2 fixes", out)
        self.assertEqual(self.roles.count("fixer") > 0, True)  # the last try gets the strongest models


    def test_a_dead_end_form_and_a_button_that_does_nothing_are_caught(self):
        top = '<!doctype html><html lang=en><meta name=viewport content="width=device-width"><style>button,input{min-height:44px}</style><title>t</title><h1>Shop</h1>'
        lost = top + """<form id=f><input name=email type=email aria-label=Email required><button>Send</button></form><p id=o></p><script>f.onsubmit=e=>{e.preventDefault();o.textContent='Thank you, message sent!'}</script>"""
        kept = lost.replace("o.textContent", "localStorage.mails=(localStorage.mails||'')+f.email.value;o.textContent")
        for html, want in ((lost, "not sent, saved"), (kept, ""), (top + "<button>Buy now</button>", "does nothing"), (top + "<div style='width:900px'>x</div>", "slides sideways")):
            f = self.tmp / "p.html"
            f.write_text(html)
            report, bad = prove.page(f, ["--no-sandbox"], own=[{"name": "has a shop", "js": "if(!$words().includes('Shop'))throw Error('no');return true"}])
            self.assertIn("PASS  critic's test: has a shop", report)
            self.assertIn(want, " ".join(bad)) if want else self.assertEqual(bad, [], report)


class ReviewTest(Base):
    def test_the_list_decides_when_the_critic_waves_something_through(self):
        self.verdicts = [{"checks": [{"need": "both prices", "met": "no", "proof": "only 90 is there"}, {"need": "short", "met": "yes"}], "pass": True, "feedback": ""},
                         {"checks": [{"need": "both prices", "met": "yes", "proof": "90 and 120"}], "pass": True, "feedback": ""}]
        self.assertEqual(self.h.review({"task": "x"}, "y"), (False, "both prices: only 90 is there"))
        self.assertEqual(self.h.review({"task": "x"}, "y"), (True, ""))

    def test_numbers_nobody_gave_and_clashing_times_are_pointed_out(self):
        w = prove.words("Free 9:00 to 13:00. Price 900", "9:00 to 10:30 essay. 10:00 to 13:30 food. We grew 300%.")
        self.assertIn("300%", w)
        self.assertIn("OVERLAP: 9:00-10:30 and 10:00-13:30", w)
        self.assertNotIn("not in the task", prove.words("Price 900 for 3 pages", "It costs 900 for 3 pages."))

    def test_python_is_really_run_but_never_when_it_could_do_harm(self):
        f = self.tmp / "s.py"
        f.write_text("def split(t, n):\n    if n < 1: raise ValueError('n')\n    return [round(t / n)] * n\n")
        lines, failed = prove.run_python(f, [{"call": "sum(split(1000, 3))", "expect": "1000"}, {"call": "split(5, 0)", "expect": "raises ValueError"}])
        self.assertEqual((failed, lines[0][:4], lines[1][:4]), (1, "FAIL", "PASS"))
        for bad in ("import subprocess\ndef a(): pass", "import os\ndef a(): os.remove('x')", "def a(): open('x', 'w')", "def a(): input()"):
            f.write_text(bad)
            self.assertEqual(prove.functions(f), [], bad)

    def test_a_rejected_fix_is_checked_again(self):
        self.script = [say("finish", "It is 5"), say("finish", "It is 6"), say("finish", "It is 7")]
        self.verdicts = [{"pass": False, "feedback": "wrong"}, {"pass": False, "feedback": "still wrong"}, {"checks": [{"need": "done", "met": "yes", "proof": "seen"}], "pass": True, "feedback": ""}]
        self.assertEqual(self.h.run("sum", team=True), "It is 7")
        self.assertEqual(len(self.asked), 3)
        self.assertIn("It used no tools", self.asked[0])

    def test_building_planning_and_checking_never_go_to_the_quick_lane(self):
        core = hive.Core(type("L", (), {"cloud": Cloud()})())
        try:
            order = [{"role": "user", "content": "GOAL: mini game\nYOUR TASK (#1): make snake"}]
            for role in ("coder", "queen", "critic", "fixer"):
                self.assertIsNone(core.lane(order, role))
            self.assertEqual(core.lane(order, "writer"), "fast")
        finally:
            core.cache.close()

    def test_your_own_file_is_never_replaced(self):
        mine = self.tmp / "desk" / "game.html"
        mine.write_text("mine")
        (hive.WS / "game.html").write_text(GOOD)
        hive.t_save_to_pc(self.h, {"where": "desktop", "from": "game.html"}, "coder-1")
        self.assertEqual(mine.read_text(), "mine")
        second = self.tmp / "desk" / "game (2).html"
        second.write_text("the owner changed it")
        hive.t_save_to_pc(self.h, {"where": "desktop", "name": "game.html", "from": "game.html"}, "coder-1")
        self.assertEqual(second.read_text(), "the owner changed it")

    def test_open_the_minigame_opens_the_file(self):
        (hive.WS / "mini_game.html").write_text(GOOD)
        (hive.WS / "notes.md").write_text("x")
        for words in ("okay, then open the minigame for me so I can see how well you did", "Open mini_game.html", "open the game please"):
            self.opened.clear()
            self.assertIn("Opened mini_game.html", self.h.run(words))
            self.assertEqual(len(self.opened), 1)
        for words in ("open notepad", "open the youtube website", "fix the game", "make a new game", "open spotify", "why won't the game open"):
            self.assertIsNone(self.h.named_file(words), words)

    def test_empty_promises_and_stray_markers_go_to_the_team(self):
        for text in ("I'll check the game file right now. Let me open it and see what's going on.", "We're just having fun.NEEDS_TEAM"):
            self.quick_says = text
            self.assertIsNone(self.h.quick("there's nothing on the screen", []))
        self.quick_says = "I can build small apps. What should I make?"
        self.assertEqual(self.h.quick("what can you do", []), self.quick_says)

    def test_it_knows_what_it_did_last(self):
        self.h.board.db.execute("INSERT INTO runs(goal, answer, ts, how) VALUES(?,?,?,'pc')", ("open the game", "Stopped after 25 steps", time.time()))
        self.assertIn("Stopped after 25 steps", self.h.lately())


class CombinedTest(unittest.TestCase):
    """Two workers, one combined answer: a part that was never checked must not end up under "checked"."""

    def go(self, verdicts):
        import tempfile
        h = hive.Hive.__new__(hive.Hive)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        h.board, h.unattended, h.stop, h.on_text, h.looked = hive.Board(":memory:"), False, threading.Event(), lambda t: None, threading.local()
        h.made, h.saved, h.owned, h.pc_proof, h.spoken = None, set(), {}, "", False
        h.llm = type("L", (), {"calls": 0, "cloud": type("C", (), {"active": True, "used": "x"})(), "chat": lambda s, *a, **k: "All of it, smoothly told."})()
        h.plan = lambda goal, history=(): [{"n": n, "role": "writer", "task": f"part {n}", "steps": [], "done_when": [], "deps": []} for n in (1, 2)]
        h.work = lambda goal, t, results, fb="", tries=0: f"result {t['n']}"
        h.evidence = lambda name, task="": ("", [])
        h.page_to_change = lambda goal: None
        h.check_reply = lambda *a, **k: (True, "", False)

        def review(t, result, **k):
            h.looked.down = verdicts[t["n"]] is None
            return bool(verdicts[t["n"]]), "why"
        h.review = review
        return h.run("write both parts", team=True), h.checked

    def test_all_good(self):
        self.assertEqual(self.go({1: True, 2: True}), ("All of it, smoothly told.", "checked \u2713"))

    def test_one_part_never_checked(self):
        answer, label = self.go({1: True, 2: None})
        self.assertEqual(label, "partly checked")
        self.assertIn("Not checked, because the Critic couldn't be reached: part 2", answer)
        self.assertNotIn("part 1", answer)

    def test_nothing_checked_or_never_right(self):
        self.assertEqual(self.go({1: None, 2: None})[1], "not checked")
        answer, label = self.go({1: False, 2: None})
        self.assertEqual(label, "the Critic isn't satisfied")
        self.assertIn("according to the Critic: part 1", answer)


class RaceTest(unittest.TestCase):
    def test_thinking_jobs_wait_for_the_better_model(self):
        c = hive.Cloud()
        c.key, c.on, c.ids, c.keys, c.seen = "k", True, ["nvidia/nemotron-3.5-super-120b", "qwen/qwen4-35b"], {}, time.time() + 1e6
        c.health, c.turn, asked = {m: 1.0 for m in c.ids}, lambda m, b: None, []

        def stream(body, stop=None, **k):
            asked.append(body["model"])
            time.sleep(.6 if "super" in body["model"] else .05)
            yield {"choices": [{"delta": {"content": body["model"]}, "finish_reason": "stop"}]}
        c.stream = stream
        for role in ("coder", "critic", "queen"):
            self.assertIn("super", c.chat([], role, 0, 10))
        self.assertFalse([m for m in asked if "qwen" in m])


if __name__ == "__main__":
    unittest.main()
