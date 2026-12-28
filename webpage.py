"""ARIS webpage: reads a public web page straight from its code, without opening a browser.

Download the HTML, keep the title, the words and the links, drop the styling and scripts. Fast and quiet, but
only for public pages: it has none of the owner's logins, and pages that build themselves with scripts come
back nearly empty (it says so, and the browser way in hands.py takes over).

Two limits, because the address may come from a model that has just read something untrusted:
- only public internet addresses: never this PC, the router or anything else on the home network
- Reader: after one page was read, an address the owner didn't name and no page linked to needs the owner's OK
"""
import http.client
import ipaddress
import re
import socket
import ssl
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import quote, urldefrag, urljoin, urlsplit

MAX_BYTES = 3_000_000
SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "select", "button", "head"}
SIDE = {"nav", "footer", "aside", "form"}
BLOCK = {"p", "div", "li", "ul", "ol", "tr", "table", "section", "article", "main", "header", "blockquote", "pre", "br", "hr",
         "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "figcaption", "td", "th"}


def public_connect(address, timeout=None, source_address=None, **_):
    """Connects only to public addresses. Checking the address actually dialled also covers redirects and DNS tricks."""
    host, port = address
    last = None
    for *_x, sockaddr in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(sockaddr[0].split("%")[0]).is_global:
            raise ValueError("that address is on this PC or the home network, not the public web")
        try:
            return socket.create_connection(sockaddr[:2], timeout, source_address)
        except OSError as e:
            last = e
    raise last or OSError("no address found")


class _Http(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = public_connect


class _Https(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = public_connect


class _HttpHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_Http, req)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Https, req)


def opener():
    o = urllib.request.OpenerDirector()  # built by hand: no file:, ftp: or proxy handlers
    for h in (_HttpHandler, _HttpsHandler, urllib.request.HTTPRedirectHandler, urllib.request.HTTPErrorProcessor,
              urllib.request.HTTPDefaultErrorHandler, urllib.request.UnknownHandler):
        o.add_handler(h())
    return o


def tidy(url):
    """A full, safe address, or ValueError."""
    url = str(url or "").strip()
    if url and "://" not in url and re.match(r"^[\w-]+(\.[\w-]+)+(/|$|\?)", url):
        url = "https://" + url
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("give a full web address starting with https://")
    if u.username or u.password:
        raise ValueError("addresses with a name or password in them aren't opened")
    return quote(urldefrag(url)[0], safe="%/:=&?~#+!$,;'@()*[]")


def named(url, text):
    """Did the owner write this site (or the site it belongs to) in their own words?"""
    labels = (urlsplit(url).hostname or "").lower().split(".")
    return any(re.search(rf"(?<![\w.-])(www\.)?{re.escape('.'.join(labels[i:]))}(?![\w-]|\.\w)", text, re.I)
               for i in range(len(labels) - 1))


class _Page(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.title, self.about = base, "", ""
        self.skip, self.side, self.main, self.in_title = [], [], [], False
        self.lines, self.now, self.links, self.link = [], "", [], None  # lines: (text, in main part, in a menu)

    def flush(self):
        text = re.sub(r"\s+", " ", self.now).strip()
        if text:
            self.lines.append((text, bool(self.main), bool(self.side)))
        self.now = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title" and not self.title:
            self.in_title = True
        elif tag == "meta" and (a.get("name") or a.get("property") or "").lower() in ("description", "og:description"):
            self.about = self.about or (a.get("content") or "").strip()
        elif tag == "body":
            self.skip = []  # a page that never closed its <head>
        if tag in SKIP:
            self.skip.append(tag)
        if self.skip:
            return
        if tag in BLOCK:
            self.flush()
            if tag[0] == "h" and tag[1:].isdigit():
                self.now = "#" * int(tag[1]) + " "
            elif tag == "li":
                self.now = "- "
        if tag in SIDE:
            self.side.append(tag)
        elif tag in ("main", "article"):
            self.main.append(tag)
        elif tag == "a" and a.get("href"):
            self.link = [a["href"], len(self.now)]

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in self.skip:
            while self.skip.pop() != tag:
                pass
            return
        if self.skip:
            return
        if tag == "a" and self.link:
            href, at = self.link
            text = re.sub(r"\s+", " ", self.now[at:]).strip()
            self.link = None
            try:
                url = tidy(urljoin(self.base, href))
            except ValueError:
                url = ""
            if url and len(text) > 2:
                self.links.append((text[:90], url, bool(self.main), bool(self.side)))
        if tag in BLOCK:
            self.flush()
        for stack in (self.side, self.main):
            if tag in stack:
                self.flush()
                while stack.pop() != tag:
                    pass

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.now += data


def parse(html, base):
    """{"title", "about", "lines", "links"}: the main part of the page if it has one, menus and footers left out."""
    p = _Page(base)
    p.feed(html)
    p.close()
    p.flush()
    main = [t for t, m, s in p.lines if m and not s]
    body = [t for t, m, s in p.lines if not s] or [t for t, m, s in p.lines]
    use_main = sum(map(len, main)) > 400
    lines, seen = [], set()
    for t in main if use_main else body:
        if t.strip("#- ") and (len(t) < 25 or t not in seen):
            lines.append(t)
            seen.add(t)
    links, had = [], {base}
    for text, url, m, s in p.links:
        if url not in had and not s and (m or not use_main):
            had.add(url)
            links.append((text, url))
    return {"title": re.sub(r"\s+", " ", p.title).strip(), "about": p.about, "lines": lines, "links": links}


def fetch(url, timeout=20):
    """Downloads one page: (final address, kind, text)."""
    req = urllib.request.Request(tidy(url), headers={"User-Agent": "Mozilla/5.0 (compatible; ARIS/1.0)", "Accept": "text/html,text/plain,application/json;q=0.8",
                                                     "Accept-Language": "en;q=0.9,*;q=0.5"})
    try:
        with opener().open(req, timeout=timeout) as r:
            kind = r.headers.get_content_type()
            if not (kind.startswith("text/") or kind.endswith(("json", "xml"))):
                raise ValueError(f"that address is a file ({kind}), not a page that can be read")
            raw = r.read(MAX_BYTES)
            m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:3000], re.I)
            charset = r.headers.get_content_charset() or (m[1].decode() if m else "utf-8")
            final = r.geturl()
    except urllib.error.HTTPError as e:
        why = {401: "it needs a login", 403: "the site blocks automatic reading", 404: "that page doesn't exist", 410: "that page is gone",
               429: "the site says too many requests"}.get(e.code, f"the site answered with error {e.code}")
        raise ValueError(f"couldn't read it: {why}")
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError):  # never read past this: someone could be in between
            raise ValueError("couldn't confirm the site is who it says it is (its security certificate), so it wasn't read")
        if isinstance(e.reason, ValueError):
            raise e.reason
        raise ValueError(f"couldn't reach the site ({e.reason})")
    except (OSError, http.client.HTTPException) as e:
        raise ValueError(f"couldn't reach the site ({e})")
    try:
        return final, kind, raw.decode(charset, "replace")
    except LookupError:
        return final, kind, raw.decode("utf-8", "replace")


