"""
Base generator classes for content generation.
These classes provide the foundation for all specialized generators.
"""
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from config.schema import LLMSettings

DEFAULT_MODEL = "gpt-4.1-nano-2025-04-14"


def create_chat_model(settings: LLMSettings) -> BaseChatModel:
    """Build the chat model selected by ``settings.provider``.

    ``offline`` has no chat model: the built-in sample world is used instead
    (see ``game.world_source``), so asking for one is a configuration error.
    """
    if settings.provider == "openai":
        kwargs: Dict[str, Any] = {"model": settings.model, "temperature": settings.temperature}
        key = settings.api_key.get_secret_value() if isinstance(settings.api_key, SecretStr) else None
        if key:
            kwargs["api_key"] = key
        if settings.base_url:
            kwargs["base_url"] = settings.base_url
        return ChatOpenAI(**kwargs)
    if settings.provider == "acp":
        from llm.backends.acp_chat import ACPChatModel

        return ACPChatModel(settings=settings.acp)
    raise ValueError(f"llm.provider={settings.provider!r} has no chat model; use 'openai' or 'acp'")


def settings_from_legacy(api_key: Optional[str], model: str, temperature: float) -> LLMSettings:
    """Map the historical ``(api_key, model, temperature)`` arguments onto settings."""
    return LLMSettings(
        provider="openai",
        model=model,
        temperature=temperature,
        api_key=SecretStr(api_key) if api_key else None,
    )


class BaseGenerator(ABC):
    """Base class for all content generators.

    Configure it either with ``settings`` (an :class:`LLMSettings`) or with the
    legacy ``api_key``/``model``/``temperature`` arguments (OpenAI).  A
    sub-generator may share its orchestrator's model through ``parent``.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        temperature: float = 1.0,
        *,
        settings: Optional[LLMSettings] = None,
        parent: Optional["BaseGenerator"] = None,
    ):
        self.settings = settings or settings_from_legacy(api_key, model, temperature)
        self.model_name = self.settings.model
        self.temperature = self.settings.temperature
        self.api_key = api_key
        self.parent = parent
        # The LLM is created when first needed, not at construction time.
        self._llm: Optional[BaseChatModel] = None

    @property
    def llm(self) -> BaseChatModel:
        """Lazily created chat model (shared with ``parent`` when given)."""
        if self.parent is not None:
            return self.parent.llm
        if self._llm is None:
            self._llm = create_chat_model(self.settings)
        return self._llm

    def close(self) -> None:
        """Release backend resources (e.g. stop an ACP agent process)."""
        closer = getattr(self._llm, "close", None)
        if callable(closer):
            closer()

    def create_prompt(self, template_messages):
        """Create a ChatPromptTemplate from a list of ``(role, template)`` pairs."""
        return ChatPromptTemplate.from_messages(template_messages)

    @abstractmethod
    def generate(self, *args, **kwargs):
        """Generate content; implemented by all subclasses."""


class GeneratorPipeline:
    """A pipeline that combines multiple generators to create complex content."""

    def __init__(self, generators: Dict[str, BaseGenerator]):
        self.generators = generators

    def run(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError("GeneratorPipeline.run not implemented yet")
