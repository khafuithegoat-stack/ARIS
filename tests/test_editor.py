"""Offline tests for editor_bridge.py and the Content Studio's editor actions. A temp folder plays the editor."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import content, editor_bridge
from brain import Brain
from editor_bridge import Editor, srt_to_text

SRT = """1
00:00:00,270 --> 00:00:01,470
I want to show you how

2
00:00:01,470 --> 00:00:20,830
I edit a whole video with free AI

3
00:00:20,830 --> 00:00:45,000
and it runs on a normal laptop.
"""

UPLOAD = """AI Video Editing Tutorial

TITLE AND DESCRIPTION DRAFTS
Edit Videos Free with AI on Any Laptop
"""


def fake_home(d, with_venv=True):
    home = Path(d) / "ai-video-editor"
    (home / "app").mkdir(parents=True)
    (home / "app" / "server.py").write_text("# editor", encoding="utf-8")
    if with_venv:
        (home / ".venv" / "Scripts").mkdir(parents=True)
        (home / ".venv" / "Scripts" / "python.exe").write_text("", encoding="utf-8")
    (home / "tools" / "ffmpeg" / "bin").mkdir(parents=True)
    (home / "tools" / "ffmpeg" / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")).write_text("", encoding="utf-8")
    out = home / "out"
    out.mkdir()
    for name in ("tutorial_16x9_final.mp4", "tutorial_9x16_final.mp4", "tutorial_16x9_draft.mp4", "tutorial_cover.jpg"):
        (out / name).write_bytes(b"x")
    (out / "tutorial.srt").write_text(SRT, encoding="utf-8")
    (out / "tutorial_upload.txt").write_text(UPLOAD, encoding="utf-8")
    (out / "older_9x16_final.mp4").write_bytes(b"x")
    os.utime(out / "older_9x16_final.mp4", (time.time() - 999, time.time() - 999))
    return home


class Down(Editor):
    def running(self, timeout=1.5):
        return False


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = fake_home(self.tmp.name)
        self.ed = Down({"home": str(self.home), "port": 8799}, root=Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_finds_home_and_tools(self):
        self.assertEqual(self.ed.home, self.home)
        self.assertTrue(self.ed.installed())
        self.assertTrue(self.ed.ffmpeg().endswith(("ffmpeg.exe", "ffmpeg")))
        self.assertEqual(self.ed.command()[1:], ["-m", "app.server"])
        env = self.ed.env()
        self.assertEqual(env["EDITOR_PORT"], "8799")
        self.assertTrue(env["PATH"].startswith(str(self.home / "tools" / "ffmpeg" / "bin")))

    def test_falls_back_to_linked_folder(self):
        root = Path(self.tmp.name) / "aris"
        (root / "editor" / "app").mkdir(parents=True)
        (root / "editor" / "app" / "server.py").write_text("", encoding="utf-8")
        ed = Editor({"home": str(Path(self.tmp.name) / "missing")}, root=root)
        self.assertEqual(ed.home, root / "editor")
        self.assertFalse(ed.installed())  # no venv in the linked source folder

    def test_exports_grouped_finals_only_newest_first(self):
        ex = self.ed.exports()
        self.assertEqual([g["base"] for g in ex], ["tutorial", "older"])
        t = ex[0]
        self.assertEqual(sorted(t["videos"]), ["16x9", "9x16"])  # the draft is ignored
        self.assertEqual(t["title"], "AI Video Editing Tutorial")
        self.assertTrue(t["srt"] and t["upload"] and t["cover"])
        self.assertIsNone(ex[1]["srt"])
        self.assertEqual(ex[1]["title"], "older")

    def test_export_source_and_transcript(self):
        src = self.ed.export_source("tutorial")
        self.assertIn("Edit Videos Free with AI", src)
        self.assertIn("I want to show you how I edit a whole video", src)
        self.assertNotIn("-->", src)
        self.assertIn("-->", self.ed.export_transcript("tutorial"))
        with self.assertRaises(ValueError):
            self.ed.export_transcript("older")
        with self.assertRaises(ValueError):
            self.ed.export("nope")

    def test_best_video_prefers_landscape_master(self):
        self.assertTrue(self.ed.best_video("tutorial").endswith("tutorial_16x9_final.mp4"))
        self.assertTrue(self.ed.best_video("older").endswith("older_9x16_final.mp4"))

    def test_send_copies_into_inbox_when_closed(self):
        clip = Path(self.tmp.name) / "clip01.mp4"
        clip.write_bytes(b"video")
        (Path(self.tmp.name) / "notes.txt").write_text("x", encoding="utf-8")
        sent = self.ed.send([clip, clip, Path(self.tmp.name) / "notes.txt"])
        self.assertEqual([w for _, w in sent], ["inbox: clip01.mp4", "inbox: clip01 (2).mp4", "skipped: not a video file"])
        self.assertTrue((self.home / "inbox" / "clip01 (2).mp4").is_file())

    def test_start_refuses_without_install(self):
        ed = Down({"home": str(fake_home(Path(self.tmp.name) / "b", with_venv=False))}, root=Path(self.tmp.name))
        with self.assertRaises(RuntimeError):
            ed.start()

    def test_start_spawns_with_port_and_restarts_after_update(self):
        calls = []

        class Proc:
            def __init__(self, code):
                self.code = code

            def poll(self):
                return None

            def wait(self, *a):
                return self.code

        codes = iter([3, 0])  # first run exits with 3 (Engineer update), the restart exits normally

        def popen(cmd, **kw):
            calls.append((cmd, kw["cwd"], kw["env"]["EDITOR_PORT"]))
            return Proc(next(codes))
        ed = Down({"home": str(self.home), "port": 8799}, root=Path(self.tmp.name), popen=popen)
        with self.assertRaises(RuntimeError):
            ed.start(wait_s=0.6)  # the fake never answers /api/ping
        time.sleep(0.2)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][1:], (str(self.home), "8799"))

    def test_view(self):
        v = self.ed.view()
        self.assertTrue(v["installed"] and v["ffmpeg"])
        self.assertFalse(v["running"])
        self.assertEqual(v["exports"][0]["shapes"], ["16x9", "9x16"])
        self.assertTrue(v["exports"][0]["has_srt"])

    def test_srt_to_text(self):
        self.assertEqual(srt_to_text(SRT), "I want to show you how I edit a whole video with free AI and it runs on a normal laptop.")


class StudioEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = fake_home(self.tmp.name)
        self.ed = Down({"home": str(self.home)}, root=Path(self.tmp.name))
        self.cmds = []

        class Done:
            returncode, stderr = 0, ""

        def runner(cmd, **kw):
            self.cmds.append(cmd)
            Path(cmd[-1]).write_bytes(b"clip")
            return Done()

        def backend(tier, m, temp, mx):
            s = m[0]["content"]
            if "strict critic" in s:
                n = m[1]["content"].split("Criteria:\n")[1].split("\n\nAnswer:")[0].count("\n") + 1
                return json.dumps({"results": [{"n": i, "pass": True, "why": "ok"} for i in range(1, n + 1)]})
            if "short-form video editor" in s:
                self.prompt = m[1]["content"]
                return json.dumps({"clips": [{"start": "0:01", "end": "0:45", "hook": "Free AI editing", "why": "w"}]})
            self.prompt = m[1]["content"]
            return json.dumps({"post": "Edit whole videos with free AI on a normal laptop. #AI"})
        self.st = content.Studio(Brain(backend, available=lambda t: True), content.Queue(), {"platforms": ["x"],
                                 "clips_dir": str(Path(self.tmp.name) / "clips")}, taste_path="missing.md",
                                 editor=self.ed, runner=runner)

    def tearDown(self):
        self.st.q.close()
        self.tmp.cleanup()

    def wait(self):
        for _ in range(200):
            if self.st.job["state"] != "running":
                return self.st.job
            time.sleep(0.02)
        self.fail("job never finished")

    def test_posts_from_an_export(self):
        self.st.post("export-posts", {"base": "tutorial"})
        self.assertEqual(self.wait()["state"], "done")
        self.assertIn("normal laptop", self.prompt)  # written from what is said in the video
        p = self.st.q.list()[0]
        self.assertEqual((p["platform"], p["source"]), ("x", "video: AI Video Editing Tutorial"))

    def test_clips_cut_and_send(self):
        with self.assertRaises(ValueError):
            self.st.post("cut", {})  # nothing found yet
        self.st.post("export-clips", {"base": "tutorial", "n": 3})
        self.assertEqual(self.wait()["state"], "done", self.st.job)
        self.assertEqual(self.st.clip_source, "tutorial")
        self.st.post("cut", {})
        self.assertEqual(self.wait()["state"], "done", self.st.job)
        cmd = self.cmds[0]
        self.assertTrue(cmd[0].endswith(("ffmpeg.exe", "ffmpeg")))  # the editor's own ffmpeg
        self.assertTrue(cmd[cmd.index("-i") + 1].endswith("tutorial_16x9_final.mp4"))
        self.assertIn("crop=ih*9/16:ih,scale=1080:1920", cmd)
        self.assertEqual(len(self.st.cut), 1)
        sent = self.st.post("send", {"all": True})["sent"]
        self.assertEqual(sent[0][1], "inbox: tutorial_16x9_final_clip01.mp4")
        with self.assertRaises(ValueError):
            self.st.post("send", {"files": [str(Path(self.tmp.name) / "anything.mp4")]})  # only clips ARIS cut

    def test_view_includes_editor(self):
        v = self.st.view()
        self.assertEqual(v["editor"]["exports"][0]["base"], "tutorial")

    def test_no_editor_connected(self):
        st = content.Studio(Brain(lambda *a: "", available=lambda t: True), content.Queue(), {}, taste_path="missing.md")
        self.assertIsNone(st.view()["editor"])
        with self.assertRaises(ValueError):
            st.post("editor-start", {})


if __name__ == "__main__":
    unittest.main()
