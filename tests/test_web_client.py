"""Run the JavaScript client tests (web/tests) against a live loopback server."""
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from config import AppConfig
from llm.offline import sample_world
from server.app import create_server

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node") or os.environ.get("AIROGUE_NODE")


@pytest.mark.skipif(not NODE, reason="node is not installed (set AIROGUE_NODE to its path)")
@pytest.mark.parametrize("token", [None, "tok"])
def test_js_client_against_live_server(token):
    config = AppConfig()
    config.server.port = 0
    config.server.auth_token = token
    server = create_server(config, sample_world())
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = dict(os.environ, AIROGUE_URL=f"http://127.0.0.1:{server.server_address[1]}")
        if token:
            env["AIROGUE_TOKEN"] = token
        done = subprocess.run([NODE, "--test", str(ROOT / "web" / "tests")], env=env, capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
    finally:
        server.shutdown()
        server.server_close()
