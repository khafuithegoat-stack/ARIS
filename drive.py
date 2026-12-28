"""ARIS Drive: finds and reads the owner's files in one folder, such as the one Google Drive for desktop keeps in sync.

No Google Cloud project: Google's own app does the syncing, ARIS only reads the folder. It never writes, moves or
deletes, and never looks outside the folder. Files kept online are downloaded by Google's app when one is read, so
searching goes by file name only and opens nothing.

Google Docs, Sheets and Slides are only shortcuts in that folder: their text isn't on the laptop.
"""
import os
import re
import string
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

DOWNLOAD = "https://support.google.com/drive/answer/10838124"
TEXT = {".txt", ".md", ".csv", ".tsv", ".json", ".log", ".py", ".js", ".html", ".htm", ".css", ".xml", ".ini", ".tex", ".srt", ".rtf"}
OFFICE = {".docx", ".xlsx", ".pptx"}
SHORTCUT = {".gdoc": "Google Doc", ".gsheet": "Google Sheet", ".gslides": "Google Slides", ".gform": "Google Form", ".gdraw": "Google Drawing"}
PYLIB = Path(__file__).resolve().parent / "tools" / "pylib"


def guess():
    """Where Google Drive for desktop usually puts the files, if it's there."""
    spots = [Path.home() / "My Drive", Path.home() / "Google Drive"] + [Path(f"{c}:/My Drive") for c in string.ascii_uppercase[2:]]
    for p in spots:
        try:
            if p.is_dir():
                return str(p)
        except OSError:
            pass
    return ""


def check_folder(path):
    p = Path(os.path.expandvars(os.path.expanduser(str(path).strip().strip('"'))))
    if not str(path).strip() or not p.is_absolute() or not p.is_dir():
        raise ValueError("that folder doesn't exist. Paste its full path, for example G:\\My Drive")
    p = p.resolve()
    here = Path(__file__).resolve().parent
    if p == Path(p.anchor) or p == Path.home().resolve() or p == here or here in p.parents or p in here.parents or \
            Path(os.environ.get("SystemRoot", "C:/Windows")).resolve() in (p, *p.parents):
        raise ValueError("choose a smaller folder, such as My Drive or Documents, not a whole disk, your home folder or ARIS's own folder")
    return str(p)


def words_of(xml, tag, ends):
    out = []
    for el in ElementTree.fromstring(xml).iter():
        name = el.tag.rsplit("}", 1)[-1]
        if name == tag and el.text:
            out.append(el.text)
        elif name == "tab":
            out.append("\t")
        elif name in ends:
            out.append("\n")
    return "".join(out)


