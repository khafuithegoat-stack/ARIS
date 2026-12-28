"""Groq, Gemini and Claude beside NVIDIA, the planned computer jobs, and thinking off for helpers. Local stand-in servers only."""
import json, sys, tempfile, threading, time, unittest, unittest.mock as mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import claude_link, coder, hands, hive  # noqa: E402
hive.HEALTH = Path(tempfile.mkdtemp()) / "h.json"
LISTS = {"nv": ["nvidia/nemotron-x"], "groq": ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.6-27b", "qwen/qwen3.8-27b", "whisper-large"],
         "gemini": ["models/gemini-3.5-flash-lite", "models/gemini-3.8-flash", "models/gemini-3.8-flash-image"],
         "claude": ["claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-haiku-4-5-20251001"]}


class Api(BaseHTTPRequestHandler):
    protocol_version, asked, fail = "HTTP/1.1", [], {}

    def log_message(self, *a): pass

    def out(self, code, b, kind="application/json", **h):
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(b)))
        for k, v in h.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self.out(200, json.dumps({"data": [{"id": i} for i in LISTS[self.path.split("/")[1]]]}).encode())

    def do_POST(self):
        who, body = self.path.split("/")[1], json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Api.asked.append((who, self.path, dict(self.headers), body))
        if who in Api.fail:
            return self.out(Api.fail[who], b"{}", retry_after="7")
        if who == "claude":
            ev = [{"type": "message_start", "message": {"usage": {"input_tokens": 1000, "output_tokens": 1, "cache_read_input_tokens": 0}}}, {"type": "ping"},
                  {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
                  {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "x"}},
                  {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
                  {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "from claude"}}]
            if body.get("tools"):
                ev += [{"type": "content_block_start", "index": 2, "content_block": {"type": "tool_use", "id": "t1", "name": "read_file", "input": {}}},
                       {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "{\"path\": "}},
                       {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "\"a.txt\"}"}}]
            ev += [{"type": "message_delta", "delta": {"stop_reason": "tool_use" if body.get("tools") else "end_turn"}, "usage": {"output_tokens": 100}}, {"type": "message_stop"}]
        else:
            ev = [{"choices": [{"delta": {"content": f"from {who}"}}]}, {"choices": [{"delta": {}, "finish_reason": "stop"}]}]
        self.out(200, b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in ev), "text/event-stream")


srv = ThreadingHTTPServer(("127.0.0.1", 0), Api); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
ROOT = f"http://127.0.0.1:{srv.server_port}"
KEYS = {"ARIS_GROQ_KEY": "g", "ARIS_GEMINI_KEY": "m", "CLAUDE_EDITOR_API_KEY": "c"}


