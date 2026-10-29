from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel, SimpleChatModel
from langchain_core.messages import BaseMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompt_values import PromptValue
from langchain_core.runnables import RunnableLambda

from app.core.config import settings
from app.llm.adapters import LocalChatModelAdapter
from app.llm.base import BaseLLMProvider
from app.llm.factory import LLMFactory
from app.llm.local_provider import LocalLLMProvider
from app.models.document_chunk import DocumentChunk
from app.rag.citations import CitationExtractor
from app.rag.prompt_builder import PromptBuilder
from app.schemas.knowledge import SourceCitation


class _ProviderChatModelAdapter(SimpleChatModel):
    """
    Internal bridge to adapt legacy BaseLLMProvider instances to LangChain BaseChatModel
    without modifying existing provider implementations.
    """

    provider: Any

    @property
    def _llm_type(self) -> str:
        return "legacy-provider-chat-adapter"

    def _call(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> str:
        system_text: str | None = None
        user_parts: list[str] = []

        for msg in messages:
            if msg.type == "system":
                system_text = str(msg.content)
            else:
                user_parts.append(str(msg.content))

        user_text = "\n\n".join(user_parts) if user_parts else ""
        raw_output = self.provider.generate(
            prompt=user_text,
            system_prompt=system_text,
            **kwargs,
        )
        return (raw_output or "").strip()


class AnswerGenerator:
    """Generates grounded responses from retrieved context using a native LCEL chain and extracts citations."""

    def __init__(
        self,
        chat_model: BaseChatModel | None = None,
        provider: BaseLLMProvider | None = None,
    ):
        if chat_model is not None:
            self.chat_model = chat_model
            self.provider = provider
        elif provider is not None:
            self.provider = provider
            self.chat_model = _ProviderChatModelAdapter(provider=provider)
        else:
            self.chat_model = LLMFactory.get_chat_model()
            self.provider = None

        self.prompt_template = PromptBuilder.get_chat_prompt_template()
        self.chain = self._build_chain()

    @property
    def model_name(self) -> str:
        """Returns the actual identifier of the underlying active chat model or provider."""
        if hasattr(self.chat_model, "model") and isinstance(self.chat_model.model, str):
            return self.chat_model.model
        if isinstance(self.chat_model, LocalChatModelAdapter):
            return "local"
        if isinstance(self.chat_model, _ProviderChatModelAdapter):
            if isinstance(getattr(self.chat_model, "provider", None), LocalLLMProvider):
                return "local"
            if hasattr(self.chat_model.provider, "model") and isinstance(
                self.chat_model.provider.model, str
            ):
                return self.chat_model.provider.model
        if settings.LLM_PROVIDER.lower() in ("local", "mock", "test"):
            return "local"
        return settings.LLM_MODEL

    def _build_chain(self):
        """Constructs the native LCEL generation chain."""
        return (
            {
                "context": RunnableLambda(lambda x: PromptBuilder.format_context(x["chunks"])),
                "query": RunnableLambda(lambda x: x["query"]),
            }
            | self.prompt_template
            | self.chat_model
            | StrOutputParser()
        )

    def _call_provider(self, prompt_value: PromptValue) -> str:
        """
        Bridges LangChain ChatPromptValue for backward-compatibility.
        """
        msg_result = self.chat_model.invoke(prompt_value)
        return (str(getattr(msg_result, "content", msg_result)) or "").strip()

    def generate_answer(
        self, query: str, chunks: list[DocumentChunk]
    ) -> tuple[str, list[SourceCitation], bool, bool]:
        """
        Executes grounded generation via native LCEL chain.
        Returns:
            - answer (str)
            - citations (list[SourceCitation])
            - is_grounded (bool)
            - missing_evidence (bool)
        """
        if not chunks:
            return (
                "Insufficient operational evidence available to answer this question accurately. "
                "No matching operational documents or runbooks were found in your workspace.",
                [],
                False,
                True,
            )

        # Execute through native LCEL chain
        raw_answer = self.chain.invoke({"query": query, "chunks": chunks})

        clean_answer = (raw_answer or "").strip()

        # Empty or whitespace-only model output must never be marked grounded
        if not clean_answer:
            return (
                "",
                [],
                False,
                True,
            )

        missing_evidence = "insufficient operational evidence" in clean_answer.lower()
        if missing_evidence:
            return (
                raw_answer,
                [],
                False,
                True,
            )

        citations = CitationExtractor.extract_citations(raw_answer, chunks)
        # Groundedness requires verified source citations with substantive content support (score >= 1.0).
        # Fallback reference context (score == 0.8) and unsupported citations (score == 0.0) never imply groundedness.
        # An answer containing mixed claims (partially supported, partially unsupported) is NOT fully grounded.
        has_verified_support = len(citations) > 0 and all(c.score >= 1.0 for c in citations)
        is_grounded = not missing_evidence and has_verified_support

        return raw_answer, citations, is_grounded, missing_evidence
