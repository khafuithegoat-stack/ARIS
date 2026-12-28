"""ARIS and Google through Composio: Gmail, Calendar and Drive with an ordinary Google sign-in, no app passwords.

Composio (composio.dev) holds the Google sign-in and passes the data along, so it goes through their servers. Only the
model on this laptop reads it here, the same as with the private connections in gmail.py, gcal.py and drive.py.

- The project API key is encrypted by Windows, like the Gmail password, and never goes to git, a log or the page.
- ALLOWED is the whole list of actions ARIS asks Composio for. Nothing on it sends, deletes or changes anything:
  it reads, saves drafts, and adds calendar events, and each new event asks the owner first (personal.py).
Stdlib only.
"""
import base64
import json
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from email.utils import parseaddr
from pathlib import Path

API = "https://backend.composio.dev/api/v3.1"
SIGN_UP = "https://platform.composio.dev"
KEYS = "https://dashboard.composio.dev/~/project/settings/api-keys"
TOOLKIT = {"mail": "gmail", "calendar": "googlecalendar", "drive": "googledrive"}
ALLOWED = {
    "gmail": ["GMAIL_GET_PROFILE", "GMAIL_FETCH_EMAILS", "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID", "GMAIL_CREATE_EMAIL_DRAFT"],
    "googlecalendar": ["GOOGLECALENDAR_EVENTS_LIST_ALL_CALENDARS", "GOOGLECALENDAR_CREATE_EVENT"],
    "googledrive": ["GOOGLEDRIVE_FIND_FILE", "GOOGLEDRIVE_DOWNLOAD_FILE"],
}
SESSION = {"user_id": "aris-owner", "toolkits": {"enable": list(ALLOWED)}, "tools": {k: {"enable": v} for k, v in ALLOWED.items()},
           "instant": False,  # never the paid shared accounts
           "workbench": {"enable": False}, "search": {"enable": False}, "execute": {"enable_multi_execute": False}}


