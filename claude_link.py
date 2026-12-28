"""Claude (the Anthropic API) for ARIS, paid from the owner's credits.

Turns ARIS's usual chat format into Anthropic's and streams the answer back in the usual format, so the rest of ARIS can't
tell the difference. The key is read from the Windows user setting CLAUDE_EDITOR_API_KEY, the one the AI video editor
already uses, and is never written anywhere. Every call's cost is added to the video editor's own spending file, so both
apps stop at the same safety line, and ARIS also has a limit per day."""
import json
import os
import threading
import time
from pathlib import Path

VERSION = "2023-06-01"
# $ per million tokens: input, output, cache read. A cache write costs 1.25x input.
PRICES = {"opus": (4.0, 20.0, 0.20), "sonnet": (2.0, 10.0, 0.10), "haiku": (0.10, 0.50, 0.01)}
lock = threading.Lock()


def price(model):
    return next((p for k, p in PRICES.items() if k in model), (8.0, 40.0, 0.80))


def cost(model, u):
    i, o, r = price(model)
    g = lambda k: float(u.get(k) or 0)
    return (g("input_tokens") * i + g("output_tokens") * o + g("cache_read_input_tokens") * r + g("cache_creation_input_tokens") * i * 1.25) / 1e6


class Purse:
    """What Claude has cost: in all (shared with the video editor) and today in ARIS."""

    def __init__(self, shared, own, stop_at=24.0, per_day=1.0):
        self.shared, self.own, self.stop_at, self.per_day = shared and Path(shared), Path(own), float(stop_at), float(per_day)

    @staticmethod
    def load(p):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError, AttributeError):
            return {}

    @staticmethod
    def store(p, d):
        t = p.with_name(p.name + ".tmp")
        t.write_text(json.dumps(d, indent=1), encoding="utf-8")
        os.replace(t, p)

    def total(self):
        """The shared file, or ARIS's own count when the video editor isn't on this PC."""
        shared = self.load(self.shared) if self.shared else {}
        return float(shared.get("usd") or 0) if self.shared and self.shared.parent.is_dir() else float(self.load(self.own).get("all") or 0)

    def today(self):
        return float(self.load(self.own).get(time.strftime("%Y-%m-%d")) or 0)

    def ok(self):
        return self.total() < self.stop_at and self.today() < self.per_day

    def pay(self, model, usage):
        usd = cost(model, usage)
        with lock:
            mine, day = self.load(self.own), time.strftime("%Y-%m-%d")
            self.store(self.own, {day: round(float(mine.get(day) or 0) + usd, 6), "all": round(float(mine.get("all") or 0) + usd, 6)})
            if self.shared and self.shared.parent.is_dir():
                d = self.load(self.shared)
                d["usd"], d["calls"] = round(float(d.get("usd") or 0) + usd, 6), int(d.get("calls") or 0) + 1
                d["last"] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "model": model, "usd": round(usd, 5), "by": "ARIS",
                             "input": int(usage.get("input_tokens") or 0), "output": int(usage.get("output_tokens") or 0),
                             "cache_read": int(usage.get("cache_read_input_tokens") or 0)}
                self.store(self.shared, d)
        return usd


def blocks(content):
    if isinstance(content, str) or content is None:
        return [{"type": "text", "text": content}] if content and content.strip() else []
    out = []
    for p in content:
        if p.get("type") == "text" and p.get("text", "").strip():
            out.append({"type": "text", "text": p["text"]})
        elif p.get("type") == "image_url":
            url = (p.get("image_url") or {}).get("url", "")
            if url.startswith("data:") and ";base64," in url:
                kind, data = url[5:].split(";base64,", 1)
                out.append({"type": "image", "source": {"type": "base64", "media_type": kind, "data": data}})
    return out


