"""Exercise the model boundaries without a server, user profile or model."""
import sys
import threading
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coder
import hive
import skills


class Discovery(unittest.TestCase):
    def setUp(self):
        self.docs = {n: ("description", skills.HOME / n / "SKILL.md")
                     for n in skills.GUIDES | {"google-sheets", "research-when-stuck"}}
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        external = Path(home.name) / ".claude" / "skills" / "liquid-glass" / "SKILL.md"
        external.parent.mkdir(parents=True)
        external.write_text("External owner instructions", encoding="utf-8")
        with patch.object(Path, "home", return_value=Path(home.name)), patch.object(coder, "ROOT", Path(home.name)):
            self.docs.update(coder.skills(home.name))
        self.off = set()
        self.h = h = hive.Hive.__new__(hive.Hive)
        h.skills = skills.Skills(skills.HOME.parent, lambda: self.docs, lambda: self.off)
        h.board = Mock()
        h.board.brief.return_value = ""
        h.board.mem.search.return_value = []
        h.computer_ok = lambda: False
        h.lately = lambda: ""
        h.on_text = Mock()
        h.llm = SimpleNamespace(front=Mock(return_value="Here are the skills."), cloud=SimpleNamespace(active=False))

    def prompt(self):
        with patch.object(hive.guide, "recent_files", return_value=[]):
            self.h.quick("List your skills", [])
        return self.h.llm.front.call_args.args[0][0]["content"]

    def test_chat_and_self_lookup_show_all_roles_without_bodies(self):
        for text in (self.prompt(), hive.t_about_aris(self.h, {"question": "your skills"}, "w")):
            self.assertIn("Owner's saved skills: google-sheets, liquid-glass, research-when-stuck", text)
            for name in self.docs:
                self.assertIn(name, text)
            self.assertNotIn("## save_to_pc", text)
        self.assertNotIn("use_computer", hive.usable(self.h, False))

    def test_worker_scope_and_exact_section(self):
        note = hive.extras_note(self.h)
        self.assertIn("tool-files", note)
        self.assertNotIn("tool-google", note)
        self.assertNotIn("tool-code", note)
        out = hive.t_use_skill(self.h, {"name": "tool-files", "tool": "save_to_pc"}, "w")
        self.assertIn("Tool guidance", out)
        self.assertIn("## save_to_pc", out)
        self.assertNotIn("## open_file", out)
        for name in ("google-sheets", "research-when-stuck", "liquid-glass"):
            self.assertIn("owner's skill", hive.t_use_skill(self.h, {"name": name}, "w"))

    def test_large_owner_catalog_does_not_hide_tool_guides(self):
        self.docs.update({f"owner-{n}": ("test", Path(".")) for n in range(55)})
        text = hive.skill_lines(self.h, "anything")
        for shelf in skills.SHELVES["hive"]:
            self.assertIn("tool-" + shelf, text)

    def test_long_section_stays_scoped_and_missing_guides_fail_closed(self):
        path = self.root / "long.md"
        path.write_text("## save_to_pc\n" + "x" * 5000 + "\n## open_file\nother", encoding="utf-8")
        self.docs["tool-files"] = ("test", path)
        self.h.board.mem.search.return_value = [("title", "unrelated advice", "tool-files")]
        args = {"name": "tool-files", "tool": "save_to_pc"}
        result = hive.t_use_skill(self.h, args, "worker")
        self.assertIn("## save_to_pc", result)
        self.assertNotIn("unrelated advice", result)
        self.assertNotIn("open_file", result)
        with self.assertRaises(ValueError):
            hive.t_use_skill(self.h, dict(args, tool="unknown"), "worker")
        path.unlink()
        with self.assertRaises(ValueError):
            hive.t_use_skill(self.h, args, "worker")
        with patch.object(skills, "HOME", self.root):
            for role, action in (("google", "search_mail"), ("computer", "press")):
                self.assertFalse(skills.has_guide(role))
                self.assertNotIn("##", skills.guidance(role, action, [action]))
                self.assertEqual(skills.tip(action, role), "")

    def test_missing_disabled_and_other_roles(self):
        self.off.update(["tool-files", "google-sheets"])
        self.docs.pop("tool-web")
        prompt = self.prompt()
        for name in ("tool-files", "google-sheets", "tool-web"):
            self.assertNotIn(name, prompt)
        for name in ("tool-files", "google-sheets", "tool-web", "tool-code-team", "tool-google", "unknown"):
            with self.assertRaises(ValueError):
                hive.t_use_skill(self.h, {"name": name}, "w")
        self.off.update(set(self.docs) - {"tool-google"})
        self.assertNotIn("use_skill", hive.usable(self.h, False))
        self.assertIn("tool-google", self.prompt())

    def test_all_disabled(self):
        self.off.update(self.docs)
        self.assertIn("No enabled skills", self.prompt())
        self.assertEqual(hive.extras_note(self.h), "")
        self.assertNotIn("use_skill", hive.usable(self.h, False))

    def test_code_and_specialist_lookups(self):
        session = self.session()
        with patch.object(coder, "skills", return_value=self.docs), patch.object(skills, "OFF", lambda: self.off):
            with patch.object(coder.hardware, "detect"), patch.object(coder.hardware, "summary", return_value="test"):
                prompt = coder.Session.system(session)
            self.assertIn("tool-code-team", prompt)
            self.assertNotIn("tool-files", prompt)
            self.assertNotIn("## assign", prompt)
            self.assertIn("## assign", coder.Session.t_skill(session, {"name": "tool-code-team"})[0])
            self.off.update(["tool-code-team", "tool-computer", "tool-google", "google-sheets"])
            for name in ("tool-code-team", "tool-files", "google-sheets", "missing"):
                self.assertTrue(coder.Session.t_skill(session, {"name": name})[0].startswith("No skill"))
            for role, tool in (("computer", "press"), ("google", "search_mail")):
                self.assertFalse(skills.has_guide(role))
                self.assertNotIn("##", skills.guidance(role, tool, [tool]))

    def session(self):
        s = coder.Session.__new__(coder.Session)
        s.folder, s.mode, s.team = self.root, "ask", False
        s.hub, s.local, s.update, s.loop = Mock(), threading.local(), Mock(), Mock(return_value="ok")
        s.hub.mcp_tools.return_value = []
        s.hub.review.return_value = False
        return s

    def test_reserved_guides_and_owner_prefix(self):
        project = self.root / "project"
        for base in (self.root / "skills", self.root / ".claude/skills", project / ".claude/skills"):
            for name in ("tool-code-project", "tool-design"):
                folder = base / name
                folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text(str(base), encoding="utf-8")
        with patch.object(coder, "ROOT", self.root), patch.object(Path, "home", return_value=self.root):
            catalog = coder.skills(project)
            self.assertEqual(catalog["tool-code-project"][1].parents[1], self.root / "skills")
            self.assertEqual(catalog["tool-design"][1].parents[1], project / ".claude/skills")
            self.assertRegex(skills.inventory(catalog), r"Owner's saved skills: .*tool-design")
            catalog["tool-code-project"][1].unlink()
            self.assertNotIn("tool-code-project", coder.skills(project))
            with self.assertRaises(ValueError):
                skills.Skills(self.root, lambda: catalog, set).write("Tool Code Project", "", "replacement")

    def test_helper_and_team_prompts_offer_only_scoped_loading(self):
        s = self.session()
        s.environment = Mock(return_value="test")
        def names(tools):
            return [t["function"]["name"] for t in tools]
        with patch.object(coder, "skills", return_value=self.docs), patch.object(skills, "OFF", lambda: self.off):
            for kind in ("explore", "work"):
                s.t_agent({"kind": kind, "task": "test"}, {"id": 1})
                msgs, tools = s.loop.call_args.args[:2]
                self.assertIn("tool-code-project", msgs[0]["content"])
                self.assertNotIn("tool-files", msgs[0]["content"])
                self.assertEqual(names(tools).count("skill"), 1)
                if kind == "explore":
                    self.assertNotIn("run", names(tools))
            s.team = True
            with patch.object(coder, "load_team", return_value={}):
                self.assertIn("skill", names(s.tools()))
                self.assertNotIn("run", names(s.tools()))
            s._job(dict(event={}, worker="reader", files=[], goal="test", steps=[], done_when=[], skill="liquid-glass"),
                   dict(job="read", models=[], tools="read"), {}, set())
            msgs, tools = s.loop.call_args.args[:2]
            self.assertIn("tool-code-team", msgs[0]["content"])
            self.assertIn("External owner instructions", msgs[1]["content"])
            self.assertIn("skill", names(tools))
            s.mode = "plan"
            self.assertNotIn("run", names(s.tools()))
            self.assertIn("skill", names(s.tools()))
            self.off.update(self.docs)
            for kind in ("main", "work", "explore"):
                self.assertNotIn("skill", names(s.tools(kind)))
            self.assertNotIn("## Skills", s.system())

    def test_slash_suggestions_and_expansion_match(self):
        s = self.session()
        s.lock, s.events, s.busy, s.procs = threading.Lock(), [], False, {}
        s.partial = s.activity = s.thought = s.title = ""
        s.todos, s.size = [], lambda: 0
        hub = SimpleNamespace(get=lambda sid: s, cfg={}, mcp_errors=[])
        self.off.add("tool-code-team")
        with patch.object(coder, "commands", return_value={}), patch.object(coder, "skills", return_value=self.docs), patch.object(skills, "OFF", lambda: self.off):
            offered = coder.Hub.state(hub, "test", {})["commands"]
            for name in self.docs:
                self.assertEqual(name in offered, s.expand("/" + name) != "/" + name)
            self.assertNotIn("tool-code-team", offered)
            self.assertNotIn("tool-google", offered)
            self.assertIn("tool-code-project", offered)

    def test_failure_tips_and_denial(self):
        s = self.session()
        s.emit, s.permit = Mock(return_value={}), Mock(return_value=None)
        s.t_run = Mock(return_value=("exit code 1", {"bad": True}))
        call = {"function": {"name": "run", "arguments": "{}"}}
        spec = {"run": {"function": {"parameters": {}}}}
        result = s.do(call, spec)
        self.assertIn("Example:", result)
        self.assertIn("If it fails:", result)
        with patch.object(skills, "OFF", return_value={"tool-code-project"}):
            self.assertEqual(s.do(call, spec), "exit code 1")
        s.t_run.side_effect = PermissionError("denied")
        self.assertEqual(s.do(call, spec), "ERROR: denied")

    def test_worker_dispatch_and_final_inventory(self):
        h = self.h
        h.check_stop, h.steps, h.did = Mock(), lambda: 5, {}
        h.model_for = lambda role: "mock"
        h.llm._json = Mock(side_effect=[dict(action="use_computer"), dict(action="about_aris", args={"question": "skills"}),
                                       dict(action="open_file"), dict(action="finish", answer="ok")])
        blocked = Mock()
        with patch.dict(hive.TOOLS, use_computer=(blocked, ""), open_file=(Mock(side_effect=PermissionError("denied")), "")), \
                patch.object(hive.guide, "about", return_value="x" * 6000), patch.object(hive.guide, "recent_files", return_value=[]), \
                patch.object(hive, "log"), patch.object(skills, "tip") as tip:
            h.work("list skills", dict(role="coder", n=1, task="list skills", deps=[]), {})
            blocked.assert_not_called()
            tip.assert_not_called()
            msgs = h.llm._json.call_args.args[0]
            self.assertIn("tool-google", msgs[-3]["content"])
            self.assertIn("denied", msgs[-1]["content"])
