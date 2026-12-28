"""ARIS acts instead of making excuses. The chat of 28 December, 15:35 to 15:38, played again with a model that only makes excuses."""
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import benchmark  # noqa: E402
import hive  # noqa: E402
import pcfiles  # noqa: E402
import prove  # noqa: E402

# the faults of the real game of 28 December: it stops without a word, and max() isn't a function
SNAKE = """<!doctype html><html lang="en"><meta name="viewport" content="width=device-width"><title>Snake Rush</title><style>button{min-height:44px}</style><h1>Snake</h1><p id="s">Score 0</p>
<canvas id="c" width="300" height="300"></canvas><br><button id="b">Start</button><script>
const x=c.getContext('2d');let p,d,n,id,speed=140;const draw=()=>{x.fillStyle='#123';x.fillRect(0,0,300,300);x.fillStyle='#5e9';x.fillRect(p[0]*20,p[1]*20,18,18)};
const step=()=>{const h=[p[0]+d[0],p[1]+d[1]];if(h[0]<0||h[1]<0||h[0]>14||h[1]>14){clearInterval(id);return}p=h;n++;if(n==50)speed=max(50,speed-20);draw()};
b.onclick=()=>{p=[2,7];d=[1,0];n=0;b.hidden=true;s.textContent='Score 0';clearInterval(id);id=setInterval(step,speed);draw()};
addEventListener('keydown',e=>{const v={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];if(v)d=v});</script></html>"""

EXCUSE = "I need to see the screen to fix Snake Rush. Please open snake-rush.html in Chrome and let me know what's wrong."


