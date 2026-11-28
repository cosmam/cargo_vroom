"""Start the dedicated Nexus service and observe Cargo's registry requests."""

import base64
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import secrets
import subprocess
from threading import Condition, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

NEXUS = "http://127.0.0.1:18081"
PROXY = "http://127.0.0.1:18082"
REPOSITORY = "/repository/vroom"
INDEX = f"sparse+{PROXY}{REPOSITORY}/"
HTTP = build_opener(ProxyHandler({}))


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], check=True, text=True, **kwargs)


def request(path, *, method="GET", token=None, payload=None):
    headers = {}
    if token:
        headers["Authorization"] = token
    if payload is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(payload).encode()
    return HTTP.open(Request(NEXUS + path, payload, headers, method=method), timeout=5)


def wait_for_nexus():
    for _ in range(120):
        try:
            with request("/service/rest/v1/status/writable") as response:
                return response.headers["Server"]
        except (URLError, TimeoutError, ConnectionError):
            time.sleep(1)
    raise RuntimeError("Nexus did not become writable. See docker compose logs nexus.")


def admin_token():
    password = os.environ.get("VROOM_NEXUS_PASSWORD")
    if not password:
        password = compose("exec", "-T", "nexus", "cat", "/nexus-data/admin.password",
                           stdin=subprocess.DEVNULL, capture_output=True).stdout.strip()
    return basic_token("admin", password)


def basic_token(user, password):
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()


def eula(token):
    with request("/service/rest/v1/system/eula", token=token) as response:
        return json.load(response)


def accept_eula():
    compose("up", "-d", "nexus")
    wait_for_nexus()
    token = admin_token()
    agreement = eula(token)
    if not agreement["accepted"]:
        agreement["accepted"] = True
        with request("/service/rest/v1/system/eula", method="POST", token=token,
                     payload=agreement):
            pass
    assert eula(token)["accepted"]
    print("Nexus Community Edition EULA is accepted for the dedicated Compose instance.")


def start(repository, *, reuse=False, reader_user=None):
    compose("up", "-d", "nexus")
    version = wait_for_nexus()
    token = admin_token()
    if not eula(token)["accepted"]:
        raise RuntimeError("The dedicated Nexus instance requires acceptance of the Community Edition EULA. "
                           "See the Pass 1 instructions in README.md.")
    with request("/service/rest/swagger.json") as response:
        api = json.load(response)
    endpoint = "/v1/repositories/cargo/hosted"
    assert "post" in api["paths"][endpoint], "Native hosted Cargo API not advertised"
    with request("/service/rest/v1/security/anonymous", token=token) as response:
        anonymous = json.load(response)
    if not anonymous["enabled"]:
        anonymous["enabled"] = True
        with request("/service/rest/v1/security/anonymous", method="PUT",
                     token=token, payload=anonymous):
            pass
    existing = None
    if reuse:
        try:
            with request(f"/service/rest{endpoint}/{repository}", token=token) as response:
                existing = json.load(response)
        except HTTPError as error:
            if error.code != 404:
                raise
    if existing is not None:
        if existing["storage"]["writePolicy"] != "ALLOW_ONCE" or not existing["online"]:
            raise RuntimeError(f"Repository {repository} must be online and write-once")
    else:
        with request("/service/rest" + endpoint, method="POST", token=token, payload={
            "name": repository,
            "online": True,
            "storage": {
                "blobStoreName": "default",
                "strictContentTypeValidation": True,
                "writePolicy": "ALLOW_ONCE",
            },
        }) as response:
            assert response.status == 201
    backend = "/repository/" + repository
    with request(backend + "/config.json") as response:
        config = json.load(response)
    action = "Created" if existing is None else "Reused"
    print(f"{version}. {action} {repository}. Sparse config: {config}", flush=True)
    reader = None
    if config.get("auth-required"):
        user, password = reader_user or repository + "-reader", secrets.token_urlsafe(32)
        with request("/service/rest/v1/security/users", method="POST", token=token,
                     payload={
                         "userId": user, "firstName": "Fixture", "lastName": "Reader",
                         "emailAddress": "reader@example.invalid", "password": password,
                         "status": "active", "roles": ["nx-anonymous"],
                     }):
            pass
        reader = basic_token(user, password)
    return version, backend, token, reader


