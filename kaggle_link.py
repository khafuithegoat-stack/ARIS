"""Compare AI models on your own tasks with Kaggle's free benchmark allowance (Claude, Gemini, GPT, DeepSeek, Qwen and others).

Kaggle gives this allowance for building and running benchmarks, so ARIS uses it for that only: the same task goes to several
models, web pages they build are tested for real, and you see who did best. It is not an everyday engine for ARIS's chat or
agents, and it never runs by itself. The key is read from the Windows user setting ARIS_KAGGLE_KEY.

python kaggle_link.py                                asks what to compare
python kaggle_link.py quota                          what is left today and this month
python kaggle_link.py compare "make a snake game"    every model, same task"""
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "https://api.kaggle.com/v1/models.ModelProxyApiService/"
# What a key made for local benchmark work may use, from Kaggle's own tool (kaggle 2.2.6). Kaggle can change the list.
MODELS = ["anthropic/claude-sonnet-5@default", "openai/gpt-oss-120b", "qwen/qwen3-next-80b-a3b-instruct", "deepseek-ai/deepseek-r1-0528",
          "google/gemini-3-flash-preview", "google/gemini-3.1-flash-lite-preview", "openai/gpt-5.4-nano-2026-03-17", "ibm/granite-4.0-h-small"]
STOP_AT = 1.0  # dollars left today: below this nothing more is started


def post(url, body, token, timeout=60):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {token}", "User-Agent": "ARIS/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


class Kaggle:
    def __init__(self, key=None, post=post):
        if key is None:
            import hive
            key = hive.saved_key("ARIS_KAGGLE_KEY")
        if not key:
            raise RuntimeError('No Kaggle key yet. Run "Add AI keys.bat" and paste one from kaggle.com/settings.')
        self.key, self.post, self.token, self.base, self.until = key, post, "", "", 0

    def quota(self):
        """[(period, dollars used, dollars in all)]"""
        got = self.post(API + "GetModelProxyQuotas", {}, self.key)
        name = lambda x: str(x).replace("REFILL_PERIOD_", "").replace("_", " ").title()
        return [(name(q.get("refillPeriod", "")), float(q.get("quotaUsed") or 0), float(q.get("totalQuotaAllowed") or 0)) for q in got.get("quotaBalances", [])]

    def room(self):
        return all(total - used > STOP_AT for _, used, total in self.quota())

    def ask(self, model, text, tokens=12000):
        """(answer, seconds). Kaggle's model keys last about an hour, so a new one is fetched when needed."""
        if time.time() > self.until:
            got = self.post(API + "CreateDefaultModelProxyToken", {}, self.key)
            if not str(got.get("baseUri", "")).startswith("https://"):
                raise RuntimeError("Kaggle didn't give a model key. Is your phone number verified on kaggle.com?")
            self.token, self.base, self.until = got["token"], got["baseUri"].rstrip("/"), time.time() + 45 * 60
        t0 = time.time()
        got = self.post(self.base + "/openapi/chat/completions", {"model": model, "max_tokens": tokens, "messages": [{"role": "user", "content": text}]}, self.token, 300)
        return got["choices"][0]["message"].get("content") or "", round(time.time() - t0)


def compare(k, task, models=MODELS, say=print, test=None):
    """The same task for every model. Returns [{model, seconds, file, verdict}] and writes everything to workspace/kaggle-compare."""
    if test is None:
        import prove
        test = prove.page
    web = bool(re.search(r"(?i)\b(game|page|site|website|app|calculator|dashboard)\b", task))
    folder = ROOT / "workspace" / "kaggle-compare" / time.strftime("%Y-%m-%d %H%M")
    folder.mkdir(parents=True, exist_ok=True)
    order = task + ("\n\nReply with ONE complete, self-contained HTML file (all CSS and JavaScript inside) and nothing else." if web else "")
    rows = []
    for m in models:
        row = {"model": m, "seconds": None, "file": "", "verdict": ""}
        try:
            if not k.room():
                say(f"Stopped: less than ${STOP_AT:.0f} is left of Kaggle's allowance.")
                break
            text, row["seconds"] = k.ask(m, order)
            name = re.sub(r"[^\w.-]", "_", m.split("/")[-1].split("@")[0])
            if web:
                at = re.search(r"(?is)<!doctype html.*</html>|<html.*</html>", text)
                text = at[0] if at else text
            f = folder / (name + (".html" if web else ".md"))
            f.write_text(text, encoding="utf-8")
            row["file"] = f.name
            if web:
                report, bad = test(f)
                row["verdict"] = "broken: " + "; ".join(bad)[:160] if bad else "works" if report else "not tested"
            else:
                row["verdict"] = f"{len(text.split())} words: read it and judge"
        except urllib.error.HTTPError as e:
            row["verdict"] = {401: "Kaggle refused the key", 403: "not allowed for your account (is your phone number verified?)", 429: "too many requests or the allowance is used up"}.get(e.code, f"error {e.code}")
        except (OSError, ValueError, KeyError, IndexError, RuntimeError) as e:
            row["verdict"] = str(e)[:160]
        rows.append(row)
        say(f"{m}: {row['verdict']}" + (f" ({row['seconds']}s)" if row["seconds"] is not None else ""))
    (folder / "results.md").write_text(f"# {task}\n\n| Model | Result | Seconds | File |\n|---|---|---|---|\n"
                                       + "\n".join(f"| {r['model']} | {r['verdict']} | {r['seconds'] if r['seconds'] is not None else ''} | {r['file']} |" for r in rows) + "\n", encoding="utf-8")
    say(f"\nEverything is in {folder}")
    return rows


def main(args):
    try:
        k = Kaggle()
        for period, used, total in k.quota():
            print(f"{period}: ${used:.2f} used of ${total:.2f}")
        if args[:1] == ["quota"]:
            return
        task = " ".join(args[1:]) if args[:1] == ["compare"] else ""
        task = task or input("\nWhat should every model do? (for example: make a snake game)\n> ").strip()
        if task:
            print()
            compare(k, task)
    except urllib.error.HTTPError as e:
        print("Kaggle refused the key. Paste a new one with Add AI keys.bat." if e.code in (401, 403) else f"Kaggle answered with error {e.code}.")
    except (RuntimeError, OSError, ValueError) as e:
        print(e)


if __name__ == "__main__":
    main(sys.argv[1:])