class Front(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.keep = hive.WS, pcfiles.open_it
        hive.WS = self.tmp / "ws"
        hive.WS.mkdir()
        (hive.WS / "snake-rush.html").write_text("<h1>Snake Rush</h1>")
        self.opened, self.planned, self.seen, self.pc = [], [], [], []
        pcfiles.open_it = lambda p: self.opened.append(p.name)
        self.h = hive.Hive()
        self.h.board = hive.Board(self.tmp / "h.db")
        self.h.computer = lambda goal, stop: (self.pc.append(goal), ("done", "Opened it."))[1]
        self.says = EXCUSE
        self.h.llm = type("L", (), {"calls": 0, "wake": None, "cloud": type("C", (), {"active": True, "used": "x", "connected": staticmethod(dict)})()})()
        self.h.llm.front = lambda msgs, show=None: (self.seen.append(msgs), self.says)[1]

        def plan(goal, history=()):
            self.planned.append((goal, self.h.order))
            raise RuntimeError("planned")
        self.h.plan = plan
        self.h.rework = lambda goal, path, history=(): plan(goal)

    def tearDown(self):
        hive.WS, pcfiles.open_it = self.keep
        shutil.rmtree(self.tmp, ignore_errors=True)

    def say(self, text, history=()):
        try:
            return self.h.run(text, history)
        except RuntimeError:
            return "TEAM"

    def test_the_real_chat_with_the_worst_model(self):
        chat = []
        for text, want in (("Take sneak rush and fix what's wrong with it. Like, there are some problems with it, so fix them.", "TEAM"), ("Open Chrome yourself.", "PC"),
                           ("I said open Chrome yourself. What's the issue with us?", "TEAM"), ("I'm losing my shit rn. can't you open chrome?? it's in your capabilities", "TEAM"),
                           ("open chrome", "PC"), ("now open snake rush", "Opened snake-rush.html")):
            import hands
            find, hands.simple = hands.simple, lambda g: ("open_app", {}) if g.lower() == "open chrome" else None
            try:
                out = self.say(text, chat)
            finally:
                hands.simple = find
            self.assertNotIn("I need to see", out, text)
            self.assertTrue(out.startswith({"PC": "Done on the computer", "TEAM": "TEAM"}.get(want, want)), (text, out))
            chat.append((text, EXCUSE))
        self.assertEqual(self.opened, ["snake-rush.html"])

    def test_old_excuses_and_made_up_results_become_orders_not_examples(self):
        self.says = "DO: Fix snake-rush.html"
        fake = "Done on the computer. Opened Google Chrome; in front now: 'Snake Rush - Google Chrome'."
        self.say("well?", [("hi", "Hey!"), ("fix snake rush", EXCUSE), ("open it", fake), ("open chrome", "[DID: Open Chrome] Done on the computer. Opened Google Chrome.")])
        said = [m["content"] for m in self.seen[0][1:] if m["role"] == "assistant"]
        self.assertEqual(said, ["Hey!", "DO: fix snake rush", "DO: open it", "DO: Open Chrome"])
        asked = [m["content"] for m in self.seen[0][1:] if m["role"] == "user"]
        self.assertIn("nothing was done", asked[2])
        self.assertIn("[TOOLS: Done on the computer. Opened Google Chrome.]", asked[4])
        self.assertNotIn("Snake Rush - Google Chrome", str(self.seen[0][1:]))
        self.assertEqual(self.planned, [("well?", "Fix snake-rush.html")])

    def test_todays_made_up_results_never_reach_the_owner(self):
        chat = []
        for text, lie in (("fix the snake game", "Stopped to ask the owner: Which file should I open? Please tell me the exact name or path."),
                          ("look for it", "I found the file: C:\\Users\\PC\\Desktop\\snake-rush.html. I opened it in Chrome and inspected the console. There are no errors reported in the console."),
                          ("open it for me to fix", "Done on the computer. Opened Google Chrome; in front now: 'Snake Rush - Google Chrome'."),
                          ("I don't see it try again", "Done on the computer. Opened Google Chrome; in front now: 'Snake Rush - Google Chrome'.")):
            self.says = lie
            self.assertEqual(self.say(text, chat), "TEAM", text)
            chat.append((text, lie))
        self.assertEqual(self.h.lately(), "")

    def test_the_critic_reads_every_reply_and_its_no_counts(self):
        verdicts, asked = [], []

        def judge(msgs, schema, role, **k):
            asked.append(msgs[1]["content"])
            return verdicts.pop(0)
        self.h.llm._json = judge
        good, bad = {"true": "yes", "answers": "yes", "act": "no", "problem": "none"}, {"true": "no", "answers": "yes", "act": "no", "problem": "Accra is the capital"}
        for text in ("hey", "Okay.", "capital of ghana?"):
            self.says, verdicts[:] = "Accra.", [good]
            self.assertEqual(self.say(text), "Accra.")
            self.assertEqual(self.h.checked, "checked \u2713")
        self.assertEqual(len(asked), 3)
        self.assertIn("No tool was used", asked[0])
        self.says, verdicts[:] = "Kumasi.", [bad, good]  # refused once, asked again with the reason
        self.say("capital of ghana?")
        self.assertTrue(any("refused by the checker: Accra is the capital" in m[-1]["content"] for m in self.seen))
        verdicts[:] = [dict(good, act="yes")]  # it only talks about something that has to be done
        self.assertEqual(self.say("could you sort my downloads"), "TEAM")
        verdicts[:] = [bad, bad]
        self.assertEqual(self.say("capital of ghana?"), "Kumasi.")
        self.assertEqual(self.h.checked, "the Critic isn't satisfied")
        self.h.llm._json = lambda *a, **k: (_ for _ in ()).throw(OSError("down"))
        self.say("capital of ghana?")
        self.assertEqual(self.h.checked, "not checked")

    def test_a_pc_job_is_checked_against_what_the_tools_did(self):
        asked, no = [], {"true": "no", "answers": "yes", "act": "no", "problem": "ARIS itself is in front, not Chrome"}

        def pc(goal, stop):
            self.pc.append(goal)
            self.h.pc_proof = "- opened Google Chrome\nIn front of the owner now: 'ARIS' (chrome)"
            return "done", "Opened Google Chrome."
        self.h.computer = pc
        self.h.llm._json = lambda msgs, *a, **k: (asked.append(msgs[1]["content"]), no)[1]
        self.says = "PC: Open Google Chrome"
        out = self.say("i want the browser")
        self.assertTrue(out.startswith("That didn't work properly. ARIS itself is in front"), out)
        self.assertEqual(len(self.pc), 2)  # opening is tried once more
        self.assertIn("In front of the owner now: 'ARIS'", asked[0])
        self.says = "PC: Send the message to Ama"
        self.pc.clear()
        self.say("message ama")
        self.assertEqual(len(self.pc), 1)  # anything else is never done twice

    def test_questions_about_its_own_work_get_the_record(self):
        self.h.look = lambda path: True
        self.say("open snake rush")
        for self.says in ("DO: Check what was opened", "I opened Chrome and your email."):
            self.h.llm._json = lambda *a, **k: {"true": "no", "answers": "yes", "act": "yes", "problem": "it never opened email"}
            out = self.say("did you actually open anything just now?")
            self.assertIn("what my tools really did", out)
            self.assertIn("Opened snake-rush.html", out)
            self.assertNotIn("email", out)

    def test_work_that_was_done_is_not_called_undone(self):
        self.h.llm._json = lambda *a, **k: {"true": "yes", "answers": "yes", "act": "yes", "problem": ""}  # what the real model said about Chrome on 28 December
        self.h.computer = lambda goal, stop: (setattr(self.h, "pc_proof", "- opened Google Chrome"), ("done", "Opened Google Chrome."))[1]
        self.says = "PC: Open Google Chrome"
        self.assertEqual(self.say("i want the browser"), "Done on the computer. Opened Google Chrome.")
        self.assertEqual(self.h.checked, "checked \u2713")

    def test_screen_jobs_go_to_the_screen_even_when_the_model_writes_do(self):
        for order, want in (("Open YouTube and search for lofi", "USE_COMPUTER"), ("List all open windows on this PC", "USE_COMPUTER"), ("Open counter.html, change its background to blue", None),
                            ("Test snake-rush.html and fix it", None), ("Look up the weather in Accra", None)):
            self.says = "DO: " + order
            self.assertEqual(self.h.quick("x", []), want, order)

    def test_small_talk_is_answered_even_when_the_model_wants_to_act(self):
        self.h.llm._json = lambda *a, **k: {"true": "yes", "answers": "yes", "act": "no"}
        for text, order, answer in (("what's 15% of 240", "DO: Calculate 15% of 240", "36."), ("Okay.", "DO: Open the file snake-rush.html", "Good."), ("thanks, that's great", "DO: Test snake-rush.html", "Any time."),
                                    ("give me a name for my cat", "PC: Open a text editor to suggest cat names", "Miso.")):
            says = [order, answer]
            self.h.llm.front = lambda msgs, show=None: says.pop(0) if len(says) else "x"
            self.assertEqual(self.say(text), answer, text)
        self.h.llm.front = lambda msgs, show=None: "DO: Open the file snake-rush.html"  # "okay" after an offer is a yes
        self.assertIn("Opened snake-rush.html", self.say("okay", [("is it done", "Yes. Shall I open it?")]))
        self.h.llm.front = lambda msgs, show=None: "DO: List capabilities"
        self.assertIn("build apps, games", self.say("What are your capabilities currently?"))
        self.assertIn("Opened snake-rush.html", self.say("what are you working on"))

    def test_a_file_that_does_not_show_up_is_said_to_be_missing(self):
        for seen, want in ((True, "Opened snake-rush.html"), (False, "I can't see it on your screen")):
            self.h.look = lambda path: seen
            self.assertIn(want, self.say("open snake rush"))
        self.assertIn("I can't see it", self.h.lately())

    def test_ariss_own_window_is_not_chrome(self):
        import hands
        o = hands.Operator.__new__(hands.Operator) if hasattr(hands, "Operator") else None
        cls = next(v for v in vars(hands).values() if isinstance(v, type) and hasattr(v, "wait_for"))
        o = o or cls.__new__(cls)
        o.wait_s, front = .1, {"hwnd": 5, "title": "ARIS", "app": "chrome"}
        o.screen = type("S", (), {"front": lambda s: front})()
        self.assertIsNone(o.wait_for({5}, ["chrome", "google chrome"]))
        front = {"hwnd": 6, "title": "New Tab - Google Chrome", "app": "chrome"}
        self.assertEqual(o.wait_for({5}, ["chrome"])["hwnd"], 6)

    def test_orders_go_where_they_belong(self):
        self.says = "PC: Open Google Chrome"
        self.assertIn("Done on the computer", self.say("cant you just do it for me with the browser"))
        self.assertEqual(self.pc, ["Open Google Chrome"])
        self.says = "DO: Open the file snake-rush.html"
        self.assertIn("Opened snake-rush.html", self.say("let me see that one we did earlier"))
        self.says = "It is 36."
        self.assertEqual(self.say("whats 15% of 240"), "It is 36.")

    def test_it_always_knows_what_it_can_do(self):
        def dead(msgs, show=None):
            raise OSError("no answer")
        for front in (dead, lambda m, s=None: "", lambda m, s=None: "I only process text."):
            self.h.llm.front = front
            for q in ("What are your capabilities currently?", "what can you do"):
                out = self.say(q)
                self.assertIn("build apps, games", out)
                self.assertIn("use this PC", out)

    def test_honest_answers_are_kept(self):
        for q, a in (("who will win the election in 2040?", "I can't know that."), ("are you conscious?", "I'm not sure what that would mean for me."), ("is python hard to learn", "No. Start with one small script."),
                     ("why did you stop?", "I ran out of steps while opening the game.")):
            self.assertFalse(self.h.dodges(q, a), a)
        for a in (EXCUSE, "I can't open apps. You can open it yourself.", "Please paste the code here.", "I only communicate via text.", "I am unable to open local files directly on your PC."):
            self.assertTrue(self.h.dodges("open the game", a), a)

    def test_files_are_found_by_how_people_say_them(self):
        for name in ("mini_game.html", "budget-planner.html"):
            (hive.WS / name).write_text("x")
        for text, want in (("sneak rush", "snake-rush.html"), ("the snakerush thing", "snake-rush.html"), ("fix my budget planner please", "budget-planner.html"), ("mini game", "mini_game.html"), ("open spotify", None), ("the budget for food", None)):
            got = self.h.file_meant(text)
            self.assertEqual(got and got.name, want, text)
        for text in ("open chrome", "open spotify", "open youtube", "open settings", "start a timer", "run a test on the page"):
            self.assertIsNone(self.h.named_file(text), text)

    def test_empty_notes_do_not_come_back(self):
        b = self.h.board
        b.db.execute("INSERT INTO facts(text, source, ts) VALUES(?,?,?)", ("The task requires specific device capabilities that are currently absent in the shared memory.", "researcher-1", time.time()))
        b.db.execute("INSERT INTO facts_fts(rowid, text) SELECT id, text FROM facts")
        self.assertEqual(b.recall("what are your capabilities"), [])
        b.remember("The hive memory lacks information on the device.", "researcher-1")
        b.remember("The exam is on 12 January", "writer-1")
        self.assertEqual([f["text"] for f in b.facts_list()][1:], ["The exam is on 12 January"])

    def fixer(self, *versions):
        """A page that needs fixing, and a model that hands in these versions."""
        (hive.WS / "snake-rush.html").write_text(SNAKE)
        left, self.orders = list(versions), []
        del self.h.rework  # the real one
        self.h.llm.chat = lambda msgs, role, t=None, **k: (self.orders.append(msgs[-1]["content"]), left.pop(0))[1]
        self.h.llm._json = lambda msgs, schema, *a, **k: {"tests": []} if schema is hive.TESTS_SCHEMA else {"checks": [{"need": "done", "met": "yes", "proof": "seen"}], "pass": True, "feedback": "", "true": "yes", "answers": "yes", "act": "no"}
        hive.CFG.setdefault("code", {})["browser_args"] = ["--no-sandbox"]
        self.says = "DO: Test snake-rush.html, find what makes it freeze, fix it and open it"

    @unittest.skipUnless(prove.browser() and shutil.which("node"), "needs Node and Chrome")
    def test_fixing_a_game_replaces_it_only_with_one_that_works(self):
        good = SNAKE.replace("clearInterval(id);return", "clearInterval(id);s.textContent='Game over. Score '+n;b.hidden=false;b.textContent='Play again';return").replace("speed=max(", "speed=Math.max(")
        self.fixer("- I looked at it\n```html\n" + SNAKE.replace("Snake", "Snake!") + "\n```", "- The crash had no message\n- max() didn't exist\n```html\n" + good + "\n```")
        desk = self.tmp / "snake-rush.html"
        desk.write_text(SNAKE)
        self.h.owned = {}  # a copy from before ARIS kept a list of them
        folder, pcfiles.folder = pcfiles.folder, lambda where: self.tmp if where == "desktop" else self.tmp / "none"
        hive.ROOT, keep = self.tmp, hive.ROOT
        try:
            out = self.say("fix the snake game, it freezes")
            self.assertIn("Fixed snake-rush.html", out)
            self.assertIn("- max() didn't exist", out)
            self.assertEqual((hive.WS / "snake-rush.html").read_text(), good)
            self.assertEqual(desk.read_text(), good)
            self.assertEqual(len(self.orders), 2)
            self.assertIn("the game freezes", self.orders[0])
            self.assertIn("Math.max", self.orders[0])
            self.assertIn("Not right yet", self.orders[1])
            self.assertEqual(self.opened, ["snake-rush.html"])
            self.assertIn("Put back the version", self.say("undo that"))
            self.assertEqual((hive.WS / "snake-rush.html").read_text(), SNAKE)
            self.assertEqual(desk.read_text(), SNAKE)
        finally:
            hive.ROOT, pcfiles.folder = keep, folder

    @unittest.skipUnless(prove.browser() and shutil.which("node"), "needs Node and Chrome")
    def test_a_fix_that_never_works_leaves_the_file_alone_and_says_so(self):
        self.fixer("no code at all", "```html\n" + SNAKE + "\n```", "sorry")
        out = self.say("fix the snake game, it freezes")
        self.assertIn("couldn't get snake-rush.html right in 3 tries", out)
        self.assertEqual((hive.WS / "snake-rush.html").read_text(), SNAKE)
        self.assertEqual(self.opened, [])

    def test_which_messages_mean_changing_a_page(self):
        (hive.WS / "counter.html").write_text("x")
        self.h.order = None
        for text, want in (("fix the snake game, it freezes", "snake-rush.html"), ("fix sneak rush", "snake-rush.html"), ("make the counter blue", "counter.html"), ("add a high score to snake rush", "snake-rush.html"),
                           ("build me a new snake game", None), ("fix my essay", None), ("open snake rush", None), ("change my wallpaper", None), ("add milk to my list", None)):
            got = self.h.page_to_change(text)
            self.assertEqual(got and got.name, want, text)

    def test_files_after_the_json_are_read(self):
        o = hive.parse_json('{"thought": "", "action": "write_file", "args": {"path": "a.html", "content": ""}, "answer": "", "facts": []}\n```html\n<p class="x">hi</p>\n<script>a={"b":1}</script>\n```')
        self.assertEqual(o["args"]["content"], '<p class="x">hi</p>\n<script>a={"b":1}</script>')
        self.assertEqual(hive.parse_json('{"answer": "two\nlines"}')["answer"], "two\nlines")

    def test_the_message_list_is_readable(self):
        rows = benchmark.fronts()
        self.assertGreaterEqual(len(rows), 45)
        self.assertTrue(all(x in ("pc", "do", "talk") or x.startswith("open:") for w, _, _ in rows for x in w.split("/")))


if __name__ == "__main__":
    unittest.main()