class Gone(RuntimeError):
    """Composio no longer knows this session."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # the key must never follow a redirect to another address


def http(method, path, key, body=None, timeout=60):
    req = urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"x-api-key": key, "Content-Type": "application/json", "User-Agent": "ARIS/1"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get("error")
            why = err.get("message") if isinstance(err, dict) else err
        except (ValueError, AttributeError):
            why = ""
        why = str(why or "").replace(key, "[key]")[:200]
        if e.code == 401:
            raise ValueError("Composio says this key isn't valid. It may be incomplete, deleted, or limited to some permissions. "
                             "Make a new project API key with full access and copy it straight away, because it's shown only once.")
        if e.code in (404, 410) and "/session/" in path:
            raise Gone(why or "the Composio session ended")
        if e.code == 429:
            raise RuntimeError("Composio's limit was reached. Wait a little and try again.")
        raise RuntimeError(f"Composio answered with error {e.code}" + (f": {why}" if why else ""))
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"couldn't reach Composio ({getattr(e, 'reason', e)})")


# --------------------------------------------------------------- the connection
class Link:
    """key + session, saved in a Vault. The vault's readable part only says which apps are connected."""

    def __init__(self, vault):
        self.vault = vault

    def saved(self):
        """{"mail": "me@gmail.com", "calendar": "connected"}, or None when there is no key."""
        try:
            return json.loads(self.vault.address()) if self.vault.address() else None
        except ValueError:
            return None

    def _save(self, apps, key, session):
        self.vault.save(json.dumps(apps), json.dumps([key, session]))

    def _secret(self):
        return json.loads(self.vault.load()[1])

    def connect(self, key):
        key = re.sub(r"\s", "", str(key)).split("=")[-1].strip("\"'`,;")  # also COMPOSIO_API_KEY="ak_..."
        other = {"ck_": "the key from Composio's For You side", "uak_": "a user key", "oak_": "an organization key"}
        kind = next((v for k, v in other.items() if key.startswith(k)), "")
        if kind:
            raise ValueError(f"That's {kind}. ARIS needs a project API key, which starts with ak_. Open the API keys page in step 2 to get one.")
        if re.search(r"[*\u2022\u2026.]", key):
            raise ValueError("That's the hidden version of the key. Composio shows the full key only once, so make a new one and copy it then.")
        if not re.fullmatch(r"[\w-]{12,200}", key):
            raise ValueError("That isn't a full key. A project API key starts with ak_ and is one long word.")
        session = http("POST", "/tool_router/session", key, SESSION)["session_id"]
        self._save({}, key, session)
        self.refresh()

    def api(self, method, path, body=None):
        key, session = self._secret()
        try:
            return http(method, f"/tool_router/session/{session}{path}", key, body)
        except Gone:
            session = http("POST", "/tool_router/session", key, SESSION)["session_id"]
            self._save(self.saved() or {}, key, session)
            return http(method, f"/tool_router/session/{session}{path}", key, body)

    def accounts(self):
        r = self.api("GET", "/toolkits?" + urllib.parse.urlencode({"toolkits": ",".join(ALLOWED), "is_connected": "true", "limit": 50}))
        return {i.get("slug"): i["connected_account"] for i in r.get("items", [])
                if i.get("slug") in ALLOWED and (i.get("connected_account") or {}).get("status", "").upper() == "ACTIVE"}

    def sign_in(self, source):
        """The page where the owner signs in to Google for this app."""
        url = str(self.api("POST", "/link", {"toolkit": TOOLKIT[source]}).get("redirect_url", ""))
        u = urllib.parse.urlsplit(url)
        if u.scheme != "https" or not (u.hostname or "").endswith((".composio.dev", ".google.com")):
            raise RuntimeError("Composio gave an unexpected sign-in page, so I didn't open it")
        return url

    def refresh(self):
        """Asks Composio which apps are connected now, and remembers it."""
        have, was = self.accounts(), self.saved() or {}
        apps = {}
        for s, kit in TOOLKIT.items():
            if kit in have:
                apps[s] = was.get(s) or "connected"
                if s == "mail" and "@" not in apps[s]:
                    try:
                        apps[s] = str(self.run("GMAIL_GET_PROFILE", {"user_id": "me"}).get("emailAddress") or "connected")
                    except RuntimeError:
                        pass
        key, session = self._secret()
        self._save(apps, key, session)
        return apps

    def forget(self):
        """Signs ARIS out of Google at Composio, then deletes the key here. False if signing out didn't work for all."""
        ok = True
        try:
            key = self._secret()[0]
            for a in self.accounts().values():
                try:
                    http("POST", f"/connected_accounts/{urllib.parse.quote(str(a['id']), safe='')}/revoke", key, {})
                except (RuntimeError, ValueError):
                    ok = False
        except (RuntimeError, ValueError):
            ok = False
        self.vault.forget()
        return ok

    def run(self, tool, args):
        if tool not in {t for v in ALLOWED.values() for t in v}:
            raise RuntimeError(f"{tool} isn't one of the things ARIS may do")
        r = self.api("POST", "/execute", {"tool_slug": tool, "arguments": args})
        data = r.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {"text": data}
        data = data if isinstance(data, dict) else {"items": data or []}
        if r.get("error") or data.get("successful") is False:
            raise RuntimeError(f"Google didn't do that: {str(r.get('error') or data.get('error'))[:250]}")
        while len(data) <= 4 and isinstance(data.get("data") or data.get("response_data"), dict):  # some answers are wrapped once more
            data = data.get("data") or data.get("response_data")
        return data


def first(d, *names):
    return next((d[n] for n in names if d.get(n) not in (None, "")), "")


