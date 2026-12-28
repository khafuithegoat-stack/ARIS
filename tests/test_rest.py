"""Models, voices and the hidden browser give their memory back when nobody uses them."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import browser
import hardware
import hive
import voice

NEW = "--sleep-idle-seconds SECONDS   -cram, --cache-ram N"


class LeanArgs(unittest.TestCase):
    def test_adds_only_what_this_server_knows(self):
        self.assertEqual(hardware.lean_args(["x"], 5, 512, NEW), ["--sleep-idle-seconds", "300", "--cache-ram", "512"])
        self.assertEqual(hardware.lean_args(["x"], 5, 512, "an old copy"), [])

    def test_own_settings_win_and_zero_means_never(self):
        self.assertEqual(hardware.lean_args(["x", "-cram", "0", "--sleep-idle-seconds", "9"], 5, 512, NEW), [])
        self.assertEqual(hardware.lean_args(["x"], 0, None, NEW), [])

    def test_a_missing_server_is_no_problem(self):
        self.assertEqual(hardware.lean_args(["/no/such/llama-server"], 5, 512), [])

    def test_a_silly_setting_falls_back(self):
        with mock.patch.dict(hive.CFG, {"rest_minutes": "soon"}):
            self.assertEqual(hive.rest_minutes(), 5)
        with mock.patch.dict(hive.CFG, {"rest_minutes": 0}):
            self.assertEqual(hive.rest_minutes(), 0)


class StartupCheck(unittest.TestCase):
    def check(self, message):
        import io, json
        replies = [io.BytesIO(json.dumps({"data": [{"id": "m"}]}).encode()), io.BytesIO(json.dumps({"choices": [{"message": message}]}).encode())]
        m = hive.ModelManager()
        with mock.patch.object(m, "healthy", return_value=True), mock.patch.object(hive.urllib.request, "urlopen", side_effect=replies):
            return m.capability_check()[0]

    def test_a_model_that_thinks_first_passes_and_a_silent_one_does_not(self):
        self.assertTrue(self.check({"content": "", "reasoning_content": "Okay, the"}))
        self.assertTrue(self.check({"content": "OK"}))
        self.assertFalse(self.check({"content": ""}))


class Resting(unittest.TestCase):
    def test_voices_go_only_after_the_wait(self):
        v = voice.Voice(tempfile.gettempdir())
        v.tts, v.stt, v.used = object(), object(), time.monotonic()
        v.rest(60)
        self.assertIsNotNone(v.stt)
        v.used -= 61
        with v.lock:  # in the middle of speaking
            v.rest(60)
        self.assertIsNotNone(v.stt)
        v.rest(60)
        self.assertIsNone(v.tts or v.stt)

    def test_only_a_hidden_browser_is_closed(self):
        b = browser.Browser(tempfile.gettempdir(), None)
        b.used = time.monotonic() - 100
        with mock.patch.object(b, "alive", return_value=True), mock.patch.object(b, "close") as close:
            b.rest(60)
            close.assert_not_called()
            b.was_hidden = True
            b.rest(600)
            close.assert_not_called()
            b.rest(60)
            close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
