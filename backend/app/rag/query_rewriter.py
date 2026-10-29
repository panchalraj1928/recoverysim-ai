import re


class QueryRewriter:
    """Normalizes and expands incident queries for optimized retrieval."""

    @staticmethod
    def rewrite(query: str) -> str:
        # Strip excessive whitespace and punctuation
        cleaned = re.sub(r"[^\w\s\-\.]", " ", query).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)

        # Operational acronym expansions
        expansions = {
            "dr": "disaster recovery",
            "ha": "high availability",
            "rto": "recovery time objective",
            "rpo": "recovery point objective",
            "oom": "out of memory crash",
        }

        tokens = cleaned.lower().split()
        expanded_tokens = [expansions.get(t, t) for t in tokens]
        return " ".join(expanded_tokens)
