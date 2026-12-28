"""Makes the Copilot key open ARIS. Turn on: "Copilot key on.bat". Turn off: "Copilot key off.bat".

The key sends Win+Shift+F23. This waits for exactly that, swallows it so Copilot stays closed, and opens ARIS.
It ignores every other key and never records or stores what is typed.
"""
import ctypes, json, os, socket, subprocess, sys, threading, time
from ctypes import wintypes as w

HERE = os.path.dirname(os.path.abspath(__file__))
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "ARIS Copilot key"
MUTEX, STOP = "ARIS_CopilotKey_Running", "ARIS_CopilotKey_Stop"
F23, LWIN, RWIN, SHIFT = 0x86, 0x5B, 0x5C, 0x10

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


class KEY(ctypes.Structure):
    _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


def sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args


sig(u32.SetWindowsHookExW, w.HHOOK, ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD)
sig(u32.CallNextHookEx, LRESULT, w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM)
sig(u32.GetMessageW, ctypes.c_int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
sig(u32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
sig(u32.keybd_event, None, w.BYTE, w.BYTE, w.DWORD, ctypes.c_size_t)
sig(u32.EnumWindows, w.BOOL, ENUMPROC, w.LPARAM)
sig(u32.IsWindowVisible, w.BOOL, w.HWND)
sig(u32.IsIconic, w.BOOL, w.HWND)
sig(u32.ShowWindow, w.BOOL, w.HWND, ctypes.c_int)
sig(u32.SetForegroundWindow, w.BOOL, w.HWND)
sig(u32.GetWindowTextW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
sig(u32.GetClassNameW, ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
sig(k32.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
sig(k32.CreateMutexW, w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
sig(k32.OpenMutexW, w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
sig(k32.CreateEventW, w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
sig(k32.OpenEventW, w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
sig(k32.SetEvent, w.BOOL, w.HANDLE)
sig(k32.WaitForSingleObject, w.DWORD, w.HANDLE, w.DWORD)
sig(k32.CloseHandle, w.BOOL, w.HANDLE)


def log(msg):
    path = os.path.join(HERE, "copilot_key.log")
    mode = "w" if os.path.exists(path) and os.path.getsize(path) > 50_000 else "a"
    with open(path, mode, encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def exe(name):
    p = os.path.join(sys.base_prefix, name)
    return p if os.path.exists(p) else sys.executable


def port():
    try:
        with open(os.path.join(HERE, "config.json"), encoding="utf-8-sig") as f:
            return int(json.load(f).get("ui_port", 8765))
    except (OSError, ValueError):
        return 8765


def aris_window():
    """ARIS's own window, so a second press brings it back instead of opening another."""
    found = []

    def look(h, _):
        if u32.IsWindowVisible(h):
            t, c = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(100)
            u32.GetWindowTextW(h, t, 300)
            u32.GetClassNameW(h, c, 100)
            if t.value == "ARIS" and c.value in ("Chrome_WidgetWin_1", "MozillaWindowClass"):
                found.append(h)
        return True

    u32.EnumWindows(ENUMPROC(look), 0)
    return found[0] if found else None


starting = None
busy = threading.Lock()


def open_aris():
    global starting
    if not busy.acquire(blocking=False):
        return
    try:
        p = port()
        try:
            socket.create_connection(("127.0.0.1", p), 0.5).close()
            running = True
        except OSError:
            running = False
        if not running:
            if starting and starting.poll() is None:
                return  # already on its way
            starting = subprocess.Popen([exe("pythonw.exe"), os.path.join(HERE, "hive.py")], cwd=HERE)
            log("key pressed: starting ARIS")
            return
        h = aris_window()
        if h:
            if u32.IsIconic(h):
                u32.ShowWindow(h, 9)
            if u32.SetForegroundWindow(h):
                log("key pressed: brought ARIS to the front")
                return
        from window import open_window
        open_window(f"http://localhost:{p}")
        log("key pressed: opened ARIS")
    except Exception as e:
        log(f"could not open ARIS: {e!r}")
    finally:
        busy.release()


def listen():
    k32.CreateMutexW(None, False, MUTEX)
    if ctypes.get_last_error() == 183:  # already running
        return
    stop = k32.CreateEventW(None, True, False, STOP)
    held = False

    def on_key(code, msg, ptr):
        nonlocal held
        if code == 0:
            k = ctypes.cast(ptr, ctypes.POINTER(KEY)).contents
            if k.vk == F23:
                down = msg in (0x100, 0x104)
                if not down and held:
                    held = False
                    return 1
                if down and held:
                    return 1
                win = (u32.GetAsyncKeyState(LWIN) | u32.GetAsyncKeyState(RWIN)) & 0x8000
                if down and win and u32.GetAsyncKeyState(SHIFT) & 0x8000:
                    held = True
                    u32.keybd_event(0xE8, 0, 0, 0)  # unused key: stops the Start menu opening when Win is let go
                    u32.keybd_event(0xE8, 0, 2, 0)
                    threading.Thread(target=open_aris, daemon=True).start()
                    return 1
        return u32.CallNextHookEx(None, code, msg, ptr)

    proc = HOOKPROC(on_key)
    if not u32.SetWindowsHookExW(13, proc, k32.GetModuleHandleW(None), 0):
        log(f"could not listen for the key (error {ctypes.get_last_error()})")
        return

    def wait_stop():
        k32.WaitForSingleObject(stop, 0xFFFFFFFF)
        log("turned off")
        os._exit(0)

    threading.Thread(target=wait_stop, daemon=True).start()
    log("listening")
    m = w.MSG()
    while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        pass


def running():
    h = k32.OpenMutexW(0x100000, False, MUTEX)
    if h:
        k32.CloseHandle(h)
    return bool(h)


def turn_off():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_NAME)
    except FileNotFoundError:
        pass
    h = k32.OpenEventW(2, False, STOP)
    if h:
        k32.SetEvent(h)
        k32.CloseHandle(h)
    for _ in range(20):
        if not running():
            return True
        time.sleep(0.1)
    return False


def turn_on():
    import winreg
    turn_off()  # so a newer version of this file replaces the running one
    cmd = [exe("pythonw.exe"), os.path.abspath(__file__)]
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
    subprocess.Popen(cmd, cwd=HERE, creationflags=0x8 | 0x200, close_fds=True)
    for _ in range(50):
        if running():
            return True
        time.sleep(0.1)
    return False


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--on":
        print("\n  The Copilot key now opens ARIS. Press it to try.\n" if turn_on()
              else "\n  It did not start. Send Claude copilot_key.log from the ARIS folder.\n")
    elif arg == "--off":
        print("\n  The Copilot key is back to normal.\n" if turn_off() else "\n  It is still running. Restart the PC to finish.\n")
    else:
        listen()
