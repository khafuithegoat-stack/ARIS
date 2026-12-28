"""ARIS buttons: every button, box and link in a window becomes a numbered command, with no screenshot and no mouse.

Windows already keeps this list for screen readers (UI Automation), for apps and for the page inside a browser.
buttons.ps1 asks for it through the PowerShell that comes with Windows, so nothing needs installing.

    1 button "Play"
    2 box "Search" = "old text"
    - some text on the page
"""
import json
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

HELPER = Path(__file__).resolve().parent / "buttons.ps1"
WORDS = {"Button": "button", "SplitButton": "button", "Hyperlink": "link", "Edit": "box", "Document": "box", "ComboBox": "dropdown",
         "CheckBox": "checkbox", "RadioButton": "option", "MenuItem": "menu", "TabItem": "tab", "ListItem": "item",
         "TreeItem": "item", "DataItem": "item"}
BOXES = ("Edit", "Document", "ComboBox")

# What a button does, judged from its name. Anything here waits for the owner.
RISKS = (
    ("pay", r"pay|buy|purchase|check ?out|order|subscribe|donate|transfer|withdraw|deposit|bid|sell|trade|add funds|top up|upgrade"),
    ("sign_in", r"sign[ -]?(in|up|out)|log[ -]?(in|out|on|off)|register|create account|continue with \w+"),
    ("send", r"send|post|publish|tweet|repost|reply|share|comment|forward|invite|call|follow|unfollow|like|dislike|join|react|report"),
    ("delete", r"delete|remove|erase|trash|bin|uninstall|discard|clear|empty|reset|format|leave|unfriend|block|archive|unsubscribe|"
               r"cancel (order|subscription|plan|account|membership)|don'?t save|overwrite|replace|shut ?down|restart|end task"),
    ("submit", r"submit|confirm|apply|accept|agree|finish|book|reserve|ok|okay|yes|continue|proceed|allow|grant|authori[sz]e|approve|"
               r"install|run|enable|disable|turn (on|off)|download|keep|connect|save changes|update|upload|attach"),
)
RISKS = tuple((k, re.compile(rf"\b({p})\b", re.I)) for k, p in RISKS)


def risk(name):
    """The kind of risky action a button's name points to, or None. A name we can't read counts as risky."""
    for kind, pattern in RISKS:
        if pattern.search(name):
            return kind
    return None if re.search(r"[a-z0-9]", name, re.I) else "submit"


def short(text, n):
    text = re.sub(r"\s+", " ", str(text)).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def render(items, find="", limit=5000):
    """(text for the model, {number: item}). Visible things only, unless `find` looks for something by its words."""
    want = [w for w in re.findall(r"\w+", str(find).lower())]
    lines, table, size, last, hidden = [], {}, 0, "", 0
    for it in items:
        name = short(it["name"], 160 if it["kind"] == "Text" else 90)
        if want:
            if not any(w in name.lower() for w in want):
                continue
        elif it["off"]:
            hidden += it["kind"] != "Text"
            continue
        if it["kind"] == "Text":
            if len(name) < 2 or name.lower() in last:  # the label of the button above it
                continue
            line = f"- {name}"
        else:
            if not it["on"] or it["kind"] == "Document" and (it["page"] or re.match(r"[a-z-]+:", it["value"])):
                continue  # greyed out, or the web page itself
            if not name and it["kind"] not in BOXES:
                hidden += 1
                continue
            n = len(table) + 1
            line = f"{n} {WORDS[it['kind']]} \"{name or 'no name'}\""
            if it["secret"]:
                line += " (password: only the owner fills this)"
            elif it["value"] and it["kind"] in BOXES:
                line += f" = \"{short(it['value'], 60)}\""
            if it["state"]:
                line += f" ({it['state'].lower()})"
            if it["key"]:
                line += f" [{it['key']}]"
        if size + len(line) > limit:
            hidden += it["kind"] != "Text"
            continue
        if it["kind"] != "Text":
            table[n] = it
        last = name.lower()
        lines.append(line)
        size += len(line) + 1
    if hidden:
        lines.append(f"({hidden} more not shown. To look for one: read_window with \"find\")")
    return "\n".join(lines) or "(nothing readable here)", table


class Buttons:
    """Keeps one helper process while a job runs. close() ends it."""

    def __init__(self, timeout=15):
        self.timeout, self.p, self.q = timeout, None, None

    def _start(self):
        self.p = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-MTA", "-ExecutionPolicy", "Bypass", "-File", str(HELPER)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self.q = queue.Queue()

        def reader(p, q):
            for line in p.stdout:
                q.put(line)
            q.put(None)
        threading.Thread(target=reader, args=(self.p, self.q), daemon=True).start()

    def ask(self, op, **args):
        if not self.p or self.p.poll() is not None:
            if op != "list":
                raise ValueError("read the window again first")
            self._start()
        try:
            self.p.stdin.write(json.dumps(dict(args, op=op)).encode("ascii") + b"\n")
            self.p.stdin.flush()
            line = self.q.get(timeout=self.timeout)
        except (queue.Empty, OSError):
            line = None
        if line is None:  # an app that hangs must not hang ARIS
            self.close()
            raise TimeoutError("the app didn't respond in time, so what happened is unconfirmed")
        r = json.loads(line.decode("utf-8"))
        if not r.pop("ok"):
            raise ValueError(r.get("error") or "Windows refused")
        return r

    def read(self, hwnd, page=False, settle=3.0):
        """{"url", "items"} once the window has stopped changing. page: it's a browser, so wait for the page itself."""
        end, before = time.time() + settle, None
        while True:
            r = self.ask("list", hwnd=int(hwnd))
            r["items"] = r.get("items") or []
            now = [(i["kind"], i["name"], i["state"]) for i in r["items"]]
            ready = not page or any(i["page"] for i in r["items"])
            if now == before and ready or time.time() >= end:
                return r
            before = now
            time.sleep(0.25)

    def press(self, item):
        return self.ask("press", i=item["i"], name=item["name"])["how"]

    def fill(self, item, text, replace=False):
        return self.ask("fill", i=item["i"], name=item["name"], text=text, replace=replace)["how"]

    def focus(self, item):
        return self.ask("focus", i=item["i"], name=item["name"])["focused"]

    def close(self):
        p, self.p = self.p, None
        if p:
            try:
                p.kill()
                p.wait(3)
                p.stdin.close()
            except Exception:
                pass
