"""Regression coverage for the backend hardening findings. Offline, no live models required."""
import json
import http.client
import io
import threading
import sys
import tempfile
import zipfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hive  # noqa: E402
from eventlog import EventLog  # noqa: E402
from serverguard import BoundedThreadingHTTPServer, parse_json_body, request_allowed  # noqa: E402
from tasks import Tasks  # noqa: E402
from token_count import estimate_messages, estimate_tokens  # noqa: E402
import config as config_loader  # noqa: E402
import planner  # noqa: E402
from securedb import ProtectedSQLite, MAGIC  # noqa: E402
import hardware  # noqa: E402
import safeproxy  # noqa: E402
import artifact  # noqa: E402
import coder as code_agent  # noqa: E402
import securefile  # noqa: E402


class CriticHardeningTests(unittest.TestCase):
    def hive(self, verdict):
        h = hive.Hive.__new__(hive.Hive)
        h.llm = SimpleNamespace(cloud=SimpleNamespace(active=True), json=lambda *a, **k: verdict)
        h.room = lambda n: n
        h.looked = SimpleNamespace(checks=[])
        return h

    def test_missing_pass_or_checks_cannot_approve_worker_output(self):
        for verdict in ({"feedback": "looks good", "checks": [{"need": "works", "met": "yes"}]},
                        {"pass": True, "feedback": "", "checks": []},
                        {"pass": True, "feedback": "", "checks": [{"need": "works", "met": "unproven"}]}):
            with self.subTest(verdict=verdict):
                self.assertFalse(self.hive(verdict).review({"task": "check"}, "done")[0])

    def test_critic_exception_fails_closed(self):
        h = self.hive(None)
        h.llm.json = mock.Mock(side_effect=RuntimeError("critic offline"))
        passed, why = h.review({"task": "check"}, "done")
        self.assertFalse(passed)
        self.assertIn("unchecked", why)

    def test_only_explicit_complete_yes_verdict_approves(self):
        h = self.hive({"pass": True, "feedback": "", "checks": [{"need": "works", "met": "yes", "proof": "test passed"}]})
        self.assertEqual(h.review({"task": "check"}, "done"), (True, ""))

    def test_reply_critic_rejects_missing_or_invalid_fields(self):
        h = hive.Hive.__new__(hive.Hive)
        h.llm = SimpleNamespace(cloud=SimpleNamespace(active=True), front=lambda _: json.dumps({"true": "yes"}),
                                _json=mock.Mock(side_effect=RuntimeError("critic unavailable")))
        h.lately = lambda: ""
        with mock.patch.object(hive, "usable", return_value=False), mock.patch.object(hive.guide, "capabilities", return_value="chat"):
            ok, why, _ = h.check_reply("hello", [], "hi")
        self.assertFalse(ok)
        self.assertTrue(why)


class SummarisationTests(unittest.TestCase):
    def test_failed_or_empty_summary_preserves_every_turn(self):
        for result in (RuntimeError("offline"), "  "):
            with self.subTest(result=result):
                talk = hive.Talk(SimpleNamespace(chat=mock.Mock(side_effect=result if isinstance(result, Exception) else None)))
                if isinstance(result, str):
                    talk.llm.chat.return_value = result
                talk.reset(7, [(f"question {i}", f"answer {i}") for i in range(5)])
                before = list(talk.turns)
                self.assertFalse(talk.shorten())
                self.assertEqual(talk.turns, before)


class ContextAccountingTests(unittest.TestCase):
    def test_context_counts_account_for_structure_and_multilingual_text(self):
        ascii_text = "short words " * 100
        cjk_text = "東京" * 100
        self.assertGreater(estimate_tokens(cjk_text), 100)
        self.assertGreater(estimate_messages([{"role": "user", "content": ascii_text}]), estimate_tokens(ascii_text))
        self.assertGreater(estimate_messages([{"role": "assistant", "content": "", "tool_calls": [{"name": "run"}]}]), 4)


