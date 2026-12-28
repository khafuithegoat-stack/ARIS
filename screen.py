"""ARIS screen and input: see the Windows screen, move and click the mouse, type, press keys, open apps,
list and focus windows. Stdlib + ctypes only (no pyautogui, no downloads).

This module only does what it is told. Whether it may (permissions.py), and what to do next (the operator),
live elsewhere. Screenshots are scaled down at capture (GDI HALFTONE), so a 1080p screen costs one fast copy,
and clicks given in screenshot pixels are mapped back to real screen pixels.
"""
import ctypes
import json
import os
import re
import struct
import subprocess
import sys
import time
import zlib
from ctypes import wintypes
from pathlib import Path

WIN = sys.platform == "win32"

# --------------------------------------------------------------- PNG (stdlib)
def png_bytes(rgb, w, h):
    """RGB bytes (w*h*3, rows top to bottom) -> PNG file bytes."""
    stride = w * 3
    raw = b"".join(b"\x00" + bytes(rgb[y * stride:(y + 1) * stride]) for y in range(h))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def bgra_to_rgb(bgra, w, h):
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    return rgb


def draw_grid(rgb, w, h, every=100, colour=(255, 0, 255)):
    """Faint lines every `every` pixels: vision models place clicks better with a ruler to read."""
    px = bytes(colour)
    for y in range(every, h, every):
        start = y * w * 3
        row = rgb[start:start + w * 3]
        row[0::6], row[1::6], row[2::6] = px[0:1] * len(row[0::6]), px[1:2] * len(row[1::6]), px[2:3] * len(row[2::6])
        rgb[start:start + w * 3] = row
    for x in range(every, w, every):
        for y in range(0, h, 2):
            i = (y * w + x) * 3
            rgb[i:i + 3] = px
    return rgb


# --------------------------------------------------------------- keys
VK = {"backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "shift": 0x10, "ctrl": 0x11, "control": 0x11,
      "alt": 0x12, "pause": 0x13, "capslock": 0x14, "esc": 0x1B, "escape": 0x1B, "space": 0x20, "pageup": 0x21,
      "pagedown": 0x22, "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
      "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E, "del": 0x2E, "win": 0x5B, "windows": 0x5B, "menu": 0x5D,
      "plus": 0xBB, "comma": 0xBC, "minus": 0xBD, "period": 0xBE}
MEDIA = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF}
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D}


def parse_keys(combo):
    """'ctrl+shift+t' -> [0x11, 0x10, 0x54]. Raises ValueError on an unknown key."""
    names = [k.strip().lower() for k in re.split(r"\s*\+\s*", str(combo).strip()) if k.strip()]
    if not names:
        raise ValueError("no keys given")
    out = []
    for n in names:
        if n not in VK:
            raise ValueError(f"unknown key {n!r}")
        out.append(VK[n])
    return out


# --------------------------------------------------------------- apps (Start menu)
def start_menu_dirs():
    return [Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
            Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft/Windows/Start Menu/Programs"]


BUILTIN = {"notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe", "paint": "mspaint.exe",
           "file explorer": "explorer.exe", "explorer": "explorer.exe", "settings": "ms-settings:",
           "task manager": "taskmgr.exe", "command prompt": "cmd.exe", "powershell": "powershell.exe",
           "snipping tool": "ms-screenclip:", "wordpad": "write.exe"}


ALIASES = {"chrome": "google chrome", "edge": "microsoft edge", "vs code": "visual studio code", "vscode": "visual studio code",
           "file manager": "file explorer", "files": "file explorer", "terminal": "windows terminal"}
_store_apps = None


def store_apps():
    """Apps installed from the Microsoft Store have no shortcut file; Windows lists them itself. [(name, id)]"""
    global _store_apps
    if _store_apps is None:
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)"],
                               capture_output=True, timeout=20, creationflags=0x08000000)
            _store_apps = [(a["Name"], a["AppID"]) for a in json.loads(r.stdout.decode("utf-8-sig"))]
        except Exception:
            return []  # try again next time
    return _store_apps