# --------------------------------------------------------------- Gmail, with the same answers as gmail.Mailbox
class Mail:
    def __init__(self, link):
        self.link, self.ids = link, {}

    def _id(self, real):
        """Short numbers for the small model, which mangles Gmail's long ids."""
        for n, r in self.ids.items():
            if r == real:
                return n
        self.ids[str(len(self.ids) + 1)] = real
        return str(len(self.ids))

    @staticmethod
    def _header(m, name):
        heads = (m.get("payload") or {}).get("headers") or []
        return next((str(h.get("value", "")) for h in heads if str(h.get("name", "")).lower() == name), "")

    def _head(self, m):
        when = first(m, "messageTimestamp", "internalDate") or self._header(m, "date")
        try:
            t = datetime.fromtimestamp(int(when) / 1000, timezone.utc) if str(when).isdigit() else datetime.fromisoformat(str(when).replace("Z", "+00:00"))
            when = f"{t.astimezone():%a %d %b %Y %H:%M}"
        except (ValueError, OverflowError, OSError):
            pass
        return {"id": self._id(str(first(m, "messageId", "id"))), "from": str(first(m, "sender", "from") or self._header(m, "from"))[:120],
                "subject": str(m.get("subject") or self._header(m, "subject") or "(no subject)")[:160], "date": str(when),
                "unread": "UNREAD" in (m.get("labelIds") or [])}

    def search(self, query="", limit=10):
        r = self.link.run("GMAIL_FETCH_EMAILS", {"query": str(query).strip() or "in:inbox", "max_results": limit, "user_id": "me"})
        got = [m for m in r.get("messages") or [] if isinstance(m, dict) and first(m, "messageId", "id")]
        return {"found": max(len(got), int(r.get("resultSizeEstimate") or 0) if r.get("nextPageToken") else 0), "emails": [self._head(m) for m in got]}

    def _words(self, m):
        text = str(m.get("messageText") or "")
        if not text:  # look for the plain part, else the HTML one
            found, todo = {}, [m.get("payload") or {}]
            while todo:
                p = todo.pop(0)
                todo += p.get("parts") or []
                raw = (p.get("body") or {}).get("data")
                if raw and p.get("mimeType") in ("text/plain", "text/html"):
                    found.setdefault(p["mimeType"], base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace"))
            text = found.get("text/plain") or found.get("text/html", "")
        if re.search(r"<(html|body|div|table|p|br)\b", text[:3000], re.I):
            import webpage
            text = "\n".join(webpage.parse(text, "https://mail.invalid/")["lines"])
        keep = [x.rstrip() for x in text.splitlines() if not x.startswith(">")]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()

    def _get(self, uid):
        if str(uid) not in self.ids:
            raise ValueError("give the id from a search")
        r = self.link.run("GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID", {"message_id": self.ids[str(uid)], "format": "full", "user_id": "me"})
        return r if first(r, "messageId", "id") else dict(r, id=self.ids[str(uid)])

    def read(self, uid, limit=6000):
        m = self._get(uid)
        text = self._words(m)
        files = [str(a.get("filename") or "file") for a in m.get("attachmentList") or [] if isinstance(a, dict)]
        return dict(self._head(m), to=str(first(m, "to") or self._header(m, "to"))[:200], text=text[:limit], cut=len(text) > limit, attachments=files[:10])

    def draft(self, body, to="", subject="", reply_to_id=""):
        """A draft in Gmail. The owner presses Send there."""
        if not str(body).strip():
            raise ValueError("the draft is empty")
        one = lambda s: re.sub(r"\s+", " ", str(s)).strip()
        args = {"body": str(body), "is_html": False, "user_id": "me"}
        to, subject = one(to), one(subject)
        if reply_to_id:
            m = self._get(reply_to_id)
            to = parseaddr(self._header(m, "reply-to") or str(first(m, "sender", "from")) or self._header(m, "from"))[1]
            subject = one(m.get("subject") or self._header(m, "subject"))
            subject = subject if subject.lower().startswith("re:") else "Re: " + subject
            if m.get("threadId"):
                args["thread_id"] = m["threadId"]  # and no subject: that would start a new conversation
        if "thread_id" not in args:
            args["subject"] = subject
        if to:
            args["recipient_email"] = to
        self.link.run("GMAIL_CREATE_EMAIL_DRAFT", args)
        return {"saved": True, "to": to, "subject": subject}


# --------------------------------------------------------------- Calendar, with the same answers as gcal.look
class Calendar:
    def __init__(self, link):
        self.link = link

    @staticmethod
    def _found(data):
        """Every event in the answer, wherever it sits (there is one list per calendar)."""
        todo = [data]
        while todo:
            x = todo.pop(0)
            if isinstance(x, list):
                todo += x
            elif isinstance(x, dict):
                if x.get("start") and x.get("end"):
                    yield x
                else:
                    todo += [v for v in x.values() if isinstance(v, (dict, list))]

    @staticmethod
    def _time(v):
        """(aware datetime, all day?) from {"dateTime"}, {"date"} or plain text."""
        import gcal
        v = (v.get("dateTime") or v.get("date") or "") if isinstance(v, dict) else v
        if re.fullmatch(r"\d{4}-\d\d-\d\d", str(v)):
            return gcal.midnight(date.fromisoformat(v)), True
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.astimezone()), False

    def look(self, when="", day="", find="", today=None):
        import gcal
        a, b = gcal.window(when, day, today)
        r = self.link.run("GOOGLECALENDAR_EVENTS_LIST_ALL_CALENDARS", {"time_min": a.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "time_max": b.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "single_events": True, "response_detail": "full"})
        got, seen = [], set()
        for e in self._found(r):
            try:
                (s, whole), (f, _) = self._time(e["start"]), self._time(e["end"])
            except (ValueError, TypeError):
                continue
            title = str(first(e, "summary", "title") or "(no title)")
            if e.get("status") == "cancelled" or (title, s) in seen or not (s < b and (f > a or s >= a)):
                continue
            seen.add((title, s))
            got.append({"start": s, "end": f, "all_day": whole, "title": title, "place": str(e.get("location") or ""), "notes": str(e.get("description") or "")})
        got.sort(key=lambda e: e["start"])
        words = re.findall(r"\w{3,}", str(find).lower())
        if words:
            got = [e for e in got if any(w in f"{e['title']} {e['place']} {e['notes']}".lower() for w in words)]
        return {"range": f"{a:%a %d %b %Y} to {b - timedelta(days=1):%a %d %b %Y}", "found": len(got), "events": [gcal.line(e) for e in got[:40]]}

    def add(self, title, day, at="", minutes=60, place=""):
        """Adds an event to the main calendar. personal.py asks the owner before this is called."""
        title = re.sub(r"\s+", " ", str(title)).strip()
        if not title:
            raise ValueError("give the event a title")
        try:
            d, t = date.fromisoformat(str(day)), time.fromisoformat(str(at)) if str(at).strip() else None
        except ValueError:
            raise ValueError("give the date like 2026-12-31 and the time like 18:00")
        args = {"calendar_id": "primary", "summary": title[:200], "create_meeting_room": False, "send_updates": "none"}
        if place:
            args["location"] = str(place)[:200]
        if t:
            s = datetime.combine(d, t).astimezone().astimezone(timezone.utc)
            f = s + timedelta(minutes=max(5, min(int(minutes or 60), 1440)))
            args.update(start_datetime=f"{s:%Y-%m-%dT%H:%M:%S}", end_datetime=f"{f:%Y-%m-%dT%H:%M:%S}", timezone="UTC")
        else:
            args.update(start_date=str(d), end_date=str(d + timedelta(days=1)))
        self.link.run("GOOGLECALENDAR_CREATE_EVENT", args)
        return {"title": title, "when": f"{d:%a %d %b %Y}" + (f" at {t:%H:%M}" if t else ", all day")}


