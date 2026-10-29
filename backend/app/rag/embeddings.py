from app.core.config import settings
from app.core.exceptions import EmbeddingDimensionMismatchError, RecoverySimException
from app.llm.base import BaseLLMProvider
from app.llm.factory import LLMFactory


class EmbeddingService:
    """Manages batch generation and dimension validation of vector embeddings via LLM providers."""

    def __init__(self, provider: BaseLLMProvider | None = None):
        self.provider = provider or LLMFactory.get_embedding_provider()

    def generate_embeddings(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        embeddings = self.provider.embed(texts)
        if not embeddings:
            raise RecoverySimException(
                "Embedding provider returned an empty response for non-empty input.",
                code="LLM_RESPONSE_INVALID",
                status_code=502,
            )

        expected_dim = settings.EMBEDDING_DIMENSIONS
        for vec in embeddings:
            if not isinstance(vec, list) or len(vec) != expected_dim:
                actual_dim = len(vec) if isinstance(vec, list) else 0
                raise EmbeddingDimensionMismatchError(
                    actual_dim=actual_dim,
                    expected_dim=expected_dim,
                )

        return embeddings

    def generate_single_embedding(self, text: str) -> list[float]:
        results = self.generate_embeddings([text])
        return results[0]
