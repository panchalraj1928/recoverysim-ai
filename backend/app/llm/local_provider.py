import hashlib
import math
import re
from typing import Any

from app.llm.base import BaseLLMProvider


class LocalLLMProvider(BaseLLMProvider):
    """
    Local / Test LLM provider.
    Provides deterministic mock completions and vector embeddings suitable for
    unit testing and offline air-gapped environments.
    """

    def __init__(self, dimension: int = 1536):
        self.dimension = dimension

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> str:
        # Check if the prompt contains RAG context
        if "Context Information:" in prompt or "context:" in prompt.lower():
            chunk_match = re.search(
                r"--- BEGIN CHUNK \[Source:\s*([a-zA-Z0-9_\-]+)#(\d+)\] ---\n(.*?)\n--- END CHUNK ---",
                prompt,
                re.DOTALL,
            )
            if chunk_match:
                doc_id, chunk_idx, chunk_text = (
                    chunk_match.group(1),
                    chunk_match.group(2),
                    chunk_match.group(3).strip(),
                )
                lines = [
                    re.sub(r"^[#\s\-*0-9.]+", "", ln).strip()
                    for ln in chunk_text.splitlines()
                    if ln.strip()
                ]
                summary_clause = lines[0] if lines else "failover procedures"
                return (
                    "Based on the provided operational runbooks and system architecture: "
                    f"The incident can be mitigated by performing controlled failover. "
                    f"{summary_clause} [Source: {doc_id}#{chunk_idx}]."
                )
            return (
                "Based on the provided operational runbooks and system architecture: "
                "The incident can be mitigated by performing controlled failover and verifying health endpoints."
            )
        return (
            "RecoverySim AI Assistant: System status normal. "
            "Please provide operational documents or incident details to proceed."
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for text in texts:
            # Deterministic, normalized pseudo-embedding based on sha256 hash of text
            seed_hash = hashlib.sha256(text.encode("utf-8")).digest()
            vector: list[float] = []
            for i in range(self.dimension):
                byte_val = seed_hash[i % len(seed_hash)]
                # Map byte to [-1.0, 1.0]
                vector.append(math.sin(byte_val + i))

            # Normalize vector to unit length
            magnitude = math.sqrt(sum(x * x for x in vector)) or 1.0
            normalized = [round(x / magnitude, 6) for x in vector]
            embeddings.append(normalized)

        return embeddings
