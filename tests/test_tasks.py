"""tasks.py: states, steps, stop, restart recovery, channels. Offline."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tasks import MAX_STEPS, Tasks  # noqa: E402


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.changes = []
        self.t = Tasks(on_change=self.changes.append)

    def tearDown(self):
        self.t.close()

    def test_lifecycle(self):
        task = self.t.start("hive", "Plan my week", channel="School")
        task.step("Queen planned 3 tasks")
        task.ready("Approve: send email to Sam")
        self.assertEqual(self.t.list()[0]["state"], "ready")
        task.working("Writing")
        task.done("Week planned.")
        row = self.t.list()[0]
        self.assertEqual((row["state"], row["summary"], row["now"]), ("done", "Week planned.", ""))
        self.assertEqual([s["text"] for s in row["steps"]], ["Queen planned 3 tasks"])
        self.assertFalse(row["stoppable"])
        task.working("late update")  # a finished task stays finished
        self.assertEqual(self.t.list()[0]["state"], "done")
        self.assertTrue(self.changes)

    def test_stop(self):
        task = self.t.start("operator", "Open Notepad")
        self.assertTrue(self.t.list()[0]["stoppable"])
        self.assertTrue(self.t.request_stop(task.id))
        self.assertTrue(task.stop.is_set())
        task.stopped("Stopped by you")
        self.assertFalse(self.t.request_stop(task.id))
        fixed = self.t.start("routine", "Brief", stoppable=False)
        self.assertFalse(self.t.request_stop(fixed.id))

    def test_steps_are_capped(self):
        task = self.t.start("operator", "Long job")
        for i in range(MAX_STEPS + 50):
            task.step(f"step {i}")
        steps = self.t.list()[0]["steps"]
        self.assertLessEqual(len(steps), MAX_STEPS)
        self.assertEqual(steps[0]["text"], "step 0")
        self.assertEqual(steps[-1]["text"], f"step {MAX_STEPS + 49}")

    def test_channels_and_filter(self):
        self.t.start("hive", "a", channel="Content").ready("look")
        self.t.start("hive", "b", channel="Content")
        self.t.start("hive", "c", channel="School")
        self.t.start("hive", "d")
        chans = {c["name"]: c for c in self.t.channels()}
        self.assertEqual((chans["Content"]["tasks"], chans["Content"]["ready"]), (2, 1))
        self.assertEqual([x["title"] for x in self.t.list(channel="School")], ["c"])

    def test_restart_marks_unfinished_tasks_stopped(self):
        d = tempfile.mkdtemp()
        try:
            a = Tasks(Path(d) / "tasks.db")
            a.start("hive", "cut off")
            a.close()
            b = Tasks(Path(d) / "tasks.db")
            row = b.list()[0]
            self.assertEqual(row["state"], "stopped")
            self.assertIn("restarted", row["summary"])
            b.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