def find_app(name, dirs=None):
    """App name -> (label, what to open). An exact name wins, then starts-with, then contains; never an uninstaller."""
    q = re.sub(r"\s+", " ", str(name).strip().lower()).removesuffix(".exe")
    if not q:
        raise ValueError("which app?")

    def best(pairs, want, worst=2):
        def rank(s):
            s = s.lower()
            return 9 if "uninstall" in s else 0 if s == want else 1 if s.startswith(want) else 2 if want in s else 9
        hits = sorted((p for p in pairs if rank(p[0]) <= worst), key=lambda p: (rank(p[0]), len(p[0])))
        return hits[0] if hits else None
    found = []
    for d in dirs or start_menu_dirs():
        if d.is_dir():
            found += [(p.stem, str(p)) for p in d.rglob("*") if p.suffix.lower() in (".lnk", ".url", ".appref-ms")]
    hit = best(found, ALIASES.get(q, q), 0) or best(found, q, 0)
    if hit:
        return hit
    if q in BUILTIN:
        return q, BUILTIN[q]
    store = [] if dirs else [(n, "shell:AppsFolder\\" + i) for n, i in store_apps()]
    hit = best(store, q, 0) or best(found, q) or best(store, q)
    if hit:
        return hit
    raise ValueError(f"no app called {name!r} in the Start menu")


