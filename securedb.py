"""User-bound DPAPI protection for sensitive SQLite stores on Windows."""
import ctypes
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

MAGIC = b"ARISDPAPI1\0"
ENTROPY = b"ARIS local database v1"


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def dpapi_seal(data):
    if os.name != "nt":
        raise RuntimeError("persistent ARIS database encryption requires Windows DPAPI")
    source, source_buf = _blob(data)
    entropy, entropy_buf = _blob(ENTROPY)
    output = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(output)):
        raise RuntimeError("Windows DPAPI could not protect an ARIS database")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


def dpapi_open(data):
    if os.name != "nt":
        raise RuntimeError("persistent ARIS database encryption requires Windows DPAPI")
    source, source_buf = _blob(data)
    entropy, entropy_buf = _blob(ENTROPY)
    output = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(output)):
        raise RuntimeError("Windows DPAPI could not unlock an ARIS database for this user")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


def keep_original(path):
    """The first time a plain file is encrypted, the old one is kept beside ARIS, so an older ARIS can still use it."""
    path = Path(path).resolve()
    here = Path(__file__).resolve().parent
    if here not in path.parents:
        return
    copy = here / "backup-before-encryption" / path.relative_to(here)
    if not copy.exists():
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(path.read_bytes())


class ProtectedSQLite:
    """SQLite-compatible persistence that stores only DPAPI ciphertext on disk.

    Existing plaintext databases are imported into memory and rewritten encrypted on the
    first commit. A failed decrypt never falls back to interpreting ciphertext as plaintext.
    """
    _instances = {}
    _instances_lock = threading.RLock()

    def __new__(cls, path, *args, **kwargs):
        if str(path) == ":memory:":
            return super().__new__(cls)
        key = str(Path(path).resolve()).casefold()
        with cls._instances_lock:
            instance = cls._instances.get(key)
            if instance is None or getattr(instance, "_closed", False):
                instance = super().__new__(cls)
                instance._registry_key = key
                cls._instances[key] = instance
            return instance

    def __init__(self, path, seal=dpapi_seal, unseal=dpapi_open):
        if getattr(self, "_initialized", False):
            return
        self.path = Path(path) if str(path) != ":memory:" else None
        self.seal, self.unseal = seal, unseal
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.lock = threading.RLock()
        if self.path and self.path.exists():
            raw = self.path.read_bytes()
            if raw.startswith(MAGIC):
                raw = self.unseal(raw[len(MAGIC):])
            elif not raw.startswith(b"SQLite format 3\0"):
                raise RuntimeError("ARIS database has an unknown format; refusing to open it")
            self.conn.deserialize(raw)
            self.legacy = not self.path.read_bytes().startswith(MAGIC)
        else:
            self.legacy = False
        self._seen = self._stamp()
        self._initialized = True
        if self.legacy:
            keep_original(self.path)
            # Import is an immediate one-way conversion, even if a read-only launch follows.
            self.commit()

    @property
    def row_factory(self):
        return self.conn.row_factory

    @row_factory.setter
    def row_factory(self, factory):
        self.conn.row_factory = factory

    def _stamp(self):
        try:
            st = self.path.stat()
            return st.st_mtime_ns, st.st_size, st.st_ino
        except (OSError, AttributeError):
            return None

    def _refresh(self):
        """The database lives in memory here, so pick up what another ARIS process (a terminal
        command, say) saved since; otherwise the next save would wipe it."""
        if not self.path or self.conn.in_transaction:
            return
        stamp = self._stamp()
        if stamp is None or stamp == self._seen:
            return
        raw = self.path.read_bytes()
        if raw.startswith(MAGIC):
            fresh = sqlite3.connect(":memory:", check_same_thread=False)
            fresh.deserialize(self.unseal(raw[len(MAGIC):]))
            fresh.row_factory = self.conn.row_factory
            self.conn = fresh  # cursors still being read keep the old connection alive
        self._seen = stamp

    def execute(self, *args, **kwargs):
        with self.lock:
            self._refresh()
            return self.conn.execute(*args, **kwargs)

    def executemany(self, *args, **kwargs):
        with self.lock:
            self._refresh()
            return self.conn.executemany(*args, **kwargs)

    def executescript(self, *args, **kwargs):
        with self.lock:
            self._refresh()
            return self.conn.executescript(*args, **kwargs)

    def commit(self):
        with self.lock:
            self.conn.commit()
            if not self.path:
                return
            plain = self.conn.serialize()
            encrypted = MAGIC + self.seal(plain)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=self.path.name + ".", suffix=".tmp", dir=self.path.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(encrypted)
                    stream.flush()
                    os.fsync(stream.fileno())
                for attempt in range(5):
                    try:
                        os.replace(name, self.path)
                        break
                    except PermissionError:
                        if attempt == 4:
                            raise
                        time.sleep(0.05 * (attempt + 1))
                self.legacy = False
                self._seen = self._stamp()
            finally:
                try:
                    os.unlink(name)
                except FileNotFoundError:
                    pass

    def close(self):
        with self.lock:
            if getattr(self, "_closed", False):
                return
            self.conn.close()
            self._closed = True
            if self.path:
                with self._instances_lock:
                    if self._instances.get(self._registry_key) is self:
                        self._instances.pop(self._registry_key, None)


def export(root, out):
    """Readable copies of everything ARIS encrypted, for a backup, another PC or an older ARIS."""
    root, out, done = Path(root), Path(out), []
    for path in sorted([*root.glob("*.db"), root / "secrets.json", *root.glob("code_sessions/*/session.json")]):
        if path.is_file():
            raw = path.read_bytes()
            target = out / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(dpapi_open(raw[len(MAGIC):]) if raw.startswith(MAGIC) else raw)
            done.append(target)
    return done


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 3 or sys.argv[1] != "export":
        raise SystemExit("usage: python securedb.py export FOLDER   (close ARIS first)")
    for saved in export(Path(__file__).resolve().parent, sys.argv[2]):
        print(saved)
    print("These copies are NOT encrypted. Delete them when you are done.")
