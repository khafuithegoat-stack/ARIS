#!/usr/bin/env python3
"""Brain: the shared core every ARIS mode runs on.

Cache -> route -> (Higher Thought schematic) -> execute -> critic -> retry -> escalate -> cache.

- Easy work goes to the small local model, hard parts to NVIDIA's biggest model.
- Every result is checked against a Spec: free programmatic checks first, then one judged call.
- Only answers that passed are cached, so nothing good is paid for twice.

Stdlib only. Backends are plain callables, so tests run offline with stand-ins.

  python brain.py "your prompt"          run one prompt through the pipeline
  python brain.py --route "your prompt"  show which tier a prompt would use (no model call)
  python brain.py --stats                cache size and hit counts
"""
import hashlib, json, re, sqlite3, sys, threading, time, urllib.error, urllib.request
from pathlib import Path
from securedb import ProtectedSQLite
import config as config_loader

ROOT = Path(__file__).resolve().parent
TIERS = ["local", "cloud_fast", "cloud_big"]  # cheapest first: the escalation ladder


# ------------------------------------------------------------------ helpers
def parse_json(text):
    """First JSON object in a model reply (tolerates code fences and chatter)."""
    if isinstance(text, dict):
        return text
    text = re.sub(r"<think>.*?(</think>|$)", "", str(text), flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    for c in (text, text[text.find("{"): text.rfind("}") + 1] if "{" in text else ""):
        try:
            obj = json.loads(c)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    return None


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# -------------------------------------------------------------------- cache
class Cache:
    """Answers that passed the critic, keyed by everything that shaped them."""

    def __init__(self, path=":memory:", ttl_s=30 * 86400):
        self.ttl, self.lock = ttl_s, threading.Lock()
        self.db = sqlite3.connect(str(path), check_same_thread=False) if str(path) == ":memory:" else ProtectedSQLite(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, value TEXT, kind TEXT,"
                        " created REAL, hits INTEGER DEFAULT 0)")
        self.db.commit()

    def get(self, key):
        with self.lock:
            row = self.db.execute("SELECT value, created FROM answers WHERE key=?", (key,)).fetchone()
            if not row:
                return None
            if self.ttl and time.time() - row[1] > self.ttl:
                self.db.execute("DELETE FROM answers WHERE key=?", (key,))
                self.db.commit()
                return None
            self.db.execute("UPDATE answers SET hits = hits + 1 WHERE key=?", (key,))
            self.db.commit()
            return json.loads(row[0])

    def put(self, key, value, kind="answer"):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO answers (key, value, kind, created) VALUES (?,?,?,?)",
                            (key, json.dumps(value, ensure_ascii=False), kind, time.time()))
            self.db.commit()

    def stats(self):
        with self.lock:
            n, hits = self.db.execute("SELECT COUNT(*), COALESCE(SUM(hits),0) FROM answers").fetchone()
        return {"entries": n, "hits": hits}

    def clear(self):
        with self.lock:
            self.db.execute("DELETE FROM answers")
            self.db.commit()

    def close(self):
        with self.lock:
            self.db.close()


# ------------------------------------------------------------------- router
HARD = [
    (r"\b(prove|proof|derive|theorem)\b", 3),
    (r"\b(architect\w*|system design|design (a|an|the) \w+ system)\b", 3),
    (r"\b(debug|refactor|race condition|deadlock|optimi[sz]e|performance)\b", 2),
    (r"\b(algorithm|complexity|concurren\w*|distributed)\b", 2),
    (r"\b(strategy|trade-?offs?|compare|evaluate|analy[sz]e|critique)\b", 1),
    (r"\b(plan|roadmap|multi-?step|step by step|research)\b", 1),
    (r"\b(write|build|implement|create) (a|an|the)? ?(\w+ )?(app|program|script|function|class|api|server)\b", 2),
    (r"```", 2),
    (r"\b(why|explain how)\b", 1),
]
EASY = [
    (r"\b(rewrite|rephrase|reword|shorten|summari[sz]e|tl;?dr|translate)\b", -2),
    (r"\b(caption|hashtags?|title|headline|tweet|hook|tagline|slogan)\b", -1),
    (r"\b(fix (the )?typos?|spell|grammar|format|list|classify|extract|yes or no)\b", -1),
]