# --------------------------------------------------------------- Windows plumbing
if WIN:
    user32, gdi32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32"), ctypes.WinDLL("kernel32")
    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    H = ctypes.c_void_p
    for fn, args, res in [
            (user32.GetDC, [H], H), (user32.ReleaseDC, [H, H], ctypes.c_int),
            (gdi32.CreateCompatibleDC, [H], H), (gdi32.CreateCompatibleBitmap, [H, ctypes.c_int, ctypes.c_int], H),
            (gdi32.SelectObject, [H, H], H), (gdi32.DeleteObject, [H], wintypes.BOOL), (gdi32.DeleteDC, [H], wintypes.BOOL),
            (gdi32.SetStretchBltMode, [H, ctypes.c_int], ctypes.c_int),
            (gdi32.StretchBlt, [H] + [ctypes.c_int] * 4 + [H] + [ctypes.c_int] * 4 + [wintypes.DWORD], wintypes.BOOL),
            (gdi32.GetDIBits, [H, H, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT], ctypes.c_int),
            (user32.SendInput, [wintypes.UINT, ctypes.c_void_p, ctypes.c_int], wintypes.UINT),
            (user32.SetCursorPos, [ctypes.c_int, ctypes.c_int], wintypes.BOOL),
            (user32.GetForegroundWindow, [], H), (user32.SetForegroundWindow, [H], wintypes.BOOL),
            (user32.ShowWindow, [H, ctypes.c_int], wintypes.BOOL), (user32.IsIconic, [H], wintypes.BOOL),
            (user32.IsWindowVisible, [H], wintypes.BOOL), (user32.GetWindowTextLengthW, [H], ctypes.c_int),
            (user32.GetWindowTextW, [H, ctypes.c_wchar_p, ctypes.c_int], ctypes.c_int),
            (user32.GetWindowThreadProcessId, [H, ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
            (kernel32.OpenProcess, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], H),
            (kernel32.CloseHandle, [H], wintypes.BOOL),
            (kernel32.QueryFullProcessImageNameW, [H, wintypes.DWORD, ctypes.c_wchar_p, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL)]:
        fn.argtypes, fn.restype = args, res
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, H, H)
    user32.EnumWindows.argtypes, user32.EnumWindows.restype = [WNDENUMPROC, H], wintypes.BOOL


class TakenOver(Exception):
    """The owner moved the mouse while ARIS was working: hand control back at once."""

    def __str__(self):
        return "You moved the mouse, so ARIS stopped and gave you back control."


_dpi_done = False


def dpi_aware():
    """Real pixels, not scaled ones, so clicks land where the screenshot shows."""
    global _dpi_done
    if WIN and not _dpi_done:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        _dpi_done = True


class Screen:
    """The real Windows screen. The operator only talks to this interface, so tests use a fake one."""

    def __init__(self, max_width=1280):
        if not WIN:
            raise RuntimeError("computer control works on Windows only")
        dpi_aware()
        self.max_width, self.scale, self.last = max_width, 1.0, None

    def size(self):
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)

    def shot(self, path=None, grid=0):
        """Screenshot of the main screen -> (png bytes, width, height). Coordinates the model sees are these.
        grid: draw faint guide lines every `grid` pixels (0 = none)."""
        sw, sh = self.size()
        self.scale = max(1.0, sw / self.max_width)
        w, h = int(sw / self.scale), int(sh / self.scale)
        rgb = self._grab(0, 0, sw, sh, w, h)
        if grid:
            draw_grid(rgb, w, h, grid)
        png = png_bytes(rgb, w, h)
        if path:
            Path(path).write_bytes(png)
        return png, w, h

    def zoom(self, x1, y1, x2, y2, max_w=1280, max_h=800, most=3.0):
        """A close-up of part of the last screenshot (its coordinates), magnified up to `most` times,
        so small text can be read. Returns (png, width, height)."""
        (ax, ay), (bx, by) = self.real(min(x1, x2), min(y1, y2)), self.real(max(x1, x2), max(y1, y2))
        rw, rh = max(bx - ax, 16), max(by - ay, 16)
        k = min(max_w / rw, max_h / rh, most)
        w, h = max(int(rw * k), 16), max(int(rh * k), 16)
        rgb = self._grab(ax, ay, rw, rh, w, h)
        return png_bytes(rgb, w, h), w, h

    def still(self, max_s=4.0, every=0.25):
        """Wait until the screen stops changing (a page finished loading, an animation ended), up to max_s."""
        sw, sh = self.size()
        end, last = time.time() + max_s, None
        while time.time() < end:
            now = zlib.crc32(bytes(self._grab(0, 0, sw, sh, 160, 90)))
            if now == last:
                return True
            last = now
            time.sleep(every)
        return False

    # -- the owner taking over
    def cursor(self):
        p = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def mark(self):
        """Remember where the mouse is now: if it ends up somewhere else, the owner moved it."""
        self.last = self.cursor()

    def taken_over(self, slack=25):
        """True if the owner moved the mouse since ARIS last placed it."""
        last = getattr(self, "last", None)
        if last is None:
            return False
        x, y = self.cursor()
        return abs(x - last[0]) > slack or abs(y - last[1]) > slack

    def _grab(self, sx, sy, sw, sh, w, h):
        """Copy the screen rectangle (sx, sy, sw, sh) scaled to w x h -> RGB bytes."""
        screen = user32.GetDC(None)
        mem = gdi32.CreateCompatibleDC(screen)
        bmp = gdi32.CreateCompatibleBitmap(screen, w, h)
        old = gdi32.SelectObject(mem, bmp)
        try:
            gdi32.SetStretchBltMode(mem, 4)  # HALFTONE: a clean downscale
            if not gdi32.StretchBlt(mem, 0, 0, w, h, screen, sx, sy, sw, sh, 0x00CC0020 | 0x40000000):  # SRCCOPY | CAPTUREBLT
                raise OSError("couldn't copy the screen")
            bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
            buf = ctypes.create_string_buffer(w * h * 4)
            if gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bmi), 0) != h:
                raise OSError("couldn't read the screen")
        finally:
            gdi32.SelectObject(mem, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem)
            user32.ReleaseDC(None, screen)
        return bgra_to_rgb(buf.raw, w, h)

    def real(self, x, y):
        """Screenshot pixels -> screen pixels (clamped to the screen)."""
        sw, sh = self.size()
        return min(max(int(round(x * self.scale)), 0), sw - 1), min(max(int(round(y * self.scale)), 0), sh - 1)

    # -- input
    @staticmethod
    def _send(*inputs):
        arr = (INPUT * len(inputs))(*inputs)
        if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
            raise OSError("Windows blocked the input (an app running as administrator may be in front)")

    @staticmethod
    def _mouse(flags, data=0):
        i = INPUT(type=0)
        i.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0)
        return i

    @staticmethod
    def _key(vk=0, scan=0, flags=0):
        if vk in EXTENDED:
            flags |= 0x0001
        i = INPUT(type=1)
        i.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
        return i

    def move(self, x, y):
        if self.taken_over():
            raise TakenOver()
        p = self.real(x, y)
        user32.SetCursorPos(*p)
        self.last = self.cursor()

    def click(self, x, y, button="left", double=False):
        self.move(x, y)
        down, up = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}[button]
        for _ in range(2 if double else 1):
            self._send(self._mouse(down), self._mouse(up))
            time.sleep(0.05)

    def drag(self, x1, y1, x2, y2):
        self.move(x1, y1)
        self._send(self._mouse(0x0002))
        try:
            steps = 12
            for i in range(1, steps + 1):
                self.move(x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps)
                time.sleep(0.02)
        finally:
            self._send(self._mouse(0x0004))  # never leave the button held down

    def scroll(self, x, y, clicks):
        """clicks > 0 scrolls up, < 0 down."""
        self.move(x, y)
        self._send(self._mouse(0x0800, int(clicks) * 120))

    def type(self, text):
        for line_no, line in enumerate(str(text).split("\n")):
            if line_no:
                self.keys("enter")
            units = line.encode("utf-16-le")
            for i in range(0, len(units), 2):
                if i % 32 == 0 and self.taken_over():
                    raise TakenOver()
                code = int.from_bytes(units[i:i + 2], "little")
                self._send(self._key(0, code, 0x0004), self._key(0, code, 0x0004 | 0x0002))
                time.sleep(0.004)

    def keys(self, combo):
        vks = parse_keys(combo)
        if self.taken_over():
            raise TakenOver()
        self._send(*[self._key(v) for v in vks], *[self._key(v, 0, 0x0002) for v in reversed(vks)])

    # -- apps and windows
    @staticmethod
    def open_url(url):
        if not re.match(r"https?://", str(url)):
            raise ValueError("only http(s) addresses can be opened")
        os.startfile(str(url))  # the default browser, with the owner's own sign-ins

    @staticmethod
    def launch(target):
        """Open something find_app() returned."""
        os.startfile(target)

    def open_app(self, name):
        label, target = find_app(name)
        self.launch(target)
        return label

    def windows(self):
        out = []

        def each(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    out.append({"hwnd": hwnd, "title": buf.value, "app": self.app_of(hwnd)})
            return True
        user32.EnumWindows(WNDENUMPROC(each), None)
        return [w for w in out if w["title"] not in ("Program Manager",)]

    @staticmethod
    def app_of(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf, n = ctypes.create_unicode_buffer(512), wintypes.DWORD(512)
            return Path(buf.value).stem.lower() if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
        finally:
            kernel32.CloseHandle(h)

    def front_app(self):
        hwnd = user32.GetForegroundWindow()
        return self.app_of(hwnd) if hwnd else ""

    def front(self):
        """The window in front: {"hwnd", "title", "app"} (hwnd None if there is none)."""
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return {"hwnd": None, "title": "", "app": ""}
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        return {"hwnd": hwnd, "title": buf.value, "app": self.app_of(hwnd)}

    def bring(self, hwnd):
        """Bring exactly this window to the front. True only if it really got there."""
        if user32.GetForegroundWindow() != hwnd:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            self._send(self._key(0x12), self._key(0x12, 0, 0x0002))  # Alt tap lets a background app take focus
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.3)
        return user32.GetForegroundWindow() == hwnd

    @staticmethod
    def minimized(hwnd):
        return bool(user32.IsIconic(hwnd))

    def media(self, command):
        vk = MEDIA[command]
        self._send(self._key(vk), self._key(vk, 0, 0x0002))

    @staticmethod
    def open_note(path):
        subprocess.Popen(["notepad.exe", str(path)])

    def focus(self, title):
        """Bring the first window whose title contains `title` to the front. Returns its title."""
        q = str(title).lower()
        for w in self.windows():
            if q in w["title"].lower():
                if user32.IsIconic(w["hwnd"]):
                    user32.ShowWindow(w["hwnd"], 9)  # SW_RESTORE
                self._send(self._key(0x12), self._key(0x12, 0, 0x0002))  # Alt tap lets a background app take focus
                user32.SetForegroundWindow(w["hwnd"])
                return w["title"]
        raise ValueError(f"no open window matches {title!r}")
