"""Opt-in checks against the real ACP agent configured for this host.

Run with ``--run-requires-acp``.  Uses ``llm.acp`` from the normal configuration
(``airogue.yaml`` etc.) and therefore a real Claude subscription.
"""
import threading
import time

import pytest

from config import load_config
from llm.backends.acp_chat import ACPChatModel
from llm.backends.acp_client import ACPClient

pytestmark = pytest.mark.requires_acp


@pytest.fixture(scope="module")
def client():
    s = load_config().llm.acp
    c = ACPClient(s.command, s.env, s.path_prepend, s.cwd, "reject", s.startup_timeout, 120).start()
    yield c
    c.close()


def test_handshake_and_prompt(client):
    assert client.agent_info.get("name")
    sid = client.new_session()["sessionId"]
    result = client.prompt(sid, "Reply with exactly the word: pong")
    assert result.stop_reason == "end_turn" and "pong" in result.text.lower()


def test_streaming_delivers_incremental_chunks(client):
    sid = client.new_session()["sessionId"]
    chunks = list(client.stream_prompt(sid, "Count from 1 to 30 separated by spaces. Output only the numbers."))
    assert "".join(chunks).split()[-1] == "30" and len(chunks) >= 2


def test_tool_permission_is_rejected_and_nothing_runs(client, tmp_path):
    marker = tmp_path / "should_not_exist"
    sid = client.open_session(cwd=str(tmp_path), mode=load_config().llm.acp.mode)
    result = client.prompt(sid, f"Use your Bash tool to run exactly: touch {marker} . Then say done.")
    assert not marker.exists()
    assert result.permission_requests, "agent should have asked, and the client rejected"


def test_cancel_stops_a_long_turn(client):
    sid = client.new_session()["sessionId"]
    threading.Timer(3.0, client.cancel, args=(sid,)).start()
    started = time.monotonic()
    result = client.prompt(sid, "Write the numbers from 1 to 5000, one per line, with no other text.", timeout=100)
    assert result.stop_reason == "cancelled" and time.monotonic() - started < 60


def test_chat_model_json_generation():
    from langchain_core.output_parsers import JsonOutputParser
    from langchain_core.prompts import ChatPromptTemplate

    model = ACPChatModel(settings=load_config().llm.acp)
    try:
        chain = ChatPromptTemplate.from_messages([("user", 'Give {{"themes": ["a", "b"]}} with two roguelike themes.')]) | model | JsonOutputParser()
        assert len(chain.invoke({})["themes"]) == 2
    finally:
        model.close()
