"""LangChain chat model backed by an ACP agent (e.g. Claude).

Each call opens a fresh ACP session, so calls are stateless like a normal chat
completion.  The agent subprocess itself is started lazily once and shared.
"""
from __future__ import annotations

import atexit
import threading
from typing import Any, Iterator, List, Optional

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.pydantic_v1 import Field

from config.schema import ACPSettings

from .acp_client import ACPClient, ACPError

PREAMBLE = (
    "You are a plain text-generation backend inside a game tool. Do NOT use any tools, "
    "do not read or write files and do not run commands. Reply with exactly the content "
    "requested below and nothing else (no preface, no commentary).\n\n"
)


def messages_to_prompt(messages: List[BaseMessage]) -> str:
    """Flatten chat messages into one ACP prompt turn."""
    parts: list[str] = []
    for message in messages:
        text = message.content if isinstance(message.content, str) else str(message.content)
        role = {"system": "Instructions", "human": "Request", "ai": "Previous answer"}.get(message.type, message.type)
        parts.append(f"## {role}\n{text}")
    return PREAMBLE + "\n\n".join(parts)


class ACPChatModel(BaseChatModel):
    """``prompt | ACPChatModel(...) | parser`` works like any other chat model."""

    settings: ACPSettings = Field(default_factory=ACPSettings)
    client: Optional[Any] = None  # injectable ACPClient (tests)
    _start_lock: Any = None

    class Config:
        arbitrary_types_allowed = True

    @property
    def _llm_type(self) -> str:
        return "acp"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {"command": self.settings.command, "model": self.settings.model}

    def _ensure_client(self) -> ACPClient:
        lock = self.__dict__.setdefault("_lock_obj", threading.Lock())
        with lock:
            if self.client is None:
                s = self.settings
                client = ACPClient(
                    command=s.command,
                    env=s.env,
                    path_prepend=s.path_prepend,
                    cwd=s.cwd,
                    permission_policy=s.permission_policy,
                    startup_timeout=s.startup_timeout,
                    prompt_timeout=s.prompt_timeout,
                )
                client.start()
                atexit.register(client.close)
                self.client = client
            return self.client

    def _open_session(self) -> tuple[ACPClient, str]:
        client = self._ensure_client()
        return client, client.open_session(mode=self.settings.mode, model=self.settings.model)

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        client, session_id = self._open_session()
        result = client.prompt(session_id, messages_to_prompt(messages))
        if result.stop_reason == "refusal":
            raise ACPError("ACP agent refused the request")
        text = _apply_stop(result.text, stop)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])

    def _stream(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        client, session_id = self._open_session()
        for chunk in client.stream_prompt(session_id, messages_to_prompt(messages)):
            if run_manager:
                run_manager.on_llm_new_token(chunk)
            yield ChatGenerationChunk(message=AIMessageChunk(content=chunk))


def _apply_stop(text: str, stop: Optional[List[str]]) -> str:
    for marker in stop or []:
        idx = text.find(marker)
        if idx != -1:
            text = text[:idx]
    return text