def route(prompt, hint=None, spec=None):
    """Picks a tier from the prompt alone: free, instant, no model call. Returns (tier, score, reasons)."""
    if hint in TIERS:
        return hint, None, [f"hint: {hint}"]
    if spec is not None and spec.difficulty in TIERS:
        return spec.difficulty, None, [f"spec says {spec.difficulty}"]
    text = prompt.lower()
    score, why = 0, []
    for pattern, weight in HARD + EASY:
        if re.search(pattern, text):
            score += weight
            why.append(f"{pattern[:28]}… {weight:+d}")
    words = len(text.split())
    if words > 400:
        score, why = score + 2, why + ["long prompt +2"]
    elif words > 120:
        score, why = score + 1, why + ["medium prompt +1"]
    elif words < 25:
        score, why = score - 1, why + ["short prompt -1"]
    if spec is not None and len(spec.judge) > 3:
        score, why = score + 1, why + ["many judged checks +1"]
    tier = "local" if score <= 1 else "cloud_fast" if score <= 4 else "cloud_big"
    return tier, score, why


# --------------------------------------------------------- benchmarks/critic
HASHTAG = re.compile(r"(?<!\w)#\w+")
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


class Spec:
    """What a good answer looks like, as data.

    checks: programmatic, free. Each is {"type": ..., "value": ..., "field": optional}.
    judge:  plain-language criteria a model marks pass/fail with evidence.
    schema: if set, the answer must be a JSON object with these fields (strings unless noted).
    """

    def __init__(self, goal="", steps=None, checks=None, judge=None, schema=None, system="",
                 difficulty=None, temperature=None, max_tokens=1200, validate=None, name=""):
        self.goal, self.steps, self.checks = goal, list(steps or []), list(checks or [])
        self.judge, self.schema, self.system = list(judge or []), schema, system
        self.difficulty, self.temperature, self.max_tokens = difficulty, temperature, max_tokens
        # validate(answer) -> list of problems: code-only rules (e.g. clip timings). Not cached; give it a
        # `name` so two specs with different validators never share a cache entry.
        self.validate, self.name = validate, name

    def to_dict(self):
        return {k: getattr(self, k) for k in ("goal", "steps", "checks", "judge", "schema", "system",
                                               "difficulty", "temperature", "max_tokens", "name")}

    @classmethod
    def from_dict(cls, d):
        return cls(**{k: v for k, v in (d or {}).items() if k in cls().to_dict()})

    def instructions(self):
        """The spec rendered for the worker, so it knows the benchmarks it will be held to."""
        out = []
        if self.goal:
            out.append(f"Goal: {self.goal}")
        if self.steps:
            out.append("Steps:\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(self.steps, 1)))
        rules = [describe(c) for c in self.checks] + list(self.judge)
        if rules:
            out.append("Your answer must meet ALL of these:\n" + "\n".join(f"- {r}" for r in rules))
        if self.schema:
            out.append("Reply with ONLY one JSON object with these keys: " + ", ".join(self.schema))
        return "\n\n".join(out)


def describe(c):
    t, v, f = c.get("type"), c.get("value"), c.get("field")
    where = f"the {f}" if f else "the answer"
    return {
        "max_chars": f"{where} is at most {v} characters",
        "min_chars": f"{where} is at least {v} characters",
        "max_words": f"{where} is at most {v} words",
        "min_words": f"{where} is at least {v} words",
        "max_lines": f"{where} has at most {v} lines",
        "must_include": f"{where} includes: {v}",
        "must_not_include": f"{where} does not include: {v}",
        "regex": f"{where} matches the pattern {v}",
        "not_regex": f"{where} does not match the pattern {v}",
        "min_hashtags": f"{where} has at least {v} hashtags",
        "max_hashtags": f"{where} has at most {v} hashtags",
        "no_emoji": f"{where} has no emoji",
        "first_line_max_words": f"the first line of {where} is at most {v} words",
        "fields": f"the JSON has the fields: {v}",
        "json_list_min": f"{where} is a list with at least {v} items",
    }.get(t, f"{t} {v}")


def _text(answer, field):
    if field:
        val = answer.get(field, "") if isinstance(answer, dict) else ""
    else:
        val = answer
    if isinstance(val, (dict, list)):
        return json.dumps(val, ensure_ascii=False)
    return "" if val is None else str(val)


def run_check(c, answer):
    """One programmatic check. Returns (passed, detail)."""
    t, v, f = c.get("type"), c.get("value"), c.get("field")
    s = _text(answer, f)
    low = s.lower()
    if t == "max_chars":
        return len(s) <= v, f"{len(s)} chars (max {v})"
    if t == "min_chars":
        return len(s) >= v, f"{len(s)} chars (min {v})"
    if t == "max_words":
        return len(s.split()) <= v, f"{len(s.split())} words (max {v})"
    if t == "min_words":
        return len(s.split()) >= v, f"{len(s.split())} words (min {v})"
    if t == "max_lines":
        n = len([l for l in s.splitlines() if l.strip()])
        return n <= v, f"{n} lines (max {v})"
    if t == "must_include":
        missing = [x for x in (v if isinstance(v, list) else [v]) if str(x).lower() not in low]
        return not missing, f"missing {missing}" if missing else "all present"
    if t == "must_not_include":
        found = [x for x in (v if isinstance(v, list) else [v]) if str(x).lower() in low]
        return not found, f"contains {found}" if found else "none present"
    if t == "regex":
        return bool(re.search(v, s, re.M)), f"pattern {v!r}"
    if t == "not_regex":
        return not re.search(v, s, re.M), f"pattern {v!r}"
    if t in ("min_hashtags", "max_hashtags"):
        n = len(HASHTAG.findall(s))
        return (n >= v if t == "min_hashtags" else n <= v), f"{n} hashtags"
    if t == "no_emoji":
        return not EMOJI.search(s), "emoji found" if EMOJI.search(s) else "no emoji"
    if t == "first_line_max_words":
        first = next((l for l in s.splitlines() if l.strip()), "")
        return len(first.split()) <= v, f"first line {len(first.split())} words (max {v})"
    if t == "fields":
        if not isinstance(answer, dict):
            return False, "not a JSON object"
        missing = [k for k in v if k not in answer or answer[k] in ("", None, [])]
        return not missing, f"missing {missing}" if missing else "all fields"
    if t == "json_list_min":
        val = answer.get(f) if isinstance(answer, dict) and f else answer
        n = len(val) if isinstance(val, list) else 0
        return n >= v, f"{n} items (min {v})"
    return False, f"unknown check type {t!r}"  # a check we can't run never passes silently


JUDGE_SCHEMA = {"results": "list of {n, pass, why}"}


def judge_prompt(answer, criteria, goal):
    shown = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False, indent=1)
    rules = "\n".join(f"{i}. {c}" for i, c in enumerate(criteria, 1))
    return [
        {"role": "system", "content": "You are a strict critic. Mark each criterion pass or fail from evidence "
                                      "in the answer only. When unsure, fail it. Reply with ONLY JSON: "
                                      '{"results": [{"n": 1, "pass": true, "why": "short evidence"}]}'},
        {"role": "user", "content": f"Task: {goal[:600]}\n\nCriteria:\n{rules}\n\nAnswer:\n{shown[:6000]}"},
    ]


