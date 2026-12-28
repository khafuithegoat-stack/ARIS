"""Loopback browser proxy that validates and pins every destination connection."""
import ipaddress
import selectors
import socket
import threading
from urllib.parse import urlsplit

MAX_HEADER = 32768


def public_addresses(host, port):
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = []
    for family, kind, proto, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0].split("%")[0])
        if not ip.is_global:
            raise ValueError("browser destination resolved to a local or reserved address")
        addresses.append((family, kind, proto, sockaddr))
    if not addresses:
        raise ValueError("browser destination did not resolve")
    return addresses


class PublicProxy:
    def __init__(self, max_clients=32):
        self.max_clients = max_clients
        self.slots = threading.BoundedSemaphore(max_clients)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(64)
        self.listener.settimeout(0.5)
        self.port = self.listener.getsockname()[1]
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self.stop_event.is_set():
            try:
                client, _ = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self.slots.acquire(False):
                client.close()
                continue
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    @staticmethod
    def _read_headers(client):
        data = bytearray()
        while b"\r\n\r\n" not in data:
            chunk = client.recv(min(4096, MAX_HEADER + 1 - len(data)))
            if not chunk:
                raise ValueError("incomplete proxy request")
            data.extend(chunk)
            if len(data) > MAX_HEADER:
                raise ValueError("proxy request headers exceed limit")
        head, rest = bytes(data).split(b"\r\n\r\n", 1)
        return head, rest

    def _connect(self, host, port):
        last = None
        for family, kind, proto, sockaddr in public_addresses(host, port):
            upstream = socket.socket(family, kind, proto)
            upstream.settimeout(10)
            try:
                upstream.connect(sockaddr)
                return upstream
            except OSError as exc:
                upstream.close()
                last = exc
        raise last or OSError("public destination could not be reached")

    def _handle(self, client):
        upstream = None
        try:
            client.settimeout(15)
            head, rest = self._read_headers(client)
            lines = head.decode("iso-8859-1").split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            if method.upper() == "CONNECT":
                host, _, port_text = target.rpartition(":")
                if not host or not port_text.isdigit():
                    raise ValueError("invalid CONNECT authority")
                host = host.strip("[]")
                upstream = self._connect(host, int(port_text))
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if rest:
                    upstream.sendall(rest)
                self._tunnel(client, upstream)
                upstream = None
                return
            url = urlsplit(target)
            if url.scheme != "http" or not url.hostname:
                raise ValueError("proxy accepts only public HTTP or HTTPS destinations")
            port = url.port or 80
            hosts = [line.split(":", 1)[1].strip() for line in lines[1:] if line.lower().startswith("host:")]
            expected_host = url.hostname.lower()
            if len(hosts) != 1 or hosts[0].lower().rstrip("/") not in (expected_host, f"{expected_host}:{port}"):
                raise ValueError("HTTP Host did not match the requested destination")
            upstream = self._connect(url.hostname, port)
            path = url.path or "/"
            if url.query:
                path += "?" + url.query
            headers = [line for line in lines[1:] if not line.lower().startswith(("proxy-connection:", "connection:"))]
            request = f"{method} {path} {version}\r\n" + "\r\n".join(headers) + "\r\nConnection: close\r\n\r\n"
            upstream.sendall(request.encode("iso-8859-1") + rest)
            length = next((int(line.split(":", 1)[1].strip()) for line in lines[1:] if line.lower().startswith("content-length:")), 0)
            if length < 0 or length > 2_097_152:
                raise ValueError("browser request body exceeds the proxy limit")
            remaining = length - len(rest)
            while remaining > 0:
                block = client.recv(min(65536, remaining))
                if not block:
                    raise ValueError("incomplete browser request body")
                upstream.sendall(block)
                remaining -= len(block)
            while True:
                block = upstream.recv(65536)
                if not block:
                    break
                client.sendall(block)
        except (OSError, ValueError, UnicodeError):
            try:
                client.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
        finally:
            if upstream:
                upstream.close()
            client.close()
            self.slots.release()

    @staticmethod
    def _tunnel(left, right):
        left.settimeout(None)
        right.settimeout(None)
        with selectors.DefaultSelector() as selector:
            selector.register(left, selectors.EVENT_READ, right)
            selector.register(right, selectors.EVENT_READ, left)
            while True:
                for key, _ in selector.select(300):
                    block = key.fileobj.recv(65536)
                    if not block:
                        return
                    key.data.sendall(block)

    def close(self):
        self.stop_event.set()
        try:
            self.listener.close()
        except OSError:
            pass
        self.thread.join(1)
