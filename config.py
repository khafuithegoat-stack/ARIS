"""Validated, centralized loading for the root ARIS JSON configuration."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit


def load(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"ARIS configuration could not be read: {exc}") from None
    if not isinstance(value, dict):
        raise RuntimeError("ARIS config.json must contain an object")
    for key in ("base_url", "models", "roles", "max_tasks", "max_steps", "timeout_s", "ui_port"):
        if key not in value:
            raise RuntimeError(f"ARIS config.json is missing required setting: {key}")
    if not isinstance(value["base_url"], str):
        raise RuntimeError("base_url must be a URL string")
    url = urlsplit(value["base_url"])
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise RuntimeError("base_url must be an HTTP(S) URL without embedded credentials")
    if not isinstance(value["models"], dict) or not value["models"] or not all(isinstance(k, str) and isinstance(v, str) for k, v in value["models"].items()):
        raise RuntimeError("models must map role names to model names")
    if not isinstance(value["roles"], dict) or not value["roles"] or not all(isinstance(k, str) and isinstance(v, str) for k, v in value["roles"].items()):
        raise RuntimeError("roles must map role names to prompt strings")
    for key, low, high in (("max_tasks", 1, 8), ("max_steps", 1, 100), ("timeout_s", 10, 3600), ("ui_port", 1024, 65535)):
        if isinstance(value[key], bool) or not isinstance(value[key], int) or not low <= value[key] <= high:
            raise RuntimeError(f"{key} must be an integer from {low} through {high}")
    if "cloud" in value and not isinstance(value["cloud"], dict):
        raise RuntimeError("cloud must be an object")
    value["base_url"] = os.environ.get("ARIS_BASE_URL", value["base_url"]).rstrip("/")
    url = urlsplit(value["base_url"])
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password:
        raise RuntimeError("ARIS_BASE_URL must be an HTTP(S) URL without embedded credentials")
    value["api_key"] = os.environ.get("ARIS_API_KEY", value.get("api_key", ""))
    return value
