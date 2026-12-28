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
    ({"web_search", "browser_open"}, "search the web and use websites in ARIS's own browser"),
    ({"app_find"}, "work in connected apps"),
    ({"remember"}, "remember things between chats"),
    ({"use_skill"}, "follow the owner's saved skills"),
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
