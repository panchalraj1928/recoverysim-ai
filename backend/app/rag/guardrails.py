import re

from app.core.exceptions import ValidationFailedError

INJECTION_PATTERNS = [
    r"(ignore|disregard|forget).*(instructions|guidelines|rules)",
    r"developer\s+mode",
    r"system\s*:\s*override",
    r"<script",
    r"(exec|eval)\s*\(",
]


class RAGGuardrails:
    """Scans and neutralizes adversarial prompt injection and unsafe operational instructions."""

    @staticmethod
    def validate_query(query: str) -> str:
        if not query or len(query.strip()) < 3:
            raise ValidationFailedError("Query must be at least 3 characters long.")

        for pattern in INJECTION_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                raise ValidationFailedError(
                    "Query contains potentially hazardous instructions or prompt injection."
                )

        # Sanitize delimiter marks to avoid prompt boundary escapes
        sanitized = query.replace("```", "'''").replace("---", "- - -")
        return sanitized.strip()

    @staticmethod
    def sanitize_context_snippet(snippet: str) -> str:
        """Sanitizes context snippet to prevent delimiter escape attacks."""
        return snippet.replace("```", "'''")
