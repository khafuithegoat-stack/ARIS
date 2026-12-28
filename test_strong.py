"""Finds out which of NVIDIA's strong models really answer, and how long they need. Some sit in a queue for minutes, so this
waits far longer than ARIS's quick test. Writes strong_models.json and strong_models.log. Your key stays on this PC."""
import json
import re
import sys
import threading
import time
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import hive  # noqa: E402

WAIT = 300
TASK = ("Write one self-contained HTML file: a playable snake game on a canvas with arrow keys, a Start button, a score, and a game-over screen "
        "with Play again. Reply with the HTML only.")


def main():
    log = open(ROOT / "strong_models.log", "w", encoding="utf-8")

    def say(*a):
        line = " ".join(map(str, a))
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()
    c = hive.Cloud()
    c.c["stall_s"], c.c["max_call_s"] = WAIT, WAIT * 2  # queued models send nothing for minutes
    if not c.key:
        return say("There is no NVIDIA key saved in ARIS.")
    ids = [m["id"] for m in c.request("/models").get("data", [])]
    say(f"{len(ids)} models listed: " + ", ".join(sorted(ids)))
    size = lambda i: max([int(x) for x in re.findall(r"(\d+)b(?![a-z0-9])", i.lower())] or [0])
    named = re.compile(r"kimi|glm-|deepseek|minimax|step-|qwen|nemotron|gpt-oss|mistral|inkling|muse|laguna|devstral|llama-4", re.I)
    pick = [i for i in ids if named.search(i) and not hive.NOT_CHAT.search(i) and not re.search(r"nano|mini(?!max)|ocr|asr|tts|image|video|diffusion|bolt", i, re.I)
            and (size(i) >= 70 or size(i) == 0)]
    say(f"\nTesting {len(pick)} strong ones, up to {WAIT // 60} minutes each: " + ", ".join(pick) + "\n")
    out, gate, lock = {}, threading.Semaphore(8), threading.Lock()

    def ask(m, text, tokens, limit):
        """(seconds to the first piece, seconds in all, text)"""
        t0, first, got = time.time(), None, ""
        c.wait_turn()
        for d in c.stream({"model": m, "max_tokens": tokens, "temperature": 0.3, "messages": [{"role": "user", "content": text}]}, None, None, limit, limit):
            first = first or time.time() - t0
            if d.get("choices"):
                got += (d["choices"][0].get("delta") or {}).get("content") or ""
        if first is None:
            raise ValueError("empty answer")
        return round(first, 1), round(time.time() - t0, 1), hive.clean(got)

    def one(m):
        with gate:
            r = {}
            try:
                r["first_s"], r["all_s"], _ = ask(m, "Say ok", 300, WAIT)
                try:
                    r["code_first_s"], r["code_s"], html = ask(m, TASK, 12000, WAIT * 1.5)
                    html = html[html.lower().find("<!doctype"):] if "<!doctype" in html.lower() else html
                    html = re.sub(r"```\s*$", "", html.strip())
                    f = ROOT / "workspace" / "model-test" / (re.sub(r"[^\w.-]", "_", m) + ".html")
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(html, encoding="utf-8")
                    r["chars"] = len(html)
                    if "<" in html:
                        import prove
                        r["report"], r["broken"] = prove.page(f)
                except Exception as e:
                    r["code_error"] = f"error {e.code}" if isinstance(e, urllib.error.HTTPError) else str(e)[:200]
            except urllib.error.HTTPError as e:
                r["error"] = f"error {e.code}: " + e.read()[:160].decode("utf-8", "replace")
            except Exception as e:
                r["error"] = str(getattr(e, "reason", e))[:200]
            with lock:
                out[m] = r
                verdict = r.get("error") or (f"answers in {r['first_s']}s; snake game: " + (r.get("code_error") or f"{r['code_s']}s, {r['chars']} characters, "
                                             + ("BROKEN: " + "; ".join(r["broken"])[:200] if r.get("broken") else "works" if r.get("report") else "not tested")))
                say(f"{m}: {verdict}")
                (ROOT / "strong_models.json").write_text(json.dumps({"tested": time.time(), "models": out}, indent=1), encoding="utf-8")
    ts = [threading.Thread(target=one, args=(m,)) for m in pick]
    [t.start() for t in ts]
    [t.join() for t in ts]
    say("\nFinished.")


if __name__ == "__main__":
    main()
