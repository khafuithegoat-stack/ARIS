"""What good work looks like, one file per kind of work in standards/. The critic compares results with it.

python standards.py    lists the kinds and what each asks for"""
import re
from pathlib import Path

HOME = Path(__file__).resolve().parent / "standards"
ROLE = {"researcher": "research", "coder": "code", "builder": "code", "fixer": "code", "designer": "webpage", "operator": "computer"}


def load():
    """{kind: {title, words, must, examples}}. Read each time, so edits count at once. A broken file is skipped."""
    out = {}
    for f in sorted(HOME.glob("*.md")) if HOME.is_dir() else []:
        try:
            text = f.read_text(encoding="utf-8")
            must = re.search(r"^## Must\s*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
            rules = [x[2:].strip() for x in must[1].splitlines() if x.startswith("- ")] if must else []
            if not rules:
                continue
            words = re.search(r"^words:(.*)$", text, re.M)
            out[f.stem] = {"title": text.splitlines()[0].lstrip("# ").strip(), "must": rules,
                           "words": [w.strip().lower() for w in (words[1] if words else "").split(",") if w.strip()],
                           "examples": [(k, b.strip()) for k, b in re.findall(r"^## (Good|Weak)[^\n]*\n(.*?)(?=^## (?:Good|Weak|Must)|\Z)", text, re.S | re.M)]}
        except (OSError, UnicodeDecodeError):
            pass
    return out


def pick(task, role=""):
    """The kind of work a task is: the words in it decide, the worker's role breaks a tie."""
    kinds, text, usual = load(), str(task).lower(), ROLE.get(role)
    if not kinds:
        return None
    score = {k: sum(1 + (" " in w) for w in v["words"] if re.search(rf"\b{re.escape(w)}s?\b", text)) + (1.5 if k == usual else 0) for k, v in kinds.items()}
    best = max(score, key=score.get)
    return best if score[best] else ("answer" if "answer" in kinds else None)


def must(kind):
    return load().get(kind, {}).get("must", [])


def like(kind, task):
    """The case in standards/cases most like this task, never the task itself, so the critic's test stays fair. None if nothing is close."""
    try:
        import benchmark
        cases = benchmark.load(kind, HOME / "cases")
    except (OSError, ValueError, KeyError):
        return None
    bag = lambda t: {w for w in re.findall(r"[a-z]{4,}", t.lower())} - {"that", "with", "this", "from", "write", "facts", "python", "function", "page", "tool", "results", "message", "post", "plan"}
    mine, best = bag(task), (0, None)
    for c in cases:
        if c["task"].strip() != str(task).strip():
            n = len(mine & bag(c["task"]))
            best = max(best, (n, c), key=lambda x: x[0])
    return best[1] if best[0] >= 2 and len(best[1]["good"]) < 1800 else None


def for_critic(kind, rules=True, task=""):
    """The text the critic reads before judging. With a task it also gets the most similar case, good and flawed."""
    s = load().get(kind)
    if not s:
        return ""
    near = like(kind, task) if task else None
    return (f"STANDARD FOR THIS KIND OF WORK: {s['title']}\n" + ("MUST:\n" + "\n".join("- " + r for r in s["must"]) + "\n" if rules else "")
            + "".join(f"\n<{k.lower()}_example>\n{b}\n</{k.lower()}_example>" for k, b in s["examples"])
            + (f"\n\nA similar task, done well and then with one flaw ({near['flaw']}):\nTask: {near['task']}\n<good_example>\n{near['good']}\n</good_example>\n<weak_example>\n{near['weak']}\n</weak_example>" if near else "")
            + "\n\nThe examples show the LEVEL, on other tasks. Never ask for their wording, topic, length or layout, and never use facts from them. "
              "A result can be very different and just as good. The weak example is a near miss: it reads well and has one serious flaw. "
              "Look for flaws of that kind, then ask: is this closer to the good example or the weak one?")


if __name__ == "__main__":
    for k, v in load().items():
        print(f"{k}: {v['title']}")
        for r in v["must"]:
            print("  -", r)
