"""Small fail-closed guards shared by the local HTTP server and its tests."""
import hmac
import json
import threading
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer

MAX_REQUEST_BYTES = 1_048_576
LARGE = {"/voice/hear": 2_100_000,  # 45 seconds of speech, base64
         "/skills/upload": 11_000_000}  # an 8 MB skill package, base64


def limit_for(path):
    return LARGE.get(path, MAX_REQUEST_BYTES)


def request_allowed(host, origin, cookie_header, port, token, bootstrap=False):
    hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
    if (host or "").lower() not in hosts:
        return False
    if origin:
        try:
            from urllib.parse import urlsplit
            u = urlsplit(origin)
            if u.scheme not in ("http", "https") or u.netloc.lower() not in hosts:
                return False
        except ValueError:
            return False
    if bootstrap:
        return True
    try:
        cookies = SimpleCookie()
        cookies.load(cookie_header or "")
        supplied = cookies.get("aris_session")
        return bool(supplied and hmac.compare_digest(supplied.value, token))
    except (ValueError, TypeError):
        return False


def parse_json_body(content_length, content_type, raw, transfer_encoding="", limit=MAX_REQUEST_BYTES):
    if transfer_encoding:
        raise ValueError("chunked request bodies are not supported")
    try:
        size = int(content_length or 0)
    except (TypeError, ValueError):
        raise ValueError("invalid Content-Length") from None
    if size < 0 or size > limit:
        raise ValueError("that is too much to send at once")
    if len(raw) != size:
        raise ValueError("request body was incomplete")
    if size == 0:
        return {}
    if (content_type or "").split(";", 1)[0].strip().lower() != "application/json":
        raise ValueError("Content-Type must be application/json")
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("request body must be valid UTF-8 JSON") from None
    if not isinstance(value, dict):
        raise ValueError("request body must be a JSON object")
    return value


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Bound concurrent handlers and reject overload before creating another thread."""
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, *args, max_handlers=32, **kwargs):
        self._handler_slots = threading.BoundedSemaphore(max_handlers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._handler_slots.acquire(blocking=False):
            try:
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\nRetry-After: 1\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._handler_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._handler_slots.release()
