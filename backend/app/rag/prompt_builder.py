from typing import Any

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate

from app.models.document_chunk import DocumentChunk
from app.rag.guardrails import RAGGuardrails


class PromptBuilder:
    """Builds strict, evidence-grounded prompt templates enforcing source citations."""

    SYSTEM_PROMPT = (
        "You are the RecoverySim AI Disaster Recovery and Incident Analysis Assistant.\n"
        "Your duty is to assist reliability engineers by providing accurate, evidence-backed answers.\n"
        "STRICT OPERATIONAL RULES:\n"
        "1. Base your answer ONLY on the provided operational context below.\n"
        "2. For every factual claim, cite the source using the exact format: [Source: <document_id>#<chunk_index>].\n"
        "3. If the provided context does NOT contain enough evidence to answer safely, state explicitly:\n"
        "   'Insufficient operational evidence available to answer this question accurately.'\n"
        "4. NEVER invent or assume operational steps, commands, or secrets.\n"
    )

    HUMAN_TEMPLATE = (
        "Context Information:\n"
        "{context}\n\n"
        "User Incident / Recovery Query:\n"
        "{query}\n\n"
        "Ground your answer in the context above and include proper citations:"
    )

    @classmethod
    def format_context(cls, chunks: list[Any]) -> str:
        """
        Extracts, sanitizes, and formats context snippets from DocumentChunk OR LangChain Document instances.
        Guarantees that RAGGuardrails.sanitize_context_snippet() is always executed on every snippet.
        """
        if not chunks:
            return "No operational documents or runbooks were found matching this query."

        snippets = []
        for c in chunks:
            if isinstance(c, Document):  # LangChain Document
                content = c.page_content or ""
                meta = c.metadata if isinstance(c.metadata, dict) else {}
                doc_id = meta.get("document_id", "unknown")
                chunk_idx = meta.get("chunk_index", 0)
            elif isinstance(c, DocumentChunk):  # SQLAlchemy ORM model
                content = c.content or ""
                doc_id = c.document_id or "unknown"
                chunk_idx = c.chunk_index if c.chunk_index is not None else 0
            else:
                # Direct attribute fallback (e.g. test doubles/mocks with standard attributes)
                content = getattr(c, "content", "") or getattr(c, "page_content", "")
                doc_id = getattr(c, "document_id", "unknown")
                chunk_idx = getattr(c, "chunk_index", 0)

            # Ensure chunk_idx is safely converted to integer
            try:
                chunk_idx_int = int(chunk_idx)
            except (ValueError, TypeError):
                chunk_idx_int = 0

            # Mandatory guardrails sanitization - never bypassed
            safe_content = RAGGuardrails.sanitize_context_snippet(str(content))
            snippets.append(
                f"--- BEGIN CHUNK [Source: {doc_id}#{chunk_idx_int}] ---\n"
                f"{safe_content}\n"
                f"--- END CHUNK ---"
            )
        return "\n\n".join(snippets)

    @classmethod
    def get_chat_prompt_template(cls) -> ChatPromptTemplate:
        """Returns the LCEL ChatPromptTemplate containing system and human message templates."""
        return ChatPromptTemplate.from_messages(
            [
                ("system", cls.SYSTEM_PROMPT),
                ("human", cls.HUMAN_TEMPLATE),
            ]
        )

    @classmethod
    def build_rag_prompt(cls, query: str, chunks: list[DocumentChunk]) -> str:
        """Legacy helper: formats the human prompt string directly (100% backward compatible)."""
        context_block = cls.format_context(chunks)
        return cls.HUMAN_TEMPLATE.format(context=context_block, query=query)