class PlanningBudgetTests(unittest.TestCase):
    def test_planner_output_obeys_task_and_token_budgets(self):
        result = planner.normalize({"tasks": [{"role": "coder", "task": "z" * 3000, "steps": ["s" * 500] * 8} for _ in range(8)]},
                                   "goal", {"coder": "code"}, max_tasks=8, budget_tokens=200)
        self.assertLessEqual(len(result), 8)
        self.assertLessEqual(sum(estimate_tokens(str(t)) for t in result), 220)
        self.assertTrue(all(len(t["task"]) <= planner.MAX_TASK_CHARS for t in result))

    def test_fallback_task_is_also_inside_tiny_budget(self):
        result = planner.normalize({"tasks": []}, "x" * 10000, {"coder": "code"}, budget_tokens=128)
        self.assertLessEqual(sum(estimate_tokens(str(t)) for t in result), 128)


class ConfigurationTests(unittest.TestCase):
    def test_bad_config_and_unsafe_url_are_rejected(self):
        base = json.loads((hive.ROOT / "config.json").read_text("utf-8"))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps(base), "utf-8")
            self.assertEqual(config_loader.load(path)["max_tasks"], base["max_tasks"])
            base["base_url"] = "file:///tmp/model"
            path.write_text(json.dumps(base), "utf-8")
            with self.assertRaises(RuntimeError):
                config_loader.load(path)


class ProtectedDatabaseTests(unittest.TestCase):
    def test_legacy_sqlite_is_rewritten_as_ciphertext_and_reopens(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "private.db"
            seal = lambda data: bytes(x ^ 0x5A for x in data)
            unseal = seal
            plain = __import__("sqlite3").connect(path)
            plain.execute("CREATE TABLE secret(value TEXT)")
            plain.execute("INSERT INTO secret VALUES('private sentence')")
            plain.commit(); plain.close()
            self.assertIn(b"private sentence", path.read_bytes())
            db = ProtectedSQLite(path, seal, unseal)
            db.commit()
            self.assertTrue(path.read_bytes().startswith(MAGIC))
            self.assertNotIn(b"private sentence", path.read_bytes())
            db.close()
            reopened = ProtectedSQLite(path, seal, unseal)
            self.assertEqual(reopened.execute("SELECT value FROM secret").fetchone()[0], "private sentence")
            reopened.close()

    def test_all_persistent_user_stores_use_protected_sqlite(self):
        import brain, content, permissions, proactive
        for module in (brain, content, permissions, proactive):
            with self.subTest(module=module.__name__):
                self.assertIn("ProtectedSQLite", Path(module.__file__).read_text("utf-8"))

    def test_corrupt_encrypted_database_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "private.db"
            path.write_bytes(MAGIC + b"bad")
            with self.assertRaises(Exception):
                ProtectedSQLite(path, lambda b: b, lambda b: (_ for _ in ()).throw(ValueError("bad tag")))

    def test_sensitive_json_is_encrypted_and_legacy_json_migrates(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "session.json"
            seal = lambda data: bytes(x ^ 0x21 for x in data)
            path.write_text('{"message":"private prompt"}', "utf-8")
            self.assertEqual(securefile.load_json(path, seal=seal, unseal=seal), {"message": "private prompt"})
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(MAGIC))
            self.assertNotIn(b"private prompt", raw)
            securefile.save_json(path, {"message": "next"}, seal)
            self.assertEqual(securefile.load_json(path, seal=seal, unseal=seal), {"message": "next"})


class HardwareTests(unittest.TestCase):
    def test_gpu_probe_parses_memory_and_offload_is_budgeted(self):
        fake = lambda *a, **k: SimpleNamespace(returncode=0, stdout="NVIDIA Test, 8192, 6000\n")
        devices = hardware.detect(fake)
        self.assertEqual(devices[0]["free_mib"], 6000)
        with tempfile.TemporaryDirectory() as temp:
            model = Path(temp) / "m.gguf"
            model.write_bytes(b"x" * (4 * 1024 * 1024))
            self.assertEqual(hardware.offload_args(model, devices), ["-ngl", "99"])
            self.assertEqual(hardware.offload_args(model, [{**devices[0], "free_mib": 500}]), [])


class BrowserRebindingTests(unittest.TestCase):
    def test_proxy_rejects_mixed_public_and_private_dns_answers(self):
        infos = [(2, 1, 6, "", ("93.184.216.34", 443)), (2, 1, 6, "", ("127.0.0.1", 443))]
        with mock.patch("safeproxy.socket.getaddrinfo", return_value=infos):
            with self.assertRaises(ValueError):
                safeproxy.public_addresses("rebinding.example", 443)

    def test_proxy_pins_public_destination_and_rejects_private_targets(self):
        proxy = safeproxy.PublicProxy()
        try:
            with mock.patch("safeproxy.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.1", 443))]):
                with self.assertRaises(ValueError):
                    proxy._connect("rebound.example", 443)
            with mock.patch("safeproxy.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 443))]):
                fake = mock.Mock()
                with mock.patch("safeproxy.socket.socket", return_value=fake):
                    self.assertIs(proxy._connect("public.example", 443), fake)
                    fake.connect.assert_called_once_with(("93.184.216.34", 443))
        finally:
            proxy.close()


class ArtifactIntegrityTests(unittest.TestCase):
    def test_digest_mismatch_and_zip_traversal_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "bad.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../outside.txt", "no")
                z.writestr("llama-server.exe", "test")
            digest = artifact.sha256(archive)
            with self.assertRaises(ValueError):
                artifact.verify(archive, "0" * 64)
            with self.assertRaises(ValueError):
                artifact.safe_extract(archive, root / "extract", digest)
            self.assertFalse((root / "outside.txt").exists())