class RegistryProxy(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, backend, repository):
        super().__init__(("127.0.0.1", urlsplit(PROXY).port), RegistryHandler)
        self.backend = backend
        self.repository = repository
        self.requests = []
        self.fault = None
        self.pending = 0
        self.idle = Condition()

    def process_request(self, request, client_address):
        with self.idle:
            self.pending += 1
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.idle:
                self.pending -= 1
                self.idle.notify_all()

    def finish_requests(self):
        with self.idle:
            if not self.idle.wait_for(lambda: self.pending == 0, timeout=65):
                raise RuntimeError("Registry requests did not finish")

    @contextmanager
    def block(self, kind, package):
        self.fault = (kind, package)
        try:
            yield
        finally:
            self.fault = None


class RegistryHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.forward()

    def do_PUT(self):
        self.forward()

    def forward(self):
        if not self.path.startswith(self.server.repository + "/"):
            self.send_error(404)
            return
        route = self.path.removeprefix(self.server.repository)
        if route.startswith("/vr/oo/"):
            kind, package = "index", route.rsplit("/", 1)[-1]
        elif route.endswith("/download") and route.startswith(("/crates/", "/api/v1/crates/")):
            kind, package = "archive", route.split("/")[-3]
        elif route == "/api/v1/crates/new":
            kind, package = "publish", ""
        else:
            kind, package = "other", ""

        injected = (kind, package) == self.server.fault
        status, body, response_headers = 404, b"Injected missing artifact or entry\n", {}
        if not injected:
            headers = {key: self.headers[key] for key in (
                "Authorization", "Content-Type", "If-None-Match", "If-Modified-Since",
            ) if key in self.headers}
            data = self.rfile.read(int(self.headers["Content-Length"])) if self.command == "PUT" else None
            upstream = http.client.HTTPConnection(urlsplit(NEXUS).netloc, timeout=60)
            try:
                upstream.request(self.command, self.server.backend + route, data, headers)
                response = upstream.getresponse()
                status, body = response.status, response.read()
                response_headers = {key: response.headers[key] for key in (
                    "Content-Type", "ETag", "Last-Modified", "WWW-Authenticate",
                ) if key in response.headers}
            except (OSError, http.client.HTTPException) as error:
                status, body = 502, str(error).encode()
            finally:
                upstream.close()

        if route == "/config.json" and status == 200:
            config = json.loads(body)
            for key in ("dl", "api"):
                if config.get(key):
                    config[key] = config[key].replace(NEXUS + self.server.backend,
                                                      PROXY + self.server.repository)
                    assert config[key].startswith(PROXY + self.server.repository), config[key]
            body = json.dumps(config).encode()

        complete = False
        try:
            self.send_response(status)
            for key, value in response_headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            complete = True
        except (BrokenPipeError, ConnectionResetError):
            # Cargo may cancel other requests after a resolution error.
            pass
        finally:
            self.server.requests.append({
                "method": self.command, "path": route, "kind": kind, "package": package,
                "status": status, "bytes": len(body), "complete": complete, "injected": injected,
            })


@contextmanager
def observe_registry(backend, repository=REPOSITORY):
    with RegistryProxy(backend, repository) as proxy:
        thread = Thread(target=proxy.serve_forever, daemon=True)
        thread.start()
        try:
            yield proxy
        finally:
            proxy.shutdown()
            thread.join()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Manage the dedicated local Nexus instance.")
    parser.add_argument("--accept-eula", action="store_true", required=True,
                        help="record your acceptance of the Sonatype Community Edition EULA")
    parser.parse_args()
    accept_eula()
