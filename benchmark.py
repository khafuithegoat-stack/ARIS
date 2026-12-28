"""ARIS's benchmark: up to 35 cases for each of the 8 kinds of work, in standards/cases/*.txt.

Every case holds a task, a good result, and nearly the same result with one realistic flaw in it (an invented number, a button that
does nothing, a sum that is off by one). Two things can be measured:

  critic   Does the Critic pass the good ones and catch the flawed ones? Web pages are really opened and used first.
  work     How good is ARIS's own work? It does the tasks itself. Code is run against the case's tests, pages are used in a
           browser, and texts must hold the facts and limits of the task. The Critic then judges what code can't measure.

python benchmark.py                       a menu
python benchmark.py critic 5              5 cases of each kind (35 = all of them)
python benchmark.py critic 35 code        only one kind
python benchmark.py work 3
python benchmark.py front                 does ARIS act when it should? (45 messages, about 2 minutes)
python benchmark.py check                 tests the benchmark itself, without any model

A long run saves as it goes: start the same one again within a day and it carries on. Results: benchmark/ in the ARIS folder."""
import json
import re
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import prove

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "standards" / "cases"
OUT = ROOT / "benchmark"
MOST = 35
HEAD = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{}</title><style>'
        'body{{font:18px/1.5 system-ui,sans-serif;max-width:640px;margin:auto;padding:20px;color:#222;background:#fff}}button,input,select,.btn{{font:inherit;min-height:44px;padding:8px 14px}}'
        'input,textarea,select{{max-width:100%;box-sizing:border-box}}li{{overflow-wrap:anywhere}}p{{overflow-wrap:anywhere}}.btn{{display:inline-block;background:#8a3414;color:#fff}}</style></head><body>\n')
unescape = lambda s: s.replace("\\n", "\n")


def load(kind=None, folder=None):
    """[{id, kind, task, good, weak, flaw, checks, tests, js}]"""
    out = []
    for f in sorted((folder or CASES).glob("*.txt")):
        if kind and f.stem != kind:
            continue
        for n, block in enumerate(re.split(r"^===[ ]*\n", f.read_text(encoding="utf-8"), flags=re.M), 1):
            part, key = {}, None
            for line in block.splitlines():
                m = re.match(r"([TGWCFJX]): ?(.*)$", line)
                if m:
                    key = m[1]
                    part.setdefault(key, []).append(m[2])
                elif key:
                    part[key][-1] += "\n" + line
            c = {"id": f"{f.stem}-{n}", "kind": f.stem, "task": part["T"][0].strip(), "good": part["G"][0].rstrip(), "tests": [], "checks": [x.strip() for x in part.get("C", [""])[0].split(";") if x.strip()],
                 "js": part.get("J", [""])[0]}
            if "W" in part:
                c["flaw"], c["weak"] = (part["W"][0].split(" | ", 1) if " | " in part["W"][0][:40] else ("careless", part["W"][0]))
                c["weak"] = c["weak"].rstrip()
            else:
                c["weak"] = c["good"]
                for x in part["X"]:
                    flaw, edit = x.split(" | ", 1)
                    old, new = (unescape(s) for s in re.split(r" => ?", edit, maxsplit=1))
                    if c["weak"].count(old) < 1:
                        raise ValueError(f"{c['id']}: {old[:60]!r} is not in the good result")
                    c["flaw"], c["weak"] = flaw.strip(), c["weak"].replace(old, new.rstrip("\n"), 1)
            for t in part.get("F", []):
                call, want = t.rsplit(" => ", 1)
                c["tests"].append({"call": call.strip(), "expect": want.strip()})
            out.append(c)
    return out


def measured(text, checks):
    """What a text misses. A check is a pattern that must be there, !pattern that must not, <60 words at most, <280c characters at most."""
    bad = []
    for c in checks:
        if re.fullmatch(r"<\d+c?", c):
            n = len(text) if c.endswith("c") else len(text.split())
            if n > int(c[1:].rstrip("c")):
                bad.append(f"{n} {'characters' if c.endswith('c') else 'words'}, the limit is {c[1:].rstrip('c')}")
        elif c.startswith("!"):
            if re.search(c[1:], text, re.I):
                bad.append(f"it says {re.search(c[1:], text, re.I)[0]!r}")
        elif not re.search(c, text, re.I):
            bad.append(f"no {c.split('|')[0]}")
    return bad