def read_verdict(raw, n):
    """Judge reply -> list of (pass, why). Anything missing or unreadable counts as a fail."""
    obj = parse_json(raw) or {}
    got = {}
    for r in obj.get("results") or []:
        if isinstance(r, dict) and isinstance(r.get("n"), int) and isinstance(r.get("pass"), bool):
            got[r["n"]] = (r["pass"], str(r.get("why", ""))[:200])
    return [got.get(i, (False, "no usable verdict")) for i in range(1, n + 1)]


# ----------------------------------------------------------- higher thought
SCHEMATIC_PROMPT = """You turn a request into a schematic that a SMALL model can follow.
Reply with ONLY JSON:
{"goal": "one sentence", "steps": ["short imperative steps, 2-6"],
 "checks": [{"type": "...", "value": ..., "field": null}],
 "judge": ["plain criteria a strict reviewer can verify from the answer alone, 1-5"]}
Allowed check types: max_chars, min_chars, max_words, min_words, max_lines, must_include, must_not_include,
regex, min_hashtags, max_hashtags, no_emoji, first_line_max_words. Use checks only for things that are
certainly required. Keep everything short."""

CHECK_TYPES = {"max_chars", "min_chars", "max_words", "min_words", "max_lines", "must_include", "must_not_include",
               "regex", "not_regex", "min_hashtags", "max_hashtags", "no_emoji", "first_line_max_words",
               "fields", "json_list_min"}


