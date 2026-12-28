"""Atomic user-bound protection for small JSON state files."""
import json
import os
from pathlib import Path
import tempfile
from securedb import MAGIC, dpapi_open, dpapi_seal, keep_original


def save_json(path, value, seal=dpapi_seal):
    path = Path(path)
    raw = MAGIC + seal(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        try:
            os.unlink(temp)
        except FileNotFoundError:
            pass


def load_json(path, unseal=dpapi_open, default=None, migrate=True, seal=dpapi_seal):
    path = Path(path)
    raw = path.read_bytes()
    if raw.startswith(MAGIC):
        raw = unseal(raw[len(MAGIC):])
        return json.loads(raw.decode("utf-8"))
    value = json.loads(raw.decode("utf-8"))
    if migrate:
        keep_original(path)
        save_json(path, value, seal)
    return value
