"""Calendar, Drive and the shared private helper (gcal.py, drive.py, personal.py). Made-up data only: nothing is
downloaded, no browser opens, and the owner's real connections are never read."""
import inspect
import io
import json
import sys
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import drive  # noqa: E402
import gcal  # noqa: E402
import personal  # noqa: E402
from test_gmail import FakeImap, Task, mail  # noqa: E402

NY = """BEGIN:VTIMEZONE
TZID:America/New_York
BEGIN:DAYLIGHT
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE
"""


def ics(*events, zone=""):
    return "BEGIN:VCALENDAR\nX-WR-CALNAME:Classes\n" + zone + "".join(f"BEGIN:VEVENT\n{e.strip()}\nEND:VEVENT\n" for e in events) + "END:VCALENDAR\n"


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def starts(text, a, b):
    return [e["start"].astimezone(timezone.utc).strftime("%m-%d %H:%M") for e in gcal.events(text, a, b)]


class CalendarTests(unittest.TestCase):
    def test_weekly_class_keeps_its_local_time_when_the_clocks_change(self):
        t = ics("UID:1\nSUMMARY:Maths\nDTSTART;TZID=America/New_York:20261026T090000\nDTEND;TZID=America/New_York:20261026T100000\nRRULE:FREQ=WEEKLY;BYDAY=MO", zone=NY)
        self.assertEqual(starts(t, utc(2026, 10, 25), utc(2026, 11, 10)), ["10-26 13:00", "11-02 14:00", "11-09 14:00"])

    def test_moved_cancelled_and_skipped_dates(self):
        base = "UID:1\nSUMMARY:Lab\nDTSTART:20261201T100000Z\nDTEND:20261201T110000Z\n"
        t = ics(base + "RRULE:FREQ=DAILY;COUNT=5\nEXDATE:20261202T100000Z",
                "UID:1\nSUMMARY:Lab (moved)\nRECURRENCE-ID:20261203T100000Z\nDTSTART:20261203T150000Z\nDTEND:20261203T160000Z",
                "UID:1\nSUMMARY:Lab\nSTATUS:CANCELLED\nRECURRENCE-ID:20261204T100000Z\nDTSTART:20261204T100000Z")
        self.assertEqual(starts(t, utc(2026, 11, 1), utc(2027, 1, 1)), ["12-01 10:00", "12-03 15:00", "12-05 10:00"])

    def test_repeat_rules(self):
        days = lambda s, r, n=4: [d.isoformat() for _, d in zip(range(n), gcal.rule_dates(date.fromisoformat(s), r))]
        self.assertEqual(days("2026-01-31", "FREQ=MONTHLY"), ["2026-01-31", "2026-03-31", "2026-05-31", "2026-07-31"])
        self.assertEqual(days("2026-01-30", "FREQ=MONTHLY;BYDAY=-1FR", 3), ["2026-01-30", "2026-02-27", "2026-03-27"])
        self.assertEqual(days("2026-01-01", "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1", 2), ["2026-01-30", "2026-02-27"])
        self.assertEqual(days("2026-12-22", "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH", 4), ["2026-12-22", "2026-12-24", "2027-01-05", "2027-01-07"])
        self.assertEqual(days("2024-02-29", "FREQ=YEARLY", 2), ["2024-02-29", "2028-02-29"])
        t = ics("UID:2\nSUMMARY:X\nDTSTART:20261201T100000Z\nRRULE:FREQ=DAILY;UNTIL=20261203T100000Z")
        self.assertEqual(len(starts(t, utc(2026, 11, 1), utc(2027, 1, 1))), 3)

    def test_what_the_model_is_shown(self):
        t = ics("UID:3\nSUMMARY:Trip\\, day one\nDTSTART;VALUE=DATE:20261228\nDTEND;VALUE=DATE:20261230", "UID:4\nSUMMARY:Dent\n ist\nLOCATION:Osu\nDTSTART:20261228T090000\nDTEND:20261228T093000")
        r = gcal.look([t], "next week", today=date(2026, 12, 25))
        self.assertEqual(r["events"], ["Mon 28 Dec 2026, all day until Tue 29 Dec | Trip, day one", "Mon 28 Dec 2026, 09:00 to 09:30 | Dentist | at Osu"])
        self.assertEqual(gcal.look([t], "next 30 days", find="dentist", today=date(2026, 12, 25))["found"], 1)
        self.assertEqual(gcal.look([t], "date", "2026-12-29", today=date(2026, 12, 25))["found"], 1)  # still on the trip
        self.assertEqual(gcal.look([t], "today", today=date(2026, 12, 25))["found"], 0)

    def test_an_odd_event_does_not_hide_the_rest(self):
        t = ics("UID:5\nSUMMARY:Broken\nDTSTART:rubbish", "UID:6\nSUMMARY:Fine\nDTSTART:20261201T100000Z")
        try:
            got = gcal.events(t, utc(2026, 11, 1), utc(2027, 1, 1))
        except ValueError:
            self.fail("one bad event broke the calendar")
        self.assertEqual([e["title"] for e in got], ["Fine"])

    def test_the_day_is_worked_out_from_the_words(self):
        for text, want in {"am I free on Tuesday afternoon?": ("date", "2026-12-29"), "what's on Friday": ("date", "2026-12-25"), "anything tomorrow": ("tomorrow", ""),
                           "what do I have today": ("today", ""), "my calendar on 9 January": ("date", "2027-01-09"), "on Jan 9th": ("date", "2027-01-09"), "on 2027-02-01": ("date", "2027-02-01"),
                           "meetings next week": ("next week", ""), "when is my next lecture": ("next 30 days", ""), "on the 29th of February": ("date", "2028-02-29")}.items():
            self.assertEqual(gcal.period(text, date(2026, 12, 25)), want, text)

    def test_only_googles_private_link_is_accepted_and_never_shown_in_errors(self):
        good = "https://calendar.google.com/calendar/ical/me%40gmail.com/private-abc123/basic.ics"
        self.assertEqual(gcal.check_link("webcal" + good[5:]), good)
        for bad in ("https://evil.com/calendar/ical/x.ics", "http" + good[5:], "https://calendar.google.com/calendar/u/0/r", "https://calendar.google.com.evil.com/calendar/ical/a.ics", ""):
            with self.assertRaises(ValueError):
                gcal.check_link(bad)
        import webpage
        with mock.patch.object(webpage, "opener") as o:
            o.return_value.open.side_effect = OSError(f"cannot open {good}")
            with self.assertRaises(RuntimeError) as e:
                gcal.download(good)
        self.assertNotIn("abc123", str(e.exception))

    def test_new_events_are_only_a_page(self):
        r = gcal.event_page("Dinner & talk", "2026-12-26", "18:00")
        self.assertTrue(r["url"].startswith("https://calendar.google.com/calendar/render?action=TEMPLATE&text=Dinner+%26+talk"))
        self.assertIn("20261226", gcal.event_page("Trip", "2026-12-26")["url"])
        with self.assertRaises(ValueError):
            gcal.event_page("Dinner", "Saturday")