# --------------------------------------------------------------- Drive, with the same answers as drive.Folder
GOOGLE = {"application/vnd.google-apps.document": ("text/plain", ".txt"), "application/vnd.google-apps.spreadsheet": ("text/csv", ".csv"),
          "application/vnd.google-apps.presentation": ("text/plain", ".txt")}


class Files:
    def __init__(self, link):
        self.link, self.ids = link, {}

    def find(self, query="", limit=12):
        words = re.findall(r"\w+", str(query))[:6]
        base = "trashed = false and mimeType != 'application/vnd.google-apps.folder'"
        ask = lambda how: self.link.run("GOOGLEDRIVE_FIND_FILE", {"q": base + (" and (" + how.join(f"name contains '{w}'" for w in words) + ")" if words else ""),
                                        "pageSize": limit, "orderBy": "modifiedTime desc"}).get("files") or []
        got = ask(" and ") or (ask(" or ") if len(words) > 1 else [])
        out = []
        for f in got[:limit]:
            i = f"f{len(self.ids) + 1}"
            self.ids[i] = f
            kind = str(f.get("mimeType", ""))
            out.append({"id": i, "name": str(f.get("name", "")), "folder": "Google Drive", "changed": str(f.get("modifiedTime", ""))[:10],
                        "note": "can't be read here" if kind.startswith("application/vnd.google-apps") and kind not in GOOGLE else ""})
        return {"found": len(got), "files": out, "cut": False}

    @staticmethod
    def _bytes(data, limit=60_000_000):
        """The file itself: a link to fetch it from, or its text."""
        c = data.get("downloaded_file_content") or data.get("file") or data
        if isinstance(c, dict):
            c = first(c, "s3url", "s3_url", "url", "content")
        if re.match(r"https://", str(c)):
            with urllib.request.urlopen(urllib.request.Request(str(c), headers={"User-Agent": "ARIS/1"}), timeout=90) as r:
                raw = r.read(limit + 1)
            if len(raw) > limit:
                raise ValueError("that file is too big to read")
            return raw
        if not c or not isinstance(c, str):
            raise ValueError("Composio didn't return that file's content")
        return c.encode()

    def read(self, i, find=""):
        import drive
        f = self.ids.get(str(i))
        if not f:
            raise ValueError("give an id from find_files")
        if str(f.get("size") or 0).isdigit() and int(f.get("size") or 0) > 60_000_000:
            raise ValueError("that file is too big to read")
        kind, args = GOOGLE.get(f.get("mimeType")), {"fileId": f["id"]}
        if kind:
            args["mime_type"] = kind[0]
        ext = kind[1] if kind else Path(str(f.get("name", ""))).suffix.lower()
        raw = self._bytes(self.link.run("GOOGLEDRIVE_DOWNLOAD_FILE", args))
        with tempfile.TemporaryDirectory(prefix="aris-") as tmp:  # read like any local file, then gone
            box, p = drive.Folder(tmp), Path(tmp, "file" + (ext if re.fullmatch(r"\.\w{1,8}", ext) else ".bin"))
            p.write_bytes(raw)
            box.ids["f1"] = p
            got = box.read("f1", find)
        return dict(got, id=str(i), name=str(f.get("name", "")))


OPEN = {"mail": Mail, "calendar": Calendar, "drive": Files}
