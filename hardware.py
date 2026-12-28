"""Small, timeout-bounded GPU probe used for prompt and local model offload decisions."""
import os
import subprocess
from functools import lru_cache
from pathlib import Path


def detect(run=subprocess.run):
    try:
        p = run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3, check=False, creationflags=0x08000000 if os.name == "nt" else 0)
        if p.returncode == 0:
            rows = []
            for line in p.stdout.splitlines():
                fields = [x.strip() for x in line.split(",")]
                if len(fields) == 3 and fields[1].isdigit() and fields[2].isdigit():
                    rows.append({"name": fields[0], "total_mib": int(fields[1]), "free_mib": int(fields[2]), "backend": "cuda"})
            if rows:
                return rows
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return []


def offload_args(model_path, devices):
    if not devices:
        return []
    try:
        size_mib = (Path(model_path).stat().st_size + 1024 * 1024 - 1) // (1024 * 1024)
    except OSError:
        return []
    if sum(d["free_mib"] for d in devices) < size_mib + 1024:
        return []
    return ["-ngl", "99"]


@lru_cache(maxsize=4)
def server_help(exe):
    """What this copy of llama-server can do. An option it doesn't know would stop it from starting."""
    try:
        p = subprocess.run([exe, "--help"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        return (p.stdout + p.stderr).decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""


def lean_args(cmd, minutes, cache_mb=None, help_text=None):
    """Options that keep llama-server small: sleep after `minutes` without work (it wakes by itself), and keep
    fewer old prompts (it may use 8 GB for those by default). Whatever is already in cmd wins."""
    known, out = server_help(cmd[0]) if help_text is None else help_text, []
    for flag, value in (("--sleep-idle-seconds", int(minutes * 60) or None), ("--cache-ram", cache_mb)):
        if value and flag in known and flag not in cmd and not (flag == "--cache-ram" and "-cram" in cmd):
            out += [flag, str(value)]
    return out


def summary(devices):
    if not devices:
        return "GPU probe found no NVIDIA GPU; local inference will use the configured backend without automatic CUDA offload."
    return "GPU detected: " + ", ".join(f"{d['name']} ({d['free_mib']} MiB free VRAM)" for d in devices)