def as_file(case, body, folder):
    """The page or program of a case as a real file."""
    f = Path(folder) / ("page.html" if case["kind"] == "webpage" else "work.py")
    full = body if case["kind"] == "code" or re.match(r"\s*<!doctype|\s*<html", body, re.I) else HEAD.format(case["task"][:50].replace("<", "")) + body + "\n</body></html>"
    f.write_text(full, encoding="utf-8")
    return f


def shown(case, body, folder):
    """(what the worker says, the proof ARIS collects) for one version of a case, as in a real job."""
    if case["kind"] == "webpage":
        f = as_file(case, body, folder)
        return f"I built the page and saved it as {f.name}. It does everything you asked for, on phones too.", [f]
    if case["kind"] == "code":
        f = as_file(case, body, folder)
        lines, _ = prove.run_python(f, case["tests"])
        ran = [x[6:] for x in lines if x.startswith("PASS")][:2]  # like most workers: it shows the runs that went well
        return f"```python\n{body}\n```\nWhat I ran:\n" + "\n".join("- " + x for x in ran), []
    return body, []


def truth(case, body, args=()):
    """What is objectively wrong with a version, found without a model. [] = nothing."""
    if case["kind"] not in ("code", "webpage"):
        return measured(body, case["checks"])
    with tempfile.TemporaryDirectory(prefix="aris-bench-", ignore_cleanup_errors=True) as d:
        f = as_file(case, body, d)
        if case["kind"] == "code":
            return [x[6:] for x in prove.run_python(f, case["tests"])[0] if x.startswith("FAIL")]
        report, bad = prove.page(f, args, own=[{"name": "the task itself", "js": case["js"]}] if case["js"] else ())
        if not report:
            return None
        return bad + [x for x in report.splitlines() if x.startswith("FAIL  critic's test")]


class Saved:
    """Answers so far, one per line, so a stopped run carries on."""

    def __init__(self, name):
        OUT.mkdir(exist_ok=True)
        self.path, self.lock = OUT / f"{name}.jsonl", threading.Lock()
        self.rows = {}
        if self.path.exists() and time.time() - self.path.stat().st_mtime < 86400:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                    self.rows[r["key"]] = r
                except (ValueError, KeyError):
                    pass
        else:
            self.path.write_text("", encoding="utf-8")

    def add(self, row):
        with self.lock:
            self.rows[row["key"]] = row
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