def body_for(body):
    """ARIS's request as an Anthropic one. No temperature and no half-written answer: these models refuse both."""
    model, think = body["model"], (body.get("chat_template_kwargs") or {}).get("enable_thinking", True)
    system, msgs = [], []

    def add(role, parts):
        if not parts:
            return
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"] += parts
        else:
            msgs.append({"role": role, "content": parts})
    for m in body["messages"]:
        role = m["role"]
        if role == "system" and not msgs:
            system += blocks(m["content"])
        elif role == "assistant":
            calls = []
            for c in m.get("tool_calls") or []:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                except ValueError:
                    args = {}
                calls.append({"type": "tool_use", "id": c["id"], "name": c["function"]["name"], "input": args if isinstance(args, dict) else {}})
            add("assistant", blocks(m.get("content")) + calls)
        elif role == "tool":
            add("user", [{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": str(m.get("content") or "(nothing)")}])
        else:
            add("user", blocks(m["content"]))
    if not msgs or msgs[0]["role"] != "user":
        msgs.insert(0, {"role": "user", "content": [{"type": "text", "text": "Go ahead."}]})
    if msgs[-1]["role"] == "assistant":
        add("user", [{"type": "text", "text": "Go on."}])
    # what stays the same between steps is kept ready by Anthropic, which is faster and costs a fraction
    if system:
        system[-1]["cache_control"] = {"type": "ephemeral"}
    msgs[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
    out = {"model": model, "max_tokens": body.get("max_tokens") or 8192, "messages": msgs, "stream": True}
    if system:
        out["system"] = system
    if body.get("tools"):
        out["tools"] = [{"name": t["function"]["name"], "description": t["function"].get("description", ""),
                         "input_schema": t["function"].get("parameters") or {"type": "object", "properties": {}}} for t in body["tools"]]
    if not think:
        out["output_config"] = {"effort": "low"}
        if "haiku" in model:  # the bigger ones always think a little
            out["thinking"] = {"type": "disabled"}
    return out


def events(lines, model, purse):
    """Anthropic's stream as the usual chunks. What was used is paid for even when the answer is stopped halfway."""
    use, wrote, index = {}, 0, {}
    chunk = lambda delta, finish=None: {"choices": [{"delta": delta, "finish_reason": finish}]}
    try:
        for line in lines:
            line = line.decode("utf-8", "replace").strip() if isinstance(line, bytes) else line.strip()
            if not line.startswith("data:"):
                continue
            d = json.loads(line[5:])
            kind = d.get("type")
            if kind == "error":
                raise ValueError(str((d.get("error") or {}).get("message") or d["error"])[:200])
            if kind == "message_start":
                use.update(d["message"].get("usage") or {})
                yield chunk({})
            elif kind == "content_block_start" and d["content_block"]["type"] == "tool_use":
                n = index[d["index"]] = len(index)
                b = d["content_block"]
                yield chunk({"tool_calls": [{"index": n, "id": b["id"], "function": {"name": b["name"], "arguments": ""}}]})
            elif kind == "content_block_delta":
                x = d["delta"]
                piece = x.get("text") or x.get("partial_json") or x.get("thinking") or ""
                wrote += len(piece)
                if x["type"] == "text_delta":
                    yield chunk({"content": piece})
                elif x["type"] == "input_json_delta":
                    yield chunk({"tool_calls": [{"index": index[d["index"]], "function": {"arguments": piece}}]})
                else:
                    yield chunk({"reasoning_content": piece} if piece else {})
            elif kind == "message_delta":
                use.update({k: v for k, v in (d.get("usage") or {}).items() if v is not None})
                wrote = 0
                why = (d.get("delta") or {}).get("stop_reason")
                if why == "refusal":
                    raise ValueError("Claude declined this one")
                yield chunk({}, {"max_tokens": "length", "tool_use": "tool_calls"}.get(why, "stop"))
    finally:
        if use:
            use["output_tokens"] = max(int(use.get("output_tokens") or 0), wrote // 3)
            purse.pay(model, use)
