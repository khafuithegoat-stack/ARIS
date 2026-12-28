"""Blanks: a harness for the small laptop model. ARIS writes the form, the model only fills the blanks.

A normal step makes the model type a whole JSON object: brackets, field names, tool names letter by letter, a thought.
On a laptop every typed piece costs the same, useful or not. Here the model makes one small choice at a time from the
options that are really possible, and the rest is filled in by code:

1. Which tool? The model picks a first piece; as soon as only one tool fits, the name is finished for it.
2. Each value the tool needs, one by one: a choice from a list, a number, or free text up to the closing quote.
3. Optional values are only offered when the model wants them.
4. ARIS's unchanging instructions are read once, kept in a file, and loaded back in a moment after a restart.

So a step can't be malformed, can't name a tool that isn't there, and the long unchanged instructions stay loaded
between steps. The finished text is exactly ARIS's normal format, so models trained on that format still fit."""
import hashlib
import json
import re
import urllib.request
from pathlib import Path

# the closing quote may come glued to what the model expects next ("}} or ",), which is cut off again
TEXT = r'root ::= ([^"\\\x00-\x1f] | "\\" ["\\/bfnrt])* "\"" ("}}" | "}" | ", " | ",")?'
CLOSED = re.compile(r'((?:[^"\\]|\\.)*)"', re.S)
lit = lambda s: json.dumps(s, ensure_ascii=False)
turn = lambda role, text: f"<|im_start|>{role}\n{text}<|im_end|>\n"


def fields(doc, lists=None):
    """[(name, kind, required, choices)] from a tool's one-line description, which starts with an example object."""
    try:
        shape, _ = json.JSONDecoder().raw_decode(doc.strip())
    except ValueError:
        return []
    out = []
    for k, v in shape.items():
        kind = "bool" if isinstance(v, bool) else "int" if isinstance(v, int) else "text" if isinstance(v, str) else "json"
        out.append((k, kind, not (kind == "bool" or str(v).lower().startswith("optional") or (lists or {}).get(k, ("", 0))[1]), (lists or {}).get(k, (None,))[0]))
    return out


