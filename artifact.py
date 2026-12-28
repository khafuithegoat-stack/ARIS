"""Verify and safely unpack the pinned llama.cpp release asset."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import zipfile


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path, expected):
    expected = str(expected).lower().removeprefix("sha256:")
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        raise ValueError("expected digest must be a SHA-256 hex value")
    actual = sha256(path)
    if actual != expected:
        raise ValueError("downloaded artifact SHA-256 did not match the pinned digest")
    return actual


def safe_extract(path, destination, expected):
    verify(path, expected)
    destination = Path(destination).resolve()
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("downloaded archive failed its CRC check")
        for member in archive.infolist():
            name = member.filename.replace("\\", "/")
            p = PurePosixPath(name)
            mode = member.external_attr >> 16
            target = (destination / Path(*p.parts)).resolve()
            if p.is_absolute() or (p.parts and ":" in p.parts[0]) or ".." in p.parts or target != destination and destination not in target.parents:
                raise ValueError("archive contains a path outside the install folder")
            if stat.S_ISLNK(mode):
                raise ValueError("archive contains a symbolic link")
        archive.extractall(destination)
    if not any(destination.rglob("llama-server.exe")):
        raise ValueError("verified archive did not contain llama-server.exe")


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "extract":
        raise SystemExit("usage: artifact.py extract ARCHIVE DESTINATION SHA256")
    safe_extract(sys.argv[2], sys.argv[3], sys.argv[4])