def office(path):
    """The words of a Word, Excel or PowerPoint file. They are zip files with XML inside."""
    with zipfile.ZipFile(path) as z:
        def part(name):
            if z.getinfo(name).file_size > 40_000_000:
                raise ValueError("that file is too big to read")
            return z.read(name)
        names, num = z.namelist(), lambda n: int(re.search(r"(\d+)\.xml$", n)[1])
        if path.suffix.lower() == ".docx":
            return words_of(part("word/document.xml"), "t", ("p", "br"))
        if path.suffix.lower() == ".pptx":
            slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=num)
            return "\n".join(f"[Slide {num(n)}]\n{words_of(part(n), 't', ('p',)).strip()}" for n in slides)
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ElementTree.fromstring(part("xl/sharedStrings.xml")):
                shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
        out = []
        for n in sorted((n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=num):
            out.append(f"[Sheet {num(n)}]")
            for row in ElementTree.fromstring(part(n)).iter():
                if not row.tag.endswith("}row"):
                    continue
                cells = []
                for c in row:
                    v = "".join(x.text or "" for x in c.iter() if x.tag.endswith(("}v", "}t")))
                    cells.append(shared[int(v)] if c.get("t") == "s" and v.isdigit() and int(v) < len(shared) else v)
                if any(cells):
                    out.append(" | ".join(cells))
        return "\n".join(out)


def pdf(path, pages=60):
    if str(PYLIB) not in sys.path:
        sys.path.insert(0, str(PYLIB))
    try:
        import pypdf
    except ImportError:
        raise ValueError("reading PDFs needs one small add-on. Run setup.bat in the ARIS folder once")
    import logging
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    r = pypdf.PdfReader(str(path))
    if r.is_encrypted and not r.decrypt(""):
        raise ValueError("that PDF is locked with a password")
    text = "\n".join(f"[Page {n}]\n{p.extract_text() or ''}" for n, p in enumerate(r.pages[:pages], 1))
    if len(re.sub(r"\[Page \d+\]|\s", "", text)) < 8:
        raise ValueError("that PDF has no text in it, only pictures of pages (a scan)")
    return text + (f"\n(only the first {pages} of {len(r.pages)} pages)" if len(r.pages) > pages else "")


def passages(text, find="", limit=4500):
    """The whole text if it's short, else its start plus the parts that mention the words looked for."""
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()
    if len(text) <= limit:
        return text, False
    words = [w for w in re.findall(r"\w{3,}", str(find).lower())]
    paras = [text[i:i + 500] for i in range(0, len(text), 500)]
    best = sorted(range(1, len(paras)), key=lambda i: -sum(w in paras[i].lower() for w in words))[: limit // 500 - 2] if words else range(1, limit // 500 - 1)
    keep = [0] + sorted(i for i in best if not words or any(w in paras[i].lower() for w in words))
    return "\n...\n".join(paras[i] for i in keep), True


class Folder:
    def __init__(self, root):
        self.root, self.ids = Path(root).resolve(), {}
        if not self.root.is_dir():
            raise RuntimeError("the connected folder isn't there. Is Google Drive running?")

    def find(self, query="", limit=12, seconds=12):
        """By file and folder name. Every word first, then any word. No words: the newest files."""
        words, hits, end, n, cut = re.findall(r"\w+", str(query).lower()), [], time.time() + seconds, 0, False
        for base, dirs, files in os.walk(self.root):
            dirs[:] = [d for d in dirs if not d.startswith((".", "$"))]
            for f in files:
                n += 1
                if f.startswith((".", "~$")) or f.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                p = Path(base, f)
                name, where = f.lower(), str(p.relative_to(self.root).parent).lower()
                score = sum(3 if w in name else 1 if w in where else 0 for w in words)
                if words and not score:
                    continue
                try:
                    hits.append((all(w in name or w in where for w in words), score, p.stat().st_mtime, p))
                except OSError:
                    continue
            if time.time() > end or n > 100_000:
                cut = True
                break
        hits.sort(key=lambda h: h[:3], reverse=True)
        out = []
        for _, _, when, p in hits[:limit]:
            i = f"f{len(self.ids) + 1}"
            self.ids[i] = p
            out.append({"id": i, "name": p.name, "folder": str(p.relative_to(self.root).parent), "changed": f"{datetime.fromtimestamp(when):%d %b %Y}",
                        "note": f"{SHORTCUT[p.suffix.lower()]}: only a shortcut, can't be read here" if p.suffix.lower() in SHORTCUT else ""})
        return {"found": len(hits), "files": out, "cut": cut}

    def read(self, i, find=""):
        p = self.ids.get(str(i))
        if not p:
            raise ValueError("give an id from find_files")
        real = p.resolve()
        if self.root not in real.parents:
            raise ValueError("that file is a link to somewhere outside the connected folder")
        ext = real.suffix.lower()
        if ext in SHORTCUT:
            raise ValueError(f"that is a {SHORTCUT[ext]}, and only a shortcut to it is on this laptop. In Google Drive, use File, Download to save it as "
                             "Word, Excel or PDF in the same folder, and then I can read it")
        if real.stat().st_size > 60_000_000:
            raise ValueError("that file is too big to read")
        try:
            if ext == ".pdf":
                text = pdf(real)
            elif ext in OFFICE:
                text = office(real)
            elif ext in TEXT:
                raw = real.read_bytes()[:3_000_000]
                text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
            else:
                raise ValueError(f"I can't read {ext or 'that kind of'} files, only documents, PDFs, sheets, slides and text")
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"couldn't read that file ({type(e).__name__})")
        text, cut = passages(text, find)
        return {"id": str(i), "name": p.name, "text": text, "cut": cut}
