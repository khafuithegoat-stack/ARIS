"""ARIS Gmail: the owner's mailbox, read straight from Google's own mail port with an app password.

No Google Cloud project and no company in between. The app password is stored encrypted by Windows for this Windows
user only, and can be cancelled at Google. The MCP server and the private helper that use this are in personal.py.

What it can do: search, read, save a draft. There is no code here to send, delete, move or mark mail. Stdlib only.
"""
import base64
import ctypes
import email
import email.policy
import email.utils
import imaplib
import json
import os
import re
import ssl
import sys
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlsplit

HOST = "imap.gmail.com"
VAULT = Path(__file__).resolve().parent / "gmail.key"
APP_PASSWORDS = "https://myaccount.google.com/apppasswords"


# --------------------------------------------------------------- the password, encrypted by Windows (DPAPI)
class _Blob(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data, lock):
    if sys.platform != "win32":
        raise RuntimeError("storing the Gmail password needs Windows")
    blob = lambda b: _Blob(len(b), ctypes.cast(ctypes.create_string_buffer(b, len(b)), ctypes.POINTER(ctypes.c_char)))
    src, salt, out = blob(data), blob(b"ARIS gmail"), _Blob()
    f = ctypes.windll.crypt32.CryptProtectData if lock else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(src), None, ctypes.byref(salt), None, None, 1, ctypes.byref(out)):
        raise RuntimeError("Windows couldn't unlock the saved Gmail password. Connect Gmail again.")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(out.p, ctypes.c_void_p))


class Vault:
    def __init__(self, path=VAULT):
        self.path = Path(path)

    def save(self, address, password):
        locked = _dpapi(json.dumps([address, password]).encode(), True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"address": address, "locked": base64.b64encode(locked).decode()}), encoding="utf-8")
        tmp.replace(self.path)

    def address(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))["address"]
        except (OSError, ValueError, KeyError):
            return ""

    def load(self):
        if not self.address():
            raise RuntimeError("Gmail isn't connected")
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        return json.loads(_dpapi(base64.b64decode(saved["locked"]), False))

    def forget(self):
        self.path.unlink(missing_ok=True)


# --------------------------------------------------------------- the mailbox (IMAP)
def login(address, password):
    try:
        conn = imaplib.IMAP4_SSL(HOST, ssl_context=ssl.create_default_context(), timeout=30)
    except OSError as e:
        raise RuntimeError(f"couldn't reach Gmail ({e})")
    try:
        conn.login(address, password)
    except imaplib.IMAP4.error:
        raise RuntimeError("Google didn't accept that address and app password. Check both, and that it's the 16-letter app "
                           "password, not your normal one. School and work accounts often block this.")
    return conn


def connect(address, password, vault=None):
    """Checks the login with Google first, then saves it."""
    address, password = str(address).strip(), re.sub(r"\s", "", str(password))
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        raise ValueError("type your full Gmail address")
    if not re.fullmatch(r"[A-Za-z]{16}", password):
        raise ValueError("that isn't an app password: it should be 16 letters from Google's app passwords page. "
                         "Don't use your normal Google password here.")
    login(address, password).logout()
    (vault or Vault()).save(address, password)
    return address