class Blanks:
    def __init__(self, base, timeout=300, slot=0, keep=None):
        """keep: the folder llama-server was given as --slot-save-path, for loaded instructions."""
        self.root, self.timeout, self.slot, self.keep = re.sub(r"/v1/?$", "", base.rstrip("/")), timeout, slot, keep and Path(keep)
        self.typed = self.read = 0  # pieces the model wrote / read, for measuring

    def get(self, path):
        with urllib.request.urlopen(self.root + path, timeout=5) as r:
            return json.load(r)

    def fits(self):
        """Is the loaded model one whose chat format this harness writes itself (Qwen and others using ChatML)?"""
        self.props = self.get("/props")
        self.slot = max(0, int(self.props.get("total_slots") or 1) - 1)  # the last place, so chats rarely push it out
        return "<|im_start|>" in str(self.props.get("chat_template"))

    def ready(self, system):
        """Loads the unchanging instructions back from the file, or reads them once and keeps them there. They hold nothing private."""
        if not self.keep:
            return
        p, props = turn("system", system), getattr(self, "props", {})
        name = "steps-" + hashlib.sha256("|".join([str(props.get("model_path")), str(props.get("build_info")), p]).encode()).hexdigest()[:16] + ".bin"
        try:
            if (self.keep / name).is_file() and self.post({"filename": name}, f"/slots/{self.slot}?action=restore").get("n_restored"):
                return
        except (OSError, ValueError):
            pass
        self.go(p, "", 0)
        try:
            for old in self.keep.glob("steps-*.bin"):
                old.unlink()
            self.post({"filename": name}, f"/slots/{self.slot}?action=save")
        except (OSError, ValueError):
            self.keep = None  # this server can't: carry on without

    def post(self, body, path="/completion"):
        req = urllib.request.Request(self.root + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.load(r)

    def go(self, prompt, grammar, n, heat=0):
        o = self.post({"prompt": prompt, "grammar": grammar, "n_predict": n, "temperature": heat, "cache_prompt": True, "id_slot": self.slot})
        t = o.get("timings") or {}
        self.typed, self.read = self.typed + t.get("predicted_n", 0), self.read + t.get("prompt_n", 0)
        return o["content"]

    def choose(self, prompt, options):
        """One of the options. Stops asking as soon as only one still fits."""
        got = ""
        while True:
            left = [o for o in options if o.startswith(got)]
            if len(left) == 1:
                return left[0]
            if got in left and all(o == got or o.startswith(got) for o in left) and len(got) == min(map(len, left)):
                rest = [o[len(got):] for o in left if o != got]
                more = self.go(prompt + got, "root ::= " + " | ".join(map(lit, ["\""] + rest)), 1)
                if more.startswith('"') or not more:
                    return got
            else:
                more = self.go(prompt + got, "root ::= " + " | ".join(lit(o[len(got):]) for o in left), 1)
                if not more:
                    return left[0]
            got += more

    def text(self, prompt, room, heat=0):
        """Free text up to its closing quote, or what fits when the room runs out."""
        raw = self.go(prompt, TEXT, room, heat)
        whole = CLOSED.match(raw)
        return whole[1] if whole else re.sub(r"\\[^\\]?$", "", raw)

    def value(self, prompt, kind, choices, room, heat=0):
        """(text to add to the form, the value)"""
        if choices:
            v = self.choose(prompt + '"', choices)
            return lit(v), v
        if kind == "bool":
            v = self.choose(prompt, ["true", "false"])
            return v, v == "true"
        if kind == "int":
            v = re.match(r"\d*", self.go(prompt, 'root ::= [0-9]{1,5} ("," | "}")', 7))[0] or "0"
            return v, int(v)
        raw = self.text(prompt + '"', room, heat)
        return f'"{raw}"', json.loads(f'"{raw}"', strict=False)

    def step(self, messages, tools, lists=None, think=0, room=600, lead=""):
        """The next step as {"thought", "action", "args"}. tools: {name: one-line description}. lists: {tool: {field: (choices, optional)}}"""
        p = "".join(turn(m["role"], m["content"]) for m in messages) + "<|im_start|>assistant\n" + '{"thought": "'
        thought = lit(lead)[1:-1]
        if think:
            thought += self.text(p + thought, think)
        p += thought + '", "action": "'
        act = self.choose(p, list(tools))
        p += act + '", "args": {'
        args, todo = {}, fields(tools[act], (lists or {}).get(act))
        need, extra = [f for f in todo if f[2]], [f for f in todo if not f[2]]
        for k, kind, _, choices in need:
            p += (", " if args else "") + f'"{k}": '
            text, args[k] = self.value(p, kind, choices, room)
            p += text
        while extra:
            # close the form, or go on with one of the optional values
            pick = self.choose(p, ["}"] + [(", " if args else "") + f'"{f[0]}": ' for f in extra])
            if pick == "}":
                break
            f = next(f for f in extra if f'"{f[0]}"' in pick)
            p += pick
            text, args[f[0]] = self.value(p, f[1], f[3], room)
            p, extra = p + text, [x for x in extra if x is not f]
        return {"thought": thought, "action": act, "args": args}

    def form(self, messages, forms, room=900):
        """A flat form: {"action": ..., "query": ...}. forms: {action: [(field, choices or None, most pieces)]}. Only the
        chosen action's own fields are asked, instead of every field there is."""
        p = "".join(turn(m["role"], m["content"]) for m in messages) + '<|im_start|>assistant\n{"action": "'
        act = self.choose(p, list(forms))
        p, out = p + act + '"', {"action": act}
        for name, choices, most in forms[act]:
            p += f', "{name}": '
            text, out[name] = self.value(p, "text", choices, most or room, 0 if most else 0.2)
            p += text
        return out
