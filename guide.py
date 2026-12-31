"""What ARIS's models are told about where they are and how to work, put together for each request.

The words live in guide/*.md so the owner can edit them. core.md and owner.md are always read. The other files are
how-to notes: a worker gets a note only when it has one of that note's tools and the job is about it, which keeps
prompts short for the small local model."""
import os
import re
from pathlib import Path

HOME = Path(__file__).resolve().parent / "guide"

CAN = [  # (tools, what to tell the owner and the quick answer)
    ({"use_computer"}, "use this PC: open and close apps and websites, read windows, press buttons, type into them, play and pause media"),
    ({"write_file"}, "build apps, games and web pages, and write documents"),
    ({"read_file"}, "read, test and fix anything ARIS made: pages are really opened, pressed and played in a hidden browser, so nobody has to describe the fault"),
    ({"save_to_pc"}, "save files to the Desktop, Documents or Downloads, and open them on the owner's screen"),
    ({"find_files"}, "find the owner's own files and folders on this PC by name, and open them"),
    ({"web_search", "browser_open"}, "search the web and use websites in ARIS's own browser"),
    ({"app_find"}, "work in connected apps"),
    ({"remember"}, "remember things between chats"),
    ({"use_skill"}, "load owner skills and tool guidance when needed"),
]


def _read(name):
    try:
        text = (HOME / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S).strip()


def core():
    return "\n\n".join(x for x in (_read("core.md"), _read("owner.md")) if x)


def notes(have, job):
    """The how-to notes for the tools in `have` that fit `job`."""
    out = []
    for f in sorted(HOME.glob("*.md")) if HOME.is_dir() else []:
        head, sep, body = _read(f.name).partition("\n---\n")
        if not sep:
            continue
        meta = dict(line.split(":", 1) for line in head.splitlines() if ":" in line)
        tools = {t.strip() for t in meta.get("tools", "").split(",")}
        words = [w.strip() for w in meta.get("words", "").split(",") if w.strip()]
        if tools & set(have) and (meta.get("always", "").strip() == "yes"
                                  or any(re.search(rf"\b{re.escape(w)}", job, re.I) for w in words)):
            out.append(body.strip())
    return "\n\n".join(out)


# questions about ARIS itself, and not just any message with "you" in it
ABOUT_ARIS = re.compile(r"(?i)\b(?:can|could|do|does|are|is|will|would|did) (?:you|aris|your|it)\b|\b(?:how|why|what|which|where|who)\b.{0,40}\b(?:you|your|yourself|aris)\b"
                        r"|\b(?:your|aris'?s?) (?:memory|skills?|tools?|features?|limits?|models?|settings?|abilit|capabilit|permissions?|voice|browser)")


def cards():
    """What ARIS knows about itself: guide/self/*.md as {file: (title, text)}, for the memory index."""
    out = {}
    for f in sorted((HOME / "self").glob("*.md")) if (HOME / "self").is_dir() else []:
        head, _, body = _read(f"self/{f.name}").partition("\n---\n")
        meta = _meta(head)
        out[f.stem] = (meta.get("title", f.stem), f"People ask: {meta.get('asked', '')}\n\n# About\n{body.strip()}")
    return out


def _meta(head):
    return {k.strip(): v.strip() for k, v in (line.split(":", 1) for line in head.splitlines() if ":" in line)}


def about(store, question, have, k=2):
    """The notes about ARIS that answer `question`, each with whether that part works right now."""
    out, seen = [], set()
    for *_, ref in store.search(question, k * 3, ("self",)):
        if ref in seen or len(seen) >= k:
            continue
        seen.add(ref)
        head, _, text = _read(f"self/{ref}.md").partition("\n---\n")
        meta = _meta(head)
        title = meta.get("title", ref)
        needs = {t.strip() for t in meta.get("needs", "").split(",") if t.strip()}
        now = "" if not needs else " (works right now)" if needs & set(have) else f" (NOT available right now: {meta.get('off', 'it is switched off')})"
        out.append(f"{title}{now}:\n{text.strip()}")
    return "\n\n".join(out)


def capabilities(have):
    return "; ".join(say for tools, say in CAN if tools & set(have))


def recent_files(workspace, limit=8):
    """The newest files ARIS made in its workspace, so "open the game" means something."""
    ws = Path(workspace)
    found = []
    for root, dirs, files in os.walk(ws):
        dirs[:] = [d for d in dirs if d not in ("shots", "__pycache__", "node_modules", ".git", "model-test", "kaggle-compare", ".history", "notes")]
        for name in files:
            if not name.startswith((".", "_hive")):
                p = Path(root) / name
                try:
                    found.append((p.stat().st_mtime, str(p.relative_to(ws))))
                except OSError:
                    pass
        if len(found) > 500:
            break
    return [n for _, n in sorted(found, reverse=True)[:limit]]