def read(url, find="", limit=9000):
    """(text for the model, links on the page). `find` keeps only the parts with those words."""
    final, kind, body = fetch(url)
    if "html" not in kind:
        text = body.strip()
        return f"{final}\n\n{text[:limit]}" + ("\n(cut short)" if len(text) > limit else ""), []
    page = parse(body, final)
    lines, want = page["lines"], re.findall(r"\w+", str(find or "").lower())
    empty = sum(map(len, lines)) < 200
    if want:
        hits = [i for i, t in enumerate(lines) if any(w in t.lower() for w in want)]
        keep = sorted({j for i in hits for j in (i - 1, i, i + 1) if 0 <= j < len(lines)})
        lines = [lines[i] for i in keep] or [f"(nothing on the page mentions: {find})"]
    text = "\n".join(lines)
    out = [page["title"] or "(no title)", final]
    if empty:
        out.append("(Almost no text in this page's code: it probably builds itself with scripts or needs a login. Open it in the browser instead.)")
        if page["about"]:
            out.append("The page describes itself as: " + page["about"][:400])
    out += ["", text[:limit]]
    if len(text) > limit:
        out.append(f"(cut short: {len(text) - limit} more characters. Use \"find\" to look for something further down)")
    links = page["links"]
    if want:
        links = [x for x in links if any(w in x[0].lower() for w in want)] or links
    if links:
        out += ["", "Links:"] + [f"- {t}: {u}" for t, u in links[:25] if len(u) < 300]
    return "\n".join(out), [u for _, u in page["links"]]


class Reader:
    """One job's reading. allow(url, known) -> bool asks permissions; known is False when the address could have
    been made up by something the model read (so what it knows can't be carried off in an address)."""

    def __init__(self, goal, allow):
        self.goal, self.allow, self.tainted, self.links = goal, allow, False, set()

    def known(self, url):
        return not self.tainted or url in self.links or named(url, self.goal)

    def read(self, url, find=""):
        url = tidy(url)
        if not self.allow(url, self.known(url)):
            raise PermissionError(f"the owner didn't allow reading {url[:120]}")
        text, links = read(url, find)
        self.tainted = True
        self.links.update(links)
        return text
