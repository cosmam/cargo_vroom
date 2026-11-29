"""Observe and fault only GETs to one loopback Conda channel."""

from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit

PORT = 18082


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        server = self.server
        base = server.channel.path.rstrip("/") + "/"
        if not path.startswith(base):
            self.send_error(404)
            return
        route = path.removeprefix(base)
        archive = route.endswith(".conda")
        kind = "archive" if archive else ("index" if "repodata" in route else "other")
        injected = server.fault(kind, route) if server.fault else None
        headers = {}
        if injected in (404, 503):
            status, body = injected, b"Injected Conda channel failure\n"
        else:
            conn = http.client.HTTPConnection(server.channel.netloc, timeout=30)
            try:
                conn.request("GET", path, headers={key: self.headers[key] for key in
                             ("If-None-Match", "If-Modified-Since") if key in self.headers})
                response = conn.getresponse()
                status, body = response.status, response.read()
                headers = {key: response.headers[key] for key in
                           ("Content-Type", "ETag", "Last-Modified") if key in response.headers}
                if injected == "corrupt" and status == 200:
                    body = body[:100] + bytes([body[100] ^ 1]) + body[101:]
            except OSError:
                status, body = 502, b"Loopback channel unavailable\n"
            finally:
                conn.close()
        server.events.append({"kind": kind, "path": route, "status": status,
                              "bytes": len(body), "fault": injected})
        try:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


@contextmanager
def observe(channel):
    upstream = urlsplit(channel)
    if (upstream.scheme, upstream.hostname) != ("http", "127.0.0.1") or upstream.username:
        raise ValueError("The observer only serves a local credential-free channel")
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        server.channel = upstream
        server.events = []
        server.fault = None
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{PORT}{upstream.path}", server
        finally:
            server.shutdown()
            thread.join()