class Extra(unittest.TestCase):
    def setUp(self):
        Api.asked.clear(); Api.fail.clear()
        self.keys = dict(KEYS)
        extra = json.loads(json.dumps(hive.CFG["cloud"]["extra"]))
        for n, x in extra.items():
            x["base_url"] = f"{ROOT}/{n}"
        for p in (mock.patch.dict(hive.CFG["cloud"], extra=extra, base_url=ROOT + "/nv", rpm=1000), mock.patch.dict(hive.CFG, claude={"on": True}), mock.patch.object(hive, "saved_key", lambda n: self.keys.get(n, ""))):
            p.start(); self.addCleanup(p.stop)
        self.c = hive.Cloud(); self.c.key, self.c.on, self.c.health = "k", True, {"nvidia/nemotron-x": 2.5}
        d = Path(tempfile.mkdtemp())
        self.c.purse = claude_link.Purse(d / "shared.json", d / "own.json", 24, 1)

    def ask(self, role="quick", text="hi", **kw):
        return self.c.chat([{"role": "system", "content": "s"}, {"role": "user", "content": text}], role, .4, 500, **kw)

    def test_who_does_what(self):
        self.assertEqual(self.c.pick("queen")[0], "claude:claude-opus-5-6")
        self.assertEqual(self.c.pick("critic")[0], "claude:claude-sonnet-5-6")
        self.assertEqual(self.c.pick(self.c.c["quick"])[0], "groq:qwen/qwen3.8-27b")
        self.assertIn("claude:claude-haiku-5-5", self.c.pick("coder")[:3])
        self.assertFalse([m for m in self.c.pick("step") + self.c.pick("plan_pc") if m.startswith("gemini") and self.c.pick("step").index(m) < 2])

    def test_works_without_an_nvidia_key_and_without_any_extra_key(self):
        self.c.key = ""; self.assertTrue(self.c.active); self.assertEqual(self.ask("queen"), "from claude")
        self.keys.clear(); self.c.seen = 0; self.assertFalse(self.c.active)
        self.c.key = "k"; self.assertEqual(self.ask("queen"), "from nv")

    def test_claude_is_never_used_until_switched_on(self):
        for off in ({}, {"on": False}, {"on": "yes"}):
            hive.CFG["claude"] = off
            for role in list(self.c.c["roles"]) + [self.c.c["quick"], "queen", "lead", "fixer", "critic", "step", "plan_pc"]:
                self.assertFalse([m for m in self.c.pick(role) if m.startswith("claude")], role)
            self.ask("queen"); self.ask(self.c.c["quick"]); self.c.step([{"role": "user", "content": "x"}])
            with self.assertRaises(hive.NoRoom):
                list(self.c.sse({"model": "claude:claude-haiku-5-5", "messages": []}))
        self.assertNotIn("claude", {a[0] for a in Api.asked})
        self.assertIn("off", self.c.extras()[2]["note"])
        self.keys = {"CLAUDE_EDITOR_API_KEY": "c"}; self.c.seen, self.c.key = 0, ""
        self.assertFalse(self.c.active)  # a Claude key alone doesn't count while it is off

    def test_claude_request_shape(self):
        self.ask("queen")
        who, path, head, body = Api.asked[0]
        self.assertEqual((path, head["x-api-key"], head["anthropic-version"], body["model"]), ("/claude/messages", "c", "2023-06-01", "claude-opus-5-6"))
        self.assertNotIn("temperature", body); self.assertNotIn("output_config", body); self.assertNotIn("Authorization", head)
        self.assertEqual(body["system"][-1]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(len(Api.asked), 1)  # the paid model isn't raced

    def test_thinking_off_in_each_providers_words(self):
        body = {"messages": [{"role": "user", "content": "x"}], "max_tokens": 50, "chat_template_kwargs": {"enable_thinking": False}}
        for m in ("groq:qwen/qwen3.8-27b", "groq:openai/gpt-oss-20b", "gemini:gemini-3.8-flash", "claude:claude-haiku-5-5", "claude:claude-opus-5-6", "nvidia/nemotron-x"):
            list(self.c.sse(dict(body, model=m)))
        q, o, g, h, p, n = [a[3] for a in Api.asked]
        self.assertEqual((q["reasoning_effort"], o["reasoning_effort"], g["reasoning_effort"]), ("none", "low", "minimal"))
        self.assertEqual((h["thinking"], h["output_config"]), ({"type": "disabled"}, {"effort": "low"}))
        self.assertEqual((p.get("thinking"), p["output_config"]), (None, {"effort": "low"}))
        self.assertEqual(n["chat_template_kwargs"], {"enable_thinking": False})
        self.assertFalse(any("chat_template_kwargs" in x for x in (q, o, g, h, p)))

    def test_spending_is_counted_and_stops(self):
        self.ask("queen")
        self.assertAlmostEqual(self.c.purse.today(), (1000 * 4 + 100 * 20) / 1e6)
        self.assertAlmostEqual(self.c.purse.total(), self.c.purse.today())
        self.c.purse.per_day = .001
        self.assertFalse(any(m.startswith("claude") for m in self.c.pick("queen")))
        self.c.purse.per_day = 1; self.c.purse.shared.write_text('{"usd": 24.5}')  # the video editor spent it
        self.assertFalse(any(m.startswith("claude") for m in self.c.pick("queen")))

    def test_free_limits_are_respected_before_they_are_hit(self):
        m = "groq:qwen/qwen3.8-27b"
        self.assertTrue(self.c.room(m, {"messages": [], "max_tokens": 500}))
        self.assertFalse(self.c.room(m, {"messages": [{"content": "x" * 30000}], "max_tokens": 500}))
        for _ in range(10):
            self.c.turn(m, {"messages": [], "max_tokens": 5})
        with self.assertRaises(hive.NoRoom):
            self.c.turn(m, {"messages": [], "max_tokens": 5})
        self.assertTrue(self.c.room("groq:openai/gpt-oss-120b"))  # each model has its own allowance

    def test_failures_move_on(self):
        Api.fail.update(groq=429, claude=401)
        self.assertIn(self.ask(self.c.c["quick"]), ("from gemini", "from nv"))
        self.assertLess(max((t for m, t in self.c.dead.items() if m.startswith("groq")), default=0) - time.time(), 10)
        self.c.pick("queen"); self.ask("queen")
        self.assertGreater(self.c.down.get("claude", 0), time.time())

    def test_nvidia_down_doesnt_stop_the_others(self):
        self.c.c = dict(self.c.c, base_url="http://127.0.0.1:9/v1"); self.c.ids = None
        self.assertEqual(self.ask("queen"), "from claude")

    def test_testing_models_never_touches_the_small_allowances(self):
        self.c.test(); self.assertEqual({a[0] for a in Api.asked}, {"nv"})
        self.assertIn("groq:qwen/qwen3.8-27b", self.c.pick("fast")[:2])

    def test_code_tools_through_claude_and_history_from_others(self):
        b, tools = coder.Brain(self.c), [{"type": "function", "function": {"name": "read_file", "description": "d", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}]
        old = [{"role": "system", "content": "s"}, {"role": "user", "content": "go"},
               {"role": "assistant", "content": "", "tool_calls": [{"id": "a", "type": "function", "extra_content": {"google": {}}, "function": {"name": "read_file", "arguments": "{\"path\": \"b\"}"}},
                                                                    {"id": "b", "type": "function", "function": {"name": "read_file", "arguments": "broken"}}]},
               {"role": "tool", "tool_call_id": "a", "content": "one"}, {"role": "tool", "tool_call_id": "b", "content": ""}]
        m = b.ask(old, tools, "lead")
        self.assertEqual((m["content"], m["tool_calls"][0]["function"]), ("from claude", {"name": "read_file", "arguments": "{\"path\": \"a.txt\"}"}))
        sent = Api.asked[0][3]
        self.assertEqual([x["role"] for x in sent["messages"]], ["user", "assistant", "user"])
        self.assertEqual([x["type"] for x in sent["messages"][2]["content"]], ["tool_result", "tool_result"])
        self.assertEqual(sent["tools"][0]["input_schema"]["type"], "object")


class Planned(unittest.TestCase):
    def test_script_rules(self):
        h = hands.Hands(None, None, mock.Mock(), tempfile.mkdtemp())
        h.plan = lambda g: [{"action": "open_app", "args": {"name": "Notepad"}}, {"action": "format_disk", "args": {}}]
        self.assertEqual([s["action"] for s in h.script("x")], ["open_app"])
        h.plan = lambda g: [{"action": "done", "args": {"summary": "did it"}}]
        self.assertEqual(h.script("x"), [])
        h.plan = mock.Mock(side_effect=RuntimeError()); self.assertEqual(h.script("x"), [])

    def test_a_buttons_words_become_its_number(self):
        h = hands.Hands(None, None, mock.Mock(), tempfile.mkdtemp())
        h.table = {1: {"name": "Share", "kind": "Button"}, 2: {"name": "Search in Drive", "kind": "Edit"}, 3: {"name": "Budget 2027 Google Sheets", "kind": "ListItem"},
                   4: {"name": "Notes A", "kind": "ListItem"}, 5: {"name": "Notes B", "kind": "ListItem"}}
        self.assertEqual((h.number("Share", "press"), h.number("budget 2027", "press"), h.number("search", "fill")), (1, 3, 2))
        self.assertIsNone(h.number("notes", "press"))   # two fit and nobody to ask: a model looks
        h.match = lambda words, names: names[1]; self.assertEqual(h.number("notes", "press"), 5)
        h.match = lambda words, names: "9 made up"; self.assertIsNone(h.number("notes", "press"))
        self.assertIsNone(h.next([{"action": "press", "args": {"item": "Delete everything"}}]))

    def test_passwords_are_never_asked_for_or_typed(self):
        h = hands.Hands(None, None, mock.Mock(), tempfile.mkdtemp()); h.goal = "log in with my password hunter2"
        self.assertIn("never type", h.use("type_text", {"window": "x", "text": "hunter2"}, {"thought": ""}, mock.Mock())[0])


if __name__ == "__main__":
    unittest.main()
