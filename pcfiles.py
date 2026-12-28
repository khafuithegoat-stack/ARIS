"""Saving to the owner's own folders and opening what was made. Only ordinary documents: nothing that runs as a
program, nothing outside Desktop, Documents and Downloads, and a file of the owner's is never written over. Only a copy
ARIS saved itself, unchanged since, is replaced by its newer version."""
import os
import re
import shutil
import subprocess
import sys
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