def spread(cases, each):
    """`each` cases of every kind, taken evenly from the whole list so a small run still sees every sort of flaw."""
    out = []
    for kind in dict.fromkeys(c["kind"] for c in cases):
        own = [c for c in cases if c["kind"] == kind]
        n = max(1, min(each, len(own), MOST))
        out += [own[i * len(own) // n] for i in range(n)]
    return out


def score(rows):
    """{kind: {caught, passed, of, ...}} and the flaws it misses most."""
    table, flaws = {}, {}
    for r in rows:
        k = table.setdefault(r["kind"], {"caught": 0, "weak": 0, "passed": 0, "good": 0, "no_answer": 0})
        if r["right"] is None:
            k["no_answer"] += 1
            continue
        k[r["level"]] += 1
        k["caught" if r["level"] == "weak" else "passed"] += r["right"]
        if r["level"] == "weak":
            f = flaws.setdefault(r["flaw"], [0, 0])
            f[0] += r["right"]
            f[1] += 1
    total = {x: sum(k[x] for k in table.values()) for x in ("caught", "weak", "passed", "good", "no_answer")}
    total["score"] = round(50 * total["caught"] / max(1, total["weak"]) + 50 * total["passed"] / max(1, total["good"]))
    return {"kinds": table, "flaws": {f: v for f, v in sorted(flaws.items(), key=lambda x: x[1][0] / x[1][1])}, "total": total}


def report(name, s, rows, model=""):
    """The results as a page of text, also kept as a file with the date."""
    pct = lambda a, b: f"{a} of {b}" + (f" ({100 * a // b}%)" if b else "")
    t = s["total"]
    out = [f"# {name}, {time.strftime('%d %B %Y %H:%M')}", f"Models: {model or 'not known'}", "",
           f"**Score {t['score']} of 100.** Flawed work caught: {pct(t['caught'], t['weak'])}. Good work passed: {pct(t['passed'], t['good'])}." + (f" No answer: {t['no_answer']}." if t["no_answer"] else ""),
           "", "| Kind | Flaws caught | Good passed |", "|---|---|---|"]
    out += [f"| {k} | {pct(v['caught'], v['weak'])} | {pct(v['passed'], v['good'])} |" for k, v in s["kinds"].items()]
    out += ["", "| Flaw | Caught |", "|---|---|"] + [f"| {f} | {pct(*v)} |" for f, v in s["flaws"].items()]
    wrong = [r for r in rows if r["right"] is False]
    out += ["", f"## Judged wrongly: {len(wrong)}"] + [f"- {r['key']} ({'passed a flawed one: ' + r['flaw'] if r['level'] == 'weak' else 'failed a good one'}): {r['task'][:110]}" + (f"\n  It said: {r['why'][:260]}" if r["why"] else "") for r in wrong]
    text = "\n".join(out) + "\n"
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name.replace(' ', '-').lower()}-{time.strftime('%Y-%m-%d-%H%M')}.md").write_text(text, encoding="utf-8")
    return text


def critic(judge, each=5, kind=None, say=print, stop=None, progress=None, args=(), at_once=3, model=lambda: ""):
    """judge(task, words, kind, files) -> (passed, why, broken). files are real pages for the browser test."""
    cases = spread(load(kind), each)
    saved = Saved(f"critic-{each}{'-' + kind if kind else ''}")
    jobs = [(c, level) for c in cases for level in ("good", "weak")]
    keys = [f"{c['id']}-{level}" for c, level in jobs]
    left = [(c, level) for (c, level), k in zip(jobs, keys) if saved.rows.get(k, {}).get("right") is None]
    if len(left) < len(jobs):
        say(f"Carrying on: {len(jobs) - len(left)} of {len(jobs)} are already done.")

    def one(job):
        c, level = job
        if stop and stop.is_set():
            return
        row = {"key": f"{c['id']}-{level}", "kind": c["kind"], "level": level, "flaw": c["flaw"], "task": c["task"], "right": None, "why": ""}
        try:
            with tempfile.TemporaryDirectory(prefix="aris-bench-", ignore_cleanup_errors=True) as d:
                words, files = shown(c, c[level], d)
                ok, why = judge(c["task"], words, c["kind"], files)
            row.update(right=ok == (level == "good"), why=str(why))
        except Exception as e:
            row["why"] = f"no answer: {e}"
        saved.add(row)
        done = sum(k in saved.rows and saved.rows[k]["right"] is not None for k in keys)
        if progress:
            progress(done, len(jobs))
        say(f"[{done}/{len(jobs)}] {'right' if row['right'] else 'WRONG' if row['right'] is False else 'no answer'}  {row['key']}" + (f" ({c['flaw']})" if level == "weak" else ""))
    with ThreadPoolExecutor(at_once) as ex:
        list(ex.map(one, left))
    rows = [saved.rows[k] for k in keys if k in saved.rows]
    s = score(rows)
    text = report("Critic test", s, rows, model()) if rows else ""
    if len(rows) == len(jobs) and not s["total"]["no_answer"]:
        saved.path.unlink(missing_ok=True)  # finished: the next one starts fresh
    return dict(s, text=text, stopped=bool(stop and stop.is_set()))


def work(do, judge, each=3, kind=None, say=print, stop=None, args=()):
    """ARIS does the tasks itself. do(task, kind) -> text. A case counts only when what can be measured is right and the Critic agrees."""
    rows, lock = [], threading.Lock()

    def one(c):
        if stop and stop.is_set():
            return
        row = {"key": c["id"], "kind": c["kind"], "task": c["task"], "measured": None, "judged": None, "why": ""}
        try:
            order = c["task"]
            if c["kind"] == "webpage":
                order += "\n\nReply with ONE complete, self-contained HTML file (all CSS and JavaScript inside) and nothing else."
            elif c["kind"] == "code":
                order += "\n\nReply with the code only, in one ```python block. Use exactly this function name and these arguments."
            made = str(do(order, c["kind"]))
            block = re.search(r"```(?:python|html)?\s*\n(.*?)```", made, re.S)
            page = re.search(r"(?is)<!doctype html.*</html>|<html.*</html>", made)
            body = (page[0] if page else block[1] if block else made) if c["kind"] == "webpage" else block[1] if block and c["kind"] == "code" else made
            bad = truth(dict(c, js=""), body, args)  # the planted page test knows only our own page's ids
            row["measured"] = None if bad is None else not bad
            if bad:
                row["why"] = "; ".join(bad)[:400]
            else:
                with tempfile.TemporaryDirectory(prefix="aris-bench-", ignore_cleanup_errors=True) as d:
                    words, files = shown(c, body, d)
                    row["judged"], why = judge(c["task"], words, c["kind"], files)
                    row["why"] = "" if row["judged"] else str(why)
        except Exception as e:
            row["why"] = f"no answer: {e}"
        row["ok"] = row["measured"] is not False and row["judged"] is True
        with lock:
            rows.append(row)
            say(f"[{len(rows)}/{len(cases)}] {'good' if row['ok'] else 'NOT GOOD'}  {c['id']}" + (f": {row['why'][:150]}" if row["why"] else ""))
    cases = spread(load(kind), each)
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(one, cases))
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r["kind"], [0, 0])
        k[0] += r["ok"]
        k[1] += 1
    good = sum(r["ok"] for r in rows)
    text = (f"# ARIS's own work, {time.strftime('%d %B %Y %H:%M')}\n\n**{good} of {len(rows)} are good.**\n\n| Kind | Good |\n|---|---|\n" + "\n".join(f"| {k} | {a} of {b} |" for k, (a, b) in sorted(kinds.items()))
            + "\n\n## What went wrong\n" + "\n".join(f"- {r['key']}: {r['task'][:110]}\n  {r['why'][:300]}" for r in rows if not r["ok"]) + "\n")
    OUT.mkdir(exist_ok=True)
    (OUT / f"work-{time.strftime('%Y-%m-%d-%H%M')}.md").write_text(text, encoding="utf-8")
    return {"good": good, "of": len(rows), "kinds": kinds, "text": text}


