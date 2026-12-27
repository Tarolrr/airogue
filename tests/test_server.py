"""HTTP/SSE server tests against a real server on a loopback port."""
import http.client
import json
import threading

import pytest

from config import AppConfig
from llm.offline import sample_world
from server.app import create_server
from server.netutil import HostResolutionError, resolve_host, tailscale_ipv4


class Api:
    def __init__(self, port, token=None):
        self.port, self.token = port, token

    def call(self, method, path, body=None, headers=None, raw=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or {})
        if self.token and "Authorization" not in hdrs:
            hdrs["Authorization"] = f"Bearer {self.token}"
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=hdrs)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res.status, (data if raw else json.loads(data))


def start(config: AppConfig):
    server = create_server(config, sample_world())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


@pytest.fixture
def api():
    config = AppConfig()
    config.server.port = 0
    config.game.seed = 1
    server, thread = start(config)
    yield Api(server.server_address[1])
    server.shutdown()
    server.server_close()
    thread.join(5)


def test_health(api):
    status, body = api.call("GET", "/api/health")
    assert status == 200 and body["status"] == "ok" and body["title"] == sample_world().title


def test_full_game_flow(api):
    status, created = api.call("POST", "/api/sessions", {"seed": 4})
    assert status == 201
    sid, snap = created["id"], created["snapshot"]
    assert snap["title"] == sample_world().title and snap["turn"] == 0

    status, after = api.call("POST", f"/api/sessions/{sid}/commands", {"type": "wait"})
    assert status == 200 and after["turn"] == 1 and after["version"] > snap["version"]

    status, current = api.call("GET", f"/api/sessions/{sid}")
    assert current == after


def test_same_seed_same_map_across_sessions(api):
    a = api.call("POST", "/api/sessions", {"seed": 4})[1]["snapshot"]["cells"]
    b = api.call("POST", "/api/sessions", {"seed": 4})[1]["snapshot"]["cells"]
    assert a == b


@pytest.mark.parametrize("body", [{}, {"type": "fly"}, {"type": "move", "dx": 2, "dy": 0}, {"type": "move", "dx": "a", "dy": 0}])
def test_invalid_commands_are_400(api, body):
    sid = api.call("POST", "/api/sessions", {})[1]["id"]
    status, err = api.call("POST", f"/api/sessions/{sid}/commands", body)
    assert status == 400 and "invalid command" in err["error"]


def test_bad_json_and_bad_seed(api):
    conn = http.client.HTTPConnection("127.0.0.1", api.port, timeout=5)
    conn.request("POST", "/api/sessions", body=b"{oops")
    assert conn.getresponse().status == 400
    assert api.call("POST", "/api/sessions", {"seed": "x"})[0] == 400


def test_unknown_session_and_routes(api):
    assert api.call("GET", "/api/sessions/nope")[0] == 404
    assert api.call("POST", "/api/sessions/nope/commands", {"type": "wait"})[0] == 404
    assert api.call("GET", "/api/other")[0] == 404
    assert api.call("GET", "/elsewhere")[0] == 404


def test_static_files_and_traversal(api):
    status, html = api.call("GET", "/", raw=True)
    assert status == 200 and b"<canvas" in html
    assert api.call("GET", "/static/client.js", raw=True)[0] == 200
    assert api.call("GET", "/static/missing.js")[0] == 404
    assert api.call("GET", "/static/..%2Fserver%2Fapp.py")[0] == 404


def test_head_probe(api):
    for path, expected in (("/", 200), ("/static/app.js", 200), ("/nope", 404)):
        conn = http.client.HTTPConnection("127.0.0.1", api.port, timeout=5)
        conn.request("HEAD", path)
        assert conn.getresponse().status == expected


def test_oversized_body_rejected(api):
    status, err = api.call("POST", "/api/sessions", {"seed": 1, "pad": "x" * 10000})
    assert status == 400


def test_sse_streams_updates(api):
    sid = api.call("POST", "/api/sessions", {})[1]["id"]
    conn = http.client.HTTPConnection("127.0.0.1", api.port, timeout=10)
    conn.request("GET", f"/api/sessions/{sid}/events?since=-1")
    res = conn.getresponse()
    assert res.status == 200 and res.getheader("Content-Type") == "text/event-stream"

    def next_event():
        data = None
        while True:
            line = res.readline().decode().strip()
            if line.startswith("data: "):
                data = json.loads(line[6:])
            if line == "" and data is not None:
                return data

    first = next_event()
    assert first["turn"] == 0
    api.call("POST", f"/api/sessions/{sid}/commands", {"type": "wait"})
    second = next_event()
    assert second["turn"] == 1 and second["version"] > first["version"]
    conn.close()


def test_session_limit():
    config = AppConfig()
    config.server.port = 0
    config.server.max_sessions = 1
    server, thread = start(config)
    try:
        api = Api(server.server_address[1])
        assert api.call("POST", "/api/sessions", {})[0] == 201
        status, err = api.call("POST", "/api/sessions", {})
        assert status == 503 and "limit" in err["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_auth_token():
    config = AppConfig()
    config.server.port = 0
    config.server.auth_token = "s3cret"
    server, thread = start(config)
    port = server.server_address[1]
    try:
        assert Api(port).call("GET", "/api/health")[0] == 401
        assert Api(port, "wrong").call("GET", "/api/health")[0] == 401
        assert Api(port, "s3cret").call("GET", "/api/health")[0] == 200
        assert Api(port).call("GET", "/api/health?token=s3cret")[0] == 200
        assert Api(port).call("GET", "/", raw=True)[0] == 200  # the page itself holds no secrets
    finally:
        server.shutdown()
        server.server_close()


def test_resolve_host_special_values(monkeypatch):
    assert resolve_host("all") == "0.0.0.0"
    assert resolve_host("10.1.2.3") == "10.1.2.3"
    import server.netutil as nu

    class R:
        stdout = "100.64.5.131\nfd7a::1\n"

    monkeypatch.setattr(nu.subprocess, "run", lambda *a, **k: R)
    assert resolve_host("tailscale") == "100.64.5.131"


def test_tailscale_missing_is_a_clear_error(monkeypatch):
    import server.netutil as nu

    def boom(*a, **k):
        raise OSError("no such command")

    monkeypatch.setattr(nu.subprocess, "run", boom)
    with pytest.raises(HostResolutionError, match="Tailscale"):
        tailscale_ipv4()