def validate_schematic(obj):
    """Returns (Spec, None) or (None, error). Bad checks are dropped, not trusted."""
    if not isinstance(obj, dict):
        return None, "not a JSON object"
    steps = [str(s) for s in obj.get("steps") or [] if str(s).strip()][:8]
    judge = [str(s) for s in obj.get("judge") or [] if str(s).strip()][:6]
    checks = []
    for c in obj.get("checks") or []:
        if not isinstance(c, dict) or c.get("type") not in CHECK_TYPES:
            continue
        if c["type"] in ("regex", "not_regex"):
            try:
                re.compile(str(c.get("value")))
            except re.error:
                continue
        if c["type"] not in ("must_include", "must_not_include", "regex", "not_regex", "no_emoji", "fields") \
                and not isinstance(c.get("value"), int):
            continue
        checks.append({k: c[k] for k in ("type", "value", "field") if c.get(k) is not None})
    if not steps:
        return None, "no steps"
    if not judge and not checks:
        return None, "no benchmarks"
    return Spec(goal=str(obj.get("goal") or "")[:300], steps=steps, checks=checks, judge=judge), None


# ------------------------------------------------------------------ pipeline
class Result(dict):
    """answer, passed, tier, tiers_tried, report, cached, calls."""
    __getattr__ = dict.get