def office(path, **parts):
    with zipfile.ZipFile(path, "w") as z:
        for name, xml in parts.items():
            z.writestr(name.replace("__", "/") + ".xml", xml)


class DriveTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve() / "My Drive"
        (self.root / "School").mkdir(parents=True)
        (self.root / "School" / "biology notes.txt").write_text("Cells are small.", encoding="utf-8")
        (self.root / "budget.gsheet").write_text('{"doc_id": "x"}')
        (self.root.parent / "secret.txt").write_text("outside")

    def test_find_by_name_and_folder(self):
        f = drive.Folder(self.root)
        r = f.find("school biology")
        self.assertEqual([x["name"] for x in r["files"]], ["biology notes.txt"])
        self.assertIn("Cells", f.read(r["files"][0]["id"])["text"])
        self.assertEqual(f.find("")["found"], 2)
        self.assertEqual(f.find("zebra")["found"], 0)

    def test_google_docs_are_explained(self):
        f = drive.Folder(self.root)
        x = f.find("budget")["files"][0]
        self.assertIn("shortcut", x["note"])
        with self.assertRaisesRegex(ValueError, "Download"):
            f.read(x["id"])

    def test_office_files(self):
        w, s = 'xmlns:w="http://w"', 'xmlns="http://s"'
        office(self.root / "a.docx", word__document=f"<w:document {w}><w:p><w:r><w:t>Hello</w:t></w:r><w:r><w:t xml:space='preserve'> there</w:t></w:r></w:p><w:p><w:r><w:t>Two</w:t></w:r></w:p></w:document>")
        office(self.root / "b.xlsx", xl__sharedStrings=f"<sst {s}><si><t>Rent</t></si></sst>",
               xl__worksheets__sheet1=f"<worksheet {s}><sheetData><row><c t='s'><v>0</v></c><c><v>500</v></c></row></sheetData></worksheet>")
        office(self.root / "c.pptx", ppt__slides__slide1=f"<p:sld xmlns:p='http://p' xmlns:a='http://a'><a:p><a:r><a:t>Title</a:t></a:r></a:p></p:sld>")
        f = drive.Folder(self.root)
        read = lambda n: f.read(f.find(n)["files"][0]["id"])["text"].strip()
        self.assertEqual(read("a docx"), "Hello there\nTwo")
        self.assertIn("Rent | 500", read("b xlsx"))
        self.assertEqual(read("c pptx"), "[Slide 1]\nTitle")

    @unittest.skipUnless(drive.PYLIB.is_dir(), "the PDF add-on isn't installed here")
    def test_pdf(self):
        stream = b"BT /F1 24 Tf 72 700 Td (Exam on 12 January) Tj ET"
        objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        raw, at = b"%PDF-1.4\n", []
        for n, o in enumerate(objs, 1):
            at.append(len(raw))
            raw += b"%d 0 obj%s endobj\n" % (n, o)
        x = len(raw)
        raw += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x
        (self.root / "exam.pdf").write_bytes(raw)
        f = drive.Folder(self.root)
        self.assertIn("Exam on 12 January", f.read(f.find("exam")["files"][0]["id"])["text"])
        (self.root / "broken.pdf").write_bytes(b"not a pdf")
        with self.assertRaises(ValueError):
            f.read(f.find("broken")["files"][0]["id"])

    def test_stays_inside_the_folder_and_never_writes(self):
        f = drive.Folder(self.root)
        f.ids["f9"] = self.root / ".." / "secret.txt"
        with self.assertRaisesRegex(ValueError, "outside"):
            f.read("f9")
        with self.assertRaises(ValueError):
            f.read("C:/Windows/win.ini")
        code = inspect.getsource(drive)
        for bad in ("write_text", "write_bytes", "unlink(", "rmtree", "rename(", "os.remove"):
            self.assertNotIn(bad, code)

    def test_folders_that_are_too_wide_are_refused(self):
        for bad in ("C:\\", str(Path.home()), "C:\\Windows\\System32", str(Path(drive.__file__).parent), str(Path(drive.__file__).parent.parent), "nowhere", ""):
            with self.assertRaises(ValueError, msg=bad):
                drive.check_folder(bad)
        self.assertEqual(drive.check_folder(f'"{self.root}"'), str(self.root))

    def test_long_files_show_the_right_parts(self):
        text = "Intro. " + "filler words here " * 2000 + "The zebra fee is 40 cedis." + " more filler" * 2000
        got, cut = drive.passages(text, "zebra fee")
        self.assertTrue(cut and "40 cedis" in got and got.startswith("Intro") and len(got) < 5000)


