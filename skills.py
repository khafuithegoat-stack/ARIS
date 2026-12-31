"""Skills for the whole of ARIS: the same folders Code mode reads (skills/<name>/SKILL.md or a .skill file).

The hive sees only names and one-line descriptions, and loads a skill's text when a job needs it. Stdlib only.

Registered tool guides teach ARIS its own tools, one "## tool" section each. They are listed apart from the owner's
skills, and when a tool fails, its section's advice is handed to the model together with the error (tip).
"""
import base64
import io
import re
import shutil
import zipfile
from pathlib import Path

HOME = Path(__file__).resolve().parent / "skills"
OFF = lambda: ()  # hive.py sets this to the names the owner switched off
SHELVES = {"hive": ("files", "web", "computer", "apps", "memory", "self", "python"), "computer": ("computer",),
           "code": ("code-project", "code-team"), "google": ("google",)}  # which tool skills each part of ARIS uses


GUIDES = frozenset("tool-" + shelf for shelves in SHELVES.values() for shelf in shelves)


def for_tools(name):
    return name in GUIDES


def allowed(name, where):
    return not for_tools(name) or name[5:] in SHELVES[where]


def scoped(on, where):
    return {n: v for n, v in on.items() if allowed(n, where)}


def inventory(on):
    """Chat can describe all roles, even when only a specialist can use a guide."""
    owners = sorted(n for n in on if not for_tools(n))
    lines = ["Owner's saved skills: " + ", ".join(owners)] if owners else []
    groups = {}
    for name in sorted(on):
        if for_tools(name):
            roles = [role for role in SHELVES if allowed(name, role)]
            if roles:
                groups.setdefault("/".join(roles), []).append(name)
    for roles, names in groups.items():
        lines.append(f"Tool skills ({roles}): " + ", ".join(names))
    if not lines:
        return "\nNo enabled skills."
    return "\nEnabled skills across ARIS (include both kinds when listing skills). Guidance grants no permissions.\n" + "\n".join(lines)


def section(text, tool):
    if not re.fullmatch(r"\w+", tool):
        raise ValueError("Expected a tool name")
    match = re.search(rf"(?ms)^## {tool}[ \t]*\n.*?(?=^## |\Z)", text)
    if not match:
        raise ValueError("No such tool section")
    return match[0].strip()


def has_guide(where):
    name = "tool-" + where
    return where in ("computer", "google") and allowed(name, where) and name not in OFF() and (HOME / name / "SKILL.md").is_file()


def guidance(where, tool, actions):
    """Local read-only lookup for the computer and private Google loops."""
    if tool in actions and has_guide(where):
        try:
            text = (HOME / ("tool-" + where) / "SKILL.md").read_text("utf-8")
            return section(text, tool)[:1500]
        except (OSError, ValueError):
            pass
    return "No guidance available for that action."


def tip(tool, where="hive"):
    """What the tool's skill says about getting it right: the example and "If it fails". "" when there is nothing."""
    for shelf in SHELVES[where]:
        if f"tool-{shelf}" in OFF():
            continue
        try:
            text = (HOME / f"tool-{shelf}" / "SKILL.md").read_text(encoding="utf-8")
            part = section(text, str(tool))
        except (OSError, ValueError):
            continue
        lines = re.findall(r"(?m)(?:^|[ \t])- ((?:Example(?: step| \([^\n)]*\))?|If it fails):[^\n]*)", part)
        return ("\nHOW TO GET IT RIGHT: " + " ".join(lines)[:600]) if lines else ""
    return ""


class Skills:
    def __init__(self, root, read, off):
        """read() -> {name: (description, path)} (coder.skills); off() -> set of names switched off."""
        self.mine, self.read, self.off = Path(root) / "skills", read, off

    def all(self):
        off = self.off()
        return [{"name": n, "about": d, "on": n not in off, "yours": self.mine in p.parents}
                for n, (d, p) in sorted(self.read().items())]

    def on(self):
        off = self.off()
        return {n: v for n, v in self.read().items() if n not in off}

    def lines(self, limit=12):
        return "\n".join(f"- {n}: {d[:110]}" for n, (d, _) in list(sorted(self.on().items()))[:limit])

    def text(self, name, limit=6000):
        s = self.on().get(str(name).strip())
        if not s:
            raise ValueError("no skill has that name. There are: " + (", ".join(self.on()) or "none"))
        t = s[1].read_text("utf-8", "replace")
        return t[:limit] + ("\n[the rest was cut]" if len(t) > limit else "")

    @staticmethod
    def slug(name):
        s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:48]
        if not s:
            raise ValueError("give the skill a name")
        if for_tools(s):
            raise ValueError("that name is reserved for an ARIS tool guide")
        return s

    def write(self, name, about, body):
        slug, body = self.slug(name), str(body).strip()
        if not body:
            raise ValueError("write what the skill should do")
        if not body.startswith("---"):
            about = re.sub(r"\s+", " ", str(about)).strip() or body.split("\n")[0][:150]
            body = f"---\nname: {slug}\ndescription: {about}\n---\n\n{body}"
        folder = self.mine / slug
        if (folder / "SKILL.md").exists():
            raise ValueError("a skill with that name already exists")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(body + "\n", encoding="utf-8")
        return slug

    def upload(self, filename, data):
        """A .md, .skill or .zip file from the page (base64)."""
        raw = base64.b64decode(data)
        if len(raw) > 8_000_000:
            raise ValueError("that file is too big for a skill (8 MB at most)")
        stem, ext = Path(str(filename)).stem, Path(str(filename)).suffix.lower()
        if ext == ".md":
            return self.write(stem if stem.lower() != "skill" else "uploaded", "", raw.decode("utf-8", "replace"))
        if ext not in (".skill", ".zip"):
            raise ValueError("choose a .skill, .zip or .md file")
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
            found = [n for n in z.namelist() if n.split("/")[-1] == "SKILL.md"]
        except zipfile.BadZipFile:
            raise ValueError("that file isn't a zip or .skill package")
        if len(found) != 1:
            raise ValueError("the package needs exactly one SKILL.md")
        if sum(i.file_size for i in z.infolist()) > 30_000_000:
            raise ValueError("the package is too big once unpacked")
        top = found[0][: -len("SKILL.md")]
        slug = self.slug(top.strip("/").split("/")[-1] or stem)
        folder = self.mine / slug
        if folder.exists():
            raise ValueError("a skill with that name already exists")
        for info in z.infolist():
            rel = info.filename[len(top):]
            if info.is_dir() or not info.filename.startswith(top) or not rel:
                continue
            target = (folder / rel).resolve()
            if folder.resolve() not in target.parents:
                raise ValueError("the package has a file path that leaves its folder")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(info))
        return slug

    def remove(self, name):
        s = self.read().get(name)
        if not s or self.mine not in s[1].parents:
            raise ValueError("only skills in ARIS's own skills folder can be removed here")
        shutil.rmtree(s[1].parent)
        package = self.mine / f"{name}.skill"
        if package.exists():
            package.unlink()