class Brain:
    """backend(tier, messages, temperature, max_tokens) -> str. Raises when that tier is unavailable."""

    def __init__(self, backend, cache=None, available=None, higher_thought=True, judge_tier=None,
                 retries=1, log=None):
        self.backend, self.cache = backend, cache if cache is not None else Cache()
        self.available = available or (lambda tier: True)
        self.higher_thought, self.judge_tier, self.retries = higher_thought, judge_tier, retries
        self.log = log or (lambda msg: None)
        self.stats = {"calls": {t: 0 for t in TIERS}, "cache_hits": 0, "escalations": 0, "runs": 0}
        self.lock = threading.Lock()

    # -- model calls
    def ladder(self, start):
        """Tiers to try from `start` upward, skipping ones that are down; if all above are down, go down."""
        i = TIERS.index(start)
        up = [t for t in TIERS[i:] if self.available(t)]
        return up or [t for t in reversed(TIERS[:i]) if self.available(t)]

    def call(self, tier, messages, temperature=0.4, max_tokens=1200):
        last = None
        for t in self.ladder(tier):
            try:
                text = self.backend(t, messages, temperature, max_tokens)
                with self.lock:
                    self.stats["calls"][t] += 1
                return t, text
            except Exception as e:  # tier down mid-run: next one on the ladder
                last = e
                self.log(f"{t} failed ({e}); trying the next tier")
        raise RuntimeError(f"no model tier answered: {last}")

    # -- the critic
    def check(self, answer, spec):
        """All programmatic checks, then one judged call for the judge criteria. Returns (passed, report)."""
        report = []
        if spec.schema and not isinstance(answer, dict):
            report.append({"check": "reply is the required JSON object", "pass": False, "why": "not JSON"})
            return False, report
        for c in spec.checks:
            ok, why = run_check(c, answer)
            report.append({"check": describe(c), "pass": ok, "why": why})
        if spec.validate and all(r["pass"] for r in report):
            try:
                problems = list(spec.validate(answer) or [])
            except Exception as e:  # a validator that crashes on a malformed answer is a fail, not a pass
                problems = [f"answer could not be validated: {e}"]
            report += [{"check": "rule", "pass": False, "why": p} for p in problems]
        if spec.judge and all(r["pass"] for r in report):  # don't pay for a judge when a free check already failed
            tier = self.judge_tier or ("cloud_fast" if self.available("cloud_fast") else "local")
            try:
                _, raw = self.call(tier, judge_prompt(answer, spec.judge, spec.goal), 0.1, 600)
                verdicts = read_verdict(raw, len(spec.judge))
            except Exception as e:
                verdicts = [(False, f"critic unavailable: {e}")] * len(spec.judge)
            report += [{"check": c, "pass": ok, "why": why} for c, (ok, why) in zip(spec.judge, verdicts)]
        return all(r["pass"] for r in report), report

    # -- higher thought
    def schematize(self, prompt):
        key = digest("schematic", prompt)
        hit = self.cache.get(key)
        if hit:
            return Spec.from_dict(hit)
        try:
            _, raw = self.call("cloud_big", [{"role": "system", "content": SCHEMATIC_PROMPT},
                                             {"role": "user", "content": prompt[:8000]}], 0.2, 1200)
        except Exception as e:
            self.log(f"no schematic ({e})")
            return None
        spec, err = validate_schematic(parse_json(raw))
        if err:
            self.log(f"schematic rejected: {err}")
            return None
        self.cache.put(key, spec.to_dict(), "schematic")
        return spec

    # -- one full run
    def messages(self, prompt, spec, feedback=None, previous=None):
        system = "\n\n".join(x for x in (spec.system, spec.instructions()) if x) or "Be direct and correct."
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        if feedback:
            shown = previous if isinstance(previous, str) else json.dumps(previous, ensure_ascii=False)
            msgs += [{"role": "assistant", "content": shown[:4000]},
                     {"role": "user", "content": "A reviewer found these problems:\n" + "\n".join(f"- {f}" for f in feedback)
                      + "\nFix every one and reply with the full corrected answer only."}]
        return msgs

    def run(self, prompt, spec=None, hint=None, use_cache=True):
        with self.lock:
            self.stats["runs"] += 1
        spec = spec or Spec()
        key = digest("answer", prompt, spec.to_dict())
        if use_cache:
            hit = self.cache.get(key)
            if hit is not None:
                with self.lock:
                    self.stats["cache_hits"] += 1
                return Result(hit, cached=True, calls=0)

        tier, score, why = route(prompt, hint, spec)
        self.log(f"route -> {tier} (score {score})")
        calls_before = sum(self.stats["calls"].values())

        # Higher Thought: the big model writes the benchmarks, a cheaper tier does the work.
        if tier == "cloud_big" and self.higher_thought and not (spec.steps or spec.checks or spec.judge):
            plan = self.schematize(prompt)
            if plan:
                plan.system, plan.schema = spec.system, spec.schema
                plan.temperature, plan.max_tokens = spec.temperature, spec.max_tokens
                plan.validate, plan.name = spec.validate, spec.name
                spec, tier = plan, "cloud_fast"
                self.log("Higher Thought schematic ready; executing on cloud_fast")

        temp = 0.4 if spec.temperature is None else spec.temperature
        tried, best = [], None
        start = tier
        for level in self.ladder(start):
            feedback, previous = None, None
            for attempt in range(self.retries + 1):
                used, raw = self.call(level, self.messages(prompt, spec, feedback, previous), temp, spec.max_tokens)
                tried.append(used)
                answer = parse_json(raw) if spec.schema else re.sub(r"<think>.*?(</think>|$)", "", raw, flags=re.S).strip()
                if spec.schema and answer is None:
                    answer = raw  # check() reports "not JSON"
                ok, report = self.check(answer, spec)
                fails = sum(not r["pass"] for r in report)
                if best is None or fails < best[0]:
                    best = (fails, answer, report, used)
                if ok:
                    result = Result(answer=answer, passed=True, tier=used, tiers_tried=tried, report=report)
                    if use_cache:
                        self.cache.put(key, dict(result))
                    return Result(result, cached=False, calls=sum(self.stats["calls"].values()) - calls_before)
                feedback = [f"{r['check']}: {r['why']}" for r in report if not r["pass"]]
                previous = answer
                self.log(f"{used} attempt {attempt + 1} failed {len(feedback)} check(s)")
            if level != self.ladder(start)[-1]:
                with self.lock:
                    self.stats["escalations"] += 1
        fails, answer, report, used = best
        return Result(answer=answer, passed=False, tier=used, tiers_tried=tried, report=report, cached=False,
                      calls=sum(self.stats["calls"].values()) - calls_before)