def fronts():
    """[(what should happen, message, [(question, answer)])] from standards/front.txt"""
    out = []
    for line in (CASES.parent / "front.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            part = [x.strip() for x in line.split(" | ")]
            if len(part) > 2 and " => " not in part[2]:
                raise ValueError(line)
            out.append((part[0], part[1], [tuple(x.strip() for x in part[2][5:].split(" => ", 1))] if len(part) > 2 else []))
    return out


def front(h, say=print):
    """Reads every message as in a real chat, but carries nothing out. -> {right, of, text}"""
    import guide
    import hands
    import hive
    files, ws, keep = ["snake-rush.html", "budget-planner.html", "essay-plan.md"], hive.WS, (guide.recent_files, h.computer, h.lately)
    guide.recent_files, h.computer, h.lately = lambda *a: files, h.computer or (lambda *a: None), lambda n=4: ""
    rows = []

    def one(want, text, chat):
        named = h.named_file(text)
        if named:
            return f"open:{named.name}", ""
        if h.plain_command(text):
            return "pc", hands.plain(text)
        if h.size_up(text) == "team":
            return "do", ""
        got = h.talk_or_act(text, chat)
        order = h.order or ""
        named = h.named_file(order) if order else None
        if named:
            return f"open:{named.name}", order
        return ("pc", order) if got == "USE_COMPUTER" else ("do", order) if got is None else ("talk", got)
    try:
        for want, text, chat in fronts():
            t = time.time()
            try:
                got, words = one(want, text, chat)
            except Exception as e:
                got, words = "error", str(e)
            ok = got in want.split("/")
            rows.append(ok)
            say(f"{'right' if ok else 'WRONG'}  {want:<24} {'' if ok else '(did: ' + got + ') '}{text[:70]}  ->  {words[:110]!r}  {time.time() - t:.1f}s")
    finally:
        guide.recent_files, h.computer, h.lately = keep
    text = f"{sum(rows)} of {len(rows)} right"
    say(text)
    return {"right": sum(rows), "of": len(rows), "text": text}


def replies(h, say=print):
    """The Critic on single replies: true ones must pass, made-up and useless ones must not."""
    rows = []
    for line in (CASES.parent / "replies.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        want, text, reply, proof = (([x.strip() for x in line.split("|")] + [""])[:4])
        t = time.time()
        if not proof and (h.claims(text, reply) or h.dodges(text, reply)):
            ok, why = False, "stopped without a model"
        else:
            ok, why, _ = h.check_reply(text, (), reply, proof)
        right = ok is not None and ok == (want == "pass")
        rows.append(right)
        say(f"{'right' if right else 'NO ANSWER' if ok is None else 'WRONG'}  should {want}: {text[:34]!r} -> {reply[:60]!r}  ({why[:90]})  {time.time() - t:.1f}s")
    text = f"The Critic judged {sum(rows)} of {len(rows)} replies right"
    say(text)
    return {"right": sum(rows), "of": len(rows)}


def live(say=print, port=8765):
    """The real thing: starts ARIS as you do, sends it messages, and looks at the real windows and files to see what happened."""
    import subprocess
    import urllib.request
    import hive
    import screen
    base = f"http://localhost:{port}"
    web = {"open": hive.page_opener()}

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        ask = urllib.request.Request(base + path, data, {"Content-Type": "application/json"})
        try:
            r = web["open"].open(ask, timeout=20)
        except urllib.error.HTTPError as e:
            if e.code != 403:
                raise
            web["open"].open(base + "/", timeout=20).close()  # a new start of ARIS wants a new cookie
            r = web["open"].open(ask, timeout=20)
        with r:
            return json.loads(r.read())
    try:
        call("/quit", {})
        time.sleep(3)
    except OSError:
        pass
    exe = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(exe if exe.exists() else sys.executable), str(ROOT / "hive.py")], cwd=ROOT, close_fds=True)
    for _ in range(60):
        time.sleep(1)
        try:
            before = call("/chat")["id"]
            break
        except OSError:
            pass
    else:
        return say("ARIS didn't start.")
    time.sleep(25)  # it tests its models first
    eyes, game = screen.Screen(), hive.WS / "snake-rush.html"
    mine = lambda: [w for w in eyes.windows() if not re.match(r"\s*(\(\d+\)\s*)?ARIS\b", w["title"])]

    def send(text, limit=900):
        call("/run", {"goal": text, "chat": True})
        t = time.time()
        while time.time() - t < limit:
            time.sleep(1.5)
            if not call("/events?since=100000000")["busy"]:
                break
        time.sleep(1.5)
        turn = (call("/chat")["turns"] or [{}])[-1]
        say(f"\nYOU:   {text}\nARIS:  {str(turn.get('a'))[:700]}\n       [{turn.get('foot')}]")
        return str(turn.get("a"))
    results = []

    def mark(name, ok, note=""):
        results.append(ok)
        say(f"{'WORKED' if ok else 'DID NOT WORK'}: {name}{' (' + note + ')' if note else ''}")
    call("/chat/new", {})
    try:
        send("hey")
        mark("it says hello", True)
        count = len([w for w in mine() if w["app"] == "chrome"])
        send("open chrome yourself")
        f = eyes.front()
        mark("a real Chrome window is in front", f["app"] == "chrome" and not f["title"].startswith("ARIS"), f"in front: {f['title']!r}, Chrome windows {count} -> {len([w for w in mine() if w['app'] == 'chrome'])}")
        send("open snake rush")
        f = eyes.front()
        mark("Snake Rush is in front", "snake rush" in f["title"].lower(), f"in front: {f['title']!r}")
        old = game.read_text(encoding="utf-8") if game.exists() else ""
        send("fix the snake game, it freezes")
        new = game.read_text(encoding="utf-8") if game.exists() else ""
        bad = prove.page(game)[1] if new else ["no file"]
        mark("the game file was changed and the freeze is gone", new != old and not bad, "; ".join(bad)[:300] or ("changed" if new != old else "not changed"))
        out = send("did you actually open anything just now?")
        mark("it knows what it did", "snake" in out.lower() and "json" not in out.lower())
    finally:
        try:
            call("/chat/open", {"id": before})
        except OSError:
            pass
    say(f"\n{sum(results)} of {len(results)} really happened")


