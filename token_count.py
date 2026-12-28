"""Conservative, dependency-free context token estimates for mixed local/cloud models."""
import math
import re


def estimate_tokens(value):
    """Estimate tokens without a model tokenizer; never use the old flat chars/3 divisor.

    ASCII text is counted in short lexical chunks; CJK and other non-ASCII bytes are
    counted more conservatively. This estimate is intentionally an upper-bound bias
    for context admission, not a claim to reproduce a provider's hidden tokenizer.
    """
    if isinstance(value, (dict, list, tuple)):
        value = __import__("json").dumps(value, ensure_ascii=False, separators=(",", ":"))
    text = str(value or "")
    if not text:
        return 0
    ascii_text = text.encode("utf-8", "replace").decode("ascii", "replace")
    words = re.findall(r"[A-Za-z0-9_]+|[^\w\s]|\s+", text, re.UNICODE)
    chunks = 0
    for part in words:
        if part.isspace():
            continue
        if part.isascii() and part.isalnum() or part.isascii() and "_" in part:
            chunks += max(1, math.ceil(len(part) / 4))
        else:
            chunks += max(1, len(part.encode("utf-8", "replace")))
    return max(chunks, math.ceil(len(ascii_text) / 4))


def estimate_messages(messages):
    """Count message content plus structural overhead and function/tool payloads."""
    total = 2
    for message in messages:
        total += 4
        total += estimate_tokens(message.get("role", ""))
        total += estimate_tokens(message.get("content", ""))
        if message.get("name"):
            total += estimate_tokens(message["name"])
        if message.get("tool_calls"):
            total += estimate_tokens(message["tool_calls"])
    return total
