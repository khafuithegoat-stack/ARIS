#!/usr/bin/env python3
"""Eval set: fixed tasks with checks, run through Brain, scored. Measures how close ARIS gets to the target
(~75-80% of Opus-level work) and what it cost: which tiers answered, how many calls, how much came from cache.

  python evals.py                 run every task on this PC's models (local + NVIDIA if on)
  python evals.py --only local    force every task onto one tier, to compare tiers
  python evals.py --list          show the tasks

Results are appended to evals_results.jsonl (ignored by git) so runs can be compared over time.
"""
import json, sys, time
from pathlib import Path
import config as config_loader

import brain
from brain import Spec

ROOT = Path(__file__).resolve().parent

# Each task: id, kind, prompt, spec. Checks are what "good" means; judge criteria cover what code can't.
TASKS = [
    {"id": "rewrite-friendly", "kind": "writing", "prompt": "Rewrite to sound friendly but professional: 'Your order is late. Deal with it.'",
     "spec": {"checks": [{"type": "max_words", "value": 40}, {"type": "must_not_include", "value": ["deal with it"]}],
              "judge": ["Apologises or acknowledges the delay", "Sounds friendly and professional"]}},
    {"id": "summarize-3", "kind": "writing",
     "prompt": "Summarize in exactly 3 bullet points starting with '- ': Small models fail mostly because nobody checks "
               "their output. A critic that verifies each answer against explicit checks, plus one retry with the exact "
               "errors, lifts quality a lot. Caching passed answers means repeated work costs nothing.",
     "spec": {"checks": [{"type": "regex", "value": r"\A(?:\s*- .+\n?){3}\s*\Z"}],
              "judge": ["Mentions checking/critic, retry, and caching"]}},
    {"id": "tweet-limit", "kind": "content", "prompt": "Write one tweet announcing a free local AI assistant for students. No hashtags.",
     "spec": {"checks": [{"type": "max_chars", "value": 280}, {"type": "max_hashtags", "value": 0}],
              "judge": ["Mentions it is free", "Mentions students"]}},
    {"id": "hook-short", "kind": "content", "prompt": "Write a scroll-stopping first line for a short video about saving money on groceries. One line only.",
     "spec": {"checks": [{"type": "max_words", "value": 14}, {"type": "max_lines", "value": 1}],
              "judge": ["Creates curiosity or makes a bold claim"]}},
    {"id": "json-extract", "kind": "extraction",
     "prompt": "Extract name, city and age as JSON from: 'Ama, 24, moved to Kumasi last year.'",
     "spec": {"schema": {"name": "", "city": "", "age": ""},
              "checks": [{"type": "fields", "value": ["name", "city", "age"]},
                         {"type": "must_include", "value": "ama", "field": "name"},
                         {"type": "must_include", "value": "kumasi", "field": "city"},
                         {"type": "regex", "value": "24", "field": "age"}]}},
    {"id": "classify", "kind": "extraction",
     "prompt": "Classify the sentiment of 'The update broke my exports again.' Answer with one word: positive, negative or neutral.",
     "spec": {"checks": [{"type": "max_words", "value": 2}, {"type": "must_include", "value": "negative"}]}},
    {"id": "math-word", "kind": "reasoning",
     "prompt": "A video gets 1,200 views on day 1 and views grow 25% each day. How many views on day 3? Give the number on the last line.",
     "spec": {"checks": [{"type": "regex", "value": r"1,?875(\.0+)?\s*\Z"}]}},
    {"id": "logic", "kind": "reasoning",
     "prompt": "Kofi is taller than Ama. Ama is taller than Yaw. Who is shortest? Answer with just the name.",
     "spec": {"checks": [{"type": "must_include", "value": "yaw"}, {"type": "max_words", "value": 3}]}},
    {"id": "code-function", "kind": "code",
     "prompt": "Write a Python function is_palindrome(s) that ignores case and non-letters. Only the code, in one ```python block.",
     "spec": {"checks": [{"type": "regex", "value": r"def is_palindrome\(s\)"}, {"type": "regex", "value": "```python"}],
              "judge": ["Ignores case", "Ignores characters that are not letters", "Returns a boolean"]}},
    {"id": "code-explain", "kind": "code",
     "prompt": "Explain what this does in 2 sentences: `sorted(set(xs), key=xs.index)`",
     "spec": {"checks": [{"type": "max_words", "value": 60}],
              "judge": ["Says duplicates are removed", "Says the original order of first appearance is kept"]}},
    {"id": "plan-launch", "kind": "planning",
     "prompt": "Plan a 5-day launch for a podcast clip service in Accra. One line per day starting 'Day N:'.",
     "spec": {"checks": [{"type": "regex", "value": r"Day 1:"}, {"type": "regex", "value": r"Day 5:"},
                         {"type": "not_regex", "value": r"Day 6:"}],
              "judge": ["Each day has one concrete action", "Fits Accra / Ghana specifically"]}},
    {"id": "hard-design", "kind": "hard",
     "prompt": "Design the architecture for a system that turns a 1-hour podcast into 10 vertical clips on a laptop with no GPU. "
               "Analyze the trade-offs between local and cloud transcription and give the pipeline steps.",
     "spec": {"checks": [{"type": "min_words", "value": 120}],
              "judge": ["Names concrete pipeline steps in order", "Compares local vs cloud transcription with real trade-offs",
                        "Respects the no-GPU laptop constraint"]}},
]


