"""Google through Composio, against a stand-in for Composio's server. No network, no real account."""
import base64
import io
import json
import sys
import tempfile
import threading
import unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import composio_link as cl  # noqa: E402
import gmail  # noqa: E402
import personal  # noqa: E402

KEY = "ak_test_1234567890"
FAKE = {"signed_in": set(), "calls": [], "sessions": 0, "dead": set(), "revoked": []}
MAILS = [{"messageId": "18f2ab", "threadId": "t9", "messageTimestamp": "2026-12-24T09:30:00Z", "labelIds": ["INBOX", "UNREAD"], "subject": "Invoice",
          "sender": "Ama <ama@shop.com>", "to": "me@gmail.com", "messageText": "Please pay by Friday.\n> old", "attachmentList": [{"filename": "a.pdf"}]},
         {"id": "18f2ac", "threadId": "t8", "payload": {"headers": [{"name": "From", "value": "Kojo <k@x.com>"}, {"name": "Subject", "value": "Hi"}],
          "parts": [{"mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(b"See you at 6pm").decode().rstrip("=")}}]}}]


def tool(name, a):
    if name == "GMAIL_GET_PROFILE":
        return {"response_data": {"emailAddress": "me@gmail.com"}}
    if name == "GMAIL_FETCH_EMAILS":
        return {"messages": MAILS, "resultSizeEstimate": 2}
    if name == "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID":
        return next(m for m in MAILS if a["message_id"] in m.values())
    if name == "GOOGLECALENDAR_EVENTS_LIST_ALL_CALENDARS":
        return {"calendars": [{"events": [{"summary": "Church", "start": {"dateTime": "2026-12-27T09:00:00Z"}, "end": {"dateTime": "2026-12-27T11:00:00Z"}},
                                          {"summary": "Gone", "status": "cancelled", "start": {"date": "2026-12-27"}, "end": {"date": "2026-12-28"}}]},
                              {"events": [{"summary": "Holiday", "start": {"date": "2026-12-27"}, "end": {"date": "2026-12-28"}}]}]}
    if name == "GOOGLEDRIVE_FIND_FILE":
        return {"files": [{"id": "D1", "name": "Notes", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-12-01T00:00:00Z"},
                          {"id": "D2", "name": "b.txt", "mimeType": "text/plain", "size": "5"}]}
    if name == "GOOGLEDRIVE_DOWNLOAD_FILE":
        return {"downloaded_file_content": "Mitosis has four phases." if a["fileId"] == "D1" else "plain"}
    return {"ok": True}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, o):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(o).encode())

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers["x-api-key"] != KEY:
            return self.out(401, {"error": {"message": "bad key " + self.headers["x-api-key"]}})
        if self.path == "/tool_router/session":
            FAKE["sessions"] += 1
            FAKE["body"] = b
            return self.out(201, {"session_id": f"trs_{FAKE['sessions']}"})
        if any(d in self.path for d in FAKE["dead"]):
            return self.out(404, {"error": {"message": "no session"}})
        if self.path.endswith("/link"):
            return self.out(201, {"redirect_url": FAKE.get("url", "https://connect.composio.dev/link/lk_1")})
        if self.path.endswith("/revoke"):
            FAKE["revoked"].append(self.path)
            return self.out(200, {})
        FAKE["calls"].append((b["tool_slug"], b["arguments"]))
        self.out(200, {"data": FAKE.get("data") or tool(b["tool_slug"], b["arguments"]), "error": FAKE.get("error")})

    def do_GET(self):
        self.out(200, {"items": [{"slug": s, "connected_account": {"id": "ca_" + s, "status": "ACTIVE"}} for s in FAKE["signed_in"]]
                       + [{"slug": "googledrive", "connected_account": {"id": "x", "status": "EXPIRED"}}]})


class Base(unittest.TestCase):
    def setUp(self):
        FAKE.update(signed_in=set(), calls=[], sessions=0, dead=set(), revoked=[], error=None, data=None)
        FAKE.pop("url", None)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        for p in (mock.patch.object(cl, "API", f"http://127.0.0.1:{srv.server_port}"), mock.patch.object(gmail, "_dpapi", lambda d, lock: d[::-1])):
            p.start()
            self.addCleanup(p.stop)
        self.home = Path(tempfile.mkdtemp())
        self.link = personal.composio(self.home)

    def on(self):
        FAKE["signed_in"] = {"gmail", "googlecalendar"}
        self.link.connect(KEY)
        return self.link


class LinkTests(Base):
    def test_wrong_key_is_not_saved_or_repeated(self):
        with self.assertRaises(ValueError) as e:
            self.link.connect("ak_wrong_123456789")
        self.assertNotIn("ak_wrong", str(e.exception))
        self.assertIsNone(self.link.saved())

    def test_other_kinds_of_key_are_named(self):
        for key, word in {"ck_1234567890abc": "For You", "uak_1234567890ab": "user key", "ak_**xyz1": "hidden", "hello": "full key"}.items():
            with self.assertRaises(ValueError) as e:
                self.link.connect(key)
            self.assertIn(word, str(e.exception))
        self.assertEqual(FAKE["sessions"], 0)
        FAKE["signed_in"] = set()
        self.link.connect(f'COMPOSIO_API_KEY="{KEY}"\n')
        self.assertEqual(self.link.saved(), {})

    def test_connects_and_the_key_is_not_readable_on_disk(self):
        self.on()
        self.assertEqual(self.link.saved(), {"mail": "me@gmail.com", "calendar": "connected"})  # the expired Drive sign-in doesn't count
        self.assertNotIn(KEY, (self.home / "composio.key").read_text())
        self.assertEqual(personal.status(self.home), {"mail": "me@gmail.com (through Composio)", "calendar": "connected (through Composio)", "drive": ""})

    def test_only_safe_tools_are_asked_for(self):
        self.on()
        names = [t for v in FAKE["body"]["tools"].values() for t in v["enable"]]
        self.assertFalse([n for n in names if any(w in n for w in ("SEND", "DELETE", "TRASH", "UPDATE", "PATCH", "MOVE", "SHARE"))])
        self.assertIs(FAKE["body"]["instant"], False)
        with self.assertRaises(RuntimeError):
            self.link.run("GMAIL_SEND_EMAIL", {})
        self.assertNotIn("GMAIL_SEND_EMAIL", [c[0] for c in FAKE["calls"]])

    def test_sign_in_page_must_be_composio(self):
        self.on()
        self.assertTrue(self.link.sign_in("drive").startswith("https://connect.composio.dev/"))
        for bad in ("http://connect.composio.dev/x", "https://evil.com/?composio.dev", "https://xcomposio.dev/a"):
            FAKE["url"] = bad
            with self.assertRaises(RuntimeError):
                self.link.sign_in("drive")

    def test_an_ended_session_is_replaced(self):
        self.on()
        FAKE["dead"] = {"trs_1/"}
        self.assertEqual(self.link.run("GMAIL_GET_PROFILE", {})["emailAddress"], "me@gmail.com")
        self.assertEqual(FAKE["sessions"], 2)

    def test_disconnect_signs_out_and_deletes_the_key(self):
        self.on()
        self.assertTrue(self.link.forget())
        self.assertEqual(len(FAKE["revoked"]), 2)
        self.assertIsNone(self.link.saved())

    def test_a_google_error_is_an_error(self):
        self.on()
        FAKE["error"] = "quota"
        with self.assertRaises(RuntimeError):
            cl.Mail(self.link).search("x")


class AppTests(Base):
    def test_mail(self):
        m = cl.Mail(self.on())
        r = m.search("from:ama")
        self.assertEqual([(e["id"], e["subject"], e["unread"]) for e in r["emails"]], [("1", "Invoice", True), ("2", "Hi", False)])
        one = m.read("1")
        self.assertEqual((one["text"], one["attachments"]), ("Please pay by Friday.", ["a.pdf"]))
        self.assertEqual(m.read("2")["text"], "See you at 6pm")
        with self.assertRaises(ValueError):
            m.read("9")

    def test_a_reply_stays_in_its_conversation(self):
        m = cl.Mail(self.on())
        m.search()
        self.assertEqual(m.draft("Ok", reply_to_id="1"), {"saved": True, "to": "ama@shop.com", "subject": "Re: Invoice"})
        self.assertEqual(FAKE["calls"][-1], ("GMAIL_CREATE_EMAIL_DRAFT", {"body": "Ok", "is_html": False, "user_id": "me", "thread_id": "t9", "recipient_email": "ama@shop.com"}))

    def test_calendar(self):
        c = cl.Calendar(self.on())
        r = c.look("date", "2026-12-27")
        self.assertEqual(r["found"], 2)
        self.assertIn("Church", " ".join(r["events"]))
        self.assertEqual(c.look("date", "2026-12-27", "church")["found"], 1)
        c.add("Exam", "2026-12-31", "18:00")
        a = FAKE["calls"][-1][1]
        self.assertEqual((a["summary"], a["send_updates"], a["create_meeting_room"]), ("Exam", "none", False))

    def test_files(self):
        f = cl.Files(self.on())
        self.assertEqual([x["name"] for x in f.find("it's notes")["files"]], ["Notes", "b.txt"])
        self.assertNotIn("it's", FAKE["calls"][-1][1]["q"])
        self.assertIn("Mitosis", f.read("f1")["text"])
        self.assertEqual(FAKE["calls"][-1][1]["mime_type"], "text/plain")

    def test_through_the_mcp_server(self):
        self.on()
        ask = lambda n, name, args: json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": name, "arguments": args}}) + "\n"
        out = io.BytesIO()
        personal.serve(self.home, io.BytesIO((ask(1, "search_mail", {"query": "x"}) + ask(2, "read_mail", {"id": "1"}) + ask(3, "see_calendar", {"when": "date", "date": "2026-12-27"})).encode()), out)
        got = [json.loads(json.loads(x)["result"]["content"][0]["text"]) for x in out.getvalue().splitlines()]
        self.assertEqual((got[0]["found"], got[1]["subject"], got[2]["found"]), (2, "Invoice", 2))


class EventTests(unittest.TestCase):
    def go(self, allow):
        said, did = iter([{"action": "new_event", "subject": "Study group", "date": "2026-12-29", "time": "18:00"}]), []

        def tool(name, a):
            did.append(name)
            return {"url": "https://calendar.google.com/calendar/render?x", "title": a["title"], "when": "Tue 29 Dec 2026 at 18:00"} if name in ("event_page", "add_event") else \
                {"range": "a to b", "found": 0, "events": []}
        task = type("T", (), {"stop": threading.Event(), "step": lambda s, t: None})()
        h = personal.Helper(lambda m, s: next(said), tool, allow, ("calendar",), lambda u: did.append("page"), date(2026, 12, 26), can_add=True)
        return str(h.run("Add study group to my calendar on Tuesday at 6pm", task)), did

    def test_added_after_a_yes(self):
        asked = []
        text, did = self.go(lambda *a: asked.append(a[1]))
        self.assertIn("add_event", asked)
        self.assertIn("add_event", did)
        self.assertNotIn("page", did)
        self.assertIn("Added to your Google Calendar", text)

    def test_nothing_is_added_after_a_no(self):
        def allow(app, kind, detail):
            if kind == "add_event":
                raise PermissionError("You didn't allow that, so I stopped.")
        text, did = self.go(allow)
        self.assertNotIn("add_event", did)
        self.assertIn("didn't allow", text)


if __name__ == "__main__":
    unittest.main()