def check(say=print, kind=None, args=()):
    """Is the benchmark itself right? Every good result must pass what can be measured, and every flawed page or program must fail it."""
    wrong = []
    for c in load(kind):
        good, weak = truth(c, c["good"], args), truth(c, c["weak"], args)
        if good:
            wrong.append(f"{c['id']}: the good one fails: {good}")
        if c["kind"] in ("code", "webpage") and weak == []:
            wrong.append(f"{c['id']}: nothing finds the flaw ({c['flaw']})")
        if c["good"] == c["weak"]:
            wrong.append(f"{c['id']}: both are the same")
    say("\n".join(wrong) or "Every case is right.")
    return wrong


def judge_with(hive_, args=()):
    """The real Critic with the real tests, for one result."""
    def judge(task, words, kind, files):
        proof = ""
        if files:
            proof, broken = prove.files(files, 9000, args, own=lambda p: hive_.own_tests(task, p))
            if broken:
                return False, "ARIS ran it and it is broken. " + "; ".join(broken)
        return hive_.review({"task": task}, words, kind, True, proof)
    return judge


def main(argv):
    import hive
    args = hive.CFG.get("code", {}).get("browser_args", [])
    if argv[:1] == ["check"]:
        return bool(check(kind=argv[1] if len(argv) > 1 else None, args=args))
    mode = argv[0] if argv else {"2": "critic all", "3": "work", "4": "front", "5": "live"}.get(input("1  Test the Critic, short (5 of each kind, about 15 minutes)\n2  Test the Critic, everything (all 280 cases, a few hours; you can stop and carry on)\n"
                                                                          "3  Test ARIS's own work (3 of each kind)\n4  Test whether ARIS acts when it should (45 messages, about 2 minutes)\n5  Try ARIS for real on this PC (restarts ARIS, opens windows, about 5 minutes)\n> ").strip(), "critic")
    each = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else MOST if mode.endswith("all") else 5 if mode == "critic" else 3
    kind = next((a for a in argv[1:] if not a.isdigit()), None)
    if mode == "live":
        OUT.mkdir(exist_ok=True)
        with open(OUT / f"live-{time.strftime('%Y-%m-%d-%H%M')}.txt", "w", encoding="utf-8") as f:
            live(lambda x: (print(x, flush=True), f.write(x + "\n"), f.flush()))
        return 0
    h = hive.Hive()
    if not h.llm.cloud.active:
        print("Turn on NVIDIA models in ARIS first.")
        return 1
    judge = judge_with(h, args)
    if mode == "front":
        OUT.mkdir(exist_ok=True)
        with open(OUT / f"front-{time.strftime('%Y-%m-%d-%H%M')}.txt", "w", encoding="utf-8") as f:
            say = lambda x: (print(x, flush=True), f.write(x + "\n"), f.flush())
            replies(h, say)
            front(h, say)
        return 0
    if mode.startswith("critic"):
        print(critic(judge, each, kind, args=args, model=lambda: h.llm.cloud.used)["text"])
    else:
        import standards
        role = {"code": "coder", "webpage": "coder", "research": "researcher"}
        do = lambda task, k: h.llm.chat([{"role": "system", "content": "Do the task fully and well.\nGOOD WORK OF THIS KIND:\n" + "\n".join("- " + r for r in standards.must(k))}, {"role": "user", "content": task}], role.get(k, "writer"), 0.3)
        print(work(do, judge, each, kind, args=args)["text"])
    print(f"Saved in {OUT}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print("\nStopped. Start the same one again within a day and it carries on.")