def do(action, **k):
    return dict({"action": action, "query": "", "id": "", "to": "", "subject": "", "text": "", "when": "", "date": "", "time": ""}, **k)


class HelperTests(DriveTests.__base__):
    def go(self, goal, use, *steps, turns=()):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        (Path(d.name) / "syllabus.txt").write_text("The exam is worth 60%.", encoding="utf-8")
        self.imap = FakeImap(_5=mail("Maame <maame@x.com>", "Dinner", "Saturday at 6pm?", Message_ID="<a1@x>"))
        opened = {"mail": personal.gmail.Mailbox(self.imap, "me@gmail.com"), "calendar": [ics("UID:1\nSUMMARY:Church\nDTSTART:20261227T090000")], "drive": drive.Folder(d.name)}
        self.pages, self.asked, self.seen, self.can, steps = [], [], [], [], list(steps)

        def tool(name, args):
            out = io.BytesIO()
            personal.serve(inp=[json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}).encode()], out=out, opened=opened)
            r = json.loads(out.getvalue())["result"]
            if r.get("isError"):
                raise RuntimeError(r["content"][0]["text"])
            return json.loads(r["content"][0]["text"])

        def model(msgs, schema):
            self.seen.append(msgs[-2]["content"])
            self.can.append(schema["properties"]["action"]["enum"])
            self.props = set(schema["properties"])
            return steps.pop(0)
        self.task = Task()
        # Resolve relative periods in the fake calendar against the helper's clock too.
        today = date(2026, 12, 25)
        with mock.patch.object(gcal, "date", wraps=date) as clock:
            clock.today.return_value = today
            return personal.Helper(model, tool, lambda *a: self.asked.append(a[:2]), use, self.pages.append, today).run(goal, self.task, turns)

    def test_calendar_question(self):
        r = self.go("what's on my calendar on Sunday?", {"calendar"}, do("answer", text="Church at 9."))
        self.assertIsInstance(r, personal.Private)
        self.assertIn("Sun 27 Dec 2026, 09:00 | Church", self.seen[0])  # the right day, before the model says anything
        self.assertEqual(self.can[0], ["answer"])  # they named the day: no second look that could go wrong
        self.assertIn("In your calendar, Sun 27 Dec 2026:\n- Sun 27 Dec 2026, 09:00 | Church", r)
        r = self.go("am I free tomorrow?", {"calendar"}, do("answer", text="No, you are busy."))
        self.assertIn("Sat 26 Dec 2026:\n- nothing", r)  # the model was wrong, and it shows
        self.assertEqual(self.props, {"action", "text"})  # only the fields this step needs
        self.assertEqual(self.asked, [("calendar", "read")])

    def test_calendar_guidance_and_failure_follow_event_mode(self):
        for can_add, section in ((False, "event_page"), (True, "add_event")):
            steps = iter([do("guidance", query="new_event"), do("new_event", subject="Dinner", date="2026-12-26"),
                          do("answer", text="Failed")])
            seen = []
            def model(msgs, schema):
                seen.append(msgs[-2]["content"])
                return next(steps)
            def tool(name, args):
                if name == "see_calendar":
                    return dict(found=0, events=[], range="Saturday")
                if name == section:
                    raise ValueError("calendar error")
                return dict(title="Dinner", when="Saturday")
            helper = personal.Helper(model, tool, mock.Mock(), ("calendar",), can_add=can_add, max_steps=4)
            helper.run("add dinner on Saturday to my calendar", Task())
            self.assertIn("## " + section, seen[1])
            self.assertIn("calendar error", seen[2])
            self.assertIn("If it fails:", seen[2])

    def test_drive_guidance_requires_search(self):
        self.go("find syllabus", {"drive"}, do("guidance", query="read_file"), do("find_files", query="syllabus"),
                do("guidance", query="read_file"), do("answer", text="Found"))
        self.assertIn("No guidance", self.seen[1])
        self.assertIn("## read_file", self.seen[3])
        self.assertEqual(self.asked, [("drive", "read")])

    def test_new_event_opens_a_page_and_says_it_is_not_saved(self):
        r = self.go("add dinner on Saturday at 6pm to my calendar", {"calendar"}, do("new_event", subject="Dinner", date="2026-12-26", time="18:00"), do("answer", text="Ready."))
        self.assertEqual(len(self.pages), 1)
        self.assertIn("not saved yet", r)
        self.assertIn("Sat 26 Dec 2026 at 18:00", r)
        self.assertNotIn("Ready.", r)  # fixed words: a small model may claim it was added

    def test_no_event_unless_asked(self):
        self.go("what's on my calendar today?", {"calendar"}, do("new_event", subject="X", date="2026-12-26"), do("answer", text="Nothing."))
        self.assertEqual(self.pages, [])

    def test_a_made_up_time_is_refused(self):
        self.go("add dinner on Saturday to my calendar", {"calendar"}, do("new_event", subject="Dinner", date="2026-12-26", time="19:00"),
                do("new_event", subject="Dinner", date="2026-12-26"), do("answer", text="ok"))
        self.assertEqual(len(self.pages), 1)
        self.assertIn("dates=20261226%2F20261227", self.pages[0])  # all day, for the owner to fill in
        for at, text in (("18:00", "come at 6pm"), ("18:30", "6.30 p.m."), ("09:00", "at 9"), ("14:00", "14:00 sharp"), ("12:00", "at noon"), ("15:00", "Friday at 3")):
            self.assertTrue(personal.time_is_given(at, text), text)
        for at, text in (("19:00", "come at 6pm"), ("18:00", "6am"), ("06:00", "6pm"), ("19:00", "on 26 December"), ("later", "6pm")):
            self.assertFalse(personal.time_is_given(at, text), text)

    def test_file_question(self):
        r = self.go("how much is the exam worth? look at the syllabus in my drive", {"drive"}, do("find_files", query="syllabus"), do("read_file", id="f1"), do("answer", text="60%."))
        self.assertEqual(r, "60%.")
        self.assertIn("worth 60%", self.seen[2])
        self.assertNotIn("60%", str(self.task.steps))

    def test_across_mail_and_calendar(self):
        r = self.go("add the dinner from Maame's email to my calendar", {"mail", "calendar"}, do("search_mail", query="from:maame"), do("read_mail", id="5"),
                    do("new_event", subject="Dinner with Maame", date="2026-12-26", time="18:00"), do("answer", text="Done."))
        self.assertEqual(len(self.pages), 1)
        self.assertEqual(["new_event" in c for c in self.can], [False, False, True])  # not before the email was read
        self.assertEqual(self.imap.saved, [])
        self.assertIn("Press Save".lower(), r.lower())

    def test_which_questions_are_private(self):
        for text, want in {"what's on my calendar tomorrow": {"calendar"}, "do I have any meetings today?": {"calendar"}, "when is my next lecture": {"calendar"}, "am I free on Friday?": {"calendar"},
                           "what do I have on Monday": {"calendar"}, "schedule a meeting with Kofi on Friday at 3": {"calendar"}, "find my CV in Google Drive": {"drive"},
                           "summarise the biology notes in my drive": {"drive"}, "add the dinner in Maame's email to my calendar": {"mail", "calendar"}, "any new emails?": {"mail"}, "draft a reply to Maame\u2019s email": {"mail"},
                           "build me a calendar app": set(), "make the study schedule template prettier": set(), "how long is the drive to Kumasi": set(), "my hard drive is full": set(),
                           "what events led to world war 1": set(), "open notepad": set(), "write a python class": set()}.items():
            self.assertEqual(personal.sources(text), want, text)


class ConnectTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_connect_and_forget(self):
        link = "https://calendar.google.com/calendar/ical/me%40gmail.com/private-abc123/basic.ics"
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as docs, mock.patch.object(gcal, "download", return_value=ics()):
            self.assertEqual(personal.status(d), {"mail": "", "calendar": "", "drive": ""})
            self.assertEqual(personal.connect("calendar", {"link": link}, d), "Classes")
            self.assertEqual(personal.connect("calendar", {"link": link}, d), "Classes")  # the same one twice counts once
            self.assertEqual(personal.connect("calendar", {"link": link.replace("me", "you")}, d), "Classes, Classes")
            self.assertNotIn("abc123", (Path(d) / "calendar.key").read_text())
            personal.connect("drive", {"folder": docs}, d)
            self.assertEqual(personal.status(d)["drive"], str(Path(docs).resolve()))
            personal.vault("calendar", d).forget()
            self.assertEqual(personal.status(d)["calendar"], "")

    def test_the_keys_are_ignored_by_git(self):
        self.assertLessEqual({"gmail.key", "calendar.key", "drive.key"}, set((Path(personal.__file__).parent / ".gitignore").read_text(encoding="utf-8").split()))


if __name__ == "__main__":
    unittest.main()
