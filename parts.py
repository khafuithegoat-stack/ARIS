"""Change one part of a page ARIS built, and nothing else.

The browser shows the page with every element numbered (data-aris). The owner picks one and types a
request. The model is given only that element's HTML. Its reply replaces exactly those characters in
the file, so nothing outside the pick can change. Stdlib only.
"""
import hashlib
import securefile
import json
import os
import re
import threading
from html.parser import HTMLParser
from pathlib import Path

VOID = set("area base br col embed hr img input link meta source track wbr".split())
SKIP = set("html head meta title script style link base template noscript".split())
TYPES = {".html": "text/html", ".htm": "text/html", ".css": "text/css", ".js": "text/javascript", ".png": "image/png",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".woff": "font/woff", ".ico": "image/x-icon", ".json": "application/json"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", "shots", ".undo", "venv", ".venv", "dist-info"}
MAX_PART = 8000
SCHEMA = {"type": "object", "required": ["html"], "properties": {"html": {"type": "string"}, "note": {"type": "string"}}}
CSP = ("sandbox allow-scripts; default-src 'self' 'unsafe-inline' data: blob:; img-src * data: blob:; "
       "style-src * 'unsafe-inline'; font-src * data:; connect-src 'none'; form-action 'none'; frame-src 'none'")

PICKER = """<script data-aris-picker>(()=>{
const S=document.createElement('style');S.textContent='[data-aris-hov]{outline:2px dashed #7fd0ff!important;outline-offset:2px;cursor:crosshair!important}[data-aris-sel]{outline:3px solid #ffc277!important;outline-offset:2px}html.aris-x{perspective:1600px;background:#0b1020}html.aris-x body{transform:rotateX(18deg) rotateY(-24deg) scale(.82);transform-style:preserve-3d;transition:transform .6s}html.aris-x body *{transform-style:preserve-3d}html.aris-x body [data-aris]{translate:0 0 22px;box-shadow:0 0 0 1px rgba(127,208,255,.35)}';document.head.append(S);
let hov=null,sel=null,on=true;
const pick=e=>e.target.closest&&e.target.closest('[data-aris]');
const say=m=>parent.postMessage(Object.assign({aris:1},m),'*');
const info=el=>{const c=getComputedStyle(el),r=el.getBoundingClientRect();return{n:+el.dataset.aris,tag:el.tagName.toLowerCase(),text:(el.innerText||el.alt||'').trim().replace(/\\s+/g,' ').slice(0,40),css:{color:c.color,background:c.backgroundColor,'font-size':c.fontSize,'font-weight':c.fontWeight,'border-radius':c.borderRadius,padding:c.padding,width:Math.round(r.width)+'px',height:Math.round(r.height)+'px'}}};
const choose=el=>{if(sel)sel.removeAttribute('data-aris-sel');sel=el;if(el){el.setAttribute('data-aris-sel','');say({type:'pick',part:info(el)})}else say({type:'pick',part:null})};
addEventListener('mouseover',e=>{if(!on)return;const el=pick(e);if(hov)hov.removeAttribute('data-aris-hov');hov=el;if(el)el.setAttribute('data-aris-hov','')},true);
addEventListener('click',e=>{if(!on)return;e.preventDefault();e.stopPropagation();const el=pick(e);if(el)choose(el)},true);
addEventListener('submit',e=>{if(on)e.preventDefault()},true);
addEventListener('keydown',e=>{if(e.key==='Escape')choose(null)});
addEventListener('message',e=>{const m=e.data||{};if(e.source!==parent||!m.aris)return;
 if(m.type==='wider'&&sel){const up=sel.parentElement&&sel.parentElement.closest('[data-aris]');if(up)choose(up)}
 else if(m.type==='clear')choose(null);
 else if(m.type==='pick'){const el=document.querySelector('[data-aris="'+(+m.n)+'"]');choose(el);if(el&&el!==document.body)el.scrollIntoView({block:'nearest'})}
 else if(m.type==='explode')document.documentElement.classList.toggle('aris-x',!!m.on);
 else if(m.type==='use'){on=!on;document.documentElement.toggleAttribute('data-aris-use',!on);choose(null);if(hov)hov.removeAttribute('data-aris-hov')}});
say({type:'ready'});
})();</script>"""


class Scan(HTMLParser):
    """Where every element starts and ends in the source text."""

    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.lines = [0]
        for i, ch in enumerate(text):
            if ch == "\n":
                self.lines.append(i + 1)
        self.parts, self.stack, self.stray = [], [], 0
        self.feed(text)
        self.close()

    def _pos(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def _add(self, tag, attrs, closed):
        s = self._pos()
        e = s + len(self.get_starttag_text())
        part = {"tag": tag, "start": s, "open_end": e, "end": e if closed else None, "attrs": attrs}
        self.parts.append(part)
        return part

    def handle_starttag(self, tag, attrs):
        part = self._add(tag, attrs, tag in VOID)
        if tag not in VOID:
            self.stack.append(part)

    def handle_startendtag(self, tag, attrs):
        self._add(tag, attrs, True)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                close = self.text.find(">", self._pos())
                self.stack[i]["end"] = close + 1
                del self.stack[i:]  # anything left open inside has no end tag of its own
                return
        self.stray += 1

    def pickable(self):
        """The elements the owner can pick, in the order they are numbered."""
        return [p for p in self.parts if p["tag"] not in SKIP and (p["end"] is not None or p["tag"] == "body")]


def number(text):
    """The page as shown to the owner: each pickable element gets data-aris, and the picker is added."""
    out, last = [], 0
    for n, p in enumerate(Scan(text).pickable()):
        at = p["start"] + 1 + len(p["tag"])
        out += [text[last:at], f' data-aris="{n}"']
        last = at
    out.append(text[last:])
    page = "".join(out)
    i = page.lower().rfind("</body>")
    return page[:i] + PICKER + page[i:] if i >= 0 else page + PICKER


def _handlers(parts):
    return {(k, v) for p in parts for k, v in p["attrs"] if k.startswith("on") or str(v or "").strip().lower().startswith("javascript:")}


def check(old, new, tag):
    """Why the model's replacement can't be used, or None."""
    if tag == "body":
        scan = Scan(new)
        if len(scan.parts) != 1 or scan.parts[0]["tag"] != "body" or new.strip() != new[scan.parts[0]["start"]:scan.parts[0]["open_end"]]:
            return "Reply with only the opening <body ...> tag."
    else:
        scan = Scan(new)
        if not scan.parts or scan.parts[0]["tag"] != tag or scan.parts[0]["start"] != 0:
            return f"Reply with one <{tag}> element and nothing before it."
        if scan.parts[0]["end"] != len(new) or scan.stray or scan.stack:
            return f"Reply with exactly one complete <{tag}> element: every tag closed, nothing after it."
    before = Scan(old)
    count = lambda s, t: sum(p["tag"] == t for p in s.parts)
    for t in ("script", "iframe", "object", "embed", "meta", "base", "link", "style"):
        if count(scan, t) > count(before, t):
            return f"Don't add a <{t}>. Use a style attribute for looks."
    if _handlers(scan.parts) - _handlers(before.parts):
        return "Don't add event handlers or javascript: links."
    return None


class Studio:
    def __init__(self, workspace, code_store, ask):
        """ask(messages, schema) -> {"html": ..., "note": ...}"""
        self.ws, self.code_store, self.ask = Path(workspace).resolve(), Path(code_store), ask
        self.undos = {}  # page id -> [(before bytes, after bytes)]
        self.lock = threading.Lock()

    # -- which pages there are
    def folders(self):
        out = [(self.ws, "workspace")]
        for f in sorted(self.code_store.glob("*/session.json")):
            try:
                d = Path(securefile.load_json(f)["folder"]).resolve()
            except (OSError, ValueError, KeyError, RuntimeError):
                continue
            if d.is_dir() and d != Path(d.anchor) and d != Path.home() and d not in [x for x, _ in out]:
                out.append((d, d.name))
        return out

    def find(self, limit=60):
        found = {}
        for root, where in self.folders():
            seen = 0
            for here, dirs, files in os.walk(root):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
                seen += len(files)
                for name in files:
                    if name.lower().endswith((".html", ".htm")):
                        p = Path(here) / name
                        try:
                            real = p.resolve()
                            if root not in real.parents:
                                continue
                            pid = hashlib.sha256(str(real).encode()).hexdigest()[:16]
                            found[pid] = {"id": pid, "name": p.relative_to(root).as_posix(), "where": where,
                                          "mtime": real.stat().st_mtime, "path": real}
                        except OSError:
                            pass
                if seen > 3000:
                    break
        return dict(sorted(found.items(), key=lambda kv: -kv[1]["mtime"])[:limit])

    def pages(self):
        return [{k: v for k, v in p.items() if k != "path"} for p in self.find().values()]

    def page(self, pid):
        p = self.find(500).get(pid)
        if not p:
            raise ValueError("That page is gone. Pick it again from the list.")
        return p["path"]

    @staticmethod
    def read(path):
        try:
            return path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            raise ValueError("That page isn't saved as UTF-8 text, so I won't edit it.")

    def view(self, pid, rest):
        """(body, content type) for the page itself or a file beside it."""
        page = self.page(pid)
        if rest == "_raw":  # the page exactly as saved, to open or keep
            return page.read_bytes(), "text/html; charset=utf-8"
        if rest in ("", page.name):
            return number(self.read(page)).encode("utf-8"), "text/html; charset=utf-8"
        f = (page.parent / rest).resolve()
        if page.parent not in f.parents or not f.is_file() or f.suffix.lower() not in TYPES or any(x.startswith(".") for x in f.relative_to(page.parent).parts):
            raise ValueError("not found")
        return f.read_bytes(), TYPES[f.suffix.lower()]

    # -- the change
    def change(self, pid, n, request, css=None):
        request = str(request).strip()[:600]
        if not request:
            raise ValueError("Say what should change.")
        with self.lock:
            path = self.page(pid)
            raw = path.read_bytes()
            text = self.read(path)
            parts = Scan(text).pickable()
            if not 0 <= n < len(parts):
                raise ValueError("The page has changed. Pick the part again.")
            part = parts[n]
            tag = part["tag"]
            end = part["open_end"] if tag == "body" else part["end"]
            old = text[part["start"]:end]
            if len(old) > MAX_PART:
                raise ValueError("That part is too big to change in one go. Pick something smaller inside it.")
            what = "only the opening <body> tag (you can change its attributes, such as style)" if tag == "body" else f"one <{tag}> element"
            styles = {str(k)[:30]: str(v)[:80] for k, v in (css or {}).items()} if isinstance(css, dict) else {}
            msgs = [{"role": "system", "content": "You edit exactly one part of a web page. The owner selected it. You are given only that part; "
                     "you cannot see or change anything else. Reply with JSON {\"html\": the part after the change, \"note\": one short sentence only "
                     f"if you could not do all of it}}. html must be {what}, keeping every attribute, class, id and child you weren't asked to change. "
                     "For looks, set the style attribute. Add no scripts, style blocks or event handlers. If asked to remove the part, reply with html \"\". "
                     "If the request is about something outside this part, return the part unchanged and say so in note."},
                    {"role": "user", "content": f"REQUEST: {request}\n\nHow it looks now: {json.dumps(styles)}\n\nTHE PART:\n{old}"}]
            problem = None
            for attempt in range(2):
                if problem:
                    msgs.append({"role": "user", "content": f"That reply can't be used: {problem} Try again."})
                out = self.ask(msgs, SCHEMA)
                new = str(out.get("html", "")).strip()
                new = re.sub(r"^```(?:html)?\s*|\s*```$", "", new)
                new = re.sub(r'\s+data-aris(-[a-z]+)?(="[^"]*")?', "", new)
                note = str(out.get("note", "")).strip()[:300]
                if not new and tag != "body" and re.search(r"\b(remove|delete|get rid|take (it )?out)\b", request, re.I):
                    problem = None
                    break
                problem = check(old, new, tag)
                if not problem:
                    break
                msgs.append({"role": "assistant", "content": json.dumps(out, ensure_ascii=False)})
            if problem:
                raise ValueError("The model couldn't make that change cleanly, so nothing was touched. Try saying it another way.")
            if "\r\n" in text:
                new = new.replace("\r\n", "\n").replace("\n", "\r\n")
            if new == old:
                return {"changed": False, "note": note or "Nothing to change there."}
            after = (text[:part["start"]] + new + text[end:]).encode("utf-8")
            if path.read_bytes() != raw:
                raise ValueError("The file changed while I was working, so I left it alone. Try again.")
            self.write(path, after)
            stack = self.undos.setdefault(pid, [])
            stack.append((raw, after))
            del stack[:-30]
            return {"changed": True, "note": note, "before": old, "after": new, "undo": len(stack)}

    def undo(self, pid):
        with self.lock:
            path, stack = self.page(pid), self.undos.get(pid)
            if not stack:
                raise ValueError("Nothing to undo on this page.")
            before, after = stack[-1]
            if path.read_bytes() != after:
                raise ValueError("The file was edited since, so I won't overwrite it.")
            self.write(path, before)
            stack.pop()
            return {"undo": len(stack)}

    @staticmethod
    def write(path, data):
        tmp = path.with_name(path.name + ".aris-tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
