"""Bounded HTTPS-only CONNECT proxy for production public-page research.

Every tunnel resolves and pins a public IP before connecting, including
redirects and subresources. Chromium still validates origin TLS. This is
defense in depth with the Chromium sandbox, not a substitute for host
egress isolation against a compromised browser process.
"""
import select
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock, Thread
from time import monotonic
from urllib.parse import urlsplit

from .browser import public_host, resolve_public


class _Tunnel(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_CONNECT(self):
        # CONNECT authority only; never accept arbitrary URLs or ports.
        try:
            if any(c in self.path for c in "/?#"):
                raise ValueError
            url = "https://" + self.path
            host = public_host(url)
            if urlsplit(url).port != 443:
                raise ValueError
            addresses = resolve_public(host)
        except (ValueError, OSError):
            self.send_error(403)
            return
        with self.server.guard:
            if self.server.total >= 360 or self.server.active >= 32:
                self.send_error(429)
                return
            self.server.total += 1
            self.server.active += 1
        try:
            # Literal IP: never resolve the name again when connecting.
            with socket.create_connection((addresses[0], 443), timeout=5) as upstream:
                upstream.settimeout(5)
                self.connection.settimeout(5)
                self.send_response(200, "Connection Established")
                self.end_headers()
                self.wfile.flush()
                peers = (self.connection, upstream)
                deadline = monotonic() + 90
                transferred = 0
                while not self.server.stopping.is_set() and monotonic() < deadline:
                    readable, _, _ = select.select(peers, [], [], 0.5)
                    for src in readable:
                        data = src.recv(65536)
                        if not data:
                            return
                        transferred += len(data)
                        if transferred > 16 * 1024 * 1024:
                            return
                        (upstream if src is self.connection else self.connection).sendall(data)
        except OSError:
            # The browser handles closed/failed tunnels. Never retry a private
            # address or fall back to a direct browser connection.
            return
        finally:
            with self.server.guard:
                self.server.active -= 1
            self.close_connection = True


class PublicProxy:
    def __enter__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Tunnel)
        self.server.guard = Lock()
        self.server.active = self.server.total = 0
        self.server.stopping = Event()
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return "http://127.0.0.1:" + str(self.server.server_port)

    def __exit__(self, *_):
        self.server.stopping.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
