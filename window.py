"""Opens ARIS in its own window, with no tabs or address bar. Chrome first, then Edge, else a normal browser tab.
It uses the same Chrome profile as before, so colours and other settings carry over."""
import hashlib
import os
import shutil
import subprocess
import webbrowser
from pathlib import Path


def browser():
    """The path of Chrome or Edge, or None."""
    if os.name != "nt":
        return shutil.which("google-chrome") or shutil.which("chromium")
    import winreg
    for name in ("chrome.exe", "msedge.exe"):
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                path = winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}").strip('"')
                if os.path.isfile(path):
                    return path
            except OSError:
                pass
    return None


def installed(exe, url):
    """(Chrome profile, app id) when ARIS was installed from its page, which gives it its own top bar. Else None."""
    base = os.environ.get("LOCALAPPDATA", "")
    data = Path(base) / ("Microsoft/Edge" if "edge" in exe.lower() else "Google/Chrome") / "User Data"
    app = "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(hashlib.sha256((url.rstrip("/") + "/").encode()).digest()).hexdigest()[:32])
    for d in sorted(data.glob("*/Web Applications/Manifest Resources/" + app), key=lambda p: -p.stat().st_mtime):
        return d.parents[2].name, app


def open_window(url):
    try:
        exe = browser()
        if exe:
            own = installed(exe, url)
            subprocess.Popen([exe] + ([f"--profile-directory={own[0]}", f"--app-id={own[1]}"] if own else [f"--app={url}"]), close_fds=True)
            return
    except OSError:
        pass
    webbrowser.open(url)