# ------------------------------------------------------------------ backends
def local_backend(base_url, model, api_key="lm-studio", timeout=900):
    """Any OpenAI-compatible local server (LM Studio, llama-server, Ollama)."""
    url = base_url.rstrip("/") + "/chat/completions"

    def call(messages, temperature, max_tokens):
        body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        req = urllib.request.Request(url, json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)["choices"][0]["message"].get("content") or ""
    return call


def local_up(base_url, timeout=2):
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/models", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def from_config(cfg, cloud=None, wake=None, log=None):
    """Brain wired to this PC: tier 'local' = config base_url, cloud tiers = hive.Cloud roles.

    config "brain": {"local_model": ..., "cloud_fast_role": "fast", "cloud_big_role": "lead",
                     "cache": "cache.db", "cache_days": 30, "higher_thought": true}
    """
    b = cfg.get("brain", {})
    local = local_backend(cfg["base_url"], b.get("local_model") or cfg["models"]["default"], cfg.get("api_key", "none"),
                          cfg.get("timeout_s", 900))
    roles = {"cloud_fast": b.get("cloud_fast_role", "fast"), "cloud_big": b.get("cloud_big_role", "lead")}
    up = {"local": (0, False)}

    def available(tier):
        if tier == "local":
            when, ok = up["local"]
            if time.time() - when > 30:  # don't ping the server before every call
                ok = local_up(cfg["base_url"])
                if not ok and wake and not (cloud and cloud.active):  # nothing else can answer: start the local model
                    wake()
                    ok = local_up(cfg["base_url"])
                up["local"] = (time.time(), ok)
            return up["local"][1]
        return bool(cloud and cloud.active)

    def backend(tier, messages, temperature, max_tokens):
        if tier == "local":
            return local(messages, temperature, max_tokens)
        if not (cloud and cloud.active):
            raise RuntimeError("NVIDIA is off")
        return cloud.chat(messages, roles[tier], temperature, max_tokens)

    cache = Cache(ROOT / b.get("cache", "cache.db"), b.get("cache_days", 30) * 86400)
    return Brain(backend, cache, available, b.get("higher_thought", True),
                 log=log or (lambda m: print(f"[brain] {m}", flush=True)))


def main(argv):
    cfg = config_loader.load(ROOT / "config.json")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "--route":
        tier, score, why = route(" ".join(argv[1:]))
        print(f"{tier} (score {score})\n  " + "\n  ".join(why))
        return 0
    if argv[0] == "--stats":
        b = cfg.get("brain", {})
        print(json.dumps(Cache(ROOT / b.get("cache", "cache.db")).stats()))
        return 0
    cloud = None
    try:
        import hive  # NVIDIA client with rate limiting and failover
        cloud = hive.Cloud()
    except Exception as e:
        print(f"[brain] NVIDIA client unavailable ({e}); local only")
    brain = from_config(cfg, cloud)
    r = brain.run(" ".join(argv))
    print(r.answer if isinstance(r.answer, str) else json.dumps(r.answer, indent=1, ensure_ascii=False))
    print(f"\n[{'passed' if r.passed else 'NOT passed'} · tier {r.tier} · cached {r.cached} · calls {r.calls}]")
    return 0 if r.passed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
