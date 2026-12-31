"""Saving to the owner's own folders and opening what was made. Only ordinary documents: nothing that runs as a
program, nothing outside Desktop, Documents and Downloads, and a file of the owner's is never written over. Only a copy
ARIS saved itself, unchanged since, is replaced by its newer version."""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

KINDS = {".txt", ".md", ".csv", ".tsv", ".json", ".html", ".htm", ".css", ".svg", ".xml", ".yaml", ".yml", ".srt",
         ".ics", ".vcf", ".log", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".docx", ".xlsx", ".pptx",
         ".mp3", ".wav", ".mp4"}
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".docx", ".xlsx", ".pptx", ".mp3", ".wav", ".mp4"}
PLACES = {"desktop": ("Desktop", "Desktop"), "documents": ("Personal", "Documents"),
          "downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads")}
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)")


def folder(where):
    """The real Desktop, Documents or Downloads folder (OneDrive moves them, so ask Windows)."""
    key = str(where or "desktop").strip().lower()
    if key not in PLACES:
        raise ValueError('where must be "desktop", "documents" or "downloads"')
    value, plain = PLACES[key]
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, value)[0]))
        except OSError:
            pass
    return Path.home() / plain


SKIP = {"node_modules", "__pycache__", "venv", "env", "site-packages", "appdata", "$recycle.bin", "browser-profile", "code_sessions"}
flat = lambda text: re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def walk(places, depth=6, seconds=6.0):
    """(path, is it a folder, how deep) under the given folders, nearest first. Names only: nothing is opened or read."""
    end, level = time.monotonic() + seconds, [Path(p) for p in places]
    for n in range(1, depth + 1):
        after = []
        for d in level:
            if time.monotonic() > end:
                return
            try:
                with os.scandir(d) as it:
                    entries = sorted(it, key=lambda e: e.name.lower())
            except OSError:
                continue
            for e in entries:
                low = e.name.lower()
                if low.startswith((".", "~$")) or low == "desktop.ini":
                    continue
                try:
                    if e.is_symlink() or getattr(e, "is_junction", bool)():
                        continue
                    is_dir = e.is_dir()
                except OSError:
                    continue
                yield Path(e.path), is_dir, n
                if is_dir and low not in SKIP and not low.startswith("backup"):
                    after.append(Path(e.path))
        level = after


def places(where=None):
    if str(where or "").strip().lower() in PLACES:
        return [folder(where)]
    return list(dict.fromkeys(folder(k) for k in PLACES))


def find(name, where=None, limit=20, roots=None):
    """[(path, is it a folder)] whose name holds every word of `name`, best first. "blueharbor" finds "Blue Harbor"."""
    want = flat(name)
    if len(want.replace(" ", "")) < 2:
        raise ValueError("give at least two letters of the name")
    words, tight, hits = want.split(), want.replace(" ", ""), []
    for path, is_dir, n in walk(roots or places(where)):
        have = flat(path.name)
        stem = have if is_dir else flat(path.stem)
        if tight in have.replace(" ", "") or all(w in have for w in words):
            hits.append((want not in (have, stem) and tight not in (have.replace(" ", ""), stem.replace(" ", "")), n, not is_dir, len(have), str(path), is_dir))
    return [(Path(p), d) for *_, p, d in sorted(hits)[:limit]]


def named(text, roots=None):
    """The owner's folders and documents that `text` names in full, longest name first: "open my blue harbor project"."""
    said, best = f" {flat(text)} ", {}
    for path, is_dir, n in walk(roots or places(), depth=2, seconds=2.5):
        name = flat(path.name if is_dir else path.stem)
        if len(name) >= 5 and name not in PLACES and f" {name} " in said and (is_dir or path.suffix.lower() in KINDS):
            best.setdefault(name, []).append((n, not is_dir, str(path), is_dir))
    if not best:
        return []
    return [(Path(p), d) for *_, p, d in sorted(best[max(best, key=len)])]


def show(path):
    """Opens one of the owner's own folders in File Explorer, or a document in its usual app. Never a program."""
    path = Path(path)
    if path.is_dir():
        if os.name == "nt":
            os.startfile(str(path), "explore")
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    open_it(path)


def kind_ok(name):
    ext = Path(name).suffix.lower()
    if ext not in KINDS:
        raise ValueError(f"ARIS only saves and opens documents, not {ext or 'files without an ending'} "
                         "(give the name an ending such as .txt, .md, .html or .csv)")
    return ext


def target(where, name, mine=None):
    """A free path for `name` (one folder deep at most) inside the chosen place, or ARIS's own older copy when mine(path) says so."""
    parts = [p.strip().rstrip(".") for p in re.split(r"[\\/]+", str(name or "").strip()) if p.strip()]
    if not 1 <= len(parts) <= 2 or any(p in ("", "..") or re.search(r'[<>:"|?*\x00-\x1f]', p) or RESERVED.match(p)
                                       or p.lower() == "desktop.ini" for p in parts):
        raise ValueError("give a plain file name, such as notes.txt or School/notes.txt")
    kind_ok(parts[-1])
    base = folder(where).resolve()
    path = base.joinpath(*parts)
    if base not in path.resolve().parents:
        raise ValueError("that name leads outside the folder")
    stem, ext, n = path.stem, path.suffix, 2
    while path.exists() and not (mine and mine(path)):
        path = path.with_name(f"{stem} ({n}){ext}")
        n += 1
    return path


def save(path, content=None, source=None, over=False):
    if source is None and path.suffix.lower() in BINARY:
        raise ValueError(f"typed text can't make a {path.suffix} file; use .txt, .md or .html")
    if source is not None:
        kind_ok(source.name)
        if source.suffix.lower() != path.suffix.lower() and (path.suffix.lower() in BINARY or source.suffix.lower() in BINARY):
            raise ValueError(f"keep the ending {source.suffix} when copying that file")
    path.parent.mkdir(parents=True, exist_ok=True)
    if source is not None:
        with open(source, "rb") as a, open(path, "wb" if over else "xb") as b:
            shutil.copyfileobj(a, b)
    else:
        with open(path, "w" if over else "x", encoding="utf-8", newline="\r\n" if os.name == "nt" else None) as f:
            f.write(str(content or ""))
    return path


def open_it(path):
    kind_ok(path.name)
    if not path.is_file():
        raise ValueError(f"there is no file at {path}")
    if os.name == "nt":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
