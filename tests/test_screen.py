"""screen.py: PNG encoding, keys, app lookup, and a read-only screenshot. Never moves the mouse or types."""
import ctypes
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import screen  # noqa: E402


def read_png(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, size = 8, b"", None
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + n]
        assert struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0] == zlib.crc32(kind + body) & 0xFFFFFFFF
        if kind == b"IHDR":
            size = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    return size, zlib.decompress(idat)


class PngTests(unittest.TestCase):
    def test_round_trip(self):
        w, h = 3, 2
        bgra = bytes([0, 0, 255, 0, 0, 255, 0, 0, 255, 0, 0, 0] + [10, 20, 30, 0] * 3)  # red, green, blue / grey
        rgb = screen.bgra_to_rgb(bgra, w, h)
        self.assertEqual(bytes(rgb[:9]), bytes([255, 0, 0, 0, 255, 0, 0, 0, 255]))
        size, raw = read_png(screen.png_bytes(rgb, w, h))
        self.assertEqual(size, (3, 2))
        self.assertEqual(raw, b"\x00" + bytes(rgb[:9]) + b"\x00" + bytes(rgb[9:]))


class KeyTests(unittest.TestCase):
    def test_combos(self):
        self.assertEqual(screen.parse_keys("ctrl+shift+t"), [0x11, 0x10, 0x54])
        self.assertEqual(screen.parse_keys(" Enter "), [0x0D])
        self.assertEqual(screen.parse_keys("alt + f4"), [0x12, 0x73])
        for bad in ("", "ctrl+banana", "+"):
            with self.assertRaises(ValueError):
                screen.parse_keys(bad)


class AppTests(unittest.TestCase):
    def test_start_menu_lookup(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "Accessories").mkdir()
            for name in ("Google Chrome.lnk", "Chrome Remote Desktop.lnk", "Accessories/Notepad++.lnk", "readme.txt",
                         "Uninstall Zoom.lnk", "Zoom Workplace.lnk"):
                (root / name).write_bytes(b"")
            self.assertEqual(screen.find_app("google chrome", [root])[0], "Google Chrome")
            self.assertEqual(screen.find_app("Chrome", [root])[0], "Google Chrome")  # what people mean by "Chrome"
            self.assertEqual(screen.find_app("notepad", [root]), ("notepad", "notepad.exe"))  # not Notepad++
            self.assertEqual(screen.find_app("zoom", [root])[0], "Zoom Workplace")
            with self.assertRaises(ValueError):
                screen.find_app("uninstall zoom", [root])  # never an uninstaller
            self.assertEqual(screen.find_app("notepad++", [root])[0], "Notepad++")
            self.assertEqual(screen.find_app("calculator", [root]), ("calculator", "calc.exe"))
            with self.assertRaises(ValueError):
                screen.find_app("no such app", [root])
            with self.assertRaises(ValueError):
                screen.find_app("  ", [root])


@unittest.skipUnless(screen.WIN, "Windows only")
class WindowsTests(unittest.TestCase):
    def test_input_struct_matches_windows(self):
        self.assertEqual(ctypes.sizeof(screen.INPUT), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)

    def test_screenshot_is_a_valid_scaled_png(self):  # read-only: copies pixels, sends no input
        s = screen.Screen(max_width=640)
        try:
            png, w, h = s.shot()
        except OSError as e:
            self.skipTest(f"no desktop to capture here: {e}")
        size, raw = read_png(png)
        self.assertEqual(size, (w, h))
        self.assertLessEqual(w, 640)
        self.assertEqual(len(raw), h * (1 + 3 * w))
        sw, sh = s.size()
        self.assertEqual(s.real(w, h), (sw - 1, sh - 1))  # clamped to the screen
        self.assertEqual(s.real(-5, -5), (0, 0))

    def test_zoom_still_and_cursor_read_only(self):  # copies pixels and reads the cursor; sends no input
        s = screen.Screen(max_width=640)
        try:
            s.shot()
            png, w, h = s.zoom(0, 0, 100, 50)
        except OSError as e:
            self.skipTest(f"no desktop to capture here: {e}")
        size, raw = read_png(png)
        self.assertEqual(size, (w, h))
        self.assertLessEqual(w / h, 2.2)  # keeps the box's shape (2:1)
        self.assertGreater(w, 100)  # magnified
        self.assertIsInstance(s.still(max_s=0.6, every=0.2), bool)
        self.assertFalse(s.taken_over())  # nothing marked yet
        s.mark()
        x, y = s.cursor()
        s.last = (x + 500, y + 500)  # pretend ARIS left the mouse far away
        self.assertTrue(s.taken_over())

    def test_windows_and_front_app_read_only(self):
        s = screen.Screen()
        self.assertIsInstance(s.windows(), list)
        self.assertIsInstance(s.front_app(), str)


if __name__ == "__main__":
    unittest.main()
