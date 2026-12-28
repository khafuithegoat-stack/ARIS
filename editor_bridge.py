"""Bridge to the AI video editor (github.com/khafuithegoat-stack/ai-video-editor, linked at editor/).

The editor keeps running from its own install (config "editor.home"): its venv, power-ups (ffmpeg,
Blender, RIFE...), projects, self-updating Engineer and memory backups all live there. ARIS:

- starts and stops it beside ARIS (port 8766, so the two never fight over 8765)
- reads its finished exports from out/ (videos, .srt captions, <title>_upload.txt drafts) so the
  Content tab can turn them into posts and find short clips
- sends footage to it: through its upload API when it's running (joins the open video), else into inbox/
- lends its portable ffmpeg to the clip cutter, so nothing has to be downloaded

Stdlib only. Nothing here changes the editor's files except new footage in inbox/.
"""
import json, os, re, shutil, subprocess, threading, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FINAL = re.compile(r"^(?P<base>.+?)_(?P<shape>9x16|16x9|4x5)_final\.(mp4|mov)$", re.I)
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


class Editor:
    def __init__(self, cfg=None, root=ROOT, log=None, popen=subprocess.Popen):
        cfg = cfg or {}
        self.port = int(cfg.get("port", 8766))
        self.log = log or (lambda msg: None)
        self.popen, self.proc, self.lock, self.stopping = popen, None, threading.Lock(), False
        candidates = [cfg.get("home"), root / "editor"]  # the install first, then the linked source
        homes = [Path(os.path.expanduser(str(c))) if Path(str(c)).is_absolute() or str(c).startswith("~")
                 else root / c for c in candidates if c]
        self.home = next((h for h in homes if (h / "app" / "server.py").is_file()), homes[0] if homes else root / "editor")

    # -- where things are
    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def python(self):
        return self.home / ".venv" / "Scripts" / ("python.exe" if os.name == "nt" else "python")

    def installed(self):
        return (self.home / "app" / "server.py").is_file() and self.python.is_file()

    def ffmpeg(self):
        """The editor's portable ffmpeg, else one on PATH, else None."""
        own = self.home / "tools" / "ffmpeg" / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        return str(own) if own.is_file() else shutil.which("ffmpeg")

    # -- running it
    def running(self, timeout=3):
        try:
            with urllib.request.urlopen(self.url + "/api/ping", timeout=timeout) as r:
                return r.status == 200
        except Exception:
            return False

    def env(self):
        e = dict(os.environ, EDITOR_PORT=str(self.port), PYTHONIOENCODING="utf-8")
        extra = [self.home / "tools" / "ffmpeg" / "bin", self.home / "tools" / "git" / "cmd"]
        e["PATH"] = os.pathsep.join([str(p) for p in extra if p.is_dir()] + [e.get("PATH", "")])
        return e

    def command(self):
        return [str(self.python), "-m", "app.server"]

    def start(self, wait_s=60):
        """Starts the editor if it isn't up. Returns its URL. It restarts itself after the Engineer
        installs an update (exit code 3), like its own run.bat does."""
        if self.running():
            return self.url
        if not self.installed():
            raise RuntimeError(f"The video editor isn't set up at {self.home}. Run its setup.bat first, "
                               "or set \"editor\": {\"home\": ...} in config.json.")
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self.stopping = False
                self._spawn()
                threading.Thread(target=self._watch, daemon=True).start()
        for _ in range(int(wait_s * 2)):
            if self.running():
                return self.url
            if self.proc is not None and self.proc.poll() not in (None, 3):
                raise RuntimeError(f"The video editor stopped while starting. See {ROOT / 'editor.log'}.")
            time.sleep(0.5)
        raise RuntimeError("The video editor is taking too long to start. See editor.log.")

    def _spawn(self):
        out = open(ROOT / "editor.log", "a", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = self.popen(self.command(), cwd=str(self.home), env=self.env(), stdout=out, stderr=subprocess.STDOUT,
                               creationflags=flags)
        self.log(f"video editor starting at {self.url}")

    def _watch(self):
        proc = self.proc
        code = proc.wait()
        if code == 3 and not self.stopping:  # the Engineer installed an update and asked for a restart
            with self.lock:
                self._spawn()
            self._watch()

    def stop(self):
        """Stops the editor only if ARIS started it."""
        self.stopping = True
        p = self.proc
        if p is None or p.poll() is not None:
            return
        if os.name == "nt":  # the venv's python.exe is a launcher with a child: end the whole tree
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            p.terminate()
        try:
            p.wait(10)
        except Exception:
            p.kill()

    # -- its finished work
    def exports(self):
        """Finished videos in out/, grouped per title, newest first."""
        out = self.home / "out"
        if not out.is_dir():
            return []
        groups = {}
        for f in out.iterdir():
            m = FINAL.match(f.name)
            if m and f.is_file():
                g = groups.setdefault(m["base"], {"base": m["base"], "videos": {}, "updated": 0})
                g["videos"][m["shape"].lower()] = str(f)
                g["updated"] = max(g["updated"], f.stat().st_mtime)
        for base, g in groups.items():
            srt, upload = out / f"{base}.srt", out / f"{base}_upload.txt"
            g["srt"] = str(srt) if srt.is_file() else None
            g["upload"] = str(upload) if upload.is_file() else None
            title = ""
            if g["upload"]:
                title = next((l.strip() for l in upload.read_text(encoding="utf-8", errors="replace").splitlines()
                              if l.strip()), "")
            g["title"] = title or base.replace("-", " ").replace("_", " ")
            cover = next((out / f"{base}_{n}.jpg" for n in ("cover", "thumbnail") if (out / f"{base}_{n}.jpg").is_file()), None)
            g["cover"] = str(cover) if cover else None
        return sorted(groups.values(), key=lambda g: -g["updated"])

    def export(self, base):
        g = next((g for g in self.exports() if g["base"] == base), None)
        if g is None:
            raise ValueError(f"no finished export called {base!r} in the editor's out/ folder")
        return g

    def export_source(self, base):
        """Text to write posts from: the editor's title/description drafts plus what was said."""
        g = self.export(base)
        parts = []
        if g["upload"]:
            parts.append("Editor's title and description drafts:\n" + Path(g["upload"]).read_text(encoding="utf-8", errors="replace").strip())
        if g["srt"]:
            parts.append("What is said in the video:\n" + srt_to_text(Path(g["srt"]).read_text(encoding="utf-8", errors="replace")))
        if not parts:
            raise ValueError(f"{base} has no captions (.srt) or upload notes to write from")
        return "\n\n".join(parts)

    def export_transcript(self, base):
        g = self.export(base)
        if not g["srt"]:
            raise ValueError(f"{base} has no .srt captions, so clips can't be timed")
        return Path(g["srt"]).read_text(encoding="utf-8", errors="replace")

    def best_video(self, base, for_shorts=True):
        """The landscape master cuts best to 9:16 around the middle; fall back to whatever exists."""
        v = self.export(base)["videos"]
        order = ("16x9", "9x16", "4x5") if for_shorts else ("16x9", "4x5", "9x16")
        return next((v[s] for s in order if s in v), None)

    # -- sending it footage
    def send(self, files, timeout=600):
        """Puts files in front of the editor. Running: its upload API (they join the open video).
        Closed: copied into inbox/ for the next Analyse. Returns [(file, where it went)]."""
        live, done = self.running(), []
        for f in map(Path, files):
            if not f.is_file() or f.suffix.lower() not in VIDEO_EXT:
                done.append((str(f), "skipped: not a video file"))
                continue
            if live:
                req = urllib.request.Request(self.url + "/api/upload?name=" + urllib.parse.quote(f.name),
                                             data=f.open("rb"), method="POST",
                                             headers={"Content-Length": str(f.stat().st_size),
                                                      "Content-Type": "application/octet-stream"})
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    done.append((str(f), "editor: " + json.load(r).get("file", f.name)))
            else:
                inbox = self.home / "inbox"
                inbox.mkdir(parents=True, exist_ok=True)
                dest, n = inbox / f.name, 2
                while dest.exists():
                    dest, n = inbox / f"{f.stem} ({n}){f.suffix}", n + 1
                shutil.copy2(f, dest)
                done.append((str(f), f"inbox: {dest.name}"))
        return done

    def view(self):
        return {"installed": self.installed(), "running": self.running(2), "url": self.url, "home": str(self.home),
                "ffmpeg": bool(self.ffmpeg()),
                "exports": [{k: g[k] for k in ("base", "title", "updated")} | {"shapes": sorted(g["videos"]),
                            "has_srt": bool(g["srt"])} for g in self.exports()[:12]]}


def srt_to_text(srt):
    """SRT -> plain sentences (numbers and timings dropped)."""
    lines = [l.strip() for l in srt.splitlines()]
    words = [l for l in lines if l and not l.isdigit() and "-->" not in l]
    return re.sub(r"\s+", " ", " ".join(words)).strip()