class CodePermissionTests(unittest.TestCase):
    def test_full_mode_still_requires_fresh_command_and_external_path_approval(self):
        with tempfile.TemporaryDirectory() as temp:
            session = code_agent.Session.__new__(code_agent.Session)
            session.mode = "full"
            session.folder = Path(temp) / "project"
            session.folder.mkdir()
            session.dir = session.folder / "agent-state"
            session.allowed = []
            session.hub = SimpleNamespace(audit=None)
            session.wait = mock.Mock(return_value="no")
            self.assertIn("The user said no", session.permit("run", {"command": "python -V"}))
            self.assertEqual(session.wait.call_count, 1)
            session.wait.reset_mock()
            outside = str(Path(temp).parent / "private.txt")
            self.assertIn("The user said no", session.permit("read_file", {"path": outside}))
            self.assertEqual(session.wait.call_count, 1)


class ContradictionMemoryTests(unittest.TestCase):
    def test_retrieval_keeps_a_matching_contradiction_visible(self):
        board = hive.Board(":memory:")
        try:
            board.remember("The project uses SQLite for persistent storage.", "owner")
            board.remember("The project does not use SQLite for persistent storage.", "worker")
            recalled = board.recall("project SQLite persistent storage", 1)
            self.assertEqual(len(recalled), 2)
            self.assertTrue(any("does not" in x for x in recalled))
        finally:
            board.db.close()


class EventHistoryTests(unittest.TestCase):
    def test_history_is_bounded_and_ids_remain_monotonic_after_eviction(self):
        events = EventLog(limit=3)
        for index in range(5):
            events.append({"message": str(index)})
        oldest, items = events.since(0)
        self.assertEqual(len(events), 3)
        self.assertEqual(oldest, 2)
        self.assertEqual([item["id"] for item in items], [2, 3, 4])
        self.assertEqual(events.append({"message": "next"}), 5)


class TaskRetentionTests(unittest.TestCase):
    def test_cleanup_prunes_expired_and_excess_finished_rows_but_not_active_tasks(self):
        board = Tasks(retention_days=1, max_finished=2)
        try:
            old = board.start("test", "expired")
            old.done("finished")
            board.db.execute("UPDATE tasks SET updated=? WHERE id=?", (1, old.id))
            fresh = board.start("test", "fresh")
            fresh.done("finished")
            extra = board.start("test", "extra")
            extra.done("finished")
            active = board.start("test", "active")
            waiting = board.start("test", "waiting")
            waiting.ready("approval")
            board.cleanup(now=200000)
            states = {row[0]: row[1] for row in board.db.execute("SELECT id,state FROM tasks")}
            self.assertNotIn(old.id, states)
            self.assertEqual(states[active.id], "working")
            self.assertEqual(states[waiting.id], "ready")
            self.assertLessEqual(sum(state in ("done", "stopped") for state in states.values()), 2)
        finally:
            board.close()


