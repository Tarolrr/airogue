"""ACP client and chat-model tests against a scripted fake agent (no network, no Claude)."""
import sys
import time
from pathlib import Path

import pytest
from langchain_core.output_parsers import JsonOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from config import ACPSettings, LLMSettings
from llm.backends.acp_chat import ACPChatModel, messages_to_prompt
from llm.backends.acp_client import ACPClient, ACPError, ACPRPCError
from llm.generators.base import create_chat_model
from llm.generators.world_generator import WorldGenerator

AGENT = [sys.executable, str(Path(__file__).with_name("fake_acp_agent.py"))]


@pytest.fixture
def client():
    c = ACPClient(AGENT, prompt_timeout=10, startup_timeout=10).start()
    yield c
    c.close()


def new_session(client):
    return client.new_session()["sessionId"]


def test_initialize_records_agent_info(client):
    assert client.agent_info["name"] == "fake-agent"


def test_prompt_collects_streamed_text(client):
    seen = []
    result = client.prompt(new_session(client), "hello world", on_update=seen.append)
    assert result.text == "echo:hello world"
    assert result.stop_reason == "end_turn"
    assert [u["sessionUpdate"] for u in seen] == ["agent_message_chunk"] * 2


def test_stream_prompt_yields_chunks_in_order(client):
    assert list(client.stream_prompt(new_session(client), "abc")) == ["echo:", "abc"]


def test_sessions_are_independent(client):
    a, b = new_session(client), new_session(client)
    assert a != b
    assert client.prompt(a, "one").text.endswith("one")
    assert client.prompt(b, "two").text.endswith("two")


def test_permission_is_rejected_by_default(client):
    result = client.prompt(new_session(client), "PERMISSION please")
    assert result.text == "outcome=selected:r"
    assert result.permission_requests[0]["outcome"]["optionId"] == "r"


def test_permission_policy_allow():
    with ACPClient(AGENT, permission_policy="allow", prompt_timeout=10) as c:
        assert c.prompt(new_session(c), "PERMISSION").text == "outcome=selected:a"


def test_unsupported_client_methods_are_refused(client):
    # fs/terminal capabilities are not advertised: -32601 method not found
    assert client.prompt(new_session(client), "FS").text == "fs_error=-32601"


def test_rpc_error_is_raised(client):
    with pytest.raises(ACPRPCError, match="boom") as exc:
        client.prompt(new_session(client), "ERROR")
    assert exc.value.code == -32603


def test_timeout_cancels_the_turn(client):
    started = time.monotonic()
    with pytest.raises(ACPError, match="timed out"):
        client.prompt(new_session(client), "SLOW", timeout=0.5)
    assert time.monotonic() - started < 8  # cancel was honoured, no 10 s grace wait


def test_explicit_cancel_ends_turn_with_cancelled():
    with ACPClient(AGENT, prompt_timeout=10) as c:
        sid = new_session(c)
        import threading

        threading.Timer(0.5, c.cancel, args=(sid,)).start()
        assert c.prompt(sid, "SLOW").stop_reason == "cancelled"


def test_agent_that_ignores_cancel_does_not_hang_forever(monkeypatch):
    import llm.backends.acp_client as mod

    c = ACPClient(AGENT, prompt_timeout=10).start()
    try:
        sid = new_session(c)
        monkeypatch.setattr(mod.time, "monotonic", _fast_clock(mod.time.monotonic))
        with pytest.raises(ACPError, match="ignored cancel"):
            c.prompt(sid, "HANG", timeout=0.3)
    finally:
        c.close()


def _fast_clock(real):
    """Clock running 50x faster so the 10 s cancel grace period elapses quickly."""
    start = real()
    return lambda: start + (real() - start) * 50


def test_agent_crash_fails_pending_prompt(client):
    with pytest.raises(ACPError, match="exited|not running"):
        client.prompt(new_session(client), "CRASH")


def test_start_fails_for_missing_executable():
    with pytest.raises(ACPError, match="cannot start"):
        ACPClient(["/nonexistent/acp-agent"]).start()


def test_protocol_version_mismatch(tmp_path):
    script = tmp_path / "old.py"
    script.write_text(
        "import sys,json\n"
        "m=json.loads(sys.stdin.readline())\n"
        "print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':{'protocolVersion':99}}),flush=True)\n"
        "sys.stdin.read()\n"
    )
    with pytest.raises(ACPError, match="v99"):
        ACPClient([sys.executable, str(script)], startup_timeout=5).start()


def test_prompt_after_close_raises(client):
    sid = new_session(client)
    client.close()
    with pytest.raises(ACPError):
        client.prompt(sid, "x")


def test_config_option_values_and_model_selection(client):
    session = client.new_session()
    assert client.config_option_values(session, "model") == ["fast", "smart"]


# --- LangChain integration -------------------------------------------------------------

def make_model(**kw) -> ACPChatModel:
    return ACPChatModel(settings=ACPSettings(command=AGENT, prompt_timeout=10, startup_timeout=10, **kw))


def test_chat_model_in_a_chain_and_streaming():
    model = make_model()
    try:
        prompt = ChatPromptTemplate.from_messages([("system", "sys text"), ("user", "user text")])
        text = (prompt | model | StrOutputParser()).invoke({})
        assert text.startswith("echo:") and text.endswith("user text")
        assert "".join((prompt | model | StrOutputParser()).stream({})) == text
    finally:
        model.close()


def test_chat_model_selects_a_valid_model_and_rejects_unknown():
    good = make_model(model="smart")
    try:
        assert good.invoke("hi").content.endswith("hi")
    finally:
        good.close()
    bad = make_model(model="nope")
    try:
        with pytest.raises(ACPError, match="available: fast, smart"):
            bad.invoke("hi")
    finally:
        bad.close()


def test_prompt_flattening_keeps_roles():
    from langchain_core.messages import HumanMessage, SystemMessage

    text = messages_to_prompt([SystemMessage(content="be brief"), HumanMessage(content="hi")])
    assert "## Instructions\nbe brief" in text and "## Request\nhi" in text and "Do NOT use any tools" in text


def test_factory_builds_acp_model_and_rejects_offline():
    model = create_chat_model(LLMSettings(provider="acp", acp=ACPSettings(command=AGENT)))
    assert isinstance(model, ACPChatModel)
    with pytest.raises(ValueError, match="offline"):
        create_chat_model(LLMSettings(provider="offline"))


def test_world_generation_end_to_end_over_acp():
    """The real generators, real ACP framing, scripted agent: a full WorldModel comes out."""
    settings = LLMSettings(provider="acp", acp=ACPSettings(command=AGENT, prompt_timeout=20))
    generator = WorldGenerator(settings=settings)
    try:
        world = generator.generate()
    finally:
        generator.close()
    assert world.title == "The Drowned Stacks"
    assert [m.name for m in world.mechanics.mechanics] == ["Ink", "Damp"]
    # a multi-character symbol from the agent is normalised to one character
    assert [i.ascii_symbol for i in world.items.items] == ["/", "L"]


def test_open_session_validates_mode_and_model(client):
    assert client.open_session(mode="default", model="smart")
    with pytest.raises(ACPError, match="mode 'yolo' not offered.*default, auto"):
        client.open_session(mode="yolo")


def test_chat_model_applies_default_safe_mode():
    seen = []
    model = make_model()
    try:
        client = model._ensure_client()
        original = client.set_config_option
        client.set_config_option = lambda sid, key, value: (seen.append((key, value)), original(sid, key, value))[1]
        model.invoke("hi")
    finally:
        model.close()
    assert ("mode", "default") in seen