def body_text(msg):
    """The words of an email. Plain text if there is any, else the HTML without its code."""
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        import webpage
        text = "\n".join(webpage.parse(text, "https://mail.invalid/")["lines"])
    keep = [x.rstrip() for x in str(text).splitlines() if not x.startswith(">")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()


class Mailbox:
    def __init__(self, conn, address=""):
        self.conn, self.address = conn, address
        ok, rows = conn.list()
        self.folders = {}
        for r in rows or []:
            m = re.match(rb'\((.*?)\) (?:"[^"]*"|NIL) (.+)$', r or b"")
            for flag in (b"\\All", b"\\Drafts"):
                if m and flag in m[1].split():
                    self.folders[flag] = m[2].decode()

    def open(self):
        """Read-only, so reading never marks anything as read."""
        ok, _ = self.conn.select(self.folders.get(b"\\All", "INBOX"), readonly=True)
        if ok != "OK":
            raise RuntimeError("couldn't open the mailbox")

    def _fetch(self, ids, what):
        ok, rows = self.conn.uid("FETCH", ",".join(ids), what)
        if ok != "OK":
            raise RuntimeError("Gmail didn't return those emails")
        got = {}
        for n, r in enumerate(rows):
            if isinstance(r, tuple):
                tail = rows[n + 1] if n + 1 < len(rows) and isinstance(rows[n + 1], bytes) else b""
                m = re.search(rb"UID (\d+)", r[0] + b" " + tail)
                if m:
                    got[m[1].decode()] = (r[0] + tail, email.message_from_bytes(r[1], policy=email.policy.default))
        return got

    @staticmethod
    def _head(uid, meta, msg):
        date = str(msg["date"] or "")
        try:
            date = email.utils.parsedate_to_datetime(date).astimezone().strftime("%a %d %b %Y %H:%M")
        except (ValueError, TypeError):
            pass
        return {"id": uid, "from": str(msg["from"] or "")[:120], "subject": str(msg["subject"] or "(no subject)")[:160], "date": date,
                "unread": b"\\Seen" not in meta}

    def search(self, query="", limit=10):
        """Gmail's own search words: from:ama, is:unread, newer_than:7d, subject:invoice. Newest first."""
        self.open()
        self.conn.literal = (str(query).strip() or "in:inbox").encode("utf-8")
        ok, data = self.conn.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW")
        if ok != "OK":
            raise RuntimeError("Gmail didn't understand that search")
        ids = [x.decode() for x in (data[0] or b"").split()]
        pick = ids[-max(1, min(int(limit), 20)):][::-1]
        got = self._fetch(pick, "(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])") if pick else {}
        return {"found": len(ids), "emails": [self._head(i, *got[i]) for i in pick if i in got]}

    def message(self, uid):
        uid = str(uid)
        if not uid.isdigit():
            raise ValueError("give the id from a search")
        self.open()
        got = self._fetch([uid], "(UID FLAGS BODY.PEEK[]<0.2000000>)").get(uid)
        if not got:
            raise ValueError("there is no email with that id")
        return got

    def read(self, uid, limit=6000):
        meta, msg = self.message(uid)
        text = body_text(msg)
        files = [a.get_filename() or "file" for a in msg.iter_attachments()]
        return dict(self._head(str(uid), meta, msg), to=str(msg["to"] or "")[:200], text=text[:limit], cut=len(text) > limit, attachments=files[:10])

    def draft(self, body, to="", subject="", reply_to_id=""):
        """Saves a draft in Gmail. The owner opens it there and presses Send themselves."""
        if not str(body).strip():
            raise ValueError("the draft is empty")
        m = EmailMessage()
        if reply_to_id:
            _, old = self.message(reply_to_id)
            to = email.utils.parseaddr(str(old["reply-to"] or old["from"] or ""))[1]
            old_subject = str(old["subject"] or "")
            subject = old_subject if old_subject.lower().startswith("re:") else "Re: " + old_subject
            if old["message-id"]:
                m["In-Reply-To"] = str(old["message-id"])
                m["References"] = " ".join(x for x in (str(old["references"] or ""), str(old["message-id"])) if x)
        one_line = lambda s: re.sub(r"\s+", " ", str(s)).strip()
        if self.address:
            m["From"] = self.address
        if one_line(to):
            m["To"] = one_line(to)
        m["Subject"] = one_line(subject)
        m.set_content(str(body))
        folder = self.folders.get(b"\\Drafts")
        if not folder:
            raise RuntimeError("couldn't find the Drafts folder")
        ok, _ = self.conn.append(folder, "(\\Draft)", None, m.as_bytes(policy=email.policy.SMTP))
        if ok != "OK":
            raise RuntimeError("Gmail didn't save the draft")
        return {"saved": True, "to": one_line(to), "subject": one_line(subject)}


def is_local(url):
    return urlsplit(url).hostname in ("localhost", "127.0.0.1", "::1")