class ModelSwitchTests(unittest.TestCase):
    def test_failed_candidate_restarts_previous_model_and_keeps_recovery_state(self):
        with tempfile.TemporaryDirectory() as temp:
            manager = hive.ModelManager()
            folder = Path(temp)
            (folder / "old.gguf").write_bytes(b"old")
            (folder / "bad.gguf").write_bytes(b"bad")
            manager.folder = lambda: folder
            manager.state_path = folder / "aris_state.json"
            manager.current, manager.status = "old.gguf", "ready"
            manager.proc = SimpleNamespace(poll=lambda: None)
            manager._stop_process = mock.Mock()
            launched = []

            def launch(name, timeout=120):
                launched.append(name)
                manager.current = name
                manager.status = "ready" if name == "old.gguf" else "loading"
                return (False, "candidate failed its chat probe") if name == "bad.gguf" else (True, "")
            manager._launch_and_wait = launch
            self.assertFalse(manager.start("bad.gguf"))
            self.assertEqual(launched, ["bad.gguf", "old.gguf"])
            self.assertEqual(manager.current, "old.gguf")
            self.assertEqual(manager.status, "ready")
            self.assertIn("restored previous model", manager.error)
            self.assertEqual(json.loads(manager.state_path.read_text())["model"], "old.gguf")

    def test_startup_capability_requires_a_real_chat_response(self):
        manager = hive.ModelManager()
        manager.healthy = lambda: True
        class Reply(io.BytesIO):
            status = 200
        replies = [Reply(b'{"data":[{"id":"loaded"}]}'), Reply(b'{"choices":[{"message":{"content":"OK"}}]}')]
        manager.base = "http://127.0.0.1:1234"
        with mock.patch.object(hive.urllib.request, "urlopen", side_effect=replies):
            self.assertEqual(manager.capability_check(), (True, ""))


class ConcurrencyLimitTests(unittest.TestCase):
    def test_server_returns_503_when_all_handler_slots_are_busy(self):
        class Handler(__import__("http.server").server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
        class Socket:
            def __init__(self): self.data = b""
            def sendall(self, data): self.data += data
            def shutdown(self, how): pass
            def close(self): pass
        server = BoundedThreadingHTTPServer(("127.0.0.1", 0), Handler, max_handlers=1)
        server._handler_slots.acquire()
        client = Socket()
        try:
            server.process_request(client, ("127.0.0.1", 1))
            self.assertIn(b"503 Service Unavailable", client.data)
            self.assertIn(b"Retry-After: 1", client.data)
        finally:
            server._handler_slots.release()
            server.server_close()


class LocalApiSecurityTests(unittest.TestCase):
    def test_bootstrap_requires_exact_loopback_host_and_same_origin(self):
        self.assertTrue(request_allowed("localhost:8765", "http://localhost:8765", "", 8765, "secret", True))
        self.assertFalse(request_allowed("evil.example:8765", "http://localhost:8765", "", 8765, "secret", True))
        self.assertFalse(request_allowed("localhost:8765", "http://evil.example", "", 8765, "secret", True))

    def test_api_requires_session_cookie_and_rejects_cross_origin(self):
        self.assertFalse(request_allowed("127.0.0.1:8765", "", "", 8765, "secret"))
        self.assertTrue(request_allowed("127.0.0.1:8765", "", "aris_session=secret", 8765, "secret"))
        self.assertFalse(request_allowed("localhost:8765", "http://evil.example", "aris_session=secret", 8765, "secret"))
        self.assertFalse(request_allowed("localhost:8765", "", "aris_session=wrong", 8765, "secret"))

    def test_json_body_has_size_type_shape_and_encoding_limits(self):
        self.assertEqual(parse_json_body("7", "application/json", b'{"x":1}'), {"x": 1})
        for args in (("1048577", "application/json", b""), ("1", "text/plain", b"x"),
                     ("1", "application/json", b"["), ("3", "application/json", b"{}"),
                     ("2", "application/json", b"[]"), ("0", "", b"", "chunked")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                parse_json_body(*args)


if __name__ == "__main__":
    unittest.main()