def score(results):
    """Pass rate overall and per kind, calls per tier, cache use."""
    n = len(results)
    by_kind = {}
    for r in results:
        k = by_kind.setdefault(r["kind"], [0, 0])
        k[0] += r["passed"]
        k[1] += 1
    tiers = {}
    for r in results:
        if r["tier"]:
            tiers[r["tier"]] = tiers.get(r["tier"], 0) + 1
    return {"tasks": n, "passed": sum(r["passed"] for r in results),
            "pass_rate": round(100 * sum(r["passed"] for r in results) / n, 1) if n else 0.0,
            "by_kind": {k: f"{p}/{t}" for k, (p, t) in sorted(by_kind.items())},
            "answered_by": tiers, "calls": sum(r["calls"] or 0 for r in results),
            "cached": sum(bool(r["cached"]) for r in results)}


def run(b, tasks=TASKS, only=None, use_cache=True, log=print):
    results = []
    for t in tasks:
        t0 = time.time()
        try:
            r = b.run(t["prompt"], Spec.from_dict(t["spec"]), hint=only, use_cache=use_cache)
            row = {"id": t["id"], "kind": t["kind"], "passed": bool(r.passed), "tier": r.tier, "calls": r.calls,
                   "cached": r.cached, "fails": [x["why"] for x in (r.report or []) if not x["pass"]][:3]}
        except Exception as e:
            row = {"id": t["id"], "kind": t["kind"], "passed": False, "tier": None, "calls": 0, "cached": False,
                   "fails": [f"error: {e}"[:200]]}
        row["secs"] = round(time.time() - t0, 1)
        log(f"{'PASS' if row['passed'] else 'fail'}  {t['id']:<17} {row['tier'] or '-':<10} {row['secs']:>6}s  "
            + ("; ".join(row["fails"]) if not row["passed"] else ""))
        results.append(row)
    return results


def main(argv):
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if argv[:1] == ["--list"]:
        for t in TASKS:
            print(f"{t['id']:<17} {t['kind']:<10} {t['prompt'][:70]}")
        return 0
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    cfg = config_loader.load(ROOT / "config.json")
    cloud = None
    try:
        import hive
        cloud = hive.Cloud()
    except Exception as e:
        print(f"[evals] NVIDIA client unavailable ({e}); local only")
    b = brain.from_config(cfg, cloud, log=lambda m: None)
    results = run(b, only=only, use_cache="--fresh" not in argv)
    s = score(results)
    print(json.dumps(s, indent=1))
    with open(ROOT / "evals_results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M"), "only": only, "score": s, "results": results}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
